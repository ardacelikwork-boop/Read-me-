"""V8.5 inbound webhook queue (development only, standard library).

receive() is what the HTTPS endpoint calls: it checks size, topic, the Shopify HMAC signature and JSON, then stores the
raw event once per X-Shopify-Webhook-Id and answers fast (Shopify retries anything slower than 5 s or non-2xx).
process() runs the stored events through the module handlers (Founders, Member Club, Ritual Drops, rewards):
  * duplicates (same webhook id) are stored once and acknowledged;
  * events for one order are handled in arrival order; if an earlier one is waiting for a retry, later ones wait too;
  * handlers themselves are idempotent and order-safe (e.g. a refund that arrives before orders/paid is parked);
  * a failing handler is retried with exponential backoff; after MAX_ATTEMPTS the event goes to the dead letter list;
  * a lease (locked_until) stops two workers from running the same event; an expired lease is picked up again.
Errors stored here never contain the body; the body is kept only for replay and is purged after RETENTION_DAYS.
"""
import base64
import hashlib
import hmac
import json
import time

from migrations import Migrator, connect

MAX_BODY = 512 * 1024
MAX_ATTEMPTS = 8
LEASE = 60
RETENTION_DAYS = 30
TOPICS = {"orders/paid", "orders/cancelled", "orders/updated", "refunds/create", "customers/redact",
          "customers/data_request", "shop/redact", "app/uninstalled"}

V1 = """
CREATE TABLE inbox (
  webhook_id TEXT PRIMARY KEY, topic TEXT NOT NULL, order_key TEXT, body TEXT, received_at INTEGER NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending','done','dead')), attempts INTEGER NOT NULL DEFAULT 0,
  next_try_at INTEGER NOT NULL, locked_until INTEGER, last_error TEXT, done_at INTEGER, seq INTEGER NOT NULL);
CREATE INDEX inbox_due ON inbox(status, next_try_at);
CREATE INDEX inbox_order ON inbox(order_key, seq);
CREATE TABLE inbox_rejects (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, reason TEXT, topic TEXT)
"""
MIGRATIONS = Migrator("inbox", [(1, "inbound queue", V1)])


def sign(body, secret):
    """Test helper: what Shopify sends in X-Shopify-Hmac-Sha256."""
    return base64.b64encode(hmac.new(secret, body, hashlib.sha256).digest()).decode()


def _order_key(topic, data):
    if topic.startswith("orders/"):
        return "order:%s" % data.get("id")
    if topic == "refunds/create":
        return "order:%s" % data.get("order_id")
    return None


class Inbox:
    def __init__(self, path, secret, clock=time.time):
        if not secret or len(secret) < 16:
            raise ValueError("webhook secret missing or too short (set SHOPIFY_API_SECRET in the environment)")
        self.path, self.secret, self.clock = path, secret, clock
        db = connect(path)
        MIGRATIONS.apply(db, clock=clock)
        db.close()

    def _now(self):
        return int(self.clock())

    def _reject(self, db, reason, topic):
        db.execute("INSERT INTO inbox_rejects(at,reason,topic) VALUES (?,?,?)", (self._now(), reason, (topic or "")[:40]))
        return {"http": 401 if reason == "bad_signature" else 400, "status": "rejected", "reason": reason}

    def receive(self, raw_body, headers):
        """Returns {"http": code, "status": ...}. Never raises on bad input."""
        h = {k.lower(): v for k, v in (headers or {}).items()}
        topic, wid = h.get("x-shopify-topic"), h.get("x-shopify-webhook-id")
        db = connect(self.path)
        try:
            if not isinstance(raw_body, (bytes, bytearray)) or len(raw_body) > MAX_BODY:
                return self._reject(db, "too_large", topic)
            sig = h.get("x-shopify-hmac-sha256") or ""
            good = base64.b64encode(hmac.new(self.secret, raw_body, hashlib.sha256).digest()).decode()
            if not hmac.compare_digest(good, sig):
                return self._reject(db, "bad_signature", topic)
            if topic not in TOPICS:
                return self._reject(db, "unknown_topic", topic)
            if not wid or len(wid) > 100:
                return self._reject(db, "missing_webhook_id", topic)
            try:
                data = json.loads(raw_body)
                if not isinstance(data, dict):
                    raise ValueError
            except ValueError:
                return self._reject(db, "bad_json", topic)
            db.execute("BEGIN IMMEDIATE")
            seq = db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM inbox").fetchone()[0]
            cur = db.execute("INSERT OR IGNORE INTO inbox(webhook_id,topic,order_key,body,received_at,status,next_try_at,seq) VALUES (?,?,?,?,?,?,?,?)",
                             (wid, topic, _order_key(topic, data), raw_body.decode(), self._now(), "pending", self._now(), seq))
            db.execute("COMMIT")
            return {"http": 200, "status": "queued" if cur.rowcount else "duplicate"}
        finally:
            db.close()

    def _claim(self, worker):
        """Lease the next due event whose order has no earlier unfinished event."""
        db = connect(self.path)
        try:
            db.execute("BEGIN IMMEDIATE")
            now = self._now()
            row = db.execute("""
              SELECT i.webhook_id, i.topic, i.body, i.attempts FROM inbox i
              WHERE i.status='pending' AND i.next_try_at<=? AND (i.locked_until IS NULL OR i.locked_until<?)
                AND (i.order_key IS NULL OR NOT EXISTS (
                     SELECT 1 FROM inbox j WHERE j.order_key=i.order_key AND j.seq<i.seq AND j.status='pending'))
              ORDER BY i.seq LIMIT 1""", (now, now)).fetchone()
            if row:
                db.execute("UPDATE inbox SET locked_until=?, attempts=attempts+1 WHERE webhook_id=?", (now + LEASE, row[0]))
            db.execute("COMMIT")
            return row
        finally:
            db.close()

    def _finish(self, wid, ok, attempts, error=None):
        db = connect(self.path)
        try:
            now = self._now()
            if ok:
                db.execute("UPDATE inbox SET status='done', done_at=?, locked_until=NULL, last_error=NULL WHERE webhook_id=?", (now, wid))
            elif attempts + 1 >= MAX_ATTEMPTS:
                db.execute("UPDATE inbox SET status='dead', locked_until=NULL, last_error=? WHERE webhook_id=?", (error, wid))
            else:
                delay = min(30 * 2 ** attempts, 6 * 3600)
                db.execute("UPDATE inbox SET next_try_at=?, locked_until=NULL, last_error=? WHERE webhook_id=?", (now + delay, error, wid))
        finally:
            db.close()

    def process(self, handlers, worker="w1", limit=100):
        """handlers: {topic: [callable(data, event_id)]}. Every handler must be idempotent. Returns counts."""
        counts = {"done": 0, "retry": 0, "dead": 0}
        for _ in range(limit):
            row = self._claim(worker)
            if not row:
                break
            wid, topic, body, attempts = row
            try:
                data = json.loads(body)
                for fn in handlers.get(topic, []):
                    fn(data, wid)
                self._finish(wid, True, attempts)
                counts["done"] += 1
            except Exception as exc:  # stored without the body or personal data
                err = "%s:%s" % (type(exc).__name__, getattr(exc, "code", "") or "")
                self._finish(wid, False, attempts, err[:120])
                counts["dead" if attempts + 1 >= MAX_ATTEMPTS else "retry"] += 1
        return counts

    def status(self):
        db = connect(self.path)
        try:
            out = dict(db.execute("SELECT status, COUNT(*) FROM inbox GROUP BY status").fetchall())
            out["rejected"] = db.execute("SELECT COUNT(*) FROM inbox_rejects").fetchone()[0]
            return out
        finally:
            db.close()

    def dead_letters(self):
        db = connect(self.path)
        try:
            return [dict(zip(("webhook_id", "topic", "attempts", "last_error"), r))
                    for r in db.execute("SELECT webhook_id, topic, attempts, last_error FROM inbox WHERE status='dead' ORDER BY seq")]
        finally:
            db.close()

    def replay(self, webhook_id, actor):
        """Owner/admin: put a dead event back in the queue after the cause is fixed."""
        db = connect(self.path)
        try:
            cur = db.execute("UPDATE inbox SET status='pending', attempts=0, next_try_at=?, last_error=? WHERE webhook_id=? AND status='dead'",
                             (self._now(), "replayed by " + actor, webhook_id))
            return cur.rowcount == 1
        finally:
            db.close()

    def purge(self):
        """Drop bodies of finished events after the retention period (keeps ids for de-duplication)."""
        db = connect(self.path)
        try:
            return db.execute("UPDATE inbox SET body=NULL WHERE status='done' AND done_at<? AND body IS NOT NULL",
                              (self._now() - RETENTION_DAYS * 86400,)).rowcount
        finally:
            db.close()
