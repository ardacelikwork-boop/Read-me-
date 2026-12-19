"""V8.9 Local Inventory (local simulation, development only).

Ardora's OWN physical stock in Orange County (products bought in bulk and held locally), managed by hand from the
owner panel. Same rules as web/localinv.js (browser demo); fixtures/local_vectors.json runs through both.

Strict separation from Selfnamed:
  * local SKUs must look like ``L-A5857``; any SKU of the Selfnamed catalog (ops_products sku / source_sku) and any
    SKU without the ``L-`` prefix is refused, for items and for sale lines;
  * own tables (li_items, li_movements, li_sales) with a CHECK on the prefix; ops_products (Selfnamed catalog,
    its stock field) is only read to learn which SKUs to refuse, never written;
  * no Shopify, Selfnamed, courier, payment or email call exists in this module.

Features: items (SKU, purchase cost, sale price, stock, low-stock level), receive / decrease / correct with an
append-only movement history (SQLite triggers abort UPDATE/DELETE), weighted average cost on receipts, manual local
sales (pickup, hand delivery, Uber) that take stock only when completed (one transaction, all lines or none),
cancel, owner refund with or without restock, quote (no write), daily / monthly sales, stock value and profit
reports in America/Los_Angeles days, and a separation check.

Money is integer cents, rounding half away from zero (profit.div_round).
"""
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import profit as PF
from migrations import Migrator
from opsadmin import Forbidden, Invalid, NotFound, OpsError, Stale, redact

SKU_RE = re.compile(r"^L-[A-Z0-9][A-Z0-9-]{1,19}$")
REF_RE = re.compile(r"^[A-Z0-9]{3,12}$")
SALE_REF_RE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
METHODS = ("pickup", "hand", "uber")
PAYMENTS = {"cash": (0, 0), "card": (2600, 10), "link": (2900, 30)}   # milli-percent, fixed cents (Shopify Basic US 2026)
MILE_TENTH_MILLICENTS = 725                                         # IRS 2026: 72.5 cents per mile
DECREASE_REASONS = ("damaged", "tester", "lost", "expired", "gift", "other")
MAX_QTY, MAX_LINES, DEFAULT_LOW, DEFAULT_PACKAGING = 10000, 20, 3, "1.50"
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


MIGRATIONS = Migrator("localinv", [(1, "V8.9 local inventory (own stock, separate from Selfnamed)", _v1)])


class Conflict(OpsError):
    status = 409


def E(code, msg, status=422, fields=None):
    cls = {403: Forbidden, 404: NotFound, 409: Conflict}.get(status, Invalid)
    if status == 409 and code == "stale":
        cls = Stale
    e = cls(code, msg, fields or {})
    e.status = status
    return e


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


class LocalInventory:
    """Local stock over an opsadmin.OpsStore (same database file, same staff tokens, roles and audit log)."""

    def __init__(self, store):
        self.s = store
        db = store._db()
        MIGRATIONS.apply(db, clock=store.clock)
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
        r = db.execute("SELECT sku,name,ref_sku,unit_cost,price,low_stock,on_hand,active,version FROM li_items "
                       "WHERE shop=? AND sku=?", (self.shop, sku)).fetchone()
        if not r:
            raise E("not_found", "unknown local SKU " + sku, 404)
        return {"sku": r[0], "name": r[1], "ref_sku": r[2], "unit_cost": r[3], "price": r[4], "low_stock": r[5],
                "on_hand": r[6], "active": bool(r[7]), "version": r[8]}

    def _items(self, db):
        rows = db.execute("SELECT sku FROM li_items WHERE shop=? ORDER BY pos", (self.shop,)).fetchall()
        return [self._item(db, r[0]) for r in rows]

    def _save_item(self, db, it):
        db.execute("UPDATE li_items SET name=?, unit_cost=?, price=?, low_stock=?, on_hand=?, active=?, version=?, updated_at=? "
                   "WHERE shop=? AND sku=?", (it["name"], it["unit_cost"], it["price"], it["low_stock"], it["on_hand"],
                                              1 if it["active"] else 0, it["version"], self._now(), self.shop, it["sku"]))

    def _move(self, db, who, sku, kind, qty, after, unit_cost=None, batch=None, reason=None, ref=None):
        t = self._now()
        cur = db.execute("INSERT INTO li_movements(shop,sku,kind,qty,on_hand_after,unit_cost,batch,reason,ref,actor,at,local_date) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (self.shop, sku, kind, qty, after, unit_cost, batch, reason, ref, who[0], t, local_date(t)))
        return {"id": cur.lastrowid, "sku": sku, "kind": kind, "qty": qty, "on_hand_after": after, "unit_cost": fmt(unit_cost),
                "batch": batch, "reason": reason, "ref": ref, "actor": who[0], "at": t, "local_date": local_date(t)}

    @staticmethod
    def _item_view(it):
        return {"sku": it["sku"], "name": it["name"], "ref_sku": it["ref_sku"], "unit_cost": fmt(it["unit_cost"]),
                "price": fmt(it["price"]), "low_stock": it["low_stock"], "on_hand": it["on_hand"], "active": it["active"],
                "version": it["version"], "low": it["active"] and it["on_hand"] <= it["low_stock"],
                "stock_value_cost": fmt(it["on_hand"] * it["unit_cost"]), "stock_value_retail": fmt(it["on_hand"] * it["price"]),
                "unit_margin": fmt(it["price"] - it["unit_cost"])}

    @staticmethod
    def _version(obj, ev, what="item"):
        if ev is None or isinstance(ev, bool) or not isinstance(ev, (int, str)) or str(ev) != str(obj["version"]):
            raise E("stale", f"this {what} changed; reload", 409)

    def _run(self, who, action, target, fn):
        return self.s._gtx(who, action, target, fn)

    # ------------------------------------------------------------------ items
    def create_item(self, token, d):
        d = d or {}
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
            batch = text(d.get("batch"), "batch", 40) or None
            pos = db.execute("SELECT COALESCE(MAX(pos),0)+1 FROM li_items WHERE shop=?", (self.shop,)).fetchone()[0]
            db.execute("INSERT INTO li_items(shop,sku,name,ref_sku,unit_cost,price,low_stock,on_hand,active,version,created_at,updated_at,pos) "
                       "VALUES (?,?,?,?,?,?,?,?,1,1,?,?,?)", (self.shop, sku, name, ref, cost, price, low, q, self._now(), self._now(), pos))
            if q > 0:
                self._move(db, who, sku, "receive", q, q, unit_cost=cost, batch=batch, reason="opening stock")
            self.s._audit(db, who, "local.item.create", sku, True, {"initial_qty": q})
            return self._item_view(self._item(db, sku))
        return self._run(who, "local.item.create", d.get("sku"), tx)

    def update_item(self, token, sku, changes, expected_version):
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
            diff = [k for k in nx if nx[k] != it[k]]
            if not diff:
                raise E("no_change", "nothing changed", 422)
            it.update(nx)
            it["version"] += 1
            self._save_item(db, it)
            self.s._audit(db, who, "local.item.update", it["sku"], True, {"fields": diff})
            return self._item_view(it)
        return self._run(who, "local.item.update", sku, tx)

    def adjust(self, token, sku, b):
        b = b or {}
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
            if kind == "receive":
                q = qty_of(b.get("qty"), "qty")
                cost = None if _blank(b.get("unit_cost")) else money(b.get("unit_cost"), "unit_cost")
                if cost is not None:
                    it["unit_cost"] = div_round(it["on_hand"] * it["unit_cost"] + q * cost, it["on_hand"] + q)
                it["on_hand"] += q
                m = self._move(db, who, it["sku"], "receive", q, it["on_hand"], unit_cost=cost, batch=batch,
                               reason=red(text(b.get("reason"), "reason", 120)) or None)
            elif kind == "decrease":
                q = qty_of(b.get("qty"), "qty")
                if b.get("reason") not in DECREASE_REASONS:
                    raise E("invalid_value", "reason: " + ", ".join(DECREASE_REASONS), 422, {"reason": ", ".join(DECREASE_REASONS)})
                if q > it["on_hand"]:
                    raise E("insufficient_stock", f"only {it['on_hand']} on hand", 409, {"qty": f"only {it['on_hand']} on hand"})
                it["on_hand"] -= q
                note = red(text(b.get("note"), "note", 120))
                m = self._move(db, who, it["sku"], "decrease", -q, it["on_hand"], batch=batch,
                               reason=b["reason"] + (": " + note if note else ""))
            else:
                counted = qty_of(b.get("counted"), "counted", 0)
                why = red(text(b.get("reason"), "reason", 120, True))
                if counted == it["on_hand"]:
                    raise E("no_change", "count equals stock", 422)
                delta = counted - it["on_hand"]
                it["on_hand"] = counted
                m = self._move(db, who, it["sku"], "correct", delta, counted, batch=batch, reason=why)
            it["version"] += 1
            self._save_item(db, it)
            self.s._audit(db, who, action, it["sku"], True, {"qty": m["qty"], "on_hand": it["on_hand"]})
            return {"item": self._item_view(it), "movement": m}
        return self._run(who, action, sku, tx)

    # ------------------------------------------------------------------ sales
    def _parse_sale(self, db, b):
        b = b or {}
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
            out.append({"sku": sku, "name": it["name"], "qty": q, "unit_price": price, "unit_cost": None})
            subtotal += q * price
        discount = money(b.get("discount"), "discount", "0")
        if discount > subtotal:
            raise E("invalid_value", "discount is larger than the items", 422, {"discount": "larger than items"})
        d = b.get("delivery") if isinstance(b.get("delivery"), dict) else {}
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
        pay = b.get("payment")
        if pay not in PAYMENTS:
            raise E("invalid_value", "payment: cash, card or link", 422, {"payment": "cash, card or link"})
        ref = None if _blank(b.get("ref")) else text(b.get("ref"), "ref", 40, True)
        if ref is not None and not SALE_REF_RE.match(ref):
            raise E("invalid_value", "ref: letters, digits, . _ -", 422, {"ref": "letters, digits, . _ -"})
        return {"ref": ref, "lines": out, "subtotal": subtotal, "discount": discount, "items_net": subtotal - discount,
                "delivery": {"method": method, "fee": fee, "cost": cost, "miles_tenths": miles},
                "payment": {"method": pay, "fee": None}, "packaging": money(b.get("packaging"), "packaging", DEFAULT_PACKAGING),
                "tax": money(b.get("tax"), "tax", "0"), "note": red(text(b.get("note"), "note", 200)) or None}

    @staticmethod
    def _pay_fee(s):
        pct, fixed = PAYMENTS[s["payment"]["method"]]
        total = s["items_net"] + s["delivery"]["fee"] + s["tax"]
        return PF.of_pct(total, pct) + fixed if total > 0 and (pct or fixed) else 0

    @staticmethod
    def _profit(s):
        cogs = sum(l["qty"] * l["unit_cost"] for l in s["lines"])
        return cogs, s["items_net"] + s["delivery"]["fee"] - cogs - s["payment"]["fee"] - s["packaging"] - s["delivery"]["cost"]

    def _sale_view(self, s):
        mt = s["delivery"]["miles_tenths"]
        v = {"id": s["id"], "ref": s["ref"], "status": s["status"], "version": s["version"],
             "lines": [{"sku": l["sku"], "name": l["name"], "qty": l["qty"], "unit_price": fmt(l["unit_price"]),
                        "unit_cost": fmt(l["unit_cost"]), "line_total": fmt(l["qty"] * l["unit_price"])} for l in s["lines"]],
             "subtotal": fmt(s["subtotal"]), "discount": fmt(s["discount"]), "items_net": fmt(s["items_net"]),
             "delivery": {"method": s["delivery"]["method"], "fee": fmt(s["delivery"]["fee"]), "cost": fmt(s["delivery"]["cost"]),
                          "miles": None if mt is None else f"{mt // 10}.{mt % 10}"},
             "payment": {"method": s["payment"]["method"], "fee": fmt(s["payment"]["fee"])}, "packaging": fmt(s["packaging"]),
             "tax": fmt(s["tax"]), "cogs": None, "profit": None, "note": s["note"], "created_at": s["created_at"],
             "completed_at": s["completed_at"], "local_date": s["local_date"], "refunded_at": s["refunded_at"],
             "refund_local_date": s["refund_local_date"], "restocked": s["restocked"]}
        if s["status"] in ("completed", "refunded"):
            c, p = self._profit(s)
            v["cogs"], v["profit"] = fmt(c), fmt(p)
        return v

    def _sale(self, db, sid):
        r = db.execute("SELECT data FROM li_sales WHERE shop=? AND sale_id=?", (self.shop, sid)).fetchone()
        if not r:
            raise E("not_found", "unknown sale " + str(sid), 404)
        return json.loads(r[0])

    def _sales(self, db):
        return [json.loads(r[0]) for r in db.execute("SELECT data FROM li_sales WHERE shop=? ORDER BY seq", (self.shop,))]

    def _store_sale(self, db, s, new=False):
        if new:
            db.execute("INSERT INTO li_sales(shop,sale_id,seq,ref,status,version,data) VALUES (?,?,?,?,?,?,?)",
                       (self.shop, s["id"], int(s["id"][3:]), s["ref"], s["status"], s["version"], json.dumps(s, sort_keys=True)))
        else:
            db.execute("UPDATE li_sales SET status=?, version=?, data=? WHERE shop=? AND sale_id=?",
                       (s["status"], s["version"], json.dumps(s, sort_keys=True), self.shop, s["id"]))

    def _complete(self, db, who, s):
        short = {}
        for i, l in enumerate(s["lines"]):
            it = self._item(db, l["sku"])
            if not it["active"]:
                short[f"lines.{i}.sku"] = "inactive"
            elif it["on_hand"] < l["qty"]:
                short[f"lines.{i}.qty"] = f"only {it['on_hand']} of {l['sku']} on hand"
        if short:
            raise E("insufficient_stock", "not enough stock: " + "; ".join(short.values()), 409, short)
        for l in s["lines"]:
            it = self._item(db, l["sku"])
            cur = db.execute("UPDATE li_items SET on_hand=on_hand-?, version=version+1, updated_at=? "
                             "WHERE shop=? AND sku=? AND on_hand>=? AND active=1",
                             (l["qty"], self._now(), self.shop, l["sku"], l["qty"]))
            if cur.rowcount != 1:  # raced with another write: the whole transaction rolls back
                raise E("insufficient_stock", "stock changed; reload", 409, {l["sku"]: "changed"})
            l["unit_cost"] = it["unit_cost"]
            self._move(db, who, l["sku"], "sale", -l["qty"], it["on_hand"] - l["qty"], ref=s["id"])
        s["payment"]["fee"] = self._pay_fee(s)
        s["status"] = "completed"
        s["completed_at"] = self._now()
        s["local_date"] = local_date(s["completed_at"])

    def create_sale(self, token, b):
        b = b if isinstance(b, dict) else {}
        who = self._who(token, "local", "local.sale.create", None)

        def tx(db):
            s = self._parse_sale(db, b)
            if s["ref"] is not None and db.execute("SELECT 1 FROM li_sales WHERE shop=? AND ref=?", (self.shop, s["ref"])).fetchone():
                raise E("duplicate_ref", "a sale with this ref exists", 409, {"ref": "exists"})
            seq = db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM li_sales WHERE shop=?", (self.shop,)).fetchone()[0]
            s.update({"id": f"LS-{seq:06d}", "status": "open", "version": 1, "created_at": self._now(), "completed_at": None,
                      "local_date": None, "refunded_at": None, "refund_local_date": None, "restocked": None})
            if b.get("complete") is True:
                self._complete(db, who, s)
            self._store_sale(db, s, new=True)
            self.s._audit(db, who, "local.sale.create", s["id"], True, {"status": s["status"], "method": s["delivery"]["method"]})
            return self._sale_view(s)
        return self._run(who, "local.sale.create", None, tx)

    def sale_action(self, token, sid, act, b=None):
        b = b if isinstance(b, dict) else {}
        if act not in ("complete", "cancel", "refund"):
            self.s.authenticate(token)
            raise E("not_found", "unknown action", 404)
        action = "local.sale." + act
        who = self._who(token, "local_owner" if act == "refund" else "local", action, sid)

        def tx(db):
            s = self._sale(db, sid)
            self._version(s, b.get("expected_version"), "sale")
            if act == "complete":
                if s["status"] != "open":
                    raise E("invalid_state", "sale is " + s["status"], 422)
                self._complete(db, who, s)
            elif act == "cancel":
                if s["status"] != "open":
                    raise E("invalid_state", "only open sales can be cancelled", 422)
                s["status"] = "cancelled"
            else:
                if s["status"] != "completed":
                    raise E("invalid_state", "only completed sales can be refunded", 422)
                if not isinstance(b.get("restock"), bool):
                    raise E("invalid_value", "restock: true (unopened, back to stock) or false (written off)", 422, {"restock": "true/false"})
                text(b.get("reason"), "reason", 120, True)
                if b["restock"]:
                    for l in s["lines"]:
                        it = self._item(db, l["sku"])
                        it["on_hand"] += l["qty"]
                        it["version"] += 1
                        self._save_item(db, it)
                        self._move(db, who, l["sku"], "return", l["qty"], it["on_hand"], ref=s["id"], reason="refund, restocked")
                s.update({"status": "refunded", "refunded_at": self._now(), "restocked": b["restock"]})
                s["refund_local_date"] = local_date(s["refunded_at"])
            s["version"] += 1
            self._store_sale(db, s)
            self.s._audit(db, who, action, s["id"], True, {"status": s["status"]})
            return self._sale_view(s)
        return self._run(who, action, sid, tx)

    def quote(self, token, b):
        self._who(token, "view", "local.quote", None)

        def q(db):
            s = self._parse_sale(db, b)
            for l in s["lines"]:
                l["unit_cost"] = self._item(db, l["sku"])["unit_cost"]
            s["payment"]["fee"] = self._pay_fee(s)
            s.update({"id": None, "version": 1, "status": "completed", "created_at": None, "completed_at": None, "local_date": None,
                      "refunded_at": None, "refund_local_date": None, "restocked": None})
            v = self._sale_view(s)
            v["status"] = "quote"
            v["stock_ok"] = all(self._item(db, l["sku"])["on_hand"] >= l["qty"] for l in s["lines"])
            return v
        return self.s._read(q)

    # ------------------------------------------------------------------ reads and reports
    def items(self, token):
        self._who(token, "view", "local.items", None)
        return self.s._read(lambda db: [self._item_view(i) for i in self._items(db)])

    def movements(self, token, sku=None, limit=200):
        self._who(token, "view", "local.movements", sku)
        try:
            lim = max(1, min(int(limit or 200), 1000))
        except (TypeError, ValueError):
            lim = 200

        def q(db):
            sql = "SELECT id,sku,kind,qty,on_hand_after,unit_cost,batch,reason,ref,actor,at,local_date FROM li_movements WHERE shop=?"
            args = [self.shop]
            if sku:
                sql += " AND sku=?"
                args.append(sku)
            rows = db.execute(sql + " ORDER BY id DESC LIMIT ?", args + [lim]).fetchall()
            keys = ("id", "sku", "kind", "qty", "on_hand_after", "unit_cost", "batch", "reason", "ref", "actor", "at", "local_date")
            out = []
            for r in rows:
                m = dict(zip(keys, r))
                m["unit_cost"] = fmt(m["unit_cost"])
                out.append(m)
            return out
        return self.s._read(q)

    def sales(self, token, status=None, limit=100):
        self._who(token, "view", "local.sales", None)
        try:
            lim = max(1, min(int(limit or 100), 1000))
        except (TypeError, ValueError):
            lim = 100

        def q(db):
            rows = [s for s in self._sales(db) if not status or s["status"] == status]
            return [self._sale_view(s) for s in reversed(rows[-lim:])]
        return self.s._read(q)

    def _report(self, db, period, key):
        if period not in ("day", "month"):
            raise E("invalid_value", "period: day or month", 422, {"period": "day or month"})
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}" if period == "day" else r"\d{4}-\d{2}", key or "") or not valid_key(key):
            raise E("invalid_value", "date: YYYY-MM-DD or YYYY-MM", 422, {"date": "format"})

        def in_period(d):
            return bool(d) and (d == key if period == "day" else d[:7] == key)
        sales, items = self._sales(db), self._items(db)
        t = dict.fromkeys(("orders", "units", "subtotal", "discounts", "items_net", "delivery_fees", "cogs", "payment_fees",
                           "packaging", "delivery_costs", "profit"), 0)
        by_m = {m: {"orders": 0, "revenue": 0, "delivery_costs": 0, "profit": 0} for m in METHODS}
        by_sku, days = {}, {}
        for s in sales:
            if s["status"] in ("completed", "refunded") and in_period(s["local_date"]):
                cogs, p = self._profit(s)
                rev = s["items_net"] + s["delivery"]["fee"]
                t["orders"] += 1
                t["subtotal"] += s["subtotal"]
                t["discounts"] += s["discount"]
                t["items_net"] += s["items_net"]
                t["delivery_fees"] += s["delivery"]["fee"]
                t["cogs"] += cogs
                t["payment_fees"] += s["payment"]["fee"]
                t["packaging"] += s["packaging"]
                t["delivery_costs"] += s["delivery"]["cost"]
                t["profit"] += p
                for l in s["lines"]:
                    t["units"] += l["qty"]
                    b = by_sku.setdefault(l["sku"], {"units": 0, "revenue": 0})
                    b["units"] += l["qty"]
                    b["revenue"] += l["qty"] * l["unit_price"]
                bm = by_m[s["delivery"]["method"]]
                bm["orders"] += 1
                bm["revenue"] += rev
                bm["delivery_costs"] += s["delivery"]["cost"]
                bm["profit"] += p
                dd = days.setdefault(s["local_date"], {"orders": 0, "revenue": 0, "profit": 0, "refunds": 0})
                dd["orders"] += 1
                dd["revenue"] += rev
                dd["profit"] += p
        rf = {"count": 0, "revenue": 0, "cogs_reversed": 0, "profit_effect": 0}
        for s in sales:
            if s["status"] == "refunded" and in_period(s["refund_local_date"]):
                cogs, _ = self._profit(s)
                rev = s["items_net"] + s["delivery"]["fee"]
                back = cogs if s["restocked"] else 0
                rf["count"] += 1
                rf["revenue"] += rev
                rf["cogs_reversed"] += back
                rf["profit_effect"] += back - rev
                dd = days.setdefault(s["refund_local_date"], {"orders": 0, "revenue": 0, "profit": 0, "refunds": 0})
                dd["refunds"] += 1
                dd["profit"] += back - rev
        end = key if period == "day" else key + "-99"
        units = {}
        for sku, q in db.execute("SELECT sku, qty FROM li_movements WHERE shop=? AND local_date<=? ORDER BY id", (self.shop, end)):
            units[sku] = units.get(sku, 0) + q
        stock = [{"sku": i["sku"], "units": units.get(i["sku"], 0), "value_cost": fmt(units.get(i["sku"], 0) * i["unit_cost"]),
                  "value_retail": fmt(units.get(i["sku"], 0) * i["price"])} for i in items]
        vc = sum(units.get(i["sku"], 0) * i["unit_cost"] for i in items)
        vr = sum(units.get(i["sku"], 0) * i["price"] for i in items)
        revenue = t["items_net"] + t["delivery_fees"]
        net = t["profit"] + rf["profit_effect"]
        out = {"period": period, "key": key, "timezone": "America/Los_Angeles", "orders": t["orders"], "units": t["units"]}
        for k in ("subtotal", "discounts", "items_net", "delivery_fees", "cogs", "payment_fees", "packaging", "delivery_costs"):
            out[k] = fmt(t[k])
        out["revenue"] = fmt(revenue)
        out["gross_profit"] = fmt(t["profit"])
        out["refunds"] = {"count": rf["count"], "revenue": fmt(rf["revenue"]), "cogs_reversed": fmt(rf["cogs_reversed"]),
                          "profit_effect": fmt(rf["profit_effect"])}
        out["net_revenue"] = fmt(revenue - rf["revenue"])
        out["net_profit"] = fmt(net)
        out["margin_pct"] = bp(net, revenue - rf["revenue"])
        out["avg_order"] = fmt(div_round(revenue, t["orders"])) if t["orders"] else None
        out["by_method"] = [{"method": m, "orders": by_m[m]["orders"], "revenue": fmt(by_m[m]["revenue"]),
                             "delivery_costs": fmt(by_m[m]["delivery_costs"]), "profit": fmt(by_m[m]["profit"])} for m in METHODS]
        out["by_sku"] = [{"sku": k, "units": by_sku[k]["units"], "revenue": fmt(by_sku[k]["revenue"])} for k in sorted(by_sku)]
        out["days"] = [{"date": k, "orders": days[k]["orders"], "revenue": fmt(days[k]["revenue"]), "profit": fmt(days[k]["profit"]),
                        "refunds": days[k]["refunds"]} for k in sorted(days)]
        out["stock_end"] = {"units": sum(x["units"] for x in stock), "value_cost": fmt(vc), "value_retail": fmt(vr), "items": stock,
                            "note": "units at the end of the period from the movement history, valued at the current average cost and price"}
        return out

    def report(self, token, period, key):
        self._who(token, "view", "local.report", None)
        return self.s._read(lambda db: self._report(db, period, key))

    def summary(self, token):
        self._who(token, "view", "local.summary", None)

        def q(db):
            items = [self._item_view(i) for i in self._items(db)]
            raw = self._items(db)
            today = local_date(self._now())
            d, m = self._report(db, "day", today), self._report(db, "month", today[:7])
            open_n = db.execute("SELECT COUNT(*) FROM li_sales WHERE shop=? AND status='open'", (self.shop,)).fetchone()[0]
            return {"items": items,
                    "totals": {"skus": len(items), "units": sum(i["on_hand"] for i in raw),
                               "value_cost": fmt(sum(i["on_hand"] * i["unit_cost"] for i in raw)),
                               "value_retail": fmt(sum(i["on_hand"] * i["price"] for i in raw))},
                    "low_stock": [{"sku": x["sku"], "on_hand": x["on_hand"], "low_stock": x["low_stock"]} for x in items if x["low"]],
                    "open_sales": open_n,
                    "today": {"date": today, "orders": d["orders"], "revenue": d["net_revenue"], "profit": d["net_profit"]},
                    "month": {"key": today[:7], "orders": m["orders"], "revenue": m["net_revenue"], "profit": m["net_profit"]}}
        return self.s._read(q)

    def check(self, token):
        self._who(token, "view", "local.check", None)

        def q(db):
            sn = self._selfnamed(db)
            skus = [r[0] for r in db.execute("SELECT sku FROM li_items WHERE shop=? ORDER BY pos", (self.shop,))]
            bad = [s for s in skus if not SKU_RE.match(s)]
            overlap = [s for s in skus if s in sn]
            line_bad = [f"{s['id']}:{l['sku']}" for s in self._sales(db) for l in s["lines"] if not SKU_RE.match(l["sku"]) or l["sku"] in sn]
            return {"separate": not bad and not overlap and not line_bad, "local_skus": len(skus), "non_prefixed": bad,
                    "overlap_with_selfnamed": overlap, "sale_lines_not_local": line_bad, "selfnamed_skus_known": len(sn),
                    "rules": ["Local SKUs start with L-; Selfnamed SKUs are refused.",
                              "Local stock has its own tables; Selfnamed catalog stock is never read or written here.",
                              "Nothing here creates a Shopify or Selfnamed order."]}
        return self.s._read(q)

    # ------------------------------------------------------------------ demo data
    def seed_demo(self, token):
        """Synthetic opening stock from the local stock plan (3 SKUs, 25 units; landed draft costs). Not real purchases."""
        out = []
        for sku, ref, name, cost, price, qty in DEMO_ITEMS:
            out.append(self.create_item(token, {"sku": sku, "ref_sku": ref, "name": name, "unit_cost": cost, "price": price,
                                                "low_stock": 3, "initial_qty": qty, "batch": "DEMO-BATCH-1"}))
        return out


DEMO_ITEMS = (
    ("L-A5857", "A5857", "Vitamin C Serum (local stock)", "18.10", "36.00", 9),
    ("L-A5861", "A5861", "Double Hydration Boost Gel + HA (local stock)", "15.60", "32.00", 8),
    ("L-S0024", "S0024", "Peptide Ageless AM/PM Cream (local stock)", "16.10", "34.00", 8),
)
