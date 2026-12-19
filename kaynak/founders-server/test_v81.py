"""V8.1 regression tests for the ChatGPT V8 independent audit (P0-1 .. P0-6, P1-1, outbox worker, migrations).
Each test named test_repro_* is the audit's reproduction: it FAILS on the V8 code and passes on V8.1
(see repro_v8_findings.py for the side-by-side run). Run: python3 -m unittest -v test_v81.py"""
import csv
import io
import json
import os
import pathlib
import re
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

import adapters as A
import founders as F
import ops as O
import outbox as OB
import rewards as R
from test_founders import Clock, phone
from test_founders_owner import OWNER, line, order, refund

OWNER_ACTOR = "staff:owner"
V81 = dict(OWNER, card_model="stock")          # the V8.1 rule set (pre-printed card stock)
LA = ZoneInfo("America/Los_Angeles")
HERE = pathlib.Path(__file__).resolve().parent


class Base(unittest.TestCase):
    config = V81
    rewards_config = None

    def setUp(self):
        self.clock = Clock()  # 2027-01-15 08:00 UTC = 2027-01-15 00:00 in Los Angeles
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "v81.db")
        self.f = F.Founders(self.path, clock=self.clock, config=self.config)
        self.r = R.Rewards(self.f, config=self.rewards_config)
        self.oid = 7000
        self.numbers = {}
        if self.config.get("card_model") == "stock":
            self.print_stock()

    # ---- card stock
    def print_stock(self):
        b = self.f.card_batch_generate(OWNER_ACTOR)
        out = self.f.print_export(b["batch_id"], OWNER_ACTOR, owner_approved=True)
        for row in csv.DictReader(io.StringIO(out["csv"])):
            self.numbers[row["serial"]] = row["activation_number"].replace(" ", "")
        self.f.print_confirm(b["batch_id"], OWNER_ACTOR)
        return b

    def join(self, cid, amount=120.0):
        self.f.phone_verified(cid, phone(cid))
        return self.f.order_paid(order(1000 + cid, cid, [line(amount)]))

    def ship(self, serial, n=1):
        self.f.card_advance(serial, "packed")
        self.f.card_advance(serial, "shipped", carrier="USPS", tracking_number="TEST-%d" % n)

    def activate(self, cid, number):
        self.f.activation_start(cid, number, phone(cid))
        return self.f.activation_confirm(cid, number, phone(cid), True)

    def full_member(self, cid, amount=120.0):
        r = self.join(cid, amount)
        serial = r["card"]["serial"]
        self.ship(serial, cid)
        self.activate(cid, self.numbers[serial])
        return serial

    # ---- rewards
    def buy(self, cid, amount, **kw):
        self.oid += 1
        o = order(self.oid, cid, [line(amount)], **kw)
        self.f.order_paid(o)
        return o, self.r.on_order_paid(o)

    def campaign(self, tier="member", kind="percent_off", approve=True, month=None, **kw):
        kw.setdefault("value", 10 if kind == "percent_off" else None)
        kw.setdefault("budget", 1000.0)
        if kind == "percent_off":
            kw.setdefault("max_discount_usd", 20.0)
            kw.setdefault("min_cart_usd", 40.0)
        if kind == "free_shipping":
            kw.setdefault("max_shipping_usd", 12.0)
            kw.setdefault("min_cart_usd", 40.0)
        if kind in R.PHYSICAL:
            kw.setdefault("items", [{"sku": "GIFT-TRAY", "name": "Atelier Tray", "unit_cost": 3.2, "stock": 5}])
        cid = self.r.campaign_create(month or self.r.month(), tier, kind, kw.pop("title", "%s %s" % (tier, kind)), "staff:2", **kw)
        if approve:
            self.r.campaign_approve(cid, OWNER_ACTOR)
            self.r.monthly_rollover()
        return cid

    def gift_setting(self, minimum=25):
        self.r.set_setting("physical_min_order", minimum, OWNER_ACTOR)

    def next_month(self):
        self.clock.t = R.next_month_start(self.clock(), "America/Los_Angeles") + 60

    def outbox(self, action):
        db = self.f._connect()
        rows = [json.loads(r[0]) for r in db.execute("SELECT payload FROM outbox WHERE action=? ORDER BY id", (action,))]
        db.close()
        return rows

    def claim_row(self, claim_id):
        db = self.f._connect()
        row = db.execute("SELECT status, cost, closed_reason, order_id FROM reward_claims WHERE id=?", (claim_id,)).fetchone()
        db.close()
        return row

    def raw_db(self):
        return b"".join(pathlib.Path(p).read_bytes() for p in (self.path, self.path + "-wal") if os.path.exists(p))


# ============================================================================================ P0-1
class P01MonthEnd(Base):
    def test_repro_past_month_gift_not_attached_to_new_order(self):
        """Audit: a physical reward of last month stayed waiting and was attached to a $1 order in the new month."""
        self.gift_setting(0)
        self.full_member(1)
        claim = self.r.claim(1, self.campaign("elite", "physical_gift"))
        self.next_month()                                   # rollover has NOT run yet
        _, out = self.buy(1, 1.0)
        self.assertEqual(out["attached"], 0)
        self.assertEqual(self.claim_row(claim["claim_id"])[:3], ("expired", 0.0, "month_ended"))
        self.assertEqual(self.outbox("gift_stock_release"), [{"sku": "GIFT-TRAY", "claim_id": claim["claim_id"]}])

    def test_rollover_expires_waiting_gift_and_releases_budget(self):
        self.gift_setting()
        self.full_member(1)
        kid = self.campaign("elite", "physical_gift", budget=10.0)
        jan = self.r.month()
        self.r.claim(1, kid)
        self.assertEqual(self.r.report(jan)[0]["cost"], 3.2)
        self.next_month()
        out = self.r.monthly_rollover()
        self.assertEqual((out["ended"], out["expired_claims"]), (1, 1))
        rep = self.r.report(jan)[0]
        self.assertEqual((rep["cost"], rep["claims"], rep["closed"]), (0.0, 0, 1))
        self.assertEqual(self.r.monthly_rollover()["expired_claims"], 0)   # idempotent
        self.assertEqual(len(self.outbox("gift_stock_release")), 1)

    def test_gift_already_packed_with_an_order_survives_month_end(self):
        self.gift_setting()
        self.full_member(1)
        c = self.r.claim(1, self.campaign("elite", "physical_gift"))
        self.buy(1, 30.0)
        self.next_month()
        self.r.monthly_rollover()
        self.assertEqual(self.claim_row(c["claim_id"])[0], "attached")

    def test_used_code_untouched_by_month_end(self):
        self.full_member(1)
        c = self.r.claim(1, self.campaign("elite"))
        self.buy(1, 60.0, discount_codes=[{"code": c["code"], "amount": "6.00"}])
        self.next_month()
        self.r.monthly_rollover()
        self.assertEqual(self.claim_row(c["claim_id"])[:2], ("used", 6.0))
        self.assertEqual(self.outbox("discount_code_deactivate"), [])

    def test_repro_cancel_after_month_end_does_not_resurrect(self):
        self.gift_setting()
        self.full_member(1)
        c = self.r.claim(1, self.campaign("elite", "physical_gift"))
        o, _ = self.buy(1, 30.0)
        self.next_month()
        self.f.order_cancelled({"id": o["id"]})
        out = self.r.on_order_reduced(o["id"])
        self.assertEqual((out["returned"], out["closed"]), (0, 1))
        self.assertEqual(self.claim_row(c["claim_id"])[0], "expired")
        self.assertEqual(self.buy(1, 50.0)[1]["attached"], 0)

    def test_cancel_inside_the_month_returns_gift_to_waiting(self):
        self.gift_setting()
        self.full_member(1)
        self.r.claim(1, self.campaign("elite", "physical_gift"))
        o, _ = self.buy(1, 30.0)
        self.f.order_cancelled({"id": o["id"]})
        self.assertEqual(self.r.on_order_reduced(o["id"])["returned"], 1)
        self.assertEqual(self.buy(1, 30.0)[1]["attached"], 1)

    def test_physical_minimum_is_required_and_applied(self):
        self.full_member(1)
        kid = self.campaign("elite", "physical_gift", approve=False)
        with self.assertRaises(F.Rejected) as e:
            self.r.campaign_approve(kid, OWNER_ACTOR)
        self.assertIn("physical_min_order", str(e.exception))
        self.gift_setting(50)
        self.r.campaign_approve(kid, OWNER_ACTOR)
        self.r.monthly_rollover()
        self.r.claim(1, kid)
        self.assertEqual(self.buy(1, 30.0)[1]["attached"], 0)   # below the owner's minimum: keeps waiting
        self.assertEqual(self.buy(1, 60.0)[1]["attached"], 1)

    def test_month_boundary_is_store_time(self):
        feb1_utc_3am = int(datetime(2027, 2, 1, 3, 0, tzinfo=ZoneInfo("UTC")).timestamp())
        self.assertEqual(R.month_of(feb1_utc_3am, "America/Los_Angeles"), "2027-01")   # still Jan 31 in LA
        self.assertEqual(R.month_of(feb1_utc_3am), "2027-02")                          # V8 (UTC) said February
        self.assertEqual(R.next_month_start(self.clock(), "America/Los_Angeles"),
                         int(datetime(2027, 2, 1, tzinfo=LA).timestamp()))
        mar = int(datetime(2027, 3, 20, tzinfo=LA).timestamp())                         # across the DST change
        self.assertEqual(datetime.fromtimestamp(R.next_month_start(mar, "America/Los_Angeles"), LA).strftime("%Y-%m-%d %H:%M"),
                         "2027-04-01 00:00")
        self.assertEqual(self.r.monthly_rollover()["timezone"], "America/Los_Angeles")

    def test_codes_end_at_store_month_end(self):
        self.full_member(1)
        self.r.claim(1, self.campaign("elite"))
        self.assertEqual(self.outbox("discount_code_create")[-1]["ends"], int(datetime(2027, 2, 1, tzinfo=LA).timestamp()))


# ============================================================================================ P0-2
class P02OnePerMonth(Base):
    def test_repro_tier_upgrades_do_not_unlock_more_rewards(self):
        """Audit: Member reward, then Gold after a purchase, then Elite: three rewards in one month."""
        self.full_member(1)
        self.clock.t = int(datetime(2027, 3, 1, 1, tzinfo=LA).timestamp())   # first order out of the 30-day window
        kids = {t: self.campaign(t, title="March " + t) for t in R.TIERS}
        self.assertEqual(self.r.tier(1)["tier"], "member")
        self.r.claim(1, kids["member"])
        self.buy(1, 60.0)
        self.assertEqual(self.r.tier(1)["tier"], "gold")
        with self.assertRaises(F.Rejected) as e:
            self.r.claim(1, kids["gold"])
        self.assertEqual(e.exception.code, "monthly_limit")
        self.buy(1, 60.0)
        self.assertEqual(self.r.tier(1)["tier"], "elite")
        with self.assertRaises(F.Rejected):
            self.r.claim(1, kids["elite"])
        self.assertEqual(self.r.available(1)["blocked"], "claimed_this_month")
        self.assertIn("monthly_limit", json.dumps(self.f.security_log()))

    def test_parallel_claims_one_wins(self):
        self.full_member(1)
        kids = [self.campaign("elite", title="E%d" % i) for i in range(4)]
        got, errors = [], []

        def go(kid):
            r = R.Rewards(F.Founders(self.path, clock=self.clock, config=V81))
            try:
                got.append(r.claim(1, kid)["claim_id"])
            except F.Rejected as e:
                errors.append(e.code)
        ts = [threading.Thread(target=go, args=(kids[i % 4],)) for i in range(12)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(got), 1)
        self.assertTrue(set(errors) <= {"monthly_limit", "already_claimed"})

    def test_refund_does_not_reopen_the_month(self):
        self.full_member(1)
        self.clock.t += 31 * F.DAY
        o, _ = self.buy(1, 110.0)
        kid = self.campaign("elite")
        self.r.claim(1, kid)
        self.f.refund_created(refund(o["id"], 110.0))
        self.assertEqual(self.r.on_order_reduced(o["id"])["reversed"], 1)
        with self.assertRaises(F.Rejected) as e:
            self.r.claim(1, self.campaign("member", title="second"))   # now Member tier, month already used
        self.assertEqual(e.exception.code, "monthly_limit")

    def test_duplicate_order_webhook_is_harmless(self):
        self.full_member(1)
        code = self.r.claim(1, self.campaign("elite"))["code"]
        o, _ = self.buy(1, 60.0, discount_codes=[{"code": code, "amount": "6.00"}])
        self.assertEqual(self.r.on_order_paid(o)["attached"], 0)
        self.assertEqual(self.outbox("order_flag_for_review"), [])
        self.assertEqual([h["event"] for h in self.r.history(1)], ["claimed", "used"])

    def test_new_month_new_reward(self):
        self.full_member(1)
        self.r.claim(1, self.campaign("elite"))
        self.next_month()
        self.buy(1, 120.0)
        self.assertEqual(self.r.claim(1, self.campaign("elite", title="Feb"))["month"], "2027-02")

    def test_store_cancelled_campaign_frees_the_month(self):
        self.full_member(1)
        kid = self.campaign("elite")
        self.r.claim(1, kid)
        self.r.campaign_cancel(kid, OWNER_ACTOR)
        self.assertIn("claim_id", self.r.claim(1, self.campaign("elite", title="replacement")))

    def test_upgrade_swap_is_a_proposal_only(self):
        self.assertEqual(R.UPGRADE_SWAP_PROPOSAL, {"status": "proposal_only", "implemented": False})
        self.assertFalse(hasattr(self.r, "swap"))


# ============================================================================================ P0-3
class P03Closing(Base):
    def test_repro_campaign_cancel_deactivates_issued_codes(self):
        for c in (1, 2):
            self.full_member(c)
        kid = self.campaign("elite")
        codes = [self.r.claim(c, kid)["code"] for c in (1, 2)]
        out = self.r.campaign_cancel(kid, OWNER_ACTOR)
        self.assertEqual(out, {"cancelled": 1, "closed_claims": 2})
        self.assertEqual(sorted(x["code"] for x in self.outbox("discount_code_deactivate")), sorted(codes))
        self.assertEqual(self.r.campaign_cancel(kid, OWNER_ACTOR), {"cancelled": 0, "closed_claims": 0})
        self.assertEqual(len(self.outbox("discount_code_deactivate")), 2)

    def test_cancel_keeps_used_and_packed_rewards(self):
        self.gift_setting()
        for c in (1, 2):
            self.full_member(c)
        k1, k2 = self.campaign("elite"), self.campaign("elite", "physical_gift")
        code = self.r.claim(1, k1)["code"]
        self.buy(1, 60.0, discount_codes=[{"code": code, "amount": "6.00"}])
        g = self.r.claim(2, k2)
        self.buy(2, 30.0)
        self.r.campaign_cancel(k1, OWNER_ACTOR)
        self.r.campaign_cancel(k2, OWNER_ACTOR)
        self.assertEqual(self.claim_row(g["claim_id"])[0], "attached")
        self.assertEqual(self.outbox("discount_code_deactivate"), [])

    def test_one_close_whatever_the_path(self):
        self.full_member(1)
        self.clock.t += 31 * F.DAY                           # first order leaves the 30-day window (February)
        o, _ = self.buy(1, 110.0)
        kid = self.campaign("elite")
        c = self.r.claim(1, kid)
        self.f.refund_created(refund(o["id"], 110.0))
        self.assertEqual(self.r.on_order_reduced(o["id"])["reversed"], 1)   # tier drop closes it
        self.r.campaign_cancel(kid, OWNER_ACTOR)                              # second path: no effect
        self.next_month()
        self.r.monthly_rollover()                                             # third path: no effect
        self.assertEqual(self.claim_row(c["claim_id"])[2], "tier_spend_refunded")
        self.assertEqual(len(self.outbox("discount_code_deactivate")), 1)

    def test_losing_membership_forfeits_unused_rewards(self):
        self.full_member(1)
        c = self.r.claim(1, self.campaign("elite"))
        self.f.order_cancelled({"id": 1001})                 # the first qualifying order is cancelled
        out = self.r.on_order_reduced(1001)
        self.assertEqual(out["closed"], 1)
        self.assertEqual(self.claim_row(c["claim_id"])[2], "membership_removed")


class OutboxWorker(Base):
    def setUp(self):
        super().setUp()
        self.shop = A.FakeShopify()
        self.w = OB.OutboxWorker(self.f, self.shop, max_attempts=3)

    def test_delivers_and_marks_sent(self):
        self.full_member(1)
        self.r.claim(1, self.campaign("elite"))
        out = self.w.run_once(500)
        self.assertEqual(out["dead"], 0)
        self.assertGreater(out["sent"], 3)
        self.assertEqual(self.w.run_once()["sent"], 0)
        self.assertTrue(any(v["active"] for v in self.shop.codes.values()))

    def test_retry_with_backoff_then_success(self):
        self.full_member(1)
        self.w.run_once(500)
        code = self.r.claim(1, self.campaign("elite"))["code"]
        self.shop.fail = [("discount_code_create", "transient")]
        self.assertEqual(self.w.run_once()["retried"], 1)
        self.assertEqual(self.w.run_once()["sent"], 0)     # waits for the back-off
        self.clock.t += 31
        self.assertEqual(self.w.run_once()["sent"], 1)
        self.assertTrue(self.shop.codes[code]["active"])

    def test_dead_letter_alerts_owner(self):
        self.full_member(1)
        self.w.run_once(500)
        self.r.claim(1, self.campaign("elite"))
        self.shop.fail = [("discount_code_create", "permanent")]
        self.assertEqual(self.w.run_once()["dead"], 1)
        self.assertIn("outbox_dead_letter", [a["kind"] for a in self.f.security_alerts()])
        self.assertEqual(OB.health(self.f)["outbox_dead"], 1)

    def test_idempotency_key_prevents_double_effect(self):
        self.full_member(1)
        kid = self.campaign("elite")
        self.r.claim(1, kid)
        self.w.run_once(500)
        self.r.campaign_cancel(kid, OWNER_ACTOR)
        db = self.f._connect()
        db.execute("UPDATE outbox SET status='pending' WHERE action='discount_code_deactivate'")  # simulate a lost ack
        db.close()
        self.w.run_once()
        self.assertEqual([a for a, _ in self.shop.calls].count("discount_code_deactivate"), 1)

    def test_crashed_worker_rows_come_back_after_lease(self):
        self.full_member(1)
        leased = self.w._lease(500)                       # a worker takes rows and dies
        self.assertTrue(leased)
        self.assertEqual(self.w.run_once()["sent"], 0)
        self.clock.t += 121
        self.assertEqual(self.w.run_once(500)["sent"], len(leased))

    def test_reconciliation_redeactivates_code_still_active(self):
        self.full_member(1)
        kid = self.campaign("elite")
        code = self.r.claim(1, kid)["code"]
        self.w.run_once(500)
        self.r.campaign_cancel(kid, OWNER_ACTOR)
        self.w.run_once(500)
        self.shop.codes[code]["active"] = True             # someone re-enabled it in the admin
        diffs = self.w.reconcile()
        self.assertEqual(diffs, [{"code": code, "problem": "active_at_provider"}])
        self.w.run_once(500)
        self.assertFalse(self.shop.codes[code]["active"])
        self.assertEqual(self.w.reconcile(), [])

    def test_v8_database_migrates(self):
        path = os.path.join(self.dir, "old.db")
        db = sqlite3.connect(path)
        db.executescript((HERE / "fixtures" / "v8_database.sql").read_text())
        db.close()
        svc = F.Founders(path, clock=self.clock, config=V81)
        R.Rewards(svc)
        db = sqlite3.connect(path)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], F.SCHEMA_VERSION)
        self.assertIn("idempotency_key", F._columns(db, "outbox"))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM cards").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM members").fetchone()[0], 1)
        db.close()
        F.Founders(path, clock=self.clock, config=V81)     # second open: nothing to do
        self.assertTrue(OB.health(svc)["db"])


# ============================================================================================ P0-4
class P04CostControls(Base):
    def test_repro_percent_with_tiny_budget_and_no_cap_refused(self):
        """Audit: percent off, budget $0.01, no stock limit, unit cost 0 was approved and issued codes."""
        kid = self.r.campaign_create(self.r.month(), "elite", "percent_off", "Loose", "staff:2", value=10, budget=0.01)
        with self.assertRaises(F.Rejected) as e:
            self.r.campaign_approve(kid, OWNER_ACTOR)
        self.assertEqual(e.exception.code, "cost_missing")
        kid = self.r.campaign_create(self.r.month(), "elite", "percent_off", "Tiny", "staff:2", value=10, budget=0.01,
                                     max_discount_usd=20, min_cart_usd=40)
        with self.assertRaises(F.Rejected):
            self.r.campaign_approve(kid, OWNER_ACTOR)       # budget cannot cover one maximum discount

    def test_every_kind_needs_its_controls(self):
        m = self.r.month()
        bad = [("percent_off", dict(value=10, max_discount_usd=20, min_cart_usd=40)),                 # no budget
               ("percent_off", dict(value=10, budget=100, min_cart_usd=40)),                          # no max discount
               ("percent_off", dict(value=10, budget=100, max_discount_usd=20)),                      # no min cart
               ("free_shipping", dict(budget=100, min_cart_usd=40)),                                  # no max shipping
               ("free_shipping", dict(budget=100, max_shipping_usd=12)),                              # no min cart
               ("physical_gift", dict(budget=100, items=[{"sku": "G", "name": "G", "unit_cost": 0, "stock": 5}])),
               ("physical_gift", dict(budget=100, items=[{"sku": "TBD-1", "name": "G", "unit_cost": 2, "stock": 5}])),
               ("physical_gift", dict(budget=100, items=[{"sku": "G", "name": "G", "unit_cost": 2, "stock": 0}]))]
        self.gift_setting()
        for i, (kind, kw) in enumerate(bad):
            kid = self.r.campaign_create(m, "elite", kind, "bad %d" % i, "staff:2", **kw)
            with self.assertRaises(F.Rejected, msg=str((kind, kw))):
                self.r.campaign_approve(kid, OWNER_ACTOR)

    def test_reservation_closes_campaign_at_budget(self):
        for c in (1, 2, 3):
            self.full_member(c)
        kid = self.campaign("elite", budget=50.0, max_discount_usd=20.0)
        self.r.claim(1, kid)
        self.r.claim(2, kid)                                # 40 reserved, 10 left < 20
        self.assertEqual(self.r.available(3)["rewards"], [])
        with self.assertRaises(F.Rejected) as e:
            self.r.claim(3, kid)
        self.assertEqual(e.exception.code, "out_of_stock")
        self.assertTrue(self.r.report()[0]["sold_out"])
        self.assertEqual(self.outbox("owner_alert"), [{"kind": "reward_sold_out", "campaign": kid}])

    def test_actual_cost_replaces_reservation_and_reopens(self):
        for c in (1, 2, 3):
            self.full_member(c)
        kid = self.campaign("elite", budget=50.0, max_discount_usd=20.0)
        code = self.r.claim(1, kid)["code"]
        self.r.claim(2, kid)
        self.buy(1, 50.0, discount_codes=[{"code": code, "amount": "5.00"}])   # committed 5 + 20 = 25
        rep = self.r.report()[0]
        self.assertEqual((rep["cost"], rep["actual_cost"], rep["sold_out"]), (25.0, 5.0, 0))
        self.assertIn("claim_id", self.r.claim(3, kid))

    def test_overrun_is_recorded_and_alerted(self):
        self.full_member(1)
        kid = self.campaign("elite", budget=100.0, max_discount_usd=20.0)
        code = self.r.claim(1, kid)["code"]
        self.buy(1, 400.0, discount_codes=[{"code": code, "amount": "40.00"}])
        self.assertIn("reward_budget_overrun", [a["kind"] for a in self.f.security_alerts()])
        self.assertEqual(self.r.report()[0]["cost"], 40.0)

    def test_code_carries_its_limits(self):
        self.full_member(1)
        self.r.claim(1, self.campaign("elite", kind="free_shipping"))
        dc = self.outbox("discount_code_create")[-1]
        self.assertEqual((dc["min_subtotal"], dc["max_shipping_usd"], dc["usage_limit"]), (40.0, 12.0, 1))

    def test_twelve_month_plan_cannot_be_approved_as_is(self):
        ids = R.seed_plan(self.r, 2027)
        self.gift_setting()
        for i in ids:
            with self.assertRaises(F.Rejected):
                self.r.campaign_approve(i, OWNER_ACTOR)


# ============================================================================================ P0-5
class P05Eligibility(Base):
    def test_repro_member_without_activated_card_cannot_claim(self):
        r = self.join(1)
        kid = self.campaign("elite")
        with self.assertRaises(F.Rejected) as e:
            self.r.claim(1, kid)
        self.assertEqual(e.exception.code, "card_not_activated")
        self.ship(r["card"]["serial"])
        with self.assertRaises(F.Rejected):
            self.r.claim(1, kid)                            # shipped is not enough
        self.activate(1, self.numbers[r["card"]["serial"]])
        self.assertIn("code", self.r.claim(1, kid))

    def test_non_member_and_unverified_phone_refused(self):
        kid = self.campaign("gold")
        self.f.phone_verified(9, phone(9))
        self.f.order_paid(order(99, 9, [line(60)]))
        with self.assertRaises(F.Rejected):
            self.r.claim(9, kid)
        self.full_member(1)
        db = self.f._connect()
        db.execute("DELETE FROM phones WHERE customer_id='1'")   # e.g. phone change in progress
        db.close()
        with self.assertRaises(F.Rejected) as e:
            self.r.claim(1, self.campaign("elite"))
        self.assertEqual(e.exception.code, "phone_not_verified")

    def test_another_account_cannot_activate_or_use_the_card(self):
        r = self.join(1)
        self.join(2)
        serial = r["card"]["serial"]
        self.ship(serial)
        with self.assertRaises(F.Rejected):
            self.f.activation_start(2, self.numbers[serial], phone(2))
        with self.assertRaises(F.Rejected):
            self.f.activation_start(2, self.numbers[serial], phone(1))
        with self.assertRaises(F.Rejected):
            self.r.claim(2, self.campaign("elite"))

    def test_full_flow_through_signed_app_proxy(self):
        secret = b"local-test-secret-not-real-00000"
        proxy = A.LocalAppProxy(self.f, self.r, A.FakeSms(), secret)
        q = lambda cid: A.sign_app_proxy({"shop": "ardora-dev.myshopify.com", "logged_in_customer_id": str(cid),
                                          "path_prefix": "/apps/founders", "timestamp": str(self.clock())}, secret)
        r = self.join(1)
        serial = r["card"]["serial"]
        self.ship(serial)
        kid = self.campaign("elite")
        body = json.dumps({"number": self.numbers[serial], "phone": phone(1)})
        self.assertEqual(proxy.handle("/apps/founders/rewards/claim", q(1), json.dumps({"campaign_id": kid}))[1]["error"],
                         "card_not_activated")
        self.assertEqual(proxy.handle("/apps/founders/activate/start", q(1), body)[0], 200)
        st, out = proxy.handle("/apps/founders/activate/confirm", q(1), json.dumps(dict(json.loads(body), code="000000")))
        self.assertEqual((st, out["activated"]), (200, True))
        self.assertEqual(len(proxy.handle("/apps/founders/rewards", q(1))[1]["rewards"]), 1)
        st, out = proxy.handle("/apps/founders/rewards/claim", q(1), json.dumps({"campaign_id": kid, "customer_id": "2"}))
        self.assertEqual(st, 200)
        self.assertEqual(self.outbox("discount_code_create")[-1]["customer_id"], "1")   # body customer id ignored
        self.assertEqual(proxy.handle("/apps/founders/rewards", q(1).replace("signature=", "signature=0"))[0], 401)
        self.assertEqual(proxy.handle("/apps/founders/rewards", A.sign_app_proxy({"shop": "x", "timestamp": "1"}, secret))[0], 401)


class P05Provisional(Base):
    config = dict(V81, provisional_days=30)

    def test_provisional_member_cannot_claim_until_final(self):
        serial = self.full_member(1)
        kid = self.campaign("elite")
        with self.assertRaises(F.Rejected) as e:
            self.r.claim(1, kid)
        self.assertEqual(e.exception.code, "membership_not_final")
        self.assertTrue(serial)


# ============================================================================================ P0-6
class P06CardStock(Base):
    def test_repro_cards_exist_before_members(self):
        """Audit: the activation number was generated per member, so cards could not be printed in advance."""
        st = self.f.card_stock()
        self.assertEqual((st["stock"], st["bound"]), (100, 0))
        self.assertEqual(st["batches"][0]["kind"], "stock")
        self.assertEqual(len(set(self.numbers.values())), 100)
        db = self.f._connect()
        rows = db.execute("SELECT seat_no, customer_id FROM cards ORDER BY seat_no").fetchall()
        db.close()
        self.assertEqual([r[0] for r in rows], list(range(1, 101)))
        self.assertTrue(all(r[1] is None for r in rows))

    def test_generation_returns_no_numbers_and_export_needs_owner(self):
        f = F.Founders(os.path.join(self.dir, "b.db"), clock=self.clock, config=V81)
        b = f.card_batch_generate(OWNER_ACTOR)
        self.assertEqual(set(b), {"batch_id", "cards", "first", "last"})
        self.assertEqual((b["cards"], b["first"], b["last"]), (100, "001", "100"))
        self.assertNotIn("activation_number", json.dumps(f.print_jobs()))
        with self.assertRaises(F.Rejected) as e:
            f.print_export(b["batch_id"], OWNER_ACTOR)
        self.assertEqual(e.exception.code, "approval_required")
        f.print_export(b["batch_id"], OWNER_ACTOR, owner_approved=True)
        with self.assertRaises(F.Rejected) as e:
            f.print_export(b["batch_id"], OWNER_ACTOR, owner_approved=True)
        self.assertEqual(e.exception.code, "already_exported")
        self.assertIn("print_export_repeat", [a["kind"] for a in f.security_alerts()])

    def test_only_owner_role_can_export(self):
        import base64, hashlib, hmac, time as _t
        secret, key = b"local-admin-secret-not-real-0000", "local-key"
        api = F.AdminAPI(self.f, key, secret, {"1": "owner", "2": "fulfilment"})

        def token(sub):
            enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
            dest = "https://" + self.f.cfg["shop_domain"]
            h, p = enc({"alg": "HS256", "typ": "JWT"}), enc({"aud": key, "dest": dest, "iss": dest + "/admin", "sub": sub,
                                                             "nbf": self.clock() - 1, "exp": self.clock() + 60})
            return h + "." + p + "." + base64.urlsafe_b64encode(hmac.new(secret, (h + "." + p).encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
        f2 = F.Founders(os.path.join(self.dir, "c.db"), clock=self.clock, config=V81)
        api = F.AdminAPI(f2, key, secret, {"1": "owner", "2": "fulfilment"})
        b = api.call(token("1"), "card_batch_generate")
        with self.assertRaises(F.Rejected):
            api.call(token("2"), "print_export", batch_id=b["batch_id"], owner_approved=True)
        out = api.call(token("1"), "print_export", batch_id=b["batch_id"], owner_approved=True)
        self.assertEqual(out["cards"], 100)
        self.assertNotRegex(json.dumps(api.audit_log()), r"0\d{3} ?\d{4} ?\d{4} ?\d{4}")

    def test_confirm_purges_numbers_from_the_database_file(self):
        self.assertEqual(self.f.print_jobs(), [])
        raw = self.raw_db()
        self.assertFalse([n for n in self.numbers.values() if n.encode() in raw])

    def test_binding_is_atomic_under_concurrency(self):
        def go(cid):
            f = F.Founders(self.path, clock=self.clock, config=V81)
            f.phone_verified(cid, phone(cid))
            f.order_paid(order(1000 + cid, cid, [line(120)]))
        ts = [threading.Thread(target=go, args=(c,)) for c in range(1, 31)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        db = self.f._connect()
        rows = db.execute("SELECT m.seat_no, c.seat_no, c.customer_id, m.customer_id FROM members m JOIN cards c ON c.member_id=m.id "
                          "AND c.status='preparing'").fetchall()
        dup = db.execute("SELECT COUNT(*) FROM (SELECT customer_id FROM cards WHERE customer_id IS NOT NULL GROUP BY customer_id HAVING COUNT(*)>1)").fetchone()[0]
        db.close()
        self.assertEqual(len(rows), 30)
        self.assertTrue(all(a == b and c == d for a, b, c, d in rows))
        self.assertEqual(dup, 0)
        self.assertEqual(self.f.card_stock()["stock"], 70)

    def test_numbers_never_in_logs_outbox_history_or_exports(self):
        for c in (1, 2):
            self.full_member(c)
        with self.assertRaises(F.Rejected):
            self.f.activation_start(1, self.numbers[list(self.numbers)[50]], phone(1))
        db = self.f._connect()
        blob = json.dumps([db.execute("SELECT * FROM %s" % t).fetchall() for t in
                           ("history", "outbox", "security_events", "card_events", "admin_audit", "activation_attempts")])
        db.close()
        blob += self.f.export_csv() + json.dumps(self.f.cards_list()) + json.dumps(self.f.card_stock())
        self.assertFalse([n for n in self.numbers.values() if n in blob or n[-8:] in blob])

    def test_unshipped_card_returns_to_stock_and_goes_to_next_member(self):
        r = self.join(1)
        serial = r["card"]["serial"]
        self.assertEqual(self.f.order_cancelled({"id": 1001}), "removed_number_released")
        self.assertEqual(self.f.card_stock()["stock"], 100)
        r2 = self.join(2)
        self.assertEqual((r2["number"], r2["card"]["serial"]), ("001/100", serial))
        self.ship(serial)
        with self.assertRaises(F.Rejected):
            self.activate(1, self.numbers[serial])          # the first customer can no longer use it
        self.assertTrue(self.activate(2, self.numbers[serial])["activated"])

    def test_void_lost_stock_card_and_reprint_that_number(self):
        serial = next(s for s in self.numbers if s.startswith("AWF-005-"))
        self.f.card_void(serial, "lost_in_warehouse", OWNER_ACTOR)
        b = self.f.card_batch_generate(OWNER_ACTOR)
        self.assertEqual((b["cards"], b["first"]), (1, "005"))
        with self.assertRaises(F.Rejected):
            self.f.card_void(serial, "lost_in_warehouse", OWNER_ACTOR)

    def test_stolen_card_replaced_old_number_dead_new_one_needs_print_approval(self):
        serial = self.full_member(1)
        new = self.f.card_replace(serial, "stolen", OWNER_ACTOR)
        self.assertIsNone(self.f.reward_gate(1))             # an earlier activation still counts
        with self.assertRaises(F.Rejected) as e:
            self.f.card_advance(new["serial"], "packed")
        self.assertEqual(e.exception.code, "not_printed")
        batch = self.f.card_stock()["batches"][-1]
        self.assertEqual((batch["kind"], batch["cards"]), ("replacement", 1))
        out = self.f.print_export(batch["batch_id"], OWNER_ACTOR, owner_approved=True)
        number = next(csv.DictReader(io.StringIO(out["csv"])))["activation_number"].replace(" ", "")
        self.f.print_confirm(batch["batch_id"], OWNER_ACTOR)
        self.ship(new["serial"])
        self.clock.t += 61                                   # SMS cooldown since the first activation
        with self.assertRaises(F.Rejected):
            self.activate(1, self.numbers[serial])
        self.assertTrue(self.activate(1, number)["activated"])

    def test_wrong_card_sent_does_not_use_up_the_replacement(self):
        serial = self.full_member(1)
        new = self.f.card_replace(serial, "wrong_card_sent", OWNER_ACTOR)
        b = self.f.card_stock()["batches"][-1]["batch_id"]
        self.f.print_export(b, OWNER_ACTOR, owner_approved=True)
        self.f.print_confirm(b, OWNER_ACTOR)
        self.ship(new["serial"])
        self.assertIsNotNone(self.f.card_replace(new["serial"], "lost_in_transit", OWNER_ACTOR))

    def test_no_stock_alerts_but_membership_starts(self):
        f = F.Founders(os.path.join(self.dir, "empty.db"), clock=self.clock, config=V81)
        f.phone_verified(1, phone(1))
        r = f.order_paid(order(1, 1, [line(120)]))
        self.assertEqual((r["number"], r["card"]), ("001/100", None))
        self.assertIn("card_stock_missing", [a["kind"] for a in f.security_alerts()])

    def test_name_is_not_printed_by_default(self):
        self.join(1)
        self.assertFalse(self.outbox("card_pack_with_order")[0]["print_name"])
        self.assertEqual(F.Founders.PRINT_NOTE, "Membership number. Not a payment card.")

    def test_no_activation_numbers_in_shipped_files(self):
        pattern = re.compile(rb"(?<!\d)0\d{3}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)")
        hits = []
        for p in HERE.rglob("*"):
            if p.is_file() and not p.name.startswith("test_") and p.suffix in (".py", ".md", ".sql", ".json", ".csv", ".txt", ".html"):
                hits += [str(p.name) for _ in pattern.finditer(p.read_bytes())]
        self.assertEqual(hits, [])


# ============================================================================================ P1-1
class P11ModelD(unittest.TestCase):
    def stock(self):
        s = O.LocationStock()
        for sku in ("A5857", "S0024"):
            s.add(sku, "ARDORA-LOCAL-1", 10, 3, lead_days=14, unit_cost=17.0)
        s.add("FOUNDERS-CARD", "ARDORA-LOCAL-1", 100, 10, lead_days=21, unit_cost=None, kind="card")
        s.add("GIFT:TRAY", "ARDORA-LOCAL-1", 1, 2, lead_days=5, unit_cost=3.2, kind="gift")
        s.add("A5857", "ARDORA-LOCAL-2", 50, 3, lead_days=14, unit_cost=17.0)
        return s

    def test_whole_cart_card_and_gift_in_one_parcel(self):
        s = self.stock()
        p = O.route_single_parcel("o1", [("A5857", 2, 26.0), ("S0024", 1, 23.0)], ["metal_card", ("gift", "TRAY")], s)
        self.assertEqual((p["decision"], p["parcels"], p["model_final"]), ("pack_single_parcel", 1, False))
        self.assertEqual(s.available("A5857", "ARDORA-LOCAL-1"), 8)
        self.assertEqual(s.available("A5857", "ARDORA-LOCAL-2"), 50)         # per location
        costs = p["estimate"]["costs"]
        self.assertIn("local_shipping", costs)
        self.assertNotIn("selfnamed_shipping", costs)
        self.assertNotIn("double_shipping", p["estimate"]["warnings"])
        self.assertTrue(O.route_single_parcel("o1", [("A5857", 2, 26.0)], [], s))   # retry: no second reservation
        self.assertEqual(s.available("A5857", "ARDORA-LOCAL-1"), 8)

    def test_short_stock_holds_and_asks_never_splits(self):
        s = self.stock()
        O.route_single_parcel("o1", [("A5857", 1, 26.0)], [("gift", "TRAY")], s)
        p = O.route_single_parcel("o2", [("S0024", 1, 23.0)], [("gift", "TRAY")], s)
        self.assertEqual((p["decision"], p["auto_split"], p["parcels"]), ("hold_or_customer_choice", False, 0))
        self.assertEqual(p["shortages"], {"GIFT:TRAY": 1})
        self.assertEqual(s.available("S0024", "ARDORA-LOCAL-1"), 10)        # nothing reserved while waiting
        self.assertEqual(set(p["options"]), {"wait_for_restock", "remove_short_items", "split_with_consent"})

    def test_customer_choices(self):
        s = self.stock()
        O.route_single_parcel("o1", [], [("gift", "TRAY")], s)
        lines, extras = [("S0024", 1, 23.0)], [("gift", "TRAY")]
        self.assertEqual(O.route_single_parcel("w", lines, extras, s, customer_choice="wait_for_restock")["decision"],
                         "on_hold_waiting_for_stock")
        r = O.route_single_parcel("r", lines, extras, s, customer_choice="remove_short_items")
        self.assertEqual((r["decision"], r["removed"]), ("pack_single_parcel", ["GIFT:TRAY"]))
        sp = O.route_single_parcel("s", lines, extras, s, customer_choice="split_with_consent")
        self.assertEqual((sp["parcels"], sp["customer_consented"]), (2, True))

    def test_reorder_suggestion_with_cost_never_orders(self):
        s = self.stock()
        O.route_single_parcel("o1", [("A5857", 7, 26.0)], [], s)
        sug = {(x["sku"], x["location"]): x for x in s.reorder_suggestions({"A5857": 1.0})}
        x = sug[("A5857", "ARDORA-LOCAL-1")]
        self.assertEqual((x["suggested_qty"], x["estimated_cost"], x["auto_order"]), (18, 306.0, False))
        self.assertNotIn(("A5857", "ARDORA-LOCAL-2"), sug)
        self.assertIn("A5857", [a["sku"] for a in s.alerts()])

    def test_release_and_ship(self):
        s = self.stock()
        O.route_single_parcel("o1", [("A5857", 2, 26.0)], [], s)
        self.assertTrue(s.release_order("o1"))
        self.assertFalse(s.release_order("o1"))
        O.route_single_parcel("o2", [("A5857", 2, 26.0)], [], s)
        s.ship_order("o2")
        self.assertEqual(s.levels[("A5857", "ARDORA-LOCAL-1")]["on_hand"], 8)

    def test_no_model_is_final_and_route_needs_stock_for_d(self):
        self.assertFalse(O.MODEL_FINAL)
        p = O.route([("A5857", 1, 26.0)], ["metal_card"])
        self.assertEqual((p["decision"], p["model_final"]), ("manual_review", False))
        self.assertIn("D_local_single_parcel", p["options"])
        with self.assertRaises(ValueError):
            O.route([("A5857", 1, 26.0)], ["metal_card"], logistics_model="D_local_single_parcel")


if __name__ == "__main__":
    unittest.main()
