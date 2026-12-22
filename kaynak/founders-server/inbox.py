"""V8.5/V8.6 inbound webhook queue (development only, standard library).

receive() is what the HTTPS endpoint calls: it checks size, topic, the Shopify HMAC signature and JSON, then stores the
raw event once per X-Shopify-Webhook-Id and answers fast (Shopify retries anything slower than 5 s or non-2xx).
process() runs the stored events through the module handlers (Founders, Member Club, Ritual Drops, rewards):
  * duplicates (same webhook id) are stored once and acknowledged;
  * events for one order are handled in arrival order; if an earlier one is waiting for a retry, later ones wait too;
  * handlers themselves are idempotent and order-safe (e.g. a refund that arrives before orders/paid is parked);
  * a failing handler is retried with exponential backoff; after MAX_ATTEMPTS the event goes to the dead letter list;
  * a lease (locked_until) stops two workers from running the same event; an expired lease is picked up again.
Errors stored here never contain the body; the body is kept only for replay and is purged after RETENTION_DAYS.

V8.6 (independent audit V85-04, V85-05, V85-06):
  * fencing: every claim gets a new claim_token; _finish() only changes the row while that token is still the current
    lease (atomic conditional UPDATE). A worker whose lease expired can no longer overwrite the result of the worker
    that took over (no stale error, no rescheduling of a finished event).
  * an event whose topic has no registered handler is NEVER marked done: it goes to the dead letter list with
    last_error "no_handler" and an alert row, and can be replayed once the handler exists. Privacy topics
    (customers/redact, customers/data_request, shop/redact) are always in this class.
  * a handler that raises an exception with permanent=True (e.g. club.Quarantined) goes to the dead letter list at
    once instead of being retried 8 times.
  * with shop_domain set, the X-Shopify-Shop-Domain header must match (wrong shop -> 401, nothing stored).
  * redact_customer()/data_for_customer()/shop_redact() cover the queued bodies for the privacy router.
"""
import base64
import hashlib
import hmac
import json
import os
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
V2 = """
ALTER TABLE inbox ADD COLUMN claim_token INTEGER NOT NULL DEFAULT 0;
CREATE TABLE inbox_alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, level TEXT NOT NULL, what TEXT NOT NULL,
  webhook_id TEXT, topic TEXT, acknowledged INTEGER NOT NULL DEFAULT 0);
CREATE TABLE inbox_effects (webhook_id TEXT NOT NULL, handler TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY (webhook_id, handler))
"""
MIGRATIONS = Migrator("inbox", [(1, "inbound queue", V1), (2, "V8.6 fencing token, alerts, per-handler effects", V2)])
PRIVACY_TOPICS = {"customers/redact", "customers/data_request", "shop/redact"}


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
    def __init__(self, path, secret, clock=time.time, shop_domain=None):
        if not secret or len(secret) < 16:
            raise ValueError("webhook secret missing or too short (set SHOPIFY_API_SECRET in the environment)")
        self.path, self.secret, self.clock = path, secret, clock
        self.shop = shop_domain or os.environ.get("SHOP_DOMAIN") or None   # production config check requires it
        db = connect(path)
        MIGRATIONS.apply(db, clock=clock)
        db.close()

    def _now(self):
        return int(self.clock())

    def _reject(self, db, reason, topic):
        db.execute("INSERT INTO inbox_rejects(at,reason,topic) VALUES (?,?,?)", (self._now(), reason, (topic or "")[:40]))
        return {"http": 401 if reason in ("bad_signature", "wrong_shop") else 400, "status": "rejected", "reason": reason}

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
            if self.shop and (h.get("x-shopify-shop-domain") or "").lower() != self.shop.lower():
                return self._reject(db, "wrong_shop", topic)
            if topic not in TOPICS:
                return self._reject(db, "unknown_topic", topic)
            if not wid or len(wid) > 100 or wid.startswith("local:"):     # local: ids belong to enqueue_local()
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

    def enqueue_local(self, event_id, topic, body):
        """V9.1: a local sale or refund from our own database (localmember.relay). Not reachable over HTTP. Same table, order
        rule and worker as a Shopify event, so the shared modules see one stream; the same event id is stored once."""
        data = json.loads(body)
        oid = str(data.get("order_id") if topic == "refunds/create" else data.get("id"))
        if topic not in ("orders/paid", "refunds/create") or not event_id.startswith("local:LS-") or not oid.startswith("LS-"):
            raise ValueError("not a local sale event")
        db = connect(self.path)
        try:
            db.execute("BEGIN IMMEDIATE")
            seq = db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM inbox").fetchone()[0]
            cur = db.execute("INSERT OR IGNORE INTO inbox(webhook_id,topic,order_key,body,received_at,status,next_try_at,seq) VALUES (?,?,?,?,?,?,?,?)",
                             (event_id, topic, _order_key(topic, data), body, self._now(), "pending", self._now(), seq))
            db.execute("COMMIT")
            return cur.rowcount == 1
        finally:
            db.close()

    def _claim(self, worker):
        """Lease the next due event whose order has no earlier unfinished event.
        Returns (webhook_id, topic, body, claim_token, attempts_before) or None. claim_token fences _finish()."""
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
            out = None
            if row:
                token = db.execute("SELECT COALESCE(MAX(claim_token),0)+1 FROM inbox").fetchone()[0]
                db.execute("UPDATE inbox SET locked_until=?, attempts=attempts+1, claim_token=? WHERE webhook_id=?", (now + LEASE, token, row[0]))
                out = (row[0], row[1], row[2], token, row[3])
            db.execute("COMMIT")
            return out
        finally:
            db.close()

    def _alert(self, db, level, what, wid=None, topic=None):
        db.execute("INSERT INTO inbox_alerts(at,level,what,webhook_id,topic) VALUES (?,?,?,?,?)", (self._now(), level, what, wid, topic))

    def _finish(self, wid, ok, token, error=None, permanent=False):
        """Fenced: only the holder of the current claim_token may finish, and only while the event is still pending.
        Returns True if this call changed the row, False if the lease was lost (the result is then ignored)."""
        db = connect(self.path)
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT attempts, topic FROM inbox WHERE webhook_id=? AND claim_token=? AND status='pending'", (wid, token)).fetchone()
            if not row:
                db.execute("COMMIT")
                return False
            attempts, topic = row
            now = self._now()
            if ok and topic in PRIVACY_TOPICS:   # a finished privacy event keeps no body (it names the customer)
                cur = db.execute("UPDATE inbox SET status='done', done_at=?, locked_until=NULL, last_error=NULL, body=NULL "
                                 "WHERE webhook_id=? AND claim_token=? AND status='pending'", (now, wid, token))
            elif ok:
                cur = db.execute("UPDATE inbox SET status='done', done_at=?, locked_until=NULL, last_error=NULL "
                                 "WHERE webhook_id=? AND claim_token=? AND status='pending'", (now, wid, token))
            elif permanent or attempts >= MAX_ATTEMPTS:
                cur = db.execute("UPDATE inbox SET status='dead', locked_until=NULL, last_error=? "
                                 "WHERE webhook_id=? AND claim_token=? AND status='pending'", (error, wid, token))
                self._alert(db, "critical" if topic in PRIVACY_TOPICS or error == "no_handler" else "warning", error or "dead_letter", wid, topic)
            else:
                delay = min(30 * 2 ** (attempts - 1), 6 * 3600)
                cur = db.execute("UPDATE inbox SET next_try_at=?, locked_until=NULL, last_error=? "
                                 "WHERE webhook_id=? AND claim_token=? AND status='pending'", (now + delay, error, wid, token))
            db.execute("COMMIT")
            return cur.rowcount == 1
        finally:
            db.close()

    def mark_effect(self, wid, handler):
        """Router helper: remember that one handler of an event finished, so a retry of the event skips it."""
        db = connect(self.path)
        try:
            return db.execute("INSERT OR IGNORE INTO inbox_effects VALUES (?,?,?)", (wid, handler, self._now())).rowcount == 1
        finally:
            db.close()

    def effect_done(self, wid, handler):
        db = connect(self.path)
        try:
            return db.execute("SELECT 1 FROM inbox_effects WHERE webhook_id=? AND handler=?", (wid, handler)).fetchone() is not None
        finally:
            db.close()

    def process(self, handlers, worker="w1", limit=100):
        """handlers: {topic: [callable(data, event_id)]}. Every handler must be idempotent. Returns counts.
        A topic without any handler is not 'done': it is dead-lettered as no_handler with a critical alert."""
        counts = {"done": 0, "retry": 0, "dead": 0}
        for _ in range(limit):
            row = self._claim(worker)
            if not row:
                break
            wid, topic, body, token, before = row
            fns = handlers.get(topic) or []
            if not fns:
                self._finish(wid, False, token, "no_handler", permanent=True)
                counts["dead"] += 1
                continue
            try:
                data = json.loads(body)
                for fn in fns:
                    fn(data, wid)
                if self._finish(wid, True, token):
                    counts["done"] += 1
            except Exception as exc:  # stored without the body or personal data
                err = "%s:%s" % (type(exc).__name__, getattr(exc, "code", "") or "")
                perm = bool(getattr(exc, "permanent", False))
                self._finish(wid, False, token, err[:120], permanent=perm)
                counts["dead" if perm or before + 1 >= MAX_ATTEMPTS else "retry"] += 1
        return counts

    def alerts(self, open_only=True):
        db = connect(self.path)
        try:
            rows = db.execute("SELECT id, at, level, what, webhook_id, topic FROM inbox_alerts WHERE acknowledged=0 OR ?=0 ORDER BY id",
                              (int(bool(open_only)),))
            return [dict(zip(("id", "at", "level", "what", "webhook_id", "topic"), r)) for r in rows]
        finally:
            db.close()

    # ------------------------------------------------------------ V8.6 privacy support (used by privacy.PrivacyRouter)
    @staticmethod
    def _mentions(body, cid):
        try:
            d = json.loads(body)
        except (TypeError, ValueError):
            return False
        c = d.get("customer") if isinstance(d, dict) else None
        return isinstance(c, dict) and str(c.get("id")) == cid

    def data_for_customer(self, customer_id):
        cid = str(customer_id)
        db = connect(self.path)
        try:
            return [{"webhook_id": w, "topic": t, "received_at": r, "status": s} for w, t, r, s, b in
                    db.execute("SELECT webhook_id, topic, received_at, status, body FROM inbox WHERE body IS NOT NULL") if self._mentions(b, cid)]
        finally:
            db.close()

    def redact_customer(self, customer_id, keep_webhook_id=None):
        """Drop stored bodies of FINISHED events that carry this customer (pending ones are still needed to process
        them and are purged after they finish by purge()). Ids stay for de-duplication. Returns rows changed."""
        cid = str(customer_id)
        db = connect(self.path)
        try:
            db.execute("BEGIN IMMEDIATE")
            ids = [w for w, b in db.execute("SELECT webhook_id, body FROM inbox WHERE body IS NOT NULL AND status IN ('done','dead')")
                   if w != keep_webhook_id and self._mentions(b, cid)]
            for w in ids:
                db.execute("UPDATE inbox SET body=NULL WHERE webhook_id=?", (w,))
            db.execute("COMMIT")
            return len(ids)
        finally:
            db.close()

    def shop_redact(self, keep_webhook_id=None):
        """shop/redact: every stored body goes (ids kept for de-duplication); alerts are kept without personal data."""
        db = connect(self.path)
        try:
            return db.execute("UPDATE inbox SET body=NULL WHERE body IS NOT NULL AND webhook_id IS NOT ?", (keep_webhook_id,)).rowcount
        finally:
            db.close()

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
            cur = db.execute("UPDATE inbox SET status='pending', attempts=0, locked_until=NULL, next_try_at=?, last_error=? WHERE webhook_id=? AND status='dead'",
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
