"""Ritual Drops tests (V8.3 RD): server-side assignment before the reveal, one drop per member / person / month,
idempotent reveal on any device, reel never shows a higher level, stock and capacity, cost caps and margin guard,
refunds, expiry, shipping consent, owner gates. Local and simulated only. Run: python3 -m unittest -v test_drops"""
import json
import threading
import unittest

import drops as D
import founders as F
import inventory as INV
from test_v81 import OWNER_ACTOR
from test_v83 import V83

COST = {"G-B1": 2.4, "G-B2": 2.6, "G-P1": 4.4, "G-R1": 7.4, "G-G1": 13.4}     # unit cost; +0.6 packaging = landed
LEVEL_OF = {"G-B1": "keepsake", "G-B2": "keepsake", "G-P1": "vanity", "G-R1": "atelier", "G-G1": "signature"}


class DropsBase(V83):
    def setUp(self):
        super().setUp()
        self.d = D.Drops(self.f, self.r, self.inv)
        for sku, cost in COST.items():
            self.add_gift(sku, unit_cost=cost, name="Gift " + sku, on_hand=5, capacity_per_week=0, made_in_house=0)
        self.month = self.r.month()
        self.d.month_set(self.month, "staff:2", {"keepsake": ["G-B1", "G-B2"], "vanity": ["G-P1"], "atelier": ["G-R1"], "signature": ["G-G1"]})
        self.d.month_approve(self.month, OWNER_ACTOR)
        self.d.configure("staff:2", elite_step_up=False)
        self.d.go_live(OWNER_ACTOR, owner_confirmed=True)

    def member(self, cid, joining=120.0):
        self.full_member(cid, joining)
        return cid

    def spend(self, cid, amount):
        self.buy(cid, amount)
        return self.d.evaluate(cid)

    def ent(self, cid):
        return dict(zip(("status", "level", "gift_sku", "shipping", "reveal_count"), self.q(
            "SELECT status, level, gift_sku, shipping, reveal_count FROM drop_entitlements WHERE customer_id=?", (str(cid),))[0]))

    def count(self, cid=None):
        if cid is None:
            return self.q("SELECT COUNT(*) FROM drop_entitlements")[0][0]
        return self.q("SELECT COUNT(*) FROM drop_entitlements WHERE customer_id=?", (str(cid),))[0][0]

    def reserved(self, sku):
        return self.q("SELECT reserved FROM reward_gifts WHERE sku=?", (sku,))[0][0]


class Levels(unittest.TestCase):
    cfg = dict(D.DEFAULTS)

    def test_thresholds(self):
        lv = D.Drops.level_for
        self.assertIsNone(lv(99.99, "gold", self.cfg))
        self.assertEqual([lv(s, "gold", self.cfg) for s in (100, 200, 300, 400, 5000)], ["keepsake", "vanity", "atelier", "signature", "signature"])

    def test_tier_cap_and_elite_step(self):
        lv = D.Drops.level_for
        self.assertEqual(lv(450, "member", self.cfg), "atelier")                 # Member capped at Atelier (draft)
        self.assertEqual(lv(100, "elite", self.cfg), "vanity")                 # Elite one level up
        self.assertEqual(lv(400, "elite", self.cfg), "signature")
        self.assertIsNone(lv(50, "elite", self.cfg))                         # step-up needs Keepsake first

    def test_more_spend_never_lower_level(self):
        prev = -1
        for s in range(0, 600, 5):
            got = D.Drops.level_for(s, "gold", self.cfg)
            r = -1 if got is None else D.RANK[got]
            self.assertGreaterEqual(r, prev)
            prev = r

    def test_bad_config_refused(self):
        self.assertTrue(D._cfg_problems(dict(self.cfg, thresholds={"keepsake": 200, "vanity": 100, "atelier": 300, "signature": 400})))
        self.assertTrue(D._cfg_problems(dict(self.cfg, max_gift_ratio=0.9)))
        self.assertFalse(D._cfg_problems(self.cfg))


class Gates(DropsBase):
    def test_program_off_by_default(self):
        import os
        f2 = F.Founders(os.path.join(self.dir, "fresh.db"), clock=self.clock, config=self.config)
        self.assertEqual(D.Drops(f2).config()[0], "off")
        self.d.pause("staff:2")
        self.member(1)
        self.assertEqual(self.d.evaluate(1)["status"], "program_off")
        self.assertEqual(self.count(), 0)

    def test_go_live_needs_owner_and_confirmation(self):
        self.d.pause("staff:2")
        with self.assertRaises(F.Rejected):
            self.d.go_live("staff:2", owner_confirmed=True)
        with self.assertRaises(F.Rejected):
            self.d.go_live(OWNER_ACTOR)
        self.assertEqual(self.d.go_live(OWNER_ACTOR, owner_confirmed=True), "live")

    def test_config_change_while_live_pauses(self):
        self.assertEqual(self.d.configure("staff:2", max_gift_ratio=0.08), "paused")
        self.member(1)
        self.assertEqual(self.d.evaluate(1)["status"], "program_off")

    def test_month_approval_needs_verified_costs_and_caps(self):
        self.add_gift("G-BIG", unit_cost=9.0, on_hand=5)
        self.d.month_set(self.month, "staff:2", {"keepsake": ["G-BIG"], "vanity": ["G-P1"], "atelier": ["G-R1"], "signature": ["G-G1"]})
        with self.assertRaises(F.Rejected) as e:
            self.d.month_approve(self.month, OWNER_ACTOR)
        self.assertIn("over the level cap", str(e.exception.args))
        self.member(1)
        self.assertEqual(self.d.evaluate(1)["status"], "month_not_approved")   # editing a month sends it back to draft

    def test_unknown_gift_refused(self):
        with self.assertRaises(F.Rejected):
            self.d.month_set(self.month, "staff:2", {"keepsake": ["NOPE"]})

    def test_founders_gate(self):
        self.f.phone_verified(9, "+15555550109")
        self.f.order_paid({"id": 99, "customer": {"id": 9}, "line_items": [{"price": "50.00", "quantity": 1}], "financial_status": "paid"})
        self.assertIn(self.d.evaluate(9)["status"], ("not_member", "blocked"))
        self.assertEqual(self.count(9), 0)


class Assignment(DropsBase):
    def test_below_keepsake_no_drop(self):
        self.d.configure("staff:2", thresholds={"keepsake": 150, "vanity": 200, "atelier": 300, "signature": 400})
        self.d.go_live(OWNER_ACTOR, owner_confirmed=True)
        self.member(1)
        self.assertEqual(self.d.evaluate(1)["status"], "not_reached")
        self.assertEqual(self.count(1), 0)

    def test_assigned_before_reveal_and_reserved(self):
        self.member(1)
        out = self.d.evaluate(1)
        self.assertEqual((out["status"], out["level"]), ("assigned", "keepsake"))
        e = self.ent(1)
        self.assertEqual((e["gift_sku"], e["reveal_count"]), ("G-B1", 0))
        self.assertEqual(self.reserved("G-B1"), 1)

    def test_each_level(self):
        for cid, extra, level in ((1, 0, "keepsake"), (2, 90, "vanity"), (3, 190, "atelier"), (4, 290, "signature")):
            self.member(cid)
            out = self.spend(cid, extra) if extra else self.d.evaluate(cid)
            self.assertEqual(out["level"], level, cid)
            self.assertEqual(LEVEL_OF[self.ent(cid)["gift_sku"]], level)

    def test_evaluate_is_idempotent(self):
        self.member(1)
        for _ in range(5):
            self.d.evaluate(1)
        self.assertEqual(self.count(1), 1)
        self.assertEqual(self.reserved("G-B1"), 1)

    def test_upgrade_while_unrevealed(self):
        self.member(1)
        self.d.evaluate(1)
        self.spend(1, 100)
        e = self.ent(1)
        self.assertEqual((e["level"], e["gift_sku"]), ("vanity", "G-P1"))
        self.assertEqual((self.reserved("G-B1"), self.reserved("G-P1")), (0, 1))

    def test_no_upgrade_after_reveal(self):
        self.member(1)
        self.d.evaluate(1)
        self.d.reveal(1)
        self.spend(1, 300)
        self.assertEqual(self.ent(1)["gift_sku"], "G-B1")
        self.assertEqual(self.count(1), 1)

    def test_out_of_stock_steps_down_never_up(self):
        self.inv.record_stock("G-P1", -5, "staff:2", kind="adjust")
        self.member(1)
        out = self.spend(1, 100)
        self.assertEqual((out["earned_level"], out["level"]), ("vanity", "keepsake"))
        self.assertEqual(self.ent(1)["gift_sku"], "G-B1")

    def test_nothing_in_stock_keeps_right_pending(self):
        for sku in ("G-B1", "G-B2"):
            self.inv.record_stock(sku, -5, "staff:2", kind="adjust")
        self.member(1)
        self.assertEqual(self.d.evaluate(1)["status"], "pending_stock")
        with self.assertRaises(F.Rejected):
            self.d.reveal(1)
        self.inv.record_stock("G-B2", 2, "staff:2", kind="receive")
        self.d.retry_pending()
        self.assertEqual(self.ent(1)["gift_sku"], "G-B2")

    def test_stock_never_oversold(self):
        self.inv.record_stock("G-B1", -4, "staff:2", kind="adjust")      # 1 left of the first keepsake gift
        for cid in (1, 2, 3):
            self.member(cid)
            self.d.evaluate(cid)
        skus = [self.ent(c)["gift_sku"] for c in (1, 2, 3)]
        self.assertEqual(skus.count("G-B1"), 1)
        self.assertEqual(skus.count("G-B2"), 2)

    def test_margin_guard(self):
        self.d.configure("staff:2", max_gift_ratio=0.02)                   # 2% of 120 = 2.40 < 3.00 landed
        self.d.go_live(OWNER_ACTOR, owner_confirmed=True)
        self.member(1)
        self.assertEqual(self.d.evaluate(1)["status"], "pending_stock")

    def test_never_same_gift_twice(self):
        self.member(1)
        self.d.evaluate(1)
        self.d.reveal(1)
        self.next_month()
        m2 = self.r.month()
        self.d.month_set(m2, "staff:2", {"keepsake": ["G-B1", "G-B2"], "vanity": ["G-P1"], "atelier": ["G-R1"], "signature": ["G-G1"]})
        self.d.month_approve(m2, OWNER_ACTOR)
        self.spend(1, 110)
        self.assertEqual(self.q("SELECT gift_sku FROM drop_entitlements WHERE customer_id='1' AND month=?", (m2,))[0][0], "G-B2")

    def test_one_per_phone(self):
        """A phone moved to another account (phone_change) cannot collect a second drop in the same month."""
        self.member(1)
        self.d.evaluate(1)
        self.member(2)
        db = self.f._connect()
        h2 = db.execute("SELECT phone_hash FROM phones WHERE customer_id='2'").fetchone()[0]
        db.execute("UPDATE drop_entitlements SET holder=? WHERE customer_id='1'", (h2,))   # account 1 held that phone
        db.commit()
        db.close()
        self.assertEqual(self.d.evaluate(2)["status"], "duplicate_person")
        self.assertEqual(self.count(2), 0)

    def test_concurrent_evaluate_one_drop(self):
        self.member(1)
        errs = []

        def go():
            try:
                self.d.evaluate(1)
            except Exception as e:  # noqa: BLE001
                errs.append(e)
        ts = [threading.Thread(target=go) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(self.count(1), 1)
        self.assertEqual(self.reserved("G-B1"), 1)
        self.assertFalse([e for e in errs if not isinstance(e, F.Rejected)])


class Reveal(DropsBase):
    def setUp(self):
        super().setUp()
        self.member(1)
        self.spend(1, 190)                                                 # red

    def test_reveal_returns_assigned_gift(self):
        sku = self.ent(1)["gift_sku"]
        out = self.d.reveal(1)
        self.assertEqual(out["gift"]["sku"], sku)
        self.assertEqual(out["reel"][out["win_index"]]["sku"], sku)
        self.assertTrue(out["first_reveal"])

    def test_refresh_and_other_device_same_result(self):
        a = self.d.reveal(1)
        b = self.d.reveal(1)
        c = self.d.reveal("1")
        self.assertEqual(a["reel"], b["reel"])
        self.assertEqual(a["reel"], c["reel"])
        self.assertFalse(b["first_reveal"])
        self.assertEqual(self.count(1), 1)
        self.assertEqual(self.ent(1)["reveal_count"], 3)
        self.assertEqual(self.reserved(self.ent(1)["gift_sku"]), 1)

    def test_reel_never_shows_higher_level(self):
        out = self.d.reveal(1)
        self.assertTrue(all(D.RANK[c["level"]] <= D.RANK["atelier"] for c in out["reel"]))
        self.assertNotIn("G-G1", {c["sku"] for c in out["reel"]})
        self.assertEqual(len(out["reel"]), D.REEL_LEN)

    def test_keepsake_reel_only_keepsake(self):
        self.member(2)
        self.d.evaluate(2)
        out = self.d.reveal(2)
        self.assertEqual({c["level"] for c in out["reel"]}, {"keepsake"})

    def test_reveal_takes_no_gift_from_browser(self):
        import inspect
        self.assertEqual(list(inspect.signature(self.d.reveal).parameters), ["customer_id"])

    def test_panel_hides_unrevealed_gift(self):
        p = self.d.panel(1)
        self.assertTrue(p["can_open"])
        self.assertIsNone(p["current"]["gift"])
        self.assertEqual(p["next"]["level"], "signature")
        self.d.reveal(1)
        p = self.d.panel(1)
        self.assertFalse(p["can_open"])
        self.assertEqual(p["collection"], ["Gift G-R1"])
        self.assertIn("never pay", p["terms"])

    def test_no_drop_no_reveal(self):
        with self.assertRaises(F.Rejected):
            self.d.reveal(55)


class AfterReveal(DropsBase):
    def test_refund_before_reveal_withdraws_and_releases(self):
        self.member(1)
        o, _ = self.buy(1, 90)
        self.d.evaluate(1)
        self.assertEqual(self.ent(1)["level"], "vanity")
        self.f.refund_created({"order_id": o["id"], "refund_line_items": [{"subtotal": 90, "line_item": {"gift_card": False}}]})
        self.d.evaluate(1)
        e = self.ent(1)
        self.assertEqual((e["level"], e["gift_sku"]), ("keepsake", "G-B1"))
        self.assertEqual(self.reserved("G-P1"), 0)

    def test_refund_after_reveal_goes_to_review_not_silent_swap(self):
        self.member(1)
        o, _ = self.buy(1, 90)
        self.d.evaluate(1)
        self.d.reveal(1)
        self.f.refund_created({"order_id": o["id"], "refund_line_items": [{"subtotal": 90, "line_item": {"gift_card": False}}]})
        out = self.d.evaluate(1)
        self.assertTrue(out.get("review"))
        self.assertEqual(self.ent(1)["gift_sku"], "G-P1")
        self.assertTrue(self.q("SELECT 1 FROM security_events WHERE kind='drop_review_after_refund'"))

    def test_unopened_drop_expires_and_releases(self):
        self.member(1)
        self.d.evaluate(1)
        self.next_month()
        self.next_month()
        self.assertEqual(self.d.expire_due(), 1)
        self.assertEqual(self.ent(1)["status"], "expired")
        self.assertEqual(self.reserved("G-B1"), 0)

    def test_open_in_grace_month(self):
        self.member(1)
        self.d.evaluate(1)
        self.next_month()
        self.assertEqual(self.d.reveal(1)["gift"]["sku"], "G-B1")

    def test_shipping_never_separate_without_consent(self):
        self.member(1)
        self.d.evaluate(1)
        self.d.reveal(1)
        self.assertEqual(self.d.shipping_plan(1)["shipping"], "awaiting_next_order")
        eid = self.q("SELECT id FROM drop_entitlements")[0][0]
        with self.assertRaises(F.Rejected):
            self.d.mark_shipped(eid, "staff:2")
        self.assertEqual(self.d.shipping_plan(1, open_order_id=777, single_parcel_ok=True)["shipping"], "with_order")
        self.assertEqual(self.d.mark_shipped(eid, "staff:2"), "shipped")
        self.assertEqual(self.reserved("G-B1"), 0)

    def test_separate_parcel_needs_fee_acceptance(self):
        self.d.configure("staff:2", separate_shipping_fee=4.95)
        self.d.go_live(OWNER_ACTOR, owner_confirmed=True)
        self.member(1)
        self.d.evaluate(1)
        self.d.reveal(1)
        plan = self.d.shipping_plan(1)
        self.assertEqual(plan["options"]["separate"], 4.95)
        with self.assertRaises(F.Rejected):
            self.d.choose_shipping(1, "separate")
        self.assertEqual(self.d.choose_shipping(1, "separate", accepted_fee=4.95), "separate_accepted")

    def test_existing_monthly_rewards_untouched(self):
        self.member(1)
        self.d.evaluate(1)
        before = self.q("SELECT COUNT(*) FROM reward_claims")[0][0]
        self.d.reveal(1)
        self.assertEqual(self.q("SELECT COUNT(*) FROM reward_claims")[0][0], before)


class Themes(unittest.TestCase):
    def test_twelve_months(self):
        self.assertEqual(sorted(D.THEMES), ["%02d" % m for m in range(1, 13)])
        self.assertEqual(D.THEMES["01"][1], "New Beginnings")
        self.assertEqual(D.THEMES["02"][1], "Love Your Ritual")
        self.assertEqual(D.THEMES["03"][1], "Spring Renewal")
        self.assertEqual(D.THEMES["04"][1], "Fresh Glow")


if __name__ == "__main__":
    unittest.main()
