"""Profit Lab tests (V8.7): hand-calculated vectors + properties + scenario book."""
import json
import os
import unittest

import profit
from profit import ProfitError, calculate

HERE = os.path.dirname(os.path.abspath(__file__))
V = json.load(open(os.path.join(HERE, "fixtures", "profit_vectors.json"), encoding="utf-8"))


def build(case):
    lines = V["trio"] if case["lines"] == "trio" else case["lines"]
    o = dict(V["base"])
    o.update(case.get("extra", {}))
    o["lines"] = json.loads(json.dumps(lines))
    return o


def pick(r, key):
    if key.startswith("variable_costs."):
        return r["usd"]["variable_costs"][key.split(".", 1)[1]]
    if key in r.get("usd", {}) and not isinstance(r["usd"][key], dict):
        return r["usd"][key]
    return r[key]


class Vectors(unittest.TestCase):
    def check(self, case):
        with self.subTest(case["id"]):
            if "error" in case:
                with self.assertRaises(ProfitError) as cm:
                    calculate(build(case))
                self.assertEqual(cm.exception.field, case["error"], case["name"])
                return
            r = calculate(build(case))
            for k, want in case["expect"].items():
                self.assertEqual(pick(r, k), want, f"{case['id']} {case['name']}: {k}")

    def test_normal_cases(self):
        self.assertGreaterEqual(len(V["normal"]), 12)
        for c in V["normal"]:
            self.check(c)

    def test_edge_cases(self):
        self.assertGreaterEqual(len(V["edge"]), 12)
        for c in V["edge"]:
            self.check(c)

    def test_monthly(self):
        trio = build({"lines": "trio"})
        for m in V["monthly"]:
            with self.subTest(m["id"]):
                r = profit.monthly(trio, m["orders"], founders_already=m["founders_already"], gift_tiers=V["tiers"])
                for k, want in m["expect"].items():
                    self.assertEqual(r[k], want, m["id"] + " " + k)


class Properties(unittest.TestCase):
    def test_every_cost_line_lowers_contribution(self):
        base = calculate(build({"lines": [{"sku": "X", "qty": 1, "price": "100", "unit_cost": "65.70"}]}))["contribution"]
        for field in ("packaging", "duties", "card_cost", "inbound_share", "cac"):
            o = build({"lines": [{"sku": "X", "qty": 1, "price": "100", "unit_cost": "65.70"}], "extra": {field: "1.00"}})
            self.assertEqual(calculate(o)["contribution"], base - 100, field)

    def test_fee_once_per_order_not_per_line(self):
        one = calculate(build({"lines": [{"sku": "X", "qty": 3, "price": "10", "unit_cost": "1"}]}))
        three = calculate(build({"lines": [{"sku": "X", "qty": 1, "price": "10", "unit_cost": "1"},
                                           {"sku": "Y", "qty": 1, "price": "10", "unit_cost": "1"},
                                           {"sku": "Z", "qty": 1, "price": "10", "unit_cost": "1"}]}))
        self.assertEqual(one["payment_fee"], three["payment_fee"])
        self.assertEqual(one["payment_fee"], 87 + 30)

    def test_tax_is_never_revenue(self):
        a = calculate(build({"lines": "trio"}))
        b = calculate(build({"lines": "trio", "extra": {"tax_collected": "9.99"}}))
        self.assertEqual(a["revenue"], b["revenue"])
        self.assertEqual(a["contribution"], b["contribution"])

    def test_sets_are_not_split_into_components(self):
        self.assertIsNone(profit.SET_CONTENTS["S0143"])
        cat = profit.sample_catalog()
        o = profit.order_from(["S0143", "A5817"], cat)
        r = calculate(o)
        self.assertEqual(r["variable_costs"]["product_cost"], 4830 + 1350)

    def test_cost_scenarios(self):
        cat = profit.sample_catalog()
        trio = ["S0102", "A5848", "A5857"]
        c10 = calculate(profit.order_from(trio, cat, V["base"], cost_factor_pct="110"))
        c20 = calculate(profit.order_from(trio, cat, V["base"], cost_factor_pct="120"))
        # 15.70->17.27, 15.80->17.38, 16.60->18.26 = 52.91 ; +20%: 18.84+18.96+19.92 = 57.72
        self.assertEqual(c10["variable_costs"]["product_cost"], 5291)
        self.assertEqual(c20["variable_costs"]["product_cost"], 5772)
        pro = calculate(profit.order_from(trio, cat, V["base"], cost_discount_pct="15"))
        # 15.70-2.36=13.34 (2.355 rounds up), 15.80-2.37=13.43, 16.60-2.49=14.11 -> 40.88
        self.assertEqual(pro["variable_costs"]["product_cost"], 4088)

    def test_min_basket_is_minimal(self):
        b = profit.min_basket_for_gift("4.00", "47.157")
        self.assertIsNotNone(b)
        cents = profit.money(b)

        def ok(x):
            p = profit
            contrib = x - p.of_pct(x, 47157) - (p.of_pct(x, 2900) + 30) - 1015 - 400
            return contrib >= p.of_pct(x, 30000)
        self.assertTrue(ok(cents))
        self.assertFalse(ok(cents - 1))

    def test_scenario_book_runs(self):
        book = profit.scenario_book()
        names = [r["name"] for r in book["rows"]]
        self.assertTrue(any("$99.99" in n for n in names))
        self.assertEqual(len(book["monthly"]), 4)
        self.assertTrue(all(r["status"] != "rejected" for r in book["rows"]))
        self.assertIn("Not invoices", book["warning"])

    def test_bad_inputs(self):
        for bad in (None, "1e999", "nan", "inf", True, "abc"):
            with self.assertRaises(ProfitError):
                profit.money(bad)
        with self.assertRaises(ProfitError):
            calculate({"lines": []})
        with self.assertRaises(ProfitError):
            calculate([])


if __name__ == "__main__":
    unittest.main()
