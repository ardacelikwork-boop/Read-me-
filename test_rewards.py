"""V8 Monthly Rewards tests. Run: python3 -m unittest -v test_rewards.py

V8.1 fixture changes only (assertions unchanged): the V8 rules these tests were written for are now stricter, so
the helpers (1) keep the V8 month math in UTC, (2) activate the member's card (P0-5), (3) give every campaign the
cost controls approval now requires (P0-4) and (4) set the owner's minimum order for physical rewards (P0-1)."""
import json
import os
import tempfile
import threading
import unittest

import founders as F
import rewards as R
from test_founders import Clock, phone
from test_founders_owner import OWNER, line, order, refund

OWNER_ACTOR = "staff:owner"


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()  # 2027-01-15
        self.path = os.path.join(tempfile.mkdtemp(), "r.db")
        self.f = F.Founders(self.path, clock=self.clock, config=OWNER)
        self.r = R.Rewards(self.f, config={"store_timezone": "UTC"})       # V8.1 fixture: V8 used UTC months
        self.r.set_setting("physical_min_order", 25, OWNER_ACTOR)           # V8.1 fixture: owner minimum for gifts
        self.month = R.month_of(self.clock())
        self.oid = 5000

    def member(self, cid, first=120.0):
        self.f.phone_verified(cid, phone(cid))
        r = self.f.order_paid(order(1000 + cid, cid, [line(first)]))
        # V8.1 fixture (P0-5): the card is printed, shipped and activated by this account before claiming
        serial = r["card"]["serial"]
        number = {j["serial"]: j["activation_number"] for j in self.f.print_jobs()}[serial]
        self.f.card_advance(serial, "packed")
        self.f.card_advance(serial, "shipped", carrier="USPS", tracking_number="T-%d" % cid)
        self.f.activation_start(cid, number, phone(cid))
        self.f.activation_confirm(cid, number, phone(cid), True)

    def buy(self, cid, amount, **kw):
        self.oid += 1
        o = order(self.oid, cid, [line(amount)], **kw)
        self.f.order_paid(o)
        return o, self.r.on_order_paid(o)

    def campaign(self, tier="member", kind="percent_off", approve=True, **kw):
        kw.setdefault("value", 10 if kind == "percent_off" else None)
        kw.setdefault("stock", 100)
        kw.setdefault("budget", 10000.0)                                    # V8.1 fixture (P0-4)
        kw.setdefault("max_discount_usd", 20.0 if kind == "percent_off" else None)
        kw.setdefault("max_shipping_usd", 12.0 if kind == "free_shipping" else None)
        kw.setdefault("min_cart_usd", 0.0 if kind in ("percent_off", "free_shipping") else None)
        if kind in R.PHYSICAL:
            kw.setdefault("items", [{"sku": "GIFT-A", "name": "Atelier Tray", "unit_cost": 3.2, "stock": 2}])
        cid = self.r.campaign_create(R.month_of(self.clock()), tier, kind, kw.pop("title", "%s %s" % (tier, kind)), "staff:2", **kw)
        if approve:
            self.r.campaign_approve(cid, OWNER_ACTOR)
            self.r.monthly_rollover()
        return cid

    def outbox(self, action):
        db = self.f._connect()
        rows = [json.loads(r[0]) for r in db.execute("SELECT payload FROM outbox WHERE action=? ORDER BY id", (action,))]
        db.close()
        return rows


class Tiers(Base):
    def test_tiers_from_30_day_spend(self):
        self.member(1, first=100.0)              # 100 in 30 days -> elite
        self.assertEqual(self.r.tier(1)["tier"], "elite")
        self.clock.t += 31 * F.DAY                # window passed -> member
        self.assertEqual(self.r.tier(1)["tier"], "member")
        self.buy(1, 50.0)
        t = self.r.tier(1)
        self.assertEqual((t["tier"], t["next_tier"], t["to_next"]), ("gold", "elite", 50.0))

    def test_refund_lowers_tier(self):
        self.member(1, first=100.0)
        self.clock.t += 31 * F.DAY
        o, _ = self.buy(1, 120.0)
        self.f.refund_created(refund(o["id"], 80.0))
        self.assertEqual(self.r.tier(1)["tier"], "member")  # 40 left
        self.assertEqual(self.f.stats()["members"], 1)       # later refunds never touch membership

    def test_thresholds_editable_and_validated(self):
        self.r.set_threshold("gold_min", 75, OWNER_ACTOR)
        self.member(1, first=100.0)
        self.clock.t += 31 * F.DAY
        self.buy(1, 60.0)
        self.assertEqual(self.r.tier(1)["tier"], "member")
        with self.assertRaises(F.Rejected):
            self.r.set_threshold("gold_min", 150, OWNER_ACTOR)  # above elite

    def test_non_member_not_eligible(self):
        self.f.phone_verified(9, phone(9))
        self.f.order_paid(order(99, 9, [line(60)]))
        self.campaign("gold")
        self.assertEqual(self.r.available(9)["rewards"], [])
        with self.assertRaises(F.Rejected):
            self.r.claim(9, 1)


class Campaigns(Base):
    def test_draft_is_never_activated(self):
        cid = self.campaign(approve=False)
        out = self.r.monthly_rollover()
        self.assertEqual((out["activated"], out["drafts_left_inactive"]), (0, 1))
        self.member(1)
        with self.assertRaises(F.Rejected):
            self.r.claim(1, cid)

    def test_approval_needs_cost_controls(self):
        cid = self.r.campaign_create(self.month, "elite", "percent_off", "No limit", "staff:2", value=10)
        with self.assertRaises(F.Rejected) as e:
            self.r.campaign_approve(cid, OWNER_ACTOR)
        self.assertEqual(e.exception.code, "cost_missing")
        gid = self.r.campaign_create(self.month, "elite", "physical_gift", "Gift", "staff:2", stock=10,
                                     items=[{"sku": "X", "name": "X", "unit_cost": None, "stock": None}])
        with self.assertRaises(F.Rejected):
            self.r.campaign_approve(gid, OWNER_ACTOR)

    def test_percent_cap(self):
        with self.assertRaises(F.Rejected):
            self.r.campaign_create(self.month, "elite", "percent_off", "Too much", "staff:2", value=60, stock=1)

    def test_twelve_month_plan_is_all_drafts(self):
        ids = R.seed_plan(self.r, 2027)
        self.assertEqual(len(ids), 36)
        db = self.f._connect()
        st = db.execute("SELECT DISTINCT status FROM reward_campaigns").fetchall()
        months = db.execute("SELECT COUNT(DISTINCT month) FROM reward_campaigns").fetchone()[0]
        db.close()
        self.assertEqual((st, months), ([("draft",)], 12))
        self.clock.t += 120 * F.DAY  # well into May 2027
        self.assertEqual(self.r.monthly_rollover()["activated"], 0)
        with self.assertRaises(F.Rejected):
            self.r.campaign_approve(ids[15], OWNER_ACTOR)  # physical with no cost -> cannot be approved

    def test_rollover_on_the_first_expires_unused_codes(self):
        self.member(1)
        cid = self.campaign("elite")
        code = self.r.claim(1, cid)["code"]
        self.clock.t = R.next_month_start(self.clock()) + 60
        out = self.r.monthly_rollover()
        self.assertEqual(out["ended"], 1)
        self.assertIn({"code": code}, self.outbox("discount_code_deactivate"))
        self.assertEqual(self.r.monthly_rollover()["ended"], 0)  # idempotent

    def test_countdown_to_next_reward(self):
        self.member(1)
        s = self.r.available(1)["next_reward_in_s"]
        self.assertEqual(self.clock() + s, R.next_month_start(self.clock()))


class Claims(Base):
    def test_claim_once_per_customer(self):
        self.member(1)
        cid = self.campaign("elite")
        c = self.r.claim(1, cid)
        self.assertTrue(c["code"].startswith("AR-"))
        with self.assertRaises(F.Rejected) as e:
            self.r.claim(1, cid)
        self.assertEqual(e.exception.code, "already_claimed")
        dc = self.outbox("discount_code_create")[-1]
        self.assertEqual((dc["usage_limit"], dc["customer_id"]), (1, "1"))

    def test_wrong_tier_blocked_and_logged(self):
        self.member(1, first=100)
        self.clock.t += 31 * F.DAY
        cid = self.campaign("elite")
        with self.assertRaises(F.Rejected):
            self.r.claim(1, cid)
        self.assertIn("reward_abuse_blocked", [x["kind"] for x in self.f.security_log()])

    def test_stock_limit_under_concurrency(self):
        for c in range(1, 11):
            self.member(c)
        cid = self.campaign("elite", stock=3)
        got = []

        def go(c):
            r = R.Rewards(F.Founders(self.path, clock=self.clock, config=OWNER))
            try:
                r.claim(c, cid)
                got.append(c)
            except F.Rejected:
                pass
        ts = [threading.Thread(target=go, args=(c,)) for c in range(1, 11)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(got), 3)

    def test_budget_limit(self):
        for c in range(1, 5):
            self.member(c)
        cid = self.campaign("elite", "physical_gift", stock=None, budget=7.0,
                            items=[{"sku": "G", "name": "Tray", "unit_cost": 3.0, "stock": 10}])
        self.r.claim(1, cid)
        self.r.claim(2, cid)
        with self.assertRaises(F.Rejected):
            self.r.claim(3, cid)

    def test_physical_reward_ships_with_next_order(self):
        self.member(1)
        cid = self.campaign("elite", "physical_gift")
        c = self.r.claim(1, cid)
        self.assertEqual(c["status"], "waiting_for_order")
        self.assertEqual(self.outbox("fulfilment_add_gift"), [])
        o, out = self.buy(1, 30.0)
        self.assertEqual(out["attached"], 1)
        self.assertEqual(self.outbox("fulfilment_add_gift")[0]["order_id"], str(o["id"]))

    def test_cancelled_order_returns_gift_to_waiting(self):
        self.member(1)
        cid = self.campaign("elite", "physical_gift")
        self.r.claim(1, cid)
        o, _ = self.buy(1, 30.0)
        self.f.order_cancelled({"id": o["id"]})
        self.assertEqual(self.r.on_order_reduced(o["id"])["returned"], 1)
        o2, out = self.buy(1, 30.0)
        self.assertEqual(out["attached"], 1)

    def test_mystery_gift_picks_in_stock_item(self):
        for c in range(1, 4):
            self.member(c)
        items = [{"sku": "M1", "name": "Mini Dish", "unit_cost": 2, "stock": 1}, {"sku": "M2", "name": "Charm", "unit_cost": 2, "stock": 1}]
        cid = self.campaign("elite", "mystery_gift", items=items, stock=10)
        names = {self.r.claim(1, cid)["revealed"], self.r.claim(2, cid)["revealed"]}
        self.assertEqual(names, {"Mini Dish", "Charm"})
        with self.assertRaises(F.Rejected):
            self.r.claim(3, cid)

    def test_code_used_once_and_misuse_flagged(self):
        self.member(1)
        self.member(2)
        cid = self.campaign("elite")
        code = self.r.claim(1, cid)["code"]
        self.buy(1, 40.0, discount_codes=[{"code": code}])
        self.buy(2, 40.0, discount_codes=[{"code": code}])
        self.assertEqual(len(self.outbox("order_flag_for_review")), 1)
        self.assertEqual([h["event"] for h in self.r.history(1)], ["claimed", "used"])

    def test_refund_that_drops_tier_reverses_unused_claim(self):
        self.member(1, first=100.0)
        self.clock.t += 31 * F.DAY
        o, _ = self.buy(1, 110.0)
        cid = self.campaign("elite")
        code = self.r.claim(1, cid)["code"]
        self.f.refund_created(refund(o["id"], 110.0))
        self.assertEqual(self.r.on_order_reduced(o["id"])["reversed"], 1)
        self.assertIn({"code": code}, self.outbox("discount_code_deactivate"))

    def test_report(self):
        self.member(1)
        cid = self.campaign("elite")
        self.r.claim(1, cid)
        rep = self.r.report()
        self.assertEqual((rep[0]["claims"], rep[0]["status"]), (1, "active"))


if __name__ == "__main__":
    unittest.main()
