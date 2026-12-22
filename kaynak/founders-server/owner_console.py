"""V8.5/V8.6 owner console (simulation, development only).

One read model for the owner over the local databases: Founders seats and cards, Ritual Points liability, inbound
queue health, rewards budgets, plus a two-step approval for settings that need the owner (points value, reward
catalog, tier thresholds, time zone). Staff propose, only the owner approves; every call is written to an append-only
audit table without personal data. Exports carry hashed customer ids, never names, emails or phones.
Roles: owner, manager (read + propose), fulfilment (cards only), support (read summary only).

V8.6 (audit, linked architecture checks):
  * the actor is resolved by an authenticate(token) callable (staff session from Shopify admin / identity provider in
    production). Plain actor strings are accepted only when no authenticator is configured (local tests).
  * a proposal is validated with Club.validate_setting before it is stored: an invalid catalog can't even be proposed;
  * version check: a proposal records the setting value it was based on; approving it after the setting changed
    (another approval in between) is refused as "stale";
  * every allowed/forbidden call is audited; assert_local_bind() refuses to serve the local helper on a public address.
"""
import csv
import hashlib
import io
import ipaddress
import json
import time

import admin as AD
from migrations import Migrator, connect

V1 = """
CREATE TABLE console_changes (id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, value TEXT NOT NULL, proposed_by TEXT NOT NULL,
  proposed_at INTEGER NOT NULL, status TEXT NOT NULL CHECK (status IN ('pending','approved','rejected')), decided_by TEXT, decided_at INTEGER);
CREATE TABLE console_audit (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  allowed INTEGER NOT NULL, detail TEXT)
"""
V2 = "ALTER TABLE console_changes ADD COLUMN base_value TEXT"
MIGRATIONS = Migrator("console", [(1, "changes + audit", V1), (2, "V8.6 version check", V2)])
APPROVAL_KEYS = {"points_redemption_live", "redeem_catalog", "tier_thresholds", "store_timezone"}
CAN = {
    "overview": {"owner", "manager", "support"},
    "propose": {"owner", "manager"},
    "approve": {"owner"},
    "export": {"owner"},
    "replay": {"owner", "manager"},
    "cards": {"owner", "manager", "fulfilment"},
}


class Forbidden(Exception):
    code = "forbidden"


class Stale(Exception):
    code = "stale"


def assert_local_bind(host):
    """The console helper is local-only until a real staff login exists. Refuse 0.0.0.0, public IPs and host names."""
    try:
        ok = ipaddress.ip_address(host).is_loopback
    except ValueError:
        ok = host == "localhost"
    if not ok:
        raise RuntimeError("owner console may only listen on 127.0.0.1/::1 (got %s)" % host)
    return True


def hid(customer_id):
    return hashlib.sha256(("ardora-export:%s" % customer_id).encode()).hexdigest()[:12]


class OwnerConsole:
    def __init__(self, path, founders, club, inbox, roles, rewards=None, clock=time.time, authenticate=None):
        self.path, self.f, self.club, self.q, self.roles, self.r, self.clock = path, founders, club, inbox, roles, rewards, clock
        self.authenticate = authenticate
        db = connect(path)
        MIGRATIONS.apply(db, clock=clock)
        db.close()

    def _audit(self, actor, action, allowed, detail=None):
        db = connect(self.path)
        try:
            db.execute("INSERT INTO console_audit(at,actor,action,allowed,detail) VALUES (?,?,?,?,?)",
                       (int(self.clock()), actor, action, int(allowed), json.dumps(detail) if detail else None))
        finally:
            db.close()

    def _who(self, actor):
        if self.authenticate is None:
            return actor
        try:
            who = self.authenticate(actor)
        except Exception:
            who = None
        return who

    def _check(self, actor, action, detail=None):
        who = self._who(actor)
        ok = who is not None and self.roles.get(who) in CAN[action]
        actor = who or "unauthenticated"
        self._audit(actor, action, ok, detail)
        if not ok:
            raise Forbidden(action)

    def overview(self, actor):
        self._check(actor, "overview")
        base = AD.overview(self.f, self.r)
        liab = self.club.liability()
        qs = self.q.status()
        stock = {k: v for k, v in self.f.card_stock().items() if k != "batches"}
        alerts = []
        if qs.get("dead"):
            alerts.append({"level": "critical", "what": "webhooks_dead_letter", "count": qs["dead"]})
        if stock.get("stock", 0) < 10 and base["founders"]["members"] < base["founders"]["cap"]:
            alerts.append({"level": "warning", "what": "card_stock_low", "count": stock.get("stock", 0)})
        if liab["owed"]:
            alerts.append({"level": "info", "what": "points_owed_after_refunds", "points": liab["owed"]})
        if liab["pending"] + liab["available"]:
            alerts.append({"level": "info", "what": "points_liability", "usd": liab["value_usd"], "redemption": "off"})
        out = {"data": "local simulation", "founders": base["founders"], "cards": stock, "points": liab, "webhooks": qs,
               "rewards": base.get("rewards"), "alerts": alerts, "pending_approvals": self.pending()}
        if self.roles.get(actor) == "support":
            out = {k: out[k] for k in ("data", "founders", "alerts")}
        return out

    def pending(self):
        db = connect(self.path)
        try:
            return [dict(zip(("id", "key", "value", "proposed_by"), (i, k, json.loads(v), p)))
                    for i, k, v, p in db.execute("SELECT id, key, value, proposed_by FROM console_changes WHERE status='pending' ORDER BY id")]
        finally:
            db.close()

    def propose(self, actor, key, value):
        self._check(actor, "propose", {"key": key})
        if key not in APPROVAL_KEYS:
            raise ValueError("not an approval setting")
        self.club.validate_setting(key, value)          # V8.6: refused before it reaches the approval list
        base = json.dumps(self.club.setting(key))
        db = connect(self.path)
        try:
            cur = db.execute("INSERT INTO console_changes(key,value,proposed_by,proposed_at,status,base_value) VALUES (?,?,?,?,'pending',?)",
                             (key, json.dumps(value), self._who(actor) or actor, int(self.clock()), base))
            return cur.lastrowid
        finally:
            db.close()

    def decide(self, actor, change_id, approve):
        self._check(actor, "approve", {"change": change_id, "approve": bool(approve)})
        db = connect(self.path)
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT key, value, status, proposed_by, base_value FROM console_changes WHERE id=?", (change_id,)).fetchone()
            if not row or row[2] != "pending":
                db.execute("ROLLBACK")
                return False
            if approve:
                if row[4] is not None and json.loads(row[4]) != self.club.setting(row[0]):
                    db.execute("UPDATE console_changes SET status='rejected', decided_by=?, decided_at=? WHERE id=?",
                               ("system:stale", int(self.clock()), change_id))
                    db.execute("COMMIT")
                    self._audit(self._who(actor) or actor, "approve_stale", True, {"change": change_id})
                    raise Stale(change_id)
                self.club.set_setting(row[0], json.loads(row[1]), self._who(actor) or actor)
            db.execute("UPDATE console_changes SET status=?, decided_by=?, decided_at=? WHERE id=?",
                       ("approved" if approve else "rejected", actor, int(self.clock()), change_id))
            db.execute("COMMIT")
            return True
        finally:
            db.close()

    def export_points(self, actor):
        """CSV for the owner's accountant: hashed customer id, pending, available, lifetime, owed. No personal data."""
        self._check(actor, "export")
        cdb = connect(self.club.path)
        try:
            cids = [r[0] for r in cdb.execute("SELECT DISTINCT customer_id FROM club_orders WHERE state='paid' ORDER BY customer_id")]
        finally:
            cdb.close()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["member", "pending", "available", "lifetime", "owed"])
        for c in cids:
            b = self.club.balances(c)
            w.writerow([hid(c), b["pending"], b["available"], b["lifetime"], b["owed"]])
        return buf.getvalue()

    def replay_dead(self, actor, webhook_id):
        self._check(actor, "replay", {"webhook": webhook_id})
        return self.q.replay(webhook_id, actor)

    def audit(self):
        db = connect(self.path)
        try:
            return [dict(zip(("at", "actor", "action", "allowed", "detail"), r)) for r in db.execute("SELECT at, actor, action, allowed, detail FROM console_audit ORDER BY id")]
        finally:
            db.close()
