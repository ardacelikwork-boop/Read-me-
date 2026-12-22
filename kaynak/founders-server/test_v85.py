"""V8.5 infrastructure sprint tests: versioned migrations, inbound webhook queue, Member Club ledger (Ritual Points,
badges, passport), member gateway (isolation, signature freshness, rate limits, safe errors), Ritual Drops without
colour levels, Founders edge cases (100th/101st at the same time, re-activation, wrong account) and concurrency.
All local: SQLite in a temp folder, synthetic customers, fake secrets. Run: python3 -m unittest -v test_v85"""
import csv
import io
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import adapters as A
import club as C
import drops as D
import founders as F
import inbox as IB
import migrations as M
import rewards as R
import security as S
from test_founders import Clock, phone
from test_founders_owner import OWNER, line, order

SECRET = b"local-test-secret-not-real-000000"
OWNER_ACTOR = "staff:owner"
V81 = dict(OWNER, card_model="stock")
DAY = 86400
LA = ZoneInfo("America/Los_Angeles")


def ts(y, m, d, h=12):
    return int(datetime(y, m, d, h, tzinfo=LA).timestamp())


def paid(oid, cid, amount, at=None, discount=0.0, **kw):
    o = order(oid, cid, [line(amount, discount=discount)], **kw)
    if at:
        o["_paid_at"] = at
    return o


def refund(rid, oid, amount, gift_card=False):
    return {"id": rid, "order_id": oid, "refund_line_items": [{"subtotal": amount, "line_item": {"gift_card": gift_card}}]}


class TmpDir(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.clock = Clock(ts(2026, 12, 18))

    def p(self, name):
        return os.path.join(self.dir, name)


# ===================================================================================== migrations (G03 / E05)
class Migrations(TmpDir):
    def test_fresh_db_gets_all_versions_and_rerun_is_noop(self):
        db = M.connect(self.p("m.db"))
        self.assertEqual(C.MIGRATIONS.apply(db), 2)
        self.assertEqual(C.MIGRATIONS.apply(db), 2)
        rows = db.execute("SELECT module, version FROM schema_migrations ORDER BY version").fetchall()
        self.assertEqual(rows, [("club", 1), ("club", 2)])

    def test_upgrade_from_v1_keeps_data(self):
        db = M.connect(self.p("m.db"))
        C.MIGRATIONS.apply(db, target=1)
        db.execute("INSERT INTO club_orders VALUES ('o1','c1',?,'2026-12',10000,0,'paid',0)", (ts(2026, 12, 1),))
        self.assertEqual(C.MIGRATIONS.apply(db), 2)
        self.assertEqual(db.execute("SELECT customer_id FROM club_members").fetchall(), [("c1",)])

    def test_failing_step_rolls_back(self):
        mig = M.Migrator("t", [(1, "ok", "CREATE TABLE a (x INTEGER)"), (2, "bad", "CREATE TABLE b (y INTEGER); INSERT INTO nope VALUES (1)")])
        db = M.connect(self.p("m.db"))
        with self.assertRaises(M.MigrationError):
            mig.apply(db)
        self.assertEqual(mig.current(db), 1)
        self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='b'").fetchone())

    def test_changed_step_is_refused(self):
        db = M.connect(self.p("m.db"))
        M.Migrator("t", [(1, "one", "CREATE TABLE a (x INTEGER)")]).apply(db)
        with self.assertRaises(M.MigrationError):
            M.Migrator("t", [(1, "one", "CREATE TABLE a (x INTEGER, z TEXT)")]).apply(db)

    def test_bad_numbering_refused(self):
        with self.assertRaises(M.MigrationError):
            M.Migrator("t", [(2, "x", "SELECT 1")])


# ===================================================================================== Ritual Points (E10 / D03)
class Points(TmpDir):
    def setUp(self):
        super().setUp()
        self.c = C.Club(self.p("club.db"), clock=self.clock)

    def test_one_point_per_net_dollar_tax_shipping_excluded(self):
        o = paid(1, 7, 92.0, discount=8.0)          # $92 - $8 discount = $84; tax 9 / shipping 7 in payload are ignored
        self.assertEqual(self.c.order_paid(o)["points"], 84)
        b = self.c.balances(7)
        self.assertEqual((b["pending"], b["available"], b["lifetime"]), (84, 0, 84))

    def test_floor_rounding_and_gift_cards_excluded(self):
        o = order(2, 7, [line(10.99), line(50.0, gift_card=True)])
        self.assertEqual(self.c.order_paid(o)["points"], 10)

    def test_available_after_30_days_exactly(self):
        self.c.order_paid(paid(1, 7, 100.0))
        self.clock.t += 30 * DAY - 1
        self.assertEqual(self.c.balances(7)["available"], 0)
        self.clock.t += 1
        self.assertEqual(self.c.balances(7)["available"], 100)

    def test_duplicate_delivery_and_duplicate_order(self):
        o = paid(1, 7, 100.0)
        self.c.order_paid(o, event_id="w1")
        self.assertEqual(self.c.order_paid(o, event_id="w1")["status"], "duplicate_delivery")
        self.assertEqual(self.c.order_paid(o, event_id="w2")["status"], "duplicate_order")
        self.assertEqual(self.c.balances(7)["lifetime"], 100)

    def test_partial_and_full_refund_and_duplicate_refund(self):
        self.c.order_paid(paid(1, 7, 100.0))
        self.assertEqual(self.c.refund_created(refund("r1", 1, 20.5))["points"], -21)  # 100 -> floor(79.5)=79
        self.assertEqual(self.c.refund_created(refund("r1", 1, 20.5))["status"], "duplicate_refund")
        self.assertEqual(self.c.refund_created(refund("r2", 1, 500))["points"], -79)
        self.assertEqual(self.c.balances(7)["lifetime"], 0)
        self.assertTrue(self.c.ledger_consistent(7))

    def test_refund_before_paid_is_parked_then_applied(self):
        self.assertEqual(self.c.refund_created(refund("r1", 1, 30))["status"], "parked")
        self.assertEqual(self.c.order_paid(paid(1, 7, 100.0))["points"], 100)
        self.assertEqual(self.c.balances(7)["lifetime"], 70)
        self.assertTrue(self.c.ledger_consistent(7))

    def test_cancel_before_paid_never_earns(self):
        self.c.order_cancelled({"id": 1, "customer": {"id": 7}})
        self.assertEqual(self.c.order_paid(paid(1, 7, 100.0))["status"], "already_cancelled")
        self.assertEqual(self.c.balances(7)["lifetime"], 0)

    def test_cancel_reverses(self):
        self.c.order_paid(paid(1, 7, 100.0))
        self.assertEqual(self.c.order_cancelled({"id": 1})["points"], -100)
        self.assertEqual(self.c.order_cancelled({"id": 1})["status"], "already_cancelled")
        self.assertTrue(self.c.ledger_consistent(7))

    def test_unpaid_guest_test_orders_earn_nothing(self):
        self.assertEqual(self.c.order_paid(paid(1, 7, 100.0, financial_status="pending"))["status"], "not_paid")
        self.assertEqual(self.c.order_paid(paid(2, 7, 100.0, financial_status="voided"))["status"], "not_paid")
        self.assertEqual(self.c.order_paid(dict(paid(3, 7, 100.0), customer=None))["status"], "guest")
        self.assertEqual(self.c.order_paid(paid(4, 7, 100.0, test=True))["status"], "test_order")
        self.assertEqual(self.c.balances(7)["lifetime"], 0)

    def test_future_order_refused(self):
        with self.assertRaises(C.Rejected):
            self.c.order_paid(paid(1, 7, 100.0, at=self.clock.t + 3600))

    def test_redemption_off_until_owner_sets_value(self):
        self.c.order_paid(paid(1, 7, 300.0, at=self.clock.t - 31 * DAY))
        with self.assertRaises(C.Rejected) as e:
            self.c.redeem(7, "r250", "k1")
        self.assertEqual(e.exception.code, "redemption_off")
        self.assertEqual(self.c.liability()["value_usd"], "6.00")     # V9.1: owner approved 100 points = $2; redemption stays off

    def test_redeem_keeps_lifetime_and_is_idempotent(self):
        self.c.set_setting("redeem_catalog", {"r250": 250}, OWNER_ACTOR)        # V8.6: catalog first, then live (order only)
        self.c.set_setting("points_redemption_live", True, OWNER_ACTOR)
        self.c.order_paid(paid(1, 7, 300.0, at=self.clock.t - 31 * DAY))
        r = self.c.redeem(7, "r250", "k1")
        self.assertEqual(self.c.redeem(7, "r250", "k1"), {"id": r["id"], "duplicate": True})
        b = self.c.balances(7)
        self.assertEqual((b["available"], b["lifetime"], b["redeemed"]), (50, 300, 250))
        with self.assertRaises(C.Rejected):
            self.c.redeem(7, "r250", "k2")
        with self.assertRaises(C.Rejected):
            self.c.redeem(8, "r250", "k1")       # someone else's idempotency key is not a way in

    def test_refund_after_spending_leaves_owed(self):
        self.c.set_setting("redeem_catalog", {"r250": 250}, OWNER_ACTOR)        # V8.6: catalog first, then live (order only)
        self.c.set_setting("points_redemption_live", True, OWNER_ACTOR)
        self.c.order_paid(paid(1, 7, 300.0, at=self.clock.t - 31 * DAY))
        self.c.redeem(7, "r250", "k1")
        self.c.refund_created(refund("r1", 1, 200))
        b = self.c.balances(7)
        self.assertEqual((b["available"], b["owed"], b["lifetime"]), (0, 150, 100))
        self.c.order_paid(paid(2, 7, 200.0, at=self.clock.t - 31 * DAY))
        self.assertEqual(self.c.balances(7)["available"], 50)
        self.assertTrue(self.c.ledger_consistent(7))

    def test_redeem_void_returns_points_once(self):
        self.c.set_setting("redeem_catalog", {"r250": 250}, OWNER_ACTOR)        # V8.6: catalog first, then live (order only)
        self.c.set_setting("points_redemption_live", True, OWNER_ACTOR)
        self.c.order_paid(paid(1, 7, 300.0, at=self.clock.t - 31 * DAY))
        r = self.c.redeem(7, "r250", "k1")
        self.assertTrue(self.c.redeem_void(r["id"], OWNER_ACTOR))
        self.assertFalse(self.c.redeem_void(r["id"], OWNER_ACTOR))
        self.assertEqual(self.c.balances(7)["available"], 300)

    def test_concurrent_redeems_spend_once(self):
        self.c.set_setting("redeem_catalog", {"r250": 250}, OWNER_ACTOR)        # V8.6: catalog first, then live (order only)
        self.c.set_setting("points_redemption_live", True, OWNER_ACTOR)
        self.c.order_paid(paid(1, 7, 300.0, at=self.clock.t - 31 * DAY))
        ok, errs = [], []

        def go(i):
            try:
                ok.append(C.Club(self.p("club.db"), clock=self.clock).redeem(7, "r250", "k%d" % i))
            except C.Rejected as e:
                errs.append(e.code)
        th = [threading.Thread(target=go, args=(i,)) for i in range(12)]
        [t.start() for t in th]
        [t.join() for t in th]
        self.assertEqual(len(ok), 1)
        self.assertEqual(set(errs), {"not_enough_points"})
        self.assertEqual(self.c.balances(7)["redeemed"], 250)

    def test_tiers_off_until_thresholds_approved(self):
        self.c.order_paid(paid(1, 7, 500.0, at=self.clock.t - 31 * DAY))
        self.assertIsNone(self.c.tier(7))
        self.c.set_setting("tier_thresholds", {"gold": 400, "elite": 1200}, OWNER_ACTOR)
        self.assertEqual(self.c.tier(7), "gold")

    def test_month_uses_store_time_zone(self):
        # 2026-12-01 03:00 UTC is still November 30 in Los Angeles
        o = paid(1, 7, 100.0, at=int(datetime(2026, 12, 1, 3, tzinfo=ZoneInfo("UTC")).timestamp()))
        self.c.order_paid(o)
        self.assertEqual(self.c.orders_of(7)[0]["order_id"], "1")
        db = sqlite3.connect(self.p("club.db"))
        self.assertEqual(db.execute("SELECT month FROM club_orders").fetchone()[0], "2026-11")


# ===================================================================================== badges + passport (D07)
class Badges(TmpDir):
    def setUp(self):
        super().setUp()
        self.c = C.Club(self.p("club.db"), clock=self.clock)
        self.n = 0

    def buy(self, y, m, amount=50.0, cid=7):
        self.n += 1
        self.c.order_paid(paid(self.n, cid, amount, at=ts(y, m, 10)))
        return self.n

    def test_purchase_badge_only_after_hold(self):
        self.buy(2026, 12)
        self.assertEqual(self.c.sync_badges(7), [])
        self.clock.t = ts(2027, 1, 10) + 1
        self.assertEqual(self.c.sync_badges(7), ["ARD-PB-001"])

    def test_refund_inside_hold_means_no_badge(self):
        n = self.buy(2026, 12)
        self.c.refund_created(refund("r1", n, 50))
        self.clock.t = ts(2027, 2, 1)
        self.assertEqual(self.c.sync_badges(7), [])

    def test_milestones_and_streaks(self):
        self.clock.t = ts(2027, 9, 1)
        for i in range(12):
            y, m = (2026, 6 + i) if i < 7 else (2027, i - 6)
            self.buy(y, m)
        got = self.c.sync_badges(7)
        for bid in ("ARD-MS-003", "ARD-MS-005", "ARD-MS-010", "ARD-ST-002", "ARD-ST-003", "ARD-ST-006", "ARD-ST-012", "ARD-PB-012"):
            self.assertIn(bid, got)
        self.assertNotIn("ARD-MS-020", got)
        for season in ("SUMMER", "AUTUMN", "WINTER"):
            self.assertIn("ARD-CL-" + season, got)

    def test_missed_month_keeps_streak_badge(self):
        self.clock.t = ts(2027, 6, 1)
        self.buy(2026, 10)
        self.buy(2026, 11)
        self.buy(2026, 12)
        self.assertIn("ARD-ST-003", self.c.sync_badges(7))
        self.buy(2027, 3)   # January and February missed: streak broken
        self.clock.t = ts(2027, 6, 1)
        self.c.sync_badges(7)
        self.assertIn("ARD-ST-003", self.c.badges(7))

    def test_badges_never_cross_customers(self):
        self.clock.t = ts(2027, 6, 1)
        self.buy(2026, 12, cid=7)
        self.c.daily()
        self.assertEqual(self.c.badges(8), {})

    def test_passport_states(self):
        self.buy(2026, 5)
        self.buy(2026, 6)
        self.buy(2026, 12)
        pp = self.c.passport(7)
        self.assertEqual(len(pp), 12)
        st = {x["month"]: x["state"] for x in pp}
        self.assertEqual((st["2026-05"], st["2026-06"], st["2026-07"], st["2026-12"], st["2027-01"]),
                         ("sealed", "sealed", "missed", "pending", "locked"))
        self.assertEqual(self.c.passport(99), [])


# ===================================================================================== inbound queue (G05 / E11)
class Queue(TmpDir):
    def setUp(self):
        super().setUp()
        self.q = IB.Inbox(self.p("inbox.db"), SECRET, clock=self.clock)
        self.c = C.Club(self.p("club.db"), clock=self.clock)
        self.h = {"orders/paid": [self.c.order_paid], "refunds/create": [self.c.refund_created],
                  "orders/cancelled": [self.c.order_cancelled]}

    def send(self, topic, data, wid, secret=SECRET):
        body = json.dumps(data).encode()
        return self.q.receive(body, {"X-Shopify-Topic": topic, "X-Shopify-Webhook-Id": wid, "X-Shopify-Hmac-Sha256": IB.sign(body, secret)})

    def test_bad_signature_unknown_topic_bad_json_too_large(self):
        self.assertEqual(self.send("orders/paid", {"id": 1}, "w1", secret=b"wrong-secret-0000000000000")["http"], 401)
        self.assertEqual(self.send("products/delete", {"id": 1}, "w2")["reason"], "unknown_topic")
        body = b"not json"
        self.assertEqual(self.q.receive(body, {"X-Shopify-Topic": "orders/paid", "X-Shopify-Webhook-Id": "w3",
                                               "X-Shopify-Hmac-Sha256": IB.sign(body, SECRET)})["reason"], "bad_json")
        big = b"{" + b" " * (IB.MAX_BODY + 1) + b"}"
        self.assertEqual(self.q.receive(big, {"X-Shopify-Topic": "orders/paid", "X-Shopify-Webhook-Id": "w4",
                                              "X-Shopify-Hmac-Sha256": IB.sign(big, SECRET)})["reason"], "too_large")
        self.assertEqual(self.q.status()["rejected"], 4)

    def test_secret_required(self):
        with self.assertRaises(ValueError):
            IB.Inbox(self.p("x.db"), b"")

    def test_duplicate_delivery_stored_once(self):
        self.assertEqual(self.send("orders/paid", paid(1, 7, 100.0), "w1")["status"], "queued")
        self.assertEqual(self.send("orders/paid", paid(1, 7, 100.0), "w1")["status"], "duplicate")
        self.q.process(self.h)
        self.assertEqual(self.c.balances(7)["lifetime"], 100)

    def test_reverse_order_refund_then_paid(self):
        self.send("refunds/create", refund("r1", 1, 40), "w1")
        self.send("orders/paid", paid(1, 7, 100.0), "w2")
        self.assertEqual(self.q.process(self.h)["done"], 2)
        self.assertEqual(self.c.balances(7)["lifetime"], 60)

    def test_retry_backoff_then_dead_letter_and_replay(self):
        calls = []

        def flaky(data, wid):
            calls.append(wid)
            raise RuntimeError("downstream down")
        self.send("orders/paid", paid(1, 7, 100.0), "w1")
        self.assertEqual(self.q.process({"orders/paid": [flaky]})["retry"], 1)
        self.assertEqual(self.q.process({"orders/paid": [flaky]})["retry"], 0)   # not due yet (backoff)
        for _ in range(IB.MAX_ATTEMPTS):
            self.clock.t += 7 * 3600
            self.q.process({"orders/paid": [flaky]})
        self.assertEqual(len(calls), IB.MAX_ATTEMPTS)
        dead = self.q.dead_letters()
        self.assertEqual(dead[0]["webhook_id"], "w1")
        self.assertNotIn("100", dead[0]["last_error"])           # no body / amounts in errors
        self.assertTrue(self.q.replay("w1", OWNER_ACTOR))
        self.q.process(self.h)
        self.assertEqual(self.c.balances(7)["lifetime"], 100)

    def test_later_event_for_same_order_waits_for_earlier_retry(self):
        state = {"fail": True}

        def paid_once(data, wid):
            if state["fail"]:
                raise RuntimeError("x")
            self.c.order_paid(data, wid)
        h = {"orders/paid": [paid_once], "orders/cancelled": [self.c.order_cancelled]}
        self.send("orders/paid", paid(1, 7, 100.0), "w1")
        self.send("orders/cancelled", {"id": 1}, "w2")
        self.q.process(h)
        self.assertEqual(self.q.status().get("done", 0), 0)      # cancel did not run before paid
        state["fail"] = False
        self.clock.t += 3600
        self.q.process(h)
        self.assertEqual(self.q.status()["done"], 2)
        self.assertEqual(self.c.balances(7)["lifetime"], 0)

    def test_lease_stops_double_processing(self):
        self.send("orders/paid", paid(1, 7, 100.0), "w1")
        row = self.q._claim("a")
        self.assertIsNotNone(row)
        self.assertIsNone(self.q._claim("b"))                    # leased
        self.clock.t += IB.LEASE + 1
        self.assertIsNotNone(self.q._claim("b"))                 # crashed worker: lease expired

    def test_purge_drops_old_bodies(self):
        self.send("orders/paid", paid(1, 7, 100.0), "w1")
        self.q.process(self.h)
        self.clock.t += 31 * DAY
        self.assertEqual(self.q.purge(), 1)
        self.assertEqual(self.send("orders/paid", paid(1, 7, 100.0), "w1")["status"], "duplicate")


# ===================================================================================== gateway (G06 / E07)
class Gateway(TmpDir):
    def setUp(self):
        super().setUp()
        self.f = F.Founders(self.p("f.db"), clock=self.clock, config=V81)
        self.c = C.Club(self.p("club.db"), clock=self.clock)
        self.rl = S.RateLimiter(self.p("rl.db"), clock=self.clock)
        # V8.6: the gateway is bound to one store (setup change only; no assertion changed)
        self.g = S.MemberGateway(self.f, self.c, SECRET, self.rl, clock=self.clock, shop_domain="ardora-dev.myshopify.com")
        self.c.order_paid(paid(1, 7, 120.0))
        self.c.order_paid(paid(2, 8, 300.0))

    def q(self, cid, **extra):
        params = dict({"shop": "ardora-dev.myshopify.com", "timestamp": str(self.clock.t), "path_prefix": "/apps/club"}, **extra)
        if cid is not None:
            params["logged_in_customer_id"] = str(cid)
        return A.sign_app_proxy(params, SECRET)

    def test_member_sees_only_own_data_even_if_body_names_another(self):
        code, out = self.g.handle("/apps/club/summary", self.q(7), json.dumps({"customer_id": 8}))
        self.assertEqual((code, out["balances"]["lifetime"]), (200, 120))
        code, out = self.g.handle("/apps/club/orders", self.q(7) + "&customer_id=8")
        self.assertEqual(code, 401)                               # extra unsigned params break the signature
        code, out = self.g.handle("/apps/club/orders", self.q(7, customer_id="8"))
        self.assertEqual([o["order_id"] for o in out["orders"]], ["1"])   # signed but ignored: id comes from login only

    def test_unsigned_tampered_stale_and_logged_out(self):
        self.assertEqual(self.g.handle("/apps/club/summary", "logged_in_customer_id=7")[0], 401)
        good = self.q(7)
        self.assertEqual(self.g.handle("/apps/club/summary", good.replace("logged_in_customer_id=7", "logged_in_customer_id=8"))[0], 401)
        old = self.q(7, timestamp=str(self.clock.t - 600))
        self.assertEqual(self.g.handle("/apps/club/summary", old)[0], 401)
        self.assertEqual(self.g.handle("/apps/club/summary", self.q(None))[1], {"error": "login_required"})
        kinds = [e["kind"] for e in self.f.security_log()]
        self.assertIn("app_proxy_bad_signature", kinds)
        self.assertIn("app_proxy_stale", kinds)

    def test_rate_limits(self):
        codes = [self.g.handle("/apps/club/summary", self.q(7), ip="198.51.100.4")[0] for _ in range(65)]
        self.assertEqual(codes.count(429), 5)
        self.clock.t += 61
        self.assertEqual(self.g.handle("/apps/club/summary", self.q(7))[0], 200)
        writes = [self.g.handle("/apps/club/redeem", self.q(8), json.dumps({"reward_id": "x", "idempotency_key": "k%07d" % i}))[0] for i in range(12)]
        self.assertEqual(writes.count(429), 2)

    def test_safe_errors_and_no_internal_details(self):
        code, out = self.g.handle("/apps/club/redeem", self.q(7), json.dumps({"reward_id": "x", "idempotency_key": "abcdefgh"}))
        self.assertEqual((code, out), (400, {"error": "redemption_off"}))
        self.assertEqual(self.g.handle("/apps/club/summary", self.q(7), "{bad")[0], 400)
        self.assertEqual(self.g.handle("/apps/club/nope", self.q(7))[0], 404)

        def boom(cid):
            raise RuntimeError("database file /secret/path locked")
        self.c.summary = boom
        code, out = self.g.handle("/apps/club/summary", self.q(7))
        self.assertEqual((code, out), (500, {"error": "temporarily_unavailable"}))
        self.assertNotIn("/secret/path", json.dumps(self.f.security_log()))

    def test_card_view_has_no_activation_number_or_qr(self):
        b = self.f.card_batch_generate(OWNER_ACTOR)
        self.f.print_export(b["batch_id"], OWNER_ACTOR, owner_approved=True)
        self.f.print_confirm(b["batch_id"], OWNER_ACTOR)
        self.f.phone_verified(7, phone(7))
        self.f.order_paid(order(1007, 7, [line(120)]))
        code, out = self.g.handle("/apps/club/card", self.q(7))
        self.assertEqual((code, out["founder"], out["collection_no"], out["qr"]), (200, True, "001/100", None))
        self.assertNotRegex(json.dumps(out), r"0\d{15}")
        self.assertEqual(self.g.handle("/apps/club/card", self.q(8))[1], {"founder": False})

    def test_short_secret_refused(self):
        with self.assertRaises(ValueError):
            S.MemberGateway(self.f, self.c, b"short", self.rl)


# ===================================================================================== Founders edge cases (G05 / E09)
class FoundersEdges(TmpDir):
    def setUp(self):
        super().setUp()
        self.path = self.p("f.db")
        self.f = F.Founders(self.path, clock=self.clock, config=V81)
        b = self.f.card_batch_generate(OWNER_ACTOR)
        out = self.f.print_export(b["batch_id"], OWNER_ACTOR, owner_approved=True)
        rows = csv.DictReader(io.StringIO(out["csv"]))
        self.fields = rows.fieldnames
        self.numbers = {r["serial"]: r["activation_number"].replace(" ", "") for r in rows}
        self.f.print_confirm(b["batch_id"], OWNER_ACTOR)

    def join(self, cid, amount=120.0, f=None):
        f = f or self.f
        f.phone_verified(cid, phone(cid))
        return f.order_paid(order(1000 + cid, cid, [line(amount)]))

    def test_100th_and_101st_at_the_same_time(self):
        for c in range(1, 99):
            self.join(c)
        res = {}

        def go(cid):
            res[cid] = self.join(cid, f=F.Founders(self.path, clock=self.clock, config=V81))
        th = [threading.Thread(target=go, args=(c,)) for c in (99, 100, 101)]
        [t.start() for t in th]
        [t.join() for t in th]
        winners = [c for c, r in res.items() if r]
        self.assertEqual(len(winners), 2)
        self.assertEqual(self.f.stats()["claimed"], 100)
        db = sqlite3.connect(self.path)
        self.assertEqual(db.execute("SELECT COUNT(DISTINCT seat_no), MAX(seat_no) FROM members").fetchone(), (100, 100))

    def test_threshold_is_100_after_discounts_without_tax_shipping(self):
        self.f.phone_verified(5, phone(5))
        self.assertIsNone(self.f.order_paid(order(2005, 5, [line(105.0, discount=6.0)])))   # $99 net: no seat
        self.f.phone_verified(6, phone(6))
        self.assertIsNotNone(self.f.order_paid(order(2006, 6, [line(100.0)])))

    def test_activation_once_wrong_account_and_reactivation(self):
        r = self.join(1)
        serial = r["card"]["serial"]
        self.f.card_advance(serial, "packed")
        self.f.card_advance(serial, "shipped", carrier="USPS", tracking_number="T1")
        num = self.numbers[serial]
        self.join(2)
        with self.assertRaises(F.Rejected):                       # another member's account
            self.f.activation_start(2, num, phone(2))
        self.f.activation_start(1, num, phone(1))
        self.f.activation_confirm(1, num, phone(1), True)
        with self.assertRaises(F.Rejected):                       # second activation of the same card
            self.f.activation_start(1, num, phone(1))

    def test_activation_number_never_in_logs(self):
        r = self.join(1)
        serial = r["card"]["serial"]
        self.f.card_advance(serial, "packed")
        self.f.card_advance(serial, "shipped", carrier="USPS", tracking_number="T1")
        num = self.numbers[serial]
        try:
            self.f.activation_start(3, num, phone(3))
        except F.Rejected:
            pass
        self.f.activation_start(1, num, phone(1))
        self.f.activation_confirm(1, num, phone(1), True)
        db = sqlite3.connect(self.path)
        dump = "\n".join(db.iterdump())
        self.assertNotIn(num, dump)
        self.assertNotIn(num[:8] + " " + num[8:], dump)

    def test_physical_card_nameless_digital_card_named(self):
        self.assertFalse(self.f.cfg["print_name"])
        self.assertFalse([c for c in self.fields if "name" in c.lower()], self.fields)   # print file: no names
        self.assertNotIn("qr", " ".join(self.fields).lower())


# ===================================================================================== Ritual Drops without colours (E09)
class DropsV85(TmpDir):
    def test_levels_are_privileges_not_colours(self):
        self.assertEqual(D.LEVELS, ("keepsake", "vanity", "atelier", "signature"))
        with open(D.__file__) as fh:
            src = fh.read()
        for word in ("'blue'", "'pink'", "'golden'", '"blue"', '"pink"', '"golden"'):
            self.assertNotIn(word, src.split("OLD_LEVELS")[0] + src.split("def _migrate_levels")[1].split("def _cfg_problems")[1])
        for _, _, _, accent in D.THEMES.values():
            r, g, b = (int(accent[i:i + 2], 16) for i in (1, 3, 5))
            self.assertTrue(r >= g >= b, "accent %s outside the gold/ivory family" % accent)

    def test_program_off_by_default(self):
        f = F.Founders(self.p("f.db"), clock=self.clock, config=V81)
        d = D.Drops(f)
        self.assertEqual(d.config()[0], "off")

    def test_v83_database_is_migrated(self):
        path = self.p("old.db")
        f = F.Founders(path, clock=self.clock, config=V81)
        db = f._connect()
        old_schema = D.SCHEMA
        for new, old in D.OLD_LEVELS.items():
            old_schema = old_schema.replace("'%s'" % old, "'%s'" % new)
        db.executescript(old_schema)
        cfg = dict(D.DEFAULTS, thresholds={"blue": 100.0, "pink": 200.0, "red": 300.0, "golden": 400.0},
                   level_cost_cap={"blue": 4.0, "pink": 7.0, "red": 11.0, "golden": 18.0}, tier_cap={"member": "red", "gold": "golden", "elite": "golden"})
        db.execute("INSERT INTO drop_program(id,status,config,updated_at) VALUES (1,'off',?,0)", (json.dumps(cfg),))
        db.execute("INSERT INTO drop_pool VALUES ('2026-12','pink','G-P1',0)")
        db.execute("INSERT INTO drop_entitlements(customer_id,month,level,earned_level,gift_sku,spend,tier,status,reel,open_until,updated_at) "
                   "VALUES ('7','2026-12','pink','red','G-P1',250,'member','revealed',?,0,0)", (json.dumps([{"level": "blue"}, {"level": "pink"}]),))
        db.commit()
        db.close()
        d = D.Drops(f)
        db = f._connect()
        self.assertEqual(db.execute("SELECT level FROM drop_pool").fetchone()[0], "vanity")
        lv, earned, reel = db.execute("SELECT level, earned_level, reel FROM drop_entitlements").fetchone()
        self.assertEqual((lv, earned), ("vanity", "atelier"))
        self.assertEqual([c["level"] for c in json.loads(reel)], ["keepsake", "vanity"])
        self.assertEqual(d.config()[1]["tier_cap"]["member"], "atelier")
        self.assertFalse(D._migrate_levels(db))                   # idempotent
        db.close()


if __name__ == "__main__":
    unittest.main()


# ===================================================================================== checkout simulation + catalog (F04 / F09 / F10)
import catalog as CAT          # noqa: E402
import checkout_sim as SIM     # noqa: E402


class CheckoutSim(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = SIM.Sim().run()

    def test_queue_handles_every_event_once(self):
        self.assertEqual(self.r["processed"], {"done": 9, "retry": 0, "dead": 0})
        self.assertEqual(self.r["queue_after_receive"]["pending"], 9)   # the duplicate delivery was not stored twice

    def test_points_per_outcome(self):
        p = {k: v["lifetime"] for k, v in self.r["points"].items()}
        self.assertEqual(p, {"501": 100, "502": 0, "503": 98, "505": 96, "506": 0, "508": 0})

    def test_founders_only_for_the_100_dollar_order_that_stayed(self):
        self.assertEqual((self.r["founders"]["members"], self.r["founders"]["remaining"]), (1, 99))
        self.assertEqual(self.r["card_stock"], {"stock": 99, "bound": 1, "void": 0})

    def test_selfnamed_never_called(self):
        self.assertTrue(all(not x["sent"] for x in self.r["selfnamed_dry_runs"]))
        self.assertEqual(self.r["selfnamed_refusals"], [{"create_order": "owner_approval_required"}, {"set_price": "owner_approval_required"}])

    def test_points_mature_and_badge_after_30_days(self):
        self.assertEqual(self.r["after_30_days"]["points_501"]["available"], 100)
        self.assertIn("ARD-PB-001", self.r["after_30_days"]["new_badges"]["501"])
        lia = self.r["liability"]                                     # V9.1: 100 points = $2
        self.assertEqual(lia["value_usd"], "%.2f" % ((lia["pending"] + lia["available"]) * 2 / 100))


class Catalog(unittest.TestCase):
    def test_seven_singles_two_sets_all_temporary(self):
        rep = CAT.catalog_report()
        self.assertEqual((rep["singles"], rep["sets"], rep["temporary_prices"], rep["placeholder_images"]), (7, 2, 9, 9))

    def test_mapping_check_reports_without_changes(self):
        sn = CAT.SelfnamedTestAdapter()
        variants = [{"sku": s, "variant_id": i, "created_by": "selfnamed_app"} for i, s in enumerate(CAT.CATALOG)]
        variants[0]["created_by"] = "csv_import"
        variants.append(dict(variants[1]))
        variants.append({"sku": "OLD-BAKUCHIOL", "variant_id": 99})
        out = sn.check_mapping(variants)
        self.assertEqual(out["not_from_selfnamed_app"], ["S0102"])
        self.assertEqual(out["duplicate"], ["A5848"])
        self.assertEqual(out["unknown"], ["OLD-BAKUCHIOL"])
        self.assertEqual(out["changes_made"], 0)

    def test_dry_run_splits_supplier_and_own_items(self):
        out = CAT.SelfnamedTestAdapter().dry_run_order({"line_items": [{"sku": "A5857", "quantity": 1}, {"sku": "ARD-CARD", "quantity": 1}, {"sku": "X1"}]})
        self.assertEqual((out["would_send_to_selfnamed"], out["ardora_own_items"], out["unknown_skus"], out["sent"]),
                         ([{"sku": "A5857", "quantity": 1}], [{"sku": "ARD-CARD", "quantity": 1}], ["X1"], False))

    def test_blocked_actions(self):
        sn = CAT.SelfnamedTestAdapter()
        for name in CAT.SelfnamedTestAdapter.BLOCKED:
            with self.assertRaises(CAT.Refused):
                getattr(sn, name)()
        self.assertEqual(len(sn.refusals), len(CAT.SelfnamedTestAdapter.BLOCKED))


# ===================================================================================== owner console (E12)
import owner_console as OC     # noqa: E402


class Console(unittest.TestCase):
    def setUp(self):
        self.sim = SIM.Sim()
        self.sim.run()
        roles = {"staff:owner": "owner", "staff:m": "manager", "staff:s": "support", "staff:x": "fulfilment"}
        self.c = OC.OwnerConsole(os.path.join(self.sim.dir, "console.db"), self.sim.f, self.sim.club, self.sim.q, roles, clock=self.sim.clock)

    def test_overview_roles(self):
        ov = self.c.overview("staff:owner")
        self.assertEqual(ov["points"]["members"], 3)
        self.assertIn("points_liability", [a["what"] for a in ov["alerts"]])
        self.assertEqual(set(self.c.overview("staff:s")), {"data", "founders", "alerts"})
        with self.assertRaises(OC.Forbidden):
            self.c.overview("staff:x")
        with self.assertRaises(OC.Forbidden):
            self.c.overview("staff:unknown")

    def test_two_step_approval(self):
        cid = self.c.propose("staff:m", "tier_thresholds", {"gold": 400, "elite": 1200})
        self.assertIsNone(self.sim.club.tier(501))
        with self.assertRaises(OC.Forbidden):
            self.c.decide("staff:m", cid, True)
        self.assertTrue(self.c.decide("staff:owner", cid, True))
        self.assertFalse(self.c.decide("staff:owner", cid, True))       # decided once
        self.assertEqual(self.sim.club.tier(501), "member")
        with self.assertRaises(ValueError):
            self.c.propose("staff:m", "anything_else", 1)

    def test_export_has_no_personal_data(self):
        out = self.c.export_points("staff:owner")
        self.assertNotIn("501", out)
        self.assertEqual(out.splitlines()[0], "member,pending,available,lifetime,owed")
        with self.assertRaises(OC.Forbidden):
            self.c.export_points("staff:m")

    def test_audit_records_denials(self):
        try:
            self.c.export_points("staff:m")
        except OC.Forbidden:
            pass
        last = self.c.audit()[-1]
        self.assertEqual((last["actor"], last["action"], last["allowed"]), ("staff:m", "export", 0))


# ===================================================================================== backup / restore (G10)
class BackupRestore(TmpDir):
    def test_club_backup_restore_round_trip(self):
        c = C.Club(self.p("club.db"), clock=self.clock)
        c.order_paid(paid(1, 7, 120.0))
        info = c.backup(self.p("b.db"))
        self.assertEqual((info["integrity"], info["schema_version"], info["ledger_rows"]), ("ok", 2, 1))
        c.order_paid(paid(2, 7, 50.0))                     # change after the backup
        self.assertEqual(c.balances(7)["lifetime"], 170)
        c.restore(self.p("b.db"))
        self.assertEqual(c.balances(7)["lifetime"], 120)
        self.assertTrue(c.ledger_consistent(7))

    def test_restore_refuses_damaged_and_upgrades_old(self):
        c = C.Club(self.p("club.db"), clock=self.clock)
        with open(self.p("bad.db"), "wb") as fh:
            fh.write(b"SQLite format 3\x00" + b"\x00" * 200)
        with self.assertRaises(Exception):
            c.restore(self.p("bad.db"))
        old = M.connect(self.p("old.db"))
        C.MIGRATIONS.apply(old, target=1)
        old.execute("INSERT INTO club_orders VALUES ('o1','7',?,'2026-12',10000,0,'paid',0)", (self.clock.t,))
        old.close()
        c.restore(self.p("old.db"))
        db = M.connect(self.p("club.db"))
        self.assertEqual(db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], 2)
        db.close()

    def test_founders_backup_restore(self):
        f = F.Founders(self.p("f.db"), clock=self.clock, config=V81)
        f.card_batch_generate(OWNER_ACTOR)
        self.assertEqual(f.backup(self.p("fb.db"))["integrity"], "ok")
        f.restore(self.p("fb.db"))
        self.assertEqual(f.card_stock()["stock"], 100)
