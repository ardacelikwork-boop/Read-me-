"""
Ardora Ritual Collection (V8.3): a modular organizer collection whose pieces click together (base, serum, cream,
lipstick, brush, jewelry, LED mirror and connector modules). Founders members unlock pieces with their lifetime
purchases, find them in the monthly mystery box, or receive them as milestone / surprise gifts.

Rules
  * every piece is a DRAFT until it has a real image and an ACTIVE inventory gift with a verified cost;
    the owner adds new modules from the admin panel (piece_upsert) without code changes;
  * a member owns each piece at most once (UNIQUE customer + piece): no duplicate rewards, the mystery box never
    picks a piece the member already has;
  * an unlocked piece is only OFFERED; it is reserved from stock and packed only after the member accepts it;
  * stock is reserved in the same transaction (inventory.reserve): never more pieces than stock + print capacity;
  * a refund that takes the lifetime total below a piece's unlock amount withdraws it if it has not shipped;
  * true_cost() = production / purchase cost + packaging + extra shipping of the piece (from the inventory).
"""
import json
import secrets

import founders as F
import inventory as INV
import milestones as MS

MODULE_TYPES = ("base", "serum", "cream", "lipstick", "brush", "jewelry", "led_mirror", "connector")
OWNED = ("accepted", "reserved", "attached", "shipped")
GRID_W, GRID_H = 6, 4   # base tray grid units (draft; one unit = one serum slot)

SCHEMA = """
CREATE TABLE IF NOT EXISTS collection_pieces (
  code TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  module_type TEXT NOT NULL,
  series TEXT NOT NULL DEFAULT 'Ritual Collection I',
  w INTEGER NOT NULL DEFAULT 1,
  h INTEGER NOT NULL DEFAULT 1,
  gift_sku TEXT,                 -- the inventory gift that is shipped for this piece
  image_url TEXT,
  unlock_spend REAL,             -- lifetime eligible purchases that unlock it (NULL = mystery box / gift only)
  in_mystery_box INTEGER NOT NULL DEFAULT 0,
  sort INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','retired')),
  approved_by TEXT,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS collection_owned (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id TEXT NOT NULL,
  code TEXT NOT NULL REFERENCES collection_pieces(code),
  source TEXT NOT NULL CHECK (source IN ('unlock','mystery_box','milestone','surprise','admin')),
  status TEXT NOT NULL CHECK (status IN ('offered','accepted','reserved','attached','shipped','declined','withdrawn')),
  ref TEXT,
  order_id TEXT,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  UNIQUE (customer_id, code)
);
CREATE TABLE IF NOT EXISTS collection_layouts (
  customer_id TEXT PRIMARY KEY,
  layout TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);
"""
FIELDS = ("code", "name", "module_type", "series", "w", "h", "gift_sku", "image_url", "unlock_spend", "in_mystery_box", "sort")


def _piece(db, code):
    cur = db.execute("SELECT * FROM collection_pieces WHERE code=?", (code,))
    r = cur.fetchone()
    return dict(zip([c[0] for c in cur.description], r)) if r else None


def piece_for_sku(db, sku):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='collection_pieces'").fetchone():
        return None
    r = db.execute("SELECT code FROM collection_pieces WHERE gift_sku=?", (sku,)).fetchone()
    return r[0] if r else None


def owns(db, cid, code):
    r = db.execute("SELECT status FROM collection_owned WHERE customer_id=? AND code=?", (cid, code)).fetchone()
    return bool(r and r[0] in OWNED + ("offered",))


class Collection:
    def __init__(self, founders, inventory=None):
        self.f = founders
        self.inv = inventory or INV.Inventory(founders)
        db = self.f._connect()
        db.executescript(SCHEMA)
        db.close()

    # ------------------------------------------------------------ admin: modules
    def piece_upsert(self, actor, **fields):
        bad = set(fields) - set(FIELDS)
        if bad or not fields.get("code"):
            raise F.Rejected("bad_piece", "Unknown fields or missing code.")
        if "module_type" in fields and fields["module_type"] not in MODULE_TYPES:
            raise F.Rejected("bad_piece", "Module type must be one of: " + ", ".join(MODULE_TYPES))
        for k in ("w", "h"):
            try:
                ok = k not in fields or 1 <= int(fields[k]) <= max(GRID_W, GRID_H)
            except (TypeError, ValueError):   # V8.3 review: was a 500
                ok = False
            if not ok:
                raise F.Rejected("bad_piece", "Module size must fit the base tray.")

        def tx(db):
            now = self.f._now()
            old = _piece(db, fields["code"])
            if not old:
                if not fields.get("name") or not fields.get("module_type"):
                    raise F.Rejected("bad_piece", "A new module needs a name and a type.")
                cols = list(fields) + ["updated_at"]
                db.execute("INSERT INTO collection_pieces(%s) VALUES (%s)" % (",".join(cols), ",".join("?" * len(cols))),  # nosec B608
                           [fields[c] for c in fields] + [now])
            else:
                sets = {k: v for k, v in fields.items() if k != "code"}
                if "gift_sku" in sets and sets["gift_sku"] != old["gift_sku"] and db.execute(
                        "SELECT 1 FROM collection_owned WHERE code=? AND status IN ('reserved','attached')", (fields["code"],)).fetchone():
                    # V8.3 review: stock reserved under the old SKU would later be released / shipped under the new one
                    raise F.Rejected("piece_in_use", "Members have this piece reserved; ship or release those first, or add a new module.")
                if old["status"] == "active" and ({"gift_sku", "w", "h"} & set(sets)):
                    sets["status"] = "draft"     # shape or gift changed -> owner approves again
                if sets:
                    db.execute("UPDATE collection_pieces SET %s, updated_at=? WHERE code=?" % ",".join(k + "=?" for k in sets),  # nosec B608
                               list(sets.values()) + [now, fields["code"]])
            self.f._log(db, "collection_piece_saved", None, None, {"code": fields["code"], "actor": actor})
            return _piece(db, fields["code"])["status"]
        return self.f._run(tx)

    def activation_problems(self, db, p):
        out = []
        if not p["image_url"]:
            out.append("real product image")
        g = INV._row(db, p["gift_sku"]) if p["gift_sku"] else None
        if not g:
            out.append("inventory gift (SKU)")
        elif g["status"] != "active" or not g["cost_verified"] or INV.landed_cost(g) is None:
            out.append("active inventory gift with verified cost")
        return out

    def piece_activate(self, code, actor):
        def tx(db):
            p = _piece(db, code)
            if not p:
                raise F.Rejected("unknown_piece", "Unknown module.")
            probs = self.activation_problems(db, p)
            if probs:
                raise F.Rejected("cost_missing", "Before activation add: " + ", ".join(probs) + ".")
            db.execute("UPDATE collection_pieces SET status='active', approved_by=?, updated_at=? WHERE code=?", (actor, self.f._now(), code))
            return "active"
        return self.f._run(tx)

    def true_cost(self, code):
        db = self.f._connect()
        try:
            p = _piece(db, code)
            g = INV._row(db, p["gift_sku"]) if p and p["gift_sku"] else None
        finally:
            db.close()
        if not g:
            return {"code": code, "total": None, "missing": ["inventory gift"]}
        lc = INV.landed_cost(g)
        return {"code": code, "total": lc, "unit": g["unit_cost"], "packaging": g["packaging_cost"], "shipping": g["shipping_cost"],
                "verified": bool(g["cost_verified"]), "missing": [] if lc is not None else ["unit, packaging or shipping cost"]}

    # ------------------------------------------------------------ unlocking (lifetime purchases)
    def _evaluate(self, db, cid, now):
        if not db.execute("SELECT 1 FROM members WHERE customer_id=?", (cid,)).fetchone():
            return {"offered": 0, "withdrawn": 0}
        spend = MS.lifetime_spend(db, cid)
        offered = withdrawn = 0
        for code, need in db.execute("SELECT code, unlock_spend FROM collection_pieces WHERE status='active' AND unlock_spend IS NOT NULL "
                                     "ORDER BY unlock_spend, sort").fetchall():
            if spend >= need - 0.005:
                n = db.execute("INSERT OR IGNORE INTO collection_owned(customer_id,code,source,status,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                               (cid, code, "unlock", "offered", now, now)).rowcount
                n += db.execute("UPDATE collection_owned SET status='offered', updated_at=? WHERE customer_id=? AND code=? AND source='unlock' "
                                "AND status='withdrawn'", (now, cid, code)).rowcount
                if n:
                    offered += 1
                    self.f._outbox(db, "email_collection_unlocked", {"customer_id": cid, "code": code}, key="unlock:%s:%s" % (cid, code))
        for oid_, code, status, need, sku in db.execute(
                "SELECT o.id, o.code, o.status, p.unlock_spend, p.gift_sku FROM collection_owned o JOIN collection_pieces p ON p.code=o.code "
                "WHERE o.customer_id=? AND o.source='unlock' AND o.status IN ('offered','accepted','reserved','attached')", (cid,)).fetchall():
            if need is not None and spend < need - 0.005:
                if status in ("reserved", "attached"):
                    INV.release(db, sku, 1, "collection:%d" % oid_, now)
                if status == "attached":   # V8.3 review: take the gift line back off the packed order
                    o = db.execute("SELECT order_id FROM collection_owned WHERE id=?", (oid_,)).fetchone()[0]
                    self.f._outbox(db, "fulfilment_remove_gift", {"order_id": o, "sku": sku, "collection_id": oid_},
                                   key="remove-collection:%d:%s" % (oid_, o))
                db.execute("UPDATE collection_owned SET status='withdrawn', order_id=NULL, updated_at=? WHERE id=?", (now, oid_))
                withdrawn += 1
        return {"offered": offered, "withdrawn": withdrawn, "lifetime": spend}

    def evaluate(self, customer_id):
        return self.f._run(lambda db: self._evaluate(db, str(customer_id), self.f._now()))

    def accept(self, customer_id, code):
        """The member pressed "Add to my collection". Stock is reserved now; it ships with the next qualifying order."""
        cid = str(customer_id)

        def tx(db):
            now = self.f._now()
            r = db.execute("SELECT id FROM collection_owned WHERE customer_id=? AND code=? AND status='offered'", (cid, code)).fetchone()
            if not r:
                raise F.Rejected("not_available", "This piece cannot be added right now.")
            p = _piece(db, code)
            ok, why = INV.open_for(db, p["gift_sku"], now)
            if not ok:   # stays offered; the member is told it is being made
                return {"status": "offered", "waiting": why}
            INV.reserve(db, p["gift_sku"], 1, "collection:%d" % r[0], now)
            db.execute("UPDATE collection_owned SET status='reserved', updated_at=? WHERE id=?", (now, r[0]))
            return {"status": "reserved"}
        return self.f._run(tx)

    def decline(self, customer_id, code):
        return self.f._run(lambda db: db.execute("UPDATE collection_owned SET status='declined', updated_at=? WHERE customer_id=? AND code=? "
                                                 "AND status='offered'", (self.f._now(), str(customer_id), code)).rowcount)

    # ------------------------------------------------------------ mystery box
    def mystery_candidates(self, db, cid, now):
        """Active box pieces the member does not have yet and that the inventory can still promise."""
        out = []
        for code, sku in db.execute("SELECT code, gift_sku FROM collection_pieces WHERE status='active' AND in_mystery_box=1").fetchall():
            if owns(db, cid, code):
                continue
            if INV.open_for(db, sku, now)[0]:
                out.append((code, sku))
        return out

    def record_box_win(self, db, cid, code, claim_id, now):
        """Called by rewards.claim inside its transaction. UNIQUE(customer, piece) makes a duplicate impossible."""
        if not db.execute("INSERT OR IGNORE INTO collection_owned(customer_id,code,source,status,ref,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                          (cid, code, "mystery_box", "reserved", "claim:%d" % claim_id, now, now)).rowcount:
            n = db.execute("UPDATE collection_owned SET source='mystery_box', status='reserved', ref=?, updated_at=? WHERE customer_id=? AND code=? "
                           "AND status IN ('declined','withdrawn')", ("claim:%d" % claim_id, now, cid, code)).rowcount
            if not n:
                raise F.Rejected("already_owned", "This piece is already in your collection.")

    @staticmethod
    def box_win_follow(db, claim_id, status, order_id, now, keep_order=False):
        """Mirror a mystery-box reward's state on its collection piece: attached to an order, back to reserved
        when that order is cancelled while the month is still open, or shipped."""
        if keep_order:
            db.execute("UPDATE collection_owned SET status=?, updated_at=? WHERE ref=? AND status IN ('reserved','attached')",
                       (status, now, "claim:%d" % claim_id))
        else:
            db.execute("UPDATE collection_owned SET status=?, order_id=?, updated_at=? WHERE ref=? AND status IN ('reserved','attached')",
                       (status, order_id, now, "claim:%d" % claim_id))

    @staticmethod
    def release_box_win(db, claim_id):
        db.execute("DELETE FROM collection_owned WHERE ref=? AND status IN ('reserved','attached')", ("claim:%d" % claim_id,))

    # ------------------------------------------------------------ orders
    def on_order_paid(self, order):
        oid = str(order["id"])
        cust = order.get("customer")
        cid = str(cust["id"]) if isinstance(cust, dict) and cust.get("id") else None
        if not cid:
            return {"attached": 0}

        def tx(db):
            now = self.f._now()
            ev = self._evaluate(db, cid, now)
            row = db.execute("SELECT cancelled, financial_status, test FROM orders WHERE order_id=?", (oid,)).fetchone()
            if not row or row[0] or row[1] in F.BAD_FINANCIAL or row[2]:
                return dict(ev, attached=0)
            n = 0
            for rid, code in db.execute("SELECT id, code FROM collection_owned WHERE customer_id=? AND status='reserved' AND source!='mystery_box'",
                                        (cid,)).fetchall():
                if db.execute("UPDATE collection_owned SET status='attached', order_id=?, updated_at=? WHERE id=? AND status='reserved'",
                              (oid, now, rid)).rowcount:
                    sku = _piece(db, code)["gift_sku"]
                    self.f._outbox(db, "fulfilment_add_gift", {"order_id": oid, "sku": sku, "collection_id": rid, "shipping_charge": 0},
                                   key="add-collection:%d:%s" % (rid, oid))
                    n += 1
            return dict(ev, attached=n)
        return self.f._run(tx)

    def on_order_reduced(self, order_id):
        oid = str(order_id)

        def tx(db):
            now = self.f._now()
            row = db.execute("SELECT customer_id, cancelled FROM orders WHERE order_id=?", (oid,)).fetchone()
            if not row:
                return {}
            cid, cancelled = row
            back = 0
            if cancelled:
                back = db.execute("UPDATE collection_owned SET status='reserved', order_id=NULL, updated_at=? WHERE order_id=? AND status='attached' "
                                  "AND source!='mystery_box'", (now, oid)).rowcount
            ev = self._evaluate(db, cid, now) if cid else {}
            return dict(ev, returned=back)
        return self.f._run(tx)

    def mark_shipped(self, customer_id, code, actor):
        def tx(db):
            r = db.execute("SELECT id, status, ref FROM collection_owned WHERE customer_id=? AND code=?", (str(customer_id), code)).fetchone()
            if not r or r[1] != "attached":
                raise F.Rejected("bad_state", "Only packed pieces can be shipped.")
            if (r[2] or "").startswith("claim:"):   # won in a mystery box: shipped through the reward, never twice
                raise F.Rejected("ship_via_reward", "This piece came from a mystery box; mark reward %s as shipped." % r[2])
            INV.ship(db, _piece(db, code)["gift_sku"], 1, "collection:%d" % r[0], self.f._now(), actor)
            db.execute("UPDATE collection_owned SET status='shipped', updated_at=? WHERE id=?", (self.f._now(), r[0]))
            return "shipped"
        return self.f._run(tx)

    def admin_grant(self, customer_id, code, actor, role):
        if role != "owner":
            raise F.Rejected("forbidden", "Only the owner can grant pieces.")

        def tx(db):
            p = _piece(db, code)
            if not p or p["status"] != "active":
                raise F.Rejected("unknown_piece", "Only active modules can be given.")
            now = self.f._now()
            n = db.execute("INSERT OR IGNORE INTO collection_owned(customer_id,code,source,status,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                           (str(customer_id), code, "admin", "offered", now, now)).rowcount
            if not n:
                raise F.Rejected("already_owned", "The member already has this piece.")
            self.f._log(db, "collection_granted", str(customer_id), None, {"code": code, "actor": actor})
            return "offered"
        return self.f._run(tx)

    # ------------------------------------------------------------ customer view and builder
    def view(self, customer_id):
        """Pieces for the member panel: owned / on the way / offered / locked (with amount left to unlock).
        Drafts are not shown to customers."""
        cid = str(customer_id)
        db = self.f._connect()
        try:
            spend = MS.lifetime_spend(db, cid)
            mine = {r[0]: r[1] for r in db.execute("SELECT code, status FROM collection_owned WHERE customer_id=?", (cid,))}
            rows = db.execute("SELECT code, name, module_type, series, w, h, image_url, unlock_spend, in_mystery_box FROM collection_pieces "
                              "WHERE status='active' ORDER BY sort, code").fetchall()
            layout = db.execute("SELECT layout FROM collection_layouts WHERE customer_id=?", (cid,)).fetchone()
        finally:
            db.close()
        out = []
        for code, name, mt, series, w, h, img, need, box in rows:
            st = mine.get(code)
            state = ("owned" if st == "shipped" else "on_the_way" if st in ("accepted", "reserved", "attached") else
                     "offered" if st == "offered" else "locked")
            item = {"code": code, "name": name, "type": mt, "series": series, "w": w, "h": h, "image": img, "state": state,
                    "how": "purchases" if need is not None else ("mystery_box" if box else "gift")}
            if state == "locked" and need is not None:
                item["remaining"] = round(max(need - spend, 0), 2)
            out.append(item)
        return {"lifetime_spend": spend, "pieces": out, "grid": [GRID_W, GRID_H],
                "layout": json.loads(layout[0]) if layout else [], "owned": sum(1 for p in out if p["state"] != "locked")}

    @staticmethod
    def validate_layout(layout, sizes, grid=(GRID_W, GRID_H)):
        """layout: [{code, x, y, rot}] in grid units. Every piece inside the tray, no overlap, each piece once."""
        seen, cells = set(), set()
        for it in layout:
            if not isinstance(it, dict):
                return "bad_item"
            try:
                x, y, rot = int(it.get("x", -1)), int(it.get("y", -1)), int(it.get("rot", 0))
            except (TypeError, ValueError):
                return "bad_item"
            if rot % 90:
                return "bad_rotation"
            code = it.get("code")
            if code not in sizes:
                return "unknown_or_not_owned:%s" % code
            if code in seen:
                return "duplicate:%s" % code
            seen.add(code)
            w, h = sizes[code]
            if rot % 180 == 90:
                w, h = h, w
            if x < 0 or y < 0 or x + w > grid[0] or y + h > grid[1]:
                return "outside_tray:%s" % code
            for cx in range(x, x + w):
                for cy in range(y, y + h):
                    if (cx, cy) in cells:
                        return "overlap:%s" % code
                    cells.add((cx, cy))
        return None

    def save_layout(self, customer_id, layout):
        """Only pieces the member has (or has coming) can be placed in the saved arrangement."""
        cid = str(customer_id)
        if not isinstance(layout, list) or len(layout) > GRID_W * GRID_H:
            raise F.Rejected("bad_layout", "Invalid arrangement.")

        def tx(db):
            sizes = {c: (w, h) for c, w, h in db.execute(
                "SELECT p.code, p.w, p.h FROM collection_pieces p JOIN collection_owned o ON o.code=p.code "
                "WHERE o.customer_id=? AND o.status IN ('accepted','reserved','attached','shipped')", (cid,))}
            problem = self.validate_layout(layout, sizes)
            if problem:
                raise F.Rejected("bad_layout", "This arrangement does not fit: " + problem.split(":")[0].replace("_", " ") + ".")
            clean = [{"code": i["code"], "x": int(i["x"]), "y": int(i["y"]), "rot": int(i.get("rot", 0)) % 360} for i in layout]
            db.execute("INSERT INTO collection_layouts(customer_id,layout,updated_at) VALUES (?,?,?) ON CONFLICT(customer_id) DO UPDATE SET "
                       "layout=excluded.layout, updated_at=excluded.updated_at", (cid, json.dumps(clean), self.f._now()))
            return clean
        return self.f._run(tx)


DRAFT_SERIES = [  # Ritual Collection I, drafts only (owner supplies images, SKUs, costs). Sizes in tray units.
    dict(code="RC1-BASE", name="Ritual Base Tray", module_type="base", w=6, h=1, unlock_spend=100.0, sort=1),
    dict(code="RC1-SERUM", name="Serum Stand", module_type="serum", w=1, h=2, unlock_spend=250.0, sort=2),
    dict(code="RC1-CREAM", name="Cream Pedestal", module_type="cream", w=2, h=2, in_mystery_box=1, sort=3),
    dict(code="RC1-LIP", name="Lipstick Column", module_type="lipstick", w=1, h=2, in_mystery_box=1, sort=4),
    dict(code="RC1-BRUSH", name="Brush Cup", module_type="brush", w=1, h=1, in_mystery_box=1, sort=5),
    dict(code="RC1-JEWEL", name="Jewelry Dish", module_type="jewelry", w=2, h=1, unlock_spend=500.0, sort=6),
    dict(code="RC1-MIRROR", name="LED Mirror Module", module_type="led_mirror", w=2, h=2, unlock_spend=1000.0, sort=7),
    dict(code="RC1-LINK", name="Connector Clip", module_type="connector", w=1, h=1, in_mystery_box=1, sort=8),
]


def seed_drafts(col, actor="system:plan"):
    """Adds the draft series once. Pieces that already exist (possibly edited or activated by the owner) are left alone."""
    db = col.f._connect()
    try:
        have = {r[0] for r in db.execute("SELECT code FROM collection_pieces")}
    finally:
        db.close()
    n = 0
    for d in DRAFT_SERIES:
        if d["code"] in have:
            continue
        try:
            col.piece_upsert(actor, **d)
            n += 1
        except F.Rejected:
            pass
    return n


def pick(candidates):
    return secrets.choice(candidates) if candidates else None
