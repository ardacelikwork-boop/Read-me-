"""V8.7 tests: owner/operations store (opsadmin), Founders synthetic card pool, member ops view.
Synthetic data only. Run: python3 -m unittest -v test_v87"""
import json
import os
import sqlite3
import tempfile
import threading
import unittest

import memberops as MO
import opsadmin as O

SHOP, OTHER = "ardora-dev.myshopify.com", "other-shop.myshopify.com"


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "ops.db")
        self.clock = Clock(1797600000)  # 2026-12-18
        self.s = O.OpsStore(self.path, SHOP, clock=self.clock)
        self.owner = self.s.bootstrap_owner()
        self.op = self.s.add_staff(self.owner, "operator-one", "operator")
        self.op2 = self.s.add_staff(self.owner, "operator-two", "operator")
        self.viewer = self.s.add_staff(self.owner, "viewer-one", "viewer")
        self.s.seed_catalog(self.owner)

    def prod(self, sku):
        return next(p for p in self.s.products(self.owner) if p["sku"] == sku)

    def audit_actions(self, allowed=None):
        return [(a["action"], a["allowed"]) for a in self.s.audit_log(self.owner) if allowed is None or a["allowed"] == allowed]


class Auth(Base):
    def test_no_or_bad_token_is_401_and_audited(self):
        for t in (None, "", "x" * 30):
            with self.assertRaises(O.Unauthorized):
                self.s.products(t)
        self.assertIn(("auth", False), self.audit_actions())

    def test_viewer_cannot_edit(self):
        with self.assertRaises(O.Forbidden):
            self.s.update_product(self.viewer, "S0102", {"unit_cost": "1.00"}, 1)
        self.assertIn(("product.update", False), self.audit_actions())

    def test_operator_cannot_approve_rollback_or_import_apply(self):
        with self.assertRaises(O.Forbidden):
            self.s.rollback_product(self.op, "S0102", 1, 1)
        with self.assertRaises(O.Forbidden):
            self.s.import_apply(self.op, "x", "y")

    def test_customer_account_can_never_be_staff(self):
        for bad in ("customer-123", "gid-shopify", "Customer", "1234"):
            with self.assertRaises(O.Invalid):
                self.s.add_staff(self.owner, bad, "owner")

    def test_only_owner_adds_staff(self):
        with self.assertRaises(O.Forbidden):
            self.s.add_staff(self.op, "sneaky-one", "owner")

    def test_bootstrap_only_once(self):
        with self.assertRaises(O.Forbidden):
            self.s.bootstrap_owner()

    def test_token_hash_only_in_db(self):
        db = sqlite3.connect(self.path)
        blob = json.dumps(db.execute("SELECT * FROM ops_staff").fetchall())
        self.assertNotIn(self.owner, blob)


class Isolation(Base):
    def test_other_shop_sees_nothing_and_token_does_not_cross(self):
        other = O.OpsStore(self.path, OTHER, clock=self.clock)
        with self.assertRaises(O.Unauthorized):
            other.products(self.owner)
        t2 = other.bootstrap_owner()
        self.assertEqual(other.products(t2), [])
        with self.assertRaises(O.Unauthorized):
            self.s.products(t2)

    def test_bad_shop_name_refused(self):
        with self.assertRaises(ValueError):
            O.OpsStore(self.path, "evil.com")


class Products(Base):
    def test_source_sku_immutable(self):
        for ch in ({"source_sku": "X1"}, {"sku": "X1"}):
            with self.assertRaises(O.Forbidden) as cm:
                self.s.update_product(self.owner, "S0102", ch, 1)
            self.assertEqual(cm.exception.code, "immutable_source_sku")
        self.assertEqual(self.prod("S0102")["source_sku"], "S0102")

    def test_missing_cost_stays_unknown_not_zero(self):
        r = self.s.update_product(self.op, "A5817", {"unit_cost": None}, 1)
        p = self.prod("A5817")
        self.assertIsNone(p["unit_cost"])
        self.assertEqual(p["cost_status"], "unknown")
        self.assertEqual(r["version"], 2)
        with self.assertRaises(O.Invalid):
            self.s.update_product(self.op, "A5817", {"cost_status": "verified"}, 2)

    def test_verified_needs_source_and_date_not_future(self):
        with self.assertRaises(O.Invalid):
            self.s.update_product(self.op, "S0102", {"cost_status": "verified", "cost_source": ""}, 1)
        with self.assertRaises(O.Invalid):
            self.s.update_product(self.op, "S0102", {"cost_status": "verified", "cost_source": "Invoice 1",
                                                     "cost_date": "2027-05-01"}, 1)
        r = self.s.update_product(self.op, "S0102", {"cost_status": "verified", "cost_source": "Invoice 1",
                                                     "cost_date": "2026-12-17", "unit_cost": "15.95"}, 1)
        self.assertEqual(self.prod("S0102")["cost_status"], "verified")
        # a later new number drops back to draft until confirmed again
        self.s.update_product(self.op, "S0102", {"unit_cost": "16.10"}, r["version"])
        self.assertEqual(self.prod("S0102")["cost_status"], "draft")

    def test_invalid_values_rejected_and_audited(self):
        bad = [{"unit_cost": "-1"}, {"unit_cost": "abc"}, {"price_draft": "1.234"}, {"stock": -1}, {"stock": True},
               {"currency": "EUR"}, {"image_status": "great"}, {"kind": "bundle"}, {"cost_date": "2026-02-30"},
               {"secret_field": 1}]
        for ch in bad:
            with self.subTest(ch), self.assertRaises(O.Invalid):
                self.s.update_product(self.op, "S0102", ch, 1)
        self.assertEqual(self.prod("S0102")["version"], 1)
        self.assertGreaterEqual(self.audit_actions(False).count(("product.update", False)), len(bad))

    def test_two_admins_same_version_second_is_stale(self):
        self.s.update_product(self.op, "S0102", {"price_draft": "33"}, 1)
        with self.assertRaises(O.Stale):
            self.s.update_product(self.op2, "S0102", {"price_draft": "31"}, 1)
        self.assertEqual(self.prod("S0102")["price_draft"], "33.00")
        self.assertIn(("product.update", False), self.audit_actions())

    def test_parallel_edits_one_wins(self):
        results = []

        def go(tok, price):
            try:
                self.s.update_product(tok, "A5848", {"price_draft": price}, 1)
                results.append("ok")
            except O.Stale:
                results.append("stale")
        ts = [threading.Thread(target=go, args=(t, p)) for t, p in ((self.op, "35"), (self.op2, "36"), (self.owner, "37"))]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(results), ["ok", "stale", "stale"])
        self.assertEqual(self.prod("A5848")["version"], 2)

    def test_rollback_forward_only_and_repeatable(self):
        self.s.update_product(self.op, "S0024", {"unit_cost": "15.00"}, 1)
        self.s.update_product(self.op, "S0024", {"unit_cost": "16.00"}, 2)
        r = self.s.rollback_product(self.owner, "S0024", 1, 3)
        self.assertEqual((r["version"], self.prod("S0024")["unit_cost"]), (4, "14.60"))
        with self.assertRaises(O.Stale):
            self.s.rollback_product(self.owner, "S0024", 1, 3)    # repeated with old version
        h = self.s.history(self.owner, "product", "S0024")
        self.assertEqual([v["version"] for v in h], [1, 2, 3, 4])
        self.assertEqual(h[1]["data"]["unit_cost"], "15.00")   # history untouched

    def test_atomic_no_partial_write_on_error(self):
        with self.assertRaises(O.Invalid):
            self.s.update_product(self.op, "S0102", {"price_draft": "40", "stock": "many"}, 1)
        self.assertEqual(self.prod("S0102")["price_draft"], "32.00")


class Rules(Base):
    GIFT = {"title": "January member gift (example)", "month": "2027-01", "audience": ["member", "founders"],
            "min_net_spend": None, "reward_type": "physical_gift", "gift_sku": "RC1-TRAY", "budget": None,
            "quantity": None, "unit_cost": None, "valid_from": "2027-01-01", "valid_to": "2027-01-31",
            "combine": "exclusive"}

    def complete(self):
        return dict(self.GIFT, min_net_spend="100.00", budget="40.00", quantity=10, unit_cost="4.00",
                    cost_status="verified")

    def test_draft_submit_pending_decisions_block_demo_approval(self):
        r = self.s.save_rule(self.op, "jan-gift", self.GIFT)
        self.assertEqual(r["state"], "draft")
        self.s.submit_rule(self.op, "jan-gift", 1)
        self.assertEqual([q["rule_id"] for q in self.s.approval_queue(self.owner)], ["jan-gift"])
        with self.assertRaises(O.Invalid) as cm:
            self.s.approve_rule_demo(self.owner, "jan-gift", 1)
        self.assertIn("minimum basket", cm.exception.message)

    def test_approve_demo_never_live_and_activate_always_refused(self):
        self.s.save_rule(self.op, "jan-gift", self.complete())
        self.s.submit_rule(self.op, "jan-gift", 1)
        with self.assertRaises(O.Forbidden):
            self.s.approve_rule_demo(self.op, "jan-gift", 1)
        r = self.s.approve_rule_demo(self.owner, "jan-gift", 1)
        self.assertEqual(r["state"], "approved_demo")
        self.assertFalse(self.s.rules(self.owner)[0]["live"])
        for tok in (self.owner, self.op):
            with self.assertRaises(O.ActivationDisabled):
                self.s.activate_rule(tok, "jan-gift")
        self.assertIn(("rule.activate", False), self.audit_actions())

    def test_editing_approved_makes_new_draft_and_keeps_history(self):
        self.s.save_rule(self.op, "jan-gift", self.complete())
        self.s.submit_rule(self.op, "jan-gift", 1)
        self.s.approve_rule_demo(self.owner, "jan-gift", 1)
        r = self.s.save_rule(self.op, "jan-gift", dict(self.complete(), budget="60.00"), 1)
        self.assertEqual((r["version"], r["state"]), (2, "draft"))
        self.assertEqual(r["changes"], [{"field": "budget", "before": "40.00", "after": "60.00"}])
        h = self.s.history(self.owner, "rule", "jan-gift")
        self.assertEqual([(x["version"], x["state"]) for x in h], [(1, "approved_demo"), (2, "draft")])
        self.s.rollback_rule(self.owner, "jan-gift", 1, 2)
        self.assertEqual(self.s.rules(self.owner)[0]["data"]["budget"], "40.00")

    def test_invalid_rules(self):
        bad = [dict(self.GIFT, month="2027-13"), dict(self.GIFT, audience=["vip"]), dict(self.GIFT, reward_type="lottery"),
               dict(self.GIFT, gift_sku=""), dict(self.GIFT, valid_to="2026-12-01"), dict(self.GIFT, budget="-5"),
               dict(self.GIFT, quantity=0), dict(self.GIFT, reward_type="points", points=0),
               dict(self.GIFT, reward_type="discount_pct", discount_value="150"), dict(self.GIFT, combine="all"),
               dict(self.GIFT, extra=1)]
        for i, b in enumerate(bad):
            with self.subTest(i), self.assertRaises(O.Invalid):
                self.s.save_rule(self.op, f"bad-{i}", b)
        self.assertEqual(self.s.rules(self.owner), [])

    def test_two_admins_editing_rule(self):
        self.s.save_rule(self.op, "jan-gift", self.GIFT)
        self.s.save_rule(self.op, "jan-gift", dict(self.GIFT, title="A"), 1)
        with self.assertRaises(O.Stale):
            self.s.save_rule(self.op2, "jan-gift", dict(self.GIFT, title="B"), 1)

    def test_budget_and_stock_race(self):
        self.s.save_rule(self.op, "jan-gift", self.complete())  # qty 10, budget 40 at 4.00 -> 10 max
        self.s.submit_rule(self.op, "jan-gift", 1)
        self.s.approve_rule_demo(self.owner, "jan-gift", 1)
        ok, no = [], []

        def go():
            try:
                self.s.reserve_reward(self.op, "jan-gift", 1)
                ok.append(1)
            except O.Stale:
                no.append(1)
        ts = [threading.Thread(target=go) for _ in range(25)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual((len(ok), len(no)), (10, 15))
        u = self.s.rules(self.owner)[0]["usage"]
        self.assertEqual(u, {"qty": 10, "usd": "40.00"})

    def test_budget_tighter_than_stock(self):
        self.s.save_rule(self.op, "jan-gift", dict(self.complete(), budget="10.00"))
        self.s.submit_rule(self.op, "jan-gift", 1)
        self.s.approve_rule_demo(self.owner, "jan-gift", 1)
        self.s.reserve_reward(self.op, "jan-gift", 2)
        with self.assertRaises(O.Stale):
            self.s.reserve_reward(self.op, "jan-gift", 1)    # 12.00 > 10.00

    def test_draft_rule_cannot_be_used(self):
        self.s.save_rule(self.op, "jan-gift", self.complete())
        with self.assertRaises(O.Invalid):
            self.s.reserve_reward(self.op, "jan-gift", 1)


CSV_OK = """sku,unit_cost,currency,unit,cost_status,cost_source,cost_date
S0102,15.95,USD,each,verified,Invoice INV-DEMO-1,2026-12-17
A5848,15.80,USD,each,,,
"""


class Import(Base):
    def test_dry_run_then_apply(self):
        plan = self.s.import_dry_run(self.op, CSV_OK)
        self.assertEqual((len(plan["valid"]), len(plan["invalid"]), plan["applies"]), (2, 0, 1))
        self.assertEqual(self.prod("S0102")["unit_cost"], "15.70")          # nothing applied by the dry run
        self.assertEqual(plan["valid"][0]["diff"][0]["field"], "cost_date")
        r = self.s.import_apply(self.owner, plan["plan_id"], plan["plan_hash"])
        self.assertEqual(r["applied"], 1)
        self.assertEqual((self.prod("S0102")["unit_cost"], self.prod("S0102")["cost_status"]), ("15.95", "verified"))
        with self.assertRaises(O.Stale):
            self.s.import_apply(self.owner, plan["plan_id"], plan["plan_hash"])   # replay

    def test_invalid_rows_listed(self):
        text = ("sku,unit_cost,currency,unit\nS0102,abc,USD,each\nZZZ1,5,USD,each\nA5848,5,EUR,each\nA5857,,USD,each\n"
                "S0024,5,USD,case\nS0024,6,USD,each\nA5876,-2,USD,each\n")
        plan = self.s.import_dry_run(self.op, text)
        reasons = {i["line"]: " ".join(i["errors"]) for i in plan["invalid"]}
        self.assertIn("unit_cost", reasons[2])
        self.assertIn("unknown SKU", reasons[3])
        self.assertIn("USD", reasons[4])
        self.assertIn("not imported as 0", reasons[5])
        self.assertIn("each", reasons[6])
        self.assertIn("duplicate", reasons[7])
        self.assertIn("negative", reasons[8])

    def test_no_apply_without_dry_run_or_with_wrong_hash(self):
        with self.assertRaises(O.NotFound):
            self.s.import_apply(self.owner, "nope", "nope")
        plan = self.s.import_dry_run(self.op, CSV_OK)
        with self.assertRaises(O.Stale):
            self.s.import_apply(self.owner, plan["plan_id"], "0" * 64)

    def test_product_changed_after_dry_run(self):
        plan = self.s.import_dry_run(self.op, CSV_OK)
        self.s.update_product(self.op, "S0102", {"price_draft": "33"}, 1)
        with self.assertRaises(O.Stale):
            self.s.import_apply(self.owner, plan["plan_id"], plan["plan_hash"])
        self.assertEqual(self.prod("S0102")["unit_cost"], "15.70")

    def test_expired_plan(self):
        plan = self.s.import_dry_run(self.op, CSV_OK)
        self.clock.t += 3601
        with self.assertRaises(O.Stale):
            self.s.import_apply(self.owner, plan["plan_id"], plan["plan_hash"])

    def test_source_sku_column_refused(self):
        with self.assertRaises(O.Invalid):
            self.s.import_dry_run(self.op, "sku,source_sku,unit_cost,currency,unit\nS0102,X,1,USD,each\n")


class Cards(Base):
    def setUp(self):
        super().setUp()
        self.s.card_pool_create(self.owner)

    def card(self, n):
        return self.s.cards(self.owner)["cards"][n - 1]

    def test_pool_100_synthetic_masked(self):
        c = self.s.cards(self.op)
        self.assertEqual(len(c["cards"]), 100)
        self.assertEqual(c["counts"]["ready"], 100)
        self.assertEqual(c["cards"][0]["serial"], "001/100")
        self.assertTrue(c["cards"][0]["code"].startswith("DEMO-••••-••••-"))
        db = sqlite3.connect(self.path)
        self.assertNotIn(O.synthetic_code(1), json.dumps(db.execute("SELECT * FROM ops_cards").fetchall()))
        with self.assertRaises(O.Stale):
            self.s.card_pool_create(self.owner)

    def test_full_flow(self):
        c = self.s.card_reserve(self.op, "ORD-1001", "CUST-1001", True)
        self.assertEqual((c["serial"], c["state"]), ("001/100", "reserved"))
        c = self.s.card_advance(self.op, 1, c["version"])
        c = self.s.card_advance(self.op, 1, c["version"])
        self.assertEqual(c["state"], "shipped")
        r = self.s.card_activate(self.op, 1, "CUST-1001", "DEMO-0000-0000-0000")
        self.assertEqual(r["result"], "refused")
        r = self.s.card_activate(self.op, 1, "CUST-1001", O.synthetic_code(1))
        self.assertEqual(r["result"], "activated")

    def test_wrong_customer_goes_to_review(self):
        c = self.s.card_reserve(self.op, "ORD-1", "CUST-1", True)
        c = self.s.card_advance(self.op, 1, c["version"])
        c = self.s.card_advance(self.op, 1, c["version"])
        r = self.s.card_activate(self.op, 1, "CUST-2", O.synthetic_code(1))
        self.assertEqual(r["result"], "in_review")
        c = self.card(1)
        self.assertEqual(c["state"], "in_review")
        c = self.s.card_flag(self.owner, 1, c["version"], "resolve", "checked")
        self.assertEqual(c["state"], "shipped")

    def test_phone_and_one_card_rules(self):
        with self.assertRaises(O.Invalid):
            self.s.card_reserve(self.op, "ORD-1", "CUST-1", False)
        with self.assertRaises(O.Invalid):
            self.s.card_reserve(self.op, "ORD-1", "CUST-1", "yes")
        self.s.card_reserve(self.op, "ORD-1", "CUST-1", True)
        with self.assertRaises(O.Stale) as cm:
            self.s.card_reserve(self.op, "ORD-2", "CUST-1", True)
        self.assertEqual(cm.exception.code, "one_card_rule")
        with self.assertRaises(O.Stale):
            self.s.card_reserve(self.op, "ORD-1", "CUST-9", True)

    def test_reserved_number_never_reassigned(self):
        self.s.card_reserve(self.op, "ORD-1", "CUST-1", True)
        with self.assertRaises(O.Stale):
            self.s.card_assign(self.op, 1, "CUST-2")
        c = self.s.card_reserve(self.op, "ORD-2", "CUST-2", True)
        self.assertEqual(c["serial"], "002/100")

    def test_release_owner_only_with_reason(self):
        c = self.s.card_reserve(self.op, "ORD-1", "CUST-1", True)
        with self.assertRaises(O.Forbidden):
            self.s.card_release(self.op, 1, c["version"], "customer cancelled")
        with self.assertRaises(O.Invalid):
            self.s.card_release(self.owner, 1, c["version"], "")
        c = self.s.card_release(self.owner, 1, c["version"], "order cancelled (test)")
        self.assertEqual((c["state"], c["customer_ref"]), ("ready", None))
        self.assertEqual(self.s.card_reserve(self.op, "ORD-5", "CUST-5", True)["serial"], "001/100")

    def test_capacity_full(self):
        for i in range(100):
            self.s.card_reserve(self.op, f"ORD-{i:03d}", f"CUST-{i:03d}", True)
        with self.assertRaises(O.Stale) as cm:
            self.s.card_reserve(self.op, "ORD-X", "CUST-X", True)
        self.assertEqual(cm.exception.code, "pool_full")

    def test_parallel_reserve_unique_serials(self):
        got, errs = [], []

        def go(i):
            try:
                got.append(self.s.card_reserve(self.op, f"ORD-{i}", f"CUST-{i}", True)["serial"])
            except O.Stale:
                errs.append(i)
        ts = [threading.Thread(target=go, args=(i,)) for i in range(30)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(got), len(set(got)))
        self.assertEqual(len(got) + len(errs), 30)
        self.assertEqual(self.s.cards(self.owner)["counts"]["reserved"], len(got))

    def test_lost_does_not_issue_replacement(self):
        c = self.s.card_reserve(self.op, "ORD-1", "CUST-1", True)
        c = self.s.card_advance(self.op, 1, c["version"])
        c = self.s.card_advance(self.op, 1, c["version"])
        r = self.s.card_flag(self.owner, 1, c["version"], "lost_cancelled", "lost in transit (demo)")
        self.assertEqual(r["state"], "lost_cancelled")
        self.assertIn("pending_owner", r["replacement"])
        self.assertEqual(self.s.cards(self.owner)["counts"]["reserved"], 0)

    def test_synthetic_codes_refused_in_production(self):
        prod = O.OpsStore(self.path, SHOP, clock=self.clock, env="production")
        c = self.s.card_reserve(self.op, "ORD-1", "CUST-1", True)
        c = self.s.card_advance(self.op, 1, c["version"])
        self.s.card_advance(self.op, 1, c["version"])
        with self.assertRaises(O.Forbidden):
            session = prod._tx(lambda db: prod.auth._open(db, "operator-one"))   # V9.0: production takes sessions only (V9.1: with a second step, test_v91)
            prod.card_activate(session, 1, "CUST-1", O.synthetic_code(1))

    def test_refs_masked_for_non_owner(self):
        self.s.card_reserve(self.op, "ORD-1001", "CUST-1001", True)
        self.assertEqual(self.s.cards(self.op)["cards"][0]["customer_ref"], "…1001")
        self.assertEqual(self.s.cards(self.owner)["cards"][0]["customer_ref"], "CUST-1001")


class AuditExport(Base):
    def test_audit_append_only(self):
        db = sqlite3.connect(self.path)
        with self.assertRaises(sqlite3.DatabaseError):
            db.execute("UPDATE ops_audit SET allowed=1")
        with self.assertRaises(sqlite3.DatabaseError):
            db.execute("DELETE FROM ops_audit")

    def test_redaction(self):
        r = O.redact({"note": "call +1 (415) 555-0100 or a@b.com code DEMO-AB12-CD34-EF56", "phone": "x", "n": 5})
        self.assertEqual(r["phone"], "[redacted]")
        self.assertNotIn("555", r["note"])
        self.assertNotIn("a@b.com", r["note"])
        self.assertNotIn("AB12", r["note"])

    def test_note_with_pii_is_redacted_in_audit(self):
        self.s.update_product(self.op, "S0102", {"note": "supplier rep jane@example.com +1 415 555 0100"}, 1)
        blob = json.dumps(self.s.audit_log(self.owner))
        self.assertNotIn("jane@example.com", blob)
        self.assertNotIn("555 0100", blob)

    def test_snapshot_has_no_personal_refs(self):
        self.s.card_pool_create(self.owner)
        self.s.card_reserve(self.op, "ORD-1001", "CUST-1001", True)
        snap = self.s.snapshot(self.owner)
        blob = json.dumps(snap)
        self.assertNotIn("CUST-1001", blob)
        self.assertNotIn("ORD-1001", blob)
        self.assertEqual(len(snap["products"]), 9)
        self.assertEqual(len(snap["sha256"]), 64)
        with self.assertRaises(O.Forbidden):
            self.s.snapshot(self.viewer)

    def test_report_html_noindex_and_escaped(self):
        self.s.update_product(self.op, "S0102", {"name_ref": "<script>x</script>"}, 1)
        h = self.s.report_html(self.owner)
        self.assertIn('content="noindex,nofollow"', h)
        self.assertNotIn("<script>x", h)
        self.assertIn("Draft numbers", h)


class MemberOps(unittest.TestCase):
    def test_member_view(self):
        d = MO.build()
        m = {r["member"]: r for r in d["members"]}
        self.assertEqual((m["M-1001"]["available"], m["M-1001"]["pending"]), (120, 0))
        self.assertEqual((m["M-1002"]["pending"], m["M-1002"]["available"]), (85, 0))
        self.assertEqual((m["M-1003"]["lifetime"], m["M-1003"]["reversed"]), (100, 50))
        self.assertEqual((m["M-1004"]["lifetime"], m["M-1004"]["reversed"]), (0, 60))
        self.assertEqual(m["M-1005"]["lifetime"], 210)
        self.assertEqual(m["M-1006"]["drop_level_if_program_were_on"], "signature")
        self.assertTrue(all(r["ledger_consistent"] for r in d["members"]))
        self.assertEqual(d["program_status"], {"drops": "off", "redemption": "off", "gift_promotions": "off"})


if __name__ == "__main__":
    unittest.main()


class ShopifyPlan(unittest.TestCase):
    def setUp(self):
        import profit as PF
        import shopify_plan as SP
        here = os.path.dirname(os.path.abspath(__file__))
        self.SP = SP
        seo = json.load(open(os.path.join(here, "web", "data", "seo.json"), encoding="utf-8"))
        self.desired = SP.desired_catalog(PF.SAMPLE_CATALOG, seo)
        with open(os.path.join(here, "fixtures", "store_export_fake.json"), encoding="utf-8") as f:
            self.export = json.load(f)
        self.p = SP.plan(self.desired, self.export)

    def issues(self):
        return {(x["sku"], x["issue"]) for x in self.p["problems"]}

    def test_detects_every_risk(self):
        i = self.issues()
        self.assertIn(("S0012", "missing"), i)
        self.assertIn(("S0024", "duplicate"), i)
        self.assertIn(("A5817", "grouped_variants"), i)
        self.assertIn(("A5876", "grouped_variants"), i)
        self.assertIn(("A5861", "not_from_selfnamed_app"), i)
        self.assertIn(("A5857", "live_product"), i)
        self.assertIn(("L0001", "unmapped"), i)

    def test_never_changes_sku_variant_or_fulfillment(self):
        for a in self.p["actions"]:
            self.assertIsNone(a["sku_change"])
            self.assertIsNone(a["variant_change"])
            self.assertIsNone(a["fulfillment_change"])
            for c in a["product_changes"]:
                self.assertIn(c["field"], self.SP.ALLOWED_PRODUCT_FIELDS)
        self.assertTrue(self.p["applies_nothing"])

    def test_title_diff_and_preview_has_no_productset(self):
        a = next(x for x in self.p["actions"] if x["sku"] == "S0102")
        self.assertEqual(a["product_changes"], [{"field": "title", "before": "Facial Wash", "after": "Radiant Glow Facial Wash"}])
        text = " ".join(self.SP.mutation_preview(a))
        self.assertIn("productUpdate", text)
        self.assertNotIn("productSet", text)
        self.assertNotIn("sku", text.lower())

    def test_missing_product_is_never_created(self):
        for a in self.p["actions"]:
            self.assertNotEqual(a["sku"], "S0012")
        do = next(x["do"] for x in self.p["problems"] if x["sku"] == "S0012")
        self.assertIn("Selfnamed app", do)
