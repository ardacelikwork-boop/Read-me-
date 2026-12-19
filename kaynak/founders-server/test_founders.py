"""Scenario tests for the Founders 100 reference service. Run: python3 -m unittest -v test_founders.py"""
import base64
import csv
import hashlib
import hmac
import io
import multiprocessing as mp
import os
import pathlib
import tempfile
import unittest

import founders as F

# These scenario tests were written for the V6/V7 rule set (any order value, 30-day provisional period, card only
# after the period). They keep guarding that logic, which is still available by configuration. The owner's
# 2026-12-17 rules ($100, permanent membership, card with first order) are tested in test_founders_owner.py.
V7_RULES = {"min_subtotal": 0.0, "provisional_days": 30, "cards_require_final": True, "card_with_first_order": False, "card_model": "per_member"}  # V8.1: V8 card model pinned for these tests
F.DEFAULT_CONFIG.update(V7_RULES)


class Clock:
    def __init__(self, t=1_800_000_000):
        self.t = t

    def __call__(self):
        return self.t


def order(oid, cid, total=60.0, **kw):
    o = {"id": oid, "customer": {"id": cid} if cid is not None else {}, "current_subtotal_price": str(total)}
    o.update(kw)
    return o


def phone(n):
    return "+1415555%04d" % n


def _worker(args):
    path, start, count = args
    svc = F.Founders(path)
    got = []
    for i in range(start, start + count):
        r = svc.order_paid(order(10_000 + i, i), event_id="evt-%d" % i)
        if r:
            got.append(r["seat_no"])
    return got


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "f.db")
        self.clock = Clock()
        self.svc = F.Founders(self.path, clock=self.clock)

    def early_cards(self):
        """V6 behaviour (cards during the provisional period), kept as an owner option: cards_require_final=False."""
        self.svc = F.Founders(os.path.join(self.dir, "early.db"), clock=self.clock, config={"cards_require_final": False})

    def finalise(self):
        self.clock.t += 31 * F.DAY
        self.svc.daily()

    def ship(self, serial):
        self.svc.card_advance(serial, "packed")
        self.svc.card_advance(serial, "shipped", carrier="USPS", tracking_number="TEST-TRACK-1")

    def join(self, cid, n=None, total=60.0, oid=None):
        self.svc.phone_verified(cid, phone(n if n is not None else cid))
        return self.svc.order_paid(order(oid or 5000 + cid, cid, total))


class Rules(Base):
    def test_first_member_gets_001(self):
        r = self.join(1)
        self.assertEqual(r["number"], "001/100")
        self.assertEqual(r["status"], "provisional")
        self.assertTrue(r["discount_code"].startswith("FOUNDER-001-"))

    def test_same_customer_second_order_no_second_card(self):
        self.join(1)
        self.assertIsNone(self.svc.order_paid(order(9001, 1)))
        self.assertEqual(self.svc.stats()["members"], 1)

    def test_same_phone_on_second_account_refused(self):
        self.join(1, n=77)
        with self.assertRaises(F.Rejected) as e:
            self.svc.phone_verified(2, phone(77))
        self.assertEqual(e.exception.code, "phone_in_use")

    def test_phone_formats_are_the_same_number(self):
        self.svc.phone_verified(1, "(415) 555-0042")
        with self.assertRaises(F.Rejected):
            self.svc.phone_verified(2, "+1 415 555 0042")

    def test_member_cannot_swap_phone(self):
        self.join(1, n=5)
        with self.assertRaises(F.Rejected) as e:
            self.svc.phone_verified(1, phone(6))
        self.assertEqual(e.exception.code, "member_phone_locked")

    def test_guest_and_test_orders_never_count(self):
        self.assertIsNone(self.svc.order_paid(order(1, None)))
        self.svc.phone_verified(3, phone(3))
        self.assertIsNone(self.svc.order_paid(order(2, 3, test=True)))
        self.assertEqual(self.svc.stats()["members"], 0)

    def test_minimum_order_value(self):
        svc = F.Founders(os.path.join(self.dir, "min.db"), config={"min_subtotal": 50})
        svc.phone_verified(1, phone(1))
        self.assertIsNone(svc.order_paid(order(1, 1, total=49.99)))
        self.assertIsNotNone(svc.order_paid(order(2, 1, total=50)))

    def test_paid_before_phone_verification_waits_then_joins(self):
        self.assertIsNone(self.svc.order_paid(order(700, 7)))
        self.assertEqual(self.svc.stats()["waiting_for_phone"], 1)
        r = self.svc.phone_verified(7, phone(7))
        self.assertEqual(r["number"], "001/100")
        self.assertEqual(self.svc.stats()["waiting_for_phone"], 0)

    def test_waiting_order_expires(self):
        self.svc.order_paid(order(700, 7))
        self.clock.t += 73 * 3600
        self.svc.daily()
        self.assertIsNone(self.svc.phone_verified(7, phone(7)))

    def test_duplicate_webhook_processed_once(self):
        self.svc.phone_verified(1, phone(1))
        a = self.svc.order_paid(order(1, 1), event_id="e1")
        b = self.svc.order_paid(order(1, 1), event_id="e1")
        self.assertIsNotNone(a)
        self.assertIsNone(b)

    def test_cap_closes_at_100_and_101st_is_refused(self):
        for c in range(1, 101):
            self.assertIsNotNone(self.join(c))
        s = self.svc.stats()
        self.assertEqual((s["members"], s["remaining"], s["open"]), (100, 0, False))
        self.assertIsNone(self.join(101))
        self.assertEqual(self.svc.stats()["members"], 100)

    def test_numbers_are_unique_and_sequential(self):
        nums = [self.join(c)["seat_no"] for c in range(1, 21)]
        self.assertEqual(nums, list(range(1, 21)))


class CancelRefund(Base):
    def test_cancel_while_provisional_releases_number_for_next_customer(self):
        for c in range(1, 101):
            self.join(c)
        self.assertEqual(self.svc.order_cancelled(order(5000 + 37, 37)), "removed_number_released")
        s = self.svc.stats()
        self.assertEqual((s["members"], s["remaining"], s["open"]), (99, 1, True))
        r = self.join(200)
        self.assertEqual(r["number"], "037/100")
        self.assertEqual(self.svc.stats()["open"], False)

    def test_full_refund_while_provisional_removes(self):
        self.join(1)
        out = self.svc.refund_created({"order_id": 5001, "refund_line_items": [{"subtotal": 60.0}]})
        self.assertEqual(out, "removed_number_released")
        self.assertEqual(self.svc.stats()["members"], 0)

    def test_partial_refund_keeps_membership(self):
        self.join(1)
        out = self.svc.refund_created({"order_id": 5001, "refund_line_items": [{"subtotal": 20.0}]})
        self.assertEqual(out, "kept_partial_refund")
        self.assertEqual(self.svc.stats()["members"], 1)

    def test_partial_refund_below_minimum_removes(self):
        svc = F.Founders(os.path.join(self.dir, "m.db"), config={"min_subtotal": 50}, clock=self.clock)
        svc.phone_verified(1, phone(1))
        svc.order_paid(order(1, 1, total=60))
        self.assertEqual(svc.refund_created({"order_id": 1, "refund_line_items": [{"subtotal": 20}]}), "removed_number_released")

    def test_refund_after_final_is_only_logged(self):
        self.join(1)
        self.clock.t += 31 * F.DAY
        self.assertEqual(self.svc.daily()["finalised"], 1)
        out = self.svc.refund_created({"order_id": 5001, "refund_line_items": [{"subtotal": 60.0}]})
        self.assertEqual(out, "kept_final")
        self.assertEqual(self.svc.stats()["active"], 1)

    def test_shipped_card_number_is_retired_not_reused(self):
        self.early_cards()
        self.join(1)
        card = self.svc.card_create(1)
        self.ship(card["serial"])
        self.assertEqual(self.svc.order_cancelled(order(5001, 1)), "removed_number_retired")
        self.assertEqual(self.join(2)["number"], "002/100")
        self.assertEqual(self.svc.stats()["retired_numbers"], 1)
        self.assertEqual({c["serial"]: c["status"] for c in self.svc.cards_list()}[card["serial"]], "void")

    def test_unshipped_card_is_voided_and_number_reused(self):
        self.early_cards()
        self.join(1)
        card = self.svc.card_create(1)
        self.assertEqual(self.svc.order_cancelled(order(5001, 1)), "removed_number_released")
        self.assertEqual(self.join(2)["number"], "001/100")
        new = self.svc.card_create(1)
        self.assertNotEqual(new["serial"], card["serial"])

    def test_duplicate_refund_webhook(self):
        self.join(1)
        r = {"order_id": 5001, "refund_line_items": [{"subtotal": 20.0}]}
        self.svc.refund_created(r, event_id="r1")
        self.assertEqual(self.svc.refund_created(r, event_id="r1"), "duplicate")
        self.assertEqual(self.svc.stats()["members"], 1)

    def test_member_can_rejoin_after_removal_if_seats_left(self):
        self.join(1)
        self.svc.order_cancelled(order(5001, 1))
        self.assertIsNotNone(self.svc.order_paid(order(6001, 1)))


class CardsQrPrivacy(Base):
    def test_card_status_flow_one_step_at_a_time(self):
        self.join(1)
        self.finalise()
        c = self.svc.card_create(1)
        with self.assertRaises(F.Rejected):
            self.svc.card_advance(c["serial"], "shipped")
        self.ship(c["serial"])
        self.svc.card_advance(c["serial"], "delivered")
        self.assertEqual(self.svc.stats()["cards"], {"delivered": 1})

    def test_one_live_card_per_number(self):
        self.join(1)
        self.finalise()
        self.svc.card_create(1)
        with self.assertRaises(F.Rejected):
            self.svc.card_create(1)

    def test_v8_membership_has_no_qr(self):
        r = self.join(1)
        self.assertFalse([k for k in r if "qr" in k])
        self.assertFalse(hasattr(self.svc, "verify_token"))

    def test_database_holds_no_phone_number(self):
        self.join(1, n=1234)
        raw = b"".join(pathlib.Path(p).read_bytes() for p in (self.path, self.path + "-wal") if os.path.exists(p))
        self.assertNotIn(b"4155551234", raw)
        self.assertNotIn(b"+14155551234", raw)

    def test_export_csv_masks_phone(self):
        self.join(1, n=1234)
        rows = list(csv.reader(io.StringIO(self.svc.export_csv())))
        self.assertEqual(rows[1][0], "001")
        self.assertEqual(rows[1][6], "**34")

    def test_discount_use_is_logged(self):
        r = self.join(1)
        self.svc.order_paid(order(9100, 1, discount_codes=[{"code": r["discount_code"]}], total_discounts="6.00"))
        self.assertEqual(self.svc.stats()["discount_uses"], 1)


class Signatures(unittest.TestCase):
    def test_webhook_hmac(self):
        body, secret = b'{"id":1}', b"shpss_test"
        good = base64.b64encode(hmac.new(secret, body, hashlib.sha256).digest()).decode()
        self.assertTrue(F.verify_webhook_hmac(body, good, secret))
        self.assertFalse(F.verify_webhook_hmac(body + b" ", good, secret))

    def test_app_proxy_signature(self):
        secret = b"hush"
        params = {"shop": "ardora.myshopify.com", "logged_in_customer_id": "42", "path_prefix": "/apps/founders", "timestamp": "1800000000"}
        msg = "".join("%s=%s" % (k, params[k]) for k in sorted(params))
        sig = hmac.new(secret, msg.encode(), hashlib.sha256).hexdigest()
        qs = "&".join("%s=%s" % kv for kv in params.items()) + "&signature=" + sig
        ok, p = F.verify_app_proxy(qs, secret)
        self.assertTrue(ok)
        self.assertEqual(p["logged_in_customer_id"], ["42"])
        self.assertFalse(F.verify_app_proxy(qs.replace("42", "43"), secret)[0])


class Concurrency(unittest.TestCase):
    def test_150_simultaneous_orders_from_8_processes(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "c.db")
        svc = F.Founders(path)
        for c in range(150):
            svc.phone_verified(c, phone(c))
        with mp.get_context("fork").Pool(8) as pool:
            parts = pool.map(_worker, [(path, i * 19, 19) for i in range(8)])
        seats = [s for p in parts for s in p]
        self.assertEqual(len(seats), 100)
        self.assertEqual(sorted(seats), list(range(1, 101)))
        s = svc.stats()
        self.assertEqual((s["members"], s["remaining"]), (100, 0))

    def test_same_order_delivered_concurrently_twice(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "d.db")
        svc = F.Founders(path)
        svc.phone_verified(1, phone(1))
        with mp.get_context("fork").Pool(6) as pool:
            res = pool.map(_dup, [path] * 6)
        self.assertEqual(sum(res), 1)
        self.assertEqual(svc.stats()["members"], 1)


def _dup(path):
    r = F.Founders(path).order_paid(order(1, 1), event_id="same-event")
    return 1 if r else 0


if __name__ == "__main__":
    unittest.main()
