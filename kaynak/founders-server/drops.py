"""
Ardora Ritual Drops (V8.3 RD, development only): a monthly gift REVEAL for Founders members.

This is not a game of chance and nothing is sold:
  * the customer never pays to open a drop; a drop is a gift that the member has ALREADY EARNED with their
    membership and the net purchases of the month;
  * the gift is chosen by the server, deterministically, BEFORE any animation: level from the month's net spend and
    tier (thresholds are owner-editable drafts), gift = the first suitable piece of that level's pool for the month
    (priority order, real stock and print capacity, verified cost within the level's cost cap and within a share of
    the month's spend, no piece the member already owns or already received from an earlier drop);
  * if the level's pool has nothing suitable the server steps DOWN a level (never up) or keeps the right as
    "pending_stock" until stock comes back: a member never gets a piece that is out of stock or over capacity;
  * the reveal endpoint takes no gift, level or index from the browser. It returns the stored result and a stored reel
    (cosmetic cards from the earned level and LOWER levels only, never a higher level), so refreshing, replaying or
    opening on another device shows exactly the same result and never creates a second gift;
  * one drop per customer and per verified phone per month, enforced by UNIQUE keys in the same transaction;
  * a gift ships with an order of the customer when it can. Anything that would add a separate parcel waits for the
    customer's explicit choice (never automatic);
  * the program is OFF until the owner approves it (thresholds, cost caps and every pool piece's real cost).

Standard library only; shares the Founders database and the gift inventory (inventory.py).
"""
import hashlib
import hmac
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import founders as F
import inventory as INV
import rewards as R

LEVELS = ("keepsake", "vanity", "atelier", "signature")  # V8.5: privilege names (low -> high); no colour classes (owner, V8.4)
OLD_LEVELS = {"blue": "keepsake", "pink": "vanity", "red": "atelier", "golden": "signature"}  # V8.3 RD names -> V8.5
RANK = {lv: i for i, lv in enumerate(LEVELS)}
TIERS = R.TIERS

# Every number below is a DRAFT placeholder. The program cannot go live until the owner confirms them.
DEFAULTS = {
    "thresholds": {"keepsake": 100.0, "vanity": 200.0, "atelier": 300.0, "signature": 400.0},   # month net spend (USD)
    "tier_cap": {"member": "atelier", "gold": "signature", "elite": "signature"},           # highest level per tier
    "elite_step_up": True,              # Elite members reaching Keepsake get one level higher (still capped)
    "level_cost_cap": {"keepsake": 4.0, "vanity": 7.0, "atelier": 11.0, "signature": 18.0},     # max landed cost per gift
    "max_gift_ratio": 0.10,             # landed gift cost <= 10% of the month's net spend (margin guard)
    "open_grace_months": 1,             # a drop of month M can be opened until the end of month M+1
    "separate_shipping_fee": None,      # None = a separate parcel is never offered (gift waits for an order)
    "require_founder_gate": True,       # same server gate as Monthly Rewards (final membership, phone, card)
}
REEL_LEN, WIN_INDEX = 56, 48            # cards in the reel, position of the earned gift (same for everyone)

THEMES = {   # month -> (key, English title, line, accent); V8.5: accents only from the gold/ivory family; editable drafts
    "01": ("new-beginnings", "New Beginnings", "A fresh ritual for a fresh year.", "#FAF8F4"),
    "02": ("love-your-ritual", "Love Your Ritual", "A little more love for your daily care.", "#F3DFB8"),
    "03": ("spring-renewal", "Spring Renewal", "Renew, refresh, begin again.", "#E9DCC4"),
    "04": ("fresh-glow", "Fresh Glow", "Light, dewy and yours.", "#F3DFB8"),
    "05": ("bloom", "Bloom", "Your ritual in full bloom.", "#E9DCC4"),
    "06": ("golden-hour", "Golden Hour", "Warm light, slow evenings.", "#D7B98A"),
    "07": ("sun-ritual", "Sun Ritual", "Summer care, beautifully kept.", "#D7B98A"),
    "08": ("late-summer-calm", "Late Summer Calm", "Slow down. Breathe. Care.", "#CDB58C"),
    "09": ("atelier-season", "Atelier Season", "Crafted in our atelier, for you.", "#D7B98A"),
    "10": ("midnight-ritual", "Midnight Ritual", "Deep, quiet, after dark.", "#B89663"),
    "11": ("gratitude", "Gratitude", "Thank you for being part of Ardora.", "#C9A877"),
    "12": ("winter-radiance", "Winter Radiance", "A radiant close to the year.", "#FAF8F4"),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS drop_program (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  status TEXT NOT NULL DEFAULT 'off' CHECK (status IN ('off','live','paused')),
  config TEXT NOT NULL,
  approved_by TEXT,
  approved_at INTEGER,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS drop_months (
  month TEXT PRIMARY KEY CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
  theme TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','approved')),
  approved_by TEXT,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS drop_pool (
  month TEXT NOT NULL,
  level TEXT NOT NULL CHECK (level IN ('keepsake','vanity','atelier','signature')),
  gift_sku TEXT NOT NULL,
  priority INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (month, level, gift_sku)
);
CREATE TABLE IF NOT EXISTS drop_entitlements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id TEXT NOT NULL,
  month TEXT NOT NULL,
  holder TEXT,                                   -- verified phone hash: one drop per person per month
  level TEXT CHECK (level IN ('keepsake','vanity','atelier','signature')),
  earned_level TEXT NOT NULL,                    -- level from spend + tier before any stock step-down
  gift_sku TEXT,
  landed_cost REAL,
  spend REAL NOT NULL,
  tier TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending_stock','assigned','revealed','withdrawn','expired')),
  shipping TEXT NOT NULL DEFAULT 'not_ready' CHECK (shipping IN ('not_ready','with_order','awaiting_next_order',
                 'awaiting_customer_choice','separate_accepted','packed','shipped','delivered','cancelled')),
  order_id TEXT,
  reel TEXT,                                     -- stored reveal reel (JSON), identical on every device
  reveal_count INTEGER NOT NULL DEFAULT 0,
  assigned_at INTEGER,
  revealed_at INTEGER,
  open_until INTEGER NOT NULL,
  reason TEXT,
  updated_at INTEGER NOT NULL,
  UNIQUE (customer_id, month)
);
CREATE UNIQUE INDEX IF NOT EXISTS drop_one_per_person ON drop_entitlements(holder, month) WHERE holder IS NOT NULL;
CREATE TABLE IF NOT EXISTS drop_events (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, entitlement_id INTEGER, event TEXT, detail TEXT);
"""


def _migrate_levels(db):
    """V8.5: a V8.3 RD database used colour level names (blue/pink/red/golden) in CHECK constraints, stored config and
    reels. Rebuild those tables with the privilege names. Idempotent; runs inside one transaction."""
    row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='drop_pool'").fetchone()
    if not row or "'blue'" not in row[0]:
        return False
    case = "CASE level " + " ".join("WHEN '%s' THEN '%s'" % kv for kv in OLD_LEVELS.items()) + " ELSE level END"
    db.execute("BEGIN IMMEDIATE")
    try:
        for t in ("drop_pool", "drop_entitlements"):
            db.execute("ALTER TABLE %s RENAME TO %s_v83" % (t, t))
        db.execute("DROP INDEX IF EXISTS drop_one_per_person")
        for stmt in [x for x in SCHEMA.split(";\n") if x.strip()]:
            db.execute(stmt)
        db.execute("INSERT INTO drop_pool SELECT month, %s, gift_sku, priority FROM drop_pool_v83" % case)  # nosec B608
        cols = [r[1] for r in db.execute("PRAGMA table_info(drop_entitlements_v83)")]
        sel = ", ".join(case.replace("level", c) if c in ("level", "earned_level") else c for c in cols)
        sel = sel.replace("CASE earned_earned_level", "CASE earned_level")
        db.execute("INSERT INTO drop_entitlements(%s) SELECT %s FROM drop_entitlements_v83" % (", ".join(cols), sel))  # nosec B608
        for t in ("drop_pool", "drop_entitlements"):
            db.execute("DROP TABLE %s_v83" % t)
        for eid, reel in db.execute("SELECT id, reel FROM drop_entitlements WHERE reel IS NOT NULL").fetchall():
            cards = json.loads(reel)
            for c in cards:
                c["level"] = OLD_LEVELS.get(c.get("level"), c.get("level"))
            db.execute("UPDATE drop_entitlements SET reel=? WHERE id=?", (json.dumps(cards), eid))
        st = db.execute("SELECT config FROM drop_program WHERE id=1").fetchone()
        if st:
            cfg = json.loads(st[0])
            for key in ("thresholds", "level_cost_cap"):
                if key in cfg:
                    cfg[key] = {OLD_LEVELS.get(k, k): v for k, v in cfg[key].items()}
            if "tier_cap" in cfg:
                cfg["tier_cap"] = {k: OLD_LEVELS.get(v, v) for k, v in cfg["tier_cap"].items()}
            db.execute("UPDATE drop_program SET config=? WHERE id=1", (json.dumps(cfg),))
        db.execute("INSERT INTO drop_events(at,entitlement_id,event,detail) VALUES (strftime('%s','now'),NULL,'migrated_v85','colour levels renamed')")
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return True


def _cfg_problems(cfg):
    th, caps = cfg["thresholds"], cfg["level_cost_cap"]
    out = []
    if set(th) != set(LEVELS) or any(th[lv] is None or th[lv] <= 0 for lv in LEVELS):
        out.append("every level needs a positive spend threshold")
    elif any(th[LEVELS[i]] >= th[LEVELS[i + 1]] for i in range(3)):
        out.append("thresholds must rise from keepsake to signature")
    if set(caps) != set(LEVELS) or any(caps[lv] is None or caps[lv] <= 0 for lv in LEVELS):
        out.append("every level needs a positive cost cap")
    if not 0 < float(cfg["max_gift_ratio"]) <= 0.5:
        out.append("max_gift_ratio must be between 0 and 0.5")
    if set(cfg["tier_cap"]) != set(TIERS) or any(v not in LEVELS for v in cfg["tier_cap"].values()):
        out.append("tier_cap needs a level for member, gold and elite")
    return out


class Drops:
    def __init__(self, founders, rewards=None, inventory=None):
        self.f = founders
        self.r = rewards or R.Rewards(founders)
        self.inv = inventory or INV.Inventory(founders)
        self.tz = self.r.tz
        db = self.f._connect()
        _migrate_levels(db)
        db.executescript(SCHEMA)
        db.execute("INSERT OR IGNORE INTO drop_program(id,status,config,updated_at) VALUES (1,'off',?,?)",
                   (json.dumps(DEFAULTS), self.f._now()))
        db.commit()
        db.close()

    # ------------------------------------------------------------ program settings (owner)
    def config(self, db=None):
        own = db is None
        db = db or self.f._connect()
        try:
            st, cfg = db.execute("SELECT status, config FROM drop_program WHERE id=1").fetchone()
            return st, dict(DEFAULTS, **json.loads(cfg))
        finally:
            if own:
                db.close()

    def configure(self, actor, **changes):
        """Staff may edit drafts. Editing anything while live pauses the program until the owner approves again."""
        bad = set(changes) - set(DEFAULTS)
        if bad:
            raise F.Rejected("bad_field", "Unknown setting: %s" % ", ".join(sorted(bad)))

        def tx(db):
            st, cfg = self.config(db)
            cfg.update(changes)
            problems = _cfg_problems(cfg)
            if problems:
                raise F.Rejected("bad_config", "; ".join(problems))
            db.execute("UPDATE drop_program SET config=?, status=?, updated_at=? WHERE id=1",
                       (json.dumps(cfg), "paused" if st == "live" else st, self.f._now()))
            self._event(db, None, "config_changed", {"actor": actor, "fields": sorted(changes)})
            return "paused" if st == "live" else st
        return self.f._run(tx)

    def go_live(self, actor, owner_confirmed=False):
        """Owner only (AdminAPI role). Needs explicit confirmation that costs, margins and legal review are done."""
        if not owner_confirmed or not str(actor).startswith("staff:owner"):
            raise F.Rejected("owner_required", "Only the owner can switch Ritual Drops on, with explicit confirmation.")

        def tx(db):
            st, cfg = self.config(db)
            problems = _cfg_problems(cfg)
            if problems:
                raise F.Rejected("bad_config", "; ".join(problems))
            db.execute("UPDATE drop_program SET status='live', approved_by=?, approved_at=?, updated_at=? WHERE id=1",
                       (actor, self.f._now(), self.f._now()))
            self._event(db, None, "program_live", {"actor": actor})
            return "live"
        return self.f._run(tx)

    def pause(self, actor):
        return self.f._run(lambda db: db.execute("UPDATE drop_program SET status='paused', updated_at=? WHERE id=1",
                                                 (self.f._now(),)) and "paused")

    # ------------------------------------------------------------ months and pools (staff drafts, owner approves)
    def month_set(self, month, actor, pools):
        """pools = {"keepsake": ["SKU", ...], ...} in priority order. Editing a month puts it back to draft."""
        theme = THEMES[month[5:7]][0]

        def tx(db):
            for lv, skus in pools.items():
                if lv not in LEVELS:
                    raise F.Rejected("bad_level", "Unknown level.")
                for sku in skus:
                    if not INV._row(db, sku):
                        raise F.Rejected("unknown_gift", "Gift %s is not in the inventory." % sku)
            db.execute("DELETE FROM drop_pool WHERE month=?", (month,))
            for lv, skus in pools.items():
                for i, sku in enumerate(skus):
                    db.execute("INSERT INTO drop_pool(month,level,gift_sku,priority) VALUES (?,?,?,?)", (month, lv, sku, i))
            db.execute("INSERT INTO drop_months(month,theme,status,updated_at) VALUES (?,?,'draft',?) ON CONFLICT(month) DO UPDATE "
                       "SET theme=excluded.theme, status='draft', approved_by=NULL, updated_at=excluded.updated_at",
                       (month, theme, self.f._now()))
            self._event(db, None, "month_drafted", {"month": month, "actor": actor})
        self.f._run(tx)

    def month_problems(self, db, month):
        _, cfg = self.config(db)
        out = []
        for lv in LEVELS:
            skus = [r[0] for r in db.execute("SELECT gift_sku FROM drop_pool WHERE month=? AND level=?", (month, lv))]
            if not skus:
                out.append("%s: no gifts in the pool" % lv)
            for sku in skus:
                g = INV._row(db, sku)
                cost = INV.landed_cost(g)
                if not g["cost_verified"] or cost is None:
                    out.append("%s: %s has no verified landed cost" % (lv, sku))
                elif cost > cfg["level_cost_cap"][lv] + 1e-9:
                    out.append("%s: %s costs %.2f, over the level cap %.2f" % (lv, sku, cost, cfg["level_cost_cap"][lv]))
                if not g["photo_url"]:
                    out.append("%s: %s has no photo" % (lv, sku))
        return out

    def month_approve(self, month, actor):
        def tx(db):
            if not db.execute("SELECT 1 FROM drop_months WHERE month=?", (month,)).fetchone():
                raise F.Rejected("unknown_month", "This month has no drop yet.")
            problems = self.month_problems(db, month)
            if problems:
                raise F.Rejected("pool_incomplete", "; ".join(problems))
            db.execute("UPDATE drop_months SET status='approved', approved_by=?, updated_at=? WHERE month=?", (actor, self.f._now(), month))
            return "approved"
        return self.f._run(tx)

    # ------------------------------------------------------------ level (pure, testable)
    @staticmethod
    def level_for(spend, tier, cfg):
        """Earned level from the month's net spend and tier, or None. Higher spend never gives a lower level."""
        th = cfg["thresholds"]
        got = None
        for lv in LEVELS:
            if spend + 1e-9 >= th[lv]:
                got = lv
        if got is None:
            return None
        rank = RANK[got]
        if tier == "elite" and cfg.get("elite_step_up"):
            rank += 1
        return LEVELS[min(rank, RANK[cfg["tier_cap"][tier]], 3)]

    def _month_window(self, month):
        y, m = int(month[:4]), int(month[5:7])
        start = int(datetime(y, m, 1, tzinfo=ZoneInfo(self.tz)).astimezone(timezone.utc).timestamp())
        return start, R.next_month_start(start, self.tz)

    def month_spend(self, db, cid, month):
        """Net qualifying purchases paid in the store-time month: product total after discounts, no tax, shipping or
        gift cards, minus refunds; cancelled, test, refunded, voided and unpaid orders count 0 (same rule as tiers)."""
        start, end = self._month_window(month)
        spend = 0.0
        for total, current, refunded, cancelled, fin, test in db.execute(
                "SELECT total, current_total, refunded, cancelled, financial_status, test FROM orders WHERE customer_id=? "
                "AND paid_at IS NOT NULL AND paid_at>=? AND paid_at<?", (cid, start, end)):
            if cancelled or test or fin in F.BAD_FINANCIAL or total is None:
                continue
            net = total - refunded if current is None else min(total - refunded, current)
            spend += max(net, 0.0)
        return round(spend, 2)

    # ------------------------------------------------------------ assignment (server only)
    def _received(self, db, cid):
        return {r[0] for r in db.execute("SELECT gift_sku FROM drop_entitlements WHERE customer_id=? AND gift_sku IS NOT NULL "
                                         "AND status IN ('assigned','revealed')", (cid,))}

    def _pick(self, db, cid, month, level, spend, tier, cfg, now):
        """(sku, level, landed cost) or (None, None, None). Tries the earned level, then lower levels only."""
        received = self._received(db, cid)
        for lv in reversed(LEVELS[:RANK[level] + 1]):
            cap = min(cfg["level_cost_cap"][lv], cfg["max_gift_ratio"] * spend)
            rows = db.execute("SELECT gift_sku FROM drop_pool WHERE month=? AND level=? ORDER BY priority, gift_sku", (month, lv)).fetchall()
            for (sku,) in rows:
                g = INV._row(db, sku)
                cost = INV.landed_cost(g) if g else None
                if not g or not g["cost_verified"] or cost is None or cost > cap + 1e-9:
                    continue
                if sku in received or self.r._owns_piece(db, cid, sku):
                    continue
                ok, _ = INV.open_for(db, sku, now, tier=tier)
                if ok:
                    return sku, lv, cost
        return None, None, None

    def evaluate(self, customer_id, month=None):
        """Idempotent. Called by the server after orders/paid and refunds (never by the browser). Creates the month's
        drop once the member reaches a level, upgrades it while it is still unrevealed, and withdraws or lowers it
        if a refund takes the spend below the level before the gift ships."""
        cid = str(customer_id)
        if self.r.tier(cid)["eligible"] is False:
            return {"status": "not_member"}
        st, cfg = self.config()
        if st != "live":
            return {"status": "program_off"}
        if cfg["require_founder_gate"]:
            blocked = self.r.gate(cid)
            if blocked:
                return {"status": "blocked", "reason": blocked}
        tier = self.r.tier(cid)["tier"]

        def tx(db):
            now = self.f._now()
            mon = month or self.r.month(now)
            if not db.execute("SELECT 1 FROM drop_months WHERE month=? AND status='approved'", (mon,)).fetchone():
                return {"status": "month_not_approved", "month": mon}
            spend = self.month_spend(db, cid, mon)
            earned = self.level_for(spend, tier, cfg)
            row = db.execute("SELECT id, status, level, gift_sku, shipping FROM drop_entitlements WHERE customer_id=? AND month=?",
                             (cid, mon)).fetchone()
            if row:
                return self._re_evaluate(db, row, cid, mon, earned, spend, tier, cfg, now)
            if earned is None:
                return {"status": "not_reached", "month": mon, "spend": spend}
            holder = self.r._holder(db, cid)
            if holder and db.execute("SELECT 1 FROM drop_entitlements WHERE holder=? AND month=? AND customer_id!=?",
                                     (holder, mon, cid)).fetchone():
                self.f._sec(db, "drop_duplicate_person", "warning", "customer:" + cid, {"month": mon})
                return {"status": "duplicate_person", "month": mon}
            sku, lv, cost = self._pick(db, cid, mon, earned, spend, tier, cfg, now)
            _, end = self._month_window(mon)
            open_until = end
            for _ in range(int(cfg["open_grace_months"])):
                open_until = R.next_month_start(open_until, self.tz)
            status = "assigned" if sku else "pending_stock"
            cur = db.execute("INSERT INTO drop_entitlements(customer_id,month,holder,level,earned_level,gift_sku,landed_cost,spend,tier,"
                             "status,assigned_at,open_until,reason,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (cid, mon, holder, lv, earned, sku, cost, spend, tier, status, now if sku else None, open_until,
                              None if lv == earned else ("stock_step_down" if sku else "no_stock"), now))
            eid = cur.lastrowid
            if sku:
                INV.reserve(db, sku, 1, "drop:%d" % eid, now)
            else:
                self.f._sec(db, "drop_pending_stock", "info", "customer:" + cid, {"month": mon, "level": earned})
            self._event(db, eid, "assigned" if sku else "pending_stock", {"level": lv, "earned": earned, "sku": sku, "spend": spend})
            return {"status": status, "month": mon, "level": lv, "earned_level": earned, "entitlement_id": eid}
        return self.f._run(tx)

    def _re_evaluate(self, db, row, cid, mon, earned, spend, tier, cfg, now):
        eid, status, level, sku, shipping = row
        db.execute("UPDATE drop_entitlements SET spend=?, updated_at=? WHERE id=?", (spend, now, eid))
        locked = status == "revealed" or shipping in ("packed", "shipped", "delivered")
        if status in ("withdrawn", "expired"):
            if earned is None or status == "expired" or now >= self._month_window(mon)[1]:
                return {"status": status, "month": mon}
            status = "pending_stock"                     # spend came back in the same month: the right comes back
        if earned is None:
            if locked and shipping in ("packed", "shipped", "delivered"):
                return {"status": status, "month": mon, "note": "already_shipped"}
            self._release(db, eid, sku, now, "withdrawn", "spend_below_level")
            return {"status": "withdrawn", "month": mon}
        if locked:
            if RANK[earned] < RANK[level] and shipping not in ("packed", "shipped", "delivered"):
                # a refund after the reveal: the revealed gift no longer matches; owner reviews (never silently swapped)
                self._event(db, eid, "needs_review", {"earned_now": earned, "revealed": level})
                self.f._sec(db, "drop_review_after_refund", "warning", "customer:" + cid, {"month": mon})
                return {"status": status, "month": mon, "review": True}
            return {"status": status, "month": mon, "level": level}
        cur_rank = RANK[level] if (level and status == "assigned") else -1
        if status == "assigned" and RANK[earned] == cur_rank:
            return {"status": status, "month": mon, "level": level}
        # unrevealed: re-pick for the new earned level (upgrade, downgrade or stock came back)
        if sku:
            INV.release(db, sku, 1, "drop:%d" % eid, now)
        new_sku, lv, cost = self._pick(db, cid, mon, earned, spend, tier, cfg, now)
        new_status = "assigned" if new_sku else "pending_stock"
        db.execute("UPDATE drop_entitlements SET level=?, earned_level=?, gift_sku=?, landed_cost=?, status=?, assigned_at=?, reel=NULL, "
                   "reason=?, updated_at=? WHERE id=?", (lv, earned, new_sku, cost, new_status, now if new_sku else None,
                                                        None if lv == earned else ("stock_step_down" if new_sku else "no_stock"), now, eid))
        if new_sku:
            INV.reserve(db, new_sku, 1, "drop:%d" % eid, now)
        self._event(db, eid, "reassigned", {"from": level, "to": lv, "earned": earned, "sku": new_sku})
        return {"status": new_status, "month": mon, "level": lv, "earned_level": earned, "entitlement_id": eid}

    def retry_pending(self):
        """Daily job: drops kept as pending_stock get a gift as soon as stock or capacity comes back."""
        db = self.f._connect()
        try:
            rows = db.execute("SELECT customer_id, month FROM drop_entitlements WHERE status='pending_stock'").fetchall()
        finally:
            db.close()
        return [self.evaluate(c, m) for c, m in rows]

    def _release(self, db, eid, sku, now, status, reason):
        if sku:
            INV.release(db, sku, 1, "drop:%d" % eid, now)
        db.execute("UPDATE drop_entitlements SET status=?, gift_sku=NULL, landed_cost=NULL, reel=NULL, shipping='cancelled', reason=?, "
                   "updated_at=? WHERE id=?", (status, reason, now, eid))
        self._event(db, eid, status, {"reason": reason})

    def expire_due(self):
        """Daily job: unopened drops past their open window expire and release stock (revealed gifts are kept)."""
        def tx(db):
            now = self.f._now()
            rows = db.execute("SELECT id, gift_sku FROM drop_entitlements WHERE status IN ('assigned','pending_stock') AND open_until<=?",
                              (now,)).fetchall()
            for eid, sku in rows:
                self._release(db, eid, sku, now, "expired", "open_window_ended")
            return len(rows)
        return self.f._run(tx)

    # ------------------------------------------------------------ reveal (customer, read-mostly)
    def _seed(self, eid, cid, month):
        return hmac.new(self.f.pepper if isinstance(self.f.pepper, bytes) else str(self.f.pepper).encode(),
                        ("reel:%s:%s:%s" % (eid, cid, month)).encode(), hashlib.sha256).digest()

    def _build_reel(self, db, eid, cid, month, level, sku):
        """Cosmetic reel, stored once: cards from the earned level and LOWER levels of this month's pool only."""
        allowed = LEVELS[:RANK[level] + 1]
        pool = [(r[0], r[1]) for r in db.execute("SELECT gift_sku, level FROM drop_pool WHERE month=? ORDER BY level, priority", (month,))
                if r[1] in allowed]
        seed = self._seed(eid, cid, month)
        reel = []
        for i in range(REEL_LEN):
            if i == WIN_INDEX:
                s, lv = sku, level
            else:
                s, lv = pool[seed[i % 32] * (i + 1) % len(pool)]
            g = INV._row(db, s)
            reel.append({"sku": s, "level": lv, "name": g["name"], "image": g["photo_url"]})
        return reel

    def reveal(self, customer_id):
        """customer_id comes from the signed app proxy request. Returns the stored result; never assigns a gift.
        Any number of calls, from any device, returns the same gift and the same reel."""
        cid = str(customer_id)

        def tx(db):
            now = self.f._now()
            row = db.execute("SELECT id, month, level, gift_sku, status, reel, open_until FROM drop_entitlements WHERE customer_id=? "
                             "AND status IN ('assigned','revealed') ORDER BY month DESC LIMIT 1", (cid,)).fetchone()
            if not row:
                raise F.Rejected("no_drop", "You don't have a Ritual Drop to open right now.")
            eid, mon, level, sku, status, reel, open_until = row
            if status == "assigned" and now >= open_until:
                raise F.Rejected("expired", "This Ritual Drop has expired.")
            if reel is None:
                reel = json.dumps(self._build_reel(db, eid, cid, mon, level, sku))
                db.execute("UPDATE drop_entitlements SET reel=? WHERE id=?", (reel, eid))
            first = status == "assigned"
            db.execute("UPDATE drop_entitlements SET status='revealed', revealed_at=COALESCE(revealed_at,?), reveal_count=reveal_count+1, "
                       "updated_at=? WHERE id=?", (now, now, eid))
            if first:
                self._event(db, eid, "revealed", {})
            g = INV._row(db, sku)
            return {"entitlement_id": eid, "month": mon, "theme": self.theme(mon), "level": level, "first_reveal": first,
                    "gift": {"sku": sku, "name": g["name"], "image": g["photo_url"], "description": g["description"]},
                    "reel": json.loads(reel), "win_index": WIN_INDEX}
        return self.f._run(tx)

    # ------------------------------------------------------------ shipping (never a separate parcel without consent)
    def shipping_plan(self, customer_id, open_order_id=None, single_parcel_ok=False):
        """Decide how the revealed gift travels. With an unfulfilled order and a confirmed single-parcel route it is
        packed with that order; otherwise it waits for the next order or for the customer's explicit choice."""
        cid = str(customer_id)

        def tx(db):
            st, cfg = self.config(db)
            row = db.execute("SELECT id, shipping FROM drop_entitlements WHERE customer_id=? AND status='revealed' "
                             "AND shipping IN ('not_ready','awaiting_next_order','awaiting_customer_choice') ORDER BY month DESC LIMIT 1",
                             (cid,)).fetchone()
            if not row:
                return None
            eid = row[0]
            if open_order_id and single_parcel_ok:
                plan, oid = "with_order", str(open_order_id)
            elif cfg["separate_shipping_fee"] is None:
                plan, oid = "awaiting_next_order", None
            else:
                plan, oid = "awaiting_customer_choice", None
            db.execute("UPDATE drop_entitlements SET shipping=?, order_id=?, updated_at=? WHERE id=?", (plan, oid, self.f._now(), eid))
            self._event(db, eid, "shipping_plan", {"plan": plan, "order": oid})
            out = {"entitlement_id": eid, "shipping": plan}
            if plan == "awaiting_customer_choice":
                out["options"] = {"with_next_order": 0.0, "separate": cfg["separate_shipping_fee"]}
            return out
        return self.f._run(tx)

    def choose_shipping(self, customer_id, choice, accepted_fee=None):
        if choice not in ("with_next_order", "separate"):
            raise F.Rejected("bad_choice", "Unknown choice.")
        cid = str(customer_id)

        def tx(db):
            st, cfg = self.config(db)
            row = db.execute("SELECT id FROM drop_entitlements WHERE customer_id=? AND shipping='awaiting_customer_choice' "
                             "ORDER BY month DESC LIMIT 1", (cid,)).fetchone()
            if not row:
                raise F.Rejected("nothing_to_choose", "There is no gift waiting for a shipping choice.")
            if choice == "separate" and (accepted_fee is None or abs(float(accepted_fee) - float(cfg["separate_shipping_fee"])) > 0.005):
                raise F.Rejected("fee_not_accepted", "Please confirm the shipping fee shown to you.")
            plan = "separate_accepted" if choice == "separate" else "awaiting_next_order"
            db.execute("UPDATE drop_entitlements SET shipping=?, updated_at=? WHERE id=?", (plan, self.f._now(), row[0]))
            self._event(db, row[0], "customer_choice", {"choice": choice, "fee": accepted_fee})
            return plan
        return self.f._run(tx)

    def mark_shipped(self, entitlement_id, actor):
        def tx(db):
            row = db.execute("SELECT gift_sku, shipping, status FROM drop_entitlements WHERE id=?", (entitlement_id,)).fetchone()
            if not row or row[2] != "revealed" or row[1] not in ("with_order", "separate_accepted", "packed"):
                raise F.Rejected("bad_state", "Only a revealed gift with an agreed shipping plan can ship.")
            INV.ship(db, row[0], 1, "drop:%d" % entitlement_id, self.f._now(), actor)
            db.execute("UPDATE drop_entitlements SET shipping='shipped', updated_at=? WHERE id=?", (self.f._now(), entitlement_id))
            self._event(db, entitlement_id, "shipped", {"actor": actor})
            return "shipped"
        return self.f._run(tx)

    # ------------------------------------------------------------ member panel
    def theme(self, month):
        key, title, line, accent = THEMES[month[5:7]]
        return {"key": key, "title": title, "line": line, "accent": accent}

    def panel(self, customer_id):
        cid = str(customer_id)
        st, cfg = self.config()
        tier = self.r.tier(cid)["tier"]
        db = self.f._connect()
        try:
            mon = self.r.month(self.f._now())
            spend = self.month_spend(db, cid, mon)
            earned = self.level_for(spend, tier, cfg)
            th = cfg["thresholds"]
            nxt = next((lv for lv in LEVELS if spend + 1e-9 < th[lv]), None)
            cap = cfg["tier_cap"][tier]
            if nxt and RANK[nxt] > RANK[cap]:
                nxt = None
            rows = db.execute("SELECT id, month, level, gift_sku, status, shipping, revealed_at FROM drop_entitlements WHERE customer_id=? "
                              "ORDER BY month DESC", (cid,)).fetchall()
            history = []
            for eid, m, lv, sku, s, ship, rev in rows:
                g = INV._row(db, sku) if sku else None
                hidden = s == "assigned"           # never show an unrevealed gift's name in the panel
                history.append({"month": m, "theme": self.theme(m)["title"], "level": lv, "status": s, "shipping": ship,
                                "gift": None if hidden or not g else g["name"]})
            current = next((h for h in history if h["month"] == mon), None)
            return {"program": st, "month": mon, "theme": self.theme(mon), "tier": tier, "spend": spend, "level_now": earned,
                    "can_open": bool(current and current["status"] == "assigned"), "current": current, "history": history,
                    "collection": [h["gift"] for h in history if h["status"] == "revealed" and h["gift"]],
                    "next": None if not nxt else {"level": nxt, "at": th[nxt], "to_go": round(th[nxt] - spend, 2)},
                    "terms": TERMS}
        finally:
            db.close()

    def _event(self, db, eid, event, detail):
        db.execute("INSERT INTO drop_events(at,entitlement_id,event,detail) VALUES (?,?,?,?)", (self.f._now(), eid, event, json.dumps(detail)))


TERMS = ("Ritual Drops are a free thank-you gift for Founders members. You never pay to open a drop. "
         "Your gift is chosen for you before you open it, from your membership tier and the net amount of your purchases this "
         "month (after discounts and refunds, without tax, shipping or gift cards). The opening animation only reveals it. "
         "One drop per member per month. Unopened drops can be opened until the end of the following month. Gifts ship with "
         "your next order; we never send a separate parcel or charge shipping without asking you first. Gifts have no cash "
         "value and cannot be exchanged. A refund that takes your monthly total below your level may withdraw a gift that "
         "has not shipped yet.")
