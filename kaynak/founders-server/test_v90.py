"""V9.0 regression tests for the independent audit (F01-F08). Synthetic data only, no outside connection.
Run: python3 -m unittest -v test_v90"""
import base64
import http.client
import json
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest

import admin_server as AS
import backup as B
import club as C
import events as EV
import founders as F
import inbox as I
import localinv as L
import opsadmin as O
import staffauth as SA
import vault as V

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "tools"))
import local_parity as LP  # noqa: E402

SHOP = "ardora-dev.myshopify.com"
T0 = 1797696000  # 2026-12-19 08:00 Los Angeles
DAY = 86400
KEY = b"k" * 32


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "ops.db")
        self.clock, self.n = Clock(T0), 0
        self.s = O.OpsStore(self.path, SHOP, clock=self.clock, secret_key=KEY)
        self.owner = self.s.bootstrap_owner("owner-one")
        self.op = self.s.add_staff(self.owner, "operator-one", "operator")
        self.viewer = self.s.add_staff(self.owner, "viewer-one", "viewer")
        self.s.seed_catalog(self.owner)
        self.li = L.LocalInventory(self.s)
        self.li.seed_demo(self.owner)

    def rid(self):
        self.n += 1
        return f"v90-test-{self.n:05d}"

    def item(self, sku="L-A5857"):
        return next(i for i in self.li.items(self.owner) if i["sku"] == sku)

    def sale(self, who=None, rid=None, **kw):
        body = {"lines": [{"sku": "L-A5857", "qty": 1}], "delivery": {"method": "pickup"}, "payment": "cash", "complete": True,
                "request_id": rid or self.rid()}
        return self.li.create_sale(who or self.op, dict(body, **kw))

    def act(self, s, act, who=None, **kw):
        return self.li.sale_action(who or self.owner, s["id"], act, dict({"expected_version": s["version"], "request_id": self.rid()}, **kw))

    def adjust(self, kind, sku="L-A5857", who=None, **kw):
        return self.li.adjust(who or self.owner, sku, dict({"kind": kind, "expected_version": self.item(sku)["version"],
                                                            "request_id": self.rid()}, **kw))

    def report(self, key="2026-12-19", period="day"):
        r = self.li.report(self.owner, period, key)
        self.assertTrue(r["reconciliation"]["all"], r["reconciliation"])
        return r

    def code(self, fn, *a, **kw):
        with self.assertRaises(O.OpsError) as cm:
            fn(*a, **kw)
        return cm.exception.code

    def sql(self, q, args=()):
        db = sqlite3.connect(self.path)
        try:
            return db.execute(q, args).fetchall()
        finally:
            db.close()


class F01History(Base):
    def test_audit_numbers(self):
        self.assertEqual(self.report()["stock_end"]["items"][0]["value_cost"], "162.90")
        self.clock.t += DAY
        self.adjust("receive", qty=9, unit_cost="30.00")
        self.assertEqual(self.item()["unit_cost"], "24.05")
        self.assertEqual(self.report()["stock_end"]["items"][0]["value_cost"], "162.90")
        self.assertEqual(self.report("2026-12-20")["stock_end"]["items"][0]["value_cost"], "432.90")

    def test_past_report_survives_everything_later(self):
        s = self.sale(tax="2.50", discount="1.00")
        before = json.dumps(self.report())
        self.clock.t += DAY
        self.adjust("receive", qty=9, unit_cost="30.00")
        self.li.update_item(self.owner, "L-A5857", {"price": "99.00", "unit_cost": "5.00", "name": "Renamed"}, self.item()["version"], self.rid())
        self.act(s, "refund", restock=True, reason="unopened")
        self.li.create_item(self.owner, {"sku": "L-NEW1", "name": "Later", "unit_cost": "1", "price": "2", "initial_qty": 4, "request_id": self.rid()})
        self.adjust("correct", counted=1, reason="count")
        self.assertEqual(json.dumps(self.report()), before)

    def test_random_histories_never_rewrite_the_past_and_always_reconcile(self):
        for seed in range(12):
            with self.subTest(seed=seed):
                ops = [o for o in LP.random_ops(random.Random(9000 + seed), 90) if o["op"] not in ("report", "summary")]
                seen, clock = {}, Clock(T0)
                s = O.OpsStore(os.path.join(self.tmp.name, f"r{seed}.db"), SHOP, clock=clock)
                own = s.bootstrap_owner()
                s.seed_catalog(own)
                li, last = L.LocalInventory(s), None
                for n, op in enumerate(ops):
                    clock.t, day = op["at"], L.local_date(op["at"])
                    if last and day != last:                       # freeze the finished day
                        seen[last] = json.dumps(li.report(own, "day", last))
                    last = day
                    a = LP.resolve(li, own, op["args"], op)
                    a.setdefault("request_id", "parity-%06d" % n)
                    if isinstance(a.get("body"), dict):
                        a["body"].setdefault("request_id", a["request_id"])
                    try:
                        LP.call(li, own, op["op"], a)
                    except O.OpsError:
                        pass
                self.assertGreater(len(seen), 5)
                for day, old in seen.items():
                    self.assertEqual(json.dumps(li.report(own, "day", day)), old)
                    self.assertTrue(json.loads(old)["reconciliation"]["all"], old)
                self.assertTrue(li.check(own)["ledger_ok"])


class F02Refunds(Base):
    def test_audit_numbers(self):
        s = self.sale()
        self.adjust("receive", qty=8, unit_cost="30.00")
        self.assertEqual(self.item()["unit_cost"], "24.05")
        r = self.act(s, "refund", restock=True, reason="unopened")
        rep = self.report()
        self.assertEqual((rep["refunds"]["cogs_reversed"], rep["stock_ledger"]["returned"]), ("18.10", "18.10"))
        self.assertEqual(self.item()["stock_value_cost"], "402.90")      # 9 x 18.10 + 8 x 30.00
        self.assertEqual(r["net_profit"], "-1.50")                       # only the packaging is gone

    def test_partial_refunds_add_up_to_the_cent(self):
        self.adjust("receive", qty=4, unit_cost="19.99")
        s = self.sale(lines=[{"sku": "L-A5857", "qty": 3, "unit_price": "33.33"}, {"sku": "L-A5861", "qty": 2}], discount="10.00", tax="7.77",
                      delivery={"method": "uber", "cost": "12.00", "fee": "5.00"}, payment="card")
        cogs = s["cogs"]
        for lines, kw in (([{"sku": "L-A5857", "qty": 1}], {}), ([{"sku": "L-A5857", "qty": 1}, {"sku": "L-A5861", "qty": 1}], {}),
                          (None, {"refund_delivery_fee": True})):
            s = self.act(s, "refund", restock=True, reason="changed mind", **({"lines": lines} if lines else {}), **kw)
        self.assertEqual(s["status"], "refunded")

        def total(k):
            return L.fmt(sum(L.PF.money(r[k], k) for r in s["refunds"]))
        self.assertEqual((total("items"), total("tax"), total("cogs_reversed"), total("delivery_fee"), total("total")),
                         (s["items_net"], "7.77", cogs, "5.00", s["total"]))
        self.assertEqual(self.report()["net_revenue"], "0.00")

    def test_opened_and_unopened_units_and_money_back_from_card_and_courier(self):
        s = self.sale(lines=[{"sku": "L-A5857", "qty": 2}], delivery={"method": "uber", "cost": "12.00"}, payment="card")
        self.assertEqual(self.code(self.act, s, "refund", restock=True, reason="x", payment_fee_returned="99"), "invalid_value")
        s = self.act(s, "refund", reason="one opened", lines=[{"sku": "L-A5857", "qty": 1, "restock": False}], payment_fee_returned="0.50",
                     delivery_cost_returned="4.00")
        self.assertEqual((s["status"], s["refunds"][0]["cogs_reversed"], s["refunds"][0]["profit_effect"]), ("partially_refunded", "0.00", "-31.50"))
        self.assertEqual(self.item()["on_hand"], 7)
        s = self.act(s, "refund", reason="other one sealed", restock=True)
        self.assertEqual((s["status"], self.item()["on_hand"]), ("refunded", 8))
        self.assertEqual(self.code(self.act, s, "refund", restock=True, reason="again"), "invalid_state")
        self.report()

    def test_cannot_refund_more_than_sold_or_foreign_lines(self):
        s = self.sale()
        for lines in ([{"sku": "L-A5857", "qty": 2}], [{"sku": "L-A5861", "qty": 1}], [], [{"sku": "L-A5857", "qty": 1}] * 2, "x"):
            self.assertEqual(self.code(self.act, s, "refund", restock=True, reason="x", lines=lines), "invalid_value")
        self.assertEqual(self.item()["on_hand"], 8)

    def test_no_cent_stays_behind_when_stock_runs_out(self):
        self.adjust("receive", qty=2, unit_cost="10.01")
        for _ in range(11):
            self.sale()
        self.assertEqual((self.item()["on_hand"], self.item()["stock_value_cost"]), (0, "0.00"))
        self.report()


class F03Requests(Base):
    def test_every_change_needs_a_request_id(self):
        calls = [lambda: self.li.create_sale(self.op, {}), lambda: self.li.create_item(self.op, {}),
                 lambda: self.li.adjust(self.op, "L-A5857", {"kind": "receive"}), lambda: self.li.update_item(self.op, "L-A5857", {"name": "x"}, 1),
                 lambda: self.li.sale_action(self.op, "LS-000001", "complete", {}), lambda: self.sale(rid="short")]
        for c in calls:
            self.assertEqual(self.code(c), "request_id_required")

    def test_same_request_returns_same_answer_and_changes_nothing(self):
        a = self.sale(rid="double-click-1")
        self.clock.t += 500
        self.assertEqual(self.sale(rid="double-click-1"), a)
        self.assertEqual((self.item()["on_hand"], len(self.li.sales(self.owner))), (8, 1))
        body = {"expected_version": 1, "restock": True, "reason": "x", "request_id": "refund-req-1"}
        r = self.li.sale_action(self.owner, a["id"], "refund", body)
        self.assertEqual(self.li.sale_action(self.owner, a["id"], "refund", body), r)
        self.assertEqual(self.item()["on_hand"], 9)

    def test_same_id_with_other_content_or_person_is_refused(self):
        self.sale(rid="request-one")
        self.assertEqual(self.code(self.sale, rid="request-one", payment="card"), "request_id_reused")
        self.assertEqual(self.code(self.sale, self.owner, rid="request-one"), "request_id_reused")
        self.assertEqual(self.item()["on_hand"], 8)

    def test_two_real_sales_with_own_ids_are_both_kept(self):
        self.assertNotEqual(self.sale()["id"], self.sale()["id"])

    def test_refused_request_can_be_repeated_after_the_cause_is_gone(self):
        self.assertEqual(self.code(self.sale, rid="retry-later", lines=[{"sku": "L-A5857", "qty": 10}]), "insufficient_stock")
        self.adjust("receive", qty=1)
        self.assertEqual(self.sale(rid="retry-later", lines=[{"sku": "L-A5857", "qty": 10}])["status"], "completed")

    def together(self, jobs):
        out, gate = [], threading.Barrier(len(jobs))

        def run(j):
            gate.wait()
            try:
                out.append(j()["id"])
            except O.OpsError as e:
                out.append(e.code)
        ts = [threading.Thread(target=run, args=(j,)) for j in jobs]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        return out

    def test_eight_parallel_copies_of_one_request_make_one_sale(self):
        out = self.together([lambda: self.sale(rid="parallel-one")] * 8)
        self.assertEqual((set(out), self.item()["on_hand"]), ({"LS-000001"}, 8))

    def test_race_for_the_last_unit_has_one_winner(self):
        self.adjust("correct", counted=1, reason="count")
        out = self.together([lambda i=i: self.sale(rid=f"race-client-{i}", complete=i % 2 == 0, reserve=True) for i in range(8)])
        self.assertEqual(sorted(out), ["LS-000001"] + ["insufficient_stock"] * 7)
        self.assertEqual(self.item()["available"], 0)


class F05Tax(Base):
    def test_collected_refunded_net_and_entries(self):
        s = self.sale(tax="2.50", ref="IG-1", payment_ref="POS-77")
        self.sale(tax="2.79")
        self.assertEqual(self.report()["tax"], {"collected": "5.29", "refunded": "0.00", "net": "5.29"})
        self.clock.t += DAY
        self.act(s, "refund", restock=True, reason="unopened")
        d2 = self.report("2026-12-20")
        self.assertEqual(d2["tax"], {"collected": "0.00", "refunded": "2.50", "net": "-2.50"})
        self.assertEqual((d2["tax_entries"][0]["type"], d2["tax_entries"][0]["payment_ref"], d2["tax_entries"][0]["tax"]), ("refund", "POS-77", "-2.50"))
        m = self.report("2026-12", "month")
        self.assertEqual((m["tax"]["net"], len(m["tax_entries"])), ("2.79", 3))
        self.assertEqual(self.li.summary(self.owner)["month"]["tax"], "2.79")

    def test_tax_is_not_profit(self):
        self.assertEqual(self.sale(tax="9.00")["profit"], self.sale()["profit"])


class F06Reservations(Base):
    def hold(self, qty=9, **kw):
        return self.sale(complete=False, reserve=True, lines=[{"sku": "L-A5857", "qty": qty}], **kw)

    def test_units_are_promised_once(self):
        self.hold()
        self.assertEqual((self.item()["reserved"], self.item()["available"], self.item()["on_hand"]), (9, 0, 9))
        for kw in ({"complete": False, "reserve": True}, {"complete": True}):
            self.assertEqual(self.code(self.sale, **kw), "insufficient_stock")
        offer = self.sale(complete=False)
        self.assertEqual(offer["status"], "open")
        self.assertEqual(self.code(self.act, offer, "pay"), "insufficient_stock")

    def test_hold_ends_by_itself_and_can_be_taken_by_someone_else(self):
        a = self.hold(hold_hours=24)
        self.clock.t += 24 * 3600 - 1
        self.assertEqual(self.code(self.hold), "insufficient_stock")
        self.clock.t += 1
        b = self.hold()
        self.assertEqual(self.li.summary(self.owner)["expired_reservations"], 1)
        self.assertEqual(self.code(self.act, a, "complete"), "insufficient_stock")
        self.assertEqual(self.act(b, "complete")["status"], "completed")

    def test_paid_units_stay_until_handover(self):
        s = self.act(self.hold(), "pay", self.op, payment_ref="POS-1")
        self.assertEqual((s["status"], s["payment"]["status"], s["completed_at"], s["reserved_until"]), ("reserved", "paid", None, None))
        self.clock.t += 60 * DAY
        self.assertEqual(self.item()["available"], 0)
        self.assertEqual(self.li.summary(self.owner)["paid_not_delivered"], {"count": 1, "amount": "324.00"})
        self.assertEqual(self.report("2026-12-19")["orders"], 0)          # revenue counts at handover
        s = self.act(s, "complete", self.op, delivery={"method": "uber", "cost": "11.40"}, delivery_ref="UB-9")
        self.assertEqual((s["status"], s["delivery"]["cost"], s["delivery"]["ref"], s["payment"]["ref"]), ("completed", "11.40", "UB-9", "POS-1"))

    def test_cancelling_a_paid_sale_is_for_the_owner_and_keeps_the_fee_loss(self):
        s = self.act(self.hold(qty=1, payment="card"), "pay")
        self.assertEqual(self.code(self.act, s, "cancel", self.op, reason="x"), "forbidden")
        self.assertEqual(self.code(self.act, s, "cancel"), "invalid_value")       # reason needed
        s = self.act(s, "cancel", reason="customer moved")
        rep = self.report()
        self.assertEqual((s["payment"]["status"], rep["net_profit"], rep["cancelled_after_payment"]["count"], self.item()["available"]),
                         ("returned", "-1.04", 1, 9))

    def test_gifts_cannot_use_promised_units_but_damage_is_recorded_and_warned(self):
        self.hold()
        self.assertEqual(self.code(self.adjust, "decrease", qty=1, reason="gift"), "insufficient_stock")
        self.adjust("decrease", qty=1, reason="damaged")
        self.assertEqual(self.li.summary(self.owner)["over_promised"], [{"sku": "L-A5857", "short": 1}])


class F07Reports(Base):
    def test_net_breakdowns_after_discount_and_refund(self):
        s = self.sale(lines=[{"sku": "L-A5857", "qty": 2}, {"sku": "L-A5861", "qty": 1}], discount="10.40", payment="card",
                      delivery={"method": "hand", "miles": "8", "fee": "4.00"})
        self.act(s, "refund", restock=True, reason="unopened", lines=[{"sku": "L-A5857", "qty": 1}])
        r = self.report()
        a = next(x for x in r["by_sku"] if x["sku"] == "L-A5857")
        self.assertEqual((a["gross_revenue"], a["discount"], a["revenue"], a["refunds"], a["net_revenue"], a["cogs"]),
                         ("72.00", "7.20", "64.80", "32.40", "32.40", "18.10"))
        hand = next(x for x in r["by_method"] if x["method"] == "hand")
        self.assertEqual((hand["net_revenue"], hand["profit"], r["days"][0]["net_revenue"]), (r["net_revenue"], r["net_profit"], r["net_revenue"]))
        self.assertIn("Fixed costs", r["profit_note"])

    def test_reason_person_and_time_are_kept_without_personal_data(self):
        s = self.act(self.sale(), "refund", restock=True, reason="seal broken, call 714-555-0101 or ana@example.com")
        r = s["refunds"][0]
        self.assertEqual((r["reason"], r["actor"], r["at"]), ("seal broken, call [phone] or [email]", "owner-one", T0))
        log = next(a for a in self.s.audit_log(self.owner) if a["action"] == "local.sale.refund")
        self.assertEqual((log["detail"]["reason"], log["detail"]["refund"]), (r["reason"], "LS-000001-R1"))
        self.assertNotIn("714-555", json.dumps(self.sql("SELECT * FROM li_requests")))


class Migration(unittest.TestCase):
    """A database written by the V8.9 code (fixtures/v89_database.sql) opens in V9.0 with the same stock, cost and profit."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "old.db")
        db = sqlite3.connect(self.path)
        with open(os.path.join(HERE, "fixtures", "v89_database.sql"), encoding="utf-8") as f:
            db.executescript(f.read())
        self.old = {r[0]: r[1:] for r in db.execute("SELECT sku, on_hand, unit_cost FROM li_items")}
        self.moves = db.execute("SELECT id, sku, kind, qty, on_hand_after FROM li_movements ORDER BY id").fetchall()
        db.close()
        self.clock = Clock(T0 + 3 * DAY)

    def test_book_values_sales_and_history_survive(self):
        s = O.OpsStore(self.path, SHOP, clock=self.clock)
        L.LocalInventory(s)
        li = L.LocalInventory(s)       # second start: nothing runs twice
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        for sku, units, value, cost in db.execute("SELECT sku, on_hand, value, unit_cost FROM li_items"):
            self.assertEqual(((units, cost), value), (self.old[sku], units * cost))
        self.assertEqual(db.execute("SELECT id, sku, kind, qty, on_hand_after FROM li_movements WHERE actor!='migration' ORDER BY id").fetchall(), self.moves)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM li_movements WHERE estimated=0").fetchone()[0], 0)
        rep = s._read(lambda d: li._report(d, "month", "2026-12"))
        self.assertTrue(rep["reconciliation"]["all"], rep["reconciliation"])
        self.assertEqual((rep["orders"], rep["net_profit"], rep["refunds"]["count"]), (3, "-26.27", 2))   # what V8.9 itself reports
        states = [r[0] for r in db.execute("SELECT status FROM li_sales ORDER BY seq")]
        self.assertEqual(states, ["refunded", "refunded", "open", "cancelled", "completed"])
        for q in ("UPDATE li_movements SET qty=0", "DELETE FROM li_movements"):
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute(q)

    def test_old_access_keys_get_an_end_date(self):
        O.OpsStore(self.path, SHOP, clock=self.clock)
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT key_expires_at-created_at FROM ops_staff").fetchone()[0], 90 * DAY)


class F08Auth(Base):
    def code_now(self, secret, skew=0):
        return SA.totp(base64.b32decode(secret), self.clock.t // 30 + skew)

    def enrol(self):
        a = self.s.auth
        secret = a.login("owner-one", self.owner)["secret"]
        out = a.login("owner-one", self.owner, self.code_now(secret))
        self.clock.t += 30
        return secret, out

    def test_totp_matches_rfc_6238(self):
        for t, want in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")):
            self.assertEqual(SA.totp(b"12345678901234567890", t // 30), want)

    def test_access_key_ends_after_90_days(self):
        self.clock.t += 90 * DAY - 1
        self.s.whoami(self.owner)
        self.clock.t += 1
        self.assertEqual(self.code(self.s.whoami, self.owner), "unauthorized")
        self.assertEqual(self.code(self.s.auth.login, "operator-one", self.op), "unauthorized")

    def test_owner_needs_the_second_step_and_a_code_works_once(self):
        a = self.s.auth
        secret, out = self.enrol()
        self.assertEqual((out["status"], len(out["recovery_codes"])), ("signed_in", 8))
        self.assertEqual(a.login("owner-one", self.owner), {"status": "mfa_required"})
        c = self.code_now(secret)
        self.assertEqual(self.s.authenticate(a.login("owner-one", self.owner, c)["session"]), ("owner-one", "owner"))
        self.assertEqual(self.code(a.login, "owner-one", self.owner, c), "unauthorized")
        r = out["recovery_codes"][0]
        self.assertEqual(a.login("owner-one", self.owner, r)["status"], "signed_in")
        self.assertEqual(self.code(a.login, "owner-one", self.owner, r), "unauthorized")

    def test_nothing_secret_is_readable_in_the_database(self):
        secret, out = self.enrol()
        with open(self.path, "rb") as f:
            blob = f.read() + (open(self.path + "-wal", "rb").read() if os.path.exists(self.path + "-wal") else b"")
        for x in [self.owner, self.op, out["session"], secret, *out["recovery_codes"]]:
            self.assertNotIn(x.encode(), blob)
        self.assertNotIn(base64.b32decode(secret), blob)

    def test_session_idle_and_absolute_end(self):
        t = self.s.auth.login("operator-one", self.op)["session"]
        for _ in range(23):                                    # active every 30 min minus 1 s
            self.clock.t += SA.IDLE - 1
            self.s.whoami(t)
        self.clock.t = T0 + SA.ABSOLUTE
        self.assertEqual(self.code(self.s.whoami, t), "unauthorized")
        t = self.s.auth.login("operator-one", self.op)["session"]
        self.clock.t += SA.IDLE
        self.assertEqual(self.code(self.s.whoami, t), "unauthorized")

    def test_logout_rotation_deactivation_and_mfa_reset_end_sessions(self):
        a = self.s.auth

        def sess():
            return a.login("operator-one", self.op)["session"]
        t = sess()
        a.logout(t)
        self.assertEqual(self.code(self.s.whoami, t), "unauthorized")
        for act in ("end_sessions", "reset_mfa", "rotate_key", "deactivate"):
            t = sess()
            out = a.staff_action(self.owner, "operator-one", act)
            self.assertEqual((out["sessions_ended"], self.code(self.s.whoami, t)), (1, "unauthorized"))
            if act == "rotate_key":
                self.assertEqual(self.code(a.login, "operator-one", self.op), "unauthorized")
                self.op = out["key"]
        self.assertEqual(self.code(a.login, "operator-one", self.op), "unauthorized")
        self.assertEqual(self.code(a.staff_action, self.owner, "owner-one", "deactivate"), "last_owner")

    def test_only_the_owner_manages_staff(self):
        for who in (self.op, self.viewer):
            self.assertEqual(self.code(self.s.auth.staff, who), "forbidden")
            for act in ("rotate_key", "deactivate", "reset_mfa", "end_sessions"):
                self.assertEqual(self.code(self.s.auth.staff_action, who, "owner-one", act), "forbidden")

    def test_failed_sign_ins_are_limited_and_stop_writing(self):
        a = self.s.auth
        for _ in range(5):
            self.assertEqual(self.code(a.login, "operator-one", "wrong-key-wrong-key", ip="1.1.1.1"), "unauthorized")
        rows = self.sql("SELECT (SELECT COUNT(*) FROM ops_audit), (SELECT COUNT(*) FROM ops_login_fails)")
        for _ in range(50):
            self.assertEqual(self.code(a.login, "operator-one", self.op, ip="1.1.1.1"), "too_many_attempts")
        self.assertEqual(self.sql("SELECT (SELECT COUNT(*) FROM ops_audit), (SELECT COUNT(*) FROM ops_login_fails)"), rows)
        self.assertEqual(a.login("operator-one", self.op, ip="2.2.2.2")["status"], "signed_in")    # the person is not locked out elsewhere
        self.clock.t += SA.WINDOW
        self.assertEqual(a.login("operator-one", self.op, ip="1.1.1.1")["status"], "signed_in")

    def test_guessing_codes_is_limited_too(self):
        self.enrol()
        got = [self.code(self.s.auth.login, "owner-one", self.owner, "000000", ip="9.9.9.9") for _ in range(6)]
        self.assertEqual(got, ["unauthorized"] * 5 + ["too_many_attempts"])

    def test_unknown_person_and_wrong_key_look_the_same(self):
        msgs = set()
        for sid, k in (("operator-one", "wrong-key-wrong-key"), ("nobody-here", "wrong-key-wrong-key")):
            with self.assertRaises(O.Unauthorized) as cm:
                self.s.auth.login(sid, k, ip=sid)
            msgs.add(str(cm.exception))
        self.assertEqual(len(msgs), 1)

    def test_flood_of_bad_tokens_writes_a_bounded_audit(self):
        before = self.sql("SELECT COUNT(*) FROM ops_audit")[0][0]
        for i in range(200):
            self.code(self.s.whoami, f"key_wrong_wrong_wrong_{i}")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM ops_audit")[0][0] - before, O.AUTH_AUDIT_MAX)

    def test_production_takes_sessions_only(self):
        prod = O.OpsStore(self.path, SHOP, clock=self.clock, env="production", secret_key=KEY)
        self.assertEqual(self.code(prod.products, self.owner), "unauthorized")
        self.assertEqual(len(prod.products(prod.auth.login("viewer-one", self.viewer)["session"])), 9)

    def test_role_matrix_for_local_stock(self):
        sale = self.sale()
        calls = {
            "read": lambda t: self.li.summary(t),
            "sell": lambda t: self.sale(t),
            "receive": lambda t: self.adjust("receive", who=t, qty=1),
            "count": lambda t: self.adjust("correct", who=t, counted=self.item()["on_hand"] + 1, reason="count"),
            "cost": lambda t: self.li.update_item(t, "L-A5857", {"unit_cost": f"{self.n}.11"}, self.item()["version"], self.rid()),
            "refund": lambda t: self.act(sale, "refund", t, restock=True, reason="x"),
        }
        allowed = {}
        for role, t in (("viewer", self.viewer), ("operator", self.op), ("owner", self.owner)):
            allowed[role] = []
            for name, fn in calls.items():
                try:
                    fn(t)
                    allowed[role].append(name)
                except O.Forbidden:
                    pass
        self.assertEqual(allowed, {"viewer": ["read"], "operator": ["read", "sell", "receive"], "owner": list(calls)})


class Http(Base):
    """The real server over real sockets."""

    def start(self, **kw):
        httpd = AS.serve(self.s, port=0, **kw)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        self.port = httpd.server_port

    def call(self, method, path, body=None, cookie=None, csrf=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {k.replace("_", "-"): v for k, v in headers.items()}
        if cookie:
            h["Cookie"] = cookie
        if method == "POST":
            h = {"Content-Type": "application/json", "X-Ardora-Ops": "1", **h}
            if csrf:
                h["X-CSRF-Token"] = csrf
        c.request(method, path, json.dumps(body or {}) if method == "POST" else None, h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        out = json.loads(raw) if "json" in r.headers["Content-Type"] else raw.decode()
        return r.status, out, r.headers

    def sign_in(self, sid="operator-one", key=None):
        st, out, h = self.call("POST", "/api/session/login", {"staff_id": sid, "key": key or self.op})
        self.assertEqual((st, out["status"]), (200, "signed_in"))
        self.assertNotIn("session", out)
        cookie = h["Set-Cookie"].split(";")[0]
        return cookie, self.call("GET", "/api/whoami", cookie=cookie)[1]["csrf"], h["Set-Cookie"]

    def test_only_the_session_cookie_opens_the_api(self):
        self.start()
        self.assertEqual(self.call("GET", "/api/products")[0], 401)
        self.assertEqual(self.call("GET", "/api/products", Authorization="Bearer " + self.owner)[0], 401)
        self.assertEqual(self.call("GET", "/api/products", cookie="ardora_session=" + self.owner)[0], 401)
        cookie, csrf, raw = self.sign_in()
        self.assertIn("HttpOnly; SameSite=Strict", raw)
        self.assertEqual(self.call("GET", "/api/products", cookie=cookie)[0], 200)
        self.assertEqual(self.call("POST", "/api/session/logout", cookie=cookie, csrf=csrf)[0], 200)
        self.assertEqual(self.call("GET", "/api/products", cookie=cookie)[0], 401)

    def test_changes_need_csrf_token_origin_and_known_host(self):
        self.start()
        cookie, csrf, _ = self.sign_in()
        body = {"lines": [{"sku": "L-A5857", "qty": 1}], "delivery": {"method": "pickup"}, "payment": "cash", "complete": True, "request_id": "http-sale-1"}
        post = lambda **kw: self.call("POST", "/api/local/sales", body, **kw)  # noqa: E731
        self.assertEqual(post(cookie=cookie)[1]["error"], "bad_csrf_token")
        self.assertEqual(post(cookie=cookie, csrf="0" * 64)[1]["error"], "bad_csrf_token")
        self.assertEqual(post(cookie=cookie, csrf=csrf, Origin="https://evil.example")[1]["error"], "bad_origin")
        self.assertEqual(self.call("GET", "/", Host="evil.example")[0], 421)
        self.assertEqual(self.item()["on_hand"], 9)
        self.assertEqual(post(cookie=cookie, csrf=csrf)[1], post(cookie=cookie, csrf=csrf)[1])   # resent after a lost answer
        self.assertEqual(self.item()["on_hand"], 8)

    def test_scripts_run_with_a_fresh_nonce_only(self):
        self.start()
        seen = set()
        for _ in range(2):
            st, page, h = self.call("GET", "/")
            script = next(x for x in h["Content-Security-Policy"].split("; ") if x.startswith("script-src"))
            self.assertNotIn("unsafe", script)
            nonce = script.split("'nonce-")[1].rstrip("'")
            self.assertEqual(page.count("<script "), page.count(f'<script nonce="{nonce}"'))
            seen.add(nonce)
        self.assertEqual(len(seen), 2)

    def test_two_devices_see_the_same_stock_and_conflicts(self):
        self.start()
        phone, laptop = self.sign_in(), self.sign_in("viewer-one", self.viewer)
        desk = self.sign_in()
        adj = {"kind": "receive", "qty": 2, "expected_version": 1}
        self.assertEqual(self.call("POST", "/api/local/items/L-A5857/adjust", dict(adj, request_id="phone-0001"), phone[0], phone[1])[0], 200)
        st, out, _ = self.call("POST", "/api/local/items/L-A5857/adjust", dict(adj, request_id="desk-00001"), desk[0], desk[1])
        self.assertEqual((st, out["error"]), (409, "stale"))
        self.assertEqual(self.call("GET", "/api/local/items", cookie=laptop[0])[1][0]["on_hand"], 11)

    def test_flood_of_dead_sessions_is_cut_off_before_the_database(self):
        self.start()
        got = [self.call("GET", "/api/products", cookie="ardora_session=ses_" + "x" * 40)[0] for _ in range(62)]
        self.assertEqual((got[:60], got[60:]), ([401] * 60, [429] * 2))

    def test_behind_a_tls_proxy(self):
        self.start(public_origin="https://panel.example.com")
        ok = {"Host": "panel.example.com", "X_Forwarded_Proto": "https", "X_Forwarded_For": "6.6.6.6, 203.0.113.9"}
        self.assertEqual(self.call("GET", "/", Host="panel.example.com")[0], 421)       # plain http
        self.assertEqual(self.call("GET", "/")[0], 421)
        st, out, h = self.call("POST", "/api/session/login", {"staff_id": "operator-one", "key": self.op}, Origin="https://panel.example.com", **ok)
        self.assertEqual((st, h["Strict-Transport-Security"]), (200, "max-age=31536000"))
        self.assertTrue(h["Set-Cookie"].startswith("__Host-ardora=") and h["Set-Cookie"].endswith("; Secure"))

    def test_production_refuses_to_start_without_https_origin(self):
        prod = O.OpsStore(self.path, SHOP, env="production", secret_key=KEY)
        with self.assertRaises(ValueError):
            AS.serve(prod, port=0)
        with self.assertRaises(ValueError):
            AS.serve(prod, port=0, public_origin="http://panel.example.com")

    def test_lasting_database_survives_a_restart(self):
        env = dict(os.environ, SHOP_DOMAIN=SHOP, ARDORA_SECRET_KEY=V.new_key(), PYTHONUNBUFFERED="1")
        path = os.path.join(self.tmp.name, "lasting.db")

        def boot(*extra):
            p = subprocess.Popen([sys.executable, "admin_server.py", "--db", path, "--port", "0", *extra], cwd=HERE, env=env, stdout=subprocess.PIPE, text=True)
            self.addCleanup(p.stdout.close)
            self.addCleanup(p.wait)
            self.addCleanup(p.kill)
            self.port = int(p.stdout.readline().rsplit(":", 1)[1].strip("/\n"))
            return p
        p = boot("--init-owner", "arda-test")
        key = p.stdout.readline().split()[-1]
        setup = self.call("POST", "/api/session/login", {"staff_id": "arda-test", "key": key})[1]
        import time
        code = SA.totp(base64.b32decode(setup["secret"]), int(time.time()) // 30)
        h = self.call("POST", "/api/session/login", {"staff_id": "arda-test", "key": key, "code": code})[2]
        cookie = h["Set-Cookie"].split(";")[0]
        csrf = self.call("GET", "/api/whoami", cookie=cookie)[1]["csrf"]
        self.assertEqual(self.call("POST", "/api/local/items", {"sku": "L-KEEP", "name": "Kept", "unit_cost": "1", "price": "2", "initial_qty": 5,
                                                                "request_id": "keep-00001"}, cookie, csrf)[0], 200)
        p.kill()
        p.wait()
        boot()
        self.assertEqual(self.call("GET", "/api/local/items", cookie=cookie)[1][0]["on_hand"], 5)
        self.assertEqual(os.stat(path).st_mode & 0o077, 0)


class F04Backup(Base):
    def setUp(self):
        super().setUp()
        self.act(self.sale(tax="2.50", payment="card"), "refund", restock=True, reason="unopened")
        self.sale(complete=False, reserve=True)
        p = self.tmp.name
        self.dbs = {"owner": self.path, "members": os.path.join(p, "founders.db"), "club": os.path.join(p, "club.db"), "inbox": os.path.join(p, "inbox.db")}
        F.Founders(self.dbs["members"], clock=self.clock)
        C.Club(self.dbs["club"], clock=self.clock)
        I.Inbox(self.dbs["inbox"], b"s" * 32, clock=self.clock)
        self.key, self.dir = os.urandom(32), os.path.join(p, "backups")

    def make(self):
        return B.create(self.dbs, self.dir, self.key, clock=self.clock)

    def test_empty_machine_restore_matches_in_every_table(self):
        out = self.make()
        new = os.path.join(self.tmp.name, "new")
        B.restore(out["path"], new, self.key)
        for name, path in self.dbs.items():
            a, b = sqlite3.connect(path), sqlite3.connect(os.path.join(new, name + ".db"))
            self.assertEqual(list(a.iterdump()), list(b.iterdump()), name)
            a.close()
            b.close()
        s = O.OpsStore(os.path.join(new, "owner.db"), SHOP, clock=self.clock, secret_key=KEY)
        li = L.LocalInventory(s)
        self.assertEqual(li.report(self.owner, "month", "2026-12"), self.li.report(self.owner, "month", "2026-12"))
        self.assertEqual(s.audit_log(self.owner), self.s.audit_log(self.owner))
        self.assertEqual(li.create_sale(self.op, {"lines": [{"sku": "L-A5857", "qty": 1}], "delivery": {"method": "pickup"}, "payment": "cash",
                                                  "request_id": "after-restore-1"})["id"], "LS-000003")
        db = sqlite3.connect(s.path)
        with self.assertRaises(sqlite3.DatabaseError):
            db.execute("DELETE FROM ops_audit")               # append-only rules came back too
        db.close()
        local = out["manifest"]["databases"]["owner"]["local"]
        self.assertEqual((local["units"], local["sales"], local["tax_cents"], local["refunds"]), (25, 2, 250, 1))

    def test_file_is_encrypted_and_private(self):
        out = self.make()
        with open(out["path"], "rb") as f:
            blob = f.read()
        for word in (b"SQLite format", b"L-A5857", b"manifest", b"owner-one"):
            self.assertNotIn(word, blob)
        self.assertEqual((os.stat(out["path"]).st_mode & 0o777, len(os.listdir(self.dir))), (0o600, 1))

    def test_wrong_key_changed_byte_or_cut_file_is_refused(self):
        path = self.make()["path"]
        with self.assertRaises(V.VaultError):
            B.verify(path, os.urandom(32))
        with open(path, "rb") as f:
            blob = f.read()
        for bad in (blob[:5000] + bytes([blob[5000] ^ 1]) + blob[5001:], blob[:-100], b""):
            with open(path, "wb") as f:
                f.write(bad)
            with self.assertRaises(V.VaultError):
                B.verify(path, self.key)

    def test_restore_never_overwrites(self):
        path = self.make()["path"]
        with self.assertRaises(B.BackupError):
            B.restore(path, self.tmp.name, self.key)

    def test_missing_or_inconsistent_database_stops_the_backup(self):
        self.dbs["club"] += ".typo"
        with self.assertRaises(B.BackupError):
            self.make()
        self.assertFalse(os.path.exists(self.dbs["club"]))
        self.dbs = {"owner": self.path}
        db = sqlite3.connect(self.path)
        db.execute("UPDATE li_items SET on_hand=on_hand+1 WHERE sku='L-A5857'")
        db.commit()
        db.close()
        with self.assertRaises(B.BackupError):
            self.make()

    def test_backup_while_sales_are_written(self):
        stop, errors = threading.Event(), []

        def sell():
            while not stop.is_set():
                try:
                    self.adjust("receive", qty=1)
                    self.sale()
                except Exception as e:  # reported below
                    errors.append(e)
        t = threading.Thread(target=sell)
        t.start()
        try:
            for _ in range(5):
                B.verify(self.make()["path"], self.key)
                self.clock.t += 1
        finally:
            stop.set()
            t.join()
        self.assertEqual(errors, [])

    def test_status_and_prune(self):
        self.assertFalse(B.status(self.dir, clock=self.clock)["ok"])
        for _ in range(9):
            self.make()
            self.clock.t += DAY
        self.assertTrue(B.status(self.dir, clock=self.clock)["ok"])
        with self.assertRaises(B.BackupError):
            B.prune(self.dir, 1)
        self.assertEqual((len(B.prune(self.dir, 7)), len(B.listing(self.dir))), (2, 7))
        self.clock.t += 3 * DAY
        self.assertFalse(B.status(self.dir, clock=self.clock)["ok"])


class ShopifyOrders(Base):
    """Signed (fake) webhooks through the real inbox. No Shopify or Selfnamed connection exists here."""

    def setUp(self):
        super().setUp()
        self.q = I.Inbox(os.path.join(self.tmp.name, "inbox.db"), b"w" * 32, clock=self.clock, shop_domain=SHOP)
        self.router = EV.EventRouter(self.q, local=self.li)

    def send(self, wid, order, topic="orders/paid"):
        raw = json.dumps(order).encode()
        r = self.q.receive(raw, {"X-Shopify-Topic": topic, "X-Shopify-Webhook-Id": wid, "X-Shopify-Shop-Domain": SHOP,
                                 "X-Shopify-Hmac-Sha256": I.sign(raw, b"w" * 32)})
        return r["status"], self.q.process(self.router.handlers())

    def order(self, oid=5001, lines=(("L-A5857", 2),), **kw):
        return dict({"id": oid, "currency": "USD", "total_discounts": "4.00", "total_tax": "5.10", "line_items":
                     [{"sku": s, "quantity": q, "price": "36.00"} for s, q in lines],
                     "total_shipping_price_set": {"shop_money": {"amount": "6.00", "currency_code": "USD"}}}, **kw)

    def test_same_order_twice_takes_stock_once(self):
        self.assertEqual(self.send("w1", self.order())[1]["done"], 1)
        self.assertEqual(self.send("w1", self.order())[0], "duplicate")           # Shopify retry
        self.assertEqual(self.send("w2", self.order())[1]["done"], 1)              # same order, new webhook id
        s = self.li.sales(self.owner)
        self.assertEqual((len(s), s[0]["shopify_order_id"], s[0]["payment"]["status"], s[0]["total"]), (1, "5001", "paid", "79.10"))
        self.assertEqual((self.item()["on_hand"], self.item()["available"]), (9, 7))
        self.act(s[0], "complete", self.op)
        self.send("w3", self.order())
        self.assertEqual(self.item()["on_hand"], 7)
        self.report()

    def test_supplier_orders_are_left_alone(self):
        self.assertEqual(self.send("w1", self.order(lines=[("A5857", 1)]))[1]["done"], 1)
        self.assertEqual(self.li.sales(self.owner), [])

    def test_unclear_orders_wait_for_the_owner(self):
        for n, o in enumerate((self.order(1, [("L-A5857", 1), ("A5857", 1)]), self.order(2, [("L-A5857", 10)]), self.order(3, [("L-NOPE", 1)]),
                               self.order(4, currency="EUR"))):
            self.assertEqual(self.send(f"w{n}", o)[1]["dead"], 1)
        self.assertEqual((len(self.q.alerts()), self.li.sales(self.owner)), (4, []))

    def test_cancel_or_refund_in_shopify_raises_an_alert_for_a_local_sale(self):
        self.send("w1", self.order())
        self.assertEqual(self.send("w2", {"id": 5001}, "orders/cancelled")[1]["dead"], 1)
        self.assertEqual(self.send("w3", {"id": 9, "order_id": 777}, "refunds/create")[1]["done"], 1)
        self.act(self.li.sales(self.owner)[0], "cancel", reason="cancelled in Shopify")
        self.assertEqual(self.send("w4", {"id": 5001}, "orders/cancelled")[1]["done"], 1)


if __name__ == "__main__":
    unittest.main()
