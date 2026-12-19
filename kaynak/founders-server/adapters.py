"""
Local test adapters (V8.1, audit section 4). They stand in for Shopify, the SMS provider and the app proxy so the
whole flow can be tested on one machine. They make NO network calls and hold no real credentials.

  FakeShopify     discount codes, metafields, fulfilment notes; idempotent by key; can be told to fail
  FakeSms         phone verification start / check (fixed test code, never sends anything)
  sign_webhook    builds the X-Shopify-Hmac-Sha256 header for a local webhook test
  sign_app_proxy  builds a signed app proxy query string (logged_in_customer_id, shop, timestamp, signature)
  LocalAppProxy   the storefront endpoints (/apps/founders/...) behind the app proxy: verifies the signature and
                  takes the customer id ONLY from logged_in_customer_id, never from the request body
"""
import base64
import hashlib
import hmac
import json
from urllib.parse import urlencode

import founders as F
from outbox import PermanentError, TransientError


class FakeShopify:
    def __init__(self):
        self.codes, self.metafields, self.fulfilment, self.calls, self.keys = {}, {}, [], [], {}
        self.fail = []  # list of (action, "transient"|"permanent") consumed in order

    def send(self, action, payload, key):
        if key in self.keys:  # same idempotency key: no second effect
            return self.keys[key]
        if self.fail and self.fail[0][0] in (action, "*"):
            kind = self.fail.pop(0)[1]
            raise (TransientError if kind == "transient" else PermanentError)("simulated %s error on %s" % (kind, action))
        self.calls.append((action, key))
        if action == "discount_code_create":
            self.codes[payload["code"]] = {"active": True, "customer_id": payload["customer_id"], "usage_limit": payload.get("usage_limit")}
        elif action == "discount_code_deactivate":
            if payload["code"] in self.codes:
                self.codes[payload["code"]]["active"] = False
        elif action in ("customer_metafields_set", "shop_metafields_set"):
            self.metafields.setdefault(payload.get("customer_id", "shop"), {}).update(
                {k: v for k, v in payload.items() if k != "customer_id"})
        else:
            self.fulfilment.append((action, payload))
        self.keys[key] = {"ok": True}
        return self.keys[key]

    def lookup_code(self, code):
        return self.codes.get(code)


class FakeSms:
    TEST_CODE = "000000"

    def __init__(self):
        self.started = []

    def start(self, phone_last2):
        self.started.append(phone_last2)
        return {"status": "pending"}

    def check(self, code):
        return code == self.TEST_CODE


def sign_webhook(body, secret):
    return base64.b64encode(hmac.new(secret, body, hashlib.sha256).digest()).decode()


def sign_app_proxy(params, secret):
    message = "".join("%s=%s" % (k, params[k]) for k in sorted(params))
    return urlencode(dict(params, signature=hmac.new(secret, message.encode(), hashlib.sha256).hexdigest()))


class LocalAppProxy:
    """POST bodies are JSON; the customer is whoever Shopify says is logged in (signed query), nothing else."""

    def __init__(self, founders, rewards, sms, app_secret, support=None, milestones=None, gifts=None, collection=None):
        self.f, self.r, self.sms, self.secret = founders, rewards, sms, app_secret
        self.support, self.ms, self.gifts = support, milestones, gifts   # V8.2 (optional services)
        self.col = collection                                            # V8.3 Ritual Collection

    def handle(self, path, query_string, body=None, ip=None):
        ok, params = F.verify_app_proxy(query_string, self.secret)
        if not ok:
            self.f.security_event("app_proxy_bad_signature", "warning", detail={"path": path})
            return 401, {"error": "unauthorized"}
        cid = (params.get("logged_in_customer_id") or [""])[0]
        if not cid:
            return 401, {"error": "login_required"}
        try:
            data = json.loads(body or "{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):   # V8.3 review: malformed bodies were a 500, now a clean 400
            return 400, {"error": "bad_request"}
        try:
            if path == "/apps/founders/activate/start":
                out = self.f.activation_start(cid, data.get("number"), data.get("phone"), ip=ip)
                self.sms.start(out["phone_last2"])
            elif path == "/apps/founders/activate/confirm":
                out = self.f.activation_confirm(cid, data.get("number"), data.get("phone"), self.sms.check(data.get("code")), ip=ip)
            elif path == "/apps/founders/rewards":
                out = self.r.available(cid)
            elif path == "/apps/founders/rewards/claim":
                out = self.r.claim(cid, int(data.get("campaign_id", 0)))
            # ---- V8.2: support center, member panel, milestone consent, cart gift offers
            elif path == "/apps/founders/support" and self.support:
                order_id = str(data.get("order") or "").lstrip("#") or None
                out = self.support.open_ticket(cid, data.get("kind"), data.get("message"), order_id=order_id,
                                               human=bool(data.get("human")), attachment_ref=(data.get("photo_link") or None))
            elif path == "/apps/founders/support/ticket" and self.support:
                out = self.support.ticket(cid, (params.get("number") or [""])[0].upper())
            elif path == "/apps/founders/panel" and self.ms:
                out = {"milestones": self.ms.progress(cid), "rewards": self.r.available(cid),
                       "tickets": self.support.my_tickets(cid) if self.support else []}
            elif path == "/apps/founders/milestones/accept" and self.ms:
                out = {"status": self.ms.accept(cid, int(data.get("award_id", 0)), kind=data.get("kind", "milestone"))}
            elif path == "/apps/founders/gifts/offers" and self.gifts:
                out = {"offers": self.gifts.offers(cid, float((params.get("cart_total") or ["0"])[0]))}
            # ---- V8.3: Ritual Collection (member's own pieces only; drafts never shown)
            elif path == "/apps/founders/collection" and self.col:
                out = self.col.view(cid)
            elif path == "/apps/founders/collection/accept" and self.col:
                out = self.col.accept(cid, str(data.get("code") or ""))
            elif path == "/apps/founders/collection/decline" and self.col:
                out = {"declined": self.col.decline(cid, str(data.get("code") or ""))}
            elif path == "/apps/founders/collection/layout" and self.col:
                out = self.col.save_layout(cid, data.get("layout"))
            else:
                return 404, {"error": "not_found"}
        except F.Rejected as e:
            return 400, {"error": e.code, "message": str(e)}
        return 200, out
