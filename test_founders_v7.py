"""V7 scenario tests: refunds/cancels in any order, duplicate & concurrent notifications, lifetime one physical card,
card tracking, counter, phone verification limits, admin session tokens and audit.
Run: python3 -m unittest -v test_founders_v7.py"""
import base64
import csv
import hashlib
import hmac
import io
import json
import multiprocessing as mp
import os
import random
import tempfile
import unittest

import founders as F
from test_founders import Clock, order, phone

SECRET = b"shpss_dev_only"
API_KEY = "dev-client-id"
SHOP = "ardora-dev.myshopify.com"


def refund(oid, amount):
    return {"order_id": oid, "refund_line_items": [{"subtotal": amount}]}


def jwt(claims, secret=API_KEY and b"dev-client-secret", alg="HS256"):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    h, p = enc({"alg": alg, "typ": "JWT"}), enc(claims)
    sig = base64.urlsafe_b64encode(hmac.new(secret, (h + "." + p).encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    return h + "." + p + "." + sig


class Base(unittest.TestCase):
    config = {}

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.clock = Clock()
        self.svc = F.Founders(os.path.join(self.dir, "v7.db"), clock=self.clock, config=self.config)

    def verify(self, cid, n=None):
        return self.svc.phone_verified(cid, phone(n if n is not None else cid))

    def members(self):
        return self.svc.stats()["members"]

    def finalise(self):
        self.clock.t += 31 * F.DAY
        self.svc.daily()


# ------------------------------------------------------------------ 1. refunded / cancelled orders never earn a card
class RefundCancelOrdering(Base):
    def test_cancel_arrives_before_paid(self):
        self.verify(1)
        self.assertEqual(self.svc.order_cancelled(order(10, 1)), "no_membership")
        self.assertIsNone(self.svc.order_paid(order(10, 1)))
        self.assertEqual(self.members(), 0)

    def test_full_refund_arrives_before_paid(self):
        self.verify(1)
        self.svc.refund_created(refund(10, 60.0))
        self.assertIsNone(self.svc.order_paid(order(10, 1, subtotal_price="60.00")))
        self.assertEqual(self.members(), 0)

    def test_paid_payload_with_bad_financial_status(self):
        self.verify(1)
        for i, fs in enumerate(("refunded", "voided", "pending", "authorized")):
            self.assertIsNone(self.svc.order_paid(order(20 + i, 1, financial_status=fs)), fs)
        self.assertEqual(self.members(), 0)

    def test_paid_payload_already_cancelled(self):
        self.verify(1)
        self.assertIsNone(self.svc.order_paid(order(30, 1, cancelled_at="2026-12-17T10:00:00Z")))
        self.assertEqual(self.members(), 0)

    def test_paid_payload_current_subtotal_zero(self):
        self.verify(1)
        self.assertIsNone(self.svc.order_paid(order(31, 1, subtotal_price="60.00", current_subtotal_price="0.00",
                                                    financial_status="partially_refunded")))
        self.assertEqual(self.members(), 0)

    def test_waiting_order_cancelled_before_phone_verification(self):
        self.svc.order_paid(order(40, 4))
        self.svc.order_cancelled(order(40, 4))
        self.assertEqual(self.svc.stats()["waiting_for_phone"], 0)
        self.assertIsNone(self.verify(4))
        self.assertEqual(self.members(), 0)

    def test_waiting_order_fully_refunded_before_phone_verification(self):
        self.svc.order_paid(order(41, 4))
        self.svc.refund_created(refund(41, 60.0))
        self.assertIsNone(self.verify(4))
        self.assertEqual(self.members(), 0)

    def test_waiting_order_partial_refund_still_qualifies(self):
        self.svc.order_paid(order(42, 4))
        self.svc.refund_created(refund(42, 10.0))
        self.assertEqual(self.verify(4)["number"], "001/100")

    def test_orders_updated_refunded_removes_provisional(self):
        self.verify(1)
        self.svc.order_paid(order(50, 1))
        self.assertEqual(self.svc.order_updated(order(50, 1, financial_status="refunded")), "removed_number_released")
        self.assertEqual(self.members(), 0)

    def test_orders_updated_voided_before_paid(self):
        self.verify(1)
        self.svc.order_updated(order(51, 1, financial_status="voided"))
        self.assertIsNone(self.svc.order_paid(order(51, 1)))

    def test_any_arrival_order_never_makes_a_cancelled_member(self):
        rng = random.Random(7)
        for trial in range(60):
            svc = F.Founders(os.path.join(self.dir, "fz%d.db" % trial), clock=self.clock)
            steps = ["paid", "cancel", "verify", "dup_paid", "refund"]
            rng.shuffle(steps)
            for s in steps:
                if s == "paid":
                    svc.order_paid(order(1, 1), event_id="p1")
                elif s == "dup_paid":
                    svc.order_paid(order(1, 1), event_id="p2")
                elif s == "cancel":
                    svc.order_cancelled(order(1, 1), event_id="c1")
                elif s == "refund":
                    svc.refund_created(refund(1, 60.0), event_id="r1")
                else:
                    svc.phone_verified(1, phone(1))
            self.assertEqual(svc.stats()["members"], 0, steps)
            self.assertEqual(svc.stats()["remaining"], 100, steps)


# ------------------------------------------------------------------ ChatGPT V6 audit findings F1-F5, as written there
class AuditFindings(Base):
    def test_F1_waiting_order_fully_refunded_then_phone_verified(self):
        self.svc.order_paid(order(101, 1))
        self.svc.refund_created(refund(101, 60.0))
        self.assertIsNone(self.verify(1))
        self.assertEqual(self.members(), 0)

    def test_F2_waiting_order_partial_refund_below_minimum_then_phone_verified(self):
        svc = F.Founders(os.path.join(self.dir, "f2.db"), clock=self.clock, config={"min_subtotal": 50})
        svc.order_paid(order(102, 2, total=60))
        svc.refund_created(refund(102, 20.0))
        self.assertIsNone(svc.phone_verified(2, phone(2)))
        self.assertEqual(svc.stats()["members"], 0)

    def test_F3_cancel_event_before_paid_event(self):
        self.verify(3)
        self.svc.order_cancelled(order(103, 3), event_id="c")
        self.assertIsNone(self.svc.order_paid(order(103, 3), event_id="p"))
        self.assertEqual(self.members(), 0)

    def test_F4_paid_cancel_then_paid_again_with_new_event_id(self):
        self.verify(4)
        self.assertIsNotNone(self.svc.order_paid(order(104, 4), event_id="p1"))
        self.assertEqual(self.svc.order_cancelled(order(104, 4), event_id="c1"), "removed_number_released")
        self.assertIsNone(self.svc.order_paid(order(104, 4), event_id="p2"))
        self.assertEqual(self.members(), 0)
        self.assertEqual(self.svc.stats()["remaining"], 100)

    def test_F5_customer_null_is_refused_safely(self):
        self.assertIsNone(self.svc.order_paid({"id": 105, "customer": None, "current_subtotal_price": "60.00"}))
        self.assertIsNone(self.svc.order_paid({"id": 106, "current_subtotal_price": "60.00"}))
        self.assertIsNone(self.svc.order_paid({"id": 107, "customer": {}, "current_subtotal_price": "60.00"}))
        self.assertEqual(self.members(), 0)

    def test_F5_customer_null_through_signed_webhook(self):
        body = json.dumps({"id": 108, "customer": None, "current_subtotal_price": "60.00"}).encode()
        sig = base64.b64encode(hmac.new(SECRET, body, hashlib.sha256).digest()).decode()
        self.assertEqual(self.svc.handle_webhook(body, {"X-Shopify-Hmac-Sha256": sig, "X-Shopify-Topic": "orders/paid",
                                                        "X-Shopify-Shop-Domain": SHOP, "X-Shopify-Webhook-Id": "w"}, SECRET), (200, "no_change"))

    def test_production_refuses_development_pepper(self):
        with self.assertRaises(RuntimeError):
            F.Founders(os.path.join(self.dir, "p.db"), production=True)
        with self.assertRaises(RuntimeError):
            F.Founders(os.path.join(self.dir, "p.db"), pepper=b"short", production=True)
        F.Founders(os.path.join(self.dir, "p.db"), pepper=os.urandom(32), production=True)

    def test_closed_when_no_free_numbers_even_with_retired(self):
        svc = F.Founders(os.path.join(self.dir, "cap.db"), clock=self.clock, config={"cap": 3, "cards_require_final": False})
        for c in (1, 2, 3):
            svc.phone_verified(c, phone(c))
            svc.order_paid(order(c, c))
        c1 = svc.card_create(1)
        svc.card_advance(c1["serial"], "packed")
        svc.card_advance(c1["serial"], "shipped", carrier="USPS", tracking_number="T")
        self.assertEqual(svc.order_cancelled(order(1, 1)), "removed_number_retired")
        s = svc.stats()
        self.assertEqual((s["claimed"], s["retired_numbers"], s["remaining"], s["open"]), (2, 1, 0, False))


# ------------------------------------------------------------------ 2. duplicate and concurrent notifications
def _paid_new_event(args):
    path, i = args
    r = F.Founders(path).order_paid(order(77, 1), event_id="evt-%d" % i)
    return 1 if r else 0


def _race(args):
    path, oid, kind = args
    svc = F.Founders(path)
    if kind == "paid":
        svc.order_paid(order(oid, oid), event_id="p-%d" % oid)
    else:
        svc.order_cancelled(order(oid, oid), event_id="c-%d" % oid)
    return kind


class Duplicates(Base):
    def test_same_order_with_new_event_id_is_processed_once(self):
        self.verify(1)
        self.assertIsNotNone(self.svc.order_paid(order(60, 1), event_id="a"))
        self.assertIsNone(self.svc.order_paid(order(60, 1), event_id="b"))
        self.assertIsNone(self.svc.order_paid(order(60, 1)))
        self.assertEqual(self.members(), 1)

    def test_same_order_new_event_ids_from_6_processes(self):
        path = os.path.join(self.dir, "dup.db")
        F.Founders(path).phone_verified(1, phone(1))
        with mp.get_context("fork").Pool(6) as pool:
            got = pool.map(_paid_new_event, [(path, i) for i in range(12)])
        self.assertEqual(sum(got), 1)
        self.assertEqual(F.Founders(path).stats()["members"], 1)

    def test_paid_and_cancel_racing_in_parallel(self):
        path = os.path.join(self.dir, "race.db")
        svc = F.Founders(path)
        for c in range(1, 41):
            svc.phone_verified(c, phone(c))
        jobs = [(path, c, k) for c in range(1, 41) for k in ("paid", "cancel")]
        random.Random(3).shuffle(jobs)
        with mp.get_context("fork").Pool(8) as pool:
            pool.map(_race, jobs)
        s = F.Founders(path).stats()
        self.assertEqual((s["members"], s["remaining"]), (0, 100))

    def test_duplicate_cancel_event(self):
        self.verify(1)
        self.svc.order_paid(order(61, 1))
        self.assertEqual(self.svc.order_cancelled(order(61, 1), event_id="x"), "removed_number_released")
        self.assertEqual(self.svc.order_cancelled(order(61, 1), event_id="x"), "duplicate")


class Webhooks(Base):
    def send(self, topic, payload, event_id="e-1", secret=SECRET, shop=SHOP):
        body = json.dumps(payload).encode()
        sig = base64.b64encode(hmac.new(secret, body, hashlib.sha256).digest()).decode()
        return self.svc.handle_webhook(body, {"X-Shopify-Hmac-Sha256": sig, "X-Shopify-Topic": topic,
                                              "X-Shopify-Shop-Domain": shop, "X-Shopify-Webhook-Id": event_id}, SECRET)

    def test_signed_paid_joins_and_replay_is_ignored(self):
        self.verify(1)
        self.assertEqual(self.send("orders/paid", order(70, 1)), (200, "joined_001"))
        self.assertEqual(self.send("orders/paid", order(70, 1)), (200, "no_change"))
        self.assertEqual(self.send("orders/paid", order(70, 1), event_id="e-2"), (200, "no_change"))
        self.assertEqual(self.members(), 1)

    def test_bad_signature_and_wrong_shop_are_refused(self):
        self.verify(1)
        self.assertEqual(self.send("orders/paid", order(71, 1), secret=b"wrong"), (401, "bad_hmac"))
        self.assertEqual(self.send("orders/paid", order(71, 1), shop="other.myshopify.com"), (401, "wrong_shop"))
        self.assertEqual(self.members(), 0)

    def test_other_topics_ignored(self):
        self.assertEqual(self.send("products/update", {"id": 1}), (200, "ignored_topic"))


# ------------------------------------------------------------------ 3. one physical card per customer and per phone
class PhysicalCards(Base):
    def join_final(self, cid, n=None):
        self.verify(cid, n)
        r = self.svc.order_paid(order(900 + cid, cid))
        self.finalise()
        return r

    def ship(self, serial):
        self.svc.card_advance(serial, "packed")
        self.svc.card_advance(serial, "shipped", carrier="USPS", tracking_number="TEST-TRACK-9")

    def test_no_card_while_provisional(self):
        self.verify(1)
        self.svc.order_paid(order(1, 1))
        with self.assertRaises(F.Rejected) as e:
            self.svc.card_create(1)
        self.assertEqual(e.exception.code, "not_final")

    def test_cards_due_lists_final_members_without_card(self):
        self.join_final(1)
        self.assertEqual(self.svc.cards_due(), [1])
        self.svc.card_create(1)
        self.assertEqual(self.svc.cards_due(), [])

    def test_second_card_for_same_customer_refused_even_after_delivery(self):
        self.join_final(1)
        c = self.svc.card_create(1)
        self.ship(c["serial"])
        self.svc.card_advance(c["serial"], "delivered")
        with self.assertRaises(F.Rejected) as e:
            self.svc.card_create(1)
        self.assertIn(e.exception.code, ("card_exists", "card_already_issued"))

    def test_holder_rejoining_with_new_number_gets_no_second_card(self):
        svc = F.Founders(os.path.join(self.dir, "early.db"), clock=self.clock, config={"cards_require_final": False})
        svc.phone_verified(1, phone(1))
        svc.order_paid(order(1, 1))
        c = svc.card_create(1)
        svc.card_advance(c["serial"], "packed")
        svc.card_advance(c["serial"], "shipped", carrier="UPS", tracking_number="T1")
        self.assertEqual(svc.order_cancelled(order(1, 1)), "removed_number_retired")
        r = svc.order_paid(order(2, 1))
        self.assertEqual(r["number"], "002/100")
        with self.assertRaises(F.Rejected) as e:
            svc.card_create(2)
        self.assertEqual(e.exception.code, "card_already_issued")

    def test_card_holder_phone_cannot_be_used_by_another_account(self):
        self.join_final(1, n=55)
        self.svc.card_create(1)
        with self.assertRaises(F.Rejected) as e:
            self.svc.phone_start(2, phone(55))
        self.assertEqual(e.exception.code, "phone_in_use")
        with self.assertRaises(F.Rejected):
            self.svc.phone_verified(2, phone(55))

    def test_holder_table_blocks_same_phone_on_new_customer_record(self):
        # simulate a customer record that was deleted and re-created in Shopify with the same phone
        self.join_final(1, n=56)
        self.svc.card_create(1)
        db = self.svc._connect()
        db.execute("DELETE FROM phones WHERE customer_id='1'")
        db.close()
        with self.assertRaises(F.Rejected) as e:
            self.svc.phone_verified(3, phone(56))
        self.assertEqual(e.exception.code, "phone_in_use")

    def test_shipping_needs_carrier_and_tracking(self):
        self.join_final(1)
        c = self.svc.card_create(1)
        self.svc.card_advance(c["serial"], "packed")
        with self.assertRaises(F.Rejected) as e:
            self.svc.card_advance(c["serial"], "shipped")
        self.assertEqual(e.exception.code, "tracking_required")

    def test_history_keeps_every_step_with_actor_and_tracking(self):
        self.join_final(1)
        c = self.svc.card_create(1, actor="staff:9")
        self.ship(c["serial"])
        self.svc.card_advance(c["serial"], "delivered", note="signed")
        h = self.svc.card_history(c["serial"])
        self.assertEqual([e["status"] for e in h], ["preparing", "packed", "shipped", "delivered"])
        self.assertEqual(h[0]["actor"], "staff:9")
        self.assertEqual(h[2]["tracking_number"], "TEST-TRACK-9")
        self.assertEqual(self.svc.cards_list()[0]["carrier"], "USPS")

    def test_replacement_for_lost_card_once_only(self):
        self.join_final(1)
        c = self.svc.card_create(1)
        self.ship(c["serial"])
        new = self.svc.card_replace(c["serial"], "lost_in_transit", actor="staff:1")
        st = {x["serial"]: x["status"] for x in self.svc.cards_list()}
        self.assertEqual((st[c["serial"]], st[new["serial"]]), ("void", "preparing"))
        self.ship(new["serial"])
        with self.assertRaises(F.Rejected) as e:
            self.svc.card_replace(new["serial"], "lost_in_transit", actor="staff:1")
        self.assertEqual(e.exception.code, "replacement_limit")
        self.assertEqual(self.svc.stats()["card_holders"], 1)

    def test_replacement_needs_valid_reason_and_state(self):
        self.join_final(1)
        c = self.svc.card_create(1)
        with self.assertRaises(F.Rejected):
            self.svc.card_replace(c["serial"], "customer_wants_two", actor="staff:1")
        with self.assertRaises(F.Rejected):
            self.svc.card_replace(c["serial"], "lost_in_transit", actor="staff:1")  # not shipped yet
        self.assertIsNotNone(self.svc.card_replace(c["serial"], "printing_error", actor="staff:1"))

    def test_v8_card_has_activation_number_not_qr(self):
        self.join_final(1)
        c = self.svc.card_create(1)
        self.assertEqual(set(c), {"serial", "activation_last4"})


# ------------------------------------------------------------------ 4. QR base and counter
class QrAndCounter(Base):
    def outbox(self, action):
        db = self.svc._connect()
        rows = [json.loads(r[0]) for r in db.execute("SELECT payload FROM outbox WHERE action=? ORDER BY id", (action,))]
        db.close()
        return rows

    def test_v8_member_metafields_have_no_qr(self):
        self.verify(1)
        self.svc.order_paid(order(1, 1))
        m = self.outbox("customer_metafields_set")[0]
        self.assertFalse([k for k in m if "qr" in k])
        self.assertIs(m["ardora.founders_card_activated"], False)

    def test_counter_metafields_claimed_remaining_open(self):
        for c in range(1, 101):
            self.verify(c)
            self.svc.order_paid(order(c, c))
        last = self.outbox("shop_metafields_set")[-1]
        self.assertEqual(last, {"ardora.founders_claimed": 100, "ardora.founders_remaining": 0, "ardora.founders_open": False})
        self.svc.order_cancelled(order(5, 5))
        self.assertEqual(self.outbox("shop_metafields_set")[-1],
                         {"ardora.founders_claimed": 99, "ardora.founders_remaining": 1, "ardora.founders_open": True})


# ------------------------------------------------------------------ 5. phone verification limits
class PhoneLimits(Base):
    def test_us_only(self):
        for bad in ("+44 20 7946 0958", "+1 800 555 0100", "+1 015 555 0100"):
            with self.assertRaises(F.Rejected) as e:
                self.svc.phone_start(1, bad)
            self.assertIn(e.exception.code, ("phone_not_us", "phone_invalid"))

    def test_cooldown_between_codes(self):
        self.svc.phone_start(1, phone(1))
        with self.assertRaises(F.Rejected) as e:
            self.svc.phone_start(1, phone(1))
        self.assertEqual(e.exception.code, "cooldown")
        self.clock.t += 61
        self.svc.phone_start(1, phone(1))

    def test_per_phone_hourly_and_customer_daily_limits(self):
        for _ in range(3):
            self.svc.phone_start(1, phone(1))
            self.clock.t += 61
        with self.assertRaises(F.Rejected) as e:
            self.svc.phone_start(1, phone(1))
        self.assertEqual(e.exception.code, "rate_limited")
        self.clock.t += 3600
        for _ in range(2):
            self.svc.phone_start(1, phone(1))
            self.clock.t += 61
        with self.assertRaises(F.Rejected) as e:   # 5 per customer per day
            self.svc.phone_start(1, phone(2))
        self.assertEqual(e.exception.code, "rate_limited")

    def test_per_ip_daily_limit(self):
        for c in range(1, 21):
            self.svc.phone_start(c, phone(c), ip="203.0.113.7")
        with self.assertRaises(F.Rejected) as e:
            self.svc.phone_start(21, phone(21), ip="203.0.113.7")
        self.assertEqual(e.exception.code, "rate_limited")
        self.svc.phone_start(21, phone(21), ip="203.0.113.8")

    def test_wrong_codes_lock_then_unlock(self):
        self.svc.phone_start(1, phone(1))
        for _ in range(5):
            with self.assertRaises(F.Rejected) as e:
                self.svc.phone_check(1, phone(1), False)
            self.assertEqual(e.exception.code, "wrong_code")
        with self.assertRaises(F.Rejected) as e:
            self.svc.phone_check(1, phone(1), True)
        self.assertEqual(e.exception.code, "too_many_attempts")
        self.clock.t += 3601
        self.svc.phone_start(1, phone(1))
        self.assertIsNone(self.svc.phone_check(1, phone(1), True))
        self.assertEqual(self.svc.stats()["verified_phones"], 1)

    def test_check_without_or_after_expired_code(self):
        with self.assertRaises(F.Rejected) as e:
            self.svc.phone_check(1, phone(1), True)
        self.assertEqual(e.exception.code, "code_expired")
        self.svc.phone_start(1, phone(1))
        self.clock.t += 601
        with self.assertRaises(F.Rejected) as e:
            self.svc.phone_check(1, phone(1), True)
        self.assertEqual(e.exception.code, "code_expired")

    def test_full_flow_allocates_waiting_order(self):
        self.svc.order_paid(order(5, 5))
        self.svc.phone_start(5, phone(5), ip="198.51.100.1")
        r = self.svc.phone_check(5, phone(5), True, ip="198.51.100.1")
        self.assertEqual(r["number"], "001/100")

    def test_no_ip_or_phone_in_clear_in_db(self):
        self.svc.phone_start(1, "+1 (415) 555-1234", ip="203.0.113.99")
        raw = b"".join(__import__("pathlib").Path(p).read_bytes() for p in (self.svc.path, self.svc.path + "-wal") if os.path.exists(p))
        for s in (b"4155551234", b"203.0.113.99"):
            self.assertNotIn(s, raw)


# ------------------------------------------------------------------ 6. admin session tokens, roles, audit
class Admin(Base):
    def setUp(self):
        super().setUp()
        self.api = F.AdminAPI(self.svc, API_KEY, b"dev-client-secret", {"101": "owner", "102": "fulfilment", "103": "viewer"})

    def token(self, sub="101", **over):
        now = self.clock.t
        c = {"iss": "https://%s/admin" % SHOP, "dest": "https://" + SHOP, "aud": API_KEY, "sub": sub,
             "exp": now + 60, "nbf": now - 1, "iat": now, "jti": "j", "sid": "s"}
        c.update(over)
        return jwt(c)

    def test_owner_can_read_stats_and_is_audited(self):
        self.assertEqual(self.api.call(self.token(), "stats")["remaining"], 100)
        log = self.api.call(self.token(), "audit_log")
        self.assertEqual((log[0]["actor"], log[0]["action"], log[0]["allowed"]), ("staff:101", "stats", 1))

    def test_bad_tokens_refused_and_audited(self):
        bad = [self.token(exp=self.clock.t - 100), self.token(aud="other-app"), self.token(dest="https://evil.myshopify.com"),
               jwt({"aud": API_KEY}, secret=b"guess"), self.token()[:-3] + "abc", "not.a.jwt", self.token(nbf=self.clock.t + 300)]
        for t in bad:
            with self.assertRaises(F.Rejected) as e:
                self.api.call(t, "stats")
            self.assertEqual(e.exception.code, "unauthorized")
        none_alg = jwt({"aud": API_KEY}, alg="none")
        with self.assertRaises(F.Rejected):
            self.api.call(none_alg, "stats")
        log = self.api.call(self.token(), "audit_log")
        self.assertEqual(sum(1 for r in log if r["actor"] == "anonymous" and not r["allowed"]), len(bad) + 1)

    def test_roles(self):
        with self.assertRaises(F.Rejected) as e:
            self.api.call(self.token("999"), "stats")
        self.assertEqual(e.exception.code, "forbidden")
        with self.assertRaises(F.Rejected):
            self.api.call(self.token("103"), "export_csv")
        self.assertIsInstance(self.api.call(self.token("103"), "cards_list"), list)
        with self.assertRaises(F.Rejected):
            self.api.call(self.token("102"), "audit_log")

    def test_fulfilment_ships_card_and_actor_is_recorded(self):
        self.verify(1)
        self.svc.order_paid(order(1, 1))
        self.finalise()
        c = self.api.call(self.token("102"), "card_create", seat_no=1)
        self.api.call(self.token("102"), "card_advance", serial=c["serial"], new_status="packed")
        self.api.call(self.token("102"), "card_advance", serial=c["serial"], new_status="shipped", carrier="USPS", tracking_number="T-1")
        self.assertEqual({e["actor"] for e in self.svc.card_history(c["serial"])}, {"staff:102"})
        with self.assertRaises(F.Rejected):
            self.api.call(self.token("102"), "card_replace", serial=c["serial"], reason="lost_in_transit")
        self.api.call(self.token("101"), "card_replace", serial=c["serial"], reason="lost_in_transit")

    def test_export_is_audited_and_formula_safe(self):
        self.verify(1)
        self.svc.order_paid(order(1, 1))
        rows = list(csv.reader(io.StringIO(self.api.call(self.token(), "export_csv"))))
        self.assertEqual(rows[1][6], "**01")
        self.assertTrue(all(not cell.startswith(("=", "+", "@")) for row in rows[1:] for cell in row))
        self.assertIn("export_csv", [r["action"] for r in self.api.audit_log()])


if __name__ == "__main__":
    unittest.main()
