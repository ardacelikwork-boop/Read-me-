"""V9.1 simulation: where every order would go, and what a day of mixed orders does to stock, points and Founders numbers.
No network outside this machine, nothing is sent to Selfnamed (it has no test mode, every real order is charged).

  python3 tools/routing_sim.py [--out result.json]          exit 0 = every expectation met

Orders are Shopify-shaped, signed with a made-up secret and sent over HTTP to our own edge server, as Shopify would send them.
Not proven here: what Shopify and Selfnamed really do with an order (needs a development store, see raporlar/v9.1)."""
import argparse
import http.client
import json
import os
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import catalog as CAT  # noqa: E402
import checkout_sim as CS  # noqa: E402
import edge_server as ES  # noqa: E402
import inbox as I  # noqa: E402
import opsadmin as O  # noqa: E402
import service as SV  # noqa: E402

SHOP, SECRET, T0 = "ardora-dev.myshopify.com", b"development-only-shopify-secret-000", 1797696000
CFG = {"provisional_days": 30, "cards_require_final": False, "card_with_first_order": True, "card_model": "stock"}
order, li, rows = CS.order, CS.li, []


def step(name, want, got):
    rows.append({"scenario": name, "expected": want, "seen": got, "passed": want == got})
    print(f"{'PASS' if want == got else 'FAIL'}  {name}: {json.dumps(got, ensure_ascii=False)}" + ("" if want == got else f"  expected {json.dumps(want)}"), flush=True)


def routes():
    r = CAT.SelfnamedTestAdapter().route
    one = [{"sku": "A5857", "quantity": 1}]
    for name, o, want, sent in [
        ("online order, Selfnamed product", order(1, 1, [li("A5857", 100.0)]), "supplier", one),
        ("online order with an Ardora card: only the product goes to the supplier", order(2, 1, [li("A5857", 100.0), li("ARD-CARD", 0.0)]), "supplier", one),
        ("Ardora items only", order(3, 1, [li("ARD-CARD", 0.0)]), "own", []),
        ("local sale from the panel", order("LS-000001", 1, [li("L-A5857", 36.0)]), "local", []),
        ("local sale typed with a Selfnamed SKU", order("LS-000002", 1, [li("A5857", 36.0)]), "local", []),
        ("local SKU sold in Shopify", order(4, 1, [li("L-A5857", 36.0)]), "local", []),
        ("local and supplier products in one order", order(5, 1, [li("A5857", 26.0), li("L-A5857", 36.0)]), "hold", []),
        ("unknown SKU", order(6, 1, [li("NEW-SKU", 26.0)]), "hold", []),
        ("SKU missing", order(7, 1, [li("", 26.0)]), "hold", []),
        ("payment pending", order(8, 1, [li("A5857", 26.0)], status="pending"), "none", []),
        ("cancelled before routing", order(9, 1, [li("A5857", 26.0)], cancelled_at="2026-12-19T12:00:00Z"), "none", []),
        ("fully refunded", order(10, 1, [li("A5857", 26.0)], status="refunded"), "none", []),
        ("Shopify test order", order(11, 1, [li("A5857", 26.0)], test=True), "none", [])]:
        got = r(o)
        step("route: " + name, [want, sent, False], [got["route"], got["supplier_lines"], got["sent"]])
    a = CAT.SelfnamedTestAdapter()
    try:
        a.create_order(order(1, 1, [li("A5857", 100.0)]))
        step("a real supplier order is refused by the code", "refused", "accepted")
    except CAT.Refused:
        step("a real supplier order is refused by the code", "refused", "refused")


class Day:
    def __init__(self, folder):
        self.now, self.n, self.lock = T0, 0, threading.Lock()
        self.sv = sv = SV.Services(folder, env={}, clock=lambda: self.now, founders_config=CFG)
        b = sv.founders.card_batch_generate("staff:owner")
        sv.founders.print_export(b["batch_id"], "staff:owner", owner_approved=True)       # simulation only, numbers thrown away
        sv.founders.print_confirm(b["batch_id"], "staff:owner")
        self.owner = sv.store.bootstrap_owner()
        sv.store.seed_catalog(self.owner)
        sv.local.seed_demo(self.owner)
        self.httpd = ES.serve(sv, port=0)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def hook(self, topic, data, wid, secret=SECRET):
        body = json.dumps(data).encode()
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=20)
        c.request("POST", "/webhooks/shopify", body, {"X-Shopify-Topic": topic, "X-Shopify-Webhook-Id": wid, "X-Shopify-Shop-Domain": SHOP,
                                                      "X-Shopify-Hmac-Sha256": I.sign(body, secret)})
        r = c.getresponse()
        out = [r.status, json.loads(r.read()).get("status")]
        c.close()
        return out

    def paid(self, oid, cid, price=100.0, wid=None, **kw):
        return self.hook("orders/paid", order(oid, cid, [li("A5857", price)], _paid_at=self.now, **kw), wid or f"paid-{oid}")

    def sell(self, cid=None, qty=1, sku="L-A5857"):
        with self.lock:
            self.n += 1
            n = self.n
        body = {"lines": [{"sku": sku, "qty": qty}], "delivery": {"method": "pickup"}, "payment": "cash", "complete": True, "request_id": f"sim-sale-{n:05d}"}
        if cid:
            body["member_code"] = self.sv.local.member_code(cid)["code"]
        try:
            return self.sv.local.create_sale(self.owner, body)
        except O.OpsError as e:
            return e.code

    def points(self, cid):
        b = self.sv.club.balances(cid)
        return b["pending"] + b["available"]

    def number(self, cid):
        m = self.sv.member_view(cid)["founders"]
        return bool(m) and m["status"] in ("active", "provisional")

    def stock(self, sku="L-A5857"):
        return next(i["on_hand"] for i in self.sv.local.items(self.owner) if i["sku"] == sku)

    def ledger(self):
        c = self.sv.local.check(self.owner)
        return c["ledger_ok"] and c["lots_ok"]


def day(folder):
    d = Day(folder)
    tick, shelf = d.sv.tick, d.stock()
    step("payment failed: no orders/paid arrives, nothing is booked", [0, False], [d.points(50), d.number(50)])
    d.paid(90, 49)
    tick()
    step("100 net but phone not verified yet: points, number waits", [100, False, True], [d.points(49), d.number(49), d.sv.member_view(49)["founders_waiting_for_phone"]])
    for cid in (51, 53, 54):
        d.sv.founders.phone_verified(str(cid), f"+141555507{cid}")
    step("paid online order accepted", [200, "queued"], d.paid(100, 51))
    tick()
    step("online order: points and Founders number, local shelf untouched", [100, True, shelf], [d.points(51), d.number(51), d.stock()])
    step("Shopify sends the same webhook again", [200, "duplicate"], d.paid(100, 51))
    d.paid(100, 51, wid="paid-100-again")
    tick()
    step("same order under a new webhook id counts once", 100, d.points(51))
    step("forged webhook", 401, d.hook("orders/paid", order(101, 52, [li("A5857", 100.0)]), "forged", b"y" * 32)[0])
    d.paid(110, 53)
    tick()
    d.hook("orders/cancelled", order(110, 53, [li("A5857", 100.0)], status="refunded", cancelled_at="2026-12-19T13:00:00Z"), "cancel-110")
    tick()
    step("online order cancelled: points and number taken back", [0, False], [d.points(53), d.number(53)])
    s = d.sell(54, 3)
    tick()
    step("local sale of 3 (108.00): same rights, shelf -3", [108, True, shelf - 3], [d.points(54), d.number(54), d.stock()])
    s = d.sv.local.sale_action(d.owner, s["id"], "refund", {"expected_version": s["version"], "request_id": "sim-refund-01", "restock": True,
                                                           "reason": "unopened", "lines": [{"sku": "L-A5857", "qty": 1}]})
    tick()
    step("local refund of 1: points -36, below 100 so no number, shelf +1", [72, False, shelf - 2], [d.points(54), d.number(54), d.stock()])
    d.sell(51, 3)
    tick()
    step("online member buys locally too: points add up, still one number", [208, True], [d.points(51), d.number(51)])

    with ThreadPoolExecutor(12) as p:
        got = list(p.map(lambda i: d.paid(1000 + i % 40, 2000 + i % 40, 50.0), range(120)))
    tick()
    step("120 webhooks at once for 40 orders: all answered 200, 40 queued", [120, 40], [sum(g[0] == 200 for g in got), sum(g[1] == "queued" for g in got)])
    step("each of the 40 customers has 50 points", [50] * 40, [d.points(2000 + i) for i in range(40)])
    left = d.stock()
    with ThreadPoolExecutor(12) as p:
        got = list(p.map(lambda i: d.sell(), range(left + 12)))
    step("more local buyers than units, at the same time: only the units there are get sold", [left, 12, 0],
         [sum(isinstance(g, dict) for g in got), sum(g == "insufficient_stock" for g in got), d.stock()])
    step("sold out locally: an online order still goes through", [200, "queued"], d.paid(3000, 60))
    tick()
    step("stock, lots and ledger agree", True, d.ledger())
    step("Founders and club books agree", {"founders_only": [], "club_only": []}, d.sv.router.reconcile())
    ids = [json.loads(b)["id"] for (b,) in d.sv.store._tx(lambda db: [tuple(r) for r in db.execute("SELECT body FROM li_events WHERE body IS NOT NULL")])]
    route = CAT.SelfnamedTestAdapter().route
    step("no local sale would reach Selfnamed", 0, sum(route({"id": i, "financial_status": "paid", "line_items": [li("A5857", 1.0)]})["route"] == "supplier" for i in ids))
    d.httpd.shutdown()
    d.httpd.server_close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    a = ap.parse_args()
    routes()
    with tempfile.TemporaryDirectory() as t:
        day(os.path.join(t, "data"))
    bad = sum(not r["passed"] for r in rows)
    print(f"\n{len(rows)} scenarios, {bad} scenarios failed")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"note": "synthetic orders, our own server; Shopify and Selfnamed not involved", "rows": rows}, f, ensure_ascii=False, indent=1)
    sys.exit(1 if bad else 0)
