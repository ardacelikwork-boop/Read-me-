"""V8.9 tests: Local Inventory (own physical stock, kept apart from Selfnamed). Synthetic data only.
Run: python3 -m unittest -v test_v89"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import admin_server as AS
import localinv as L
import opsadmin as O

SHOP = "ardora-dev.myshopify.com"
T0 = 1797696000  # 2026-12-19 16:00 UTC = 08:00 Los Angeles
HERE = os.path.dirname(os.path.abspath(__file__))


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class AutoId:
    """V9.0: every change needs a request_id. These older tests make each call a new request."""

    def __init__(self, li):
        self.li, self.n = li, 0

    def rid(self):
        self.n += 1
        return f"v89-test-{self.n:05d}"

    def __getattr__(self, name):
        fn = getattr(self.li, name)
        if name == "update_item":
            return lambda *a: fn(*a, request_id=self.rid())
        if name in ("create_item", "create_sale", "adjust", "sale_action"):
            return lambda *a: fn(*a[:-1], dict(a[-1], request_id=self.rid()))
        return fn


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "ops.db")
        self.clock = Clock(T0)
        self.s = O.OpsStore(self.path, SHOP, clock=self.clock)
        self.owner = self.s.bootstrap_owner()
        self.op = self.s.add_staff(self.owner, "operator-one", "operator")
        self.viewer = self.s.add_staff(self.owner, "viewer-one", "viewer")
        self.s.seed_catalog(self.owner)
        self.li = AutoId(L.LocalInventory(self.s))
        self.li.seed_demo(self.owner)

    def item(self, sku):
        return next(i for i in self.li.items(self.owner) if i["sku"] == sku)

    def ver(self, sku):
        return self.item(sku)["version"]

    def sale(self, token=None, **kw):
        body = {"lines": [{"sku": "L-A5857", "qty": 1}], "delivery": {"method": "pickup"}, "payment": "cash"}
        body.update(kw)
        return self.li.create_sale(token or self.op, body)

    def code(self, fn, *a, **kw):
        with self.assertRaises(O.OpsError) as cm:
            fn(*a, **kw)
        return cm.exception.code

    def raw(self, sql, args=()):
        db = sqlite3.connect(self.path)
        try:
            return db.execute(sql, args).fetchall()
        finally:
            db.close()


class Separation(Base):
    def test_selfnamed_skus_refused_everywhere(self):
        for sku in ("A5857", "a5857", "S0102", " S0024 "):
            self.assertEqual(self.code(self.li.create_item, self.owner, {"sku": sku, "name": "x", "unit_cost": "1", "price": "2"}),
                             "selfnamed_sku_refused")
        self.assertEqual(self.code(self.sale, None, lines=[{"sku": "A5861", "qty": 1}]), "selfnamed_sku_refused")
        self.assertEqual(self.code(self.li.adjust, self.owner, "A5857", {"kind": "receive", "qty": 1, "expected_version": 1}),
                         "selfnamed_sku_refused")

    def test_non_prefixed_skus_refused(self):
        for sku in ("XYZ1", "L-", "l_bad", "L-" + "X" * 21, "L-ä"):
            self.assertEqual(self.code(self.li.create_item, self.owner, {"sku": sku, "name": "x", "unit_cost": "1", "price": "2"}),
                             "not_local_sku", sku)

    def test_database_refuses_non_local_rows(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.raw("INSERT INTO li_items(shop,sku,name,unit_cost,price,low_stock,on_hand,version,created_at,updated_at,pos) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (SHOP, "A5857", "x", 1, 2, 0, 0, 1, 0, 0, 9))

    def test_selfnamed_catalog_untouched_by_local_flows(self):
        before = self.raw("SELECT * FROM ops_products ORDER BY sku")
        self.sale(complete=True)
        self.li.adjust(self.owner, "L-A5861", {"kind": "receive", "qty": 5, "expected_version": self.ver("L-A5861")})
        self.li.report(self.owner, "month", "2026-12")
        self.assertEqual(before, self.raw("SELECT * FROM ops_products ORDER BY sku"))
        chk = self.li.check(self.owner)
        self.assertTrue(chk["separate"])
        self.assertEqual(chk["overlap_with_selfnamed"], [])
        self.assertEqual(chk["selfnamed_skus_known"], 9)


class Stock(Base):
    def test_receive_updates_weighted_average_cost(self):
        it = self.li.adjust(self.op, "L-A5857", {"kind": "receive", "qty": 3, "unit_cost": "14.50", "expected_version": 1})
        self.assertEqual(it["item"]["on_hand"], 12)
        self.assertEqual(it["item"]["unit_cost"], "17.20")  # (9*18.10 + 3*14.50) / 12

    def test_decrease_needs_known_reason_and_enough_stock(self):
        self.assertEqual(self.code(self.li.adjust, self.op, "L-A5857", {"kind": "decrease", "qty": 1, "reason": "nope",
                                                                         "expected_version": 1}), "invalid_value")
        self.assertEqual(self.code(self.li.adjust, self.op, "L-A5857", {"kind": "decrease", "qty": 99, "reason": "lost",
                                                                         "expected_version": 1}), "insufficient_stock")
        r = self.li.adjust(self.op, "L-A5857", {"kind": "decrease", "qty": 2, "reason": "damaged", "expected_version": 1})
        self.assertEqual(r["item"]["on_hand"], 7)

    def test_correct_is_owner_only_with_reason(self):
        self.assertEqual(self.code(self.li.adjust, self.op, "L-A5857", {"kind": "correct", "counted": 5, "reason": "count",
                                                                         "expected_version": 1}), "forbidden")
        self.assertEqual(self.code(self.li.adjust, self.owner, "L-A5857", {"kind": "correct", "counted": 5,
                                                                            "expected_version": 1}), "invalid_value")
        r = self.li.adjust(self.owner, "L-A5857", {"kind": "correct", "counted": 5, "reason": "monthly count", "expected_version": 1})
        self.assertEqual(r["item"]["on_hand"], 5)
        self.assertEqual(self.li.movements(self.owner, "L-A5857")[0]["qty"], -4)

    def test_stale_version_refused(self):
        self.assertEqual(self.code(self.li.adjust, self.op, "L-A5857", {"kind": "receive", "qty": 1, "expected_version": 7}), "stale")

    def test_low_stock_alert(self):
        self.assertEqual(self.li.summary(self.owner)["low_stock"], [])
        self.li.adjust(self.op, "L-A5861", {"kind": "decrease", "qty": 5, "reason": "tester", "expected_version": 1})
        low = self.li.summary(self.owner)["low_stock"]
        self.assertEqual([x["sku"] for x in low], ["L-A5861"])
        self.assertTrue(self.item("L-A5861")["low"])

    def test_viewer_reads_but_cannot_write(self):
        self.assertEqual(len(self.li.items(self.viewer)), 3)
        self.assertEqual(self.code(self.li.adjust, self.viewer, "L-A5857", {"kind": "receive", "qty": 1, "expected_version": 1}),
                         "forbidden")
        self.assertEqual(self.code(self.sale, self.viewer), "forbidden")

    def test_unit_cost_change_owner_only(self):
        self.assertEqual(self.code(self.li.update_item, self.op, "L-A5857", {"unit_cost": "1.00"}, 1), "forbidden")
        self.li.update_item(self.op, "L-A5857", {"price": "38.00", "low_stock": 4}, 1)
        self.assertEqual(self.item("L-A5857")["price"], "38.00")

    def test_movements_append_only(self):
        for sql in ("UPDATE li_movements SET qty=0", "DELETE FROM li_movements"):
            with self.assertRaises(sqlite3.DatabaseError):
                self.raw(sql)
        self.assertEqual(len(self.li.movements(self.owner)), 3)

    def test_notes_and_reasons_redacted(self):
        self.li.adjust(self.op, "L-A5857", {"kind": "decrease", "qty": 1, "reason": "gift", "note": "for ana@example.com 714-555-0101",
                                            "expected_version": 1})
        m = self.li.movements(self.owner, "L-A5857")[0]
        self.assertNotIn("ana@example.com", json.dumps(m))
        self.assertNotIn("714-555-0101", json.dumps(m))
        s = self.sale(note="call 714-555-0101")
        self.assertNotIn("714-555-0101", json.dumps(s))


class Sales(Base):
    def test_completion_deducts_stock_and_records_movement(self):
        s = self.sale(lines=[{"sku": "L-A5857", "qty": 2}, {"sku": "L-A5861", "qty": 1}], complete=True)
        self.assertEqual(s["status"], "completed")
        self.assertEqual((self.item("L-A5857")["on_hand"], self.item("L-A5861")["on_hand"]), (7, 7))
        self.assertEqual(self.li.movements(self.owner, "L-A5857")[0]["ref"], s["id"])

    def test_open_sale_does_not_touch_stock_until_completed(self):
        s = self.sale()
        self.assertEqual(self.item("L-A5857")["on_hand"], 9)
        self.li.sale_action(self.op, s["id"], "complete", {"expected_version": 1})
        self.assertEqual(self.item("L-A5857")["on_hand"], 8)
        self.assertEqual(self.code(self.li.sale_action, self.op, s["id"], "complete", {"expected_version": 2}), "invalid_state")

    def test_insufficient_stock_is_all_or_nothing(self):
        self.assertEqual(self.code(self.sale, None, lines=[{"sku": "L-A5857", "qty": 1}, {"sku": "L-A5861", "qty": 50}],
                                   complete=True), "insufficient_stock")
        self.assertEqual((self.item("L-A5857")["on_hand"], self.item("L-A5861")["on_hand"]), (9, 8))
        self.assertEqual(self.li.sales(self.owner), [])
        self.assertEqual(self.sale()["id"], "LS-000001")  # failed attempt used no number

    def test_hand_delivery_profit_hand_checked(self):
        s = self.sale(lines=[{"sku": "L-A5857", "qty": 2}, {"sku": "L-A5861", "qty": 1}], delivery={"method": "hand", "miles": "8"},
                      payment="card", complete=True)
        # 104.00 - cogs (2*18.10 + 15.60 = 51.80) - card 2.6%+10c (2.80) - packaging 1.50 - 8 mi * 72.5c (5.80) = 42.10
        self.assertEqual((s["delivery"]["cost"], s["payment"]["fee"], s["cogs"], s["profit"]), ("5.80", "2.80", "51.80", "42.10"))

    def test_uber_needs_cost_and_pickup_has_none(self):
        self.assertEqual(self.code(self.sale, None, delivery={"method": "uber"}), "invalid_value")
        self.assertEqual(self.code(self.sale, None, delivery={"method": "pickup", "cost": "3.00"}), "invalid_value")
        self.assertEqual(self.code(self.sale, None, delivery={"method": "drone"}), "invalid_value")
        s = self.sale(delivery={"method": "uber", "cost": "13.00", "fee": "5.00"}, payment="link", tax="2.48", complete=True)
        # fee base = 36 + 5 + 2.48 = 43.48 -> 2.9% + 30c = 1.56; profit = 36 + 5 - 18.10 - 1.56 - 1.50 - 13 = 6.84
        self.assertEqual((s["payment"]["fee"], s["profit"]), ("1.56", "6.84"))

    def test_duplicate_ref_refused(self):
        self.sale(ref="IG-0001")
        self.assertEqual(self.code(self.sale, None, ref="IG-0001"), "duplicate_ref")

    def test_cancel_and_refund_rules(self):
        s = self.sale()
        self.li.sale_action(self.op, s["id"], "cancel", {"expected_version": 1})
        self.assertEqual(self.item("L-A5857")["on_hand"], 9)
        c = self.sale(complete=True)
        self.assertEqual(self.code(self.li.sale_action, self.op, c["id"], "refund", {"expected_version": 1, "restock": True,
                                                                                    "reason": "x"}), "forbidden")
        self.assertEqual(self.code(self.li.sale_action, self.owner, c["id"], "cancel", {"expected_version": 1}), "invalid_state")
        self.assertEqual(self.code(self.li.sale_action, self.owner, c["id"], "refund", {"expected_version": 1, "restock": "yes",
                                                                                       "reason": "x"}), "invalid_value")
        r = self.li.sale_action(self.owner, c["id"], "refund", {"expected_version": 1, "restock": True, "reason": "unopened"})
        self.assertEqual((r["status"], self.item("L-A5857")["on_hand"]), ("refunded", 9))
        c2 = self.sale(complete=True)
        self.li.sale_action(self.owner, c2["id"], "refund", {"expected_version": 1, "restock": False, "reason": "opened"})
        self.assertEqual(self.item("L-A5857")["on_hand"], 8)

    def test_quote_writes_nothing(self):
        before = (self.raw("SELECT COUNT(*) FROM li_sales"), self.raw("SELECT COUNT(*) FROM li_movements"), self.li.items(self.owner))
        q = self.li.quote(self.viewer, {"lines": [{"sku": "L-A5857", "qty": 50}], "delivery": {"method": "pickup"}, "payment": "cash"})
        self.assertEqual((q["status"], q["stock_ok"]), ("quote", False))
        after = (self.raw("SELECT COUNT(*) FROM li_sales"), self.raw("SELECT COUNT(*) FROM li_movements"), self.li.items(self.owner))
        self.assertEqual(before, after)

    def test_inactive_item_cannot_be_sold(self):
        self.li.update_item(self.owner, "L-A5857", {"active": False}, 1)
        self.assertEqual(self.code(self.sale, None, complete=True), "inactive")

    def test_refusals_are_audited(self):
        self.code(self.li.adjust, self.viewer, "L-A5857", {"kind": "receive", "qty": 1, "expected_version": 1})
        acts = [(a["action"], a["allowed"]) for a in self.s.audit_log(self.owner)]
        self.assertIn(("local.stock.receive", False), acts)
        self.assertIn(("local.item.create", True), acts)


class Reports(Base):
    def test_fixture_numbers(self):
        out = subprocess.run([sys.executable, os.path.join(HERE, "tools", "local_parity.py"), os.path.join(HERE, "fixtures",
                              "local_vectors.json")], capture_output=True, text=True, check=True)
        sc = json.loads(out.stdout)["scenarios"]
        res = {o["op"] + ":" + str(o["args"].get("date", "")): r for o, r in zip(sc[0]["ops"], sc[0]["results"])}
        day = res["report:2026-12-19"]["ok"]
        self.assertEqual((day["orders"], day["revenue"], day["cogs"], day["payment_fees"], day["delivery_costs"], day["net_profit"]),
                         (3, "173.40", "82.80", "4.24", "18.80", "63.06"))
        self.assertEqual((day["stock_end"]["units"], day["stock_end"]["value_cost"]), (13, "217.20"))
        nxt = res["report:2026-12-20"]["ok"]
        self.assertEqual((nxt["refunds"]["count"], nxt["refunds"]["profit_effect"], nxt["net_profit"]), (1, "-54.00", "-54.00"))
        month = res["report:2026-12"]["ok"]
        self.assertEqual((month["net_revenue"], month["net_profit"]), ("69.40", "9.06"))
        tz = sc[1]["results"]
        self.assertEqual((tz[2]["ok"]["orders"], tz[3]["ok"]["orders"]), (1, 0))  # 23:30 LA counts on Dec 19

    def test_report_validation(self):
        self.assertEqual(self.code(self.li.report, self.owner, "week", "2026-12-19"), "invalid_value")
        for bad in ("2026-13-01", "2026-02-30", "2026-00-10", "1999-12-01"):
            self.assertEqual(self.code(self.li.report, self.owner, "day", bad), "invalid_value", bad)
        self.assertEqual(self.code(self.li.report, self.owner, "month", "2026-13"), "invalid_value")
        self.assertEqual(self.li.report(self.owner, "day", "2028-02-29")["orders"], 0)
        r = self.li.report(self.viewer, "month", "2026-12")
        self.assertEqual((r["orders"], r["stock_end"]["units"]), (0, 25))


class Http(Base):
    def setUp(self):
        super().setUp()
        self.app = AS.App(self.s)

    def test_local_routes(self):
        st, out = self.app.route("GET", "/api/local/summary", {}, self.op, None)
        self.assertEqual((st, out["totals"]["units"]), (200, 25))
        st, s = self.app.route("POST", "/api/local/sales", {}, self.op, {"lines": [{"sku": "L-S0024", "qty": 2}],
                               "delivery": {"method": "pickup"}, "payment": "cash", "complete": True, "request_id": "http-sale-1"})
        self.assertEqual(s["status"], "completed")
        st, it = self.app.route("POST", "/api/local/items/L-S0024/adjust", {}, self.op, {"kind": "receive", "qty": 4, "request_id": "http-adjust-1",
                                "expected_version": self.ver("L-S0024")})
        self.assertEqual(it["item"]["on_hand"], 10)
        st, m = self.app.route("GET", "/api/local/movements", {"sku": ["L-S0024"], "limit": ["5"]}, self.owner, None)
        self.assertEqual([x["kind"] for x in m], ["receive", "sale", "receive"])
        st, rep = self.app.route("GET", "/api/local/report", {"period": ["day"], "date": ["2026-12-19"]}, self.owner, None)
        self.assertEqual(rep["orders"], 1)
        st, ck = self.app.route("GET", "/api/local/check", {}, self.viewer, None)
        self.assertTrue(ck["separate"])
        with self.assertRaises(O.OpsError):
            self.app.route("POST", "/api/local/sales/" + s["id"] + "/refund", {}, self.op, {"expected_version": 1,
                           "restock": True, "reason": "x"})
        with self.assertRaises(O.Unauthorized):
            self.app.route("GET", "/api/local/items", {}, None, None)

    def test_demo_store_seeds_local_stock(self):
        d = tempfile.mkdtemp()
        st, toks = AS.demo_store(d)
        li = L.LocalInventory(st)
        self.assertEqual(li.summary(toks["viewer"])["totals"]["units"], 25)
        self.assertTrue(li.check(toks["owner"])["separate"])


if __name__ == "__main__":
    unittest.main()
