"""
Ardora Monthly Rewards (V8.2 reference implementation, standard library only, shares the Founders database).

Owner decisions (2026-12-17):
  * tiers from the last 30 days of qualifying spend (product total after discounts, no tax/shipping/gift cards,
    refunds deducted): Member < $50 <= Gold < $100 <= Elite. Thresholds are admin-editable.
  * rewards renew on the 1st of every month, are different per tier, and each reward can be used once.
  * physical rewards ship WITH a qualifying order (never alone), to avoid paying shipping twice.
  * nothing is switched on without the owner: a campaign is created as a DRAFT, only the owner role can approve it,
    and the monthly rollover activates approved campaigns only. The 12-month plan is seeded as drafts.

V8.1 fixes (ChatGPT V8 independent audit):
  P0-1  a month has an explicit store time zone (store_timezone, default America/Los_Angeles, owner to confirm).
        At month end every unused reward of that month closes: codes are deactivated, physical rewards still waiting
        for an order expire and their stock and budget are released. A reward of a past month is never attached to a
        new order, even if the daily rollover has not run yet. Physical rewards attach only to an order whose product
        total reaches physical_min_order, an owner setting that must be set before a physical campaign can be approved.
        A cancelled order never brings an expired reward back.
  P0-2  one monthly reward per customer per calendar month, enforced by the database (reward_monthly primary key,
        written in the same transaction as the claim). Moving up a tier mid-month does not unlock a second reward.
        "Swap an unused reward on upgrade" is a written proposal only (V8_1 decisions table), not implemented.
  P0-3  one idempotent closing routine (_close_claim) for month end, campaign cancel, refund that drops the tier and
        loss of membership. It never touches used rewards or rewards already packed with an order. Each Shopify call
        is queued once with an idempotency key; outbox.py sends, retries and reconciles them.
  P0-4  cost controls before approval: every campaign needs a period budget; percent off needs a maximum dollar
        discount and a minimum cart; free shipping needs a maximum shipping cost and a minimum cart; physical rewards
        need SKU, unit cost (> 0) and stock. A claim reserves the worst-case cost, the actual cost replaces it when the
        code is used, and a campaign closes itself (sold out) when its budget or stock cannot cover one more claim.
  P0-5  claiming needs, on the server: a final Founders membership, the verified phone of that membership and a card
        activated by this account (Founders.reward_gate). The customer id comes from the signed app proxy request.
"""
import calendar
import json
import secrets
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import founders as F

# V8.2 (2026-12-17 owner brief "Customer Experience, Loyalty & Reward Inventory"):
#   * new reward kinds: fixed_amount (a fixed USD discount code), accessory and collection_gift (physical, from the
#     Ardora gift inventory); campaigns can be paused/resumed and edited while still drafts;
#   * segments by purchase history: new_or_inactive members (no qualifying order in 90 days) only get low-cost perks
#     (worst-case cost <= low_cost_cap), regular and high_value members can get more valuable rewards;
#   * the same reward cannot be claimed twice from several accounts that share a verified phone (holder check);
#   * reminders before a reward expires are QUEUED in the outbox (nothing is sent in development);
#   * physical items that exist in the gift inventory (inventory.py) reserve real stock at claim and release it when
#     the reward closes, so an out-of-stock gift closes itself. All amounts remain provisional drafts.

TIERS = ("member", "gold", "elite")
KINDS = ("percent_off", "free_shipping", "fixed_amount", "free_product", "physical_gift", "mystery_gift", "accessory",
         "collection_gift")
CODE_KINDS = {"percent_off", "free_shipping", "fixed_amount"}
SEGMENTS = ("all", "new_or_inactive", "regular", "high_value")
PHYSICAL = {"free_product", "physical_gift", "mystery_gift", "accessory", "collection_gift"}
OPEN = ("issued", "waiting_for_order")            # rewards that can still be closed
DEFAULTS = {
    "gold_min": 50.0, "elite_min": 100.0, "rewards_require_founder": True, "max_percent_off": 30,
    "store_timezone": "America/Los_Angeles",      # V8.1: month boundary = midnight on the 1st in this zone (owner to confirm)
    "rewards_require_card_activation": True,      # V8.1 P0-5 (audit); owner may relax it, see decisions table
    "physical_min_order": None,                   # V8.1 P0-1: must be set by the owner before physical campaigns
    "low_cost_cap": 5.0,                          # V8.2: worst-case cost cap for new / inactive members (draft)
    "regular_min_90d": 1,                         # V8.2: qualifying orders in 90 days to count as "regular" (draft)
    "high_value_90d": 250.0,                      # V8.2: 90-day spend for "high_value" (draft)
    "reminder_days": 3,                           # V8.2: reminder this many days before a reward expires
}
SETTINGS = {"gold_min", "elite_min", "physical_min_order", "low_cost_cap", "high_value_90d"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS reward_campaigns (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  month TEXT NOT NULL CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
  tier TEXT NOT NULL CHECK (tier IN ('member','gold','elite')),
  kind TEXT NOT NULL CHECK (kind IN ('percent_off','free_shipping','fixed_amount','free_product','physical_gift','mystery_gift',
                                    'accessory','collection_gift')),
  title TEXT NOT NULL,
  value REAL,                      -- percent for percent_off
  items TEXT,                      -- JSON list of {sku,name,unit_cost,stock} for physical / mystery rewards
  stock INTEGER,                   -- total claims allowed (NULL = limited by budget only, codes)
  budget REAL,                     -- max total cost in USD for the month (required for approval since V8.1)
  unit_cost REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','approved','active','paused','ended','cancelled')),
  note TEXT,
  created_by TEXT NOT NULL,
  approved_by TEXT,
  approved_at INTEGER,
  max_discount_usd REAL,           -- V8.1 percent_off: worst-case dollar discount per order (reserved per claim)
  min_cart_usd REAL,               -- V8.1 codes: minimum product subtotal for the code
  max_shipping_usd REAL,           -- V8.1 free_shipping: highest shipping rate the code may cover
  sold_out_at INTEGER,             -- V8.1 closed automatically when budget or stock cannot cover one more claim
  segment TEXT NOT NULL DEFAULT 'all',  -- V8.2 all / new_or_inactive / regular / high_value
  UNIQUE (month, tier, title)
);
CREATE TABLE IF NOT EXISTS reward_claims (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  campaign_id INTEGER NOT NULL REFERENCES reward_campaigns(id),
  customer_id TEXT NOT NULL,
  tier_at_claim TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('issued','waiting_for_order','attached','used','reversed','expired')),
  code TEXT UNIQUE,
  item TEXT,
  cost REAL NOT NULL DEFAULT 0,    -- V8.1: committed cost = reservation, then actual cost on use, 0 once closed unused
  order_id TEXT,
  claimed_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  reserved REAL,                   -- V8.1 worst-case cost reserved at claim time
  actual_cost REAL,                -- V8.1 real cost once used (discount amount, shipping, item cost)
  closed_reason TEXT,              -- V8.1 month_ended / campaign_cancelled / tier_spend_refunded / membership_removed
  month TEXT,                      -- V8.1 the store-time month the reward belongs to
  holder TEXT,                     -- V8.2 verified-phone hash of the claimer (one reward per person, not per account)
  reminded_at INTEGER,             -- V8.2 expiry reminder queued
  UNIQUE (campaign_id, customer_id)          -- each reward once per customer
);
CREATE TABLE IF NOT EXISTS reward_monthly (  -- V8.1 P0-2: one monthly reward per customer per month
  customer_id TEXT NOT NULL,
  month TEXT NOT NULL,
  claim_id INTEGER NOT NULL,
  PRIMARY KEY (customer_id, month)
);
CREATE TABLE IF NOT EXISTS reward_history (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, customer_id TEXT, claim_id INTEGER, event TEXT, detail TEXT);
"""

NEW_COLUMNS = {
    "reward_campaigns": (("max_discount_usd", "REAL"), ("min_cart_usd", "REAL"), ("max_shipping_usd", "REAL"), ("sold_out_at", "INTEGER"),
                         ("segment", "TEXT NOT NULL DEFAULT 'all'")),
    "reward_claims": (("reserved", "REAL"), ("actual_cost", "REAL"), ("closed_reason", "TEXT"), ("month", "TEXT"), ("holder", "TEXT"),
                      ("reminded_at", "INTEGER")),
}


def month_of(ts, tz="UTC"):
    """Calendar month of a timestamp in the given IANA zone. V8 used UTC everywhere; V8.1 Rewards pass the store zone."""
    return datetime.fromtimestamp(ts, ZoneInfo(tz)).strftime("%Y-%m")


def next_month_start(ts, tz="UTC"):
    """Unix time of midnight on the 1st of the next month in the given zone (DST handled by zoneinfo)."""
    d = datetime.fromtimestamp(ts, ZoneInfo(tz))
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    if tz == "UTC":
        return calendar.timegm((y, m, 1, 0, 0, 0))
    return int(datetime(y, m, 1, tzinfo=ZoneInfo(tz)).astimezone(timezone.utc).timestamp())


GATE_MESSAGES = {
    "not_member": "Monthly Rewards are for Founders members.",
    "membership_not_final": "Monthly Rewards open once your Founders membership is confirmed.",
    "phone_not_verified": "Please verify your phone number to use Monthly Rewards.",
    "card_not_activated": "Activate your Founders card to unlock Monthly Rewards.",
}


class Rewards:
    def __init__(self, founders, config=None):
        self.f = founders
        self.cfg = dict(DEFAULTS, **(config or {}))
        self.tz = self.cfg["store_timezone"]
        ZoneInfo(self.tz)  # fail fast on a wrong zone name
        db = self.f._connect()
        db.executescript(SCHEMA)
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("BEGIN IMMEDIATE")
        sql = db.execute("SELECT sql FROM sqlite_master WHERE name='reward_campaigns'").fetchone()[0]
        if "fixed_amount" not in sql:  # V8.1 -> V8.2: widen the kind / status CHECKs (SQLite cannot ALTER a CHECK)
            for col, ddl in NEW_COLUMNS["reward_campaigns"]:
                if col not in F._columns(db, "reward_campaigns"):
                    db.execute("ALTER TABLE reward_campaigns ADD COLUMN %s %s" % (col, ddl))
            cols = ",".join(F._columns(db, "reward_campaigns"))
            new_sql = SCHEMA[SCHEMA.index("CREATE TABLE IF NOT EXISTS reward_campaigns"):]
            new_sql = new_sql[:new_sql.index("\n);") + 3].replace("reward_campaigns", "reward_campaigns_v82", 1)
            db.execute(new_sql)
            db.execute("INSERT INTO reward_campaigns_v82(%s) SELECT %s FROM reward_campaigns" % (cols, cols))  # nosec B608
            db.execute("DROP TABLE reward_campaigns")
            db.execute("ALTER TABLE reward_campaigns_v82 RENAME TO reward_campaigns")
        for table, cols in NEW_COLUMNS.items():  # V8 -> V8.1 migration
            have = F._columns(db, table)
            for col, ddl in cols:
                if col not in have:
                    db.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, col, ddl))
        db.execute("COMMIT")
        db.execute("PRAGMA foreign_keys=ON")
        db.close()
        self._inventory = None
        try:
            import inventory as _inv
            self._inv = _inv
        except ImportError:  # pragma: no cover
            self._inv = None

    def month(self, ts=None):
        return month_of(self.f._now() if ts is None else ts, self.tz)

    def next_start(self, ts=None):
        return next_month_start(self.f._now() if ts is None else ts, self.tz)

    # ---------------------------------------------------------------- settings and tiers
    def _setting(self, db, key):
        row = db.execute("SELECT value FROM settings WHERE key=?", ("rewards." + key,)).fetchone()
        if row:
            return float(row[0])
        return None if self.cfg[key] is None else float(self.cfg[key])

    def set_setting(self, key, value, actor):
        """Owner settings: tier thresholds and the minimum order a physical reward ships with."""
        if key not in SETTINGS:
            raise F.Rejected("bad_setting", "Unknown setting.")
        v = float(value)

        def tx(db):
            if key in ("low_cost_cap", "high_value_90d"):
                if not 0 <= v <= 100000:
                    raise F.Rejected("bad_setting", "Value out of range.")
                out = {key: v}
            elif key == "physical_min_order":
                if not 0 <= v <= 10000:
                    raise F.Rejected("bad_setting", "Minimum must be between 0 and 10000.")
                out = {"physical_min_order": v}
            else:
                gold = v if key == "gold_min" else self._setting(db, "gold_min")
                elite = v if key == "elite_min" else self._setting(db, "elite_min")
                if not 0 < gold < elite <= 10000:
                    raise F.Rejected("bad_setting", "Gold must be above 0 and below Elite.")
                out = {"gold_min": gold, "elite_min": elite}
            db.execute("INSERT INTO settings(key,value,updated_at,actor) VALUES (?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                       "value=excluded.value, updated_at=excluded.updated_at, actor=excluded.actor",
                       ("rewards." + key, str(v), self.f._now(), actor))
            self.f._log(db, "setting_changed", None, None, {"key": "rewards." + key, "value": v, "actor": actor})
            return out
        return self.f._run(tx)

    def set_threshold(self, key, value, actor):
        if key not in ("gold_min", "elite_min"):
            raise F.Rejected("bad_setting", "Unknown setting.")
        return self.set_setting(key, value, actor)

    def tier(self, customer_id):
        spend = self.f.spend_window(customer_id, 30)
        db = self.f._connect()
        try:
            gold, elite = self._setting(db, "gold_min"), self._setting(db, "elite_min")
            founder = db.execute("SELECT 1 FROM members WHERE customer_id=?", (str(customer_id),)).fetchone() is not None
        finally:
            db.close()
        name = "elite" if spend >= elite else "gold" if spend >= gold else "member"
        nxt = {"member": ("gold", gold), "gold": ("elite", elite), "elite": (None, None)}[name]
        return {"tier": name, "spend_30d": spend, "eligible": founder or not self.cfg["rewards_require_founder"],
                "next_tier": nxt[0], "to_next": round(max(nxt[1] - spend, 0), 2) if nxt[1] else 0.0,
                "progress": round(min(spend / nxt[1], 1.0), 3) if nxt[1] else 1.0}

    def gate(self, customer_id):
        """None if the customer may claim, else the reason (server-side, P0-5)."""
        if not self.cfg["rewards_require_founder"]:
            return None
        return self.f.reward_gate(customer_id, require_activation=self.cfg["rewards_require_card_activation"])

    # ---------------------------------------------------------------- campaigns (draft -> approved -> active -> ended)
    def campaign_create(self, month, tier, kind, title, actor, value=None, items=None, stock=None, budget=None,
                        unit_cost=0.0, note=None, max_discount_usd=None, min_cart_usd=None, max_shipping_usd=None, segment="all"):
        if tier not in TIERS or kind not in KINDS or segment not in SEGMENTS:
            raise F.Rejected("bad_campaign", "Unknown tier, segment or reward kind.")
        if kind == "fixed_amount" and not (value and 0 < float(value) <= 500):
            raise F.Rejected("bad_campaign", "A fixed amount must be between $1 and $500.")
        if kind == "percent_off" and not (value and 0 < float(value) <= self.cfg["max_percent_off"]):
            raise F.Rejected("bad_campaign", "Percent must be between 1 and %d." % self.cfg["max_percent_off"])
        if kind in PHYSICAL and not items:
            raise F.Rejected("bad_campaign", "Physical rewards need at least one item with cost and stock.")

        def tx(db):
            cur = db.execute("INSERT INTO reward_campaigns(month,tier,kind,title,value,items,stock,budget,unit_cost,note,created_by,"
                             "max_discount_usd,min_cart_usd,max_shipping_usd,segment) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (month, tier, kind, title, value, json.dumps(items) if items else None, stock, budget, unit_cost,
                              note, actor, max_discount_usd, min_cart_usd, max_shipping_usd, segment))
            return cur.lastrowid
        return self.f._run(tx)

    def _approval_problem(self, db, kind, stock, budget, items, max_discount, min_cart, max_shipping, value=None, segment="all"):
        if budget is None or budget <= 0:
            return "Set a monthly budget (USD) before approval."
        if kind == "fixed_amount":
            if min_cart is None or min_cart < 0:
                return "Fixed-amount rewards need a minimum cart value."
            if float(value or 0) > budget:
                return "The budget must cover at least one discount."
        if segment == "new_or_inactive":
            worst = self._reservation(kind, max_discount, max_shipping, 0, value)
            if kind in PHYSICAL:
                worst = max([float(it.get("unit_cost") or 0) for it in json.loads(items or "[]")] or [0])
            if worst > self._setting(db, "low_cost_cap") + 1e-9:
                return "Rewards for new or inactive members must cost at most $%.2f." % self._setting(db, "low_cost_cap")
        if stock is not None and int(stock) < 1:
            return "Stock must be at least 1."
        if kind == "percent_off":
            if not max_discount or max_discount <= 0:
                return "Percent rewards need a maximum dollar discount per order."
            if min_cart is None or min_cart < 0:
                return "Percent rewards need a minimum cart value."
            if max_discount > budget:
                return "The budget must cover at least one maximum discount."
        if kind == "free_shipping":
            if not max_shipping or max_shipping <= 0:
                return "Free shipping needs a maximum shipping cost."
            if min_cart is None or min_cart < 0:
                return "Free shipping needs a minimum cart value."
            if max_shipping > budget:
                return "The budget must cover at least one shipment."
        if kind in PHYSICAL:
            its = json.loads(items or "[]")
            if not its or any(not it.get("sku") or str(it.get("sku")).startswith("TBD") or not it.get("unit_cost")
                              or float(it["unit_cost"]) <= 0 or it.get("stock") is None or int(it["stock"]) < 1 for it in its):
                return "Every item needs a real SKU, a unit cost above 0 and stock before approval."
            if self._inv:
                for it in its:  # V8.2: an item that is in the gift inventory must be an ACTIVE gift with verified cost
                    g = self._inv._row(db, it["sku"]) if self._inv_table(db) else None
                    if g is not None and (g["status"] != "active" or not g["cost_verified"]):
                        return "Gift %s must be active in the gift inventory with a verified cost." % it["sku"]
            if self._setting(db, "physical_min_order") is None:
                return "Set the minimum order for physical rewards (physical_min_order) before approval."
        return None

    def campaign_approve(self, campaign_id, actor):
        """Owner only (enforced by AdminAPI roles). Refuses a reward whose cost controls are missing (P0-4)."""
        def tx(db):
            row = db.execute("SELECT status, kind, stock, budget, items, max_discount_usd, min_cart_usd, max_shipping_usd, value, segment "
                             "FROM reward_campaigns WHERE id=?", (campaign_id,)).fetchone()
            if not row or row[0] != "draft":
                raise F.Rejected("bad_state", "Only drafts can be approved.")
            problem = self._approval_problem(db, *row[1:])
            if problem:
                raise F.Rejected("cost_missing", problem)
            db.execute("UPDATE reward_campaigns SET status='approved', approved_by=?, approved_at=? WHERE id=?",
                       (actor, self.f._now(), campaign_id))
            return "approved"
        return self.f._run(tx)

    # ---------------------------------------------------------------- closing (P0-3): one idempotent routine
    def _close_claim(self, db, claim_id, reason):
        """Close an unused reward. Idempotent (conditional UPDATE): a second call, or a call on a used / packed reward,
        changes nothing. Releases the reserved budget (cost -> 0), queues the code deactivation and the gift stock
        release once each (idempotency keys)."""
        now = self.f._now()
        row = db.execute("SELECT customer_id, status, code, item FROM reward_claims WHERE id=?", (claim_id,)).fetchone()
        if not row or row[1] not in OPEN:
            return False
        cid, status, code, item = row
        new = "expired" if reason == "month_ended" else "reversed"
        if db.execute("UPDATE reward_claims SET status=?, cost=0, closed_reason=?, updated_at=? WHERE id=? AND status IN ('issued','waiting_for_order')",
                      (new, reason, now, claim_id)).rowcount != 1:
            return False
        db.execute("INSERT INTO reward_history(at,customer_id,claim_id,event,detail) VALUES (?,?,?,?,?)",
                   (now, cid, claim_id, new, json.dumps({"reason": reason})))
        if code:
            self.f._outbox(db, "discount_code_deactivate", {"code": code}, key="deactivate:" + code)
        if item:
            if self._piece_code(db, item):
                import collection as _col
                _col.Collection.release_box_win(db, claim_id)
            if self._inv and self._inv_table(db) and self._inv._row(db, item):
                self._inv.release(db, item, 1, "claim:%d" % claim_id, now)
            else:
                self.f._outbox(db, "gift_stock_release", {"sku": item, "claim_id": claim_id}, key="release:%d" % claim_id)
        if reason == "campaign_cancelled":  # the store withdrew it: the customer may pick another reward this month
            db.execute("DELETE FROM reward_monthly WHERE claim_id=?", (claim_id,))
        return True

    def campaign_cancel(self, campaign_id, actor):
        """Cancel a campaign: unused rewards are closed (codes deactivated); used or packed rewards are kept."""
        def tx(db):
            n = db.execute("UPDATE reward_campaigns SET status='cancelled', note=COALESCE(note,'')||? "
                           "WHERE id=? AND status IN ('draft','approved','active')", (" cancelled by " + actor, campaign_id)).rowcount
            closed = 0
            if n:
                for (claim_id,) in db.execute("SELECT id FROM reward_claims WHERE campaign_id=? AND status IN ('issued','waiting_for_order')",
                                              (campaign_id,)).fetchall():
                    closed += self._close_claim(db, claim_id, "campaign_cancelled")
                self.f._log(db, "reward_campaign_cancelled", None, None, {"campaign": campaign_id, "actor": actor, "closed": closed})
            return {"cancelled": n, "closed_claims": closed}
        return self.f._run(tx)

    def monthly_rollover(self):
        """Run daily (idempotent). On/after the 1st (store time zone): last month's campaigns end and every unused
        reward of a past month closes (codes deactivated, waiting physical rewards expire, stock/budget released);
        THIS month's APPROVED campaigns become active. Drafts are never activated."""
        def tx(db):
            month = self.month()
            ended = db.execute("UPDATE reward_campaigns SET status='ended' WHERE status='active' AND month<?", (month,)).rowcount
            expired = 0
            for (claim_id,) in db.execute("SELECT c.id FROM reward_claims c JOIN reward_campaigns k ON k.id=c.campaign_id "
                                          "WHERE k.month<? AND c.status IN ('issued','waiting_for_order')", (month,)).fetchall():
                expired += self._close_claim(db, claim_id, "month_ended")
            activated = db.execute("UPDATE reward_campaigns SET status='active' WHERE status='approved' AND month=?", (month,)).rowcount
            drafts = db.execute("SELECT COUNT(*) FROM reward_campaigns WHERE status='draft' AND month=?", (month,)).fetchone()[0]
            return {"month": month, "timezone": self.tz, "ended": ended, "expired_claims": expired, "activated": activated,
                    "drafts_left_inactive": drafts}
        return self.f._run(tx)

    # ---------------------------------------------------------------- customer side
    @staticmethod
    def _reservation(kind, max_discount, max_shipping, unit_cost, value=None):
        if kind == "fixed_amount":
            return float(value or 0)
        if kind == "percent_off":
            return float(max_discount or 0)
        if kind == "free_shipping":
            return float(max_shipping or 0)
        return float(unit_cost or 0)

    def _committed(self, db, campaign_id):
        """(claims holding stock, committed cost) of a campaign. Closed unused rewards hold neither."""
        return db.execute("SELECT COUNT(*), IFNULL(SUM(cost),0) FROM reward_claims WHERE campaign_id=? AND status NOT IN ('reversed','expired')",
                          (campaign_id,)).fetchone()

    def _check_sold_out(self, db, campaign_id):
        k = db.execute("SELECT kind, stock, budget, items, max_discount_usd, max_shipping_usd, sold_out_at, value FROM reward_campaigns WHERE id=?",
                       (campaign_id,)).fetchone()
        kind, stock, budget, items, max_discount, max_shipping, sold, value = k
        used, spent = self._committed(db, campaign_id)
        need = self._reservation(kind, max_discount, max_shipping, 0, value)
        if kind in PHYSICAL:
            its = json.loads(items)
            taken = dict(db.execute("SELECT item, COUNT(*) FROM reward_claims WHERE campaign_id=? AND status NOT IN ('reversed','expired') "
                                    "GROUP BY item", (campaign_id,)).fetchall())
            left = [it for it in its if taken.get(it["sku"], 0) < int(it["stock"]) and self._gift_open(db, it["sku"])]
            need = min((float(it["unit_cost"]) for it in left), default=None)
        out = (stock is not None and used >= stock) or need is None or (budget is not None and spent + need > budget + 1e-9)
        if out and not sold:
            db.execute("UPDATE reward_campaigns SET sold_out_at=? WHERE id=?", (self.f._now(), campaign_id))
            self.f._log(db, "reward_campaign_sold_out", None, None, {"campaign": campaign_id, "claims": used, "committed": round(spent, 2)})
            self.f._outbox(db, "owner_alert", {"kind": "reward_sold_out", "campaign": campaign_id}, key="soldout:%d" % campaign_id)
        elif not out and sold:  # budget or stock came back (closed rewards): reopen
            db.execute("UPDATE reward_campaigns SET sold_out_at=NULL WHERE id=?", (campaign_id,))
        return out

    def available(self, customer_id):
        cid = str(customer_id)
        t = self.tier(cid)
        now = self.f._now()
        month = self.month(now)
        blocked = self.gate(cid)
        db = self.f._connect()
        try:
            taken = db.execute("SELECT claim_id FROM reward_monthly WHERE customer_id=? AND month=?", (cid, month)).fetchone()
            seg = self._segment(db, cid, now)
            rows = db.execute("SELECT k.id, k.kind, k.title, k.value, k.min_cart_usd FROM reward_campaigns k WHERE k.status='active' "
                              "AND k.month=? AND k.tier=? AND k.segment IN ('all',?) AND k.sold_out_at IS NULL AND NOT EXISTS "
                              "(SELECT 1 FROM reward_claims c WHERE c.campaign_id=k.id AND c.customer_id=?)",
                              (month, t["tier"], seg, cid)).fetchall()
        finally:
            db.close()
        if not t["eligible"]:
            blocked = blocked or "not_member"
        if taken and not blocked:
            blocked = "claimed_this_month"
        return {"tier": t, "segment": seg, "month": month, "timezone": self.tz, "blocked": blocked,
                "expires_at": self.next_start(now), "carries_over": False,
                "rewards": [] if blocked else [dict(zip(("id", "kind", "title", "value", "min_cart_usd"), r)) for r in rows],
                "next_reward_in_s": self.next_start(now) - now}

    def claim(self, customer_id, campaign_id):
        """customer_id must come from the verified app proxy request (logged_in_customer_id), never from the browser."""
        cid = str(customer_id)
        t = self.tier(cid)
        if not t["eligible"]:
            raise F.Rejected("not_member", GATE_MESSAGES["not_member"])
        blocked = self.gate(cid)
        if blocked:
            self.f.security_event("reward_claim_refused", "info", "customer:" + cid, {"reason": blocked, "campaign": campaign_id})
            raise F.Rejected(blocked, GATE_MESSAGES[blocked])

        def tx(db):
            now = self.f._now()
            month = self.month(now)
            k = db.execute("SELECT status, month, tier, kind, title, value, items, stock, budget, unit_cost, max_discount_usd, "
                           "min_cart_usd, max_shipping_usd, sold_out_at, segment FROM reward_campaigns WHERE id=?", (campaign_id,)).fetchone()
            if not k or k[0] != "active" or k[1] != month:
                raise F.Rejected("not_available", "This reward is not available.")
            (status, cmonth, tier, kind, title, value, items, stock, budget, unit_cost, max_discount, min_cart,
             max_shipping, sold_out, segment) = k
            if segment not in ("all", self._segment(db, cid, now)):
                return "wrong_segment"
            holder = self._holder(db, cid)
            if holder and db.execute("SELECT 1 FROM reward_claims c JOIN reward_monthly m ON m.claim_id=c.id WHERE c.holder=? "
                                     "AND m.month=? AND c.customer_id!=?", (holder, month, cid)).fetchone():
                return "duplicate_person"
            if tier != t["tier"]:
                return "wrong_tier"
            if db.execute("SELECT 1 FROM reward_claims WHERE campaign_id=? AND customer_id=?", (campaign_id, cid)).fetchone():
                raise F.Rejected("already_claimed", "You already claimed this reward.")
            if db.execute("SELECT 1 FROM reward_monthly WHERE customer_id=? AND month=?", (cid, month)).fetchone():
                return "monthly_limit"
            if sold_out:
                raise F.Rejected("out_of_stock", "This month's reward has run out.")
            used, spent = self._committed(db, campaign_id)
            if stock is not None and used >= stock:
                raise F.Rejected("out_of_stock", "This month's reward has run out.")
            item, cost = None, self._reservation(kind, max_discount, max_shipping, unit_cost, value)
            if kind in PHYSICAL:
                its = json.loads(items)
                taken = dict(db.execute("SELECT item, COUNT(*) FROM reward_claims WHERE campaign_id=? AND status NOT IN ('reversed','expired') "
                                        "GROUP BY item", (campaign_id,)).fetchall())
                left = [it for it in its if taken.get(it["sku"], 0) < int(it["stock"]) and self._gift_open(db, it["sku"])]
                left = [it for it in left if not self._owns_piece(db, cid, it["sku"])]   # V8.3: never a duplicate collection piece
                if budget is not None:
                    left = [it for it in left if spent + float(it["unit_cost"]) <= budget + 1e-9]
                if not left:
                    raise F.Rejected("out_of_stock", "This month's reward has run out.")
                # V8.6: no random pick anywhere (owner rule: no chance). A "mystery" gift is a gift that is revealed later;
                # what the member gets is decided here, deterministically (first approved item in stock), and stored.
                pick = left[0]
                item, cost = pick["sku"], float(pick["unit_cost"])
            if budget is not None and spent + cost > budget + 1e-9:
                raise F.Rejected("out_of_stock", "This month's reward has run out.")
            code = None
            if kind in CODE_KINDS:
                code = "AR-%s-%s" % (month.replace("-", ""), secrets.token_hex(4).upper())
                self.f._outbox(db, "discount_code_create", {
                    "code": code, "customer_id": cid, "usage_limit": 1, "kind": kind,
                    "percent": value if kind == "percent_off" else None, "amount_usd": value if kind == "fixed_amount" else None,
                    "min_subtotal": min_cart, "max_discount_usd": max_discount, "max_shipping_usd": max_shipping,
                    "starts": now, "ends": self.next_start(now),
                    "combines_with": {"order": False, "product": False, "shipping": False}}, key="create:" + code)
            st = "issued" if code else "waiting_for_order"
            cur = db.execute("INSERT INTO reward_claims(campaign_id,customer_id,tier_at_claim,status,code,item,cost,claimed_at,updated_at,"
                             "reserved,month,holder) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                             (campaign_id, cid, t["tier"], st, code, item, cost, now, now, cost, month, holder))
            db.execute("INSERT INTO reward_monthly(customer_id,month,claim_id) VALUES (?,?,?)", (cid, month, cur.lastrowid))
            db.execute("INSERT INTO reward_history(at,customer_id,claim_id,event,detail) VALUES (?,?,?,?,?)",
                       (now, cid, cur.lastrowid, "claimed", json.dumps({"title": title, "item": item})))
            if item:
                code = self._piece_code(db, item)
                if code:   # V8.3 Ritual Collection piece won in the box: recorded once (UNIQUE customer + piece)
                    import collection as _col
                    _col.Collection.record_box_win(None, db, cid, code, cur.lastrowid, now)
                if self._inv and self._inv_table(db) and self._inv._row(db, item):
                    self._inv.reserve(db, item, 1, "claim:%d" % cur.lastrowid, now)   # real local stock, same transaction
                else:
                    self.f._outbox(db, "gift_stock_reserve", {"sku": item, "claim_id": cur.lastrowid}, key="reserve:%d" % cur.lastrowid)
            self._check_sold_out(db, campaign_id)
            out = {"claim_id": cur.lastrowid, "kind": kind, "title": title, "status": st, "month": month,
                   "expires_at": self.next_start(now)}
            if code:
                out["code"] = code
            if item:
                out["ships_with_min_order"] = self._setting(db, "physical_min_order")
            if kind in ("mystery_gift",):
                out["revealed"] = next(it["name"] for it in json.loads(items) if it["sku"] == item)
            return out
        out = self.f._run(tx)
        if out in ("wrong_tier", "monthly_limit", "wrong_segment", "duplicate_person"):  # logged in its own transaction
            self.f.security_event("reward_abuse_blocked", "warning", "customer:" + cid, {"reason": out, "campaign": campaign_id})
            if out == "duplicate_person":
                raise F.Rejected("duplicate_person", "This month's reward has already been claimed for this phone number.")
            if out == "wrong_segment":
                raise F.Rejected("not_available", "This reward is not available for your account.")
            if out == "monthly_limit":
                raise F.Rejected("monthly_limit", "You have already chosen your reward for this month.")
            raise F.Rejected("not_available", "This reward is not available for your tier.")
        return out

    # ---------------------------------------------------------------- V8.2 helpers
    def _inv_table(self, db):
        return db.execute("SELECT 1 FROM sqlite_master WHERE name='reward_gifts'").fetchone() is not None

    def _gift_open(self, db, sku):
        """True if the SKU is not managed by the gift inventory, or the inventory can still promise one piece."""
        if not (self._inv and self._inv_table(db) and self._inv._row(db, sku)):
            return True
        g = self._inv._row(db, sku)
        return g["status"] == "active" and self._inv.promisable(db, sku, self.f._now(), g) >= 1

    @staticmethod
    def _piece_code(db, sku):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='collection_pieces'").fetchone():
            return None
        r = db.execute("SELECT code FROM collection_pieces WHERE gift_sku=?", (sku,)).fetchone()
        return r[0] if r else None

    def _owns_piece(self, db, cid, sku):
        code = self._piece_code(db, sku)
        if not code:
            return False
        r = db.execute("SELECT status FROM collection_owned WHERE customer_id=? AND code=?", (cid, code)).fetchone()
        return bool(r and r[0] not in ("declined", "withdrawn"))

    def _holder(self, db, cid):
        row = db.execute("SELECT phone_hash FROM phones WHERE customer_id=?", (cid,)).fetchone()
        return row[0] if row else None

    def _segment(self, db, cid, now):
        """Purchase-history segment (90 days, qualifying orders only): new_or_inactive / regular / high_value."""
        rows = db.execute("SELECT total, current_total, refunded, cancelled, financial_status, test FROM orders "
                          "WHERE customer_id=? AND paid_at IS NOT NULL AND paid_at>=?", (cid, now - 90 * F.DAY)).fetchall()
        n, spend = 0, 0.0
        for total, current, refunded, cancelled, fin, test in rows:
            if cancelled or test or fin in F.BAD_FINANCIAL or total is None:
                continue
            net = total - refunded if current is None else min(total - refunded, current)
            if net > 0:
                n, spend = n + 1, spend + net
        if spend >= self._setting(db, "high_value_90d") - 1e-9:
            return "high_value"
        if n >= int(self.cfg["regular_min_90d"]):
            return "regular"
        return "new_or_inactive"

    def segment(self, customer_id):
        db = self.f._connect()
        try:
            return self._segment(db, str(customer_id), self.f._now())
        finally:
            db.close()

    def campaign_update(self, campaign_id, actor, **fields):
        """Edit a DRAFT campaign (approved / active ones must be cancelled or paused and recreated)."""
        allowed = {"title", "value", "items", "stock", "budget", "unit_cost", "note", "max_discount_usd", "min_cart_usd",
                   "max_shipping_usd", "segment", "month"}
        if set(fields) - allowed:
            raise F.Rejected("bad_campaign", "Unknown fields.")
        if "segment" in fields and fields["segment"] not in SEGMENTS:
            raise F.Rejected("bad_campaign", "Unknown segment.")
        if "items" in fields and not isinstance(fields["items"], str):
            fields["items"] = json.dumps(fields["items"])

        def tx(db):
            row = db.execute("SELECT status FROM reward_campaigns WHERE id=?", (campaign_id,)).fetchone()
            if not row or row[0] != "draft":
                raise F.Rejected("bad_state", "Only drafts can be edited.")
            db.execute("UPDATE reward_campaigns SET %s WHERE id=?" % ",".join(k + "=?" for k in fields),  # nosec B608
                       list(fields.values()) + [campaign_id])
            self.f._log(db, "reward_campaign_edited", None, None, {"campaign": campaign_id, "actor": actor, "fields": sorted(fields)})
            return "draft"
        return self.f._run(tx)

    def campaign_pause(self, campaign_id, actor):
        """Stop new claims now. Rewards already claimed stay valid until their month ends (never deleted silently)."""
        def tx(db):
            n = db.execute("UPDATE reward_campaigns SET status='paused' WHERE id=? AND status IN ('approved','active')", (campaign_id,)).rowcount
            if n:
                self.f._log(db, "reward_campaign_paused", None, None, {"campaign": campaign_id, "actor": actor})
            return n
        return self.f._run(tx)

    def campaign_resume(self, campaign_id, actor):
        def tx(db):
            row = db.execute("SELECT status, month FROM reward_campaigns WHERE id=?", (campaign_id,)).fetchone()
            if not row or row[0] != "paused":
                raise F.Rejected("bad_state", "Only paused campaigns can be resumed.")
            new = "active" if row[1] == self.month() else "approved"
            db.execute("UPDATE reward_campaigns SET status=? WHERE id=?", (new, campaign_id))
            self.f._log(db, "reward_campaign_resumed", None, None, {"campaign": campaign_id, "actor": actor})
            return new
        return self.f._run(tx)

    def calendar(self, months=12):
        """Admin reward calendar: campaigns grouped by month (drafts included, clearly labelled)."""
        db = self.f._connect()
        try:
            rows = db.execute("SELECT id, month, tier, segment, kind, title, status, budget, stock FROM reward_campaigns "
                              "ORDER BY month, tier, id").fetchall()
        finally:
            db.close()
        out = {}
        for r in rows:
            out.setdefault(r[1], []).append(dict(zip(("id", "month", "tier", "segment", "kind", "title", "status", "budget", "stock"), r)))
        return dict(list(out.items())[:months])

    def reminders_due(self, days_before=None):
        """Queue ONE expiry reminder per unused reward when its month ends within `days_before` days. Queued only:
        the outbox sender is off in development, so nothing is emailed."""
        days = self.cfg["reminder_days"] if days_before is None else days_before

        def tx(db):
            now = self.f._now()
            month = self.month(now)
            ends = self.next_start(now)
            if ends - now > days * F.DAY:
                return 0
            n = 0
            for claim_id, cid, title in db.execute(
                    "SELECT c.id, c.customer_id, k.title FROM reward_claims c JOIN reward_campaigns k ON k.id=c.campaign_id "
                    "WHERE c.month=? AND c.status IN ('issued','waiting_for_order') AND c.reminded_at IS NULL", (month,)).fetchall():
                self.f._outbox(db, "email_reward_reminder", {"customer_id": cid, "claim_id": claim_id, "title": title, "expires_at": ends},
                               key="remind:%d:%s" % (claim_id, month))
                db.execute("UPDATE reward_claims SET reminded_at=? WHERE id=?", (now, claim_id))
                n += 1
            return n
        return self.f._run(tx)

    def history(self, customer_id):
        db = self.f._connect()
        try:
            return [dict(zip(("at", "event", "detail"), r)) for r in db.execute(
                "SELECT at, event, detail FROM reward_history WHERE customer_id=? ORDER BY id", (str(customer_id),))]
        finally:
            db.close()

    # ---------------------------------------------------------------- order hooks (called after Founders webhooks)
    def on_order_paid(self, order):
        """Physical rewards of THIS month waiting for an order are attached to a qualifying order (ship together).
        A reward code used on an order is marked used with its actual cost; a code used by someone else, twice,
        or after its month is blocked and logged. The same order delivered twice changes nothing."""
        oid = str(order["id"])
        cust = order.get("customer")
        cid = str(cust["id"]) if isinstance(cust, dict) and cust.get("id") else None
        total, current = F.Founders._amounts(order)
        product_total = current if current is not None else total

        def tx(db):
            now = self.f._now()
            month = self.month(now)
            row = db.execute("SELECT cancelled, financial_status, test FROM orders WHERE order_id=?", (oid,)).fetchone()
            if row and (row[0] or row[1] in F.BAD_FINANCIAL or row[2]):
                return {"attached": 0}
            for d in order.get("discount_codes", []):
                code = d.get("code")
                c = db.execute("SELECT c.id, c.customer_id, c.status, c.order_id, c.month, c.campaign_id, k.min_cart_usd, c.reserved "
                               "FROM reward_claims c JOIN reward_campaigns k ON k.id=c.campaign_id WHERE c.code=?", (code,)).fetchone()
                if not c:
                    continue
                claim_id, owner, status, used_on, cmonth, kid, min_cart, reserved = c
                if status == "used" and used_on == oid:
                    continue  # duplicate delivery of the same order
                if owner != cid or status != "issued" or cmonth != month:
                    self.f._sec(db, "reward_abuse_blocked", "warning", "order:" + oid, {"reason": "code_misuse"})
                    self.f._outbox(db, "order_flag_for_review", {"order_id": oid, "reason": "reward code used by another account, twice or after its month"},
                                   key="flag:%s:%s" % (oid, code))
                    continue
                actual = float(d.get("amount") or reserved or 0)
                db.execute("UPDATE reward_claims SET status='used', order_id=?, actual_cost=?, cost=?, updated_at=? WHERE id=?",
                           (oid, actual, actual, now, claim_id))
                db.execute("INSERT INTO reward_history(at,customer_id,claim_id,event) VALUES (?,?,?,?)", (now, cid, claim_id, "used"))
                if reserved is not None and actual > reserved + 0.005:
                    # Shopify basic codes cannot cap a percentage in dollars: the server records the overrun and alerts
                    self.f._sec(db, "reward_budget_overrun", "warning", "order:" + oid, {"claim": claim_id, "over": round(actual - reserved, 2)})
                if min_cart is not None and product_total < min_cart - 0.005:
                    self.f._outbox(db, "order_flag_for_review", {"order_id": oid, "reason": "reward code below its minimum cart"},
                                   key="flag-min:%s:%s" % (oid, code))
                self._check_sold_out(db, kid)
            n = 0
            if not cid:
                return {"attached": 0}
            minimum = self._setting(db, "physical_min_order")
            for claim_id, item, cmonth, kstatus in db.execute(
                    "SELECT c.id, c.item, k.month, k.status FROM reward_claims c JOIN reward_campaigns k ON k.id=c.campaign_id "
                    "WHERE c.customer_id=? AND c.status='waiting_for_order' ORDER BY c.id", (cid,)).fetchall():
                if cmonth < month:  # past month: never attached; closed now even if the rollover has not run yet
                    self._close_claim(db, claim_id, "month_ended")
                    continue
                if kstatus != "active" or minimum is None or product_total < minimum - 0.005:
                    continue
                if db.execute("UPDATE reward_claims SET status='attached', order_id=?, updated_at=? WHERE id=? AND status='waiting_for_order'",
                              (oid, now, claim_id)).rowcount != 1:
                    continue
                db.execute("INSERT INTO reward_history(at,customer_id,claim_id,event,detail) VALUES (?,?,?,?,?)",
                           (now, cid, claim_id, "attached_to_order", json.dumps({"order": oid})))
                self.f._outbox(db, "fulfilment_add_gift", {"order_id": oid, "sku": item, "claim_id": claim_id},
                               key="add-gift:%d:%s" % (claim_id, oid))
                if self._piece_code(db, item):
                    import collection as _col
                    _col.Collection.box_win_follow(db, claim_id, "attached", oid, now)
                n += 1
            return {"attached": n}
        return self.f._run(tx)

    def gift_shipped(self, claim_id, actor):
        """V8.3: a physical reward left the workshop inside its order's parcel. attached -> used, the real cost is
        recorded (inventory landed cost when known, otherwise the reserved estimate, flagged), local stock ships and a
        mystery-box collection piece becomes 'shipped'. Idempotent: a second call is refused, nothing ships twice."""
        def tx(db):
            now = self.f._now()
            r = db.execute("SELECT customer_id, status, item, cost FROM reward_claims WHERE id=?", (int(claim_id),)).fetchone()
            if not r or r[1] != "attached" or not r[2]:
                raise F.Rejected("bad_state", "Only a physical reward packed with an order can be marked shipped.")
            cid, _, item, reserved = r
            actual, source = reserved, "estimate"
            g = self._inv._row(db, item) if self._inv and self._inv_table(db) else None
            if g:
                lc = self._inv.landed_cost(g)
                if lc is not None and g.get("cost_verified"):
                    actual, source = lc, "verified"
                self._inv.ship(db, item, 1, "claim:%d" % int(claim_id), now, actor)
            if db.execute("UPDATE reward_claims SET status='used', actual_cost=?, cost=?, updated_at=? WHERE id=? AND status='attached'",
                          (actual, actual, now, int(claim_id))).rowcount != 1:
                raise F.Rejected("bad_state", "Already handled.")
            db.execute("INSERT INTO reward_history(at,customer_id,claim_id,event,detail) VALUES (?,?,?,?,?)",
                       (now, cid, int(claim_id), "shipped", json.dumps({"cost": actual, "cost_source": source, "actor": actor})))
            if self._piece_code(db, item):
                import collection as _col
                _col.Collection.box_win_follow(db, int(claim_id), "shipped", None, now, keep_order=True)
            return {"status": "used", "actual_cost": actual, "cost_source": source}
        return self.f._run(tx)

    def on_order_reduced(self, order_id):
        """Cancel: a physical reward packed with this order goes back to 'waiting_for_order' only while its month and
        campaign are still active; otherwise it closes (never resurrected). Codes already used stay used.
        Membership removed: every unused reward closes. Refund that drops the tier: unused higher-tier rewards close."""
        oid = str(order_id)

        def tx(db):
            now = self.f._now()
            month = self.month(now)
            row = db.execute("SELECT customer_id, cancelled FROM orders WHERE order_id=?", (oid,)).fetchone()
            if not row:
                return {}
            cid, cancelled = row
            back = closed = 0
            if cancelled:
                for claim_id, cmonth, kstatus in db.execute(
                        "SELECT c.id, k.month, k.status FROM reward_claims c JOIN reward_campaigns k ON k.id=c.campaign_id "
                        "WHERE c.order_id=? AND c.status='attached'", (oid,)).fetchall():
                    db.execute("UPDATE reward_claims SET status='waiting_for_order', order_id=NULL, updated_at=? WHERE id=? AND status='attached'",
                               (now, claim_id))
                    item = db.execute("SELECT item FROM reward_claims WHERE id=?", (claim_id,)).fetchone()[0]
                    if item and self._piece_code(db, item):
                        import collection as _col
                        _col.Collection.box_win_follow(db, claim_id, "reserved", None, now)
                    self.f._outbox(db, "fulfilment_remove_gift", {"order_id": oid, "claim_id": claim_id}, key="remove-gift:%d:%s" % (claim_id, oid))
                    if cmonth == month and kstatus == "active":
                        back += 1
                    else:
                        closed += self._close_claim(db, claim_id, "month_ended" if cmonth < month else "campaign_cancelled")
            if cid and not db.execute("SELECT 1 FROM members WHERE customer_id=?", (cid,)).fetchone():
                for (claim_id,) in db.execute("SELECT id FROM reward_claims WHERE customer_id=? AND status IN ('issued','waiting_for_order')",
                                              (cid,)).fetchall():
                    closed += self._close_claim(db, claim_id, "membership_removed")
            return {"cid": cid, "returned": back, "closed": closed}
        out = self.f._run(tx)
        if not out.get("cid"):
            return out
        now_tier = self.tier(out["cid"])["tier"]
        rank = {t: i for i, t in enumerate(TIERS)}

        def tx2(db):
            rev = 0
            for claim_id, tier in db.execute("SELECT id, tier_at_claim FROM reward_claims WHERE customer_id=? "
                                             "AND status IN ('issued','waiting_for_order')", (out["cid"],)).fetchall():
                if rank[tier] > rank[now_tier] and self._close_claim(db, claim_id, "tier_spend_refunded"):
                    self.f._sec(db, "reward_abuse_blocked", "info", "customer:" + out["cid"], {"reason": "tier_spend_refunded"})
                    rev += 1
            return rev
        out["reversed"] = self.f._run(tx2)
        return out

    # ---------------------------------------------------------------- admin
    def report(self, month=None):
        month = month or self.month()
        db = self.f._connect()
        try:
            rows = db.execute("SELECT k.id, k.tier, k.kind, k.title, k.status, k.stock, k.budget, "
                              "(SELECT COUNT(*) FROM reward_claims c WHERE c.campaign_id=k.id AND c.status NOT IN ('reversed','expired')), "
                              "(SELECT IFNULL(SUM(cost),0) FROM reward_claims c WHERE c.campaign_id=k.id), "
                              "(SELECT COUNT(*) FROM reward_claims c WHERE c.campaign_id=k.id AND c.status IN ('used','attached')), "
                              "(SELECT IFNULL(SUM(actual_cost),0) FROM reward_claims c WHERE c.campaign_id=k.id AND c.status='used'), "
                              "(SELECT COUNT(*) FROM reward_claims c WHERE c.campaign_id=k.id AND c.status IN ('reversed','expired')), "
                              "k.sold_out_at IS NOT NULL "
                              "FROM reward_campaigns k WHERE k.month=? ORDER BY k.tier, k.id", (month,)).fetchall()
        finally:
            db.close()
        keys = ("id", "tier", "kind", "title", "status", "stock", "budget", "claims", "cost", "redeemed", "actual_cost", "closed", "sold_out")
        out = [dict(zip(keys, r)) for r in rows]
        for r in out:
            r["cost"] = round(r["cost"], 2)
            r["budget_left"] = None if r["budget"] is None else round(r["budget"] - r["cost"], 2)
        return out


# Proposal only (audit P0-2): NOT implemented. If the owner wants it later, an unused reward could be exchanged
# once per month for the higher tier's reward after an upgrade; see V8_1_KARAR_TABLOSU.md, row "Tier upgrade".
UPGRADE_SWAP_PROPOSAL = {"status": "proposal_only", "implemented": False}


# 12-month plan, DRAFTS ONLY. The owner's examples (May 15%, Jun free product, Jul 5%, Aug free shipping, Sep 3D gift,
# Oct mystery gift) are kept in their months; the other months are placeholders. Costs, limits and stock are left empty
# on purpose so a draft cannot be approved until the owner fills them in.
PLAN_12 = [
    ("05", "percent_off", "May Ritual Reward", {"member": 10, "gold": 12, "elite": 15}),
    ("06", "free_product", "June Ritual Gift", None),
    ("07", "percent_off", "July Thank You", {"member": 5, "gold": 5, "elite": 5}),
    ("08", "free_shipping", "August Free Shipping", None),
    ("09", "physical_gift", "September 3D-Printed Atelier Gift", None),
    ("10", "mystery_gift", "October Mystery Gift", None),
    ("11", "percent_off", "November Reward (placeholder)", {"member": 5, "gold": 10, "elite": 15}),
    ("12", "physical_gift", "December Atelier Gift (placeholder)", None),
    ("01", "percent_off", "January Reward (placeholder)", {"member": 5, "gold": 10, "elite": 15}),
    ("02", "free_shipping", "February Free Shipping (placeholder)", None),
    ("03", "free_product", "March Ritual Gift (placeholder)", None),
    ("04", "mystery_gift", "April Mystery Gift (placeholder)", None),
]


def seed_plan(rewards, year_of_may, actor="system:plan"):
    """Creates the 12-month plan as drafts (May..Dec of year_of_may, Jan..Apr of the next year). Returns ids."""
    ids = []
    for mm, kind, title, pct in PLAN_12:
        year = year_of_may if int(mm) >= 5 else year_of_may + 1
        for tier in TIERS:
            items = None
            if kind in PHYSICAL:
                items = [{"sku": "TBD-%s-%s" % (mm, tier), "name": "To be decided by owner", "unit_cost": None, "stock": None}]
            ids.append(rewards.campaign_create("%d-%s" % (year, mm), tier, kind, title + " - " + tier.title(), actor,
                                               value=(pct or {}).get(tier), items=items,
                                               note="DRAFT from 12-month plan; owner approval, budget, limits, cost and stock required"))
    return ids
