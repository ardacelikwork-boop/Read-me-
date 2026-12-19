"""V8.5 Ardora Member Club ledger: Ritual Points, badges and the Ritual Passport (development only, standard library).

Server-side version of the rules the V8.3/V8.4 demos show. The browser only ever receives the computed summary for
the signed-in customer (see security.MemberAPI); nothing here trusts a customer id, amount or balance sent by a client.

Owner-approved rules (2026-12-18 Member Dashboard V8.3 brief, repeated in the 2026-12-18 4-hour sprint):
  * 1 Ritual Point per $1 of net product spend: line prices after product discounts, without tax, shipping and gift cards.
  * Points become available 30 days after the order was paid (server clock).
  * Refunds, cancellations and duplicate orders are corrected; partial refunds are supported.
  * Pending, available and lifetime balances are kept; redeeming never lowers lifetime points; a valid refund does.
  * Every change is kept in an append-only ledger (club_ledger).
  * The money value of points is NOT approved: redemption is OFF until the owner sets it (settings points_redemption_live).
DRAFT choices (mine, waiting for the owner): points = floor(net); badges and the passport use confirmed orders (30 days
passed, not fully refunded/cancelled); a refund on points already spent leaves an "owed" balance that is offset by future
points; a badge already confirmed is kept after a later refund; months use the store time zone (America/Los_Angeles).
Tier thresholds are not approved: tier() returns None until settings tier_thresholds is set.
"""
import json
import math
import sqlite3
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from migrations import Migrator, connect

DAY = 86400
HOLD_DAYS = 30
MILESTONES = (3, 5, 10, 20, 50)
STREAKS = (2, 3, 6, 12)
SEASONS = {"spring": ("03", "04", "05"), "summer": ("06", "07", "08"), "autumn": ("09", "10", "11"), "winter": ("12", "01", "02")}
COUNTED_STATUS = {"paid", "partially_refunded", "refunded"}  # Shopify financial_status values that mean money was captured

V1 = """
CREATE TABLE club_orders (
  order_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, paid_at INTEGER, month TEXT,
  net_cents INTEGER NOT NULL DEFAULT 0, refunded_cents INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL CHECK (state IN ('paid','cancelled','cancelled_before_paid')), updated_at INTEGER);
CREATE TABLE club_ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT NOT NULL, at INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('earn','adjust','reverse','redeem','redeem_void')),
  ref TEXT NOT NULL, order_id TEXT, points INTEGER NOT NULL, available_at INTEGER, note TEXT,
  UNIQUE (kind, ref));
CREATE INDEX club_ledger_customer ON club_ledger(customer_id, id);
CREATE TABLE club_refunds (
  refund_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, amount_cents INTEGER NOT NULL, at INTEGER NOT NULL,
  applied INTEGER NOT NULL DEFAULT 0);
CREATE TABLE club_redemptions (
  id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, reward_id TEXT NOT NULL, points INTEGER NOT NULL CHECK (points > 0),
  at INTEGER NOT NULL, status TEXT NOT NULL CHECK (status IN ('active','void')), idempotency_key TEXT UNIQUE);
CREATE TABLE club_badges (
  customer_id TEXT NOT NULL, badge_id TEXT NOT NULL, earned_at INTEGER NOT NULL, source TEXT,
  PRIMARY KEY (customer_id, badge_id));
CREATE TABLE club_events (event_id TEXT PRIMARY KEY, topic TEXT, at INTEGER);
CREATE TABLE club_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at INTEGER, actor TEXT);
"""


def _v2_members(db):
    """V2: join date per customer (passport year starts in the join month), kept even if all orders are refunded."""
    db.execute("CREATE TABLE club_members (customer_id TEXT PRIMARY KEY, joined_at INTEGER NOT NULL, joined_month TEXT NOT NULL)")
    db.execute("INSERT INTO club_members SELECT customer_id, MIN(paid_at), '' FROM club_orders WHERE paid_at IS NOT NULL GROUP BY customer_id")


MIGRATIONS = Migrator("club", [(1, "initial ledger", V1), (2, "member join month", _v2_members)])

DEFAULTS = {
    "store_timezone": "America/Los_Angeles",   # owner to confirm (same default as rewards.py)
    "points_redemption_live": False,           # money value of points not approved -> OFF
    "redeem_catalog": {},                      # reward_id -> points; empty until the owner approves rewards
    "tier_thresholds": None,                   # e.g. {"gold": 400, "elite": 1200}; None = tiers off
}


class Rejected(Exception):
    def __init__(self, code, message):
        super().__init__(code)
        self.code, self.message = code, message


def cents(x):
    return int(round(float(x) * 100))


def net_product_cents(order):
    """Net product amount of a Shopify order payload: line price x quantity minus that line's discount allocations,
    gift cards excluded. Tax and shipping lines are never part of it. Order-level discounts are allocated to lines by
    Shopify (discount_allocations), so they are included."""
    total = 0
    for li in order.get("line_items") or []:
        if li.get("gift_card"):
            continue
        gross = cents(li.get("price", 0)) * int(li.get("quantity", 0))
        disc = sum(cents(d.get("amount", 0)) for d in li.get("discount_allocations", []) or [])
        total += max(gross - disc, 0)
    return total


class Club:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = path, clock
        db = connect(path)
        MIGRATIONS.apply(db, clock=clock)
        db.close()

    # ------------------------------------------------------------------ plumbing
    def _now(self):
        return int(self.clock())

    def _run(self, fn):
        db = connect(self.path)
        db.execute("BEGIN IMMEDIATE")
        try:
            out = fn(db)
            db.execute("COMMIT")
            return out
        except Exception:
            db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def _read(self, fn):
        db = connect(self.path)
        try:
            return fn(db)
        finally:
            db.close()

    def setting(self, key, db=None):
        def q(d):
            row = d.execute("SELECT value FROM club_settings WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else DEFAULTS[key]
        return q(db) if db is not None else self._read(q)

    def set_setting(self, key, value, actor):
        if key not in DEFAULTS:
            raise Rejected("unknown_setting", "Unknown setting.")
        if key == "store_timezone":
            ZoneInfo(value)
        self._run(lambda db: db.execute("INSERT OR REPLACE INTO club_settings VALUES (?,?,?,?)", (key, json.dumps(value), self._now(), actor)))

    def month_of(self, ts, db=None):
        tz = self.setting("store_timezone", db)
        return datetime.fromtimestamp(ts, ZoneInfo(tz)).strftime("%Y-%m")

    def _seen(self, db, event_id, topic):
        if not event_id:
            return False
        try:
            db.execute("INSERT INTO club_events VALUES (?,?,?)", (event_id, topic, self._now()))
            return False
        except sqlite3.IntegrityError:
            return True

    @staticmethod
    def _points(net_cents, refunded_cents, state):
        if state != "paid":
            return 0
        return math.floor(max(net_cents - refunded_cents, 0) / 100)

    def _ledger(self, db, cid, kind, ref, points, order_id=None, available_at=None, note=None):
        db.execute("INSERT INTO club_ledger(customer_id,at,kind,ref,order_id,points,available_at,note) VALUES (?,?,?,?,?,?,?,?)",
                   (cid, self._now(), kind, ref, order_id, points, available_at, note))

    # ------------------------------------------------------------------ webhook handlers (called by inbox.py)
    def order_paid(self, order, event_id=None):
        """orders/paid. Returns points earned (0 for duplicates, guests, test orders, unpaid or cancelled orders)."""
        def tx(db):
            if self._seen(db, event_id, "orders/paid"):
                return {"status": "duplicate_delivery", "points": 0}
            oid = str(order["id"])
            cust = order.get("customer")
            cid = str(cust["id"]) if isinstance(cust, dict) and cust.get("id") else None
            if cid is None:
                return {"status": "guest", "points": 0}
            if order.get("test"):
                return {"status": "test_order", "points": 0}
            if order.get("financial_status") not in COUNTED_STATUS:
                return {"status": "not_paid", "points": 0}
            row = db.execute("SELECT state FROM club_orders WHERE order_id=?", (oid,)).fetchone()
            if row:
                return {"status": "duplicate_order" if row[0] == "paid" else "already_cancelled", "points": 0}
            paid_at = int(order.get("_paid_at") or self._now())
            if paid_at > self._now() + 300:
                raise Rejected("future_order", "Order time is in the future.")
            net = net_product_cents(order)
            if order.get("cancelled_at"):
                db.execute("INSERT INTO club_orders VALUES (?,?,?,?,?,?,?,?)", (oid, cid, paid_at, self.month_of(paid_at, db), net, 0, "cancelled", self._now()))
                return {"status": "already_cancelled", "points": 0}
            db.execute("INSERT INTO club_orders VALUES (?,?,?,?,?,?,?,?)", (oid, cid, paid_at, self.month_of(paid_at, db), net, 0, "paid", self._now()))
            db.execute("INSERT OR IGNORE INTO club_members VALUES (?,?,?)", (cid, paid_at, self.month_of(paid_at, db)))
            pts = self._points(net, 0, "paid")
            self._ledger(db, cid, "earn", oid, pts, oid, paid_at + HOLD_DAYS * DAY, "1 point per $1 net product spend")
            # refunds that arrived before this order (out-of-order webhooks) are applied now
            for rid, amt in db.execute("SELECT refund_id, amount_cents FROM club_refunds WHERE order_id=? AND applied=0 ORDER BY at", (oid,)).fetchall():
                self._apply_refund(db, oid, rid, amt)
            return {"status": "earned", "points": pts}
        return self._run(tx)

    def _apply_refund(self, db, oid, rid, amount_cents):
        cid, net, ref, state = db.execute("SELECT customer_id, net_cents, refunded_cents, state FROM club_orders WHERE order_id=?", (oid,)).fetchone()
        if state != "paid":
            db.execute("UPDATE club_refunds SET applied=1 WHERE refund_id=?", (rid,))
            return 0
        before = self._points(net, ref, state)
        new_ref = min(net, ref + amount_cents)
        db.execute("UPDATE club_orders SET refunded_cents=?, updated_at=? WHERE order_id=?", (new_ref, self._now(), oid))
        db.execute("UPDATE club_refunds SET applied=1 WHERE refund_id=?", (rid,))
        delta = self._points(net, new_ref, state) - before
        self._ledger(db, cid, "adjust", rid, delta, oid, None, "Refund of $%.2f" % (amount_cents / 100))
        return delta

    def refund_created(self, refund, event_id=None):
        """refunds/create. Only product amounts count: refund_line_items subtotal (after discounts). Shipping/tax refunds
        never had points. A refund for an order we have not seen yet is parked and applied when orders/paid arrives."""
        def tx(db):
            if self._seen(db, event_id, "refunds/create"):
                return {"status": "duplicate_delivery", "points": 0}
            rid_raw = refund.get("id") or event_id
            if not rid_raw:
                raise Rejected("bad_refund", "Refund without an id.")
            rid, oid = str(rid_raw), str(refund["order_id"])
            if db.execute("SELECT 1 FROM club_refunds WHERE refund_id=?", (rid,)).fetchone():
                return {"status": "duplicate_refund", "points": 0}
            amt = sum(cents(x.get("subtotal", 0)) for x in refund.get("refund_line_items", []) or []
                      if not (x.get("line_item") or {}).get("gift_card"))
            db.execute("INSERT INTO club_refunds VALUES (?,?,?,?,0)", (rid, oid, amt, self._now()))
            if not db.execute("SELECT 1 FROM club_orders WHERE order_id=?", (oid,)).fetchone():
                return {"status": "parked", "points": 0}
            return {"status": "applied", "points": self._apply_refund(db, oid, rid, amt)}
        return self._run(tx)

    def order_cancelled(self, order, event_id=None):
        def tx(db):
            if self._seen(db, event_id, "orders/cancelled"):
                return {"status": "duplicate_delivery", "points": 0}
            oid = str(order["id"])
            row = db.execute("SELECT customer_id, net_cents, refunded_cents, state FROM club_orders WHERE order_id=?", (oid,)).fetchone()
            if row is None:  # cancel before paid (out of order): remember it so a late orders/paid never earns
                cust = order.get("customer")
                cid = str(cust["id"]) if isinstance(cust, dict) and cust.get("id") else "unknown"
                db.execute("INSERT INTO club_orders VALUES (?,?,?,?,?,?,?,?)", (oid, cid, None, None, 0, 0, "cancelled_before_paid", self._now()))
                return {"status": "cancelled_before_paid", "points": 0}
            cid, net, ref, state = row
            if state != "paid":
                return {"status": "already_cancelled", "points": 0}
            before = self._points(net, ref, state)
            db.execute("UPDATE club_orders SET state='cancelled', updated_at=? WHERE order_id=?", (self._now(), oid))
            self._ledger(db, cid, "reverse", oid, -before, oid, None, "Order cancelled")
            return {"status": "reversed", "points": -before}
        return self._run(tx)

    # ------------------------------------------------------------------ read model
    def _orders(self, db, cid):
        return db.execute("SELECT order_id, paid_at, month, net_cents, refunded_cents, state FROM club_orders WHERE customer_id=? AND state='paid' ORDER BY paid_at, order_id", (cid,)).fetchall()

    def _balances(self, db, cid):
        now = self._now()
        lifetime = pending = matured = 0
        for _, paid_at, _, net, ref, state in self._orders(db, cid):
            p = self._points(net, ref, state)
            lifetime += p
            if paid_at + HOLD_DAYS * DAY > now:
                pending += p
            else:
                matured += p
        redeemed = db.execute("SELECT COALESCE(SUM(points),0) FROM club_redemptions WHERE customer_id=? AND status='active'", (cid,)).fetchone()[0]
        raw = matured - redeemed
        return {"available": max(raw, 0), "pending": pending, "lifetime": lifetime, "confirmed_lifetime": matured,
                "redeemed": redeemed, "owed": -raw if raw < 0 else 0}

    def balances(self, customer_id):
        return self._read(lambda db: self._balances(db, str(customer_id)))

    def history(self, customer_id, limit=100):
        rows = self._read(lambda db: db.execute(
            "SELECT at, kind, ref, order_id, points, available_at, note FROM club_ledger WHERE customer_id=? ORDER BY id DESC LIMIT ?",
            (str(customer_id), limit)).fetchall())
        return [dict(zip(("at", "kind", "ref", "order_id", "points", "available_at", "note"), r)) for r in rows]

    def ledger_consistent(self, customer_id):
        """Invariant: earn/adjust/reverse entries sum to lifetime points; redeem/redeem_void sum to -redeemed."""
        def q(db):
            cid = str(customer_id)
            b = self._balances(db, cid)
            s = db.execute("SELECT COALESCE(SUM(points),0) FROM club_ledger WHERE customer_id=? AND kind IN ('earn','adjust','reverse')", (cid,)).fetchone()[0]
            r = db.execute("SELECT COALESCE(SUM(points),0) FROM club_ledger WHERE customer_id=? AND kind IN ('redeem','redeem_void')", (cid,)).fetchone()[0]
            return s == b["lifetime"] and -r == b["redeemed"]
        return self._read(q)

    def tier(self, customer_id):
        th = self.setting("tier_thresholds")
        if not th:
            return None  # thresholds not approved: tiers off
        pts = self.balances(customer_id)["confirmed_lifetime"]
        tier = "member"
        for name, need in sorted(th.items(), key=lambda kv: kv[1]):
            if pts >= need:
                tier = name
        return tier

    # ------------------------------------------------------------------ redemption (customer action, id from the verified session)
    def redeem(self, customer_id, reward_id, idempotency_key):
        def tx(db):
            if not self.setting("points_redemption_live", db):
                raise Rejected("redemption_off", "Points can't be redeemed yet.")
            catalog = self.setting("redeem_catalog", db)
            if reward_id not in catalog:
                raise Rejected("unknown_reward", "This reward isn't available.")
            cid = str(customer_id)
            prev = db.execute("SELECT id, customer_id, reward_id FROM club_redemptions WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if prev:
                if prev[1] != cid or prev[2] != reward_id:
                    raise Rejected("bad_request", "This request can't be completed.")
                return {"id": prev[0], "duplicate": True}
            cost = int(catalog[reward_id])
            if self._balances(db, cid)["available"] < cost:
                raise Rejected("not_enough_points", "Not enough available points.")
            n = db.execute("SELECT COUNT(*) FROM club_redemptions").fetchone()[0] + 1
            rid = "RDM-%06d" % n
            db.execute("INSERT INTO club_redemptions VALUES (?,?,?,?,?,?,?)", (rid, cid, reward_id, cost, self._now(), "active", idempotency_key))
            self._ledger(db, cid, "redeem", rid, -cost, None, None, "Redeemed " + reward_id)
            return {"id": rid, "duplicate": False, "points": cost}
        return self._run(tx)

    def redeem_void(self, redemption_id, actor):
        """Admin: give points back for a redemption that was never used (e.g. code expired). Idempotent."""
        def tx(db):
            row = db.execute("SELECT customer_id, points, status FROM club_redemptions WHERE id=?", (redemption_id,)).fetchone()
            if not row:
                raise Rejected("unknown_redemption", "Unknown redemption.")
            if row[2] == "void":
                return False
            db.execute("UPDATE club_redemptions SET status='void' WHERE id=?", (redemption_id,))
            self._ledger(db, row[0], "redeem_void", redemption_id, row[1], None, None, "Returned by " + actor)
            return True
        return self._run(tx)

    # ------------------------------------------------------------------ badges and passport
    def _confirmed(self, db, cid):
        now = self._now()
        return [r for r in self._orders(db, cid) if r[1] + HOLD_DAYS * DAY <= now and self._points(r[3], r[4], r[5]) > 0]

    @staticmethod
    def _midx(m):
        y, mo = m.split("-")
        return int(y) * 12 + int(mo) - 1

    def _due_badges(self, db, cid):
        conf = self._confirmed(db, cid)
        due = {}
        for i, r in enumerate(conf, 1):
            due["ARD-PB-%03d" % i] = r[1] + HOLD_DAYS * DAY
        for m in MILESTONES:
            if len(conf) >= m:
                due["ARD-MS-%03d" % m] = conf[m - 1][1] + HOLD_DAYS * DAY
        months = sorted({r[2] for r in conf})
        run, prev, best = 0, None, 0
        for m in months:
            idx = self._midx(m)
            run = run + 1 if prev is not None and idx == prev + 1 else 1
            prev, best = idx, max(best, run)
            for s in STREAKS:
                if run == s:
                    due.setdefault("ARD-ST-%03d" % s, self._now())
        mset = set(months)
        for season, mms in SEASONS.items():
            for y in {m[:4] for m in months}:
                keys = [("%d-%s" % (int(y) + 1, mm)) if season == "winter" and mm != "12" else "%s-%s" % (y, mm) for mm in mms]
                if all(k in mset for k in keys):
                    due.setdefault("ARD-CL-" + season.upper(), self._now())
        return due

    def sync_badges(self, customer_id):
        """Persist newly due badges. Earned badges are never removed by a missed month or a later refund (DRAFT for refunds)."""
        def tx(db):
            cid = str(customer_id)
            new = []
            for bid, at in self._due_badges(db, cid).items():
                cur = db.execute("INSERT OR IGNORE INTO club_badges VALUES (?,?,?,?)", (cid, bid, at, "rules-v1"))
                if cur.rowcount:
                    new.append(bid)
            return sorted(new)
        return self._run(tx)

    def badges(self, customer_id):
        rows = self._read(lambda db: db.execute("SELECT badge_id, earned_at FROM club_badges WHERE customer_id=? ORDER BY badge_id", (str(customer_id),)).fetchall())
        return dict(rows)

    def passport(self, customer_id):
        """12 months from the join month. sealed = confirmed order that month; pending = order still in its 30 days;
        open = current month without an order; missed = past month without an order; locked = future month."""
        def q(db):
            cid = str(customer_id)
            row = db.execute("SELECT joined_at FROM club_members WHERE customer_id=?", (cid,)).fetchone()
            if not row:
                return []
            start = self._midx(self.month_of(row[0], db))
            cur = self._midx(self.month_of(self._now(), db))
            conf = {r[2] for r in self._confirmed(db, cid)}
            pend = {r[2] for r in self._orders(db, cid) if self._points(r[3], r[4], r[5]) > 0}
            out = []
            for i in range(12):
                idx = start + i
                key = "%04d-%02d" % (idx // 12, idx % 12 + 1)
                state = ("sealed" if key in conf else "pending" if key in pend else
                         "open" if idx == cur else "missed" if idx < cur else "locked")
                out.append({"month": key, "state": state})
            return out
        return self._read(q)

    def daily(self):
        """Daily job: confirm badges for customers whose orders matured. Returns {customer_id: [new badge ids]}."""
        cids = self._read(lambda db: [r[0] for r in db.execute("SELECT DISTINCT customer_id FROM club_orders WHERE state='paid'")])
        out = {}
        for cid in cids:
            new = self.sync_badges(cid)
            if new:
                out[cid] = new
        return out

    # ------------------------------------------------------------------ backup / restore (local test of the procedure)
    def backup(self, dest_path):
        """Consistent online copy (SQLite backup API) + integrity check + schema version of the copy."""
        src, dst = connect(self.path), sqlite3.connect(dest_path)
        try:
            src.backup(dst)
            ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
            ver = dst.execute("SELECT MAX(version) FROM schema_migrations WHERE module='club'").fetchone()[0]
            n = dst.execute("SELECT COUNT(*) FROM club_ledger").fetchone()[0]
        finally:
            dst.close()
            src.close()
        if ok != "ok":
            raise RuntimeError("backup failed integrity check")
        return {"path": dest_path, "integrity": ok, "schema_version": ver, "ledger_rows": n}

    def restore(self, backup_path):
        """Restore a verified copy (service stopped first). Refuses a damaged copy or one from a NEWER schema."""
        src = sqlite3.connect(backup_path)
        try:
            if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("backup is damaged")
            ver = src.execute("SELECT MAX(version) FROM schema_migrations WHERE module='club'").fetchone()[0] or 0
            if ver > len(MIGRATIONS.steps):
                raise RuntimeError("backup is from a newer schema; deploy the matching code first")
            dst = sqlite3.connect(self.path)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        db = connect(self.path)
        try:
            MIGRATIONS.apply(db, clock=self.clock)   # an older backup is brought up to the current schema
        finally:
            db.close()
        return True

    # ------------------------------------------------------------------ owner view
    def liability(self):
        """Outstanding points (pending + available) across all members. The money value stays unknown until the owner
        approves a rate; value_usd is None then."""
        def q(db):
            cids = [r[0] for r in db.execute("SELECT DISTINCT customer_id FROM club_orders WHERE state='paid'")]
            tot = {"members": len(cids), "pending": 0, "available": 0, "owed": 0}
            for cid in cids:
                b = self._balances(db, cid)
                tot["pending"] += b["pending"]
                tot["available"] += b["available"]
                tot["owed"] += b["owed"]
            tot["value_usd"] = None
            return tot
        return self._read(q)

    def summary(self, customer_id):
        """What the member panel receives for the signed-in customer (and nothing about anyone else)."""
        cid = str(customer_id)
        return {"balances": self.balances(cid), "tier": self.tier(cid), "badges": self.badges(cid),
                "passport": self.passport(cid), "history": self.history(cid, 20),
                "redemption_live": bool(self.setting("points_redemption_live"))}

    def orders_of(self, customer_id):
        rows = self._read(lambda db: db.execute(
            "SELECT order_id, paid_at, net_cents, refunded_cents, state FROM club_orders WHERE customer_id=? ORDER BY paid_at DESC", (str(customer_id),)).fetchall())
        now = self._now()
        return [{"order_id": o, "paid_at": p, "points": self._points(n, r, s), "state": s,
                 "available_at": (p + HOLD_DAYS * DAY) if p else None, "confirmed": bool(p) and p + HOLD_DAYS * DAY <= now} for o, p, n, r, s in rows]
