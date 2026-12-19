"""V8: QR removed, 16-digit activation number, card activation flow, security event log and alerts,
PII redaction, secrets from the environment, backup and restore.
Run: python3 -m unittest -v test_founders_v8.py"""
import json
import os
import pathlib
import re
import sqlite3
import tempfile
import threading
import unittest

import founders as F
from test_founders import Clock, phone
from test_founders_owner import OWNER, line, order, refund


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "v8.db")
        self.svc = F.Founders(self.path, clock=self.clock, config=OWNER)

    def join(self, cid, amount=120.0):
        self.svc.phone_verified(cid, phone(cid))
        return self.svc.order_paid(order(1000 + cid, cid, [line(amount)]))

    def number_of(self, serial):
        return {j["serial"]: j["activation_number"] for j in self.svc.print_jobs()}[serial]

    def shipped_member(self, cid):
        """Member whose card was printed (number read from the print job), packed and shipped."""
        r = self.join(cid)
        serial = r["card"]["serial"]
        number = self.number_of(serial)
        self.svc.card_advance(serial, "packed")
        self.svc.card_advance(serial, "shipped", carrier="USPS", tracking_number="TEST-%d" % cid)
        return serial, number

    def outbox(self, action):
        db = self.svc._connect()
        rows = [json.loads(r[0]) for r in db.execute("SELECT payload FROM outbox WHERE action=? ORDER BY id", (action,))]
        db.close()
        return rows

    def raw_db(self):
        return b"".join(pathlib.Path(p).read_bytes() for p in (self.path, self.path + "-wal") if os.path.exists(p))

    def activate(self, cid, number, ph=None, ip="203.0.113.9"):
        self.svc.activation_start(cid, number, ph or phone(cid), ip=ip)
        return self.svc.activation_confirm(cid, number, ph or phone(cid), True, ip=ip)


class ActivationNumber(Base):
    def test_format_leading_zero_and_16_digits(self):
        for _ in range(2000):
            n = F.new_activation_number()
            self.assertRegex(n, r"^0\d{15}$")

    def test_numbers_are_not_sequential_or_repeated(self):
        nums = [F.new_activation_number() for _ in range(5000)]
        self.assertEqual(len(set(nums)), 5000)
        # rough uniformity of the 15 random digits (chi-square, 9 dof, p~0.0001 cut-off 33.7)
        digits = "".join(n[1:] for n in nums)
        exp = len(digits) / 10
        chi = sum((digits.count(str(d)) - exp) ** 2 / exp for d in range(10))
        self.assertLess(chi, 33.7)

    def test_never_a_payment_card_range(self):
        self.assertTrue(all(F.new_activation_number()[0] == "0" for _ in range(100)))

    def test_normalize_accepts_spaces_and_dashes_only(self):
        self.assertEqual(F.normalize_activation("0123 4567-8901 2345"), "0123456789012345")
        for bad in ("1123456789012345", "012345678901234", "01234567890123456", "0123abcd89012345", "", None):
            self.assertIsNone(F.normalize_activation(bad))

    def test_number_is_never_stored_except_in_print_job(self):
        serial, number = self.shipped_member(1)
        self.assertEqual(self.svc.print_jobs(), [])           # destroyed when packed
        self.assertNotIn(number.encode(), self.raw_db_checkpointed())

    def raw_db_checkpointed(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.execute("VACUUM")
        db.close()
        return self.raw_db()

    def test_card_creation_returns_only_last4(self):
        r = self.join(1)
        self.assertEqual(set(r["card"]), {"serial", "activation_last4"})
        self.assertEqual(self.number_of(r["card"]["serial"])[-4:], r["card"]["activation_last4"])
        self.assertNotIn("activation_number", json.dumps(self.outbox("card_print_queue")))


class Activation(Base):
    def test_happy_path_single_use(self):
        serial, number = self.shipped_member(1)
        out = self.activate(1, number)
        self.assertEqual(out, {"activated": True, "number": "001/100", "last4": number[-4:]})
        self.assertEqual(self.svc.stats()["cards_activated"], 1)
        with self.assertRaises(F.Rejected) as e:
            self.svc.activation_start(1, number, phone(1))
        self.assertEqual(e.exception.code, "already_activated")
        self.assertIn({"customer_id": "1", "ardora.founders_card_activated": True, "ardora.founders_card_last4": number[-4:]},
                      self.outbox("customer_metafields_set"))
        self.assertEqual(self.svc.card_history(serial)[-1]["status"], "activated")

    def test_sms_requested_through_outbox_only(self):
        serial, number = self.shipped_member(1)
        self.svc.activation_start(1, number, phone(1))
        sms = [o for o in self.outbox("sms_verification_start") if o.get("purpose") == "card_activation"]
        self.assertEqual(sms, [{"customer_id": "1", "phone_last2": phone(1)[-2:], "purpose": "card_activation"}])

    def test_other_customer_cannot_use_my_number(self):
        _, number = self.shipped_member(1)
        self.shipped_member(2)
        with self.assertRaises(F.Rejected) as e:
            self.svc.activation_start(2, number, phone(2))
        self.assertEqual(e.exception.code, "card_not_verified")

    def test_wrong_phone_is_refused_with_same_message(self):
        _, number = self.shipped_member(1)
        msgs = set()
        for args in ((1, number, phone(99)), (1, "0" * 16, phone(1)), (1, "garbage", phone(1)), (1, number, "not a phone")):
            with self.assertRaises(F.Rejected) as e:
                self.svc.activation_start(*args)
            msgs.add((e.exception.code, str(e.exception)))
        self.assertEqual(len(msgs), 1)  # no oracle: every mismatch looks identical

    def test_card_not_shipped_cannot_be_activated(self):
        r = self.join(1)
        number = self.number_of(r["card"]["serial"])
        with self.assertRaises(F.Rejected) as e:
            self.svc.activation_start(1, number, phone(1))
        self.assertEqual(e.exception.code, "card_not_verified")

    def test_lock_after_five_failures_then_unlock_after_an_hour(self):
        _, number = self.shipped_member(1)
        for i in range(5):
            with self.assertRaises(F.Rejected):
                self.svc.activation_start(1, "0%015d" % i, phone(1))
            self.clock.t += 61
        with self.assertRaises(F.Rejected) as e:
            self.svc.activation_start(1, number, phone(1))  # even the right number is refused while locked
        self.assertEqual(e.exception.code, "too_many_attempts")
        self.assertTrue(any(a["kind"] == "activation_locked" for a in self.svc.security_alerts()) or
                        any(x["kind"] == "activation_locked" for x in self.svc.security_log()))
        self.clock.t += 3601
        self.assertTrue(self.svc.activation_start(1, number, phone(1))["sms_sent"])

    def test_ip_daily_limit(self):
        for c in range(1, 6):
            self.shipped_member(c)
        n = 0
        for c in range(1, 6):
            for i in range(4):
                n += 1
                with self.assertRaises(F.Rejected) as e:
                    self.svc.activation_start(c, "0%015d" % (n * 7), phone(c), ip="198.51.100.7")
                self.assertEqual(e.exception.code, "card_not_verified")
        with self.assertRaises(F.Rejected) as e:
            self.svc.activation_start(1, "0%015d" % 1, phone(1), ip="198.51.100.7")
        self.assertEqual(e.exception.code, "rate_limited")

    def test_wrong_sms_code_counts_as_failure(self):
        _, number = self.shipped_member(1)
        self.svc.activation_start(1, number, phone(1))
        with self.assertRaises(F.Rejected) as e:
            self.svc.activation_confirm(1, number, phone(1), False)
        self.assertEqual(e.exception.code, "wrong_code")

    def test_confirm_needs_recent_start(self):
        _, number = self.shipped_member(1)
        with self.assertRaises(F.Rejected) as e:
            self.svc.activation_confirm(1, number, phone(1), True)
        self.assertEqual(e.exception.code, "code_expired")
        self.svc.activation_start(1, number, phone(1))
        self.clock.t += 601
        with self.assertRaises(F.Rejected) as e:
            self.svc.activation_confirm(1, number, phone(1), True)
        self.assertEqual(e.exception.code, "code_expired")

    def test_parallel_confirmations_activate_once(self):
        _, number = self.shipped_member(1)
        self.svc.activation_start(1, number, phone(1))
        results = []

        def go():
            svc = F.Founders(self.path, clock=self.clock, config=OWNER)
            try:
                results.append(svc.activation_confirm(1, number, phone(1), True)["activated"])
            except F.Rejected as e:
                results.append(e.code)
        ts = [threading.Thread(target=go) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count("already_activated"), 7)

    def test_replaced_card_old_number_dead_new_number_works(self):
        serial, number = self.shipped_member(1)
        new = self.svc.card_replace(serial, "lost_in_transit", actor="staff:1")
        new_number = self.number_of(new["serial"])
        self.assertNotEqual(new_number, number)
        self.svc.card_advance(new["serial"], "packed")
        self.svc.card_advance(new["serial"], "shipped", carrier="USPS", tracking_number="T2")
        with self.assertRaises(F.Rejected):
            self.svc.activation_start(1, number, phone(1))
        self.clock.t += 61
        self.assertTrue(self.activate(1, new_number)["activated"])

    def test_removed_membership_card_cannot_be_activated(self):
        serial, number = self.shipped_member(1)
        self.assertEqual(self.svc.refund_created(refund(1001, 120.0)), "removed_number_retired")
        with self.assertRaises(F.Rejected):
            self.svc.activation_start(1, number, phone(1))
        self.assertEqual(self.join(2)["number"], "002/100")  # shipped number 001 is never reissued


class SecurityLog(Base):
    def test_bad_hmac_logged_and_alerted(self):
        for _ in range(5):
            code, out = self.svc.handle_webhook(b"{}", {"X-Shopify-Hmac-Sha256": "nope", "X-Shopify-Topic": "orders/paid"}, b"s")
            self.assertEqual((code, out), (401, "bad_hmac"))
        self.assertIn("webhook_bad_hmac", [a["kind"] for a in self.svc.security_alerts()])

    def test_wrong_shop_is_critical(self):
        import base64, hashlib, hmac
        body = b"{}"
        sig = base64.b64encode(hmac.new(b"s", body, hashlib.sha256).digest()).decode()
        self.svc.handle_webhook(body, {"X-Shopify-Hmac-Sha256": sig, "X-Shopify-Shop-Domain": "evil.myshopify.com"}, b"s")
        a = {x["kind"]: x["severity"] for x in self.svc.security_alerts()}
        self.assertEqual(a.get("webhook_wrong_shop"), "critical")

    def test_admin_denials_are_security_events(self):
        import base64, hashlib, hmac, time as _t
        def tok(sub):
            enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
            h, p = enc({"alg": "HS256", "typ": "JWT"}), enc({"aud": "key", "dest": "https://ardora-dev.myshopify.com",
                                                             "iss": "https://ardora-dev.myshopify.com/admin", "sub": sub,
                                                             "nbf": self.clock() - 1, "exp": self.clock() + 60})
            s = base64.urlsafe_b64encode(hmac.new(b"sec", (h + "." + p).encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
            return h + "." + p + "." + s
        api = F.AdminAPI(self.svc, "key", b"sec", {"7": "viewer"})
        for _ in range(3):
            with self.assertRaises(F.Rejected):
                api.call(tok("7"), "export_csv")
        with self.assertRaises(F.Rejected):
            api.call("bad.token.x", "stats")
        kinds = [x["kind"] for x in self.svc.security_log()]
        self.assertEqual(kinds.count("admin_denied"), 3)
        self.assertEqual(kinds.count("admin_bad_token"), 1)
        self.assertIn("admin_denied", [a["kind"] for a in self.svc.security_alerts()])

    def test_security_log_contains_no_pii(self):
        self.svc.security_event("test", "info", "jane.doe@example.com +1 415 555 0101", {"ip": "203.0.113.5", "n": "0123456789012345"})
        row = self.svc.security_log()[0]
        blob = json.dumps(row)
        for leak in ("jane.doe", "555 0101", "203.0.113.5", "0123456789012345"):
            self.assertNotIn(leak, blob)


class Redaction(unittest.TestCase):
    def test_redacts_pii_and_secrets(self):
        cases = {
            "mail me at a.b+c@example.co.uk": "[email]",
            "call (415) 555-0101 now": "[phone]",
            "+14155550101": "[phone]",
            "card 0123 4567 8901 2345": "[number]",
            "from 192.168.10.4": "[ip]",
            "token=shpat_0123456789abcdef0123": "[secret]",
            'authorization: Bearer abc.def': "[secret]",
            "X-Shopify-Hmac-Sha256: abcdEFGH==": "[secret]",
        }
        for text, mark in cases.items():
            out = F.redact(text)
            self.assertIn(mark, out, text)
        self.assertEqual(F.redact("order 1001 for $120.00"), "order 1001 for $120.00")  # business data stays


class EnvConfig(unittest.TestCase):
    GOOD = {"SHOPIFY_API_KEY": "k", "SHOPIFY_API_SECRET": "s", "SHOP_DOMAIN": "ardora.myshopify.com", "PHONE_PEPPER": "x" * 40}

    def test_production_refuses_missing_or_weak(self):
        for k in self.GOOD:
            env = dict(self.GOOD)
            del env[k]
            with self.assertRaises(RuntimeError):
                F.config_from_env(env)
        with self.assertRaises(RuntimeError):
            F.config_from_env(dict(self.GOOD, PHONE_PEPPER="short"))
        with self.assertRaises(RuntimeError):
            F.config_from_env(dict(self.GOOD, SHOP_DOMAIN="ardorawellness.net"))
        self.assertEqual(F.config_from_env(self.GOOD)["shop_domain"], "ardora.myshopify.com")

    def test_no_secret_literals_in_source(self):
        src = pathlib.Path(F.__file__).read_text()
        self.assertIsNone(re.search(r"shp(at|ss|ca|pa)_[0-9a-f]{16,}", src))
        self.assertIsNone(re.search(r"sk_live_|AKIA[0-9A-Z]{16}|AC[0-9a-f]{32}", src))


class Backup(Base):
    def test_backup_restore_roundtrip(self):
        for c in range(1, 6):
            self.join(c)
        dest = os.path.join(self.dir, "backup.db")
        info = self.svc.backup(dest)
        self.assertEqual((info["integrity"], info["members"]), ("ok", 5))
        self.svc.order_cancelled(order(1001, 1, [line(120)]))
        self.assertEqual(self.svc.stats()["members"], 4)
        self.assertEqual(self.svc.restore(dest)["members"], 5)

    def test_damaged_backup_is_refused(self):
        self.join(1)
        dest = os.path.join(self.dir, "b.db")
        self.svc.backup(dest)
        with open(dest, "r+b") as f:
            f.seek(4096 + 100)
            f.write(os.urandom(2048))
        with self.assertRaises(Exception):
            self.svc.restore(dest)
        self.assertEqual(self.svc.stats()["members"], 1)


if __name__ == "__main__":
    unittest.main()
