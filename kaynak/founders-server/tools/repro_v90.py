"""Optik V9.0 audit findings F01-F08 replayed with one synthetic scenario on any server folder.

  python3 tools/repro_v90.py <server folder>        exit 0 = no finding reproduces, 1 = at least one does

The same steps run on V8.9 and on V9.0. The only difference is that V9.0 insists on a request_id, so it is sent when the
code asks for one. Every line prints the numbers that were observed, not only pass or fail."""
import inspect
import json
import os
import sys
import tempfile

SRV = os.path.abspath(sys.argv[1])
sys.path.insert(0, SRV)
import localinv as L  # noqa: E402
import opsadmin as O  # noqa: E402

NEW = "request_id" in inspect.signature(L.LocalInventory.update_item).parameters
T0 = 1797696000  # 2026-12-19 08:00 Los Angeles
DAY = 86400
rows = []


def show(fid, what, seen, bad):
    rows.append(bad)
    print(f"{fid}  {'REPRODUCED' if bad else 'not reproduced'}  {what}: {seen}")


class World:
    def __init__(self):
        self.t, self.n = [T0], 0
        self.s = O.OpsStore(os.path.join(tempfile.mkdtemp(), "ops.db"), "ardora-dev.myshopify.com", clock=lambda: self.t[0])
        self.owner = self.s.bootstrap_owner()
        self.s.seed_catalog(self.owner)
        self.li = L.LocalInventory(self.s)
        self.li.seed_demo(self.owner)

    def body(self, b, rid=None):
        self.n += 1
        return dict(b, request_id=rid or f"repro-{self.n:05d}") if NEW else b

    def ver(self, sku="L-A5857"):
        return next(i for i in self.li.items(self.owner) if i["sku"] == sku)["version"]

    def receive(self, qty, cost):
        return self.li.adjust(self.owner, "L-A5857", self.body({"kind": "receive", "qty": qty, "unit_cost": cost, "expected_version": self.ver()}))

    def sale(self, rid=None, **kw):
        b = {"lines": [{"sku": "L-A5857", "qty": 1}], "delivery": {"method": "pickup"}, "payment": "cash", "complete": True}
        return self.li.create_sale(self.owner, self.body(dict(b, **kw), rid))

    def refund(self, s, **kw):
        return self.li.sale_action(self.owner, s["id"], "refund", self.body(dict({"expected_version": s["version"], "restock": True,
                                                                               "reason": "unopened box"}, **kw)))

    def value(self, day):
        return next(x for x in self.li.report(self.owner, "day", day)["stock_end"]["items"] if x["sku"] == "L-A5857")["value_cost"]


# F01: 9 x 18.10 on Dec 19; next day 9 more at 30.00; the Dec 19 report must stay 162.90
w = World()
a = w.value("2026-12-19")
w.t[0] += DAY
w.receive(9, "30.00")
b = w.value("2026-12-19")
show("F01", "Dec 19 stock value before / after the next day's purchase", f"${a} / ${b}", a != b)

# F02: sell 1 at cost 18.10, buy 8 at 30.00, refund and restock
w = World()
s = w.sale()
w.receive(8, "30.00")
before = L.money(w.value("2026-12-19"), "v")
w.refund(s)
added = L.money(w.value("2026-12-19"), "v") - before
rev = w.li.report(w.owner, "day", "2026-12-19")["refunds"]["cogs_reversed"]
show("F02", "stock value added by the return / product cost reversed in profit", f"${L.fmt(added)} / ${rev}", L.fmt(added) != rev)

# F03: the same request sent twice without a reference
w = World()
ids = [w.sale(rid="repro-same-request")["id"] for _ in range(2)]
left = next(i for i in w.li.items(w.owner) if i["sku"] == "L-A5857")["on_hand"]
show("F03", "one request sent twice -> sales, units left of 9", f"{ids}, {left}", left != 8)
if NEW:
    try:
        w.li.create_sale(w.owner, {"lines": [{"sku": "L-A5857", "qty": 1}], "delivery": {"method": "pickup"}, "payment": "cash", "complete": True})
        show("F03", "a sale without any request id", "accepted", True)
    except O.OpsError as e:
        show("F03", "a sale without any request id", "refused: " + e.code, False)

# F04: is there a backup that brings local sales and stock back on an empty machine?
if os.path.exists(os.path.join(SRV, "backup.py")):
    import backup as B
    d = tempfile.mkdtemp()
    key = os.urandom(32)
    out = B.create({"owner": w.s.path}, d, key, clock=w.s.clock)
    B.restore(out["path"], os.path.join(d, "new"), key)
    w2 = O.OpsStore(os.path.join(d, "new", "owner.db"), "ardora-dev.myshopify.com", clock=w.s.clock)
    li2 = L.LocalInventory(w2)
    same = li2.sales(w.owner) == w.li.sales(w.owner) and li2.items(w.owner) == w.li.items(w.owner) and \
        li2.movements(w.owner) == w.li.movements(w.owner)
    show("F04", "encrypted backup restored to an empty folder, sales + stock + movements identical", same, not same)
else:
    keys = sorted(w.s.snapshot(w.owner))
    show("F04", "no restorable backup; snapshot holds only", keys, True)

# F05: 2.50 sales tax on a completed sale
w = World()
w.sale(tax="2.50")
rep = w.li.report(w.owner, "day", "2026-12-19")
show("F05", "tax in the day report", rep.get("tax", "no tax field"), rep.get("tax", {}).get("collected") != "2.50")

# F06: two customers, 9 units each, 9 on hand
w = World()
took = []
for _ in range(2):
    try:
        took.append(w.sale(complete=False, reserve=True, lines=[{"sku": "L-A5857", "qty": 9}])["status"])
    except O.OpsError as e:
        took.append("refused: " + e.code)
show("F06", "two promises of 9 units with 9 on hand", took, not took[1].startswith("refused"))

# F07: refund reason kept, breakdowns net of discount and refund
w = World()
s = w.sale(discount="6.00")
w.refund(s, reason="seal broken on arrival")
seen = json.dumps([w.li.sales(w.owner), w.s.audit_log(w.owner)])
rep = w.li.report(w.owner, "day", "2026-12-19")
show("F07", "refund reason stored", "seal broken" in seen, "seal broken" not in seen)
net = rep["by_sku"][0].get("net_revenue", rep["by_sku"][0]["revenue"])
show("F07", "by-product revenue after a full refund / total net revenue", f"${net} / ${rep['net_revenue']}", net != rep["net_revenue"])

# F08: owner credential one year later
w = World()
w.t[0] += 365 * DAY
try:
    w.s.whoami(w.owner)
    show("F08", "owner token after 365 days", "still valid", True)
except O.OpsError as e:
    show("F08", "owner token after 365 days", "refused: " + e.code, False)

print(f"\n{sum(rows)} of {len(rows)} checks reproduce a finding in {os.path.basename(SRV)}")
sys.exit(1 if any(rows) else 0)
