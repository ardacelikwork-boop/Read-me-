"""V8.3 tests: 3D production, Ritual Collection, mystery box integration, admin module roles, Shopify sync router,
privacy webhooks, security scenarios. Local and simulated only. Run: python3 -m unittest -v test_v83.py"""
import json
import os
import re
import threading
import unittest

import adapters as AP
import admin as AD
import collection as C
import founders as F
import gift_policy as GP
import inventory as INV
import production as PR
import rewards as R
import shopify_sync as SY
from test_founders_owner import line, order, refund
from test_founders_v7 import jwt
from test_v81 import OWNER_ACTOR, V81
from test_v82 import V82, WEEK

SPEC = dict(filament_g=40, filament_price_kg=25, print_minutes=120, pieces_per_plate=1, printer_watts=120, electricity_kwh=0.20,
            labour_minutes=10, labour_rate_hour=18, packaging=0.5, wear_per_hour=0.05, failure_rate=0.1)


class V83(V82):
    def setUp(self):
        super().setUp()
        self.prod = PR.Production(self.f, self.inv)
        self.col = C.Collection(self.f, self.inv)

    def piece(self, code="RC1-CREAM", sku="G-CREAM", activate=True, on_hand=5, **kw):
        self.add_gift(sku, on_hand=on_hand, **{k: v for k, v in kw.items() if k in ("made_in_house", "capacity_per_week")})
        fields = dict(code=code, name="Cream Pedestal", module_type="cream", w=2, h=2, gift_sku=sku, image_url="https://example.test/p.jpg")
        fields.update({k: v for k, v in kw.items() if k in C.FIELDS})
        self.col.piece_upsert("staff:2", **fields)
        if activate:
            self.col.piece_activate(code, OWNER_ACTOR)
        return code

    def owned(self, cid):
        return dict(self.q("SELECT code, status FROM collection_owned WHERE customer_id=?", (str(cid),)))


# ============================================================================ 3D production
class ProductionV83(V83):
    def test_unit_cost_parts(self):
        c = PR.unit_cost(dict(SPEC))
        self.assertEqual(c["total"], 4.78)
        self.assertEqual((c["parts"]["filament"], c["parts"]["labour"], c["parts"]["packaging"]), (1.0, 3.0, 0.5))
        self.assertAlmostEqual(c["parts"]["electricity"], 0.048, places=3)
        self.assertAlmostEqual(c["parts"]["failure_allowance"], 0.128, places=3)

    def test_plate_divides_print_cost(self):
        one = PR.unit_cost(dict(SPEC))
        four = PR.unit_cost(dict(SPEC, pieces_per_plate=4))
        self.assertLess(four["parts"]["electricity"], one["parts"]["electricity"])
        self.assertEqual(four["parts"]["filament"], one["parts"]["filament"])     # grams are per piece

    def test_missing_and_invalid_inputs(self):
        c = PR.unit_cost(dict(SPEC, labour_rate_hour=None))
        self.assertEqual((c["total"], c["missing"]), (None, ["labour_rate_hour"]))
        with self.assertRaises(F.Rejected):
            PR.unit_cost(dict(SPEC, failure_rate=0.95))
        self.add_gift("G-1")
        with self.assertRaises(F.Rejected):
            self.prod.spec_set("G-1", OWNER_ACTOR, filament_g=-1)
        with self.assertRaises(F.Rejected):
            self.prod.spec_set("G-1", OWNER_ACTOR, colour="red")
        with self.assertRaises(F.Rejected):
            self.prod.spec_set("NO-SUCH", OWNER_ACTOR, filament_g=10)
        self.assertEqual(self.prod.cost("NO-SPEC")["total"], None)

    def test_apply_cost_needs_verified_spec_and_redrafts(self):
        self.add_gift("G-1")
        self.prod.spec_set("G-1", OWNER_ACTOR, **SPEC)
        out = self.prod.apply_cost_to_inventory("G-1", OWNER_ACTOR)
        self.assertEqual((out["unit_cost"], out["verified"]), (4.28, False))
        g = self.inv.gift("G-1")
        self.assertEqual((g["status"], g["cost_verified"]), ("draft", 0))      # changed cost -> owner approves again
        self.prod.spec_set("G-1", OWNER_ACTOR, verified=1)
        self.prod.apply_cost_to_inventory("G-1", OWNER_ACTOR)
        self.assertEqual(self.inv.gift("G-1")["cost_verified"], 1)

    def test_capacity_day_week_and_sync(self):
        self.add_gift("G-1")
        self.prod.spec_set("G-1", OWNER_ACTOR, **SPEC)
        self.prod.printer_set("P1", "Printer 1", 10, 6)
        self.prod.printer_set("P2", "Printer 2", 10, 6, active=False)
        cap = self.prod.capacity()
        self.assertEqual((cap["hours_per_day"], cap["hours_per_week"]), (10.0, 60.0))
        self.assertEqual(cap["pieces"]["G-1"], {"per_day": 4, "per_week": 27})
        with self.assertRaises(F.Rejected):
            self.prod.printer_set("P3", "x", 25)
        self.prod.sync_capacity_to_inventory(OWNER_ACTOR)
        self.assertEqual(self.inv.gift("G-1")["capacity_per_week"], 27)

    def test_plan_jobs_reserved_first_and_idempotent(self):
        self.add_gift("G-1", on_hand=0, capacity_per_week=10, min_stock=3)
        self.f._run(lambda db: INV.reserve(db, "G-1", 2, "x", self.clock()))
        jobs = self.prod.plan_jobs()
        self.assertEqual([(j["reason"], j["qty"]) for j in jobs], [("reserved_for_customers", 2), ("min_stock", 3)])
        self.assertEqual(self.prod.plan_jobs(), [])
        self.assertEqual(self.prod.queue()[0]["priority"], 1)

    def test_review_apply_cost_on_active_gift_keeps_verified_flag(self):
        self.add_gift("G-A", on_hand=2)                                       # active
        self.prod.spec_set("G-A", OWNER_ACTOR, verified=1, filament_g=38, filament_price_kg=22.0, print_minutes=95, printer_watts=120,
                           electricity_kwh=0.3, labour_minutes=6, labour_rate_hour=20.0, packaging=0.45, failure_rate=0.08)
        self.prod.apply_cost_to_inventory("G-A", OWNER_ACTOR)
        g = self.inv.gift("G-A")
        self.assertEqual((g["status"], g["cost_verified"]), ("draft", 1))   # owner approves again, cost is verified
        self.assertEqual(self.inv.gift_activate("G-A", OWNER_ACTOR), "active")
        self.inv.gift_upsert("staff:2", sku="G-A", unit_cost=g["unit_cost"])   # same value: no needless re-approval
        self.assertEqual(self.inv.gift("G-A")["status"], "active")

    def test_review_job_input_validation(self):
        self.add_gift("G-BUY", on_hand=2, made_in_house=0)
        for args in (("G-NOPE", 1), ("G-BUY", 1), ("G-BUY", "x"), ("G-BUY", 0)):
            with self.assertRaises(F.Rejected):
                self.prod.job_add(args[0], args[1], "staff:2")

    def test_job_flow_qc_and_scrap(self):
        self.add_gift("G-1", on_hand=0, capacity_per_week=10)
        self.prod.spec_set("G-1", OWNER_ACTOR, **SPEC)
        self.prod.printer_set("P1", "Printer 1", 10)
        j = self.prod.job_add("G-1", 5, "staff:3")
        with self.assertRaises(F.Rejected):
            self.prod.job_start(j, "NOPE", "staff:3")
        with self.assertRaises(F.Rejected):
            self.prod.qc_record(j, 5, 0, "staff:3")                               # not printed yet
        self.prod.job_start(j, "P1", "staff:3")
        j2 = self.prod.job_add("G-1", 1, "staff:3")
        with self.assertRaises(F.Rejected) as e:
            self.prod.job_start(j2, "P1", "staff:3")
        self.assertEqual(e.exception.code, "printer_busy")
        self.prod.job_printed(j, "staff:3")
        with self.assertRaises(F.Rejected):
            self.prod.qc_record(j, 3, 1, "staff:3")                               # 3 + 1 != 5
        with self.assertRaises(F.Rejected):
            self.prod.qc_record(j, 4, 1, "staff:3", defects=["melted"])
        out = self.prod.qc_record(j, 4, 1, "staff:3", defects=["warping"])
        self.assertEqual((out["stocked"], out["scrap"]), (4, 1))
        self.assertAlmostEqual(out["scrap_cost"], 1.15, places=2)
        self.assertEqual(self.inv.gift("G-1")["on_hand"], 4)
        with self.assertRaises(F.Rejected):
            self.prod.qc_record(j, 4, 1, "staff:3")                               # QC only once
        s = self.prod.qc_summary()
        self.assertEqual((s["passed"], s["failed"], s["failure_rate"], s["defects"]), (4, 1, 0.2, {"warping": 1}))


# ============================================================================ Ritual Collection
class CollectionV83(V83):
    def test_drafts_need_image_and_verified_gift(self):
        self.assertEqual(C.seed_drafts(self.col), 8)
        with self.assertRaises(F.Rejected) as e:
            self.col.piece_activate("RC1-SERUM", OWNER_ACTOR)
        self.assertIn("image", str(e.exception.args))
        self.assertEqual(self.col.view(1)["pieces"], [])                       # drafts never shown to customers
        with self.assertRaises(F.Rejected):
            self.col.piece_upsert("staff:2", code="X", name="Bad", module_type="toaster")
        with self.assertRaises(F.Rejected):
            self.col.piece_upsert("staff:2", code="X", name="Big", module_type="base", w=9)

    def test_shape_change_returns_to_draft(self):
        self.piece()
        self.assertEqual(self.col.piece_upsert("staff:2", code="RC1-CREAM", w=1), "draft")

    def test_unlock_offers_and_needs_consent(self):
        self.piece(unlock_spend=100.0)
        self.full_member(1)                                                     # $120
        self.assertEqual(self.col.evaluate(1)["offered"], 1)
        self.assertEqual(self.owned(1), {"RC1-CREAM": "offered"})
        self.assertEqual(self.inv.gift("G-CREAM")["reserved"], 0)               # nothing reserved without consent
        with self.assertRaises(F.Rejected):
            self.col.accept(2, "RC1-CREAM")
        self.assertEqual(self.col.accept(1, "RC1-CREAM")["status"], "reserved")
        self.assertEqual(self.inv.gift("G-CREAM")["reserved"], 1)
        with self.assertRaises(F.Rejected):
            self.col.accept(1, "RC1-CREAM")                                     # twice
        self.assertEqual(self.col.evaluate(1)["offered"], 0)                   # never offered again

    def test_accept_without_stock_waits(self):
        self.piece(unlock_spend=100.0, on_hand=1, made_in_house=0, capacity_per_week=0)
        self.inv.record_stock("G-CREAM", -1, OWNER_ACTOR, kind="adjust")       # the last piece was counted out
        self.full_member(1)
        self.col.evaluate(1)
        self.assertEqual(self.col.accept(1, "RC1-CREAM"), {"status": "offered", "waiting": "sold_out"})

    def test_refund_withdraws_and_requalify_offers_again(self):
        self.piece(unlock_spend=200.0)
        self.full_member(1)
        o, _ = self.buy(1, 100.0)
        self.col.evaluate(1)
        self.col.accept(1, "RC1-CREAM")
        self.f.refund_created(refund(o["id"], 100.0))
        self.col.on_order_reduced(o["id"])
        self.assertEqual(self.owned(1)["RC1-CREAM"], "withdrawn")
        self.assertEqual(self.inv.gift("G-CREAM")["reserved"], 0)
        self.buy(1, 100.0)
        self.col.evaluate(1)
        self.assertEqual(self.owned(1)["RC1-CREAM"], "offered")

    def test_attach_ship_and_cancel(self):
        self.piece(unlock_spend=100.0)
        self.full_member(1)
        self.col.evaluate(1)
        self.col.accept(1, "RC1-CREAM")
        self.oid += 1
        o = order(self.oid, 1, [line(30.0)])
        self.f.order_paid(o)
        self.assertEqual(self.col.on_order_paid(o)["attached"], 1)
        self.assertEqual(self.col.on_order_paid(o)["attached"], 0)             # duplicate delivery
        self.f.order_cancelled({"id": o["id"]})
        self.col.on_order_reduced(o["id"])
        self.assertEqual(self.owned(1)["RC1-CREAM"], "reserved")
        self.oid += 1
        o2 = order(self.oid, 1, [line(30.0)])
        self.f.order_paid(o2)
        self.col.on_order_paid(o2)
        self.col.mark_shipped(1, "RC1-CREAM", "staff:3")
        self.assertEqual(self.inv.gift("G-CREAM")["distributed"], 1)
        self.assertEqual(self.col.view(1)["pieces"][0]["state"], "owned")

    def test_non_member_gets_nothing(self):
        self.piece(unlock_spend=10.0)
        self.buy(9, 300.0)
        self.assertEqual(self.col.evaluate(9)["offered"], 0)

    def test_concurrent_accepts_reserve_once(self):
        self.piece(unlock_spend=100.0)
        self.full_member(1)
        self.col.evaluate(1)
        res = []

        def go():
            try:
                res.append(self.col.accept(1, "RC1-CREAM")["status"])
            except F.Rejected as e:
                res.append(e.code)
        ts = [threading.Thread(target=go) for _ in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(res).count("reserved"), 1)
        self.assertEqual(self.inv.gift("G-CREAM")["reserved"], 1)

    def test_view_states_and_remaining(self):
        self.piece("RC1-A", "G-A", unlock_spend=100.0)
        self.piece("RC1-B", "G-B", unlock_spend=500.0)
        self.piece("RC1-C", "G-C", in_mystery_box=1)
        self.full_member(1)
        self.col.evaluate(1)
        v = {p["code"]: p for p in self.col.view(1)["pieces"]}
        self.assertEqual((v["RC1-A"]["state"], v["RC1-B"]["state"], v["RC1-B"]["remaining"], v["RC1-C"]["how"]),
                         ("offered", "locked", 380.0, "mystery_box"))

    def test_layout_validation(self):
        sizes = {"A": (2, 2), "B": (1, 2)}
        self.assertIsNone(C.Collection.validate_layout([{"code": "A", "x": 0, "y": 0}, {"code": "B", "x": 2, "y": 0}], sizes))
        self.assertEqual(C.Collection.validate_layout([{"code": "A", "x": 0, "y": 0}, {"code": "B", "x": 1, "y": 0}], sizes), "overlap:B")
        self.assertEqual(C.Collection.validate_layout([{"code": "A", "x": 5, "y": 0}], sizes), "outside_tray:A")
        self.assertEqual(C.Collection.validate_layout([{"code": "B", "x": 0, "y": 3, "rot": 90}], sizes), None)    # rotated fits
        self.assertEqual(C.Collection.validate_layout([{"code": "B", "x": 0, "y": 3}], sizes), "outside_tray:B")
        self.assertEqual(C.Collection.validate_layout([{"code": "Z", "x": 0, "y": 0}], sizes), "unknown_or_not_owned:Z")
        self.assertEqual(C.Collection.validate_layout([{"code": "A", "x": 0, "y": 0}, {"code": "A", "x": 3, "y": 0}], sizes), "duplicate:A")

    def test_save_layout_only_owned_pieces(self):
        self.piece(unlock_spend=100.0)
        self.full_member(1)
        self.col.evaluate(1)
        with self.assertRaises(F.Rejected):
            self.col.save_layout(1, [{"code": "RC1-CREAM", "x": 0, "y": 0}])     # only offered, not accepted
        self.col.accept(1, "RC1-CREAM")
        self.assertEqual(self.col.save_layout(1, [{"code": "RC1-CREAM", "x": 4, "y": 2, "rot": 450}])[0]["rot"], 90)
        with self.assertRaises(F.Rejected):
            self.col.save_layout(1, "not a list")

    def test_admin_grant_owner_only_and_once(self):
        self.piece()
        self.full_member(1)
        with self.assertRaises(F.Rejected):
            self.col.admin_grant(1, "RC1-CREAM", "staff:2", role="fulfilment")
        self.col.admin_grant(1, "RC1-CREAM", OWNER_ACTOR, role="owner")
        with self.assertRaises(F.Rejected):
            self.col.admin_grant(1, "RC1-CREAM", OWNER_ACTOR, role="owner")

    def test_review_gift_change_blocked_while_reserved(self):
        self.piece(unlock_spend=100.0)
        self.add_gift("G-NEW", on_hand=3)
        self.full_member(1)
        self.col.evaluate(1)
        self.col.accept(1, "RC1-CREAM")
        with self.assertRaises(F.Rejected) as e:
            self.col.piece_upsert("staff:2", code="RC1-CREAM", gift_sku="G-NEW")
        self.assertEqual(e.exception.code, "piece_in_use")
        with self.assertRaises(F.Rejected):
            self.col.piece_upsert("staff:2", code="RC1-X", name="X", module_type="base", w="wide", h=1)

    def test_review_withdrawn_attached_piece_removed_from_order(self):
        self.piece(unlock_spend=200.0)
        self.full_member(1)
        o, _ = self.buy(1, 100.0)
        self.col.evaluate(1)
        self.col.accept(1, "RC1-CREAM")
        o2, _ = self.buy(1, 60.0)
        self.col.on_order_paid(o2)
        self.assertEqual(self.owned(1)["RC1-CREAM"], "attached")
        self.f.refund_created(refund(o["id"], 100.0))
        self.col.on_order_reduced(o["id"])
        self.assertEqual(self.owned(1)["RC1-CREAM"], "withdrawn")
        self.assertEqual(self.outbox("fulfilment_remove_gift")[-1]["order_id"], str(o2["id"]))
        self.assertEqual(self.inv.gift("G-CREAM")["reserved"], 0)

    def test_true_cost(self):
        self.piece()
        c = self.col.true_cost("RC1-CREAM")
        self.assertEqual((c["total"], c["verified"]), (3.0, True))


# ============================================================================ Mystery box x Collection
class MysteryBoxV83(V83):
    def setUp(self):
        super().setUp()
        self.gift_setting(50)
        self.piece("RC1-LIP", "G-LIP", in_mystery_box=1)
        self.piece("RC1-BRUSH", "G-BRUSH", in_mystery_box=1)
        self.items = [{"sku": "G-LIP", "name": "Lipstick Column", "unit_cost": 3.0, "stock": 5},
                      {"sku": "G-BRUSH", "name": "Brush Cup", "unit_cost": 3.0, "stock": 5}]

    def test_box_never_gives_a_piece_twice(self):
        self.full_member(1)
        k = self.campaign(kind="collection_gift", items=self.items, title="Jan box")
        first = self.r.claim(1, k)
        got = set(self.owned(1))
        self.assertEqual(len(got), 1)
        o, _ = self.buy(1, 120.0)                                             # the box ships with a January order
        self.assertEqual(self.owned(1)[first["code"]], "attached")
        self.next_month()
        self.buy(1, 120.0)
        self.r.monthly_rollover()
        self.assertEqual(self.owned(1)[first["code"]], "attached")           # kept: it is in a parcel
        k2 = self.campaign(kind="collection_gift", items=self.items, title="Feb box")
        self.r.claim(1, k2)
        self.assertEqual(set(self.owned(1)), {"RC1-LIP", "RC1-BRUSH"})      # the other piece, not a duplicate
        self.buy(1, 120.0)                                                    # the February box ships too
        self.next_month()
        self.buy(1, 120.0)
        k3 = self.campaign(kind="collection_gift", items=self.items, title="Mar box")
        with self.assertRaises(F.Rejected):
            self.r.claim(1, k3)                                               # owns both: nothing left to give
        self.assertTrue(first)

    def test_box_piece_ships_once_with_real_cost(self):
        self.full_member(1)
        k = self.campaign(kind="collection_gift", items=self.items, title="Jan box")
        c = self.r.claim(1, k)
        self.buy(1, 120.0)
        with self.assertRaises(F.Rejected) as e:
            self.col.mark_shipped(1, c["code"], "staff:2")                    # box pieces ship through the reward
        self.assertEqual(e.exception.code, "ship_via_reward")
        sku = self.q("SELECT item FROM reward_claims WHERE id=?", (c["claim_id"],))[0][0]
        before = self.inv.gift(sku)
        out = self.r.gift_shipped(c["claim_id"], "staff:2")
        self.assertEqual(out["status"], "used")
        self.assertEqual(self.owned(1)[c["code"]], "shipped")
        after = self.inv.gift(sku)
        self.assertEqual((after["on_hand"], after["reserved"]), (before["on_hand"] - 1, before["reserved"] - 1))
        with self.assertRaises(F.Rejected):
            self.r.gift_shipped(c["claim_id"], "staff:2")                     # never twice
        self.assertEqual(self.inv.gift(sku)["on_hand"], after["on_hand"])

    def test_unattached_reward_cannot_be_marked_shipped(self):
        self.full_member(1)
        k = self.campaign(kind="collection_gift", items=self.items, title="Jan box")
        c = self.r.claim(1, k)
        with self.assertRaises(F.Rejected):
            self.r.gift_shipped(c["claim_id"], "staff:2")

    def test_cancelled_order_puts_box_piece_back(self):
        self.full_member(1)
        k = self.campaign(kind="collection_gift", items=self.items, title="Jan box")
        code = self.r.claim(1, k)["code"]
        o, _ = self.buy(1, 120.0)
        self.assertEqual(self.owned(1)[code], "attached")
        self.f.order_cancelled({"id": o["id"]})
        self.r.on_order_reduced(o["id"])
        self.assertEqual(self.owned(1)[code], "reserved")                    # month still open: waits for the next order
        self.next_month()
        self.r.monthly_rollover()
        self.assertEqual(self.owned(1), {})                                   # month ended unused: released

    def test_unused_box_piece_released_at_month_end(self):
        self.full_member(1)
        k = self.campaign(kind="collection_gift", items=self.items, title="Jan box")
        self.r.claim(1, k)
        self.assertEqual(len(self.owned(1)), 1)
        self.next_month()
        self.r.monthly_rollover()
        self.assertEqual(self.owned(1), {})                                   # expired unused -> can be won again
        self.assertEqual(self.inv.gift("G-LIP")["reserved"] + self.inv.gift("G-BRUSH")["reserved"], 0)

    def test_declined_piece_can_be_won_in_box(self):
        self.full_member(1)
        self.col.admin_grant(1, "RC1-LIP", OWNER_ACTOR, role="owner")
        self.col.decline(1, "RC1-LIP")
        k = self.campaign(kind="collection_gift", items=[self.items[0]], title="Jan box")
        self.r.claim(1, k)
        self.assertEqual(self.owned(1)["RC1-LIP"], "reserved")


# ============================================================================ Admin module roles (unauthorised access)
class AdminRolesV83(V83):
    def setUp(self):
        super().setUp()
        self.key, self.secret = "dev-client-id", b"dev-client-secret"
        self.api = F.AdminAPI(self.f, self.key, self.secret, {"101": "owner", "102": "fulfilment", "103": "viewer"},
                              services={"inventory": self.inv, "production": self.prod, "collection": self.col, "rewards": self.r,
                                        "milestones": self.ms, "support": self.sup, "admin": lambda **kw: AD.overview(self.f, self.r, **kw)})

    def tok(self, sub, **over):
        now = self.clock()
        c = {"iss": "https://%s/admin" % self.f.cfg["shop_domain"], "dest": "https://" + self.f.cfg["shop_domain"], "aud": self.key,
             "sub": sub, "exp": now + 60, "nbf": now - 5, "iat": now, "jti": "j-%s-%d" % (sub, now)}
        c.update(over)
        return jwt(c, self.secret)

    def test_roles_enforced_and_audited(self):
        self.add_gift("G-1", activate=False)
        with self.assertRaises(F.Rejected) as e:
            self.api.call(self.tok("103"), "inventory.gift_activate", sku="G-1")
        self.assertEqual(e.exception.code, "forbidden")
        with self.assertRaises(F.Rejected):
            self.api.call(self.tok("102"), "collection.admin_grant", customer_id=1, code="X")
        with self.assertRaises(F.Rejected):
            self.api.call(self.tok("999"), "admin.overview")                   # not on the staff list
        with self.assertRaises(F.Rejected):
            self.api.call(self.tok("101"), "shell.run")                        # unknown service
        with self.assertRaises(F.Rejected):
            self.api.call(self.tok("101", aud="other-app"), "admin.overview")  # token for another app
        with self.assertRaises(F.Rejected):
            self.api.call(self.tok("101", exp=self.clock() - 60), "admin.overview")   # past the 5 s clock leeway
        self.assertEqual(self.api.call(self.tok("101"), "inventory.gift_activate", sku="G-1"), "active")
        self.assertIn("founders", self.api.call(self.tok("103"), "admin.overview"))
        denied = [a for a in self.api.audit_log() if not a["allowed"]]
        self.assertGreaterEqual(len(denied), 5)

    def test_review_bad_arguments_are_refused_and_audited(self):
        with self.assertRaises(F.Rejected) as e:
            self.api.call(self.tok("101"), "production.queue", evil=1)
        self.assertEqual(e.exception.code, "bad_request")
        self.assertEqual(self.api.audit_log()[-1]["allowed"], 0)

    def test_actor_and_role_come_from_token_not_caller(self):
        self.add_gift("G-1", on_hand=0, capacity_per_week=5)
        self.prod.printer_set("P1", "P1", 8)
        j = self.prod.job_add("G-1", 1, "staff:3")
        self.api.call(self.tok("102"), "production.job_start", job_id=j, printer_id="P1", actor="staff:101")
        self.assertEqual(self.prod.queue()[0]["status"], "printing")
        self.assertEqual(self.q("SELECT actor FROM print_jobs_3d WHERE id=?", (j,))[0][0], "staff:102")
        self.api.call(self.tok("102"), "production.job_printed", job_id=j)
        self.api.call(self.tok("102"), "production.qc_record", job_id=j, passed=1, failed=0, inspector="staff:101")
        self.assertEqual(self.q("SELECT inspector FROM qc_records")[0][0], "staff:102")
        self.full_member(1)
        self.piece("RC1-X", "G-X")
        with self.assertRaises(F.Rejected):   # fulfilment cannot claim to be owner by passing role=
            self.api.call(self.tok("102"), "collection.admin_grant", customer_id=1, code="RC1-X", role="owner")
        self.assertEqual(self.api.call(self.tok("101"), "collection.admin_grant", customer_id=1, code="RC1-X", role="fulfilment"), "offered")


# ============================================================================ Shopify sync router
class SyncV83(V83):
    def setUp(self):
        super().setUp()
        self.secret = b"webhook-secret"
        self.gp = GP.GiftPolicy(self.f, self.inv, self.ms, self.r)
        self.sync = SY.SyncRouter(self.f, self.r, self.ms, self.gp, self.col, self.sup)
        self.ms.seed_drafts()
        self.add_gift("G-250", on_hand=5)
        mid = self.ms.define(250, "Gift", OWNER_ACTOR, gift_sku="G-250")
        self.ms.activate(mid, OWNER_ACTOR)
        self.n = 0

    def send(self, topic, payload, wid=None, secret=None, shop=None):
        self.n += 1
        body = json.dumps(payload).encode()
        h = {"X-Shopify-Hmac-Sha256": AP.sign_webhook(body, secret or self.secret), "X-Shopify-Topic": topic,
             "X-Shopify-Shop-Domain": shop or self.f.cfg["shop_domain"], "X-Shopify-Webhook-Id": wid or "wh-%d" % self.n}
        return self.sync.handle(body, h, self.secret)

    def test_bad_hmac_and_wrong_shop(self):
        self.assertEqual(self.send("orders/paid", order(1, 1, [line(120)]), secret=b"wrong")[0], 401)
        self.assertEqual(self.send("orders/paid", order(1, 1, [line(120)]), shop="evil.myshopify.com")[0], 401)
        self.assertEqual(self.q("SELECT COUNT(*) FROM members")[0][0], 0)

    def test_paid_fans_out_and_duplicate_is_ignored(self):
        self.f.phone_verified(1, "+14155550001")
        st, out = self.send("orders/paid", order(1001, 1, [line(260)]), wid="wh-A")
        self.assertEqual(st, 200)
        self.assertEqual(out["milestones"]["earned"], 1)
        self.assertEqual(out["metafields"], "queued")
        before = len(self.outbox("customer_metafields_set"))
        st, out = self.send("orders/paid", order(1001, 1, [line(260)]), wid="wh-A")
        self.assertEqual(out["sync"], "duplicate")
        self.assertEqual(len(self.outbox("customer_metafields_set")), before)
        self.assertEqual(self.sync.metafield_sync("1"), "unchanged")
        mf = self.outbox("customer_metafields_set")[-1]
        self.assertEqual((mf["ardora.lifetime_spend"], mf["customer_id"]), (260.0, "1"))

    def test_refund_flows_to_milestones(self):
        self.f.phone_verified(1, "+14155550001")
        self.send("orders/paid", order(1001, 1, [line(260)]))
        st, out = self.send("refunds/create", refund(1001, 100.0))
        self.assertEqual(out["milestones"]["revoked"], 1)

    def test_fulfillment_inventory_and_reconcile(self):
        self.f.phone_verified(1, "+14155550001")
        self.send("orders/paid", order(1001, 1, [line(120)]))
        self.assertEqual(self.send("fulfillments/create", {"order_id": 1001, "tracking_url": "https://t.example/1"})[1]["sync"], "shipping_email_queued")
        self.assertEqual(self.send("fulfillments/create", {"order_id": 9})[1]["sync"], "unknown_order")
        self.send("inventory_levels/update", {"inventory_item_id": 77, "sku": "G-250", "available": 2})
        rec = {r["sku"]: r for r in SY.inventory_reconcile(self.f)}
        self.assertEqual(rec["G-250"]["issue"], "mismatch")

    def test_review_failed_processing_is_retried(self):
        self.f.phone_verified(1, "+14155550001")
        real = self.col.on_order_paid
        self.col.on_order_paid = lambda o: (_ for _ in ()).throw(RuntimeError("db busy"))
        st, _ = self.send("orders/paid", order(1001, 1, [line(120)]), wid="w-1")
        self.assertEqual(st, 500)
        self.col.on_order_paid = real
        st, out = self.send("orders/paid", order(1001, 1, [line(120)]), wid="w-1")    # Shopify retries the same delivery
        self.assertEqual(st, 200)
        self.assertNotEqual(out.get("sync"), "duplicate")
        self.assertIn("collection", out)

    def test_privacy_webhooks(self):
        self.f.phone_verified(1, "+14155550001")
        self.send("orders/paid", order(1001, 1, [line(120)]))
        t = self.sup.open_ticket(1, "other", "My address is 1 Main Street")
        self.assertEqual(self.send("customers/redact", {"customer": {"id": 1}})[1]["privacy"], "redacted")
        self.assertEqual(self.sup.ticket(1, t["number"])["messages"][0]["body"], "[redacted]")
        self.assertEqual(self.send("customers/data_request", {"customer": {"id": 1}})[1]["privacy"], "export_requested")
        self.assertEqual(self.outbox("owner_alert")[-1]["kind"], "privacy_data_request")

    def test_customer_export_complete_and_without_secrets(self):
        self.f.phone_verified(1, "+14155550001")
        self.send("orders/paid", order(1001, 1, [line(120)]))
        self.sup.open_ticket(1, "other", "Hello")
        ex = self.sync.customer_export(1)
        self.assertEqual(ex["membership"][0]["seat_no"], 1)
        self.assertEqual(ex["orders_seen"][0]["order_id"], "1001")
        self.assertEqual(ex["support_messages"][0]["body"], "Hello")
        blob = json.dumps(ex)
        self.assertNotIn("4155550001", blob)                                  # phone never in clear
        self.assertNotIn("phone_hash", blob)
        self.assertNotIn("discount_code", blob)
        self.assertEqual(self.sync.customer_export(2)["membership"], [])   # other customers: nothing

    def test_sku_map_check_reports_only(self):
        variants = [{"sku": s, "variant_id": str(i)} for i, s in enumerate(["S0102", "A5848", "A5857", "A5861", "S0024", "A5817", "A5876", "S0143"])]
        variants += [{"sku": "A5848", "variant_id": "dup"}, {"sku": "OLD-BAKUCHIOL", "variant_id": "x"}]
        out = SY.sku_map_check(variants)
        self.assertEqual((out["missing"], out["duplicates"], out["unknown"], out["changes_made"]), (["S0012"], ["A5848"], ["OLD-BAKUCHIOL"], 0))

    def test_shipping_simulation(self):
        sim = SY.simulate_shipping()
        self.assertTrue(sim["sample_inputs"])
        self.assertFalse(sim["model_final"])
        s = sim["scenarios"]["member_with_monthly_gift"]
        self.assertEqual((s["D_local_single_parcel"]["parcels"], s["B_local_ships_extras"]["parcels"]), (1, 2))
        self.assertIn("double_shipping", s["B_local_ships_extras"]["warnings"])
        self.assertGreater(s["D_local_single_parcel"]["contribution"], s["B_local_ships_extras"]["contribution"])


# ============================================================================ Security scenarios
class SecurityV83(V83):
    def test_activation_number_guessing_locks(self):
        serial = self.join(1)["card"]["serial"]
        self.ship(serial, 1)
        right = self.numbers[serial]
        for i in range(5):
            with self.assertRaises(F.Rejected):
                self.f.activation_start(1, "0%015d" % (i + 1), "+14155550001")
        with self.assertRaises(F.Rejected) as e:
            self.f.activation_start(1, right, "+14155550001")                 # locked even with the right number
        self.assertEqual(e.exception.code, "too_many_attempts")
        self.clock.t += 2 * 3600
        self.f.activation_start(1, right, "+14155550001")

    def test_other_account_cannot_activate_someone_elses_card(self):
        serial = self.join(1)["card"]["serial"]
        self.ship(serial, 1)
        self.join(2)
        with self.assertRaises(F.Rejected):
            self.f.activation_start(2, self.numbers[serial], "+14155550002")

    def test_fake_second_account_same_phone(self):
        self.join(1)
        with self.assertRaises(F.Rejected) as e:
            self.f.phone_verified(2, "+14155550001")
        self.assertEqual(e.exception.code, "phone_in_use")

    def test_reward_codes_unguessable_and_single_customer(self):
        k = self.campaign()
        codes = set()
        for c in range(1, 9):
            self.full_member(c)
            codes.add(self.r.claim(c, k)["code"])
        self.assertEqual(len(codes), 8)
        self.assertTrue(all(re.fullmatch(r"AR-\d{6}-[0-9A-F]{8}", x) for x in codes))
        p = [x for x in self.outbox("discount_code_create") if x.get("kind")][0]   # reward codes (not the Founders 10% code)
        self.assertEqual((p["usage_limit"], p["combines_with"]), (1, {"order": False, "product": False, "shipping": False}))
        code = sorted(codes)[0]
        owner = self.q("SELECT customer_id FROM reward_claims WHERE code=?", (code,))[0][0]
        thief = "1" if owner != "1" else "2"
        self.oid += 1
        o = order(self.oid, int(thief), [line(80)], discount_codes=[{"code": code, "amount": "8"}])
        self.f.order_paid(o)
        self.r.on_order_paid(o)
        self.assertEqual(self.outbox("order_flag_for_review")[-1]["order_id"], str(self.oid))

    def test_app_proxy_tampering(self):
        secret = b"s" * 32
        px = AP.LocalAppProxy(self.f, self.r, AP.FakeSms(), secret, support=self.sup, milestones=self.ms)
        qs = AP.sign_app_proxy({"logged_in_customer_id": "1", "timestamp": str(self.clock())}, secret)
        self.assertEqual(px.handle("/apps/founders/panel", qs.replace("=1", "=2", 1))[0], 401)
        self.assertEqual(px.handle("/apps/founders/panel", AP.sign_app_proxy({"logged_in_customer_id": "", "timestamp": "1"}, secret))[0], 401)

    def test_no_activation_numbers_or_phones_in_clear(self):
        self.full_member(1)
        raw = self.raw_db()
        self.assertNotIn(b"+14155550001", raw)
        self.assertNotIn(b"4155550001", raw)


if __name__ == "__main__":
    unittest.main()


# ============================================================================ Storefront app proxy (collection)
class ProxyV83(V83):
    def setUp(self):
        super().setUp()
        import adapters as A
        self.A = A
        self.secret_p = b"proxy-secret-test"
        self.px = A.LocalAppProxy(self.f, self.r, None, self.secret_p, collection=self.col)
        self.piece(unlock_spend=100.0)
        self.piece("RC1-BRUSH", "G-BRUSH", unlock_spend=100.0, w=1, h=1)

    def call(self, path, cid, body=None, tamper=False):
        qs = self.A.sign_app_proxy({"shop": self.f.cfg["shop_domain"], "logged_in_customer_id": str(cid), "path_prefix": "/apps/founders",
                                "timestamp": str(self.clock())}, self.secret_p)
        if tamper:
            qs = qs.replace("logged_in_customer_id=%s" % cid, "logged_in_customer_id=999")
        return self.px.handle(path, qs, json.dumps(body) if isinstance(body, (dict, list)) else body)

    def test_member_flow_view_accept_layout(self):
        self.full_member(1)
        self.col.evaluate(1)
        st, v = self.call("/apps/founders/collection", 1)
        self.assertEqual(st, 200)
        self.assertEqual({p["code"]: p["state"] for p in v["pieces"]}, {"RC1-CREAM": "offered", "RC1-BRUSH": "offered"})
        self.assertEqual(self.call("/apps/founders/collection/accept", 1, {"code": "RC1-CREAM"}), (200, {"status": "reserved"}))
        st, out = self.call("/apps/founders/collection/layout", 1, {"layout": [{"code": "RC1-CREAM", "x": 0, "y": 0, "rot": 0}]})
        self.assertEqual(st, 200)
        st, out = self.call("/apps/founders/collection/layout", 1, {"layout": [{"code": "RC1-BRUSH", "x": 0, "y": 0}]})
        self.assertEqual((st, out["error"]), (400, "bad_layout"))                # offered, not accepted yet
        self.assertEqual(self.call("/apps/founders/collection/decline", 1, {"code": "RC1-BRUSH"}), (200, {"declined": 1}))

    def test_bad_input_is_a_clean_400(self):
        self.full_member(1)
        for body in ("{not json", "[1,2]", "null"):
            self.assertEqual(self.call("/apps/founders/collection/accept", 1, body)[0], 400)
        for item in ([1], [{"code": "RC1-CREAM", "x": "a", "y": 0}], [{"code": "RC1-CREAM", "x": 0, "y": 0, "rot": 45}]):
            self.assertEqual(self.call("/apps/founders/collection/layout", 1, {"layout": item})[0], 400)
        self.assertEqual(self.call("/apps/founders/collection/layout", 1, {"layout": "x" * 10})[0], 400)

    def test_signature_and_login_required(self):
        self.full_member(1)
        self.assertEqual(self.call("/apps/founders/collection", 1, tamper=True)[0], 401)
        self.assertEqual(self.px.handle("/apps/founders/collection", "shop=x&signature=00")[0], 401)
        st, v = self.call("/apps/founders/collection", 2)                       # a non-member sees locked pieces only
        self.assertEqual(st, 200)
        self.assertTrue(all(p["state"] == "locked" for p in v["pieces"]))

    def test_drafts_hidden_from_customers(self):
        C.seed_drafts(self.col)
        self.full_member(1)
        codes = {p["code"] for p in self.call("/apps/founders/collection", 1)[1]["pieces"]}
        self.assertEqual(codes, {"RC1-CREAM", "RC1-BRUSH"})                     # the 8 drafts stay hidden


# ============================================================================ Admin overview and cost per source
class AdminCostV83(V83):
    def test_overview_has_production_collection_and_no_double_count(self):
        self.gift_setting(50)
        self.piece("RC1-LIP", "G-LIP", in_mystery_box=1)
        self.full_member(1)
        items = [{"sku": "G-LIP", "name": "Lipstick Column", "unit_cost": 3.0, "stock": 5}]
        k = self.campaign(kind="collection_gift", items=items, title="Jan box")
        c = self.r.claim(1, k)
        self.buy(1, 120.0)
        self.r.gift_shipped(c["claim_id"], "staff:2")
        o = AD.overview(self.f, self.r)
        self.assertIn("production", o)
        self.assertEqual(o["collection"]["owned_by_status"], {"shipped": 1})
        self.assertEqual(o["rewards"]["physical_reward_cost"], 3.0)
        self.assertEqual(o["gifts"]["gift_cost_shipped"], 0.0)            # already counted as reward cost
        self.assertEqual(o["profitability"]["total_reward_cost"], 3.0)
        src = {r["source"]: r for r in AD.cost_by_source(self.f)}
        self.assertEqual(src["monthly_reward:collection_gift"]["cost"], 3.0)

    def test_unverified_gift_cost_is_none_not_zero(self):
        self.add_gift("G-U", on_hand=3)
        db = self.f._connect()
        db.execute("UPDATE reward_gifts SET cost_verified=0 WHERE sku='G-U'")
        db.execute("INSERT INTO gift_moves(at,sku,kind,qty,ref,actor) VALUES (?,?,?,?,?,?)", (self.clock(), "G-U", "ship", 1, "milestone:1", "t"))
        db.commit()
        db.close()
        src = {r["source"]: r for r in AD.cost_by_source(self.f)}
        self.assertEqual((src["milestone:G-U"]["cost"], src["milestone:G-U"]["verified"]), (None, False))


class SupportV83(V83):
    def test_collection_piece_ticket_without_order(self):
        import support as SU
        sup = SU.Support(self.f)
        t = sup.open_ticket(1, "collection_piece", "My Brush Cup arrived scratched")
        self.assertRegex(t["number"], r"^ARD-[A-Z0-9]{6}$")
        with self.assertRaises(F.Rejected):
            sup.open_ticket(1, "collection_hack", "x")
