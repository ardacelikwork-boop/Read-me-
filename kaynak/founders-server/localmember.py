"""V9.1 local sales <-> Member Club: one verified customer identity for the online and the local channel.

The common identity is the Shopify customer id. Staff never type a name, phone, email or customer id; the customer proves
who they are from their own signed-in account, in one of two ways:
  * member code: the member opens the account page and shows an 8-character code (valid 10 minutes, works once); staff enter
    it with the sale;
  * claim code: a sale without a member gets a 12-character code on the receipt (valid 30 days, works once); the customer
    enters it in their own signed-in account.
Codes are stored only as a hash, a new code cancels the older one, wrong codes are counted and blocked, and a sale can be
linked once, up to LINK_DAYS after handover. No QR code is used.

Points, badges, Founders 100 and Monthly Drops are NOT calculated here. When a linked sale is handed over (or refunded) the
same transaction writes an event into li_events. relay() moves it into the inbox, where the same modules that handle online
orders process it once. So both channels share one Founders pool (100 numbers, one per customer and phone) and one ledger.
Order ids are LS-000001: they can't meet a Shopify id, and no module sends them to Selfnamed (catalog.route_order).
"""
import hashlib
import hmac
import json
import re
import secrets

from localerrors import E

ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"          # no 0/O, 1/I/L, U
CODES = {"member": (8, 10 * 60), "claim": (12, 30 * 86400)}   # length, seconds valid
LINK_DAYS = 30                                      # how long after handover a sale can still be linked (draft, owner decision)
FAIL_LIMIT, FAIL_WINDOW = 10, 3600                   # wrong codes per person and hour
LINKABLE = ("open", "reserved", "completed", "partially_refunded")
SOURCE = "ardora-local"


def clean(code):
    return re.sub(r"[\s-]", "", code).upper() if isinstance(code, str) else ""


def pretty(code):
    return "-".join(code[i:i + 4] for i in range(0, len(code), 4))


def usd(cents):
    return f"{cents // 100}.{cents % 100:02d}"


class LocalMember:
    """Mixed into localinv.LocalInventory; uses its store, transactions, request ids and audit log."""

    # ------------------------------------------------------------------ codes
    def _code_hash(self, kind, code):
        key = self.s.auth.key or b"development"         # keyed, so a copied database can't be searched for short codes
        return hmac.new(key, f"local-{kind}:{self.shop}:{code}".encode(), hashlib.sha256).hexdigest()

    def _new_code(self, db, kind, customer=None, sale=None, until=None):
        n, ttl = CODES[kind]
        now = self._now()
        code = "".join(secrets.choice(ALPHABET) for _ in range(n))
        end = min(now + ttl, until or now + ttl)
        db.execute("DELETE FROM li_codes WHERE shop=? AND kind=? AND used_at IS NULL AND (customer_id IS ? AND sale_id IS ? OR expires_at<?)",
                   (self.shop, kind, customer, sale, now))
        db.execute("INSERT INTO li_codes(shop,code_hash,kind,customer_id,sale_id,created_at,expires_at) VALUES (?,?,?,?,?,?,?)",
                   (self.shop, self._code_hash(kind, code), kind, customer, sale, now, end))
        return pretty(code), end

    def _use_code(self, db, kind, code, used_for):
        """Spend a code. Unknown, expired, used and mistyped codes all give the same answer."""
        code, now = clean(code), self._now()
        r = db.execute("SELECT customer_id, sale_id FROM li_codes WHERE shop=? AND code_hash=? AND kind=?",
                       (self.shop, self._code_hash(kind, code), kind)).fetchone() if len(code) == CODES[kind][0] else None
        if not r or db.execute("UPDATE li_codes SET used_at=?, used_for=? WHERE shop=? AND code_hash=? AND used_at IS NULL AND expires_at>?",
                               (now, used_for, self.shop, self._code_hash(kind, code), now)).rowcount != 1:
            raise E("code_not_valid", "this code is not valid (wrong, used or expired); ask for a new one", 422, {kind + "_code": "not valid"})
        return r

    def _guarded(self, who, fn):
        """Count wrong codes per person outside the rolled-back transaction; too many -> refused before looking at the code."""
        now = self._now()
        if self.s._read(lambda db: db.execute("SELECT COUNT(*) FROM li_code_fails WHERE shop=? AND who=? AND at>?",
                                              (self.shop, who, now - FAIL_WINDOW)).fetchone()[0]) >= FAIL_LIMIT:
            raise E("too_many_attempts", "too many wrong codes; try again in an hour", 429)
        try:
            return fn()
        except Exception as e:
            if getattr(e, "code", "") == "code_not_valid":
                def tx(db):
                    db.execute("DELETE FROM li_code_fails WHERE at<?", (now - 86400,))
                    db.execute("INSERT INTO li_code_fails(shop,who,at) VALUES (?,?,?)", (self.shop, who, now))
                self.s._tx(tx)
            raise

    # ------------------------------------------------------------------ linking (caller holds the transaction)
    def _link(self, db, s, customer, how):
        if s["customer"] is not None:
            raise E("already_linked", "this sale already belongs to a member", 409)
        if s["shopify_order_id"] is not None:
            raise E("shopify_order", "this sale came from a Shopify order; its own customer already earned from it", 409)
        if s["status"] not in LINKABLE:
            raise E("invalid_state", "a " + s["status"] + " sale earns nothing", 422)
        if s["completed_at"] is not None and self._now() > s["completed_at"] + LINK_DAYS * 86400:
            raise E("too_late", f"a sale can be linked up to {LINK_DAYS} days after handover", 422)
        s["customer"], s["linked_at"], s["linked_by"] = customer, self._now(), how
        if s["completed_at"] is not None:
            self._emit_paid(db, s)
            for r in s["refunds"]:
                self._emit_refund(db, s, r)

    # ------------------------------------------------------------------ events for the shared modules
    def _emit(self, db, event_id, topic, body):
        db.execute("INSERT INTO li_events(shop,event_id,topic,body,created_at) VALUES (?,?,?,?,?)",
                   (self.shop, event_id, topic, json.dumps(body, sort_keys=True), self._now()))

    def _emit_paid(self, db, s):
        lines = [{"sku": ln["sku"], "price": usd(ln["unit_price"]), "quantity": ln["qty"], "gift_card": False,
                  "discount_allocations": [{"amount": usd(ln["qty"] * ln["unit_price"] - ln["net"])}]} for ln in s["lines"]]
        self._emit(db, f"local:{s['id']}:paid", "orders/paid", {
            "id": s["id"], "source_name": SOURCE, "customer": {"id": s["customer"]}, "financial_status": "paid", "currency": "USD",
            "_paid_at": s["payment"]["paid_at"], "line_items": lines, "total_tax": usd(s["tax"]),
            "total_shipping_price_set": {"shop_money": {"amount": usd(s["delivery"]["fee"])}}})

    def _emit_refund(self, db, s, r):
        """Only product money lowers points and Founders spend; the delivery fee and tax never earned anything."""
        self._emit(db, f"local:{r['id']}", "refunds/create", {
            "id": r["id"], "order_id": s["id"], "source_name": SOURCE,
            "refund_line_items": [{"quantity": x["qty"], "subtotal": usd(x["amount"]), "line_item": {"sku": x["sku"], "gift_card": False}}
                                  for x in r["lines"]]})

    def relay(self, inbox, limit=200):
        """Move new events into the shared inbox, in order. A crash between the two databases only repeats an event id
        the inbox already has. Returns how many events were moved."""
        rows = self.s._read(lambda db: db.execute(
            "SELECT id, event_id, topic, body FROM li_events WHERE shop=? AND delivered_at IS NULL ORDER BY id LIMIT ?", (self.shop, limit)).fetchall())
        for rid, eid, topic, body in rows:
            inbox.enqueue_local(eid, topic, body)
            self.s._tx(lambda db, _r=rid: db.execute("UPDATE li_events SET delivered_at=? WHERE id=?", (self._now(), _r)))
        return len(rows)

    def events_waiting(self):
        n, oldest = self.s._read(lambda db: db.execute(
            "SELECT COUNT(*), MIN(created_at) FROM li_events WHERE shop=? AND delivered_at IS NULL", (self.shop,)).fetchone())
        return {"count": n, "oldest_s": self._now() - oldest if oldest else 0}

    # ------------------------------------------------------------------ staff side (owner panel)
    def link_sale(self, token, sid, b):
        """Add a member to a sale that has none, with the code the member shows."""
        b, rid = self._split(b)
        who = self._who(token, "local", "local.sale.link", sid)

        def tx(db):
            s = self._sale(db, sid)
            self._version(s, b.get("expected_version"), "sale")
            self._link(db, s, self._use_code(db, "member", b.get("member_code"), sid)[0], "member_code")
            s["version"] += 1
            self._store_sale(db, s)
            self.s._audit(db, who, "local.sale.link", sid, True, {"how": "member_code"})
            return self._sale_view(s, self._now())
        return self._guarded("staff:" + who[0], lambda: self._write(who, "local.sale.link", sid, rid, b, tx))

    def member_of(self, token, sid):
        """The Shopify customer id of a sale, for our own lookups; the panel itself only ever shows the last 4 digits."""
        self._who(token, "view", "local.sale.member", sid)
        return self.s._read(lambda db: self._sale(db, sid)["customer"])

    def claim_code(self, token, sid, b):
        """A code for the receipt. Shown once: the stored answer of this request never contains it."""
        b, rid = self._split(b)
        who, box = self._who(token, "local", "local.sale.claim_code", sid), {}

        def tx(db):
            s = self._sale(db, sid)
            if s["customer"] is not None:
                raise E("already_linked", "this sale already belongs to a member", 409)
            if s["shopify_order_id"] is not None or s["status"] not in LINKABLE:
                raise E("invalid_state", "this sale can't be claimed", 422)
            until = None if s["completed_at"] is None else s["completed_at"] + LINK_DAYS * 86400
            if until is not None and until <= self._now():
                raise E("too_late", f"a sale can be linked up to {LINK_DAYS} days after handover", 422)
            box["code"], end = self._new_code(db, "claim", sale=sid, until=until)
            self.s._audit(db, who, "local.sale.claim_code", sid, True, {"expires_at": end})
            return {"sale": sid, "expires_at": end}
        return dict(self._write(who, "local.sale.claim_code", sid, rid, b, tx), code=box.get("code"))

    # ------------------------------------------------------------------ customer side (called by security.MemberGateway only)
    def member_code(self, customer):
        """customer: the id from Shopify's signed app proxy request, never from a form."""
        code, end = self.s._tx(lambda db: self._new_code(db, "member", customer=str(customer)))
        return {"code": code, "expires_at": end, "valid_seconds": end - self._now()}

    def claim(self, customer, code):
        customer = str(customer)
        who = ("customer", None)

        def tx(db):
            sid = self._use_code(db, "claim", code, "claim")[1]
            s = self._sale(db, sid)
            self._link(db, s, customer, "claim_code")
            s["version"] += 1
            self._store_sale(db, s)
            self.s._audit(db, who, "local.sale.claimed", sid, True, {"how": "claim_code"})
            return {"status": "linked", "sale": sid}
        return self._guarded("customer:" + self._code_hash("who", customer)[:24], lambda: self.s._tx(tx))

    # ------------------------------------------------------------------ privacy (called by privacy.PrivacyRouter)
    def export_customer(self, customer):
        rows = self.s._read(lambda db: [json.loads(r[0]) for r in db.execute(
            "SELECT data FROM li_sales WHERE shop=? AND customer_id=? ORDER BY seq", (self.shop, str(customer)))])
        return [{"sale": s["id"], "date": s["local_date"], "status": s["status"], "items_net": usd(s["items_net"]),
                 "lines": [{"sku": ln["sku"], "qty": ln["qty"]} for ln in s["lines"]]} for s in rows]

    def redact_customer(self, customer):
        """The sale stays for the tax records, without the person. Event bodies and codes that name them go. None = everyone."""
        def tx(db):
            n = 0
            who = None if customer is None else str(customer)
            for (raw,) in db.execute("SELECT data FROM li_sales WHERE shop=? AND customer_id IS NOT NULL AND customer_id=COALESCE(?,customer_id)",
                                     (self.shop, who)).fetchall():
                s = json.loads(raw)
                s["customer"] = "redacted"
                s["version"] += 1
                self._store_sale(db, s)
                n += 1
            db.execute("DELETE FROM li_codes WHERE shop=? AND customer_id IS NOT NULL AND customer_id=COALESCE(?,customer_id)", (self.shop, who))
            for rid, body in db.execute("SELECT id, body FROM li_events WHERE shop=? AND body IS NOT NULL AND delivered_at IS NOT NULL",
                                        (self.shop,)).fetchall():
                if who is None or str((json.loads(body).get("customer") or {}).get("id")) == who:
                    db.execute("UPDATE li_events SET body=NULL WHERE id=?", (rid,))
            return n
        return self.s._tx(tx)
