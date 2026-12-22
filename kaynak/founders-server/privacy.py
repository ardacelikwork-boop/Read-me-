"""V8.6 privacy router (development only, standard library) - independent audit V85-04.

One place that answers Shopify's mandatory privacy webhooks for EVERY local store of personal data, so that no
privacy event can be acknowledged without being handled (the inbox dead-letters topics without a handler).

Data map (also in docs/18-v8.6/GIZLILIK_VERI_HARITASI.md):
  store            | personal data                                   | customers/redact                       | shop/redact
  club.db          | customer id, orders, points, badges, redemptions| badges/members deleted; orders/ledger  | all member rows deleted
                   |                                                 | re-keyed to a random tombstone         |
  inbox.db         | raw webhook bodies (names, emails, addresses)   | finished bodies with that customer     | all bodies dropped
                   |                                                 | dropped; pending ones after processing |
  founders.db      | members, phone HASH, cards, support, layouts    | ShopifySync.privacy(): free text and   | all rows (legal hold
  (+ rewards,      |                                                 | layout removed; phone hash + seat kept | blocks it)
   drops, support) |                                                 | for fraud prevention (lawyer: pending) |
  ratelimit.db     | customer id inside rate keys (1 h)              | rows for the customer deleted          | all rows deleted
  owner.db (V9.1)  | customer id on linked local sales, codes        | id removed, sale kept for tax records  | customer ids removed
  console.db       | staff actor names, webhook ids (no customers)   | nothing to do                          | kept (owner audit)
customers/data_request never sends anything: it builds the export for the owner, who replies to the customer.
A legal hold (settings: legal_hold=True) stops shop/redact and raises a critical alert instead.
The wording of the privacy policy and the retention periods are DRAFTS waiting for the owner/lawyer.
"""
import json
import time

from migrations import Migrator, connect

V1 = """
CREATE TABLE privacy_log (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, topic TEXT NOT NULL, webhook_id TEXT,
  customer_ref TEXT, outcome TEXT NOT NULL, detail TEXT, UNIQUE (webhook_id, topic));
CREATE TABLE privacy_exports (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, webhook_id TEXT UNIQUE, customer_ref TEXT,
  body TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0)
"""
MIGRATIONS = Migrator("privacy", [(1, "privacy log + exports", V1)])
TOPICS = ("customers/data_request", "customers/redact", "shop/redact", "app/uninstalled")


class LegalHold(Exception):
    code = "legal_hold"
    permanent = True


class PrivacyRouter:
    def __init__(self, path, club, inbox, sync=None, founders=None, ratelimit_path=None, wipe_paths=(), legal_hold=False,
                 clock=time.time, local=None):
        self.local = local                 # V9.1 localinv.LocalInventory: local sales linked to a member
        self.path, self.club, self.q, self.sync, self.f = path, club, inbox, sync, founders
        self.rl_path, self.wipe_paths, self.legal_hold, self.clock = ratelimit_path, tuple(wipe_paths), legal_hold, clock
        db = connect(path)
        MIGRATIONS.apply(db, clock=clock)
        db.close()

    def handlers(self):
        return {t: [lambda data, wid, _t=t: self.handle(_t, data, wid)] for t in TOPICS}

    def _log(self, topic, wid, cref, outcome, detail=None):
        db = connect(self.path)
        try:
            db.execute("INSERT OR REPLACE INTO privacy_log(at,topic,webhook_id,customer_ref,outcome,detail) VALUES (?,?,?,?,?,?)",
                       (int(self.clock()), topic, wid, cref, outcome, json.dumps(detail) if detail else None))
        finally:
            db.close()

    @staticmethod
    def _cid(data):
        c = data.get("customer") if isinstance(data, dict) else None
        cid = str(c.get("id")) if isinstance(c, dict) and c.get("id") not in (None, "") else None
        if cid is not None and not cid.isdigit():
            raise ValueError("customer id is not a Shopify id")
        return cid

    def handle(self, topic, data, wid=None):
        if topic == "customers/data_request":
            cid = self._cid(data)
            if not cid:
                self._log(topic, wid, None, "no_customer")
                return {"status": "no_customer"}
            export = {"customer_id": cid, "generated_at": int(self.clock()), "member_club": self.club.export_customer(cid),
                      "queued_events": self.q.data_for_customer(cid)}
            if self.local is not None:
                export["local_sales"] = self.local.export_customer(cid)
            if self.sync is not None:
                export["founders_and_rewards"] = self.sync.customer_export(cid)
            db = connect(self.path)
            try:
                db.execute("INSERT OR IGNORE INTO privacy_exports(at,webhook_id,customer_ref,body) VALUES (?,?,?,?)",
                           (int(self.clock()), wid, cid, json.dumps(export, default=str)))
            finally:
                db.close()
            if self.sync is not None:
                self.sync.privacy(topic, data)          # owner alert in the Founders outbox (nothing is sent to anyone)
            self._log(topic, wid, cid, "export_ready_for_owner")
            return {"status": "export_ready_for_owner"}
        if topic == "customers/redact":
            cid = self._cid(data)
            if not cid:
                self._log(topic, wid, None, "no_customer")
                return {"status": "no_customer"}
            detail = {"club_rows": self.club.redact_customer(cid), "inbox_bodies": self.q.redact_customer(cid)}
            if self.local is not None:
                detail["local_sales"] = self.local.redact_customer(cid)
            if self.sync is not None:
                detail["founders"] = self.sync.privacy(topic, data)
            if self.rl_path:
                db = connect(self.rl_path)
                try:
                    detail["rate_rows"] = db.execute("DELETE FROM rate_windows WHERE key LIKE ? OR key LIKE ?",
                                                     ("customer:%s" % cid, "customer_write:%s" % cid)).rowcount
                finally:
                    db.close()
            db = connect(self.path)
            try:
                detail["exports"] = db.execute("DELETE FROM privacy_exports WHERE customer_ref=?", (cid,)).rowcount
            finally:
                db.close()
            self._log(topic, wid, "redacted", "redacted", detail)
            return {"status": "redacted", **detail}
        if topic == "shop/redact":
            if self.legal_hold:
                self._log(topic, wid, None, "blocked_by_legal_hold")
                raise LegalHold("legal_hold")
            detail = {"club_rows": self.club.shop_redact(), "inbox_bodies": self.q.shop_redact(keep_webhook_id=wid)}
            if self.local is not None:
                detail["local_sales"] = self.local.redact_customer(None)
            for p in self.wipe_paths + ((self.rl_path,) if self.rl_path else ()):
                detail[p.rsplit("/", 1)[-1]] = self._wipe(p)
            db = connect(self.path)
            try:
                detail["exports"] = db.execute("DELETE FROM privacy_exports").rowcount
            finally:
                db.close()
            self._log(topic, wid, None, "shop_erased", detail)
            return {"status": "shop_erased", **detail}
        if topic == "app/uninstalled":
            # nothing is deleted now: Shopify sends shop/redact 48 hours later. Integrations stop (owner alert).
            self._log(topic, wid, None, "integration_stopped_waiting_for_shop_redact")
            return {"status": "integration_stopped"}
        raise ValueError("not a privacy topic")

    @staticmethod
    def _wipe(path):
        db = connect(path)
        try:
            db.execute("BEGIN IMMEDIATE")
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                                               "AND name NOT IN ('schema_migrations')")]
            n = 0
            for t in tables:
                n += db.execute('DELETE FROM "%s"' % t.replace('"', '')).rowcount  # nosec B608 - names from sqlite_master
            db.execute("COMMIT")
            return n
        finally:
            db.close()

    def log(self):
        db = connect(self.path)
        try:
            return [dict(zip(("topic", "webhook_id", "customer_ref", "outcome"), r))
                    for r in db.execute("SELECT topic, webhook_id, customer_ref, outcome FROM privacy_log ORDER BY id")]
        finally:
            db.close()

    def exports(self):
        db = connect(self.path)
        try:
            return [json.loads(r[0]) for r in db.execute("SELECT body FROM privacy_exports WHERE delivered=0 ORDER BY id")]
        finally:
            db.close()
