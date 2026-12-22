"""V8.5/V8.6 Ardora Member Club ledger: Ritual Points, badges and the Ritual Passport (development only, standard library).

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

V8.6 (independent audit V85-01, V85-02, V85-03, V85-07):
  * the 30-day hold starts at the PAYMENT time of the order, never at the time our worker happened to process the
    webhook: payment_time() reads successful sale/capture transactions first, then the order's processed_at (only for
    a plain paid order without payment terms). A late webhook, a backfill or a resend therefore matures on time.
    An order without a usable payment time is quarantined in production (development falls back to the server clock
    and marks the time source). Time zones are normalised to UTC epoch seconds.
  * fully refunded / voided / test orders never earn points or badges; refunds contained in an order snapshot
    (orders/paid, orders/updated) are registered by refund id, so a later refunds/create for the same refund is not
    counted twice; the net amount is reconciled once.
  * money is parsed with Decimal into integer cents. Negative, NaN, infinite, non-numeric, oversized amounts, a
    wrong currency or an over-refund are refused and written to club_quarantine; a refund can only lower points.
  * owner settings are validated before they are stored; points_redemption_live can't be switched on with an empty
    or (in production) incomplete reward catalog.
"""
import json
import math
import os
import re
import sqlite3
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import rules
from migrations import Migrator, connect

DAY = 86400
HOLD_DAYS = 30
MILESTONES = (3, 5, 10, 20, 50)
STREAKS = (2, 3, 6, 12)
SEASONS = {"spring": ("03", "04", "05"), "summer": ("06", "07", "08"), "autumn": ("09", "10", "11"), "winter": ("12", "01", "02")}
COUNTED_STATUS = {"paid", "partially_refunded", "refunded"}  # Shopify financial_status values that mean money was captured
MAX_CENTS = 10_000_000 * 100          # V8.6: any single amount above $10M is treated as corrupt input
PAYMENT_KINDS = {"sale", "capture"}   # transaction kinds that move money to the store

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


V3 = """
CREATE TABLE club_quarantine (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, topic TEXT NOT NULL, ref TEXT, event_id TEXT,
  reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')));
ALTER TABLE club_orders ADD COLUMN time_source TEXT
"""

MIGRATIONS = Migrator("club", [(1, "initial ledger", V1), (2, "member join month", _v2_members)])
# V8.6 data-integrity steps live on their own track so the V8.5 "club" schema numbers stay unchanged for rollback:
# a V8.5 build can still open the database (it ignores the extra table/column).
INTEGRITY = Migrator("club_integrity", [(1, "V8.6 quarantine + payment time source", V3)])

DEFAULTS = {
    "store_timezone": "America/Los_Angeles",   # owner to confirm (same default as rewards.py)
    "points_redemption_live": False,           # money value of points not approved -> OFF
    "redeem_catalog": {},                      # reward_id -> points; empty until the owner approves rewards
    "tier_thresholds": None,                   # e.g. {"gold": 400, "elite": 1200}; None = tiers off
    "store_currency": "USD",                   # V8.6: amounts in any other currency are quarantined
}
REWARD_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")
FULL_ENTRY = ("points", "cost_cents", "stock", "budget_cents", "campaign_id", "limit_per_member", "valid_from", "valid_to", "approved_by")
MAX_POINTS = 100_000


class Rejected(Exception):
    def __init__(self, code, message):
        super().__init__(code)
        self.code, self.message = code, message


class Quarantined(Rejected):
    """V8.6: the event is permanently invalid. It is written to club_quarantine and must not be retried blindly."""
    permanent = True


def cents(x):
    """V8.6: money -> integer cents via Decimal. Refuses negatives, NaN, infinity, bools, junk and absurd sizes."""
    if isinstance(x, bool) or x is None:
        raise Quarantined("bad_amount", "Amount missing or not a number.")
    try:
        d = Decimal(str(x).strip())
    except (InvalidOperation, ValueError):
        raise Quarantined("bad_amount", "Amount is not a number.") from None
    if not d.is_finite():
        raise Quarantined("bad_amount", "Amount is not finite.")
    if d < 0:
        raise Quarantined("negative_amount", "Amount is negative.")
    c = int((d * 100).to_integral_value(rounding="ROUND_HALF_UP"))
    if c > MAX_CENTS:
        raise Quarantined("amount_too_large", "Amount is out of range.")
    return c


def _qty(x):
    if isinstance(x, bool):
        raise Quarantined("bad_quantity", "Quantity is not a whole number.")
    try:
        q = int(str(x))
    except ValueError:
        raise Quarantined("bad_quantity", "Quantity is not a whole number.") from None
    if q < 0 or q > 10_000:
        raise Quarantined("bad_quantity", "Quantity is out of range.")
    return q


def parse_time(value):
    """ISO-8601 with an explicit offset (Shopify always sends one) -> UTC epoch seconds. Without offset -> None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return int(dt.timestamp())


def payment_time(order):
    """V8.6 (V85-01): when the money was actually captured. Returns (epoch, source) or (None, reason).
    1. "_paid_at": already normalised by our own backfill/adapter code (epoch seconds);
    2. the latest successful sale/capture transaction in the payload (what Shopify records as the payment);
    3. the order's processed_at, only for a fully paid order without payment terms (deferred/net terms orders are paid
       later than they were processed). The exact Shopify field mapping is re-checked on the unpublished staging store.
    """
    if order.get("_paid_at") not in (None, ""):
        try:
            return int(order["_paid_at"]), "normalised"
        except (TypeError, ValueError):
            return None, "bad_payment_time"
    tx = [t for t in order.get("transactions") or [] if isinstance(t, dict)
          and t.get("kind") in PAYMENT_KINDS and t.get("status") == "success" and not t.get("test")]
    times = [parse_time(t.get("processed_at") or t.get("created_at")) for t in tx]
    if tx:
        if any(t is None for t in times):
            return None, "bad_payment_time"
        return max(times), "transaction"
    if order.get("payment_terms"):
        return None, "payment_terms_without_transaction"
    if "processed_at" in order:
        t = parse_time(order.get("processed_at"))
        return (t, "order_processed_at") if t is not None else (None, "bad_payment_time")
    return None, "no_payment_time"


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


def _net_product_cents_checked(order):
    total = 0
    for li in order.get("line_items") or []:
        if not isinstance(li, dict):
            raise Quarantined("bad_line_item", "Line item is not an object.")
        if li.get("gift_card"):
            continue
        gross = cents(li.get("price", 0)) * _qty(li.get("quantity", 0))
        disc = sum(cents(d.get("amount", 0)) for d in li.get("discount_allocations", []) or [])
        if disc > gross:
            raise Quarantined("discount_above_price", "Discount larger than the line price.")
        total += gross - disc
    if total > MAX_CENTS:
        raise Quarantined("amount_too_large", "Amount is out of range.")
    return total


def refund_product_cents(refund):
    """Product part of a refund (refund_line_items subtotal, gift cards excluded), validated."""
    items = refund.get("refund_line_items", []) or []
    if not isinstance(items, list):
        raise Quarantined("bad_refund", "refund_line_items is not a list.")
    return sum(cents(x.get("subtotal", 0)) for x in items if isinstance(x, dict) and not (x.get("line_item") or {}).get("gift_card"))


class Club:
    def __init__(self, path, clock=time.time, env=None):
        self.path, self.clock = path, clock
        self.env = env or os.environ.get("ARDORA_ENV", "development")   # "production" = strict payment time + catalog
        db = connect(path)
        MIGRATIONS.apply(db, clock=clock)
        INTEGRITY.apply(db, clock=clock)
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

    def validate_setting(self, key, value, db=None):
        """V8.6 (V85-07): every owner setting is checked BEFORE it is stored or proposed. Raises Rejected."""
        if key not in DEFAULTS:
            raise Rejected("unknown_setting", "Unknown setting.")
        if key == "store_timezone":
            try:
                ZoneInfo(str(value))
            except Exception:
                raise Rejected("bad_timezone", "Unknown time zone.") from None
        elif key == "store_currency":
            if not (isinstance(value, str) and re.fullmatch(r"[A-Z]{3}", value)):
                raise Rejected("bad_currency", "Currency must be a 3-letter ISO code.")
        elif key == "points_redemption_live":
            if not isinstance(value, bool):
                raise Rejected("bad_value", "points_redemption_live must be true or false.")
        elif key == "tier_thresholds":
            if value is not None:
                if not isinstance(value, dict) or not value:
                    raise Rejected("bad_tiers", "Tier thresholds must be a non-empty map or null.")
                for name, need in value.items():
                    if not REWARD_ID.match(str(name)) or isinstance(need, bool) or not isinstance(need, int) or not 0 < need <= 10_000_000:
                        raise Rejected("bad_tiers", "Tier threshold %r is not valid." % (name,))
        elif key == "redeem_catalog":
            if not isinstance(value, dict):
                raise Rejected("bad_catalog", "The reward catalog must be a map.")
            for rid, entry in value.items():
                self._validate_entry(rid, entry)
        return value

    def _validate_entry(self, rid, entry):
        if not isinstance(rid, str) or not REWARD_ID.match(rid):
            raise Rejected("bad_catalog", "Reward id %r is not valid." % (rid,))
        if isinstance(entry, dict):
            unknown = set(entry) - set(FULL_ENTRY)
            if unknown:
                raise Rejected("bad_catalog", "Unknown field(s) for %s: %s" % (rid, ", ".join(sorted(unknown))))
            pts = entry.get("points")
        else:
            pts = entry
        if isinstance(pts, bool) or not isinstance(pts, int) or not 0 < pts <= MAX_POINTS:
            raise Rejected("bad_catalog", "Points for %s must be a whole number between 1 and %d." % (rid, MAX_POINTS))
        if isinstance(entry, dict):
            for f in ("cost_cents", "stock", "budget_cents", "limit_per_member"):
                v = entry.get(f)
                if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > MAX_CENTS):
                    raise Rejected("bad_catalog", "%s for %s must be a whole number >= 0." % (f, rid))
            for f in ("valid_from", "valid_to"):
                v = entry.get(f)
                if v is not None and parse_time(v) is None:
                    raise Rejected("bad_catalog", "%s for %s must be an ISO date-time with offset." % (f, rid))
            if entry.get("valid_from") and entry.get("valid_to") and parse_time(entry["valid_from"]) >= parse_time(entry["valid_to"]):
                raise Rejected("bad_catalog", "valid_to must be after valid_from for %s." % rid)
            if entry.get("campaign_id") is not None and not REWARD_ID.match(str(entry["campaign_id"])):
                raise Rejected("bad_catalog", "campaign_id for %s is not valid." % rid)

    def _activation_problems(self, catalog):
        """What stops redemption from going live. Development accepts points-only demo entries; production needs the
        full approved entry (cost, stock, budget, campaign, limit, validity window, approver)."""
        if not catalog:
            return ["catalog_empty"]
        if self.env != "production":
            return []
        out = []
        for rid, e in catalog.items():
            if not isinstance(e, dict) or any(e.get(f) in (None, "") for f in FULL_ENTRY):
                out.append("incomplete:%s" % rid)
        return out

    def set_setting(self, key, value, actor):
        self.validate_setting(key, value)

        def tx(db):
            if key == "points_redemption_live" and value is True:
                problems = self._activation_problems(self.setting("redeem_catalog", db))
                if problems:   # V8.6: the catalog is set (and validated) first, then redemption can be switched on
                    raise Rejected("activation_refused", "Redemption can't go live: " + ", ".join(problems))
            if key == "redeem_catalog" and self.setting("points_redemption_live", db):
                problems = self._activation_problems(value)
                if problems:
                    raise Rejected("activation_refused", "Catalog can't replace the live one: " + ", ".join(problems))
            db.execute("INSERT OR REPLACE INTO club_settings VALUES (?,?,?,?)", (key, json.dumps(value), self._now(), actor))
        self._run(tx)

    def _quarantine(self, topic, ref, event_id, reason):
        """Written in its own transaction so it survives the rollback of the refused event."""
        self._run(lambda db: db.execute("INSERT INTO club_quarantine(at,topic,ref,event_id,reason) VALUES (?,?,?,?,?)",
                                        (self._now(), topic, None if ref is None else str(ref)[:64], event_id, reason[:80])))

    def quarantine(self, status="open"):
        rows = self._read(lambda db: db.execute("SELECT id, at, topic, ref, event_id, reason FROM club_quarantine WHERE status=? ORDER BY id",
                                                (status,)).fetchall())
        return [dict(zip(("id", "at", "topic", "ref", "event_id", "reason"), r)) for r in rows]

    def _guard(self, topic, ref, event_id, fn):
        try:
            return self._run(fn)
        except Quarantined as q:
            self._quarantine(topic, ref, event_id, q.code)
            raise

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
    def _check_currency(self, db, payload):
        cur = payload.get("currency") or (payload.get("presentment_currency") if payload.get("currency") is None else None)
        if cur is not None and cur != self.setting("store_currency", db):
            raise Quarantined("wrong_currency", "Currency differs from the store currency.")

    def _register_snapshot_refunds(self, db, oid, order):
        """Refunds embedded in an order payload (orders/paid, orders/updated) are stored by refund id, so the same refund
        arriving later as refunds/create is recognised and counted once."""
        for rf in order.get("refunds") or []:
            if not isinstance(rf, dict) or rf.get("id") in (None, ""):
                continue
            rid = str(rf["id"])
            if db.execute("SELECT 1 FROM club_refunds WHERE refund_id=?", (rid,)).fetchone():
                continue
            db.execute("INSERT INTO club_refunds VALUES (?,?,?,?,0)", (rid, oid, refund_product_cents(rf), self._now()))

    def order_paid(self, order, event_id=None):
        """orders/paid. Returns points earned (0 for duplicates, guests, test orders, unpaid, cancelled, fully refunded).
        Raises Quarantined (and records it) for invalid amounts, a wrong currency or, in production, no payment time."""
        oid_ref = order.get("id") if isinstance(order, dict) else None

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
            fin = order.get("financial_status")
            if fin not in COUNTED_STATUS:
                return {"status": "not_paid", "points": 0}
            row = db.execute("SELECT state FROM club_orders WHERE order_id=?", (oid,)).fetchone()
            if row:
                return {"status": "duplicate_order" if row[0] == "paid" else "already_cancelled", "points": 0}
            self._check_currency(db, order)
            net = _net_product_cents_checked(order)
            paid_at, source = payment_time(order)
            if paid_at is None:
                if self.env == "production" or source != "no_payment_time":
                    raise Quarantined("unknown_payment_time", "Payment time unknown (%s)." % source)
                paid_at, source = self._now(), "server_clock_dev"
            if paid_at > self._now() + 300:
                raise Rejected("future_order", "Order time is in the future.")
            month = self.month_of(paid_at, db)
            if order.get("cancelled_at") or fin == "voided":
                db.execute("INSERT INTO club_orders VALUES (?,?,?,?,?,?,?,?,?)", (oid, cid, paid_at, month, net, 0, "cancelled", self._now(), source))
                return {"status": "already_cancelled", "points": 0}
            db.execute("INSERT INTO club_orders VALUES (?,?,?,?,?,?,?,?,?)", (oid, cid, paid_at, month, net, 0, "paid", self._now(), source))
            pts = self._points(net, 0, "paid")
            self._ledger(db, cid, "earn", oid, pts, oid, paid_at + HOLD_DAYS * DAY, "1 point per $1 net product spend")
            # refunds in the snapshot + refunds that arrived before this order (out-of-order webhooks)
            self._register_snapshot_refunds(db, oid, order)
            for rid, amt in db.execute("SELECT refund_id, amount_cents FROM club_refunds WHERE order_id=? AND applied=0 ORDER BY at", (oid,)).fetchall():
                self._apply_refund(db, oid, rid, amt)
            if fin == "refunded":   # fully refunded snapshot, refund details missing or smaller: settle to zero
                self._settle_full_refund(db, oid, "snapshot:%s" % oid)
            got = db.execute("SELECT net_cents, refunded_cents, state FROM club_orders WHERE order_id=?", (oid,)).fetchone()
            final = self._points(*got)
            if final > 0:
                db.execute("INSERT OR IGNORE INTO club_members VALUES (?,?,?)", (cid, paid_at, month))
            full = got[0] > 0 and got[1] >= got[0]
            return {"status": "fully_refunded" if full else "earned", "points": 0 if full else pts, "after_refunds": final, "paid_at": paid_at, "time_source": source}
        return self._guard("orders/paid", oid_ref, event_id, tx)

    def _settle_full_refund(self, db, oid, ref):
        cid, net, refd, state = db.execute("SELECT customer_id, net_cents, refunded_cents, state FROM club_orders WHERE order_id=?", (oid,)).fetchone()
        if state != "paid" or refd >= net:
            return 0
        before = self._points(net, refd, state)
        db.execute("UPDATE club_orders SET refunded_cents=?, updated_at=? WHERE order_id=?", (net, self._now(), oid))
        if before:
            self._ledger(db, cid, "adjust", ref, -before, oid, None, "Order fully refunded")
        return -before

    def _apply_refund(self, db, oid, rid, amount_cents):
        cid, net, ref, state = db.execute("SELECT customer_id, net_cents, refunded_cents, state FROM club_orders WHERE order_id=?", (oid,)).fetchone()
        if state != "paid":
            db.execute("UPDATE club_refunds SET applied=1 WHERE refund_id=?", (rid,))
            return 0
        if amount_cents < 0:   # cannot happen after cents(); kept as a hard stop: a refund never adds points
            raise Quarantined("negative_amount", "Refund amount is negative.")
        before = self._points(net, ref, state)
        if ref + amount_cents > net:   # V8.6: over-refund is capped at the order's product amount and flagged for review
            db.execute("INSERT INTO club_quarantine(at,topic,ref,event_id,reason,status) VALUES (?,?,?,?,?,?)",
                       (self._now(), "refunds/create", rid, None, "over_refund_capped", "open"))
        new_ref = min(net, ref + amount_cents)
        db.execute("UPDATE club_orders SET refunded_cents=?, updated_at=? WHERE order_id=?", (new_ref, self._now(), oid))
        db.execute("UPDATE club_refunds SET applied=1 WHERE refund_id=?", (rid,))
        delta = self._points(net, new_ref, state) - before
        assert delta <= 0, "a refund can never add points"  # nosec B101 - invariant, also covered by tests
        self._ledger(db, cid, "adjust", rid, delta, oid, None, "Refund of $%.2f" % (amount_cents / 100))
        return delta

    def refund_created(self, refund, event_id=None):
        """refunds/create. Only product amounts count: refund_line_items subtotal (after discounts). Shipping/tax refunds
        never had points. A refund for an order we have not seen yet is parked and applied when orders/paid arrives.
        V8.6: amounts are validated (Decimal, no negatives/NaN/inf/overflow), the refund currency must be the store's."""
        def tx(db):
            if self._seen(db, event_id, "refunds/create"):
                return {"status": "duplicate_delivery", "points": 0}
            rid_raw = refund.get("id") or event_id
            if not rid_raw:
                raise Rejected("bad_refund", "Refund without an id.")
            rid, oid = str(rid_raw), str(refund["order_id"])
            if db.execute("SELECT 1 FROM club_refunds WHERE refund_id=?", (rid,)).fetchone():
                return {"status": "duplicate_refund", "points": 0}
            for t in refund.get("transactions") or []:
                if isinstance(t, dict):
                    self._check_currency(db, t)
            amt = refund_product_cents(refund)
            db.execute("INSERT INTO club_refunds VALUES (?,?,?,?,0)", (rid, oid, amt, self._now()))
            if not db.execute("SELECT 1 FROM club_orders WHERE order_id=?", (oid,)).fetchone():
                return {"status": "parked", "points": 0}
            return {"status": "applied", "points": self._apply_refund(db, oid, rid, amt)}
        return self._guard("refunds/create", refund.get("id") if isinstance(refund, dict) else None, event_id, tx)

    def order_updated(self, order, event_id=None):
        """V8.6 orders/updated: reconciles what a lost notification would have told us. Never adds points:
        a cancel/void reverses, a fully refunded status settles to zero, embedded refunds are applied once by id."""
        def tx(db):
            if self._seen(db, event_id, "orders/updated"):
                return {"status": "duplicate_delivery", "points": 0}
            oid = str(order["id"])
            row = db.execute("SELECT state FROM club_orders WHERE order_id=?", (oid,)).fetchone()
            if not row:
                return {"status": "unknown_order", "points": 0}   # orders/paid creates the row; nothing to reconcile yet
            if row[0] != "paid":
                return {"status": "already_cancelled", "points": 0}
            self._check_currency(db, order)
            delta = 0
            self._register_snapshot_refunds(db, oid, order)
            for rid, amt in db.execute("SELECT refund_id, amount_cents FROM club_refunds WHERE order_id=? AND applied=0 ORDER BY at", (oid,)).fetchall():
                delta += self._apply_refund(db, oid, rid, amt)
            fin = order.get("financial_status")
            if order.get("cancelled_at") or fin == "voided":
                cid, net, ref, state = db.execute("SELECT customer_id, net_cents, refunded_cents, state FROM club_orders WHERE order_id=?", (oid,)).fetchone()
                before = self._points(net, ref, state)
                db.execute("UPDATE club_orders SET state='cancelled', updated_at=? WHERE order_id=?", (self._now(), oid))
                self._ledger(db, cid, "reverse", "upd:%s" % (event_id or oid), -before, oid, None, "Order cancelled (orders/updated)")
                return {"status": "reversed", "points": delta - before}
            if fin == "refunded":
                delta += self._settle_full_refund(db, oid, "upd:%s" % (event_id or oid))
            return {"status": "reconciled", "points": delta}
        return self._guard("orders/updated", order.get("id") if isinstance(order, dict) else None, event_id, tx)

    def order_cancelled(self, order, event_id=None):
        def tx(db):
            if self._seen(db, event_id, "orders/cancelled"):
                return {"status": "duplicate_delivery", "points": 0}
            oid = str(order["id"])
            row = db.execute("SELECT customer_id, net_cents, refunded_cents, state FROM club_orders WHERE order_id=?", (oid,)).fetchone()
            if row is None:  # cancel before paid (out of order): remember it so a late orders/paid never earns
                cust = order.get("customer")
                cid = str(cust["id"]) if isinstance(cust, dict) and cust.get("id") else "unknown"
                db.execute("INSERT INTO club_orders VALUES (?,?,?,?,?,?,?,?,?)", (oid, cid, None, None, 0, 0, "cancelled_before_paid", self._now(), None))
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
            entry = catalog[reward_id]
            self._validate_entry(reward_id, entry)          # V8.6: a stored catalog is re-checked before use
            if self._activation_problems(catalog) and self.env == "production":
                raise Rejected("redemption_off", "Points can't be redeemed yet.")
            cost = int(entry["points"] if isinstance(entry, dict) else entry)
            if isinstance(entry, dict):
                now = self._now()
                if entry.get("valid_from") and now < parse_time(entry["valid_from"]) or entry.get("valid_to") and now >= parse_time(entry["valid_to"]):
                    raise Rejected("unknown_reward", "This reward isn't available.")
                used = db.execute("SELECT COUNT(*) FROM club_redemptions WHERE reward_id=? AND status='active'", (reward_id,)).fetchone()[0]
                if entry.get("stock") is not None and used >= entry["stock"]:
                    raise Rejected("out_of_stock", "This reward has run out.")
                if entry.get("budget_cents") is not None and entry.get("cost_cents") is not None and (used + 1) * entry["cost_cents"] > entry["budget_cents"]:
                    raise Rejected("out_of_stock", "This reward has run out.")
                mine = db.execute("SELECT COUNT(*) FROM club_redemptions WHERE reward_id=? AND customer_id=? AND status='active'", (reward_id, cid)).fetchone()[0]
                if entry.get("limit_per_member") is not None and mine >= entry["limit_per_member"]:
                    raise Rejected("limit_reached", "You've already redeemed this reward.")
            if self._balances(db, cid)["available"] < cost:
                raise Rejected("not_enough_points", "Not enough available points.")
            n = db.execute("SELECT COUNT(*) FROM club_redemptions").fetchone()[0] + 1
            rid = "RDM-%06d" % n
            db.execute("INSERT INTO club_redemptions VALUES (?,?,?,?,?,?,?)", (rid, cid, reward_id, cost, self._now(), "active", idempotency_key))
            self._ledger(db, cid, "redeem", rid, -cost, None, None, "Redeemed " + reward_id)
            # V8.6: a redemption is a points hold only. No discount, stock or parcel exists until the fulfilment step
            # reserves it (outbox + reconciliation); the member sees "being prepared", never "on its way".
            return {"id": rid, "duplicate": False, "points": cost, "fulfilment": "not_reserved"}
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
            iv = src.execute("SELECT MAX(version) FROM schema_migrations WHERE module='club_integrity'").fetchone()[0] or 0
            if iv > len(INTEGRITY.steps):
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
            INTEGRITY.apply(db, clock=self.clock)
        finally:
            db.close()
        return True

    # ------------------------------------------------------------------ V8.6 privacy (called by privacy.PrivacyRouter)
    CUSTOMER_TABLES = ("club_orders", "club_ledger", "club_redemptions", "club_badges", "club_members")

    def export_customer(self, customer_id):
        cid = str(customer_id)

        def q(db):
            out = {}
            for t in self.CUSTOMER_TABLES:
                cur = db.execute("SELECT * FROM %s WHERE customer_id=?" % t, (cid,))  # nosec B608 - fixed table names
                names = [c[0] for c in cur.description]
                out[t] = [dict(zip(names, r)) for r in cur.fetchall()]
            oids = [o["order_id"] for o in out["club_orders"]]
            out["club_refunds"] = [dict(zip(("refund_id", "order_id", "amount_cents", "at"), r)) for r in db.execute(
                "SELECT refund_id, order_id, amount_cents, at FROM club_refunds WHERE order_id IN (%s)" % ",".join("?" * len(oids)), oids)] if oids else []  # nosec B608
            return out
        return self._read(q)

    def redact_customer(self, customer_id):
        """customers/redact. Badges, membership month and redemptions' link to the person are removed; order and ledger
        rows needed to keep the points liability and audit totals right are kept under a random tombstone id that
        cannot be traced back (DRAFT retention basis, lawyer to confirm). Idempotent."""
        import secrets
        cid = str(customer_id)
        tomb = "redacted-" + secrets.token_hex(8)

        def tx(db):
            n = 0
            for t in ("club_badges", "club_members"):
                n += db.execute("DELETE FROM %s WHERE customer_id=?" % t, (cid,)).rowcount  # nosec B608
            for t in ("club_orders", "club_ledger", "club_redemptions"):
                n += db.execute("UPDATE %s SET customer_id=? WHERE customer_id=?" % t, (tomb, cid)).rowcount  # nosec B608
            db.execute("UPDATE club_redemptions SET idempotency_key=NULL WHERE customer_id=?", (tomb,))
            return n
        return self._run(tx)

    def shop_redact(self):
        """shop/redact (48 h after uninstall): every member row goes; settings and schema stay for a reinstall."""
        def tx(db):
            n = 0
            for t in self.CUSTOMER_TABLES + ("club_refunds", "club_events", "club_quarantine"):
                n += db.execute("DELETE FROM %s" % t).rowcount  # nosec B608 - fixed table names
            return n
        return self._run(tx)

    # ------------------------------------------------------------------ owner view
    def liability(self):
        """Outstanding points (pending + available) across all members and what they would cost at the approved rate
        (V9.1: 100 points = $2). Redemption itself stays off until the owner decides how points are spent."""
        def q(db):
            cids = [r[0] for r in db.execute("SELECT DISTINCT customer_id FROM club_orders WHERE state='paid'")]
            tot = {"members": len(cids), "pending": 0, "available": 0, "owed": 0}
            for cid in cids:
                b = self._balances(db, cid)
                tot["pending"] += b["pending"]
                tot["available"] += b["available"]
                tot["owed"] += b["owed"]
            tot["value_usd"] = "%.2f" % (rules.points_value_cents(tot["pending"] + tot["available"]) / 100)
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
