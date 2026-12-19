"""Owner decisions of 2026-12-17, tested with the rule set the service now ships with.
Run: python3 -m unittest -v test_founders_owner.py"""
import os
import tempfile
import unittest

import founders as F
from test_founders import Clock, phone

# Explicit, so the result does not depend on other test modules adjusting DEFAULT_CONFIG.
OWNER = {"min_subtotal": 100.0, "provisional_days": None, "cards_require_final": False, "card_with_first_order": True}


def line(price, qty=1, discount=0.0, gift_card=False):
    li = {"price": "%.2f" % price, "quantity": qty, "gift_card": gift_card}
    if discount:
        li["discount_allocations"] = [{"amount": "%.2f" % discount}]
    return li


def order(oid, cid, lines, **kw):
    o = {"id": oid, "customer": {"id": cid}, "line_items": lines, "financial_status": "paid",
         "total_tax": "9.00", "total_shipping_price_set": {"shop_money": {"amount": "7.00"}}}
    o.update(kw)
    return o


def refund(oid, amount, gift_card=False):
    return {"order_id": oid, "refund_line_items": [{"subtotal": amount, "line_item": {"gift_card": gift_card}}]}


class Owner(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.svc = F.Founders(os.path.join(tempfile.mkdtemp(), "o.db"), clock=self.clock, config=OWNER)

    def join(self, cid, lines, oid=None):
        self.svc.phone_verified(cid, phone(cid))
        return self.svc.order_paid(order(oid or 1000 + cid, cid, lines))

    # 1. $100 on the product total after discounts; no tax, shipping or gift cards
    def test_100_threshold_after_discounts(self):
        self.assertIsNone(self.join(1, [line(99.99)]))
        self.assertIsNotNone(self.join(2, [line(100.00)]))
        self.assertIsNone(self.join(3, [line(120.00, discount=25.00)]))      # 95 after discount
        self.assertIsNotNone(self.join(4, [line(60.00, 2, discount=20.00)]))  # 100 after discount

    def test_tax_and_shipping_do_not_count(self):
        self.assertIsNone(self.join(1, [line(95.00)]))  # tax 9 + shipping 7 in the payload are ignored

    def test_gift_card_purchase_does_not_count(self):
        self.assertIsNone(self.join(1, [line(60.00), line(50.00, gift_card=True)]))
        self.assertIsNotNone(self.join(2, [line(100.00), line(50.00, gift_card=True)]))

    def test_membership_is_permanent_and_card_ships_with_first_order(self):
        r = self.join(1, [line(120.00)])
        self.assertEqual(r["status"], "active")
        self.assertIsNotNone(r["card"])
        self.assertEqual(self.svc.stats()["card_holders"], 1)

    # 2. first qualifying order cancelled / refunded below $100 -> membership removed (no time limit given)
    def test_first_order_refund_below_100_removes_even_months_later(self):
        self.join(1, [line(130.00)])
        self.clock.t += 90 * F.DAY
        self.assertEqual(self.svc.refund_created(refund(1001, 40.00)), "removed_number_released")
        self.assertEqual(self.svc.stats()["members"], 0)

    def test_first_order_partial_refund_staying_at_100_keeps(self):
        self.join(1, [line(130.00)])
        self.assertEqual(self.svc.refund_created(refund(1001, 30.00)), "kept_partial_refund")

    def test_first_order_cancelled_removes(self):
        self.join(1, [line(130.00)])
        self.assertEqual(self.svc.order_cancelled({"id": 1001}), "removed_number_released")

    # 2b. later orders: refunds never touch membership, but lower the reward spend
    def test_later_order_refund_keeps_membership_but_lowers_spend(self):
        self.join(1, [line(120.00)])
        self.svc.order_paid(order(2001, 1, [line(80.00)]))
        self.assertEqual(self.svc.spend_window(1), 200.00)
        self.assertEqual(self.svc.refund_created(refund(2001, 80.00)), "no_membership")
        self.assertEqual(self.svc.stats()["members"], 1)
        self.assertEqual(self.svc.spend_window(1), 120.00)
        self.svc.order_cancelled({"id": 2001})
        self.assertEqual(self.svc.stats()["members"], 1)

    def test_spend_window_is_last_30_days_and_skips_gift_cards_and_tests(self):
        self.join(1, [line(120.00), line(25.00, gift_card=True)])
        self.svc.order_paid(order(2002, 1, [line(40.00)], test=True))
        self.assertEqual(self.svc.spend_window(1), 120.00)
        self.clock.t += 31 * F.DAY
        self.assertEqual(self.svc.spend_window(1), 0.00)
        self.svc.order_paid(order(2003, 1, [line(55.00, discount=5.00)]))
        self.assertEqual(self.svc.spend_window(1), 50.00)

    def test_gift_card_refund_line_is_ignored(self):
        self.join(1, [line(100.00), line(50.00, gift_card=True)])
        self.assertEqual(self.svc.refund_created(refund(1001, 50.00, gift_card=True)), "kept_partial_refund")
        self.assertEqual(self.svc.stats()["members"], 1)

    # 3. numbers of shipped metal cards are never given to someone else
    def test_shipped_card_number_retired_after_first_order_refund(self):
        r = self.join(1, [line(120.00)])
        serial = r["card"]["serial"]
        self.svc.card_advance(serial, "packed")
        self.svc.card_advance(serial, "shipped", carrier="USPS", tracking_number="T-1")
        self.assertEqual(self.svc.order_cancelled({"id": 1001}), "removed_number_retired")
        nxt = self.join(2, [line(150.00)])
        self.assertEqual(nxt["number"], "002/100")
        self.assertEqual(self.svc.stats()["retired_numbers"], 1)

    def test_unshipped_card_voided_and_number_reused(self):
        self.join(1, [line(120.00)])
        self.svc.order_cancelled({"id": 1001})
        self.assertEqual(self.join(2, [line(150.00)])["number"], "001/100")

    def test_no_second_card_after_rejoin(self):
        r = self.join(1, [line(120.00)])
        self.svc.card_advance(r["card"]["serial"], "packed")
        self.svc.card_advance(r["card"]["serial"], "shipped", carrier="USPS", tracking_number="T-2")
        self.svc.order_cancelled({"id": 1001})
        again = self.svc.order_paid(order(3001, 1, [line(140.00)]))
        self.assertEqual(again["number"], "002/100")
        self.assertIsNone(again["card"])  # lifetime holder: no second physical card

    def test_minimum_is_configurable(self):
        svc = F.Founders(os.path.join(tempfile.mkdtemp(), "m.db"), clock=self.clock, config=dict(OWNER, min_subtotal=75.0))
        svc.phone_verified(1, phone(1))
        self.assertIsNotNone(svc.order_paid(order(1, 1, [line(80.00)])))

    def test_minimum_changed_from_admin_panel_applies_to_new_orders_only(self):
        import base64, hashlib, hmac, json
        api = F.AdminAPI(self.svc, "cid", b"secret", {"1": "owner", "2": "fulfilment"})
        def tok(sub):
            enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
            h, p = enc({"alg": "HS256"}), enc({"iss": "https://%s/admin" % self.svc.cfg["shop_domain"], "dest": "https://" + self.svc.cfg["shop_domain"],
                                                "aud": "cid", "sub": sub, "exp": self.clock.t + 60, "nbf": self.clock.t - 1})
            return h + "." + p + "." + base64.urlsafe_b64encode(hmac.new(b"secret", (h + "." + p).encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
        self.join(1, [line(110.00)])                       # joined under $100
        with self.assertRaises(F.Rejected):
            api.call(tok("2"), "set_setting", key="min_subtotal", value=120)
        api.call(tok("1"), "set_setting", key="min_subtotal", value=120)
        self.assertEqual(api.call(tok("1"), "get_settings")["min_subtotal"], 120.0)
        self.assertEqual(self.svc.refund_created(refund(1001, 5.00)), "kept_partial_refund")  # 105 >= its own $100
        self.assertIsNone(self.join(2, [line(110.00)]))    # new order needs $120
        self.assertIsNotNone(self.join(3, [line(125.00)]))
        self.assertIn("set_setting", [r["action"] for r in api.audit_log() if r["allowed"]])


if __name__ == "__main__":
    unittest.main()
