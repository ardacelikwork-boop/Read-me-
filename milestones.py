"""
Ardora Founders Milestone Rewards (V8.2). Founders BENEFITS based on LIFETIME qualifying net spend; not a separate club
and independent of the Monthly Rewards. Standard library only; shares the Founders database.

Rules (owner brief 2026-12-17; every amount and gift is a provisional DRAFT):
  * lifetime net spend = product total after discounts, without tax, shipping and gift cards, minus refunds;
    cancelled, voided, refunded and test orders count 0. It never resets monthly;
  * each milestone is awarded ONCE per customer (UNIQUE customer+milestone, written in a BEGIN IMMEDIATE transaction,
    so two orders paid at the same moment cannot award it twice);
  * a refund or cancel that drops the total below a milestone REVOKES an award that has not shipped yet (and releases
    its reserved stock); the same award comes back if the customer reaches the milestone again. A shipped award is
    never taken back and never given a second time;
  * an earned award is attached to the customer's next qualifying order ONLY after the customer accepted it in the panel
    (no gift added without consent, no extra shipping charge); it ships in the same parcel;
  * a milestone becomes active only with an active inventory gift whose cost is verified (no guessed costs);
  * the owner can create manual surprise gifts for a specific customer (owner role, logged).
"""
import json

import founders as F
import inventory as INV

DRAFT_MILESTONES = (  # threshold USD, title, category hint for the gift (drafts; owner chooses the real gift + cost)
    (250.0, "Limited 3D Collection Gift", "modular_collectible"),
    (500.0, "Personalised Premium Accessory", "personalised"),
    (1000.0, "Signature Skincare Set", "skincare_product"),
    (2500.0, "Luxury Mystery Box", "gift_box"),
    (5000.0, "Personal VIP Gift Package", "members_only_limited"),
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS milestone_defs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  threshold REAL NOT NULL UNIQUE,
  title TEXT NOT NULL,
  gift_sku TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','retired')),
  approved_by TEXT,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS milestone_awards (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id TEXT NOT NULL,
  milestone_id INTEGER NOT NULL REFERENCES milestone_defs(id),
  status TEXT NOT NULL CHECK (status IN ('earned','attached','shipped','revoked')),
  accepted INTEGER NOT NULL DEFAULT 0,       -- customer said "add it to my next order"
  gift_sku TEXT,
  order_id TEXT,
  earned_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  spend_at_earn REAL,
  UNIQUE (customer_id, milestone_id)
);
CREATE TABLE IF NOT EXISTS surprise_gifts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id TEXT NOT NULL,
  gift_sku TEXT NOT NULL,
  note TEXT,
  status TEXT NOT NULL CHECK (status IN ('earned','attached','shipped','cancelled')),
  accepted INTEGER NOT NULL DEFAULT 0,
  order_id TEXT,
  created_by TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
"""


def lifetime_spend(db, cid):
    rows = db.execute("SELECT total, current_total, refunded, cancelled, financial_status, test FROM orders "
                      "WHERE customer_id=? AND paid_at IS NOT NULL", (cid,)).fetchall()
    s = 0.0
    for total, current, refunded, cancelled, fin, test in rows:
        if cancelled or test or fin in F.BAD_FINANCIAL or total is None:
            continue
        net = total - refunded if current is None else min(total - refunded, current)
        s += max(net, 0.0)
    return round(s, 2)


class Milestones:
    def __init__(self, founders, inventory=None):
        self.f = founders
        self.inv = inventory or INV.Inventory(founders)
        db = self.f._connect()
        db.executescript(SCHEMA)
        db.close()

    # ------------------------------------------------------------ owner side
    def seed_drafts(self, actor="system:plan"):
        def tx(db):
            n = 0
            for threshold, title, _ in DRAFT_MILESTONES:
                n += db.execute("INSERT OR IGNORE INTO milestone_defs(threshold,title,updated_at) VALUES (?,?,?)",
                                (threshold, title, self.f._now())).rowcount
            return n
        return self.f._run(tx)

    def define(self, threshold, title, actor, gift_sku=None):
        if not 0 < float(threshold) <= 100000:
            raise F.Rejected("bad_milestone", "Threshold must be between $1 and $100,000.")

        def tx(db):
            row = db.execute("SELECT id, status FROM milestone_defs WHERE threshold=?", (float(threshold),)).fetchone()
            if row and row[1] != "draft":
                raise F.Rejected("bad_state", "Only draft milestones can be edited.")
            if row:
                db.execute("UPDATE milestone_defs SET title=?, gift_sku=?, updated_at=? WHERE id=?", (title, gift_sku, self.f._now(), row[0]))
                return row[0]
            return db.execute("INSERT INTO milestone_defs(threshold,title,gift_sku,updated_at) VALUES (?,?,?,?)",
                              (float(threshold), title, gift_sku, self.f._now())).lastrowid
        return self.f._run(tx)

    def activate(self, milestone_id, actor):
        """Owner only. Needs a gift that is ACTIVE in the gift inventory with a verified cost."""
        def tx(db):
            row = db.execute("SELECT status, gift_sku FROM milestone_defs WHERE id=?", (milestone_id,)).fetchone()
            if not row or row[0] != "draft":
                raise F.Rejected("bad_state", "Only draft milestones can be activated.")
            g = INV._row(db, row[1]) if row[1] else None
            if not g or g["status"] != "active" or not g["cost_verified"] or INV.landed_cost(g) is None:
                raise F.Rejected("cost_missing", "Choose a gift that is active in the gift inventory with a verified cost first.")
            db.execute("UPDATE milestone_defs SET status='active', approved_by=?, updated_at=? WHERE id=?", (actor, self.f._now(), milestone_id))
            self.f._log(db, "milestone_activated", None, None, {"milestone": milestone_id, "actor": actor})
            return "active"
        return self.f._run(tx)

    def retire(self, milestone_id, actor):
        """Stops NEW awards. Awards already earned stay valid and visible (never removed without notice)."""
        return self.f._run(lambda db: db.execute("UPDATE milestone_defs SET status='retired', updated_at=? WHERE id=? AND status='active'",
                                                 (self.f._now(), milestone_id)).rowcount)

    def surprise_create(self, customer_id, gift_sku, actor, role, note=None):
        if role != "owner":
            raise F.Rejected("forbidden", "Only the owner can create surprise gifts.")

        def tx(db):
            g = INV._row(db, gift_sku)
            if not g or g["status"] != "active":
                raise F.Rejected("gift_unavailable", "The gift must be active in the gift inventory.")
            if not db.execute("SELECT 1 FROM members WHERE customer_id=?", (str(customer_id),)).fetchone():
                raise F.Rejected("not_member", "Surprise gifts are a Founders benefit.")
            now = self.f._now()
            sid = db.execute("INSERT INTO surprise_gifts(customer_id,gift_sku,note,status,created_by,created_at,updated_at) "
                             "VALUES (?,?,?,?,?,?,?)", (str(customer_id), gift_sku, note, "earned", actor, now, now)).lastrowid
            self.f._log(db, "surprise_gift_created", str(customer_id), None, {"id": sid, "sku": gift_sku, "actor": actor})
            return sid
        return self.f._run(tx)

    # ------------------------------------------------------------ evaluation (idempotent; call after every order event)
    def _evaluate(self, db, cid, now):
        if not db.execute("SELECT 1 FROM members WHERE customer_id=?", (cid,)).fetchone():
            return {"earned": 0, "revoked": 0}
        spend = lifetime_spend(db, cid)
        earned = revoked = 0
        for mid, threshold, sku in db.execute("SELECT id, threshold, gift_sku FROM milestone_defs WHERE status='active'").fetchall():
            if spend >= threshold - 0.005:
                n = db.execute("INSERT OR IGNORE INTO milestone_awards(customer_id,milestone_id,status,gift_sku,earned_at,updated_at,spend_at_earn) "
                               "VALUES (?,?,?,?,?,?,?)", (cid, mid, "earned", sku, now, now, spend)).rowcount
                n += db.execute("UPDATE milestone_awards SET status='earned', accepted=0, updated_at=? WHERE customer_id=? AND milestone_id=? "
                                "AND status='revoked'", (now, cid, mid)).rowcount
                if n:
                    earned += 1
                    self.f._outbox(db, "email_milestone_earned", {"customer_id": cid, "milestone": mid}, key="ms-earned:%s:%d" % (cid, mid))
        for aid, mid, threshold, status, sku in db.execute(
                "SELECT a.id, a.milestone_id, d.threshold, a.status, a.gift_sku FROM milestone_awards a JOIN milestone_defs d ON d.id=a.milestone_id "
                "WHERE a.customer_id=? AND a.status IN ('earned','attached')", (cid,)).fetchall():
            if spend < threshold - 0.005:
                if status == "attached":
                    INV.release(db, sku, 1, "milestone:%d" % aid, now)
                db.execute("UPDATE milestone_awards SET status='revoked', order_id=NULL, updated_at=? WHERE id=?", (now, aid))
                self.f._sec(db, "milestone_revoked", "info", "customer:" + cid, {"award": aid, "spend": spend})
                revoked += 1
        return {"earned": earned, "revoked": revoked, "lifetime": spend}

    def evaluate(self, customer_id):
        return self.f._run(lambda db: self._evaluate(db, str(customer_id), self.f._now()))

    def accept(self, customer_id, award_id, kind="milestone"):
        """Customer pressed "Add to my next order". customer_id from the signed app proxy request."""
        table = "milestone_awards" if kind == "milestone" else "surprise_gifts"
        n = self.f._run(lambda db: db.execute("UPDATE %s SET accepted=1, updated_at=? WHERE id=? AND customer_id=? AND status='earned'" % table,  # nosec B608
                                              (self.f._now(), award_id, str(customer_id))).rowcount)
        if not n:
            raise F.Rejected("not_available", "This reward cannot be added right now.")
        return "accepted"

    def on_order_paid(self, order):
        """Award milestones from lifetime spend, then pack accepted awards (and surprise gifts) with this order if the
        gift is in stock. Duplicate webhook deliveries change nothing (attach is conditional, outbox keys are unique)."""
        oid = str(order["id"])
        cust = order.get("customer")
        cid = str(cust["id"]) if isinstance(cust, dict) and cust.get("id") else None
        if not cid:
            return {"attached": 0}

        def tx(db):
            now = self.f._now()
            row = db.execute("SELECT cancelled, financial_status, test FROM orders WHERE order_id=?", (oid,)).fetchone()
            ev = self._evaluate(db, cid, now)
            if not row or row[0] or row[1] in F.BAD_FINANCIAL or row[2]:
                return dict(ev, attached=0)
            n = 0
            for table, ref in (("milestone_awards", "milestone"), ("surprise_gifts", "surprise")):
                for aid, sku in db.execute("SELECT id, gift_sku FROM %s WHERE customer_id=? AND status='earned' AND accepted=1 ORDER BY id" % table,  # nosec B608
                                           (cid,)).fetchall():
                    ok, why = INV.open_for(db, sku, now)
                    if not ok:
                        self.f._outbox(db, "owner_alert", {"kind": "gift_waiting_stock", "sku": sku, "why": why}, key="wait:%s:%d" % (ref, aid))
                        continue
                    INV.reserve(db, sku, 1, "%s:%d" % (ref, aid), now)
                    db.execute("UPDATE %s SET status='attached', order_id=?, updated_at=? WHERE id=? AND status='earned'" % table,  # nosec B608
                               (oid, now, aid))
                    self.f._outbox(db, "fulfilment_add_gift", {"order_id": oid, "sku": sku, ref + "_id": aid, "shipping_charge": 0},
                                   key="add-%s:%d:%s" % (ref, aid, oid))
                    n += 1
            return dict(ev, attached=n)
        return self.f._run(tx)

    def on_order_reduced(self, order_id):
        """Cancel: awards packed with the order go back to 'earned' (stock released). Then re-evaluate: unshipped
        awards above the new lifetime total are revoked."""
        oid = str(order_id)

        def tx(db):
            now = self.f._now()
            row = db.execute("SELECT customer_id, cancelled FROM orders WHERE order_id=?", (oid,)).fetchone()
            if not row:
                return {}
            cid, cancelled = row
            back = 0
            if cancelled:
                for table, ref in (("milestone_awards", "milestone"), ("surprise_gifts", "surprise")):
                    for aid, sku in db.execute("SELECT id, gift_sku FROM %s WHERE order_id=? AND status='attached'" % table, (oid,)).fetchall():  # nosec B608
                        INV.release(db, sku, 1, "%s:%d" % (ref, aid), now)
                        db.execute("UPDATE %s SET status='earned', order_id=NULL, updated_at=? WHERE id=?" % table, (now, aid))  # nosec B608
                        self.f._outbox(db, "fulfilment_remove_gift", {"order_id": oid, ref + "_id": aid}, key="rm-%s:%d:%s" % (ref, aid, oid))
                        back += 1
            ev = self._evaluate(db, cid, now) if cid else {}
            return dict(ev, returned=back)
        return self.f._run(tx)

    def mark_shipped(self, award_id, actor, kind="milestone"):
        table, ref = ("milestone_awards", "milestone") if kind == "milestone" else ("surprise_gifts", "surprise")

        def tx(db):
            row = db.execute("SELECT gift_sku, status FROM %s WHERE id=?" % table, (award_id,)).fetchone()  # nosec B608
            if not row or row[1] != "attached":
                raise F.Rejected("bad_state", "Only packed rewards can be shipped.")
            INV.ship(db, row[0], 1, "%s:%d" % (ref, award_id), self.f._now(), actor)
            db.execute("UPDATE %s SET status='shipped', updated_at=? WHERE id=?" % table, (self.f._now(), award_id))  # nosec B608
            return "shipped"
        return self.f._run(tx)

    # ------------------------------------------------------------ customer panel
    def progress(self, customer_id):
        cid = str(customer_id)
        db = self.f._connect()
        try:
            spend = lifetime_spend(db, cid)
            defs = db.execute("SELECT id, threshold, title, status FROM milestone_defs WHERE status IN ('active','draft') ORDER BY threshold").fetchall()
            awards = db.execute("SELECT a.id, d.threshold, d.title, a.status, a.accepted, a.order_id FROM milestone_awards a "
                                "JOIN milestone_defs d ON d.id=a.milestone_id WHERE a.customer_id=? ORDER BY d.threshold", (cid,)).fetchall()
            surprises = db.execute("SELECT id, gift_sku, status, accepted FROM surprise_gifts WHERE customer_id=? AND status!='cancelled'",
                                   (cid,)).fetchall()
        finally:
            db.close()
        got = {a[1] for a in awards if a[3] != "revoked"}
        nxt = next((d for d in defs if d[1] not in got and d[1] > spend), None)
        prev = max([d[1] for d in defs if d[1] <= spend] or [0.0])
        out = {"lifetime_spend": spend, "resets": False,
               "milestones": [{"threshold": d[1], "title": d[2], "status": d[3], "reached": spend >= d[1] - 0.005} for d in defs],
               "awards": [dict(zip(("id", "threshold", "title", "status", "accepted", "order_id"), a)) for a in awards],
               "surprises": [dict(zip(("id", "sku", "status", "accepted"), s)) for s in surprises]}
        if nxt:
            out.update(next_threshold=nxt[1], next_title=nxt[2], remaining=round(nxt[1] - spend, 2),
                       progress=round((spend - prev) / (nxt[1] - prev), 3) if nxt[1] > prev else 0.0,
                       next_is_draft=nxt[3] == "draft")
        return out

    def undelivered(self):
        """Admin: earned or packed but not shipped (to make sure no gift is forgotten)."""
        db = self.f._connect()
        try:
            rows = db.execute("SELECT 'milestone', a.id, a.customer_id, a.gift_sku, a.status, a.accepted, a.earned_at FROM milestone_awards a "
                              "WHERE a.status IN ('earned','attached') UNION ALL "
                              "SELECT 'surprise', id, customer_id, gift_sku, status, accepted, created_at FROM surprise_gifts "
                              "WHERE status IN ('earned','attached') ORDER BY 7").fetchall()
        finally:
            db.close()
        return [dict(zip(("kind", "id", "customer_id", "sku", "status", "accepted", "since"), r)) for r in rows]
