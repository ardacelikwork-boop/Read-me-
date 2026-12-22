"""V9.1: common member identity for both channels, one Founders pool, lots and recall, approved rules, routing, public HTTP side,
sign-in hardening, scheduled backups. Everything runs on synthetic data in temporary folders."""
import base64
import http.client
import json
import multiprocessing as mp
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import adapters as A
import backup as B
import backup_job as BJ
import catalog as CAT
import checkout_sim as CS
import club as C
import edge_server as ES
import inbox as IB
import founders as F
import localinv as L
import localmember as LM
import opsadmin as O
import rules
import service as SV
import staffauth as SA
import vault as V

HERE = os.path.dirname(os.path.abspath(__file__))
SHOP, SECRET, T0, DAY = "ardora-dev.myshopify.com", b"development-only-shopify-secret-000", 1797696000, 86400   # 2026-12-19 LA
CFG = {"provisional_days": 30, "cards_require_final": False, "card_with_first_order": True, "card_model": "stock"}
order, li = CS.order, CS.li


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def seat_worker(args):
    """One process of the race for the last Founders number: an online webhook or a local sale."""
    folder, kind, cid = args
    sv = SV.Services(folder, env={}, clock=lambda: T0 + 60, founders_config=CFG)
    if kind == "online":
        body = json.dumps(order(5000 + cid, cid, [li("A5857", 120.0)], _paid_at=T0)).encode()
        sv.inbox.receive(body, {"X-Shopify-Topic": "orders/paid", "X-Shopify-Webhook-Id": f"race-{cid}", "X-Shopify-Shop-Domain": SHOP,
                                "X-Shopify-Hmac-Sha256": IB.sign(body, SECRET)})
    for _ in range(40):
        sv.tick()
        if sv.inbox.status().get("pending", 0) == 0:
            break
        time.sleep(0.02)
    return True


def last_unit_worker(args):
    folder, token, n = args
    li2 = L.LocalInventory(O.OpsStore(os.path.join(folder, "owner.db"), SHOP, clock=lambda: T0))
    try:
        li2.create_sale(token, {"lines": [{"sku": "L-A5857", "qty": 1}], "delivery": {"method": "pickup"}, "payment": "cash", "complete": True,
                                "request_id": f"last-unit-{n:04d}"})
        return "sold"
    except O.OpsError as e:
        return e.code


def code_worker(args):
    folder, code, cid = args
    try:
        return L.LocalInventory(O.OpsStore(os.path.join(folder, "owner.db"), SHOP, clock=lambda: T0)).claim(cid, code)["status"]
    except O.OpsError as e:
        return e.code


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir, self.clock, self.n = os.path.join(self.tmp.name, "data"), Clock(T0), 0
        self.sv = SV.Services(self.dir, env={}, clock=self.clock, founders_config=CFG)
        self.f, self.club, self.li = self.sv.founders, self.sv.club, self.sv.local
        b = self.f.card_batch_generate("staff:owner")
        self.f.print_export(b["batch_id"], "staff:owner", owner_approved=True)
        self.f.print_confirm(b["batch_id"], "staff:owner")
        s = self.sv.store
        self.owner = s.bootstrap_owner("owner-one")
        self.op = s.add_staff(self.owner, "operator-one", "operator")
        self.viewer = s.add_staff(self.owner, "viewer-one", "viewer")
        s.seed_catalog(self.owner)
        self.li.seed_demo(self.owner)

    def rid(self):
        self.n += 1
        return f"v91-test-{self.n:05d}"

    def code(self, fn, *a, **kw):
        with self.assertRaises(O.OpsError) as e:
            fn(*a, **kw)
        return e.exception.code

    def sale(self, member=None, qty=3, sku="L-A5857", **kw):
        body = {"lines": [{"sku": sku, "qty": qty}], "delivery": {"method": "pickup"}, "payment": "cash", "complete": True, "request_id": self.rid()}
        if member is not None:
            body["member_code"] = self.li.member_code(member)["code"]
        return self.li.create_sale(self.op, dict(body, **kw))

    def act(self, s, act, who=None, **kw):
        return self.li.sale_action(who or self.owner, s["id"], act, dict({"expected_version": s["version"], "request_id": self.rid()}, **kw))

    def refund(self, s, **kw):
        return self.act(s, "refund", **dict({"restock": True, "reason": "unopened"}, **kw))

    def item(self, sku="L-A5857"):
        return next(i for i in self.li.items(self.owner) if i["sku"] == sku)

    def receive(self, qty, lot="", expiry=None, sku="L-A5857", **kw):
        return self.li.adjust(self.op, sku, dict({"kind": "receive", "qty": qty, "batch": lot, "expiry": expiry,
                                                  "expected_version": self.item(sku)["version"], "request_id": self.rid()}, **kw))

    def recall(self, lot, on=True, who=None, sku="L-A5857"):
        return self.li.recall(who or self.op, sku, {"lot": lot, "on": on, "reason": "supplier notice", "request_id": self.rid()})

    def online(self, topic, data, wid=None):
        body = json.dumps(data).encode()
        self.n += 1
        return self.sv.inbox.receive(body, {"X-Shopify-Topic": topic, "X-Shopify-Webhook-Id": wid or f"web-{self.n}", "X-Shopify-Shop-Domain": SHOP,
                                            "X-Shopify-Hmac-Sha256": IB.sign(body, SECRET)})

    def tick(self):
        out = self.sv.tick()
        self.assertEqual((out["inbox"]["retry"], out["inbox"]["dead"]), (0, 0), self.sv.inbox.dead_letters())
        return out

    def seat(self, cid):
        m = self.sv.member_view(cid)["founders"]
        return m and m["number"]

    def rows(self, db, sql, *a):
        c = sqlite3.connect(self.sv.paths[db])
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()


class LocalMembership(Base):
    def test_local_sale_earns_what_the_same_online_order_earns(self):
        for cid, n in ((701, 1), (702, 2)):
            self.f.phone_verified(cid, f"+1415555070{n}")
        self.sale(701, qty=3)                                                     # 3 x 36.00 = 108.00
        self.online("orders/paid", order(9001, 702, [li("A5857", 36.0, 3)], _paid_at=T0))
        self.tick()
        a, b = self.sv.member_view(701), self.sv.member_view(702)
        self.assertEqual(a["points"], {"pending": 108, "available": 0})
        self.assertEqual(a["points"], b["points"])
        self.assertEqual({a["founders"]["number"], b["founders"]["number"]}, {"001/100", "002/100"})
        self.clock.t += 30 * DAY + 60
        self.assertEqual(self.club.balances(701), self.club.balances(702))
        self.assertEqual(self.club.balances(701)["available"], 108)
        self.sv.tick()
        self.assertEqual(self.club.badges("701"), self.club.badges("702"))
        self.assertTrue(self.club.badges("701"))

    def test_points_and_threshold_use_net_product_money_only(self):
        self.f.phone_verified(703, "+14155550703")
        self.sale(703, qty=3, discount="8.01", tax="8.10", delivery={"method": "uber", "fee": "12.00", "cost": "11.00"})     # 99.99 net
        self.tick()
        self.assertEqual(self.sv.member_view(703)["points"]["pending"], 99)
        self.assertIsNone(self.seat(703))
        self.sale(703, qty=3, discount="8.00")                                    # exactly 100.00
        self.tick()
        self.assertEqual(self.sv.member_view(703)["points"]["pending"], 199)
        self.assertEqual(self.seat(703), "001/100")

    def test_cash_card_and_link_all_count_and_a_sale_without_member_earns_nothing(self):
        for p in ("cash", "card", "link"):
            self.sale(704, qty=1, payment=p)
        self.sale(qty=1)
        self.assertEqual(self.sv.tick()["local_events"], 3)
        self.assertEqual(self.sv.member_view(704)["points"]["pending"], 108)
        self.assertEqual(self.rows("club", "SELECT COUNT(*) FROM club_orders")[0][0], 3)

    def test_nothing_is_earned_before_the_money_and_the_handover(self):
        s = self.sale(705, qty=3, complete=False, reserve=True)
        self.assertEqual(self.sv.tick()["local_events"], 0)
        s = self.act(s, "pay")
        self.assertEqual(self.sv.tick()["local_events"], 0)
        self.act(s, "cancel", reason="changed mind")
        self.assertEqual(self.sv.tick()["local_events"], 0)
        self.assertEqual(self.sv.member_view(705)["points"], {"pending": 0, "available": 0})
        self.assertEqual(self.item()["on_hand"], 9)

    def test_partial_and_full_refund_keep_stock_money_points_and_founders_together(self):
        self.f.phone_verified(706, "+14155550706")
        s = self.sale(706, qty=3)
        self.tick()
        self.assertEqual(self.seat(706), "001/100")
        s = self.refund(s, lines=[{"sku": "L-A5857", "qty": 1}])                  # 72.00 left
        self.tick()
        self.assertEqual((self.sv.member_view(706)["points"]["pending"], self.item()["on_hand"]), (72, 7))
        self.assertIsNone(self.seat(706))                                         # below 100 in the first 30 days: number goes back
        self.refund(s)
        self.tick()
        self.assertEqual((self.sv.member_view(706)["points"]["pending"], self.item()["on_hand"]), (0, 9))
        r = self.li.report(self.owner, "month", "2026-12")
        self.assertEqual((r["net_revenue"], r["reconciliation"]["all"]), ("0.00", True))
        self.assertTrue(self.club.ledger_consistent("706"))
        self.assertEqual(self.f.stats()["claimed"] if "claimed" in self.f.stats() else self.rows("members", "SELECT COUNT(*) FROM members")[0][0], 0)

    def test_repeated_delivery_never_counts_twice(self):
        self.sale(707, qty=2)
        self.sv.local.relay(self.sv.inbox)
        self.sv.store._tx(lambda db: db.execute("UPDATE li_events SET delivered_at=NULL"))      # crash between the two databases
        self.assertEqual(self.sv.local.relay(self.sv.inbox), 1)
        self.tick()
        c = sqlite3.connect(self.sv.paths["inbox"])                                             # and the worker runs it again
        c.execute("UPDATE inbox SET status='pending', done_at=NULL")
        c.execute("DELETE FROM inbox_effects")
        c.commit()
        c.close()
        self.tick()
        self.assertEqual(self.sv.member_view(707)["points"]["pending"], 72)
        self.assertEqual(self.rows("members", "SELECT COUNT(*) FROM orders")[0][0], 1)

    def test_waiting_for_phone_works_for_a_local_order(self):
        self.sale(708, qty=3)
        self.tick()
        v = self.sv.member_view(708)
        self.assertEqual((v["founders"], v["founders_waiting_for_phone"], v["phone_verified"]), (None, True, False))
        self.f.phone_verified(708, "+14155550708")
        self.assertEqual(self.seat(708), "001/100")

    def test_card_of_a_local_order_is_for_handover_not_for_a_parcel(self):
        self.f.phone_verified(709, "+14155550709")
        self.f.phone_verified(710, "+14155550710")
        self.sale(709, qty=3)
        self.online("orders/paid", order(9010, 710, [li("A5857", 120.0)], _paid_at=T0))
        self.sv.local.relay(self.sv.inbox)
        self.sv.inbox.process(self.sv.router.handlers())
        packs = {json.loads(p)["order_id"]: json.loads(p) for (p,) in self.rows("members", "SELECT payload FROM outbox WHERE action='card_pack_with_order'")}
        self.assertEqual(packs["LS-000001"]["channel"], "local_handover")
        self.assertNotIn("ship_with_order", packs["LS-000001"])
        self.assertEqual(packs["9010"]["ship_with_order"], "9010")
        serial = {r[0]: r[1] for r in self.rows("members", "SELECT customer_id, serial FROM cards WHERE customer_id IS NOT NULL")}
        for cid in ("709", "710"):
            self.f.card_advance(serial[cid], "packed")
        self.f.card_advance(serial["709"], "shipped", carrier="hand")             # handed over in person: no tracking number
        with self.assertRaises(F.Rejected) as e:
            self.f.card_advance(serial["710"], "shipped", carrier="hand", tracking_number="x")
        self.assertEqual(e.exception.code, "tracking_required")

    def test_month_of_a_late_link_is_the_month_it_was_paid(self):
        s = self.sale(qty=2)
        code = self.li.claim_code(self.op, s["id"], {"request_id": self.rid()})["code"]
        self.clock.t += 20 * DAY                                                 # January
        self.assertEqual(self.li.claim(711, code)["status"], "linked")
        self.tick()
        self.assertEqual(self.sv.drops.month_spend(sqlite3.connect(self.sv.paths["members"]), "711", "2026-12"), 72.0)
        self.assertEqual(self.club.orders_of(711)[0]["available_at"], T0 + 30 * DAY)

    def test_programs_that_wait_for_a_decision_stay_off(self):
        self.f.phone_verified(712, "+14155550712")
        self.sale(712, qty=3)
        self.tick()
        self.assertEqual(self.sv.drops.evaluate("712")["status"], "program_off")
        self.assertFalse(self.club.setting("points_redemption_live"))
        with self.assertRaises(C.Rejected):
            self.club.redeem(712, "any", "k" * 10)


class Codes(Base):
    def test_member_code_once_ten_minutes_newest_only(self):
        old, new = self.li.member_code(720)["code"], self.li.member_code(720)["code"]
        self.assertRegex(new, r"^[2-9A-Z]{4}-[2-9A-Z]{4}$")
        sell = lambda c: self.sale(qty=1, member_code=c)  # noqa: E731
        self.assertEqual(self.code(sell, old), "code_not_valid")
        self.assertEqual(sell(new.lower().replace("-", " "))["member"]["ref"], "…720")
        self.assertEqual(self.code(sell, new), "code_not_valid")
        late = self.li.member_code(720)["code"]
        self.clock.t += 601
        self.assertEqual(self.code(sell, late), "code_not_valid")
        self.assertEqual(self.item()["on_hand"], 8)                               # refused sales took nothing

    def test_codes_are_not_stored_or_logged(self):
        s = self.sale(qty=1)
        rid = self.rid()
        out = self.li.claim_code(self.op, s["id"], {"request_id": rid})
        self.assertIsNone(self.li.claim_code(self.op, s["id"], {"request_id": rid})["code"])      # a repeat can't read it again
        m = self.li.member_code(721)["code"]
        self.sale(qty=1, member_code=m)
        dump = "\n".join(sqlite3.connect(self.sv.paths["owner"]).iterdump())
        for c in (out["code"], m):
            self.assertNotIn(c, dump)
            self.assertNotIn(LM.clean(c), dump)

    def test_claim_rules(self):
        s = self.sale(qty=2)
        first = self.li.claim_code(self.op, s["id"], {"request_id": self.rid()})["code"]
        c = self.li.claim_code(self.op, s["id"], {"request_id": self.rid()})["code"]
        self.assertEqual(self.code(self.li.claim, 722, first), "code_not_valid")
        self.assertEqual(self.li.claim(722, c), {"status": "linked", "sale": s["id"]})
        self.assertEqual(self.code(self.li.claim, 723, c), "code_not_valid")
        self.assertEqual(self.code(self.li.claim_code, self.op, s["id"], {"request_id": self.rid()}), "already_linked")
        gone = self.sale(qty=1)
        code = self.li.claim_code(self.op, gone["id"], {"request_id": self.rid()})["code"]
        self.refund(gone)
        self.assertEqual(self.code(self.li.claim, 722, code), "invalid_state")
        old = self.sale(qty=1)
        self.clock.t += 31 * DAY
        self.assertEqual(self.code(self.li.claim_code, self.op, old["id"], {"request_id": self.rid()}), "too_late")

    def test_claim_after_a_partial_refund_earns_the_rest(self):
        s = self.refund(self.sale(qty=3), lines=[{"sku": "L-A5857", "qty": 1}])
        self.li.claim(724, self.li.claim_code(self.op, s["id"], {"request_id": self.rid()})["code"])
        self.tick()
        self.assertEqual(self.sv.member_view(724)["points"]["pending"], 72)

    def test_guessing_is_blocked_per_person(self):
        for _ in range(LM.FAIL_LIMIT):
            self.assertEqual(self.code(self.li.claim, 725, "2222-2222-2222"), "code_not_valid")
        s = self.sale(qty=1)
        good = self.li.claim_code(self.op, s["id"], {"request_id": self.rid()})["code"]
        self.assertEqual(self.code(self.li.claim, 725, good), "too_many_attempts")
        self.assertEqual(self.li.claim(726, good)["status"], "linked")
        for _ in range(LM.FAIL_LIMIT):
            self.assertEqual(self.code(self.sale, qty=1, member_code="22222222"), "code_not_valid")
        self.assertEqual(self.code(self.sale, 727, qty=1), "too_many_attempts")
        self.assertEqual(self.sale(qty=1)["status"], "completed")                 # sales without a code still work
        self.clock.t += 3601
        self.assertEqual(self.sale(727, qty=1)["member"]["ref"], "…727")

    def test_link_later_roles_and_shopify_orders(self):
        s = self.sale(qty=1)
        b = lambda v=None: {"member_code": self.li.member_code(728)["code"], "expected_version": v or s["version"], "request_id": self.rid()}  # noqa: E731
        self.assertEqual(self.code(self.li.link_sale, self.viewer, s["id"], b()), "forbidden")
        self.assertEqual(self.code(self.li.link_sale, self.op, s["id"], b(9)), "stale")
        self.assertEqual(self.li.link_sale(self.op, s["id"], b())["member"]["how"], "member_code")
        self.assertEqual(self.code(self.li.link_sale, self.op, s["id"], b(2)), "already_linked")
        self.online("orders/paid", order(9020, 729, [li("L-A5857", 36.0)], tax=0, shipping=0, total_discounts="0", _paid_at=T0))
        self.tick()
        own = next(x for x in self.li.sales(self.owner) if x["shopify_order_id"] == "9020")
        self.assertEqual(self.code(self.li.link_sale, self.op, own["id"], b(own["version"])), "shopify_order")
        self.assertEqual(self.sv.member_view(729)["points"]["pending"], 36)       # its own customer earned once, through Shopify

    def test_same_claim_code_at_the_same_moment_links_once(self):
        c = self.li.claim_code(self.op, self.sale(qty=1)["id"], {"request_id": self.rid()})["code"]
        with mp.get_context("spawn").Pool(4) as p:
            got = p.map(code_worker, [(self.dir, c, 7300 + i) for i in range(8)])
        self.assertEqual(sorted(got), ["code_not_valid"] * 7 + ["linked"])


class TwoChannels(Base):
    def test_one_card_per_customer_and_phone_across_channels(self):
        self.f.phone_verified(740, "+14155550740")
        self.online("orders/paid", order(9030, 740, [li("A5857", 120.0)], _paid_at=T0))
        self.tick()
        self.sale(740, qty=3)
        self.tick()
        self.assertEqual(self.rows("members", "SELECT COUNT(*) FROM members")[0][0], 1)
        with self.assertRaises(F.Rejected):
            self.f.phone_verified(741, "+14155550740")                            # second account, same phone
        self.sale(741, qty=3)
        self.tick()
        self.assertIsNone(self.seat(741))
        self.assertEqual(self.rows("members", "SELECT COUNT(*) FROM cards WHERE customer_id IS NOT NULL")[0][0], 1)

    def test_last_founders_number_with_both_channels_at_once(self):
        c = sqlite3.connect(self.sv.paths["members"])
        c.execute("UPDATE seats SET state='retired' WHERE seat_no<>100")
        c.commit()
        c.close()
        people = range(750, 758)
        for i in people:
            self.f.phone_verified(i, f"+1415555{i:04d}")
        for i in people:
            if i % 2:
                self.sale(i, qty=1, lines=[{"sku": "L-A5857", "qty": 1, "unit_price": "120.00"}])
        with mp.get_context("spawn").Pool(4) as p:
            p.map(seat_worker, [(self.dir, "local" if i % 2 else "online", i) for i in people])
        self.tick()
        self.assertEqual(self.rows("members", "SELECT COUNT(*), MIN(seat_no) FROM members")[0], (1, 100))
        self.assertEqual(self.sv.inbox.dead_letters(), [])
        self.assertEqual({self.sv.member_view(i)["points"]["pending"] for i in people}, {120})     # everybody got their points once
        self.assertEqual(self.sv.router.reconcile(), {"founders_only": [], "club_only": []})

    def test_last_unit_is_sold_once(self):
        self.sale(qty=8)
        with mp.get_context("spawn").Pool(4) as p:
            got = p.map(last_unit_worker, [(self.dir, self.op, n) for n in range(8)])
        self.assertEqual(sorted(got), ["insufficient_stock"] * 7 + ["sold"])
        self.assertEqual(self.item()["on_hand"], 0)
        self.assertTrue(all(self.li.check(self.owner)[k] for k in ("ledger_ok", "lots_ok")))

    def test_stock_of_the_channels_is_separate(self):
        before = self.rows("owner", "SELECT * FROM ops_products ORDER BY sku")
        self.sale(760, qty=3)
        self.online("orders/paid", order(9040, 761, [li("A5857", 36.0, 5)], _paid_at=T0))
        self.tick()
        self.assertEqual(self.item()["on_hand"], 6)                               # the online A5857 order left the shelf alone
        self.assertEqual(self.rows("owner", "SELECT * FROM ops_products ORDER BY sku"), before)
        self.assertEqual(self.code(self.sale, sku="A5857"), "selfnamed_sku_refused")


class Routing(Base):
    def test_who_gets_which_order(self):
        r = CAT.SelfnamedTestAdapter().route
        cases = [
            ("supplier", order(1, 1, [li("A5857", 26.0, 2)])),
            ("supplier", order(2, 1, [li("A5857", 26.0), li("ARD-CARD", 0.0)])),
            ("own", order(3, 1, [li("ARD-CARD", 0.0)])),
            ("local", order(4, 1, [li("L-A5857", 36.0)])),
            ("local", order("LS-000001", 1, [li("L-A5857", 36.0)])),
            ("local", order("LS-000002", 1, [li("A5857", 36.0)])),                # even a wrong SKU in a local sale goes nowhere
            ("hold", order(5, 1, [li("A5857", 26.0), li("L-A5857", 36.0)])),
            ("hold", order(6, 1, [li("NEW-SKU", 26.0)])),
            ("hold", order(7, 1, [])),
            ("none", order(8, 1, [li("A5857", 26.0)], status="voided")),
            ("none", order(9, 1, [li("A5857", 26.0)], test=True)),
            ("none", order(10, 1, [li("A5857", 26.0)], cancelled_at="2026-12-19T12:00:00Z")),
        ]
        for want, o in cases:
            got = r(o)
            self.assertEqual((o["id"], got["route"]), (o["id"], want))
            self.assertFalse(got["sent"])
            self.assertEqual(bool(got["supplier_lines"]), want == "supplier")
        self.assertEqual(r(cases[1][1])["supplier_lines"], [{"sku": "A5857", "quantity": 1}])

    def test_local_events_have_no_selfnamed_route(self):
        self.sale(770, qty=2)
        for (body,) in self.rows("owner", "SELECT body FROM li_events"):
            d = json.loads(body)
            self.assertEqual(CAT.SelfnamedTestAdapter().route(d)["route"], "local")
            self.assertTrue(all(x["sku"].startswith("L-") for x in d["line_items"]))

    def test_shopify_can_not_pretend_to_be_a_local_event(self):
        self.assertEqual(self.online("orders/paid", order(1, 1, [li("A5857", 26.0)]), wid="local:LS-000001:paid")["http"], 400)
        with self.assertRaises(ValueError):
            self.sv.inbox.enqueue_local("local:LS-000001:paid", "orders/paid", json.dumps({"id": 55}))
        with self.assertRaises(ValueError):
            self.sv.inbox.enqueue_local("local:LS-000001:paid", "customers/redact", json.dumps({"id": "LS-000001"}))


class Lots(Base):
    def lots(self, sku="L-A5857"):
        return {x["lot"]: x for x in self.li.lots(self.viewer) if x["sku"] == sku}

    def test_first_expired_first_out_and_back_to_the_same_lot(self):
        self.receive(4, "NEW-1", "2029-01")
        self.receive(4, "old-1", "2027-03")
        s = self.sale(qty=6)
        self.assertEqual(s["lines"][0]["lots"], [{"lot": "OLD-1", "qty": 4}, {"lot": "DEMO-LOT-1", "qty": 2}])
        s = self.refund(s, lines=[{"sku": "L-A5857", "qty": 1, "lot": "demo-lot-1"}])
        self.assertEqual({k: v["qty"] for k, v in self.lots().items()}, {"OLD-1": 0, "DEMO-LOT-1": 8, "NEW-1": 4})
        self.assertEqual(self.code(self.refund, s, lines=[{"sku": "L-A5857", "qty": 2, "lot": "DEMO-LOT-1"}]), "invalid_value")
        self.refund(s)
        self.assertEqual({k: v["qty"] for k, v in self.lots().items()}, {"OLD-1": 4, "DEMO-LOT-1": 9, "NEW-1": 4})
        self.assertEqual(self.lots()["OLD-1"]["expiry"], "2027-03-31")
        self.assertTrue(self.li.check(self.owner)["lots_ok"])

    def test_expired_units_are_neither_sold_nor_promised(self):
        self.receive(5, "SHORT", "2026-12-20")
        self.assertEqual(self.item()["available"], 14)
        self.clock.t += 2 * DAY
        i = self.item()
        self.assertEqual((i["on_hand"], i["blocked"], i["available"]), (14, 5, 9))
        self.assertEqual(self.code(self.sale, qty=10), "insufficient_stock")
        self.assertEqual(self.code(self.sale, qty=10, complete=False, reserve=True), "insufficient_stock")
        self.assertEqual(self.lots()["SHORT"]["state"], "expired")
        self.assertEqual(self.code(self.receive, 1, "LATE", "2026-12-20"), "expired_lot")
        m = self.li.adjust(self.op, "L-A5857", {"kind": "decrease", "qty": 5, "reason": "expired", "expected_version": i["version"], "request_id": self.rid()})
        self.assertEqual((m["movement"]["lots"], m["item"]["blocked"]), ([{"lot": "SHORT", "qty": 5}], 0))

    def test_recall_blocks_at_once_lists_the_sales_and_needs_the_owner_to_undo(self):
        a, b = self.sale(780, qty=2, payment_ref="POS-1"), self.sale(qty=1)
        self.refund(b, restock=False)
        t = self.recall("DEMO-LOT-1")
        self.assertEqual([(x["sale"], x["qty"], x["with_customer"], x["member"]) for x in t["sales"]], [(a["id"], 2, 2, True), (b["id"], 1, 0, False)])
        self.assertEqual((t["with_customers"], t["lot"]["state"], self.item()["available"]), (2, "recalled", 0))
        self.assertNotIn("780", json.dumps(t))                                    # no customer id in the list
        self.assertEqual(self.code(self.sale, qty=1), "insufficient_stock")
        self.assertEqual(self.code(self.receive, 1, "DEMO-LOT-1"), "lot_recalled")
        self.refund(self.li.sales(self.owner)[1])                                 # comes back, stays blocked
        self.assertEqual((self.item()["on_hand"], self.item()["available"]), (8, 0))
        self.assertEqual(self.code(self.recall, "DEMO-LOT-1", False), "forbidden")
        self.assertEqual(self.recall("DEMO-LOT-1", False, self.owner)["lot"]["state"], "ok")
        self.assertEqual(self.item()["available"], 8)

    def test_a_recall_shows_promises_that_can_not_be_kept(self):
        s = self.sale(qty=2, complete=False, reserve=True)
        self.recall("DEMO-LOT-1")
        self.assertEqual(self.li.summary(self.owner)["over_promised"], [{"sku": "L-A5857", "short": 2}])
        self.assertEqual(self.code(self.act, s, "complete"), "insufficient_stock")

    def test_lot_rules_on_receipt(self):
        self.assertEqual(self.code(self.receive, 1, "", "2028-01"), "invalid_value")
        self.assertEqual(self.code(self.receive, 1, "X1", "2028-13"), "invalid_value")
        self.receive(1, "X1", "2028-01")
        self.assertEqual(self.code(self.receive, 1, "X1", "2028-02"), "lot_mismatch")
        self.receive(2, "x1")
        self.assertEqual(self.lots()["X1"]["qty"], 3)
        self.receive(1)
        self.assertIn(("", "ok"), [(x["lot"], x["state"]) for x in self.li.summary(self.owner)["lot_alerts"]])

    def test_budget_warns_and_does_not_block(self):
        b = self.li.summary(self.owner)["budget"]
        self.assertEqual((b["limit"], b["received"], b["over"]), ("500.00", "416.50", False))       # 9x18.10 + 8x15.60 + 8x16.10
        self.receive(5, "B9", "2028-01", unit_cost="18.10")
        self.assertTrue(self.li.summary(self.owner)["budget"]["over"])
        self.assertEqual(self.code(self.li.set_budget, self.op, {"limit": "900", "request_id": self.rid()}), "forbidden")
        self.assertFalse(self.li.set_budget(self.owner, {"limit": "900", "request_id": self.rid()})["over"])

    def test_v89_and_v90_databases_open_with_the_same_stock(self):
        path = os.path.join(self.tmp.name, "old.db")
        db = sqlite3.connect(path)
        with open(os.path.join(HERE, "fixtures", "v89_database.sql"), encoding="utf-8") as f:
            db.executescript(f.read())
        old = dict(db.execute("SELECT sku, on_hand FROM li_items"))
        li2 = L.LocalInventory(O.OpsStore(path, SHOP, clock=self.clock))
        self.assertEqual({k: v for k, v in db.execute("SELECT sku, SUM(qty) FROM li_lots GROUP BY sku")}, {k: v for k, v in old.items() if v})
        r = li2.s._read(lambda d: li2._report(d, "month", "2026-12"))
        self.assertTrue(r["reconciliation"]["all"])
        self.assertTrue(all(json.loads(x)["customer"] is None for (x,) in db.execute("SELECT data FROM li_sales")))
        db.close()


class Rules(Base):
    def test_numbers_in_the_modules_match_the_approved_list(self):
        a = rules.APPROVED
        self.assertEqual(self.f.get_settings()["min_subtotal"], a["founders_min_net_usd"])
        self.assertEqual(self.f.cfg["cap"], a["founders_cap"])
        self.assertEqual(C.HOLD_DAYS, a["points_hold_days"])
        self.assertEqual(L.STOCK_BUDGET, "%d.00" % a["local_stock_budget_usd"])
        seen = {F.new_activation_number() for _ in range(2000)}
        self.assertEqual(len(seen), 2000)
        self.assertTrue(all(len(x) == a["activation_digits"] and x.isdigit() for x in seen))
        self.assertEqual(self.club._points(19999, 0, "paid"), 199)

    def test_point_value_and_free_shipping(self):
        self.assertEqual([rules.points_value_cents(n) for n in (-5, 0, 1, 99, 100, 250)], [0, 0, 2, 198, 200, 500])
        free = rules.free_standard_shipping
        self.assertEqual([free(7499), free(7500), free(20000, method="express"), free(20000, channel="local")], [False, True, False, False])

    def test_no_qr_field_on_the_member_card(self):
        self.f.phone_verified(790, "+14155550790")
        self.sale(790, qty=3)
        self.tick()
        self.assertIsNone(self.sv.gateway.card_view("790")["qr"])


class Edge(Base):
    def setUp(self):
        super().setUp()
        self.start()

    def start(self, **env):
        self.sv.env.update(env)
        httpd = ES.serve(self.sv, port=0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        self.port = httpd.server_port

    def call(self, method, path, body=None, **h):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, body, {k.replace("_", "-"): v for k, v in h.items()})
        r = c.getresponse()
        out = json.loads(r.read())
        c.close()
        return r.status, out, r.headers

    def proxy(self, path, cid, body=None, method="POST"):
        q = A.sign_app_proxy({"shop": SHOP, "path_prefix": "/apps/club", "timestamp": str(self.clock.t), "logged_in_customer_id": str(cid)}, SECRET)
        return self.call(method, path + "?" + q, json.dumps(body or {}))

    def hook(self, data, topic="orders/paid", wid="edge-1", secret=SECRET, shop=SHOP):
        b = json.dumps(data).encode()
        return self.call("POST", "/webhooks/shopify", b, X_Shopify_Topic=topic, X_Shopify_Webhook_Id=wid, X_Shopify_Shop_Domain=shop,
                         X_Shopify_Hmac_Sha256=IB.sign(b, secret))

    def test_webhook_signature_shop_repeat_and_size(self):
        o = order(9100, 800, [li("A5857", 40.0)], _paid_at=T0)
        self.assertEqual(self.hook(o)[:2], (200, {"status": "queued"}))
        self.assertEqual(self.hook(o)[1], {"status": "duplicate"})
        self.assertEqual(self.hook(o, secret=b"x" * 32)[0], 401)
        self.assertEqual(self.hook(o, shop="other.myshopify.com")[0], 401)
        self.assertEqual(self.hook(o, wid="local:LS-1")[0], 400)
        self.assertEqual(self.call("POST", "/webhooks/shopify", b"x", Content_Length=str(IB.MAX_BODY + 1))[0], 413)
        self.assertEqual(self.call("GET", "/webhooks/shopify")[0], 405)
        self.tick()
        self.assertEqual(self.sv.member_view(800)["points"]["pending"], 40)

    def test_member_code_and_claim_over_http(self):
        st, out, _ = self.proxy("/apps/club/member-code", 801)
        self.assertEqual(st, 200)
        self.assertEqual(self.sale(qty=1, member_code=out["code"])["member"]["ref"], "…801")
        c = self.li.claim_code(self.op, self.sale(qty=1)["id"], {"request_id": self.rid()})["code"]
        self.assertEqual(self.proxy("/apps/club/claim", 802, {"code": "nope", "customer_id": 801})[:2], (400, {"error": "code_not_valid"}))
        self.assertEqual(self.proxy("/apps/club/claim", 802, {"code": c, "customer_id": 801})[1]["status"], "linked")
        self.assertEqual(self.rows("owner", "SELECT customer_id FROM li_sales ORDER BY seq"), [("801",), ("802",)])
        self.assertEqual(self.proxy("/apps/club/member-code", 801, method="GET")[0], 405)
        self.assertEqual(self.proxy("/apps/club/member-code", "")[:2], (401, {"error": "login_required"}))
        self.assertEqual(self.call("POST", "/apps/club/member-code?logged_in_customer_id=801", "{}")[0], 401)

    def test_owner_panel_is_not_reachable_here(self):
        for p in ("/", "/api/whoami", "/api/session/login", "/api/local/items", "/index.html"):
            self.assertEqual(self.call("GET", p)[0], 404)
        st, out, h = self.call("GET", "/healthz")
        self.assertEqual((st, set(out)), (200, {"ok"}))
        self.assertNotIn("Python", h["Server"])

    def test_flood_of_bad_signatures_stops_before_the_database(self):
        got = [self.hook({"id": 1}, secret=b"x" * 32)[0] for _ in range(33)]
        self.assertEqual((got[:30], got[30:]), ([401] * 30, [429] * 3))
        self.assertEqual(self.sv.inbox.status()["rejected"], 30)

    def test_busy_database_asks_shopify_to_come_back(self):
        with mock.patch.object(self.sv.inbox, "receive", side_effect=sqlite3.OperationalError("database is locked")):
            st, out, h = self.hook({"id": 1})
        self.assertEqual((st, out, h["Retry-After"]), (503, {"error": "busy"}, "5"))

    def test_only_https_through_the_proxy_name(self):
        self.start(ARDORA_EDGE_ORIGIN="https://edge.example.com")
        self.assertEqual(self.call("GET", "/healthz")[0], 421)
        self.assertEqual(self.call("GET", "/healthz", Host="edge.example.com")[0], 421)
        st, _, h = self.call("GET", "/healthz", Host="edge.example.com", X_Forwarded_Proto="https")
        self.assertEqual((st, h["Strict-Transport-Security"]), (200, "max-age=31536000"))

    def test_many_webhooks_at_once(self):
        def one(i):
            res[i] = self.hook(order(9200 + i // 2, 810 + i // 2 % 5, [li("A5857", 10.0)], _paid_at=T0), wid=f"many-{i // 2}")
        res = {}
        ts = [threading.Thread(target=one, args=(i,)) for i in range(40)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        ok = [r[1]["status"] for r in res.values() if r[0] == 200]
        self.assertEqual(ok.count("queued"), 20)                                  # 20 ids, each sent twice
        self.assertTrue(all(r[0] in (200, 503) for r in res.values()))


class SignIn(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock, self.key = Clock(T0), V.new_key()
        self.path = os.path.join(self.tmp.name, "o.db")
        self.s = O.OpsStore(self.path, SHOP, clock=self.clock, secret_key=V.load_key(self.key), env="production")
        self.k = self.s.bootstrap_owner("owner-one")
        self.a = self.s.auth

    def otp(self, secret):
        return SA.totp(base64.b32decode(secret), self.clock.t // 30)

    def enrol(self, sid, key, ip="1.1.1.1"):
        sec = self.a.login(sid, key, ip=ip)["secret"]
        return sec, self.a.login(sid, key, self.otp(sec), ip=ip)

    def fails(self, n, sid="owner-one"):
        for i in range(n):
            with self.assertRaises(O.OpsError):
                self.a.login(sid, "wrong-key-wrong-key", ip=f"9.9.{i}.1")

    def test_operator_needs_the_second_step_in_production(self):
        sec, out = self.enrol("owner-one", self.k)
        op = self.s.add_staff(out["session"], "operator-one", "operator")
        view = self.s.add_staff(out["session"], "viewer-one", "viewer")
        self.assertEqual(self.a.login("operator-one", op, ip="1.1.1.2")["status"], "mfa_setup")
        self.assertEqual(self.a.login("viewer-one", view, ip="1.1.1.3")["status"], "signed_in")

    def test_a_stranger_can_not_lock_the_owner_out(self):
        sec, _ = self.enrol("owner-one", self.k)
        self.fails(SA.LIMITS["staff"] + 5)
        self.clock.t += 60
        self.assertEqual(self.a.login("owner-one", self.k, self.otp(sec), ip="1.1.1.1")["status"], "signed_in")       # known address
        with self.assertRaises(O.OpsError) as e:
            self.a.login("owner-one", self.k, self.otp(sec), ip="5.5.5.5")
        self.assertEqual(e.exception.code, "too_many_attempts")
        log = [r["action"] for r in self.s.audit_log(self.a.login("owner-one", self.k, self.otp_next(sec), ip="1.1.1.1")["session"])]
        self.assertEqual(log.count("auth.new_address"), 1)

    def otp_next(self, sec):
        self.clock.t += 60
        return self.otp(sec)

    def test_owner_recovery_on_the_server_only(self):
        _, out = self.enrol("owner-one", self.k)
        env = dict(os.environ, SHOP_DOMAIN=SHOP, ARDORA_SECRET_KEY=self.key)
        run = lambda e, *x: subprocess.run([sys.executable, os.path.join(HERE, "tools", "owner_recovery.py"), "--db", self.path, "--owner", *x],  # noqa: E731
                                           capture_output=True, text=True, env=e)
        self.assertEqual(run(env, "owner-one").returncode, 0)                     # without --yes: a description only
        self.assertIsNotNone(self.a.session_owner(out["session"]))
        self.assertEqual(run(dict(env, ARDORA_SECRET_KEY=V.new_key()), "owner-one", "--yes").returncode, 1)
        r = run(env, "owner-one", "--yes")
        self.assertEqual(r.returncode, 0, r.stderr)
        new = r.stdout.strip().split()[-1]
        self.assertIsNone(self.a.session_owner(out["session"]))
        with self.assertRaises(O.OpsError):
            self.a.login("owner-one", self.k, ip="1.1.1.1")
        self.clock.t = int(time.time())
        self.assertEqual(self.a.login("owner-one", new, ip="1.1.1.1")["status"], "mfa_setup")

    def test_production_does_not_start_with_missing_weak_or_shared_secrets(self):
        env = {"ARDORA_ENV": "production", "SHOPIFY_API_KEY": "k", "SHOP_DOMAIN": SHOP, "SHOPIFY_API_SECRET": "a" * 40, "PHONE_PEPPER": "b" * 40,
               "PRINT_KEY": "c" * 40, "ARDORA_SECRET_KEY": V.new_key(), "ARDORA_BACKUP_KEY": V.new_key(), "ARDORA_EDGE_ORIGIN": "https://edge.example.com",
               "ARDORA_BACKUP_DIR": "/b", "ARDORA_BACKUP_SECOND_DIR": "/c"}
        SV.check_env(env)
        for k in env:
            if k != "ARDORA_ENV":
                with self.assertRaises((RuntimeError, ValueError), msg=k):
                    SV.check_env(dict(env, **{k: ""}))
        with self.assertRaises(ValueError) as e:
            SV.check_env(dict(env, PRINT_KEY="b" * 40))
        self.assertNotIn("bbbb", str(e.exception))


class Operations(Base):
    def test_customer_redaction_reaches_the_local_sales(self):
        self.f.phone_verified(820, "+14155550820")
        self.sale(820, qty=3)
        self.sale(821, qty=1)
        self.tick()
        self.online("customers/data_request", {"customer": {"id": 820}, "shop_domain": SHOP})
        self.tick()
        self.assertEqual(self.sv.privacy.exports()[0]["local_sales"][0]["items_net"], "108.00")
        self.online("customers/redact", {"customer": {"id": 820}, "shop_domain": SHOP})
        self.tick()
        self.assertEqual(self.rows("owner", "SELECT customer_id FROM li_sales ORDER BY seq"), [("redacted",), ("821",)])
        dump = "\n".join(sqlite3.connect(self.sv.paths["owner"]).iterdump())
        self.assertNotIn('"820"', dump)
        self.assertEqual(self.li.report(self.owner, "month", "2026-12")["revenue"], "144.00")       # the books stay complete
        self.assertEqual(self.li.sales(self.owner)[1]["member"]["ref"], "removed")

    def test_scheduled_backup_second_copy_and_restore_test(self):
        d1, d2 = os.path.join(self.tmp.name, "b1"), os.path.join(self.tmp.name, "b2")
        self.sv.env.update({"ARDORA_BACKUP_KEY": V.new_key(), "ARDORA_BACKUP_DIR": d1, "ARDORA_BACKUP_SECOND_DIR": d2})
        self.assertEqual(set(self.sv.tick()["jobs"]), {"daily", "backup", "restore_test"})
        self.assertEqual(self.sv.tick()["jobs"], [])
        self.assertEqual((B.listing(d1), len(B.listing(d1))), (B.listing(d2), 1))
        self.assertEqual(self.sv.health()["problems"], [])
        self.clock.t += 6 * 3600
        self.assertEqual(self.sv.tick()["jobs"], ["backup"])
        self.clock.t += 9 * 3600
        self.assertIn("backup_late", self.sv.health()["problems"])
        with mock.patch.object(BJ, "copy_checked", side_effect=OSError("disk full")):
            self.assertEqual(self.sv.tick()["jobs"], [])
        self.assertIn("backup_failed", self.sv.health()["problems"])
        self.assertEqual(self.sv.tick()["jobs"], [])                              # waits before the next try
        self.clock.t += SV.RETRY
        self.assertEqual(self.sv.tick()["jobs"], ["backup"])
        self.assertEqual(self.sv.health()["problems"], [])

    def test_which_backups_are_kept(self):
        now = 1_800_000_000
        names = [f"ardora-{time.strftime('%Y%m%dT%H%M%S', time.gmtime(now - i * 6 * 3600))}Z-{'0' * 12}.backup" for i in range(4 * 400)]
        keep = BJ.keep_list(names, now)
        ages = sorted((now - BJ.made_at(n)) / 3600 for n in keep)
        self.assertEqual(sum(a <= 48 for a in ages), 9)
        self.assertTrue(48 <= len(keep) <= 65, len(keep))
        self.assertLessEqual(max(ages), 26 * 7 * 24)
        self.assertEqual(BJ.keep_list(names[-1:], now), set(names[-1:]))          # a single old backup is never removed

    def test_worker_survives_a_broken_module_and_catches_up(self):
        self.sale(830, qty=1)
        with mock.patch.object(self.club, "order_paid", side_effect=RuntimeError("down")):
            self.assertEqual(self.sv.tick()["inbox"]["retry"], 1)
        self.clock.t += 60
        self.tick()
        self.assertEqual(self.sv.member_view(830)["points"]["pending"], 36)
        self.assertEqual(self.rows("members", "SELECT COUNT(*) FROM orders")[0][0], 1)


if __name__ == "__main__":
    unittest.main()
