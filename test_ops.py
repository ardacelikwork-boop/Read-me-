"""V8 operations tests. Run: python3 -m unittest -v test_ops.py"""
import unittest

import ops as O

KNOWN = {"selfnamed_shipping": 6.0, "local_shipping": 5.0, "packaging": 0.8, "note_card": 0.5, "metal_card": 9.0,
         "gift": {"TRAY": 3.2}}  # TEST VALUES ONLY, not real supplier prices


class Cost(unittest.TestCase):
    def test_full_breakdown(self):
        r = O.order_cost([("A5857", 2, 26.0), ("S0024", 1, 23.0)], shipping_charged=0, discounts=7.5,
                         extras=["metal_card", "note_card", ("gift", "TRAY")], costs=KNOWN)
        self.assertTrue(r["complete"])
        self.assertEqual(r["revenue"], 67.5)
        self.assertEqual(r["costs"]["products"], 47.8)
        self.assertEqual(r["costs"]["payment_fee"], round(67.5 * 0.029 + 0.30, 2))
        self.assertAlmostEqual(r["contribution_margin"], 67.5 - r["total_cost"], places=2)
        self.assertIn("negative_margin", r["warnings"])  # a card + gift on a small order loses money -> warning

    def test_missing_inputs_are_reported_not_guessed(self):
        r = O.order_cost([("S0102", 1, 24.0)])
        self.assertFalse(r["complete"])
        self.assertIn("selfnamed_shipping", r["missing_inputs"])
        self.assertIn("packaging", r["missing_inputs"])

    def test_double_shipping_flag(self):
        r = O.order_cost([("S0102", 4, 24.0)], extras=["metal_card"], costs=KNOWN, separate_local_shipment=True)
        self.assertIn("double_shipping", r["warnings"])
        self.assertEqual(r["costs"]["local_shipping"], 5.0)

    def test_healthy_order_no_warning(self):
        r = O.order_cost([("S0143", 2, 73.0)], shipping_charged=0, costs=KNOWN)
        self.assertEqual(r["warnings"], [])


class StockTests(unittest.TestCase):
    def setUp(self):
        self.s = O.Stock()
        self.s.add_item("CARD", "Founders metal card", 20, 10, 21, kind="card")
        self.s.add_item("TRAY", "Atelier tray", 5, 3, 10)

    def test_reserve_ship_release(self):
        self.s.reserve("TRAY", 2, "o1")
        self.assertEqual(self.s.available("TRAY"), 3)
        self.s.release("TRAY", 1, "o1")
        self.s.ship("TRAY", 1, "o1")
        self.assertEqual((self.s.items["TRAY"]["on_hand"], self.s.available("TRAY")), (4, 4))
        with self.assertRaises(ValueError):
            self.s.reserve("TRAY", 5)

    def test_alerts_and_suggestions_never_auto_order(self):
        self.s.reserve("TRAY", 2)
        self.assertEqual([a["sku"] for a in self.s.alerts()], ["TRAY"])
        sug = self.s.reorder_suggestions({"CARD": 1.0, "TRAY": 0.5})
        self.assertTrue(sug)
        self.assertTrue(all(x["auto_order"] is False for x in sug))
        card = [x for x in sug if x["sku"] == "CARD"][0]
        self.assertEqual(card["suggested_qty"], 28 - 20)


class Routing(unittest.TestCase):
    def test_selfnamed_only(self):
        self.assertEqual(O.route([("S0102", 1, 24.0)], [])["decision"], "selfnamed_only")

    def test_extras_go_to_manual_review_until_model_chosen(self):
        p = O.route([("S0102", 1, 24.0)], ["metal_card"], costs=KNOWN)
        self.assertEqual(p["decision"], "manual_review")
        self.assertEqual(set(p["options"]), set(O.LOGISTICS_MODELS))
        self.assertIn("double_shipping", p["options"]["B_local_ships_extras"]["estimate"]["warnings"])
        self.assertNotIn("double_shipping", p["options"]["A_selfnamed_stores_gifts"]["estimate"]["warnings"])

    def test_unknown_sku_flagged(self):
        p = O.route([("ZZZ", 1, 10.0)], [])
        self.assertEqual(len(p["unknown_lines"]), 1)


if __name__ == "__main__":
    unittest.main()
