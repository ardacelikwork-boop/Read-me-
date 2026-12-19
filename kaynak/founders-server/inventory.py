"""
Ardora Reward Inventory (V8.2). Physical rewards come first from Ardora's OWN local stock: 3D-printed accessories,
key chains, modular collection pieces, skincare stands, mirrors, personalised items, skincare products, gift boxes and
members-only limited pieces. Standard library only; shares the Founders database.

Rules:
  * every gift is a DRAFT until the owner activates it, and activation needs a verified unit cost, packaging and
    shipping cost, a photo, stock or in-house capacity, and dates (nothing is distributed on guessed costs);
  * a gift with nothing left to promise closes for distribution automatically and reopens when stock comes back;
  * 3D-printed (in-house) gifts are promised only up to on-hand stock + what the printer can make before the gift's
    end date (capacity_per_week); never more;
  * reservations, releases and shipments are written inside the caller's transaction (atomic with the claim);
  * production and purchasing are SUGGESTIONS and ALERTS only (auto_order False). Nothing is made or bought here.
"""
import csv
import io
import json
import math

import founders as F

CATEGORIES = ("3d_accessory", "keychain", "modular_collectible", "skincare_stand", "premium_mirror", "personalised",
              "skincare_product", "gift_box", "members_only_limited")
GIFT_CLASSES = ("small", "premium", "full_size")
# owner's provisional minimum order per gift class (2026-12-17 V8.2 brief); a campaign may override it
CLASS_MIN_ORDER = {"small": 50.0, "premium": 75.0, "full_size": 100.0}

SCHEMA = """
CREATE TABLE IF NOT EXISTS reward_gifts (
  sku TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  gift_class TEXT NOT NULL DEFAULT 'small',
  photo_url TEXT,
  description TEXT,
  unit_cost REAL,                 -- real production or purchase cost (USD); NULL = unknown
  packaging_cost REAL,
  shipping_cost REAL,             -- extra shipping cost when packed with an order (USD)
  cost_verified INTEGER NOT NULL DEFAULT 0,
  on_hand INTEGER NOT NULL DEFAULT 0,
  reserved INTEGER NOT NULL DEFAULT 0,
  min_stock INTEGER NOT NULL DEFAULT 0,
  made_in_house INTEGER NOT NULL DEFAULT 0,   -- 3D printed by Ardora
  production_days INTEGER,        -- days to make one batch
  capacity_per_week INTEGER NOT NULL DEFAULT 0,
  tiers TEXT NOT NULL DEFAULT '["member","gold","elite"]',
  min_order REAL,                 -- NULL = the class minimum (CLASS_MIN_ORDER)
  starts_at INTEGER,
  ends_at INTEGER,
  distribution_limit INTEGER,     -- total pieces that may ever be given out (NULL = stock/capacity only)
  distributed INTEGER NOT NULL DEFAULT 0,
  members_only INTEGER NOT NULL DEFAULT 1,
  shopify_variant_id TEXT,        -- $0 gift variant used by the theme after the customer accepts the gift
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','paused','retired')),
  approved_by TEXT,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS gift_moves (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  sku TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('reserve','release','ship','produce','receive','adjust')),
  qty INTEGER NOT NULL,
  ref TEXT,
  actor TEXT
);
"""

FIELDS = ("sku", "name", "category", "gift_class", "photo_url", "description", "unit_cost", "packaging_cost", "shipping_cost",
          "cost_verified", "on_hand", "min_stock", "made_in_house", "production_days", "capacity_per_week", "tiers",
          "min_order", "starts_at", "ends_at", "distribution_limit", "members_only", "shopify_variant_id")
TEMPLATE_COLUMNS = FIELDS


def _row(db, sku):
    cur = db.execute("SELECT * FROM reward_gifts WHERE sku=?", (sku,))
    r = cur.fetchone()
    return dict(zip([c[0] for c in cur.description], r)) if r else None


def promisable(db, sku, now, g=None):
    """Pieces that can still be promised: on hand + what the printer can still make before the end date - reserved,
    capped by the distribution limit."""
    g = g or _row(db, sku)
    if not g:
        return 0
    can = g["on_hand"] - g["reserved"]
    if g["made_in_house"] and g["capacity_per_week"] and g["ends_at"]:
        lead = (g["production_days"] or 0) * F.DAY
        weeks = max(0, (g["ends_at"] - now - lead)) // (7 * F.DAY)
        can += int(weeks) * g["capacity_per_week"]
    if g["distribution_limit"] is not None:
        can = min(can, g["distribution_limit"] - g["distributed"] - g["reserved"])
    return max(can, 0)


def open_for(db, sku, now, tier=None, order_total=None):
    """(True, None) if the gift can be given now, else (False, reason). Used by rewards, milestones and gift offers."""
    g = _row(db, sku)
    if not g:
        return False, "unknown_gift"
    if g["status"] != "active":
        return False, "not_active"
    if g["starts_at"] and now < g["starts_at"] or g["ends_at"] and now > g["ends_at"]:
        return False, "outside_dates"
    if tier and tier not in json.loads(g["tiers"]):
        return False, "tier"
    if order_total is not None and order_total < min_order(g) - 0.005:
        return False, "below_min_order"
    if promisable(db, sku, now, g) < 1:
        return False, "sold_out"
    return True, None


def min_order(g):
    return float(g["min_order"]) if g["min_order"] is not None else CLASS_MIN_ORDER[g["gift_class"]]


def landed_cost(g):
    parts = (g["unit_cost"], g["packaging_cost"], g["shipping_cost"])
    return None if any(p is None for p in parts) else round(sum(parts), 2)


def reserve(db, sku, qty, ref, now, actor="system"):
    """Inside the caller's transaction. Raises Rejected when nothing can be promised (closes distribution)."""
    g = _row(db, sku)
    if not g or g["status"] != "active" or promisable(db, sku, now, g) < qty:
        raise F.Rejected("gift_unavailable", "This gift is not available right now.")
    db.execute("UPDATE reward_gifts SET reserved=reserved+?, updated_at=? WHERE sku=?", (qty, now, sku))
    db.execute("INSERT INTO gift_moves(at,sku,kind,qty,ref,actor) VALUES (?,?,?,?,?,?)", (now, sku, "reserve", qty, ref, actor))
    if g["reserved"] + qty > g["on_hand"]:  # promised from future production: make sure the owner sees it
        db.execute("INSERT INTO security_events(at,kind,severity,subject,detail) VALUES (?,?,?,?,?)",
                   (now, "gift_needs_production", "info", "gift:" + sku, json.dumps({"short": g["reserved"] + qty - g["on_hand"]})))


def release(db, sku, qty, ref, now, actor="system"):
    n = db.execute("UPDATE reward_gifts SET reserved=reserved-?, updated_at=? WHERE sku=? AND reserved>=?", (qty, now, sku, qty)).rowcount
    if n:
        db.execute("INSERT INTO gift_moves(at,sku,kind,qty,ref,actor) VALUES (?,?,?,?,?,?)", (now, sku, "release", qty, ref, actor))
    return bool(n)


def ship(db, sku, qty, ref, now, actor="system"):
    n = db.execute("UPDATE reward_gifts SET reserved=reserved-?, on_hand=on_hand-?, distributed=distributed+?, updated_at=? "
                   "WHERE sku=? AND reserved>=? AND on_hand>=?", (qty, qty, qty, now, sku, qty, qty)).rowcount
    if not n:
        raise F.Rejected("not_in_stock", "Not enough pieces on hand to ship; produce or receive stock first.")
    db.execute("INSERT INTO gift_moves(at,sku,kind,qty,ref,actor) VALUES (?,?,?,?,?,?)", (now, sku, "ship", qty, ref, actor))


class Inventory:
    def __init__(self, founders):
        self.f = founders
        db = self.f._connect()
        db.executescript(SCHEMA)
        db.close()

    # ------------------------------------------------------------ catalogue
    def gift_upsert(self, actor, **fields):
        """Create or edit a gift. Any edit puts an active gift back to draft only if cost fields change."""
        bad = set(fields) - set(FIELDS)
        if bad or not fields.get("sku"):
            raise F.Rejected("bad_gift", "Unknown fields or missing SKU: %s" % ", ".join(sorted(bad)))
        if "category" in fields and fields["category"] not in CATEGORIES:
            raise F.Rejected("bad_gift", "Category must be one of: " + ", ".join(CATEGORIES))
        if "gift_class" in fields and fields["gift_class"] not in GIFT_CLASSES:
            raise F.Rejected("bad_gift", "Gift class must be small, premium or full_size.")
        if "tiers" in fields and not isinstance(fields["tiers"], str):
            fields["tiers"] = json.dumps(list(fields["tiers"]))
        for k in ("unit_cost", "packaging_cost", "shipping_cost"):
            if fields.get(k) is not None and float(fields[k]) < 0:
                raise F.Rejected("bad_gift", "Costs cannot be negative.")

        def tx(db):
            now = self.f._now()
            old = _row(db, fields["sku"])
            if not old:
                if not fields.get("name") or not fields.get("category"):
                    raise F.Rejected("bad_gift", "A new gift needs a name and a category.")
                cols = list(fields) + ["updated_at"]
                db.execute("INSERT INTO reward_gifts(%s) VALUES (%s)" % (",".join(cols), ",".join("?" * len(cols))),  # nosec B608
                           [fields[c] for c in fields] + [now])
                return {"sku": fields["sku"], "status": "draft"}
            sets = {k: v for k, v in fields.items() if k != "sku"}
            if old["status"] == "active" and any(k in sets and sets[k] != old[k] for k in ("unit_cost", "packaging_cost", "shipping_cost")):
                sets["status"], sets["cost_verified"] = "draft", 0   # changed cost -> needs approval again
            if sets:
                db.execute("UPDATE reward_gifts SET %s, updated_at=? WHERE sku=?" % ",".join(k + "=?" for k in sets),  # nosec B608
                           list(sets.values()) + [now, fields["sku"]])
            self.f._log(db, "gift_updated", None, None, {"sku": fields["sku"], "actor": actor, "fields": sorted(sets)})
            return {"sku": fields["sku"], "status": sets.get("status", old["status"])}
        return self.f._run(tx)

    def activation_problems(self, g):
        p = []
        if not g["cost_verified"] or landed_cost(g) is None or not g["unit_cost"]:
            p.append("verified unit, packaging and shipping cost")
        if not g["photo_url"]:
            p.append("photo")
        if g["on_hand"] < 1 and not (g["made_in_house"] and g["capacity_per_week"] > 0):
            p.append("stock or in-house capacity")
        if g["made_in_house"] and not g["production_days"]:
            p.append("production time")
        if not g["ends_at"]:
            p.append("end date")
        return p

    def gift_activate(self, sku, actor):
        def tx(db):
            g = _row(db, sku)
            if not g:
                raise F.Rejected("unknown_gift", "Unknown gift.")
            p = self.activation_problems(g)
            if p:
                raise F.Rejected("cost_missing", "Before activation add: " + ", ".join(p) + ".")
            db.execute("UPDATE reward_gifts SET status='active', approved_by=?, updated_at=? WHERE sku=?", (actor, self.f._now(), sku))
            return "active"
        return self.f._run(tx)

    def gift_pause(self, sku, actor):
        return self.f._run(lambda db: db.execute("UPDATE reward_gifts SET status='paused', updated_at=? WHERE sku=? AND status='active'",
                                                 (self.f._now(), sku)).rowcount)

    def record_stock(self, sku, qty, actor, kind="produce"):
        """Pieces were printed / received / counted. The only way stock goes up (no automatic production)."""
        if kind not in ("produce", "receive", "adjust"):
            raise F.Rejected("bad_move", "Use produce, receive or adjust.")

        def tx(db):
            now = self.f._now()
            if not db.execute("UPDATE reward_gifts SET on_hand=on_hand+?, updated_at=? WHERE sku=? AND on_hand+?>=0",
                              (int(qty), now, sku, int(qty))).rowcount:
                raise F.Rejected("bad_move", "Unknown gift or stock would go below zero.")
            db.execute("INSERT INTO gift_moves(at,sku,kind,qty,ref,actor) VALUES (?,?,?,?,?,?)", (now, sku, kind, int(qty), None, actor))
            return _row(db, sku)["on_hand"]
        return self.f._run(tx)

    def gift(self, sku):
        db = self.f._connect()
        try:
            g = _row(db, sku)
            if g:
                g["promisable"] = promisable(db, sku, self.f._now(), g)
                g["landed_cost"] = landed_cost(g)
                g["min_order_effective"] = min_order(g)
            return g
        finally:
            db.close()

    def catalogue(self, tier=None, order_total=None):
        """What the customer panel shows: open gifts with their minimum order (no costs)."""
        db = self.f._connect()
        try:
            now = self.f._now()
            out = []
            for (sku,) in db.execute("SELECT sku FROM reward_gifts ORDER BY sku").fetchall():
                ok, why = open_for(db, sku, now, tier, order_total)
                g = _row(db, sku)
                if g["status"] == "active":
                    out.append({"sku": sku, "name": g["name"], "category": g["category"], "photo_url": g["photo_url"],
                                "min_order": min_order(g), "open": ok, "reason": why})
            return out
        finally:
            db.close()

    # ------------------------------------------------------------ alerts and suggestions (never automatic)
    def alerts(self):
        db = self.f._connect()
        try:
            now = self.f._now()
            out = []
            for (sku,) in db.execute("SELECT sku FROM reward_gifts WHERE status!='retired'").fetchall():
                g = _row(db, sku)
                avail = g["on_hand"] - g["reserved"]
                if g["status"] == "active" and promisable(db, sku, now, g) < 1:
                    out.append({"sku": sku, "alert": "closed_sold_out"})
                if avail <= g["min_stock"]:
                    out.append({"sku": sku, "alert": "below_min_stock", "available": avail, "min_stock": g["min_stock"]})
                if g["reserved"] > g["on_hand"]:
                    out.append({"sku": sku, "alert": "promised_from_production", "to_make": g["reserved"] - g["on_hand"]})
                if landed_cost(g) is None or not g["cost_verified"]:
                    out.append({"sku": sku, "alert": "cost_not_verified"})
            return out
        finally:
            db.close()

    def suggestions(self, horizon_days=30):
        """Production (3D) or purchase suggestions to cover reservations and the minimum stock, with the printer's
        capacity and the cost. auto_order is always False."""
        db = self.f._connect()
        try:
            out = []
            for (sku,) in db.execute("SELECT sku FROM reward_gifts WHERE status IN ('active','paused')").fetchall():
                g = _row(db, sku)
                need = max(g["reserved"] + g["min_stock"] - g["on_hand"], 0)
                if not need:
                    continue
                row = {"sku": sku, "name": g["name"], "quantity": need, "auto_order": False,
                       "estimated_cost": None if g["unit_cost"] is None else round(need * g["unit_cost"], 2)}
                if g["made_in_house"]:
                    weeks = math.ceil(need / g["capacity_per_week"]) if g["capacity_per_week"] else None
                    row.update(action="print", weeks_needed=weeks,
                               fits_horizon=bool(weeks is not None and weeks * 7 + (g["production_days"] or 0) <= horizon_days))
                else:
                    row.update(action="purchase")
                out.append(row)
            return out
        finally:
            db.close()

    # ------------------------------------------------------------ template (owner fills it in)
    def export_csv(self):
        db = self.f._connect()
        try:
            cur = db.execute("SELECT %s FROM reward_gifts ORDER BY sku" % ",".join(TEMPLATE_COLUMNS))  # nosec B608
            rows = cur.fetchall()
        finally:
            db.close()
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(TEMPLATE_COLUMNS)
        for r in rows:
            w.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+-@" else v for v in r])
        return out.getvalue()

    def import_csv(self, text, actor):
        """Rows become (or update) DRAFT gifts. Empty cells are left unchanged / unknown."""
        n = 0
        for row in csv.DictReader(io.StringIO(text)):
            fields = {k: v for k, v in row.items() if k in FIELDS and v not in (None, "")}
            for k in ("unit_cost", "packaging_cost", "shipping_cost", "min_order"):
                if k in fields:
                    fields[k] = float(fields[k])
            for k in ("starts_at", "ends_at"):   # YYYY-MM-DD (store time, Los Angeles) or a Unix time
                if k in fields and "-" in str(fields[k]):
                    from datetime import datetime
                    from zoneinfo import ZoneInfo
                    day = datetime.strptime(fields[k], "%Y-%m-%d").replace(tzinfo=ZoneInfo("America/Los_Angeles"))
                    fields[k] = int(day.timestamp()) + (86399 if k == "ends_at" else 0)
            for k in ("cost_verified", "on_hand", "min_stock", "made_in_house", "production_days", "capacity_per_week",
                      "starts_at", "ends_at", "distribution_limit", "members_only"):
                if k in fields:
                    fields[k] = int(float(fields[k]))
            self.gift_upsert(actor, **fields)
            n += 1
        return n
