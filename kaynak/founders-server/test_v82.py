"""V8.2 regression tests: Founders (encrypted print numbers, counter reconcile, phone change, no-equity notice),
Monthly Rewards (fixed amount, segments, multi-account, pause/resume, reminders, migration, inventory stock),
Reward Inventory, Milestone Rewards, gift policy, customer service, admin overview.
Run: python3 -m unittest -v test_v82.py   (all data is local and simulated; nothing is sent anywhere)"""
import json
import os
import sqlite3
import tempfile
import threading
import unittest

import admin as AD
import founders as F
import gift_policy as GP
import inventory as INV
import milestones as MS
import ops as O
import rewards as R
import support as S
from test_founders_owner import line, order, refund
from test_v81 import Base, OWNER_ACTOR, V81

WEEK = 7 * F.DAY


def gift_fields(sku="G-TRAY", **kw):
    d = dict(sku=sku, name="Atelier Tray (sample)", category="3d_accessory", gift_class="small", photo_url="https://example.test/tray.jpg",
             unit_cost=2.4, packaging_cost=0.6, shipping_cost=0.0, cost_verified=1, on_hand=5, min_stock=1, made_in_house=1,
             production_days=3, capacity_per_week=4, shopify_variant_id="gid-" + sku)
    d.update(kw)
    return d


class V82(Base):
    def setUp(self):
        super().setUp()
        self.inv = INV.Inventory(self.f)
        self.ms = MS.Milestones(self.f, self.inv)
        self.sup = S.Support(self.f)

    def add_gift(self, sku="G-TRAY", activate=True, ends_in=8 * WEEK, **kw):
        self.inv.gift_upsert("staff:2", ends_at=self.clock() + ends_in, **gift_fields(sku, **kw))
        if activate:
            self.inv.gift_activate(sku, OWNER_ACTOR)
        return sku

    def campaign(self, tier="elite", kind="percent_off", approve=True, month=None, **kw):
        return super().campaign(tier, kind, approve, month, **kw)   # a $120 joining order makes the member Elite

    def q(self, sql, args=()):
        db = self.f._connect()
        try:
            return db.execute(sql, args).fetchall()
        finally:
            db.close()


# ============================================================================ Founders
class FoundersV82(V82):
    def test_seal_roundtrip_and_tamper(self):
        t = F.seal(b"k" * 32, "0123456789012345")
        self.assertTrue(t.startswith("v1:"))
        self.assertEqual(F.unseal(b"k" * 32, t), "0123456789012345")
        bad = t[:-4] + ("AAAA" if t[-4:] != "AAAA" else "BBBB")
        with self.assertRaises(Exception):
            F.unseal(b"k" * 32, bad)
        with self.assertRaises(Exception):
            F.unseal(b"x" * 32, t)

    def test_unprinted_numbers_are_encrypted_at_rest(self):
        path = os.path.join(self.dir, "fresh.db")
        f2 = F.Founders(path, clock=self.clock, config=V81)
        b = f2.card_batch_generate(OWNER_ACTOR)               # generated and exported, printing not yet confirmed
        out = f2.print_export(b["batch_id"], OWNER_ACTOR, owner_approved=True)
        import csv as _csv
        import io as _io
        nums = [r["activation_number"].replace(" ", "") for r in _csv.DictReader(_io.StringIO(out["csv"]))]
        raw = b"".join(open(p, "rb").read() for p in (path, path + "-wal") if os.path.exists(p))
        self.assertTrue(nums)
        for n in nums[:20]:
            self.assertNotIn(n.encode(), raw)                 # only the sealed form is stored until print_confirm

    def test_production_stock_model_needs_print_key(self):
        with self.assertRaises(Exception):
            F.Founders(os.path.join(self.dir, "p.db"), clock=self.clock, config=V81, production=True,
                       pepper=b"p" * 32, print_key=None)

    def test_counter_reconcile_matches_records(self):
        self.join(1)
        out = self.f.counter_reconcile()
        self.assertEqual((out["claimed"], out["members"]), (1, 1))
        self.assertEqual(out["claimed"] + out["retired"] + out["remaining"], out["cap"])
        db = self.f._connect()
        db.execute("DELETE FROM outbox WHERE action='shop_metafields_set'")   # the public counter was lost
        db.close()
        out = self.f.counter_reconcile()
        self.assertIn("public_counter_out_of_date", out["problems"])
        self.assertEqual(self.f.counter_reconcile()["problems"], [])            # re-queued -> consistent again

    def test_phone_change_rules(self):
        serial = self.full_member(1)
        self.full_member(2)
        with self.assertRaises(F.Rejected):
            self.f.phone_change(1, "+14155550999", False, OWNER_ACTOR)          # new number not verified
        with self.assertRaises(F.Rejected) as e:
            self.f.phone_change(1, "+14155550002", True, OWNER_ACTOR)           # number of another member
        self.assertEqual(e.exception.code, "phone_in_use")
        self.f.phone_change(1, "+14155550999", True, OWNER_ACTOR, ticket="ARD-TEST01")
        self.assertIsNone(self.f.reward_gate("1"))                              # still a full member after the change
        self.clock.t += 30 * F.DAY
        with self.assertRaises(F.Rejected):
            self.f.phone_change(1, "+14155550998", True, OWNER_ACTOR)           # once per 365 days
        self.assertTrue(serial)

    def test_membership_notice_says_no_equity(self):
        t = F.MEMBERSHIP_NOTICE.lower()
        for w in ("shares", "equity", "partnership", "no cash value"):
            self.assertIn(w, t)


# ============================================================================ Monthly rewards V8.2
class RewardsV82(V82):
    def test_fixed_amount_needs_min_cart_and_reserves_value(self):
        k = self.r.campaign_create(self.r.month(), "elite", "fixed_amount", "Five off", "staff:2", value=5, budget=50)
        with self.assertRaises(F.Rejected):
            self.r.campaign_approve(k, OWNER_ACTOR)                              # no minimum cart
        self.r.campaign_update(k, "staff:2", min_cart_usd=40)
        self.r.campaign_approve(k, OWNER_ACTOR)
        self.r.monthly_rollover()
        self.full_member(1)
        out = self.r.claim(1, k)
        self.assertTrue(out["code"].startswith("AR-"))
        p = self.outbox("discount_code_create")[-1]
        self.assertEqual((p["amount_usd"], p["percent"], p["kind"]), (5, None, "fixed_amount"))
        self.assertEqual(self.claim_row(out["claim_id"])[1], 5.0)

    def test_budget_overrun_blocked_for_fixed_amount(self):
        k = self.campaign(kind="fixed_amount", value=10, budget=20, min_cart_usd=40)
        for c in (1, 2, 3):
            self.full_member(c)
        self.r.claim(1, k)
        self.r.claim(2, k)
        with self.assertRaises(F.Rejected):
            self.r.claim(3, k)                                                   # 3 x $10 > $20 budget

    def test_segments_by_purchase_history(self):
        self.full_member(1)                                    # one $120 order in 90 days -> regular
        self.assertEqual(self.r.segment(1), "regular")
        self.buy(1, 200.0)
        self.assertEqual(self.r.segment(1), "high_value")      # >= $250 in 90 days
        self.clock.t += 100 * F.DAY
        self.assertEqual(self.r.segment(1), "new_or_inactive")

    def test_low_cost_cap_for_new_or_inactive(self):
        k = self.r.campaign_create(self.r.month(), "member", "fixed_amount", "Big", "staff:2", value=15, budget=100,
                                   min_cart_usd=40, segment="new_or_inactive")
        with self.assertRaises(F.Rejected) as e:
            self.r.campaign_approve(k, OWNER_ACTOR)
        self.assertIn("at most", str(e.exception.args))
        k2 = self.r.campaign_create(self.r.month(), "member", "fixed_amount", "Small", "staff:2", value=4, budget=100,
                                    min_cart_usd=40, segment="new_or_inactive")
        self.r.campaign_approve(k2, OWNER_ACTOR)

    def test_segment_reward_hidden_and_refused_for_other_segment(self):
        k = self.campaign(kind="fixed_amount", value=8, min_cart_usd=40, segment="high_value", title="VIP")
        self.full_member(1)
        self.assertNotIn(k, [x["id"] for x in self.r.available(1)["rewards"]])
        with self.assertRaises(F.Rejected):
            self.r.claim(1, k)

    def test_same_person_two_accounts_blocked(self):
        k = self.campaign()
        k2 = self.campaign(title="second")
        self.full_member(1)
        self.full_member(2)
        c = self.r.claim(1, k)
        h2 = self.q("SELECT phone_hash FROM phones WHERE customer_id='2'")[0][0]
        db = self.f._connect()
        db.execute("UPDATE reward_claims SET holder=? WHERE id=?", (h2, c["claim_id"]))  # account 1 shares the person of account 2
        db.close()
        with self.assertRaises(F.Rejected) as e:
            self.r.claim(2, k2)
        self.assertEqual(e.exception.code, "duplicate_person")

    def test_pause_keeps_claimed_and_blocks_new(self):
        k = self.campaign()
        self.full_member(1)
        self.full_member(2)
        c = self.r.claim(1, k)
        self.assertEqual(self.r.campaign_pause(k, OWNER_ACTOR), 1)
        with self.assertRaises(F.Rejected):
            self.r.claim(2, k)
        self.assertEqual(self.claim_row(c["claim_id"])[0], "issued")             # nothing deleted silently
        self.assertEqual(self.r.campaign_resume(k, OWNER_ACTOR), "active")
        self.r.claim(2, k)

    def test_only_drafts_can_be_edited(self):
        k = self.campaign()
        with self.assertRaises(F.Rejected):
            self.r.campaign_update(k, "staff:2", budget=1)

    def test_expiry_reminder_queued_once(self):
        k = self.campaign()
        self.full_member(1)
        self.r.claim(1, k)
        self.assertEqual(self.r.reminders_due(), 0)                              # Jan 15: not yet
        self.clock.t = R.next_month_start(self.clock(), self.r.tz) - 2 * F.DAY
        self.assertEqual(self.r.reminders_due(), 1)
        self.assertEqual(self.r.reminders_due(), 0)
        self.assertEqual(len(self.outbox("email_reward_reminder")), 1)
        self.assertFalse(self.r.available(1)["carries_over"])

    def test_v81_database_migrates(self):
        path = os.path.join(self.dir, "old.db")
        f = F.Founders(path, clock=self.clock, config=V81)
        old = R.SCHEMA.replace("'fixed_amount',", "").replace(",\n                                    'accessory','collection_gift'", "") \
                      .replace("'paused',", "").replace("  segment TEXT NOT NULL DEFAULT 'all',  -- V8.2 all / new_or_inactive / regular / high_value\n", "") \
                      .replace("  holder TEXT,", "").replace("  reminded_at INTEGER,", "")
        self.assertNotIn("fixed_amount", old)
        db = f._connect()
        db.executescript(old)
        db.execute("INSERT INTO reward_campaigns(month,tier,kind,title,created_by) VALUES ('2027-01','member','percent_off','Old','x')")
        db.close()
        r = R.Rewards(f)
        k = r.campaign_create("2027-01", "gold", "collection_gift", "New kind", "staff:2", items=[{"sku": "S", "unit_cost": 1, "stock": 1}])
        db = f._connect()
        self.assertEqual(db.execute("SELECT title, segment FROM reward_campaigns WHERE id=1").fetchone(), ("Old", "all"))
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        db.close()
        self.assertTrue(k > 1)
        self.assertEqual(r.campaign_pause(1, OWNER_ACTOR), 0)                    # draft cannot be paused, status CHECK ok

    def test_inventory_gift_reserved_and_released(self):
        self.gift_setting(50)
        sku = self.add_gift(on_hand=2, made_in_house=0, capacity_per_week=0)
        k = self.campaign(kind="accessory", items=[{"sku": sku, "name": "Tray", "unit_cost": 3.0, "stock": 10}])
        self.full_member(1)
        c = self.r.claim(1, k)
        self.assertEqual(self.inv.gift(sku)["reserved"], 1)
        self.next_month()
        self.r.monthly_rollover()
        self.assertEqual(self.claim_row(c["claim_id"])[0], "expired")
        self.assertEqual(self.inv.gift(sku)["reserved"], 0)                      # stock released at month end

    def test_inventory_draft_gift_blocks_approval_and_sold_out_closes(self):
        self.gift_setting(50)
        sku = self.add_gift(activate=False, on_hand=1, made_in_house=0, capacity_per_week=0)
        k = self.campaign(kind="physical_gift", approve=False, items=[{"sku": sku, "name": "Tray", "unit_cost": 3.0, "stock": 10}])
        with self.assertRaises(F.Rejected):
            self.r.campaign_approve(k, OWNER_ACTOR)
        self.inv.gift_activate(sku, OWNER_ACTOR)
        self.r.campaign_approve(k, OWNER_ACTOR)
        self.r.monthly_rollover()
        self.full_member(1)
        self.full_member(2)
        self.r.claim(1, k)
        with self.assertRaises(F.Rejected):
            self.r.claim(2, k)                                                   # only 1 piece on hand: closed, not over-promised


# ============================================================================ Inventory
class InventoryV82(V82):
    def test_activation_needs_verified_cost_photo_dates(self):
        self.inv.gift_upsert("staff:2", **gift_fields(cost_verified=0, photo_url=None))
        with self.assertRaises(F.Rejected) as e:
            self.inv.gift_activate("G-TRAY", OWNER_ACTOR)
        msg = str(e.exception.args)
        for w in ("cost", "photo", "end date"):
            self.assertIn(w, msg)

    def test_cost_change_returns_to_draft(self):
        self.add_gift()
        self.assertEqual(self.inv.gift_upsert("staff:2", sku="G-TRAY", unit_cost=3.1)["status"], "draft")

    def test_3d_capacity_limits_promises(self):
        self.add_gift(on_hand=0, capacity_per_week=5, production_days=7, ends_in=4 * WEEK)
        self.assertEqual(self.inv.gift("G-TRAY")["promisable"], 15)             # (28 - 7) days = 3 weeks x 5
        db = self.f._connect()
        db.execute("BEGIN IMMEDIATE")
        INV.reserve(db, "G-TRAY", 15, "t", self.clock())
        with self.assertRaises(F.Rejected):
            INV.reserve(db, "G-TRAY", 1, "t", self.clock())
        db.execute("COMMIT")
        db.close()
        kinds = {a["alert"] for a in self.inv.alerts()}
        self.assertTrue({"closed_sold_out", "promised_from_production"} <= kinds)
        s = self.inv.suggestions(60)[0]
        self.assertEqual((s["action"], s["auto_order"], s["quantity"]), ("print", False, 16))

    def test_distribution_limit(self):
        self.add_gift(on_hand=50, distribution_limit=2)
        self.assertEqual(self.inv.gift("G-TRAY")["promisable"], 2)

    def test_concurrent_reservations_never_oversell(self):
        self.add_gift(on_hand=3, made_in_house=0, capacity_per_week=0)
        ok = []

        def worker(i):
            try:
                self.f._run(lambda db: INV.reserve(db, "G-TRAY", 1, "c%d" % i, self.clock()))
                ok.append(i)
            except F.Rejected:
                pass
        ts = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(ok), 3)
        self.assertEqual(self.inv.gift("G-TRAY")["reserved"], 3)

    def test_csv_template_roundtrip_and_formula_escape(self):
        self.add_gift(name="=HYPERLINK(1)")
        text = self.inv.export_csv()
        self.assertTrue(text.startswith(",".join(INV.TEMPLATE_COLUMNS)))
        self.assertIn("'=HYPERLINK", text)
        n = self.inv.import_csv("sku,name,category,unit_cost\nG-NEW,Mirror,premium_mirror,9.5\n", "staff:2")
        self.assertEqual((n, self.inv.gift("G-NEW")["status"]), (1, "draft"))

    def test_ship_needs_stock(self):
        self.add_gift(on_hand=0, capacity_per_week=2)
        self.f._run(lambda db: INV.reserve(db, "G-TRAY", 1, "x", self.clock()))
        with self.assertRaises(F.Rejected):
            self.f._run(lambda db: INV.ship(db, "G-TRAY", 1, "x", self.clock()))
        self.inv.record_stock("G-TRAY", 1, "staff:2")
        self.f._run(lambda db: INV.ship(db, "G-TRAY", 1, "x", self.clock()))
        self.assertEqual(self.inv.gift("G-TRAY")["distributed"], 1)


# ============================================================================ Milestones
class MilestonesV82(V82):
    def setUp(self):
        super().setUp()
        self.ms.seed_drafts()
        self.add_gift("G-250", on_hand=10)
        self.m250 = self.ms.define(250, "Limited 3D Collection Gift", OWNER_ACTOR, gift_sku="G-250")
        self.ms.activate(self.m250, OWNER_ACTOR)

    def pay(self, cid, amount, **kw):
        self.oid += 1
        o = order(self.oid, cid, [line(amount)], **kw)
        self.f.order_paid(o)
        return o, self.ms.on_order_paid(o)

    def awards(self, cid):
        return self.q("SELECT status, accepted, order_id FROM milestone_awards WHERE customer_id=?", (str(cid),))

    def test_activation_needs_active_verified_gift(self):
        mid = self.q("SELECT id FROM milestone_defs WHERE threshold=500")[0][0]
        with self.assertRaises(F.Rejected):
            self.ms.activate(mid, OWNER_ACTOR)

    def test_awarded_once_tax_shipping_excluded(self):
        self.full_member(1)                        # $120 products (+ $9 tax + $7 shipping not counted)
        self.assertEqual(self.ms.evaluate(1)["lifetime"], 120.0)
        self.pay(1, 129.0)
        self.assertEqual(self.awards(1), [])        # 249 < 250
        self.pay(1, 1.0)
        self.pay(1, 50.0)
        self.assertEqual(len(self.awards(1)), 1)
        self.assertEqual(len(self.outbox("email_milestone_earned")), 1)

    def test_non_member_gets_nothing(self):
        self.pay(9, 400.0)
        self.assertEqual(self.awards(9), [])

    def test_refund_revokes_unshipped_and_requalify_restores(self):
        self.full_member(1)
        o, _ = self.pay(1, 200.0)
        self.assertEqual(self.awards(1)[0][0], "earned")
        self.f.refund_created(refund(o["id"], 150.0))
        self.ms.on_order_reduced(o["id"])
        self.assertEqual(self.awards(1)[0][0], "revoked")
        self.pay(1, 200.0)
        self.assertEqual(self.awards(1), [("earned", 0, None)])                 # same award back, not a second one

    def test_cancelled_order_does_not_count(self):
        self.full_member(1)
        o, _ = self.pay(1, 200.0)
        self.f.order_cancelled({"id": o["id"]})
        self.ms.on_order_reduced(o["id"])
        self.assertEqual(self.awards(1)[0][0], "revoked")

    def test_attach_only_after_consent_and_cancel_returns(self):
        self.full_member(1)
        self.pay(1, 200.0)
        o, out = self.pay(1, 60.0)
        self.assertEqual(out["attached"], 0)                                     # not accepted yet: nothing added
        aid = self.q("SELECT id FROM milestone_awards")[0][0]
        with self.assertRaises(F.Rejected):
            self.ms.accept(2, aid)                                               # another account
        self.ms.accept(1, aid)
        o, out = self.pay(1, 60.0)
        self.assertEqual(out["attached"], 1)
        self.assertEqual(self.inv.gift("G-250")["reserved"], 1)
        self.assertEqual(self.outbox("fulfilment_add_gift")[-1]["shipping_charge"], 0)
        self.ms.on_order_paid(o)                                                 # duplicate webhook
        self.assertEqual(len(self.outbox("fulfilment_add_gift")), 1)
        self.f.order_cancelled({"id": o["id"]})
        self.ms.on_order_reduced(o["id"])
        self.assertEqual(self.awards(1)[0][0], "earned")
        self.assertEqual(self.inv.gift("G-250")["reserved"], 0)

    def test_shipped_never_revoked_or_given_twice(self):
        self.full_member(1)
        o, _ = self.pay(1, 200.0)
        aid = self.q("SELECT id FROM milestone_awards")[0][0]
        self.ms.accept(1, aid)
        o2, _ = self.pay(1, 60.0)
        self.ms.mark_shipped(aid, "staff:2")
        self.f.refund_created(refund(o["id"], 200.0))
        self.ms.on_order_reduced(o["id"])
        self.assertEqual(self.awards(1)[0][0], "shipped")
        self.pay(1, 300.0)
        self.assertEqual(len(self.awards(1)), 1)
        self.assertEqual(self.inv.gift("G-250")["distributed"], 1)

    def test_concurrent_orders_award_once(self):
        self.full_member(1)
        orders = []
        for i in range(8):
            self.oid += 1
            orders.append(order(self.oid, 1, [line(200.0)]))
        for o in orders:
            self.f.order_paid(o)
        ts = [threading.Thread(target=self.ms.on_order_paid, args=(o,)) for o in orders]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(self.awards(1)), 1)

    def test_progress_for_panel(self):
        self.full_member(1)
        p = self.ms.progress(1)
        self.assertEqual((p["next_threshold"], p["remaining"], p["resets"]), (250.0, 130.0, False))
        self.assertAlmostEqual(p["progress"], 0.48)
        self.assertEqual(len(p["milestones"]), 5)

    def test_surprise_owner_only(self):
        self.full_member(1)
        with self.assertRaises(F.Rejected):
            self.ms.surprise_create(1, "G-250", "staff:2", role="fulfilment")
        sid = self.ms.surprise_create(1, "G-250", OWNER_ACTOR, role="owner", note="thank you")
        self.ms.accept(1, sid, kind="surprise")
        _, out = self.pay(1, 30.0)
        self.assertEqual(out["attached"], 1)
        self.assertEqual(self.ms.undelivered()[0]["kind"], "surprise")


# ============================================================================ Gift policy
class GiftPolicyV82(V82):
    def setUp(self):
        super().setUp()
        self.ms.seed_drafts()
        self.add_gift("G-PREM", gift_class="premium", on_hand=4)
        mid = self.ms.define(250, "Gift", OWNER_ACTOR, gift_sku="G-PREM")
        self.ms.activate(mid, OWNER_ACTOR)
        self.gp = GP.GiftPolicy(self.f, self.inv, self.ms, self.r)
        self.full_member(1)
        self.oid += 1
        o = order(self.oid, 1, [line(200.0)])
        self.f.order_paid(o)
        self.ms.on_order_paid(o)

    def test_offer_needs_consent_and_class_minimum(self):
        off = self.gp.offers(1, 60.0)[0]
        self.assertEqual((off["min_order"], off["qualifies"], off["missing"], off["needs_consent"], off["shipping_charge"]),
                         (75.0, False, 15.0, True, 0.0))
        self.assertTrue(self.gp.offers(1, 80.0)[0]["qualifies"])
        self.assertEqual(GP.GiftPolicy.policy()["class_min_order"], {"small": 50.0, "premium": 75.0, "full_size": 100.0})

    def test_gift_line_without_entitlement_flagged(self):
        good = order(9001, 1, [line(90.0), {"price": "0.00", "quantity": 1, "variant_id": "gid-G-PREM"}])
        self.assertEqual(len(self.gp.verify_gift_lines(good)["ok"]), 1)
        twice = order(9002, 1, [line(90.0), {"price": "0.00", "quantity": 2, "variant_id": "gid-G-PREM"}])
        self.assertEqual(len(self.gp.verify_gift_lines(twice)["flagged"]), 1)
        other = order(9003, 2, [line(90.0), {"price": "0.00", "quantity": 1, "variant_id": "gid-G-PREM"}])
        self.assertEqual(self.gp.verify_gift_lines(other)["flagged"][0]["reason"], "not_entitled")
        low = order(9004, 1, [line(40.0), {"price": "0.00", "quantity": 1, "variant_id": "gid-G-PREM"}])
        self.assertEqual(self.gp.verify_gift_lines(low)["flagged"][0]["reason"], "below_min_order")

    def test_single_parcel_no_auto_split(self):
        st = O.LocationStock()
        st.add("A5848", "ARDORA-LOCAL-1", 1, 0, 5)
        st.add("CARD", "ARDORA-LOCAL-1", 1, 0, 5, kind="card")
        st.add("G-PREM", "ARDORA-LOCAL-1", 0, 0, 7, kind="gift")
        plan = O.route_single_parcel("o1", [("A5848", 1, 24.0)], [("gift", "G-PREM"), ("card", "CARD")], st)
        self.assertEqual((plan["decision"], plan["auto_split"], plan["model_final"]), ("hold_or_customer_choice", False, False))
        self.assertEqual(st.available("A5848", "ARDORA-LOCAL-1"), 1)            # nothing half-reserved


# ============================================================================ Support
class SupportV82(V82):
    def setUp(self):
        super().setUp()
        self.join(1)          # order 1001 belongs to customer 1

    def test_ticket_number_dedupe_and_redaction(self):
        t = self.sup.open_ticket(1, "missing_gift", "Gift missing, card 0123 4567 8901 2345, me@mail.test", order_id=1001)
        self.assertRegex(t["number"], r"^ARD-[A-Z2-9]{6}$")
        again = self.sup.open_ticket(1, "missing_gift", "still missing", order_id=1001)
        self.assertEqual((again["number"], again["new"]), (t["number"], False))
        body = self.sup.ticket(1, t["number"])["messages"][0]["body"]
        self.assertNotIn("8901", body)
        self.assertNotIn("mail.test", body)
        self.assertEqual(len(self.outbox("email_support")), 1)

    def test_other_customers_order_refused_and_isolated(self):
        with self.assertRaises(F.Rejected):
            self.sup.open_ticket(2, "where_is_order", "where is it", order_id=1001)
        t = self.sup.open_ticket(1, "other", "hello there")
        with self.assertRaises(F.Rejected):
            self.sup.ticket(2, t["number"])
        self.assertEqual(self.sup.my_tickets(2), [])

    def test_human_request_and_escalation_once(self):
        t = self.sup.open_ticket(1, "damaged_item", "jar arrived broken", order_id=1001)
        self.sup.request_human(1, t["number"])
        self.assertEqual(self.sup.queue()[0]["human_requested"], 1)
        self.clock.t += 5 * 3600
        self.assertEqual(self.sup.escalate_overdue(), 1)
        self.assertEqual(self.sup.escalate_overdue(), 0)
        self.assertEqual(self.sup.stats()["escalated"], 1)
        self.assertEqual(self.outbox("owner_alert")[-1]["kind"], "support_escalated")

    def test_answered_in_time_not_escalated(self):
        t = self.sup.open_ticket(1, "where_is_order", "status please", order_id=1001)
        self.sup.staff_reply(t["number"], "ayse", "It ships tomorrow.")
        self.clock.t += 48 * 3600
        self.assertEqual(self.sup.escalate_overdue(), 0)

    def test_order_email_queued_once(self):
        S.queue_order_email(self.f, "order_shipped", 1, 1001)
        S.queue_order_email(self.f, "order_shipped", 1, 1001)
        self.assertEqual(len(self.outbox("email_order")), 1)


# ============================================================================ Admin overview
class AdminV82(V82):
    def test_margin_unknown_without_verified_inputs(self):
        self.full_member(1)
        self.buy(1, 80.0)
        o = AD.overview(self.f, self.r)
        self.assertEqual(o["customers"]["buyers"], 1)
        self.assertEqual(o["customers"]["repeat_rate"], 1.0)
        self.assertIsNone(o["profitability"]["contribution_margin"])
        self.assertEqual(o["profitability"]["alerts"][0]["alert"], "margin_unknown")
        self.assertEqual(o["tiers"]["elite"], 1)

    def test_low_margin_alert_with_inputs(self):
        self.full_member(1)
        o = AD.overview(self.f, self.r, costs={"cogs_ratio": 0.8, "payment_fee_pct": 2.9, "payment_fee_fixed": 0.3})
        self.assertIsNotNone(o["profitability"]["margin_pct"])
        self.assertIn("low_margin", [a["alert"] for a in o["profitability"]["alerts"]])

    def test_uncertain_drafts_counted(self):
        R.seed_plan(self.r, 2027)
        self.assertEqual(AD.overview(self.f, self.r)["rewards"]["uncertain_drafts"], 36)


if __name__ == "__main__":
    unittest.main()


# ============================================================================ App proxy routes (V8.2)
class ProxyV82(V82):
    def test_support_and_panel_routes_use_signed_customer(self):
        import adapters as AP
        secret = b"s" * 32
        ms = self.ms
        px = AP.LocalAppProxy(self.f, self.r, AP.FakeSms(), secret, support=self.sup, milestones=ms,
                              gifts=GP.GiftPolicy(self.f, self.inv, ms, self.r))
        self.join(1)
        qs = AP.sign_app_proxy({"logged_in_customer_id": "1", "shop": "dev.myshopify.com", "timestamp": str(self.clock())}, secret)
        st, out = px.handle("/apps/founders/support", qs, json.dumps({"kind": "where_is_order", "order": "#1001", "message": "where is it", "customer_id": "2"}))
        self.assertEqual(st, 200)
        self.assertEqual(self.sup.my_tickets(1)[0]["number"], out["number"])      # body's customer_id ignored
        qs2 = AP.sign_app_proxy({"logged_in_customer_id": "1", "number": out["number"], "timestamp": str(self.clock())}, secret)
        self.assertEqual(px.handle("/apps/founders/support/ticket", qs2)[1]["status"], "open")
        st, panel = px.handle("/apps/founders/panel", qs)
        self.assertEqual((st, panel["milestones"]["lifetime_spend"]), (200, 120.0))
        bad = qs.replace("logged_in_customer_id=1", "logged_in_customer_id=2")
        self.assertEqual(px.handle("/apps/founders/panel", bad)[0], 401)
