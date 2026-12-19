"""V8.6 regression tests for the independent V8.5 audit (V85-01 .. V85-07) and the linked architecture checks.
Each class names the audit finding it closes. Synthetic data only: temp SQLite files, fake secrets, made-up customers.
Run: python3 -m unittest -v test_v86"""
import ast
import json
import os
import sqlite3
import tempfile
import threading
import unittest

import adapters as A
import club as C
import events as EV
import founders as F
import inbox as IB
import owner_console as OC
import privacy as PV
import security as S
from test_founders import Clock
from test_v85 import DAY, OWNER_ACTOR, SECRET, V81, paid, refund, ts

SHOP = "ardora-dev.myshopify.com"


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.clock = Clock(ts(2026, 12, 18))
        self.c = C.Club(self.p("club.db"), clock=self.clock)

    def p(self, name):
        return os.path.join(self.dir, name)

    def bal(self, cid):
        return self.c.balances(cid)


# ============================================================ V85-01 payment time, not processing time (E10)
class PaymentTime(Tmp):
    def test_audit_case_late_webhook_uses_processed_at(self):
        o = paid(1, 7, 100.0)
        o["processed_at"] = "2026-11-01T12:00:00-08:00"
        r = self.c.order_paid(o, "late")
        self.assertEqual((r["time_source"], self.bal(7)["available"], self.bal(7)["pending"]), ("order_processed_at", 100, 0))

    def test_transaction_time_wins_over_processed_at(self):
        o = paid(1, 7, 100.0, processed_at="2026-12-10T10:00:00-08:00",
                 transactions=[{"kind": "authorization", "status": "success", "processed_at": "2026-11-01T10:00:00-08:00"},
                               {"kind": "capture", "status": "success", "processed_at": "2026-11-05T10:00:00-08:00"}])
        r = self.c.order_paid(o)
        self.assertEqual(r["time_source"], "transaction")
        self.assertEqual(r["paid_at"], ts(2026, 11, 5, 10))
        self.assertEqual(self.bal(7)["available"], 100)          # 30 days from 5 Nov have passed on 18 Dec

    def test_backfill_resend_and_duplicate_count_once(self):
        o = paid(1, 7, 100.0, processed_at="2026-11-01T12:00:00-08:00")
        for i in range(10):                                      # same webhook 10 times + resends under new ids
            self.c.order_paid(o, "w-%d" % (i % 3))
        self.assertEqual(self.bal(7)["lifetime"], 100)
        self.assertTrue(self.c.ledger_consistent(7))

    def test_hold_is_exactly_30_days_from_payment(self):
        self.clock.t = ts(2026, 12, 18)
        o = paid(1, 7, 100.0, processed_at="2026-11-18T12:00:01-08:00")   # 30 days minus one second
        self.c.order_paid(o)
        self.assertEqual(self.bal(7)["pending"], 100)
        self.clock.t += 1
        self.assertEqual(self.bal(7)["available"], 100)

    def test_time_zone_boundary_month(self):
        o = paid(1, 7, 100.0, processed_at="2026-12-01T07:30:00Z")        # 23:30 on 30 Nov in Los Angeles
        self.c.order_paid(o)
        self.assertEqual(self.c.passport(7)[0]["month"], "2026-11")

    def test_dst_change_is_handled(self):
        o = paid(1, 7, 100.0, processed_at="2026-11-01T01:30:00-07:00")   # PDT, the hour before the switch
        r = self.c.order_paid(o)
        self.assertEqual(r["paid_at"], ts(2026, 11, 1, 0) + 5400)

    def test_unknown_time_is_quarantined_in_production(self):
        cp = C.Club(self.p("prod.db"), clock=self.clock, env="production")
        with self.assertRaises(C.Quarantined):
            cp.order_paid(paid(1, 7, 100.0), "no-time")
        self.assertEqual(cp.balances(7)["lifetime"], 0)
        self.assertEqual([q["reason"] for q in cp.quarantine()], ["unknown_payment_time"])

    def test_time_without_offset_and_payment_terms_are_quarantined(self):
        with self.assertRaises(C.Quarantined):
            self.c.order_paid(paid(1, 7, 100.0, processed_at="2026-11-01T12:00:00"))
        with self.assertRaises(C.Quarantined):
            self.c.order_paid(paid(2, 7, 100.0, processed_at="2026-11-01T12:00:00Z", payment_terms={"payment_terms_type": "net"}))
        self.assertEqual(self.bal(7)["lifetime"], 0)

    def test_development_fallback_is_marked(self):
        r = self.c.order_paid(paid(1, 7, 100.0))
        self.assertEqual(r["time_source"], "server_clock_dev")


# ============================================================ V85-02 refunded / void / test orders never earn (E10, E03)
class RefundedSnapshots(Tmp):
    def test_audit_case_fully_refunded_snapshot(self):
        r = self.c.order_paid(paid(2, 8, 120.0, financial_status="refunded"), "refunded")
        self.assertEqual(r["status"], "fully_refunded")
        b = self.bal(8)
        self.assertEqual((b["lifetime"], b["pending"], b["available"]), (0, 0, 0))
        self.clock.t += 40 * DAY
        self.assertEqual(self.c.sync_badges(8), [])
        self.assertEqual(self.c.passport(8), [])
        self.assertTrue(self.c.ledger_consistent(8))

    def test_void_and_test_orders(self):
        self.c.order_paid(paid(1, 8, 120.0, financial_status="voided"))
        self.c.order_paid(paid(2, 8, 120.0, test=True))
        self.assertEqual(self.bal(8)["lifetime"], 0)

    def test_partial_refund_in_snapshot_then_same_refund_webhook(self):
        o = paid(3, 9, 100.0, financial_status="partially_refunded",
                 refunds=[{"id": 77, "order_id": 3, "refund_line_items": [{"subtotal": "30.00", "line_item": {}}]}])
        self.c.order_paid(o, "e1")
        self.assertEqual(self.bal(9)["lifetime"], 70)
        self.assertEqual(self.c.refund_created(refund(77, 3, 30.0), "e2")["status"], "duplicate_refund")
        self.assertEqual(self.bal(9)["lifetime"], 70)

    def test_out_of_order_refund_then_paid_then_update(self):
        self.c.refund_created(refund(5, 4, 40.0), "r")
        self.c.order_paid(paid(4, 9, 100.0), "p")
        self.c.order_updated(dict(paid(4, 9, 100.0), financial_status="partially_refunded",
                                  refunds=[{"id": 5, "refund_line_items": [{"subtotal": "40.00"}]}]), "u")
        self.assertEqual(self.bal(9)["lifetime"], 60)

    def test_orders_updated_full_refund_and_cancel(self):
        self.c.order_paid(paid(6, 9, 100.0), "p6")
        self.c.order_updated(dict(paid(6, 9, 100.0), financial_status="refunded"), "u6")
        self.assertEqual(self.bal(9)["lifetime"], 0)
        self.c.order_paid(paid(7, 9, 50.0), "p7")
        self.c.order_updated(dict(paid(7, 9, 50.0), cancelled_at="2026-12-18T10:00:00-08:00"), "u7")
        self.assertEqual(self.bal(9)["lifetime"], 0)
        for i in range(5):                                       # replays change nothing
            self.c.order_updated(dict(paid(6, 9, 100.0), financial_status="refunded"), "u6")
        self.assertTrue(self.c.ledger_consistent(9))

    def test_reverse_order_of_all_events(self):
        """Same 4 events in every order: refund, cancel(no), update, paid -> one final state."""
        import itertools
        events = [("paid", paid(8, 10, 100.0, processed_at="2026-11-01T12:00:00Z"), "p"),
                  ("refund", refund(81, 8, 25.0), "r"),
                  ("update", dict(paid(8, 10, 100.0), financial_status="partially_refunded",
                                  refunds=[{"id": 81, "refund_line_items": [{"subtotal": "25.00"}]}]), "u")]
        for perm in itertools.permutations(events):
            c = C.Club(self.p("perm-%s.db" % "".join(e[2] for e in perm)), clock=self.clock)
            for kind, data, wid in perm:
                {"paid": c.order_paid, "refund": c.refund_created, "update": c.order_updated}[kind](data, wid)
            self.assertEqual(c.balances(10)["lifetime"], 75, [e[2] for e in perm])


# ============================================================ V85-03 invalid amounts never mint points (E10)
class Amounts(Tmp):
    def test_audit_case_negative_refund(self):
        self.c.order_paid(paid(3, 9, 100.0), "negative")
        with self.assertRaises(C.Quarantined):
            self.c.refund_created(refund(3, 3, -20), "negative-refund")
        self.assertEqual(self.bal(9)["lifetime"], 100)
        self.assertEqual(self.c.quarantine()[-1]["reason"], "negative_amount")

    def test_nan_inf_junk_bool_huge(self):
        self.c.order_paid(paid(1, 9, 100.0))
        for i, bad in enumerate(["NaN", "Infinity", "-inf", "abc", True, None, "1e30", [1]]):
            with self.assertRaises(C.Quarantined, msg=repr(bad)):
                self.c.refund_created({"id": "x%d" % i, "order_id": 1, "refund_line_items": [{"subtotal": bad}]})
        self.assertEqual(self.bal(9)["lifetime"], 100)
        for i, bad in enumerate(["NaN", "-5.00", "inf", "1e12"]):
            with self.assertRaises(C.Quarantined):
                self.c.order_paid({"id": 100 + i, "customer": {"id": 11}, "financial_status": "paid",
                                   "line_items": [{"price": bad, "quantity": 1}]})
        self.assertEqual(self.bal(11)["lifetime"], 0)

    def test_quantity_and_discount_checks(self):
        with self.assertRaises(C.Quarantined):
            self.c.order_paid({"id": 1, "customer": {"id": 11}, "financial_status": "paid", "line_items": [{"price": "10", "quantity": -3}]})
        with self.assertRaises(C.Quarantined):
            self.c.order_paid({"id": 2, "customer": {"id": 11}, "financial_status": "paid",
                               "line_items": [{"price": "10", "quantity": 1, "discount_allocations": [{"amount": "25"}]}]})

    def test_wrong_currency(self):
        with self.assertRaises(C.Quarantined):
            self.c.order_paid(paid(1, 9, 100.0, currency="EUR"))
        self.c.order_paid(paid(2, 9, 100.0, currency="USD"))
        with self.assertRaises(C.Quarantined):
            self.c.refund_created(dict(refund(9, 2, 10.0), transactions=[{"currency": "CAD", "amount": "10.00"}]))
        self.assertEqual(self.bal(9)["lifetime"], 100)

    def test_decimal_rounding_has_no_float_drift(self):
        self.c.order_paid({"id": 1, "customer": {"id": 9}, "financial_status": "paid",
                           "line_items": [{"price": "0.10", "quantity": 3}, {"price": "33.335", "quantity": 3}]})
        self.assertEqual(self.c.orders_of(9)[0]["points"], 100)   # 0.30 + 100.02 (33.34 x 3) = 100.32 -> 100

    def test_over_refund_capped_and_flagged(self):
        self.c.order_paid(paid(1, 9, 100.0))
        self.c.refund_created(refund(1, 1, 80.0))
        self.c.refund_created(refund(2, 1, 80.0))
        self.assertEqual(self.bal(9)["lifetime"], 0)
        self.assertIn("over_refund_capped", [q["reason"] for q in self.c.quarantine()])

    def test_a_refund_can_never_raise_points(self):
        self.c.order_paid(paid(1, 9, 100.0))
        for i, amt in enumerate([0, 0.004, 10, 0]):
            before = self.bal(9)["lifetime"]
            self.c.refund_created(refund("r%d" % i, 1, amt))
            self.assertLessEqual(self.bal(9)["lifetime"], before)

    def test_quarantined_event_dead_letters_at_once_in_the_queue(self):
        q = IB.Inbox(self.p("inbox.db"), SECRET, clock=self.clock)
        body = json.dumps(refund(3, 3, -20)).encode()
        q.receive(body, {"X-Shopify-Topic": "refunds/create", "X-Shopify-Webhook-Id": "neg", "X-Shopify-Hmac-Sha256": IB.sign(body, SECRET)})
        self.assertEqual(q.process({"refunds/create": [self.c.refund_created]}), {"done": 0, "retry": 0, "dead": 1})
        self.assertEqual(q.dead_letters()[0]["last_error"], "Quarantined:negative_amount")


# ============================================================ V85-04 privacy events are never silently "done" (G05, G06)
class Privacy(Tmp):
    def setUp(self):
        super().setUp()
        self.q = IB.Inbox(self.p("inbox.db"), SECRET, clock=self.clock)
        self.rl = S.RateLimiter(self.p("rl.db"), clock=self.clock)
        self.pr = PV.PrivacyRouter(self.p("privacy.db"), self.c, self.q, ratelimit_path=self.p("rl.db"),
                                   wipe_paths=(self.p("rl.db"),), clock=self.clock)

    def send(self, topic, data, wid):
        b = json.dumps(data).encode()
        return self.q.receive(b, {"X-Shopify-Topic": topic, "X-Shopify-Webhook-Id": wid, "X-Shopify-Hmac-Sha256": IB.sign(b, SECRET)})

    def test_audit_case_no_handler_is_dead_with_alert(self):
        self.send("customers/redact", {"customer": {"id": 7}}, "missing-handler")
        self.assertEqual(self.q.process({}), {"done": 0, "retry": 0, "dead": 1})
        self.assertNotIn("done", self.q.status())
        self.assertEqual(self.q.dead_letters()[0]["last_error"], "no_handler")
        self.assertEqual([(a["level"], a["what"]) for a in self.q.alerts()], [("critical", "no_handler")])

    def test_replay_after_handler_exists(self):
        self.c.order_paid(paid(1, 7, 100.0))
        self.send("customers/redact", {"customer": {"id": 7}}, "late-handler")
        self.q.process({})
        self.assertTrue(self.q.replay("late-handler", "staff:owner"))
        self.assertEqual(self.q.process(self.pr.handlers())["done"], 1)
        self.assertEqual(self.c.balances(7)["lifetime"], 0)

    def test_redact_removes_member_data_queue_bodies_and_rate_keys(self):
        self.send("orders/paid", paid(1, 7, 100.0, email="seven@example.test"), "o1")
        self.send("orders/paid", paid(2, 8, 50.0), "o2")
        self.q.process({"orders/paid": [self.c.order_paid]})
        self.rl.hit("customer", "7")
        self.clock.t += 40 * DAY
        self.c.sync_badges(7)
        self.send("customers/redact", {"customer": {"id": 7}}, "redact-7")
        self.assertEqual(self.q.process(self.pr.handlers())["done"], 1)
        ex = self.c.export_customer(7)
        self.assertEqual(sum(len(v) for v in ex.values()), 0)
        self.assertEqual(self.c.balances(8)["lifetime"], 50)        # other members untouched
        db = sqlite3.connect(self.p("inbox.db"))
        bodies = [r[0] for r in db.execute("SELECT body FROM inbox WHERE body IS NOT NULL")]
        db.close()
        self.assertFalse(any("seven@example.test" in b for b in bodies))
        self.assertFalse(any('"id": 7}' in b for b in bodies))                    # incl. the redact event itself
        db = sqlite3.connect(self.p("rl.db"))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM rate_windows WHERE key LIKE 'customer:7'").fetchone()[0], 0)
        db.close()
        self.assertEqual(self.c.liability()["members"], 2)          # tombstoned rows keep the totals right

    def test_redact_replay_is_harmless(self):
        self.c.order_paid(paid(1, 7, 100.0))
        for i in range(3):
            self.send("customers/redact", {"customer": {"id": 7}}, "r-%d" % i)
        self.assertEqual(self.q.process(self.pr.handlers())["done"], 3)
        self.assertEqual(len(self.pr.log()), 3)

    def test_data_request_builds_export_and_sends_nothing(self):
        self.c.order_paid(paid(1, 7, 100.0))
        self.send("customers/data_request", {"customer": {"id": 7}}, "dr-7")
        self.q.process(self.pr.handlers())
        ex = self.pr.exports()
        self.assertEqual(len(ex), 1)
        self.assertEqual(ex[0]["member_club"]["club_orders"][0]["order_id"], "1")

    def test_shop_redact_wipes_and_legal_hold_blocks(self):
        self.c.order_paid(paid(1, 7, 100.0))
        self.rl.hit("customer", "7")
        held = PV.PrivacyRouter(self.p("privacy2.db"), self.c, self.q, legal_hold=True, clock=self.clock)
        self.send("shop/redact", {"shop_domain": SHOP}, "sr-held")
        self.assertEqual(self.q.process(held.handlers())["dead"], 1)
        self.assertEqual(self.c.balances(7)["lifetime"], 100)
        self.send("shop/redact", {"shop_domain": SHOP}, "sr")
        self.assertEqual(self.q.process(self.pr.handlers())["done"], 1)
        self.assertEqual(self.c.liability()["members"], 0)
        db = sqlite3.connect(self.p("rl.db"))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM rate_windows").fetchone()[0], 0)
        db.close()

    def test_app_uninstalled_deletes_nothing_yet(self):
        self.c.order_paid(paid(1, 7, 100.0))
        self.send("app/uninstalled", {"id": 1}, "un")
        self.q.process(self.pr.handlers())
        self.assertEqual(self.c.balances(7)["lifetime"], 100)


# ============================================================ V85-05 lease fencing (G05)
class Fencing(Tmp):
    def setUp(self):
        super().setUp()
        self.q = IB.Inbox(self.p("inbox.db"), SECRET, clock=self.clock)

    def send(self, wid, data=None):
        b = json.dumps(data or {"id": 55}).encode()
        return self.q.receive(b, {"X-Shopify-Topic": "orders/paid", "X-Shopify-Webhook-Id": wid, "X-Shopify-Hmac-Sha256": IB.sign(b, SECRET)})

    def row(self, wid):
        db = sqlite3.connect(self.p("inbox.db"))
        try:
            return db.execute("SELECT status, attempts, last_error, locked_until FROM inbox WHERE webhook_id=?", (wid,)).fetchone()
        finally:
            db.close()

    def test_audit_case_stale_worker_cannot_overwrite(self):
        self.send("lease-event")
        first = self.q._claim("first")
        self.clock.t += IB.LEASE + 1
        second = self.q._claim("second")
        self.assertNotEqual(first[3], second[3])
        self.assertTrue(self.q._finish(second[0], True, second[3]))
        self.assertFalse(self.q._finish(first[0], False, first[3], "stale_worker"))
        self.assertEqual(self.row("lease-event")[:3], ("done", 2, None))

    def test_stale_failure_while_new_owner_still_works(self):
        self.send("e")
        first = self.q._claim("a")
        self.clock.t += IB.LEASE + 1
        second = self.q._claim("b")
        self.assertFalse(self.q._finish(first[0], False, first[3], "boom"))   # old worker reports failure late
        self.assertEqual(self.row("e")[0], "pending")
        self.assertIsNotNone(self.row("e")[3])                                 # new lease still in place
        self.assertTrue(self.q._finish(second[0], True, second[3]))

    def test_retry_dead_and_restart(self):
        self.send("bad")
        calls = []

        def boom(data, wid):
            calls.append(wid)
            raise RuntimeError("temporary")
        for _ in range(IB.MAX_ATTEMPTS):
            self.q.process({"orders/paid": [boom]})
            self.clock.t += 7 * 3600
        self.assertEqual(self.row("bad")[0], "dead")
        self.assertEqual(len(calls), IB.MAX_ATTEMPTS)
        q2 = IB.Inbox(self.p("inbox.db"), SECRET, clock=self.clock)          # "restart": new process, same DB
        self.assertTrue(q2.replay("bad", "staff:owner"))
        self.assertEqual(q2.process({"orders/paid": [lambda d, w: None]})["done"], 1)

    def test_parallel_workers_handle_each_event_once(self):
        for i in range(40):
            self.send("p-%d" % i, {"id": 1000 + i})
        seen, lock = [], threading.Lock()

        def handler(data, wid):
            with lock:
                seen.append(wid)

        def worker(n):
            q = IB.Inbox(self.p("inbox.db"), SECRET, clock=self.clock)
            q.process({"orders/paid": [handler]}, worker="w%d" % n, limit=100)
        ts_ = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
        for t in ts_:
            t.start()
        for t in ts_:
            t.join()
        self.assertEqual(sorted(seen), sorted("p-%d" % i for i in range(40)))
        self.assertEqual(self.q.status().get("done"), 40)


# ============================================================ V85-06 tenant binding (G06, E11)
class Tenant(Tmp):
    def setUp(self):
        super().setUp()
        self.f = F.Founders(self.p("f.db"), clock=self.clock, config=V81)
        self.rl = S.RateLimiter(self.p("rl.db"), clock=self.clock)
        self.g = S.MemberGateway(self.f, self.c, SECRET, self.rl, clock=self.clock, shop_domain=SHOP)
        self.c.order_paid(paid(1, 7, 120.0))

    def qs(self, shop=SHOP, cid="7", **extra):
        return A.sign_app_proxy(dict({"shop": shop, "timestamp": str(self.clock.t), "path_prefix": "/apps/club",
                                      "logged_in_customer_id": cid}, **extra), SECRET)

    def test_audit_case_other_shop_is_401(self):
        self.assertEqual(self.g.handle("/apps/club/summary", self.qs("different-test.myshopify.com"))[0], 401)
        self.assertEqual(self.g.handle("/apps/club/summary", self.qs())[0], 200)

    def test_gateway_without_configured_shop_refuses_everything(self):
        env = os.environ.pop("SHOP_DOMAIN", None)
        try:
            g = S.MemberGateway(self.f, self.c, SECRET, self.rl, clock=self.clock)
            self.assertEqual(g.handle("/apps/club/summary", self.qs())[0], 401)
        finally:
            if env is not None:
                os.environ["SHOP_DOMAIN"] = env

    def test_ambiguous_and_tampered_queries(self):
        good = self.qs()
        self.assertEqual(self.g.handle("/apps/club/summary", good + "&logged_in_customer_id=8")[0], 401)   # repeated
        self.assertEqual(self.g.handle("/apps/club/summary", good + "&shop=" + SHOP)[0], 401)
        self.assertEqual(self.g.handle("/apps/club/summary", good + "&=x")[0], 401)
        self.assertEqual(self.g.handle("/apps/club/summary", self.qs(path_prefix="/apps/other"))[0], 401)
        self.assertEqual(self.g.handle("/apps/club/summary", self.qs(cid="7 OR 1=1"))[0], 401)
        self.assertEqual(self.g.handle("/apps/club/summary", self.qs(shop=SHOP.upper()))[0], 200)       # case-insensitive host

    def test_write_route_needs_post(self):
        self.assertEqual(self.g.handle("/apps/club/redeem", self.qs(), "{}", method="GET")[0], 405)

    def test_inbox_rejects_other_shop_header(self):
        q = IB.Inbox(self.p("inbox.db"), SECRET, clock=self.clock, shop_domain=SHOP)
        b = json.dumps({"id": 1}).encode()
        h = {"X-Shopify-Topic": "orders/paid", "X-Shopify-Webhook-Id": "w", "X-Shopify-Hmac-Sha256": IB.sign(b, SECRET)}
        self.assertEqual(q.receive(b, dict(h, **{"X-Shopify-Shop-Domain": "other.myshopify.com"}))["http"], 401)
        self.assertEqual(q.receive(b, h)["http"], 401)                                                  # header missing
        self.assertEqual(q.receive(b, dict(h, **{"X-Shopify-Shop-Domain": SHOP}))["http"], 200)

    def test_shipping_route_ignores_client_order_and_flag(self):
        calls = []

        class FakeDrops:
            def shipping_plan(self, cid, open_order_id=None, single_parcel_ok=False):
                calls.append((cid, open_order_id, single_parcel_ok))
                return {"shipping": "awaiting_next_order"}
        g = S.MemberGateway(self.f, self.c, SECRET, self.rl, clock=self.clock, shop_domain=SHOP, drops=FakeDrops())
        body = json.dumps({"open_order_id": 999, "single_parcel_ok": True, "customer_id": "8"})
        self.assertEqual(g.handle("/apps/club/drop/shipping", self.qs(), body)[0], 200)
        self.assertEqual(calls, [("7", None, False)])


# ============================================================ V85-07 owner settings validated before activation (E12)
class Settings(Tmp):
    def test_audit_case_negative_catalog_refused(self):
        with self.assertRaises(C.Rejected):
            self.c.set_setting("redeem_catalog", {"invalid": -5}, OWNER_ACTOR)
        self.assertEqual(self.c.setting("redeem_catalog"), {})

    def test_bad_values(self):
        for key, val in [("redeem_catalog", {"x": 0}), ("redeem_catalog", {"x": True}), ("redeem_catalog", {"BAD ID": 5}),
                         ("redeem_catalog", {"x": 10 ** 9}), ("redeem_catalog", []), ("redeem_catalog", {"x": {"points": 5, "evil": 1}}),
                         ("redeem_catalog", {"x": {"points": 5, "valid_from": "2027-01-02T00:00:00Z", "valid_to": "2027-01-01T00:00:00Z"}}),
                         ("points_redemption_live", "yes"), ("tier_thresholds", {"gold": -1}), ("store_timezone", "Mars/Base"),
                         ("store_currency", "usd"), ("unknown", 1)]:
            with self.assertRaises(C.Rejected, msg="%s=%r" % (key, val)):
                self.c.set_setting(key, val, OWNER_ACTOR)

    def test_live_refused_without_catalog_and_catalog_cannot_be_emptied_while_live(self):
        with self.assertRaises(C.Rejected):
            self.c.set_setting("points_redemption_live", True, OWNER_ACTOR)
        self.assertFalse(self.c.setting("points_redemption_live"))
        self.c.set_setting("redeem_catalog", {"r250": 250}, OWNER_ACTOR)
        self.c.set_setting("points_redemption_live", True, OWNER_ACTOR)
        with self.assertRaises(C.Rejected):
            self.c.set_setting("redeem_catalog", {}, OWNER_ACTOR)

    def test_production_needs_a_full_catalog_before_live(self):
        cp = C.Club(self.p("prod.db"), clock=self.clock, env="production")
        with self.assertRaises(C.Rejected):
            cp.set_setting("points_redemption_live", True, OWNER_ACTOR)          # empty catalog
        cp.set_setting("redeem_catalog", {"r250": 250}, OWNER_ACTOR)
        with self.assertRaises(C.Rejected):
            cp.set_setting("points_redemption_live", True, OWNER_ACTOR)          # points-only entry is a demo entry
        full = {"points": 250, "cost_cents": 300, "stock": 1, "budget_cents": 300, "campaign_id": "pilot-1",
                "limit_per_member": 1, "valid_from": "2026-12-01T00:00:00-08:00", "valid_to": "2027-01-01T00:00:00-08:00",
                "approved_by": "staff:owner"}
        cp.set_setting("redeem_catalog", {"r250": full}, OWNER_ACTOR)
        cp.set_setting("points_redemption_live", True, OWNER_ACTOR)
        for i, cid in enumerate((7, 8)):
            cp.order_paid(paid(i + 1, cid, 300.0, processed_at="2026-11-01T12:00:00-08:00"))
        r = cp.redeem(7, "r250", "k-000001")
        self.assertEqual(r["fulfilment"], "not_reserved")
        with self.assertRaises(C.Rejected) as e:
            cp.redeem(8, "r250", "k-000002")                                     # stock 1 / budget used
        self.assertEqual(e.exception.code, "out_of_stock")

    def test_console_validates_proposals_and_checks_version(self):
        f = F.Founders(self.p("f.db"), clock=self.clock, config=V81)
        q = IB.Inbox(self.p("inbox.db"), SECRET, clock=self.clock)
        con = OC.OwnerConsole(self.p("console.db"), f, self.c, q, {"staff:owner": "owner", "staff:m": "manager"}, clock=self.clock)
        with self.assertRaises(C.Rejected):
            con.propose("staff:m", "redeem_catalog", {"invalid": -5})
        a = con.propose("staff:m", "tier_thresholds", {"gold": 400})
        b = con.propose("staff:m", "tier_thresholds", {"gold": 500})
        self.assertTrue(con.decide("staff:owner", b, True))
        with self.assertRaises(OC.Stale):
            con.decide("staff:owner", a, True)                                   # based on the old value
        self.assertEqual(self.c.setting("tier_thresholds"), {"gold": 500})

    def test_console_authenticator_and_local_bind(self):
        f = F.Founders(self.p("f.db"), clock=self.clock, config=V81)
        q = IB.Inbox(self.p("inbox.db"), SECRET, clock=self.clock)
        tokens = {"tok-owner-123": "staff:owner"}
        con = OC.OwnerConsole(self.p("console.db"), f, self.c, q, {"staff:owner": "owner"}, clock=self.clock,
                              authenticate=lambda t: tokens[t])
        with self.assertRaises(OC.Forbidden):
            con.overview("staff:owner")                                          # a bare name is not a login
        self.assertIn("points", con.overview("tok-owner-123"))
        self.assertEqual(con.audit()[0]["actor"], "unauthenticated")
        self.assertTrue(OC.assert_local_bind("127.0.0.1"))
        for host in ("0.0.0.0", "192.168.1.5", "example.com"):
            with self.assertRaises(RuntimeError):
                OC.assert_local_bind(host)


# ============================================================ linked architecture checks
class OneFlow(Tmp):
    def setUp(self):
        super().setUp()
        self.f = F.Founders(self.p("f.db"), clock=self.clock, config=V81)
        self.q = IB.Inbox(self.p("inbox.db"), SECRET, clock=self.clock)
        self.pr = PV.PrivacyRouter(self.p("privacy.db"), self.c, self.q, clock=self.clock)
        self.router = EV.EventRouter(self.q, self.c, founders=self.f, privacy=self.pr)

    def send(self, topic, data, wid):
        b = json.dumps(data).encode()
        return self.q.receive(b, {"X-Shopify-Topic": topic, "X-Shopify-Webhook-Id": wid, "X-Shopify-Hmac-Sha256": IB.sign(b, SECRET)})

    def test_every_queued_topic_has_a_handler_except_documented_ones(self):
        missing = IB.TOPICS - set(self.router.handlers())
        self.assertEqual(missing, set())

    def test_one_event_one_effect_per_module_even_after_partial_failure(self):
        h = self.router.handlers()
        fail = {"n": 1}
        real = h["orders/paid"][-1]

        def flaky(data, wid):
            if fail["n"]:
                fail["n"] -= 1
                raise RuntimeError("club down")
            return real(data, wid)
        h["orders/paid"][-1] = flaky
        self.send("orders/paid", paid(1, 7, 120.0, processed_at="2026-11-01T12:00:00-08:00"), "e1")
        self.assertEqual(self.q.process(h)["retry"], 1)
        self.clock.t += 60
        self.assertEqual(self.q.process(h)["done"], 1)
        self.assertEqual(self.c.balances(7)["lifetime"], 120)
        db = self.f._connect()
        self.assertEqual(db.execute("SELECT COUNT(*) FROM orders WHERE order_id='1'").fetchone()[0], 1)
        db.close()
        self.assertEqual(self.router.reconcile(), {"founders_only": [], "club_only": []})

    def test_same_webhook_2_to_10_times_and_reverse_order(self):
        h = self.router.handlers()
        self.send("refunds/create", refund(9, 1, 20.0), "r1")
        for i in range(10):
            self.send("orders/paid", paid(1, 7, 100.0, processed_at="2026-11-01T12:00:00-08:00"), "p1")
        self.q.process(h)
        self.assertEqual(self.c.balances(7)["lifetime"], 80)

    def test_no_random_pick_left_in_rewards(self):
        with open(os.path.join(os.path.dirname(__file__), "rewards.py")) as fh:
            src = fh.read()
        calls = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr in ("choice", "shuffle", "sample", "randint", "random")]
        self.assertEqual(calls, [])


# ============================================================ backup / restore dry run with the new integrity track (G05, G10)
class Restore(Tmp):
    def test_backup_restore_keeps_quarantine_and_v85_can_still_read(self):
        self.c.order_paid(paid(1, 7, 100.0))
        try:
            self.c.refund_created(refund(2, 1, -5))
        except C.Quarantined:
            pass
        info = self.c.backup(self.p("b.db"))
        self.assertEqual(info["schema_version"], 2)                  # V8.5 "club" track unchanged
        self.c.order_paid(paid(2, 7, 50.0))
        self.c.restore(self.p("b.db"))
        self.assertEqual(self.c.balances(7)["lifetime"], 100)
        self.assertEqual(len(self.c.quarantine()), 1)
        db = sqlite3.connect(self.p("club.db"))
        self.assertEqual(db.execute("SELECT MAX(version) FROM schema_migrations WHERE module='club_integrity'").fetchone()[0], 1)
        db.close()


if __name__ == "__main__":
    unittest.main()
