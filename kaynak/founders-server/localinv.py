"""V9.1 Local Inventory (local simulation, development only).

Ardora's OWN physical stock in Orange County (products bought in bulk and held locally), managed by hand from the
owner panel. Same rules as web/localinv.js (browser demo); fixtures/local_vectors.json runs through both.

Strict separation from Selfnamed:
  * local SKUs must look like ``L-A5857``; any SKU of the Selfnamed catalog (ops_products sku / source_sku) and any
    SKU without the ``L-`` prefix is refused, for items and for sale lines;
  * own tables (li_items, li_movements, li_sales) with a CHECK on the prefix; ops_products (Selfnamed catalog,
    its stock field) is only read to learn which SKUs to refuse, never written;
  * no Shopify, Selfnamed, courier, payment or email call exists in this module.

V9.0 (independent audit F01, F02, F03, F05, F06, F07):
  * value ledger: every movement stores the change in stock value, the value after it and the price of that day. Reports
    read only those dated rows, so a past report never changes after a later purchase, price edit or refund;
  * weighted average cost on the exact stock value; a refund puts units back at the cost they were sold with, the same
    number the report reverses. Partial refunds share net price, cost and tax with cumulative rounding (sums stay exact);
  * request_id is required for every change: same id + same content returns the first answer, other content is refused;
  * sale states: open (offer, holds nothing) -> reserved (time limited) -> paid (held until handover) -> completed ->
    partially_refunded / refunded, or cancelled. Free stock = on hand minus what other customers were promised;
  * reports: tax collected / refunded / net with one row per sale and refund, net breakdowns by product, delivery,
    payment and day, stock value roll-forward, and a reconciliation block that checks that all of them agree;
  * refunds keep who, when and the (redacted) reason; Shopify orders are unique by order id.

V9.1:
  * lots: every unit belongs to a lot (lot number + expiry). Sales take the lot that expires first; expired and recalled lots
    can't be sold or promised; a recall blocks a lot at once and lists the sales it went to; refunds go back to their lot.
    Cost stays the weighted average of the product, so lots never change a profit figure;
  * a sale can belong to a member (localmember.py) and then earns the same rights as an online order;
  * a stock budget shows how much of the approved starting amount is spent (it warns, it does not block).

Not built yet: delivery before payment.

Money is integer cents, rounding half away from zero (profit.div_round).
"""
import hashlib
import json
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

import profit as PF
from localerrors import Conflict, E, NeedsOwner  # noqa: F401 - re-exported for callers and tests
from localmember import LocalMember
from migrations import Migrator
from opsadmin import OpsError, redact

SKU_RE = re.compile(r"^L-[A-Z0-9][A-Z0-9-]{1,19}$")
REF_RE = re.compile(r"^[A-Z0-9]{3,12}$")
SALE_REF_RE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
METHODS = ("pickup", "hand", "uber")
PAYMENTS = {"cash": (0, 0), "card": (2600, 10), "link": (2900, 30)}   # milli-percent, fixed cents (Shopify Basic US 2026)
MILE_TENTH_MILLICENTS = 725                                         # IRS 2026: 72.5 cents per mile
DECREASE_REASONS = ("damaged", "tester", "lost", "expired", "recalled", "gift", "other")
CHOSEN_REASONS = ("tester", "gift", "other")                        # a free choice, so never out of units promised to a customer
MAX_QTY, MAX_LINES, DEFAULT_LOW, DEFAULT_PACKAGING = 10000, 20, 3, "1.50"
DEFAULT_HOLD, MAX_HOLD = 48, 168                                    # reservation hours (draft, owner decision)
REQUEST_RE = re.compile(r"^[A-Za-z0-9._:-]{8,80}$")
SOLD = ("completed", "partially_refunded", "refunded")
LEDGER = {"receive": "received", "sale": "sold", "return": "returned", "decrease": "written_off", "correct": "corrected",
          "revalue": "revalued", "price": "revalued"}
EXPIRY_WARN_DAYS = 60                                               # "expiring soon" (draft, owner decision)
STOCK_BUDGET = "500.00"                                             # approved starting stock plan (2026-12-22)
NO_LOT = ""                                                         # units whose lot number was not recorded
PROFIT_NOTE = ("Order contribution: sales minus product cost, payment fees, packaging and delivery. Fixed costs, marketing, labour, "
               "rewards and stock written off are not in it.")
TZ = ZoneInfo("America/Los_Angeles")

V1 = """
CREATE TABLE li_items (shop TEXT NOT NULL, sku TEXT NOT NULL CHECK (sku LIKE 'L-%'), name TEXT NOT NULL, ref_sku TEXT,
  unit_cost INTEGER NOT NULL CHECK (unit_cost >= 0), price INTEGER NOT NULL CHECK (price > 0),
  low_stock INTEGER NOT NULL CHECK (low_stock >= 0), on_hand INTEGER NOT NULL CHECK (on_hand >= 0),
  active INTEGER NOT NULL DEFAULT 1, version INTEGER NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
  pos INTEGER NOT NULL, PRIMARY KEY (shop, sku));
CREATE TABLE li_movements (id INTEGER PRIMARY KEY AUTOINCREMENT, shop TEXT NOT NULL, sku TEXT NOT NULL CHECK (sku LIKE 'L-%'),
  kind TEXT NOT NULL CHECK (kind IN ('receive','decrease','correct','sale','return')), qty INTEGER NOT NULL,
  on_hand_after INTEGER NOT NULL CHECK (on_hand_after >= 0), unit_cost INTEGER, batch TEXT, reason TEXT, ref TEXT,
  actor TEXT NOT NULL, at INTEGER NOT NULL, local_date TEXT NOT NULL);
CREATE INDEX li_movements_sku ON li_movements(shop, sku);
CREATE TABLE li_sales (shop TEXT NOT NULL, sale_id TEXT NOT NULL, seq INTEGER NOT NULL, ref TEXT, status TEXT NOT NULL
  CHECK (status IN ('open','completed','cancelled','refunded')), version INTEGER NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY (shop, sale_id));
CREATE UNIQUE INDEX li_sales_ref ON li_sales(shop, ref) WHERE ref IS NOT NULL;
"""
TRIGGERS = (
    "CREATE TRIGGER li_movements_no_update BEFORE UPDATE ON li_movements BEGIN SELECT RAISE(ABORT, 'movements are append-only'); END",
    "CREATE TRIGGER li_movements_no_delete BEFORE DELETE ON li_movements BEGIN SELECT RAISE(ABORT, 'movements are append-only'); END",
)


def _v1(db):
    for stmt in [s for s in V1.split(";") if s.strip()]:
        db.execute(stmt)
    for t in TRIGGERS:
        db.execute(t)


V2_MOVES = """
CREATE TABLE li_movements_v90 (id INTEGER PRIMARY KEY AUTOINCREMENT, shop TEXT NOT NULL, sku TEXT NOT NULL CHECK (sku LIKE 'L-%'),
  kind TEXT NOT NULL CHECK (kind IN ('receive','decrease','correct','sale','return','revalue','price')), qty INTEGER NOT NULL,
  on_hand_after INTEGER NOT NULL CHECK (on_hand_after >= 0), unit_cost INTEGER, batch TEXT, reason TEXT, ref TEXT,
  actor TEXT NOT NULL, at INTEGER NOT NULL, local_date TEXT NOT NULL, value_delta INTEGER NOT NULL,
  value_after INTEGER NOT NULL CHECK (value_after >= 0), price INTEGER NOT NULL, estimated INTEGER NOT NULL DEFAULT 0)"""
V2_SALES = """
CREATE TABLE li_sales_v90 (shop TEXT NOT NULL, sale_id TEXT NOT NULL, seq INTEGER NOT NULL, ref TEXT, status TEXT NOT NULL
  CHECK (status IN ('open','reserved','completed','partially_refunded','refunded','cancelled')), version INTEGER NOT NULL,
  data TEXT NOT NULL, shopify_order_id TEXT, PRIMARY KEY (shop, sale_id))"""
V2_REST = """
CREATE UNIQUE INDEX li_sales_ref ON li_sales(shop, ref) WHERE ref IS NOT NULL;
CREATE UNIQUE INDEX li_sales_shopify ON li_sales(shop, shopify_order_id) WHERE shopify_order_id IS NOT NULL;
CREATE INDEX li_movements_sku ON li_movements(shop, sku);
CREATE TABLE li_requests (shop TEXT NOT NULL, request_id TEXT NOT NULL, action TEXT NOT NULL, payload_hash TEXT NOT NULL,
  response TEXT NOT NULL, actor TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY (shop, request_id))"""


def _v2(db):
    """V9.0: value ledger, separate sale states, request ids. V8.9 rows are kept; values that V8.9 never stored are
    rebuilt from its movements and marked estimated=1, and one 'revalue' row makes each SKU end at its V8.9 book value."""
    db.execute("ALTER TABLE li_items ADD COLUMN value INTEGER NOT NULL DEFAULT 0 CHECK (value >= 0)")
    db.execute(V2_MOVES)
    db.execute(V2_SALES)
    sold, book = {}, {}
    for shop, sid, seq, ref, status, version, raw in db.execute(
            "SELECT shop,sale_id,seq,ref,status,version,data FROM li_sales ORDER BY shop,seq").fetchall():
        s = upgrade_v89_sale(json.loads(raw))
        for ln in s["lines"]:
            sold[(shop, sid, ln["sku"])] = ln["cost_total"]
        db.execute("INSERT INTO li_sales_v90(shop,sale_id,seq,ref,status,version,data,shopify_order_id) VALUES (?,?,?,?,?,?,?,NULL)",
                   (shop, sid, seq, ref, s["status"], version, json.dumps(s, sort_keys=True)))
    items = db.execute("SELECT shop,sku,unit_cost,price,on_hand,updated_at FROM li_items").fetchall()
    for shop, sku, cost, price, on_hand, updated in items:
        value = units = avg = 0
        for r in db.execute("SELECT id,kind,qty,on_hand_after,unit_cost,batch,reason,ref,actor,at,local_date FROM li_movements "
                            "WHERE shop=? AND sku=? ORDER BY id", (shop, sku)).fetchall():
            mid, kind, qty, after, ucost, batch, reason, ref, actor, at, day = r
            if kind in ("sale", "return") and (shop, ref, sku) in sold:
                delta = sold[(shop, ref, sku)] * (1 if qty > 0 else -1)
            elif qty >= 0:
                delta = qty * (avg if ucost is None else ucost)
            else:
                delta = -value if -qty == units else -div_round(value * -qty, units)
            delta = max(delta, -value)
            value, units = value + delta, after
            avg = div_round(value, units) if units else avg
            db.execute("INSERT INTO li_movements_v90(id,shop,sku,kind,qty,on_hand_after,unit_cost,batch,reason,ref,actor,at,local_date,"
                       "value_delta,value_after,price,estimated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                       (mid, shop, sku, kind, qty, after, ucost, batch, reason, ref, actor, at, day, delta, value, price))
        db.execute("UPDATE li_items SET value=? WHERE shop=? AND sku=?", (on_hand * cost, shop, sku))
        book[(shop, sku)] = (value, on_hand * cost, cost, price, on_hand, updated)
    for (shop, sku), (value, target, cost, price, on_hand, updated) in book.items():
        if value != target:
            db.execute("INSERT INTO li_movements_v90(shop,sku,kind,qty,on_hand_after,unit_cost,reason,actor,at,local_date,value_delta,"
                       "value_after,price,estimated) VALUES (?,?,'revalue',0,?,?,?,'migration',?,?,?,?,?,1)",
                       (shop, sku, on_hand, cost, "V9.0 migration: match V8.9 book value", updated, local_date(updated),
                        target - value, target, price))
    db.execute("DROP TABLE li_movements")
    db.execute("ALTER TABLE li_movements_v90 RENAME TO li_movements")
    db.execute("DROP TABLE li_sales")
    db.execute("ALTER TABLE li_sales_v90 RENAME TO li_sales")
    for stmt in V2_REST.split(";"):
        db.execute(stmt)
    for t in TRIGGERS:
        db.execute(t)


def upgrade_v89_sale(s):
    """V8.9 sale record -> V9.0 record. What V8.9 did not store (refund reason, who, refunded tax) is marked estimated."""
    share_discount(s)
    for ln in s["lines"]:
        ln["cost_total"] = None if ln["unit_cost"] is None else ln["qty"] * ln["unit_cost"]
        ln["refunded_qty"] = ln["qty"] if s["status"] == "refunded" else 0
    done = s["status"] in ("completed", "refunded")
    s["payment"].update({"status": "paid" if done else "unpaid", "paid_at": s["completed_at"], "ref": None})
    s["delivery"]["ref"] = None
    s.update({"reserved_until": None, "cancel": None, "shopify_order_id": None, "refunds": []})
    at, day, back = s.pop("refunded_at", None), s.pop("refund_local_date", None), s.pop("restocked", None)
    if s["status"] == "refunded":
        cost = sum(ln["cost_total"] for ln in s["lines"]) if back else 0
        s["refunds"].append({"id": s["id"] + "-R1", "at": at, "local_date": day, "actor": None, "reason": "not recorded by V8.9",
                             "lines": [{"sku": ln["sku"], "qty": ln["qty"], "restocked": bool(back), "amount": ln["net"],
                                        "cost": ln["cost_total"]} for ln in s["lines"]],
                             "items": s["items_net"], "delivery_fee": s["delivery"]["fee"], "tax": s["tax"], "payment_fee_returned": 0,
                             "delivery_cost_returned": 0, "cogs_reversed": cost, "estimated": True})
    return s


V3 = """
CREATE TABLE li_lots (shop TEXT NOT NULL, sku TEXT NOT NULL CHECK (sku LIKE 'L-%'), lot TEXT NOT NULL, expiry TEXT,
  status TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok','recalled')), qty INTEGER NOT NULL CHECK (qty >= 0),
  received_at INTEGER NOT NULL, recalled_at INTEGER, recall_reason TEXT, PRIMARY KEY (shop, sku, lot));
CREATE TABLE li_settings (shop TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (shop, key));
CREATE TABLE li_codes (shop TEXT NOT NULL, code_hash TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('member','claim')),
  customer_id TEXT, sale_id TEXT, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, used_at INTEGER, used_for TEXT,
  PRIMARY KEY (shop, code_hash));
CREATE TABLE li_code_fails (shop TEXT NOT NULL, who TEXT NOT NULL, at INTEGER NOT NULL);
CREATE TABLE li_events (id INTEGER PRIMARY KEY AUTOINCREMENT, shop TEXT NOT NULL, event_id TEXT NOT NULL UNIQUE, topic TEXT NOT NULL,
  body TEXT, created_at INTEGER NOT NULL, delivered_at INTEGER);
ALTER TABLE li_movements ADD COLUMN lots TEXT;
ALTER TABLE li_sales ADD COLUMN customer_id TEXT;
CREATE INDEX li_sales_customer ON li_sales(shop, customer_id) WHERE customer_id IS NOT NULL"""


def _v3(db):
    """V9.1: lots, member link, events. Older stock gets one lot per product: its batch when every receipt named the same
    one, otherwise "not recorded". Older sales keep an empty lot list (a recall report says so instead of guessing)."""
    for stmt in V3.split(";"):
        db.execute(stmt)
    for shop, sku, qty, at in db.execute("SELECT shop,sku,on_hand,updated_at FROM li_items WHERE on_hand>0").fetchall():
        names = {(r[0] or "").strip().upper() for r in db.execute(
            "SELECT batch FROM li_movements WHERE shop=? AND sku=? AND kind='receive'", (shop, sku))}
        db.execute("INSERT INTO li_lots(shop,sku,lot,qty,received_at) VALUES (?,?,?,?,?)",
                   (shop, sku, names.pop() if len(names) == 1 else NO_LOT, qty, at))
    for shop, sid, raw in db.execute("SELECT shop,sale_id,data FROM li_sales").fetchall():
        s = json.loads(raw)
        s.update({"customer": None, "linked_at": None, "linked_by": None})
        for ln in s["lines"]:
            ln["lots"] = []
        db.execute("UPDATE li_sales SET data=? WHERE shop=? AND sale_id=?", (json.dumps(s, sort_keys=True), shop, sid))


MIGRATIONS = Migrator("localinv", [(1, "V8.9 local inventory (own stock, separate from Selfnamed)", _v1),
                                   (2, "V9.0 value ledger, sale states, reservations, request ids", _v2),
                                   (3, "V9.1 lots, recall, member link, events for the shared modules", _v3)])


def div_round(n, d):
    return PF.div_round(n, d)


def fmt(c):
    return None if c is None else PF.fmt(c)


def bp(n, d):
    return fmt(div_round(n * 10000, d)) if d > 0 else None


def local_date(sec):
    return datetime.fromtimestamp(sec, TZ).strftime("%Y-%m-%d")


def valid_key(key):
    """Real calendar date (YYYY-MM-DD) or month (YYYY-MM), years 2000-2099."""
    y, m = int(key[:4]), int(key[5:7])
    if not (2000 <= y <= 2099 and 1 <= m <= 12):
        return False
    if len(key) == 7:
        return True
    days = [31, 29 if y % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return 1 <= int(key[8:10]) <= days


def parse_expiry(v):
    """YYYY-MM-DD, or YYYY-MM as printed on most cosmetics (good until the last day of that month)."""
    if _blank(v):
        return None
    if not isinstance(v, str) or not re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", v.strip()) or not valid_key(v.strip()):
        raise E("invalid_value", "expiry: YYYY-MM or YYYY-MM-DD", 422, {"expiry": "YYYY-MM or YYYY-MM-DD"})
    v = v.strip()
    if len(v) == 7:
        y, m = int(v[:4]), int(v[5:7])
        v += "-" + str([31, 29 if y % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return v


def _blank(v):
    return v is None or v == ""


def money(v, f, default=None):
    if _blank(v):
        if default is None:
            raise E("invalid_value", f + ": required", 422, {f: "required"})
        v = default
    try:
        return PF.money(v, f)
    except PF.ProfitError as e:
        raise E("invalid_value", str(e), 422, {f: e.message})


def qty_of(v, f, lo=1):
    if isinstance(v, str) and re.fullmatch(r"[0-9]+", v.strip()):
        v = int(v.strip())
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, bool) or not isinstance(v, int) or v < lo or v > MAX_QTY:
        raise E("invalid_value", f"{f}: whole number {lo}..{MAX_QTY}", 422, {f: f"whole number {lo}..{MAX_QTY}"})
    return v


def text(v, f, mx, required=False):
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise E("invalid_value", f + ": text expected", 422, {f: "text expected"})
    v = v.strip()
    if required and not v:
        raise E("invalid_value", f + ": required", 422, {f: "required"})
    if len(v) > mx:
        raise E("invalid_value", f"{f}: at most {mx} characters", 422, {f: "too long"})
    return v


def red(s):
    return redact(s) if s else s


def share_discount(s):
    """Net revenue per line: the order discount is spread by line value with cumulative rounding, so lines always add up."""
    cum = given = 0
    for ln in s["lines"]:
        gross = ln["qty"] * ln["unit_price"]
        cum += gross
        upto = div_round(s["discount"] * cum, s["subtotal"]) if s["subtotal"] else 0
        ln["net"] = gross - (upto - given)
        given = upto


def part(total, done, take, qty):
    """Share of `total` for the next `take` of `qty` units when `done` are already used (cumulative rounding, exact in sum)."""
    return div_round(total * (done + take), qty) - div_round(total * done, qty)


def out_value(it, q):
    """Cost that leaves stock with q units; the last unit takes whatever value is left, so no cent stays behind."""
    return it["value"] if q == it["on_hand"] else div_round(it["value"] * q, it["on_hand"])


class LocalInventory(LocalMember):
    """Local stock over an opsadmin.OpsStore (same database file, same staff tokens, roles and audit log)."""

    def __init__(self, store):
        self.s = store
        db = store._db()
        try:
            MIGRATIONS.apply(db, clock=store.clock)
        finally:
            db.close()

    # ------------------------------------------------------------------ plumbing
    @property
    def shop(self):
        return self.s.shop

    def _now(self):
        return self.s._now()

    def _who(self, token, perm, action, target):
        who = self.s.authenticate(token)
        self.s._require(who, perm, action, target)
        return who

    def _selfnamed(self, db):
        out = set()
        for sku, src in db.execute("SELECT sku, source_sku FROM ops_products WHERE shop=?", (self.shop,)):
            out.add(sku)
            out.add(src)
        return out

    def _sku(self, db, sku, f):
        if not isinstance(sku, str):
            raise E("invalid_sku", "SKU required", 422, {f: "required"})
        sku = sku.strip().upper()
        if sku in self._selfnamed(db):
            raise E("selfnamed_sku_refused", f"{sku} is a Selfnamed SKU; local stock uses its own L- SKUs", 422,
                    {f: "Selfnamed SKU refused"})
        if not SKU_RE.match(sku):
            raise E("not_local_sku", "local SKUs look like L-A5857 (L- + 2-20 letters/digits)", 422, {f: "must start with L-"})
        return sku

    def _item(self, db, sku):
        r = db.execute("SELECT sku,name,ref_sku,unit_cost,price,low_stock,on_hand,active,version,value,created_at FROM li_items "
                       "WHERE shop=? AND sku=?", (self.shop, sku)).fetchone()
        if not r:
            raise E("not_found", "unknown local SKU " + sku, 404)
        return {"sku": r[0], "name": r[1], "ref_sku": r[2], "unit_cost": r[3], "price": r[4], "low_stock": r[5],
                "on_hand": r[6], "active": bool(r[7]), "version": r[8], "value": r[9], "created_at": r[10]}

    # ------------------------------------------------------------------ lots
    def _today(self):
        return local_date(self._now())

    def _lots(self, db, sku):
        """All lots of a product, the one that expires first at the top, unknown expiry last."""
        keys = ("sku", "lot", "expiry", "status", "qty", "received_at", "recalled_at", "recall_reason")
        return [dict(zip(keys, r)) for r in db.execute(
            "SELECT sku,lot,expiry,status,qty,received_at,recalled_at,recall_reason FROM li_lots WHERE shop=? AND sku=? "
            "ORDER BY expiry IS NULL, expiry, rowid", (self.shop, sku))]

    def _sellable(self, lot):
        return lot["status"] == "ok" and (lot["expiry"] is None or lot["expiry"] >= self._today())

    def _good(self, db, sku):
        """Units that may be sold: not expired, not recalled."""
        return sum(x["qty"] for x in self._lots(db, sku) if self._sellable(x))

    def _put(self, db, sku, lot, qty):
        """Units into a lot (created when it is new)."""
        db.execute("INSERT INTO li_lots(shop,sku,lot,qty,received_at) VALUES (?,?,?,?,?) ON CONFLICT(shop,sku,lot) DO UPDATE SET "
                   "qty=qty+excluded.qty", (self.shop, sku, lot, qty, self._now()))
        return [{"lot": lot, "qty": qty}]

    def _take(self, db, lots, qty):
        """Units out of the given lots, in that order. The caller has checked that there are enough."""
        out = []
        for x in lots:
            n = min(qty, x["qty"])
            if n:
                db.execute("UPDATE li_lots SET qty=qty-? WHERE shop=? AND sku=? AND lot=?", (n, self.shop, x["sku"], x["lot"]))
                out.append({"lot": x["lot"], "qty": n})
                qty -= n
        if qty:
            raise RuntimeError("lots do not cover the stock")     # rolls the whole change back
        return out

    def _receive_lot(self, db, sku, lot, expiry, qty):
        """A delivery into a lot. The same lot number can't have two expiry dates, and a recalled lot takes nothing in."""
        if expiry is not None:
            if lot == NO_LOT:
                raise E("invalid_value", "an expiry date needs its lot number", 422, {"batch": "required with an expiry date"})
            if expiry < self._today():
                raise E("expired_lot", "this lot has already expired", 422, {"expiry": "in the past"})
        old = next((x for x in self._lots(db, sku) if x["lot"] == lot), None)
        if old and old["status"] == "recalled":
            raise E("lot_recalled", "this lot is recalled", 409, {"batch": "recalled"})
        if old and expiry is not None and old["expiry"] not in (None, expiry):
            raise E("lot_mismatch", "lot " + lot + " is recorded with expiry " + old["expiry"], 409, {"expiry": "differs"})
        got = self._put(db, sku, lot, qty)
        if expiry is not None:
            db.execute("UPDATE li_lots SET expiry=? WHERE shop=? AND sku=? AND lot=?", (expiry, self.shop, sku, lot))
        return got

    def _items(self, db):
        rows = db.execute("SELECT sku FROM li_items WHERE shop=? ORDER BY pos", (self.shop,)).fetchall()
        return [self._item(db, r[0]) for r in rows]

    def _save_item(self, db, it):
        db.execute("UPDATE li_items SET name=?, unit_cost=?, price=?, low_stock=?, on_hand=?, active=?, version=?, value=?, updated_at=? "
                   "WHERE shop=? AND sku=?", (it["name"], it["unit_cost"], it["price"], it["low_stock"], it["on_hand"],
                                              1 if it["active"] else 0, it["version"], it["value"], self._now(), self.shop, it["sku"]))

    def _move(self, db, who, it, kind, qty, delta, unit_cost=None, batch=None, reason=None, ref=None, lots=()):
        """Change stock and its book value together and write the matching ledger row (the item is saved by the caller)."""
        it["on_hand"] += qty
        it["value"] += delta
        if it["on_hand"] > 0:
            it["unit_cost"] = div_round(it["value"], it["on_hand"])
        t = self._now()
        row = {"sku": it["sku"], "kind": kind, "qty": qty, "on_hand_after": it["on_hand"], "unit_cost": unit_cost, "batch": batch,
               "reason": reason, "ref": ref, "actor": who[0], "at": t, "local_date": local_date(t), "value_delta": delta,
               "value_after": it["value"], "price": it["price"], "estimated": 0, "lots": json.dumps(list(lots)) if lots else None}
        cur = db.execute("INSERT INTO li_movements(shop,sku,kind,qty,on_hand_after,unit_cost,batch,reason,ref,actor,at,local_date,"
                         "value_delta,value_after,price,estimated,lots) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (self.shop,) + tuple(row.values()))
        return self._move_view(dict(row, id=cur.lastrowid))

    @staticmethod
    def _move_view(m):
        for k in ("unit_cost", "value_delta", "value_after", "price"):
            m[k] = fmt(m[k])
        m["estimated"] = bool(m["estimated"])
        m["lots"] = json.loads(m["lots"]) if m["lots"] else []
        return m

    def _reserved(self, db, skip=None):
        """Units promised to customers: paid sales until handover, unpaid reservations until reserved_until."""
        out, now = {}, self._now()
        for s in self._sales(db, "reserved"):
            if s["id"] != skip and self._holds(s, now):
                for ln in s["lines"]:
                    out[ln["sku"]] = out.get(ln["sku"], 0) + ln["qty"]
        return out

    @staticmethod
    def _holds(s, now):
        return s["status"] == "reserved" and (s["reserved_until"] is None or s["reserved_until"] > now)

    def _item_view(self, db, it, reserved):
        r, good = reserved.get(it["sku"], 0), self._good(db, it["sku"])
        return {"sku": it["sku"], "name": it["name"], "ref_sku": it["ref_sku"], "unit_cost": fmt(it["unit_cost"]),
                "price": fmt(it["price"]), "low_stock": it["low_stock"], "on_hand": it["on_hand"], "reserved": r,
                "blocked": it["on_hand"] - good, "available": good - r, "active": it["active"],
                "version": it["version"], "low": it["active"] and good <= it["low_stock"],
                "stock_value_cost": fmt(it["value"]), "stock_value_retail": fmt(it["on_hand"] * it["price"]),
                "unit_margin": fmt(it["price"] - it["unit_cost"])}

    @staticmethod
    def _version(obj, ev, what="item"):
        if ev is None or isinstance(ev, bool) or not isinstance(ev, (int, str)) or str(ev) != str(obj["version"]):
            raise E("stale", f"this {what} changed; reload", 409)

    def _write(self, who, action, target, request_id, payload, fn):
        """Every write runs here: one transaction holding the request id, the change and its audit row. The same id with
        the same content returns the stored answer and changes nothing; the same id with other content is refused."""
        def tx(db):
            if not isinstance(request_id, str) or not REQUEST_RE.match(request_id):
                raise E("request_id_required", "every change needs a request_id (8-80 letters, digits, . _ : -)", 422,
                        {"request_id": "required"})
            body = json.dumps([action, target, who[0], payload], sort_keys=True, default=str)
            digest = hashlib.sha256(body.encode()).hexdigest()
            old = db.execute("SELECT payload_hash, response FROM li_requests WHERE shop=? AND request_id=?",
                             (self.shop, request_id)).fetchone()
            if old:
                if old[0] != digest:
                    raise E("request_id_reused", "this request_id was already used for a different change", 409,
                            {"request_id": "already used"})
                self.s._audit(db, who, action, target, True, {"replayed": True})
                return json.loads(old[1])
            out = fn(db)
            db.execute("INSERT INTO li_requests(shop,request_id,action,payload_hash,response,actor,at) VALUES (?,?,?,?,?,?,?)",
                       (self.shop, request_id, action, digest, json.dumps(out, sort_keys=True), who[0], self._now()))
            return out
        return self.s._gtx(who, action, target, tx)

    @staticmethod
    def _split(b):
        b = dict(b) if isinstance(b, dict) else {}
        return b, b.pop("request_id", None)

    # ------------------------------------------------------------------ items
    def create_item(self, token, d):
        d, rid = self._split(d)
        who = self._who(token, "local", "local.item.create", d.get("sku"))

        def tx(db):
            sku = self._sku(db, d.get("sku"), "sku")
            if db.execute("SELECT 1 FROM li_items WHERE shop=? AND sku=?", (self.shop, sku)).fetchone():
                raise E("exists", sku + " already exists", 409, {"sku": "exists"})
            ref = str(d["ref_sku"]).strip().upper() if d.get("ref_sku") else None
            if ref is not None:
                cat = {r[0] for r in db.execute("SELECT sku FROM ops_products WHERE shop=?", (self.shop,))}
                if not REF_RE.match(ref) or (cat and ref not in cat):
                    raise E("invalid_value", "ref_sku must be a catalog SKU", 422, {"ref_sku": "unknown catalog SKU"})
            name = text(d.get("name"), "name", 80, True)
            cost = money(d.get("unit_cost"), "unit_cost")
            price = money(d.get("price"), "price")
            low = DEFAULT_LOW if _blank(d.get("low_stock")) else qty_of(d.get("low_stock"), "low_stock", 0)
            if price <= 0:
                raise E("invalid_value", "price must be above 0", 422, {"price": "above 0"})
            q = 0 if _blank(d.get("initial_qty")) else qty_of(d.get("initial_qty"), "initial_qty", 0)
            batch, expiry = text(d.get("batch"), "batch", 40) or None, parse_expiry(d.get("expiry"))
            pos = db.execute("SELECT COALESCE(MAX(pos),0)+1 FROM li_items WHERE shop=?", (self.shop,)).fetchone()[0]
            db.execute("INSERT INTO li_items(shop,sku,name,ref_sku,unit_cost,price,low_stock,on_hand,active,version,created_at,updated_at,pos) "
                       "VALUES (?,?,?,?,?,?,?,0,1,1,?,?,?)", (self.shop, sku, name, ref, cost, price, low, self._now(), self._now(), pos))
            it = self._item(db, sku)
            if q > 0:
                self._move(db, who, it, "receive", q, q * cost, unit_cost=cost, batch=batch, reason="opening stock",
                           lots=self._receive_lot(db, sku, (batch or NO_LOT).upper(), expiry, q))
                self._save_item(db, it)
            self.s._audit(db, who, "local.item.create", sku, True, {"initial_qty": q})
            return self._item_view(db, it, {})
        return self._write(who, "local.item.create", d.get("sku"), rid, d, tx)

    def update_item(self, token, sku, changes, expected_version, request_id=None):
        who = self._who(token, "local", "local.item.update", sku)
        changes = changes if isinstance(changes, dict) else {}
        if "unit_cost" in changes or "active" in changes:   # checked before the transaction (the refusal is audited)
            self.s._require(who, "local_owner", "local.item.update", sku)

        def tx(db):
            it = self._item(db, self._sku(db, sku, "sku"))
            self._version(it, expected_version)
            for k in changes:
                if k not in ("name", "price", "low_stock", "unit_cost", "active"):
                    raise E("unknown_field", k, 422, {k: "unknown field"})
            nx = {k: it[k] for k in ("name", "price", "low_stock", "unit_cost", "active")}
            if "name" in changes:
                nx["name"] = text(changes["name"], "name", 80, True)
            if "price" in changes:
                nx["price"] = money(changes["price"], "price")
                if nx["price"] <= 0:
                    raise E("invalid_value", "price must be above 0", 422, {"price": "above 0"})
            if "low_stock" in changes:
                nx["low_stock"] = qty_of(changes["low_stock"], "low_stock", 0)
            if "unit_cost" in changes:
                nx["unit_cost"] = money(changes["unit_cost"], "unit_cost")
            if "active" in changes:
                if not isinstance(changes["active"], bool):
                    raise E("invalid_value", "active: true/false", 422, {"active": "true/false"})
                nx["active"] = changes["active"]
            fields = [k for k in nx if nx[k] != it[k]]
            if not fields:
                raise E("no_change", "nothing changed", 422)
            it.update(nx)
            if "price" in fields:      # dated ledger rows, so an old report keeps the old price and cost
                self._move(db, who, it, "price", 0, 0, reason="price changed")
                it["unit_cost"] = nx["unit_cost"]
            if "unit_cost" in fields:
                self._move(db, who, it, "revalue", 0, it["on_hand"] * nx["unit_cost"] - it["value"], unit_cost=nx["unit_cost"],
                           reason="cost corrected by owner")
            it["version"] += 1
            self._save_item(db, it)
            self.s._audit(db, who, "local.item.update", it["sku"], True, {"fields": fields})
            return self._item_view(db, it, self._reserved(db))
        return self._write(who, "local.item.update", sku, request_id, {"changes": changes, "expected_version": expected_version}, tx)

    def adjust(self, token, sku, b):
        b, rid = self._split(b)
        kind = b.get("kind")
        action = f"local.stock.{kind}"
        if kind not in ("receive", "decrease", "correct"):
            self.s.authenticate(token)
            raise E("invalid_value", "kind: receive, decrease or correct", 422, {"kind": "receive, decrease or correct"})
        who = self._who(token, "local_owner" if kind == "correct" else "local", action, sku)

        def tx(db):
            it = self._item(db, self._sku(db, sku, "sku"))
            self._version(it, b.get("expected_version"))
            batch = text(b.get("batch"), "batch", 40) or None
            lot, held, lots = (batch or NO_LOT).upper(), self._reserved(db), self._lots(db, it["sku"])
            named = [x for x in lots if batch is None or x["lot"] == lot]        # one lot, or all of them
            if kind == "receive":
                q = qty_of(b.get("qty"), "qty")
                cost = None if _blank(b.get("unit_cost")) else money(b.get("unit_cost"), "unit_cost")
                why = red(text(b.get("reason"), "reason", 120)) or None
                m = self._move(db, who, it, "receive", q, q * (it["unit_cost"] if cost is None else cost), unit_cost=cost,
                               batch=batch, reason=why, lots=self._receive_lot(db, it["sku"], lot, parse_expiry(b.get("expiry")), q))
            elif kind == "decrease":
                q, reason = qty_of(b.get("qty"), "qty"), b.get("reason")
                if reason not in DECREASE_REASONS:
                    raise E("invalid_value", "reason: " + ", ".join(DECREASE_REASONS), 422, {"reason": ", ".join(DECREASE_REASONS)})
                good, bad = [x for x in named if self._sellable(x)], [x for x in named if not self._sellable(x)]
                if reason in CHOSEN_REASONS:        # testers and gifts: good units that nobody was promised
                    named = good
                    free = min(sum(x["qty"] for x in good), self._good(db, it["sku"]) - held.get(it["sku"], 0))
                else:
                    if reason == "recalled":
                        named = [x for x in bad if x["status"] == "recalled"]
                    else:
                        named = bad + good if reason == "expired" else good + bad
                    free = sum(x["qty"] for x in named)
                if q > free:
                    raise E("insufficient_stock", f"only {free} free", 409, {"qty": f"only {free} free"})
                note = red(text(b.get("note"), "note", 120))
                m = self._move(db, who, it, "decrease", -q, -out_value(it, q), batch=batch,
                               reason=reason + (": " + note if note else ""), lots=self._take(db, named, q))
            else:
                counted = qty_of(b.get("counted"), "counted", 0)
                why = red(text(b.get("reason"), "reason", 120, True))
                if counted == it["on_hand"]:
                    raise E("no_change", "count equals stock", 422)
                delta = counted - it["on_hand"]
                if delta > 0:       # found units: the named lot, the only lot in stock, or "not recorded"
                    stocked = [x["lot"] for x in lots if x["qty"]]
                    moved = self._put(db, it["sku"], lot if batch else stocked[0] if len(stocked) == 1 else NO_LOT, delta)
                else:
                    free = sum(x["qty"] for x in named)
                    if -delta > free:
                        raise E("insufficient_stock", f"only {free} in this lot", 409, {"batch": f"only {free} in this lot"})
                    moved = self._take(db, named, -delta)
                m = self._move(db, who, it, "correct", delta, delta * it["unit_cost"] if delta > 0 else -out_value(it, -delta),
                               batch=batch, reason=why, lots=moved)
            it["version"] += 1
            self._save_item(db, it)
            self.s._audit(db, who, action, it["sku"], True, {"qty": m["qty"], "on_hand": it["on_hand"]})
            return {"item": self._item_view(db, it, held), "movement": m}
        return self._write(who, action, sku, rid, b, tx)

    # ------------------------------------------------------------------ sales
    @staticmethod
    def _parse_ref(b, k):
        v = None if _blank(b.get(k)) else text(b.get(k), k, 40, True)
        if v is not None and not SALE_REF_RE.match(v):
            raise E("invalid_value", k + ": letters, digits, . _ -", 422, {k: "letters, digits, . _ -"})
        return v

    @staticmethod
    def _parse_delivery(d):
        d = d if isinstance(d, dict) else {}
        method = d.get("method")
        if method not in METHODS:
            raise E("invalid_value", "delivery.method: pickup, hand or uber", 422, {"delivery.method": "pickup, hand or uber"})
        fee, cost, miles = money(d.get("fee"), "delivery.fee", "0"), 0, None
        if method == "pickup":
            if not _blank(d.get("cost")) and money(d.get("cost"), "delivery.cost") != 0:
                raise E("invalid_value", "pickup has no delivery cost", 422, {"delivery.cost": "pickup has no cost"})
        elif method == "hand":
            if not _blank(d.get("cost")):
                cost = money(d.get("cost"), "delivery.cost")
            elif not _blank(d.get("miles")):
                try:
                    milli = PF.pct(d.get("miles"), "delivery.miles", 500)
                except PF.ProfitError:
                    raise E("invalid_value", "delivery.miles: 0-500, one decimal", 422, {"delivery.miles": "0-500"})
                if milli % 100:
                    raise E("invalid_value", "delivery.miles: one decimal at most", 422, {"delivery.miles": "one decimal"})
                miles = milli // 100
                cost = div_round(miles * MILE_TENTH_MILLICENTS, 100)
            else:
                raise E("invalid_value", "hand delivery needs miles or a cost", 422, {"delivery.miles": "miles or cost required"})
        else:
            cost = money(d.get("cost"), "delivery.cost")
        return {"method": method, "fee": fee, "cost": cost, "miles_tenths": miles, "ref": None}

    def _parse_sale(self, db, b):
        lines = b.get("lines")
        if not isinstance(lines, list) or not lines or len(lines) > MAX_LINES:
            raise E("invalid_value", f"1..{MAX_LINES} lines", 422, {"lines": f"1..{MAX_LINES} lines"})
        seen, out, subtotal = set(), [], 0
        for i, ln in enumerate(lines):
            ln = ln if isinstance(ln, dict) else {}
            f = f"lines.{i}"
            sku = self._sku(db, ln.get("sku"), f + ".sku")
            if sku in seen:
                raise E("invalid_value", "duplicate line " + sku, 422, {f + ".sku": "duplicate"})
            seen.add(sku)
            it = self._item(db, sku)
            if not it["active"]:
                raise E("inactive", sku + " is inactive", 422, {f + ".sku": "inactive"})
            q = qty_of(ln.get("qty"), f + ".qty")
            price = it["price"] if _blank(ln.get("unit_price")) else money(ln.get("unit_price"), f + ".unit_price")
            out.append({"sku": sku, "name": it["name"], "qty": q, "unit_price": price, "unit_cost": None, "cost_total": None,
                        "refunded_qty": 0, "lots": []})
            subtotal += q * price
        discount = money(b.get("discount"), "discount", "0")
        if discount > subtotal:
            raise E("invalid_value", "discount is larger than the items", 422, {"discount": "larger than items"})
        delivery = self._parse_delivery(b.get("delivery"))
        delivery["ref"] = self._parse_ref(b, "delivery_ref")
        pay = b.get("payment")
        if pay not in PAYMENTS:
            raise E("invalid_value", "payment: cash, card or link", 422, {"payment": "cash, card or link"})
        s = {"ref": self._parse_ref(b, "ref"), "lines": out, "subtotal": subtotal, "discount": discount,
             "items_net": subtotal - discount, "delivery": delivery,
             "payment": {"method": pay, "fee": None, "status": "unpaid", "paid_at": None, "ref": self._parse_ref(b, "payment_ref")},
             "packaging": money(b.get("packaging"), "packaging", DEFAULT_PACKAGING), "tax": money(b.get("tax"), "tax", "0"),
             "note": red(text(b.get("note"), "note", 200)) or None, "status": "open", "version": 1, "completed_at": None,
             "local_date": None, "reserved_until": None, "cancel": None, "shopify_order_id": None, "refunds": [],
             "customer": None, "linked_at": None, "linked_by": None}
        share_discount(s)
        return s

    @staticmethod
    def _pay_fee(s):
        pct, fixed = PAYMENTS[s["payment"]["method"]]
        total = s["items_net"] + s["delivery"]["fee"] + s["tax"]
        return PF.of_pct(total, pct) + fixed if total > 0 and (pct or fixed) else 0

    @staticmethod
    def _profit(s):
        cogs = sum(ln["cost_total"] for ln in s["lines"])
        return cogs, s["items_net"] + s["delivery"]["fee"] - cogs - s["payment"]["fee"] - s["packaging"] - s["delivery"]["cost"]

    @staticmethod
    def _effect(r):
        return (r["cogs_reversed"] + r["payment_fee_returned"] + r["delivery_cost_returned"]) - r["items"] - r["delivery_fee"]

    def _sale_view(self, s, now=None):
        mt = s["delivery"]["miles_tenths"]
        v = {"id": s["id"], "ref": s["ref"], "status": s["status"], "version": s["version"],
             "lines": [{"sku": ln["sku"], "name": ln["name"], "qty": ln["qty"], "unit_price": fmt(ln["unit_price"]),
                        "unit_cost": fmt(ln["unit_cost"]), "line_total": fmt(ln["qty"] * ln["unit_price"]), "net": fmt(ln["net"]),
                        "cost_total": fmt(ln["cost_total"]), "refunded_qty": ln["refunded_qty"],
                        "lots": [{"lot": x["lot"], "qty": x["qty"]} for x in ln["lots"]]} for ln in s["lines"]],
             "subtotal": fmt(s["subtotal"]), "discount": fmt(s["discount"]), "items_net": fmt(s["items_net"]),
             "delivery": {"method": s["delivery"]["method"], "fee": fmt(s["delivery"]["fee"]), "cost": fmt(s["delivery"]["cost"]),
                          "miles": None if mt is None else f"{mt // 10}.{mt % 10}", "ref": s["delivery"]["ref"]},
             "payment": dict(s["payment"], fee=fmt(s["payment"]["fee"])), "packaging": fmt(s["packaging"]),
             "tax": fmt(s["tax"]), "total": fmt(s["items_net"] + s["delivery"]["fee"] + s["tax"]), "cogs": None, "profit": None,
             "net_profit": None, "note": s["note"], "created_at": s["created_at"], "completed_at": s["completed_at"],
             "local_date": s["local_date"], "reserved_until": s["reserved_until"],
             "reservation_active": now is not None and self._holds(s, now), "shopify_order_id": s["shopify_order_id"],
             "cancel": None, "refunds": [],
             "member": None if s["customer"] is None else {"ref": "removed" if s["customer"] == "redacted" else "…" + s["customer"][-4:], "linked_at": s["linked_at"], "how": s["linked_by"]}}
        if s["cancel"]:
            v["cancel"] = dict(s["cancel"], fee_lost=fmt(s["cancel"]["fee_lost"]))
        if s["status"] in SOLD:
            c, p = self._profit(s)
            v["cogs"], v["profit"] = fmt(c), fmt(p)
            v["net_profit"] = fmt(p + sum(self._effect(r) for r in s["refunds"]))
        for r in s["refunds"]:
            x = {k: r[k] for k in ("id", "at", "local_date", "actor", "reason", "estimated")}
            x["lines"] = [dict(ln, amount=fmt(ln["amount"]), cost=fmt(ln["cost"])) for ln in r["lines"]]
            for k in ("items", "delivery_fee", "tax", "payment_fee_returned", "delivery_cost_returned", "cogs_reversed"):
                x[k] = fmt(r[k])
            x["total"], x["profit_effect"] = fmt(r["items"] + r["delivery_fee"] + r["tax"]), fmt(self._effect(r))
            v["refunds"].append(x)
        return v

    def _sale(self, db, sid):
        r = db.execute("SELECT data FROM li_sales WHERE shop=? AND sale_id=?", (self.shop, sid)).fetchone()
        if not r:
            raise E("not_found", "unknown sale " + str(sid), 404)
        return json.loads(r[0])

    def _sales(self, db, status=None):
        return [json.loads(r[0]) for r in db.execute(
            "SELECT data FROM li_sales WHERE shop=? AND (? IS NULL OR status=?) ORDER BY seq", (self.shop, status, status))]

    def _store_sale(self, db, s, new=False):
        if new:
            db.execute("INSERT INTO li_sales(shop,sale_id,seq,ref,status,version,data,shopify_order_id,customer_id) VALUES (?,?,?,?,?,?,?,?,?)",
                       (self.shop, s["id"], int(s["id"][3:]), s["ref"], s["status"], s["version"], json.dumps(s, sort_keys=True),
                        s["shopify_order_id"], s["customer"]))
        else:
            db.execute("UPDATE li_sales SET status=?, version=?, data=?, customer_id=? WHERE shop=? AND sale_id=?",
                       (s["status"], s["version"], json.dumps(s, sort_keys=True), s["customer"], self.shop, s["id"]))

    def _need_stock(self, db, s):
        """All lines must be free: good units (not expired, not recalled) minus what other customers were promised."""
        held, short = self._reserved(db, s.get("id")), {}
        for i, ln in enumerate(s["lines"]):
            it = self._item(db, ln["sku"])
            free = self._good(db, ln["sku"]) - held.get(ln["sku"], 0)
            if not it["active"]:
                short[f"lines.{i}.sku"] = "inactive"
            elif free < ln["qty"]:
                short[f"lines.{i}.qty"] = f"only {max(free, 0)} of {ln['sku']} free"
        if short:
            raise E("insufficient_stock", "not enough stock: " + "; ".join(short.values()), 409, short)

    def _reserve(self, db, s, hours):
        h = DEFAULT_HOLD if _blank(hours) else qty_of(hours, "hold_hours")
        if h > MAX_HOLD:
            raise E("invalid_value", f"hold_hours: 1..{MAX_HOLD}", 422, {"hold_hours": f"1..{MAX_HOLD}"})
        self._need_stock(db, s)
        s["status"], s["reserved_until"] = "reserved", self._now() + h * 3600

    def _pay(self, db, s, ref):
        """Money received: the units stay promised, with no time limit, until handover or an owner cancellation."""
        self._need_stock(db, s)
        s["payment"].update({"fee": self._pay_fee(s), "status": "paid", "paid_at": self._now(), "ref": ref or s["payment"]["ref"]})
        s["status"], s["reserved_until"] = "reserved", None

    def _complete(self, db, who, s):
        self._need_stock(db, s)
        if s["payment"]["status"] != "paid":
            self._pay(db, s, None)
        for ln in s["lines"]:
            it = self._item(db, ln["sku"])
            cost = out_value(it, ln["qty"])
            took = self._take(db, [x for x in self._lots(db, ln["sku"]) if self._sellable(x)], ln["qty"])     # expires first, leaves first
            self._move(db, who, it, "sale", -ln["qty"], -cost, ref=s["id"], lots=took)
            ln["lots"] = [dict(x, back=0) for x in took]
            it["version"] += 1
            self._save_item(db, it)
            ln["cost_total"], ln["unit_cost"] = cost, div_round(cost, ln["qty"])
        s["status"] = "completed"
        s["completed_at"] = self._now()
        s["local_date"] = local_date(s["completed_at"])
        if s["customer"] is not None:
            self._emit_paid(db, s)

    def _new_id(self, db):
        seq = db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM li_sales WHERE shop=?", (self.shop,)).fetchone()[0]
        return f"LS-{seq:06d}"

    def create_sale(self, token, b):
        b, rid = self._split(b)
        who = self._who(token, "local", "local.sale.create", None)

        def tx(db):
            s = self._parse_sale(db, b)
            if s["ref"] is not None and db.execute("SELECT 1 FROM li_sales WHERE shop=? AND ref=?", (self.shop, s["ref"])).fetchone():
                raise E("duplicate_ref", "a sale with this ref exists", 409, {"ref": "exists"})
            s.update({"id": self._new_id(db), "created_at": self._now()})
            if not _blank(b.get("member_code")):
                self._link(db, s, self._use_code(db, "member", b.get("member_code"), s["id"])[0], "member_code")
            if b.get("complete") is True:
                self._complete(db, who, s)
            elif b.get("reserve") is True:
                self._reserve(db, s, b.get("hold_hours"))
            self._store_sale(db, s, new=True)
            self.s._audit(db, who, "local.sale.create", s["id"], True, {"status": s["status"], "method": s["delivery"]["method"]})
            return self._sale_view(s, self._now())
        if _blank(b.get("member_code")):
            return self._write(who, "local.sale.create", None, rid, b, tx)
        return self._guarded("staff:" + who[0], lambda: self._write(who, "local.sale.create", None, rid, b, tx))

    def _refund(self, db, who, s, b):
        why = red(text(b.get("reason"), "reason", 120, True))
        by_sku, whole = {ln["sku"]: ln for ln in s["lines"]}, b.get("lines") is None
        ask = [{"sku": ln["sku"], "qty": ln["qty"] - ln["refunded_qty"]} for ln in s["lines"] if ln["qty"] > ln["refunded_qty"]] \
            if whole else b["lines"]
        if not isinstance(ask, list) or not ask:
            raise E("invalid_value", "lines: what comes back", 422, {"lines": "at least one line"})
        rows, seen = [], set()
        for i, a in enumerate(ask):
            a, f = a if isinstance(a, dict) else {}, f"lines.{i}"
            ln = by_sku.get(a.get("sku")) if isinstance(a.get("sku"), str) else None
            if ln is None or ln["sku"] in seen:
                raise E("invalid_value", f + ": not a line of this sale", 422, {f + ".sku": "not a line of this sale"})
            seen.add(ln["sku"])
            q, back = qty_of(a.get("qty"), f + ".qty"), a.get("restock", b.get("restock"))
            if q > ln["qty"] - ln["refunded_qty"]:
                raise E("invalid_value", f + ".qty: more than was sold", 422, {f + ".qty": "more than was sold"})
            if not isinstance(back, bool):
                raise E("invalid_value", "restock: true (unopened, back to stock) or false (written off)", 422, {"restock": "true/false"})
            rows.append({"sku": ln["sku"], "qty": q, "restocked": back, "lots": self._lots_back(ln, q, a.get("lot"), f), "amount": part(ln["net"], ln["refunded_qty"], q, ln["qty"]),
                         "cost": part(ln["cost_total"], ln["refunded_qty"], q, ln["qty"])})
        fee_back = b.get("refund_delivery_fee", whole)
        if not isinstance(fee_back, bool):
            raise E("invalid_value", "refund_delivery_fee: true/false", 422, {"refund_delivery_fee": "true/false"})

        def used(k):
            return sum(r[k] for r in s["refunds"])

        def limited(k, total):
            v = money(b.get(k), k, "0")
            if v > total - used(k):
                raise E("invalid_value", k + ": more than was paid", 422, {k: "more than was paid"})
            return v
        r = {"id": f"{s['id']}-R{len(s['refunds']) + 1}", "at": self._now(), "local_date": local_date(self._now()), "actor": who[0],
             "reason": why, "lines": rows, "items": sum(x["amount"] for x in rows),
             "delivery_fee": s["delivery"]["fee"] - used("delivery_fee") if fee_back else 0,
             "payment_fee_returned": limited("payment_fee_returned", s["payment"]["fee"]),
             "delivery_cost_returned": limited("delivery_cost_returned", s["delivery"]["cost"]),
             "cogs_reversed": sum(x["cost"] for x in rows if x["restocked"]), "estimated": False}
        for x in rows:
            by_sku[x["sku"]]["refunded_qty"] += x["qty"]
            if x["restocked"]:      # back at the cost it left with: stock value and reversed product cost are the same number
                it = self._item(db, x["sku"])
                for y in x["lots"]:     # an expired or recalled lot takes them back too, but they stay blocked
                    self._put(db, x["sku"], y["lot"], y["qty"])
                self._move(db, who, it, "return", x["qty"], x["cost"], unit_cost=div_round(x["cost"], x["qty"]), ref=r["id"], reason=why,
                           lots=x["lots"])
                it["version"] += 1
                self._save_item(db, it)
        everything = all(ln["refunded_qty"] == ln["qty"] for ln in s["lines"])
        base, back = s["items_net"] + s["delivery"]["fee"], used("items") + used("delivery_fee") + r["items"] + r["delivery_fee"]
        r["tax"] = (div_round(s["tax"] * back, base) if base else (s["tax"] if everything else 0)) - used("tax")
        s["refunds"].append(r)
        s["status"] = "refunded" if everything else "partially_refunded"
        if s["customer"] is not None:
            self._emit_refund(db, s, r)

    @staticmethod
    def _lots_back(ln, qty, lot, f):
        """Which lots the returned units belong to: the one read from the box, otherwise in the order they were sold."""
        out, rows = [], [x for x in ln["lots"] if _blank(lot) or x["lot"] == str(lot).strip().upper()]
        if not ln["lots"]:                      # sold before V9.1: the lot was never recorded
            return [{"lot": NO_LOT, "qty": qty}]
        if qty > sum(x["qty"] - x["back"] for x in rows):
            raise E("invalid_value", f + ".lot: not that many sold from this lot", 422, {f + ".lot": "not that many sold from this lot"})
        for x in rows:
            n = min(qty, x["qty"] - x["back"])
            if n:
                x["back"] += n
                qty -= n
                out.append({"lot": x["lot"], "qty": n})
        return out

    def sale_action(self, token, sid, act, b=None):
        b, rid = self._split(b)
        if act not in ("reserve", "pay", "complete", "cancel", "refund"):
            self.s.authenticate(token)
            raise E("not_found", "unknown action", 404)
        action = "local.sale." + act
        who = self._who(token, "local_owner" if act == "refund" else "local", action, sid)
        paid = act == "cancel" and self.s._read(lambda db: any(x["id"] == sid and x["payment"]["status"] == "paid"
                                                               for x in self._sales(db, "reserved")))
        if paid:                    # money has to go back to a customer: owner only (checked here so the refusal is audited)
            self.s._require(who, "local_owner", action, sid)

        def tx(db):
            s = self._sale(db, sid)
            self._version(s, b.get("expected_version"), "sale")
            before = s["status"]
            if act == "refund":
                if before not in ("completed", "partially_refunded"):
                    raise E("invalid_state", "only completed sales can be refunded", 422)
                self._refund(db, who, s, b)
            elif before not in ("open", "reserved"):
                raise E("invalid_state", "sale is " + before, 422)
            elif act == "reserve":
                if s["payment"]["status"] == "paid":
                    raise E("invalid_state", "already paid and held", 422)
                self._reserve(db, s, b.get("hold_hours"))
            elif act == "pay":
                if s["payment"]["status"] == "paid":
                    raise E("invalid_state", "already paid", 422)
                self._pay(db, s, self._parse_ref(b, "payment_ref"))
            elif act == "complete":
                if b.get("delivery") is not None:   # the real courier cost is often known only at handover
                    new = self._parse_delivery(b["delivery"])
                    s["delivery"].update({k: new[k] for k in ("method", "cost", "miles_tenths")})
                s["delivery"]["ref"] = self._parse_ref(b, "delivery_ref") or s["delivery"]["ref"]
                s["payment"]["ref"] = self._parse_ref(b, "payment_ref") or s["payment"]["ref"]
                self._complete(db, who, s)
            else:
                was_paid = s["payment"]["status"] == "paid"
                if was_paid != paid:
                    raise E("stale", "this sale changed; reload", 409)
                why = red(text(b.get("reason"), "reason", 120, was_paid)) or None
                s["cancel"] = {"at": self._now(), "local_date": local_date(self._now()), "actor": who[0], "reason": why,
                               "fee_lost": s["payment"]["fee"] if was_paid else 0}
                s["status"], s["reserved_until"] = "cancelled", None
                if was_paid:
                    s["payment"]["status"] = "returned"
            s["version"] += 1
            self._store_sale(db, s)
            detail = {"status": s["status"], "from": before}
            if act == "refund":
                detail.update({"refund": s["refunds"][-1]["id"], "reason": s["refunds"][-1]["reason"]})
            elif act == "cancel":
                detail["reason"] = s["cancel"]["reason"]
            self.s._audit(db, who, action, s["id"], True, detail)
            return self._sale_view(s, self._now())
        return self._write(who, action, sid, rid, b, tx)

    def quote(self, token, b):
        self._who(token, "view", "local.quote", None)
        b, _ = self._split(b)

        def q(db):
            s = self._parse_sale(db, b)
            held, enough = self._reserved(db), True
            for ln in s["lines"]:
                it = self._item(db, ln["sku"])
                ln["cost_total"] = out_value(it, ln["qty"]) if 0 < ln["qty"] <= it["on_hand"] else ln["qty"] * it["unit_cost"]
                ln["unit_cost"] = div_round(ln["cost_total"], ln["qty"])
                enough = enough and self._good(db, ln["sku"]) - held.get(ln["sku"], 0) >= ln["qty"]
            s["payment"]["fee"] = self._pay_fee(s)
            s.update({"id": None, "status": "completed", "created_at": None})
            return dict(self._sale_view(s), status="quote", stock_ok=enough)
        return self.s._read(q)

    # ------------------------------------------------------------------ Shopify orders (fed by a verified inbox event only)
    def ingest_shopify_order(self, order, webhook_id=None):
        """orders/paid with L- lines -> one paid, held local sale. The Shopify order id is unique, so a second delivery of
        the order (same or new webhook id) returns the first sale. Anything unclear is refused for the owner, never guessed."""
        who = ("shopify-webhook", "operator")
        oid = str((order or {}).get("id") or "")
        rows = [ln for ln in order.get("line_items") or [] if isinstance(ln, dict)]
        local = [ln for ln in rows if str(ln.get("sku") or "").strip().upper().startswith("L-")]
        if not local:
            return {"status": "no_local_lines"}
        if not re.fullmatch(r"[0-9]{1,20}", oid):
            raise NeedsOwner("bad_order_id")
        if len(local) != len(rows):
            raise NeedsOwner("mixed_local_and_supplier_order")
        if order.get("currency", "USD") != "USD":
            raise NeedsOwner("currency")
        ship = ((order.get("total_shipping_price_set") or {}).get("shop_money") or {}).get("amount")
        body = {"lines": [{"sku": ln.get("sku"), "qty": ln.get("quantity"), "unit_price": ln.get("price")} for ln in local],
                "discount": order.get("total_discounts"), "tax": order.get("total_tax"), "payment": "link",
                "delivery": {"method": "pickup", "fee": ship}, "note": "Shopify order; enter delivery cost at handover"}

        def tx(db):
            old = db.execute("SELECT sale_id FROM li_sales WHERE shop=? AND shopify_order_id=?", (self.shop, oid)).fetchone()
            if old:
                return {"status": "duplicate", "sale": old[0]}
            s = self._parse_sale(db, body)
            s.update({"id": self._new_id(db), "created_at": self._now(), "shopify_order_id": oid})
            self._pay(db, s, None)
            self._store_sale(db, s, new=True)
            self.s._audit(db, who, "local.sale.shopify", s["id"], True, {"webhook": str(webhook_id)[:60], "status": s["status"]})
            return {"status": "created", "sale": s["id"]}
        try:
            return self.s._gtx(who, "local.sale.shopify", None, tx)
        except OpsError as e:
            raise NeedsOwner(e.code) from None

    def shopify_order_changed(self, data, webhook_id=None):
        """Cancelled / refunded in Shopify while a local sale exists: the owner decides about the units, so raise an alert."""
        oid = str((data or {}).get("order_id") or (data or {}).get("id") or "")
        r = self.s._read(lambda db: db.execute("SELECT sale_id, status FROM li_sales WHERE shop=? AND shopify_order_id=?",
                                               (self.shop, oid)).fetchone())
        if r and r[1] not in ("cancelled", "refunded"):
            raise NeedsOwner("local_sale_needs_owner_action")
        return {"status": "nothing_local"}

    # ------------------------------------------------------------------ lots: overview, recall, budget
    def _lot_view(self, x):
        left = None if x["expiry"] is None else (date.fromisoformat(x["expiry"]) - date.fromisoformat(self._today())).days
        state = "recalled" if x["status"] == "recalled" else "ok" if left is None or left > EXPIRY_WARN_DAYS else \
            "expired" if left < 0 else "expiring"
        return {"sku": x["sku"], "lot": x["lot"], "expiry": x["expiry"], "days_left": left, "state": state, "qty": x["qty"],
                "recalled_at": x["recalled_at"], "recall_reason": x["recall_reason"]}

    def _all_lots(self, db):
        return [self._lot_view(x) for i in self._items(db) for x in self._lots(db, i["sku"])]

    def lots(self, token):
        self._who(token, "view", "local.lots", None)
        return self.s._read(self._all_lots)

    def _trace(self, db, sku, lot):
        """Where every unit of a lot is: in stock, sold (with the sales), returned."""
        x = next((x for x in self._lots(db, sku) if x["lot"] == lot), None)
        if x is None:
            raise E("not_found", "unknown lot", 404)
        rows, unknown = [], 0
        for s in self._sales(db):
            for ln in s["lines"]:
                if ln["sku"] != sku or s["status"] not in SOLD:
                    continue
                if not ln["lots"]:
                    unknown += ln["qty"] - ln["refunded_qty"]
                rows += [{"sale": s["id"], "date": s["local_date"], "ref": s["ref"], "payment_ref": s["payment"]["ref"], "qty": y["qty"],
                          "returned": y["back"], "with_customer": y["qty"] - y["back"], "member": s["customer"] is not None}
                         for y in ln["lots"] if y["lot"] == lot]
        return {"lot": self._lot_view(x), "sales": rows, "with_customers": sum(r["with_customer"] for r in rows),
                "sold_without_lot_record": unknown}

    def trace(self, token, sku, lot):
        self._who(token, "view", "local.lot.trace", sku)
        return self.s._read(lambda db: self._trace(db, self._sku(db, sku, "sku"), str(lot or "").strip().upper()))

    def recall(self, token, sku, b):
        """on=True blocks a lot at once (operator or owner); on=False puts it back on sale (owner). Nobody is contacted here."""
        b, rid = self._split(b)
        on = b.get("on")
        if not isinstance(on, bool):
            self.s.authenticate(token)
            raise E("invalid_value", "on: true/false", 422, {"on": "true/false"})
        action = "local.lot.recall" if on else "local.lot.release"
        who = self._who(token, "local" if on else "local_owner", action, sku)

        def tx(db):
            it = self._item(db, self._sku(db, sku, "sku"))
            lot = text(b.get("lot"), "lot", 40).upper()
            why = red(text(b.get("reason"), "reason", 120, True))
            x = next((x for x in self._lots(db, it["sku"]) if x["lot"] == lot), None)
            if x is None:
                raise E("not_found", "unknown lot", 404)
            if (x["status"] == "recalled") == on:
                raise E("no_change", "nothing changed", 422)
            db.execute("UPDATE li_lots SET status=?, recalled_at=?, recall_reason=? WHERE shop=? AND sku=? AND lot=?",
                       ("recalled" if on else "ok", self._now() if on else None, why if on else None, self.shop, it["sku"], lot))
            it["version"] += 1
            self._save_item(db, it)
            out = self._trace(db, it["sku"], lot)
            self.s._audit(db, who, action, it["sku"], True, {"lot": lot, "reason": why, "in_stock": x["qty"], "with_customers": out["with_customers"]})
            return out
        return self._write(who, action, sku, rid, b, tx)

    def _budget(self, db):
        r = db.execute("SELECT value FROM li_settings WHERE shop=? AND key='stock_budget'", (self.shop,)).fetchone()
        limit = PF.money(r[0] if r else STOCK_BUDGET, "budget")
        spent = db.execute("SELECT COALESCE(SUM(value_delta),0) FROM li_movements WHERE shop=? AND kind='receive'", (self.shop,)).fetchone()[0]
        return {"limit": fmt(limit), "received": fmt(spent), "left": fmt(limit - spent), "over": spent > limit}

    def set_budget(self, token, b):
        b, rid = self._split(b)
        who = self._who(token, "local_owner", "local.budget", None)

        def tx(db):
            v = fmt(money(b.get("limit"), "limit"))
            db.execute("INSERT INTO li_settings(shop,key,value) VALUES (?,'stock_budget',?) ON CONFLICT(shop,key) DO UPDATE SET value=excluded.value",
                       (self.shop, v))
            self.s._audit(db, who, "local.budget", None, True, {"limit": v})
            return self._budget(db)
        return self._write(who, "local.budget", None, rid, b, tx)

    # ------------------------------------------------------------------ reads and reports
    def items(self, token):
        self._who(token, "view", "local.items", None)

        def q(db):
            held = self._reserved(db)
            return [self._item_view(db, i, held) for i in self._items(db)]
        return self.s._read(q)

    @staticmethod
    def _limit(limit, default):
        try:
            return max(1, min(int(limit or default), 1000))
        except (TypeError, ValueError):
            return default

    def movements(self, token, sku=None, limit=200):
        self._who(token, "view", "local.movements", sku)
        keys = ("id", "sku", "kind", "qty", "on_hand_after", "unit_cost", "batch", "reason", "ref", "actor", "at", "local_date",
                "value_delta", "value_after", "price", "estimated", "lots")
        return self.s._read(lambda db: [self._move_view(dict(zip(keys, r))) for r in db.execute(
            "SELECT id,sku,kind,qty,on_hand_after,unit_cost,batch,reason,ref,actor,at,local_date,value_delta,value_after,price,estimated,lots "
            "FROM li_movements WHERE shop=? AND (? IS NULL OR sku=?) ORDER BY id DESC LIMIT ?",
            (self.shop, sku or None, sku or None, self._limit(limit, 200)))])

    def sales(self, token, status=None, limit=100):
        self._who(token, "view", "local.sales", None)

        def q(db):
            rows = self._sales(db, status or None)[-self._limit(limit, 100):]
            return [self._sale_view(s, self._now()) for s in reversed(rows)]
        return self.s._read(q)

    def _stock_at(self, db, start, end):
        """Stock and book value at the end of a period, and how the value moved during it, from the dated ledger only."""
        led = dict.fromkeys(("opening",) + tuple(LEDGER.values()) + ("closing",), 0)
        last = {}
        for sku, kind, delta, units, value, price, day in db.execute(
                "SELECT sku,kind,value_delta,on_hand_after,value_after,price,local_date FROM li_movements WHERE shop=? AND local_date<=? "
                "ORDER BY id", (self.shop, end)):
            led["opening" if day < start else LEDGER[kind]] += delta
            last[sku] = (units, value, units * price)
        led["closing"] = sum(v[1] for v in last.values())
        rows = [dict(zip(("sku", "units", "cost", "retail"), (i["sku"],) + last.get(i["sku"], (0, 0, 0))))
                for i in self._items(db) if local_date(i["created_at"]) <= end]
        return rows, led

    def _report(self, db, period, key):
        if period not in ("day", "month"):
            raise E("invalid_value", "period: day or month", 422, {"period": "day or month"})
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}" if period == "day" else r"\d{4}-\d{2}", key or "") or not valid_key(key):
            raise E("invalid_value", "date: YYYY-MM-DD or YYYY-MM", 422, {"date": "format"})

        def here(d):
            return bool(d) and (d == key if period == "day" else d[:7] == key)
        t = Tally("orders units subtotal discounts items_net delivery_fees cogs payment_fees packaging delivery_costs profit tax")
        rf = Tally("count items delivery_fees revenue tax cogs_reversed payment_fees_returned delivery_costs_returned profit_effect")
        lost = Tally("count payment_fees_lost")
        by_m = {m: Tally("orders revenue refunds delivery_costs profit") for m in METHODS}
        by_p = {p: Tally("orders collected refunded fees") for p in PAYMENTS}
        by_sku, days, tax_rows = {}, {}, []

        def day(d):
            return days.setdefault(d, Tally("orders revenue refunds refund_revenue tax profit"))

        def prod(sku):
            return by_sku.setdefault(sku, Tally("units gross_revenue discount revenue refunded_units refunds cogs"))

        def tax_row(s, kind, d, rid, base, tax):
            if tax:
                tax_rows.append({"date": d, "type": kind, "sale": s["id"], "id": rid, "ref": s["ref"],
                                 "payment_ref": s["payment"]["ref"], "payment": s["payment"]["method"], "amount": fmt(base), "tax": fmt(tax)})
        for s in self._sales(db):
            m, p = by_m[s["delivery"]["method"]], by_p[s["payment"]["method"]]
            if s["status"] in SOLD and here(s["local_date"]):
                cogs, profit = self._profit(s)
                rev = s["items_net"] + s["delivery"]["fee"]
                t.add(orders=1, units=sum(ln["qty"] for ln in s["lines"]), subtotal=s["subtotal"], discounts=s["discount"],
                      items_net=s["items_net"], delivery_fees=s["delivery"]["fee"], cogs=cogs, payment_fees=s["payment"]["fee"],
                      packaging=s["packaging"], delivery_costs=s["delivery"]["cost"], profit=profit, tax=s["tax"])
                for ln in s["lines"]:
                    gross = ln["qty"] * ln["unit_price"]
                    prod(ln["sku"]).add(units=ln["qty"], gross_revenue=gross, discount=gross - ln["net"], revenue=ln["net"],
                                        cogs=ln["cost_total"])
                m.add(orders=1, revenue=rev, delivery_costs=s["delivery"]["cost"], profit=profit)
                p.add(orders=1, collected=rev + s["tax"], fees=s["payment"]["fee"])
                day(s["local_date"]).add(orders=1, revenue=rev, tax=s["tax"], profit=profit)
                tax_row(s, "sale", s["local_date"], s["id"], rev, s["tax"])
            for r in s["refunds"]:
                if here(r["local_date"]):
                    rev, eff = r["items"] + r["delivery_fee"], self._effect(r)
                    rf.add(count=1, items=r["items"], delivery_fees=r["delivery_fee"], revenue=rev, tax=r["tax"],
                           cogs_reversed=r["cogs_reversed"], payment_fees_returned=r["payment_fee_returned"],
                           delivery_costs_returned=r["delivery_cost_returned"], profit_effect=eff)
                    for ln in r["lines"]:
                        prod(ln["sku"]).add(refunded_units=ln["qty"], refunds=ln["amount"], cogs=-ln["cost"] if ln["restocked"] else 0)
                    m.add(refunds=rev, delivery_costs=-r["delivery_cost_returned"], profit=eff)
                    p.add(refunded=rev + r["tax"], fees=-r["payment_fee_returned"])
                    day(r["local_date"]).add(refunds=1, refund_revenue=rev, tax=-r["tax"], profit=eff)
                    tax_row(s, "refund", r["local_date"], r["id"], -rev, -r["tax"])
            if s["cancel"] and s["cancel"]["fee_lost"] and here(s["cancel"]["local_date"]):
                fee = s["cancel"]["fee_lost"]
                lost.add(count=1, payment_fees_lost=fee)
                m.add(profit=-fee)
                p.add(fees=fee)
                day(s["cancel"]["local_date"]).add(profit=-fee)
        stock, led = self._stock_at(db, key if period == "day" else key + "-01", key if period == "day" else key + "-99")
        revenue = t["items_net"] + t["delivery_fees"]
        net_rev, net_tax = revenue - rf["revenue"], t["tax"] - rf["tax"]
        net = t["profit"] + rf["profit_effect"] - lost["payment_fees_lost"]
        out = {"period": period, "key": key, "timezone": "America/Los_Angeles", "orders": t["orders"], "units": t["units"]}
        for k in ("subtotal", "discounts", "items_net", "delivery_fees", "cogs", "payment_fees", "packaging", "delivery_costs"):
            out[k] = fmt(t[k])
        out["revenue"] = fmt(revenue)
        out["gross_profit"] = fmt(t["profit"])
        out["refunds"] = rf.view(("count",))
        out["cancelled_after_payment"] = lost.view(("count",))
        out["net_revenue"] = fmt(net_rev)
        out["net_profit"] = fmt(net)
        out["profit_note"] = PROFIT_NOTE
        out["margin_pct"] = bp(net, net_rev)
        out["avg_order"] = fmt(div_round(revenue, t["orders"])) if t["orders"] else None
        out["tax"] = {"collected": fmt(t["tax"]), "refunded": fmt(rf["tax"]), "net": fmt(net_tax)}
        out["tax_entries"] = sorted(tax_rows, key=lambda x: (x["date"], x["id"]))
        out["by_method"] = [dict(method=k, **v.view(("orders",)), net_revenue=fmt(v["revenue"] - v["refunds"])) for k, v in by_m.items()]
        out["by_payment"] = [dict(payment=k, **v.view(("orders",)), net_collected=fmt(v["collected"] - v["refunded"]))
                             for k, v in by_p.items()]
        out["by_sku"] = [dict(sku=k, **by_sku[k].view(("units", "refunded_units")), net_revenue=fmt(by_sku[k]["revenue"] - by_sku[k]["refunds"]))
                         for k in sorted(by_sku)]
        out["days"] = [dict(date=k, **days[k].view(("orders", "refunds")), net_revenue=fmt(days[k]["revenue"] - days[k]["refund_revenue"]))
                       for k in sorted(days)]
        out["stock_end"] = {"units": sum(x["units"] for x in stock), "value_cost": fmt(sum(x["cost"] for x in stock)),
                            "value_retail": fmt(sum(x["retail"] for x in stock)),
                            "items": [{"sku": x["sku"], "units": x["units"], "value_cost": fmt(x["cost"]), "value_retail": fmt(x["retail"])}
                                      for x in stock], "note": "units, cost and price as recorded at the end of the period"}
        out["stock_ledger"] = {k: fmt(v) for k, v in led.items()}

        def total(rows, k):
            return sum(v[k] for v in rows)
        ok = {"by_sku": total(by_sku.values(), "revenue") == t["items_net"] and total(by_sku.values(), "refunds") == rf["items"],
              "by_method": total(by_m.values(), "revenue") - total(by_m.values(), "refunds") == net_rev
              and total(by_m.values(), "profit") == net,
              "by_payment": total(by_p.values(), "collected") - total(by_p.values(), "refunded") == net_rev + net_tax,
              "by_day": total(days.values(), "revenue") - total(days.values(), "refund_revenue") == net_rev
              and total(days.values(), "profit") == net and total(days.values(), "tax") == net_tax,
              "product_cost": -led["sold"] == t["cogs"] and led["returned"] == rf["cogs_reversed"],
              "stock_value": sum(v for k, v in led.items() if k != "closing") == led["closing"]
              == sum(x["cost"] for x in stock)}
        out["reconciliation"] = dict(ok, all=all(ok.values()))
        return out

    def report(self, token, period, key):
        self._who(token, "view", "local.report", None)
        return self.s._read(lambda db: self._report(db, period, key))

    def summary(self, token):
        self._who(token, "view", "local.summary", None)

        def q(db):
            raw, held, now = self._items(db), self._reserved(db), self._now()
            items = [self._item_view(db, i, held) for i in raw]
            today = local_date(now)
            d, m = self._report(db, "day", today), self._report(db, "month", today[:7])
            res = self._sales(db, "reserved")
            paid = [s for s in res if s["payment"]["status"] == "paid"]
            return {"items": items,
                    "totals": {"skus": len(items), "units": sum(i["on_hand"] for i in raw),
                               "reserved": sum(i["reserved"] for i in items), "available": sum(i["available"] for i in items),
                               "value_cost": fmt(sum(i["value"] for i in raw)),
                               "value_retail": fmt(sum(i["on_hand"] * i["price"] for i in raw))},
                    "low_stock": [{"sku": x["sku"], "on_hand": x["on_hand"] - x["blocked"], "low_stock": x["low_stock"]} for x in items if x["low"]],
                    "budget": self._budget(db),
                    "lot_alerts": [x for x in self._all_lots(db) if x["qty"] and (x["state"] != "ok" or x["lot"] == NO_LOT)],
                    "over_promised": [{"sku": x["sku"], "short": -x["available"]} for x in items if x["available"] < 0],
                    "open_sales": len(self._sales(db, "open")), "reserved_sales": sum(1 for s in res if self._holds(s, now)),
                    "expired_reservations": sum(1 for s in res if not self._holds(s, now)),
                    "paid_not_delivered": {"count": len(paid), "amount": fmt(sum(s["items_net"] + s["delivery"]["fee"] + s["tax"] for s in paid))},
                    "today": {"date": today, "orders": d["orders"], "revenue": d["net_revenue"], "profit": d["net_profit"], "tax": d["tax"]["net"]},
                    "month": {"key": today[:7], "orders": m["orders"], "revenue": m["net_revenue"], "profit": m["net_profit"],
                              "tax": m["tax"]["net"]}}
        return self.s._read(q)

    def check(self, token):
        self._who(token, "view", "local.check", None)

        def q(db):
            sn = self._selfnamed(db)
            items = self._items(db)
            skus = [i["sku"] for i in items]
            bad = [s for s in skus if not SKU_RE.match(s)]
            overlap = [s for s in skus if s in sn]
            line_bad = [f"{s['id']}:{ln['sku']}" for s in self._sales(db) for ln in s["lines"]
                        if not SKU_RE.match(ln["sku"]) or ln["sku"] in sn]
            sums = {r[0]: r[1:] for r in db.execute("SELECT sku, SUM(qty), SUM(value_delta) FROM li_movements WHERE shop=? GROUP BY sku",
                                                    (self.shop,))}
            off = [i["sku"] for i in items if sums.get(i["sku"], (0, 0)) != (i["on_hand"], i["value"])]
            in_lots = dict(db.execute("SELECT sku, SUM(qty) FROM li_lots WHERE shop=? GROUP BY sku", (self.shop,)).fetchall())
            lots_off = [i["sku"] for i in items if in_lots.get(i["sku"], 0) != i["on_hand"]]
            return {"separate": not bad and not overlap and not line_bad, "local_skus": len(skus), "non_prefixed": bad,
                    "overlap_with_selfnamed": overlap, "sale_lines_not_local": line_bad, "selfnamed_skus_known": len(sn),
                    "ledger_ok": not off, "ledger_mismatch": off, "lots_ok": not lots_off, "lots_mismatch": lots_off,
                    "rules": ["Local SKUs start with L-; Selfnamed SKUs are refused.",
                              "Local stock has its own tables; Selfnamed catalog stock is never read or written here.",
                              "Nothing here creates a Shopify or Selfnamed order."]}
        return self.s._read(q)

    # ------------------------------------------------------------------ demo data
    def seed_demo(self, token):
        """Synthetic opening stock from the local stock plan (3 SKUs, 25 units; landed draft costs). Not real purchases."""
        return [self.create_item(token, {"sku": sku, "ref_sku": ref, "name": name, "unit_cost": cost, "price": price, "low_stock": 3,
                                         "initial_qty": qty, "batch": "DEMO-LOT-1",
                                         "expiry": "2028-06", "request_id": "demo-seed-" + sku})
                for sku, ref, name, cost, price, qty in DEMO_ITEMS]


class Tally(dict):
    """Named cent / count totals that start at zero."""

    def __init__(self, names):
        super().__init__((n, 0) for n in names.split())

    def add(self, **kw):
        for k, v in kw.items():
            self[k] += v

    def view(self, counts):
        return {k: v if k in counts else fmt(v) for k, v in self.items()}


DEMO_ITEMS = (
    ("L-A5857", "A5857", "Vitamin C Serum (local stock)", "18.10", "36.00", 9),
    ("L-A5861", "A5861", "Double Hydration Boost Gel + HA (local stock)", "15.60", "32.00", 8),
    ("L-S0024", "S0024", "Peptide Ageless AM/PM Cream (local stock)", "16.10", "34.00", 8),
)
