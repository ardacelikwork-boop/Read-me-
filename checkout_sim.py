"""V8.5 local checkout simulation (synthetic, no network, no real payment).

Builds Shopify-shaped webhook payloads for the main checkout outcomes, signs them with a FAKE secret, sends them through
the inbound queue (inbox.py) and lets the real handlers react: Founders 100 (seat + card from stock), Member Club
(Ritual Points, badges), Selfnamed dry-run routing (catalog.py). Shopify itself sends the order confirmation email and
captures payment; here we only check that our side reacts correctly to what Shopify would send.

Run:  python3 checkout_sim.py [out.json]
"""
import json
import os
import sys
import tempfile

import catalog as CAT
import club as C
import founders as F
import inbox as IB

SECRET = b"sim-fake-secret-not-real-00000000"
T0 = 1_797_552_000   # 2026-12-18 (fixed so the report is reproducible)
DAY = 86400
CFG = {"min_subtotal": 100.0, "provisional_days": None, "cards_require_final": False, "card_with_first_order": True, "card_model": "stock"}


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def li(sku, price, qty=1, discount=0.0):
    out = {"sku": sku, "price": "%.2f" % price, "quantity": qty, "gift_card": False}
    if discount:
        out["discount_allocations"] = [{"amount": "%.2f" % discount}]
    return out


def order(oid, cid, lines, status="paid", tax=8.25, shipping=6.0, **kw):
    o = {"id": oid, "customer": {"id": cid} if cid else None, "line_items": lines, "financial_status": status,
         "total_tax": "%.2f" % tax, "total_shipping_price_set": {"shop_money": {"amount": "%.2f" % shipping}}}
    o.update(kw)
    return o


class Sim:
    def __init__(self, folder=None):
        self.dir = folder or tempfile.mkdtemp()
        self.clock = Clock(T0)
        self.f = F.Founders(os.path.join(self.dir, "founders.db"), clock=self.clock, config=CFG)
        b = self.f.card_batch_generate("staff:owner")
        self.f.print_export(b["batch_id"], "staff:owner", owner_approved=True)   # sim only: numbers discarded
        self.f.print_confirm(b["batch_id"], "staff:owner")
        self.club = C.Club(os.path.join(self.dir, "club.db"), clock=self.clock)
        self.q = IB.Inbox(os.path.join(self.dir, "inbox.db"), SECRET, clock=self.clock)
        self.sn = CAT.SelfnamedTestAdapter()
        self.routed = []
        self.handlers = {
            "orders/paid": [self.f.order_paid, self.club.order_paid, self._route],
            "orders/cancelled": [self.f.order_cancelled, self.club.order_cancelled],
            "refunds/create": [self.f.refund_created, self.club.refund_created],
        }
        self.n = 0

    def _route(self, data, wid):
        if data.get("financial_status") == "paid":
            self.routed.append(self.sn.dry_run_order(data))

    def send(self, topic, data, wid=None):
        self.n += 1
        body = json.dumps(data).encode()
        return self.q.receive(body, {"X-Shopify-Topic": topic, "X-Shopify-Webhook-Id": wid or "sim-%d" % self.n,
                                     "X-Shopify-Hmac-Sha256": IB.sign(body, SECRET)})

    def run(self):
        r = {"environment": "local simulation, synthetic customers, fake secret, no Shopify / Selfnamed / payment calls"}
        f, club = self.f, self.club
        # 1. success: two products, product discount, tax + shipping (not counted), Founders-eligible ($100.00 net)
        f.phone_verified(501, "+14155550501")
        o1 = order(9001, 501, [li("A5857", 26.0, 2), li("S0143", 73.0, 1, discount=25.0)])
        self.send("orders/paid", o1)
        # 2. payment failed / voided: Shopify marks it voided, nothing earns
        self.send("orders/paid", order(9002, 502, [li("A5848", 24.0, 5)], status="voided"))
        # 3. below the $100 Founders threshold after discount, still earns points
        f.phone_verified(503, "+14155550503")
        self.send("orders/paid", order(9003, 503, [li("A5861", 22.0, 5, discount=12.0)]))
        # 4. duplicate delivery of order 1 + out-of-order refund for order 5 before it is paid
        self.send("orders/paid", o1, wid="sim-1")
        self.send("refunds/create", {"id": 77, "order_id": 9005, "refund_line_items": [{"subtotal": 24.0, "line_item": {}}]})
        f.phone_verified(505, "+14155550505")
        self.send("orders/paid", order(9005, 505, [li("A5848", 24.0, 5)]))
        # 5. cancelled order (first qualifying order -> seat released, points reversed)
        f.phone_verified(506, "+14155550506")
        self.send("orders/paid", order(9006, 506, [li("S0012", 41.0, 3)]))
        self.send("orders/cancelled", order(9006, 506, [li("S0012", 41.0, 3)], status="voided", cancelled_at="2026-12-18T12:00:00Z"))
        # 6. guest checkout and a Shopify test order
        self.send("orders/paid", order(9007, None, [li("A5817", 21.0, 6)]))
        self.send("orders/paid", order(9008, 508, [li("A5817", 21.0, 6)], test=True))
        r["queue_after_receive"] = self.q.status()
        r["processed"] = self.q.process(self.handlers)
        r["queue_after_process"] = self.q.status()
        r["points"] = {str(c): club.balances(c) for c in (501, 502, 503, 505, 506, 508)}
        r["founders"] = f.stats()
        r["card_stock"] = {k: v for k, v in f.card_stock().items() if k != "batches"}
        r["selfnamed_dry_runs"] = self.routed
        r["selfnamed_refusals"] = self._try_blocked()
        self.clock.t += 31 * DAY
        r["after_30_days"] = {"points_501": club.balances(501), "new_badges": club.daily()}
        r["liability"] = club.liability()
        return r

    def _try_blocked(self):
        out = []
        for name in ("create_order", "set_price"):
            try:
                getattr(self.sn, name)({"sku": "A5857"})
            except CAT.Refused as e:
                out.append({name: e.code})
        return out


if __name__ == "__main__":
    rep = Sim().run()
    js = json.dumps(rep, indent=1, default=str)
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w") as fh:
            fh.write(js)
    print(js)
