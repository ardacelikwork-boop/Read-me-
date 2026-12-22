"""Local Inventory parity runner (V8.9, extended in V9.0).

Runs operation scenarios through localinv.py (SQLite) and prints scenarios + results as JSON. tests_js/localinv.test.js
runs the same scenarios through web/localinv.js and must get identical results.

  python3 tools/local_parity.py [fixtures/local_vectors.json] [--random N] [--seed S]
"""
import argparse
import json
import os
import random
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import localinv as L  # noqa: E402
import opsadmin as O  # noqa: E402

T0 = 1797696000  # 2026-12-19 16:00 UTC = 08:00 Los Angeles


def run(ops):
    clock = [T0]
    with tempfile.TemporaryDirectory() as d:
        s = O.OpsStore(os.path.join(d, "p.db"), "ardora-dev.myshopify.com", clock=lambda: clock[0])
        tok = {"owner": s.bootstrap_owner()}
        s.seed_catalog(tok["owner"])
        tok["operator"] = s.add_staff(tok["owner"], "operator-demo", "operator")
        tok["viewer"] = s.add_staff(tok["owner"], "viewer-demo", "viewer")
        li = L.LocalInventory(s)
        out = []
        for n, op in enumerate(ops):
            clock[0] = op["at"]
            t = tok[op.get("as", "owner")]
            a = resolve(li, tok["owner"], op.get("args", {}), op)
            a.setdefault("request_id", "parity-%06d" % n)      # a scenario can set its own id to test repeats
            if isinstance(a.get("body"), dict):
                a["body"].setdefault("request_id", a["request_id"])
            try:
                r = call(li, t, op["op"], a)
                out.append({"ok": r})
            except O.OpsError as e:
                out.append({"error": e.code})
        return out


def current_version(li, token, op):
    if op["op"] == "sale_action":
        for sv in li.sales(token, None, 1000):
            if sv["id"] == op["args"].get("id"):
                return sv["version"]
        return 1
    for it in li.items(token):
        if it["sku"] == op["args"].get("sku"):
            return it["version"]
    return 1


def resolve(li, owner, args, op):
    a = json.loads(json.dumps(args))
    for k in ("expected_version",):
        if a.get(k) == "@current":
            a[k] = current_version(li, owner, op)
        if isinstance(a.get("body"), dict) and a["body"].get(k) == "@current":
            a["body"][k] = current_version(li, owner, op)
    return a


def call(li, t, name, a):
    if name == "create_item":
        return li.create_item(t, a["body"])
    if name == "update_item":
        return li.update_item(t, a["sku"], a.get("changes"), a.get("expected_version"), a.get("request_id"))
    if name == "adjust":
        return li.adjust(t, a["sku"], a["body"])
    if name == "create_sale":
        return li.create_sale(t, a["body"])
    if name == "sale_action":
        return li.sale_action(t, a["id"], a["act"], a["body"])
    if name == "quote":
        return li.quote(t, a["body"])
    if name == "report":
        return li.report(t, a["period"], a["date"])
    if name == "summary":
        return li.summary(t)
    if name == "check":
        return li.check(t)
    if name == "items":
        return li.items(t)
    if name == "movements":
        return li.movements(t, a.get("sku"), a.get("limit", 200))
    if name == "sales":
        return li.sales(t, a.get("status"), a.get("limit", 100))
    if name == "lots":
        return li.lots(t)
    if name == "trace":
        return li.trace(t, a["sku"], a["lot"])
    if name == "recall":
        return li.recall(t, a["sku"], a["body"])
    if name == "set_budget":
        return li.set_budget(t, a["body"])
    raise ValueError(name)


def random_ops(rng, n):
    at = T0
    skus = ["L-A5857", "L-A5861", "L-S0024", "L-X1", "L-GIFT-01"]
    ops = []
    for sku, ref, name, cost, price, q in L.DEMO_ITEMS:
        ops.append({"at": at, "op": "create_item", "args": {"body": {"sku": sku, "ref_sku": ref, "name": name, "unit_cost": cost,
                    "price": price, "low_stock": 3, "initial_qty": q, "batch": "B1"}}})
    roles = ["owner"] * 5 + ["operator"] * 4 + ["viewer"]
    for i in range(n):
        at += rng.choice([0, 60, 3600, 6 * 3600, 20 * 3600, 30 * 3600])
        role = rng.choice(roles)
        k = rng.random()
        money = lambda lo, hi: f"{rng.randint(lo, hi)}.{rng.randint(0, 99):02d}"  # noqa: E731
        if k < 0.08:
            sku = rng.choice(skus + ["A5857", "S0102", "l-bad", "L-"])
            ops.append({"at": at, "as": role, "op": "create_item", "args": {"body": {"sku": sku, "name": "Item " + str(i),
                        "unit_cost": money(5, 30), "price": rng.choice([money(20, 60), "0", "abc"]), "initial_qty": rng.choice([0, 3, 12, "5"]),
                        "low_stock": rng.choice([None, 2, 4])}}})
        elif k < 0.30:
            kind = rng.choice(["receive", "receive", "decrease", "correct", "bogus"])
            body = {"kind": kind, "expected_version": rng.choice(["@current"] * 5 + [99])}
            if kind == "receive":
                body.update({"qty": rng.randint(1, 15), "unit_cost": rng.choice([None, money(10, 25)]), "batch": rng.choice(["", "B2", "b3", "B4"]),
                             "expiry": rng.choice([None, None, "2027-01", "2026-12-25", "2028-02", "2026-11", "2027-02-29"])})
            elif kind == "decrease":
                body.update({"qty": rng.randint(1, 6), "reason": rng.choice(["damaged", "tester", "gift", "nope", "expired", "recalled"]), "batch": rng.choice([None, None, "B2", "B9"]), "note": rng.choice(["", "call 714-555-0101"])})
            elif kind == "correct":
                body.update({"counted": rng.randint(0, 20), "batch": rng.choice([None, None, "B2"]), "reason": rng.choice(["monthly count", ""])})
            ops.append({"at": at, "as": role, "op": "adjust", "args": {"sku": rng.choice(skus + ["A5857"]), "body": body}})
        elif k < 0.36:
            ch = rng.choice([{"price": money(20, 50)}, {"low_stock": rng.randint(0, 6)}, {"unit_cost": money(10, 20)}, {"active": rng.random() < 0.8}, {"name": "Renamed"}, {"color": "x"}])
            ops.append({"at": at, "as": role, "op": "update_item", "args": {"sku": rng.choice(skus), "changes": ch, "expected_version": "@current"}})
        elif k < 0.70:
            pool = skus[:3] + (["L-X1", "A5861"] if rng.random() < 0.15 else [])
            lines = [{"sku": s2, "qty": rng.randint(1, 3)} for s2 in rng.sample(pool, rng.randint(1, 3))]
            if rng.random() < 0.2:
                lines[0]["unit_price"] = money(20, 40)
            m = rng.choice(["pickup", "pickup", "hand", "hand", "uber", "uber"] + (["drone"] if rng.random() < 0.1 else []))
            dl = {"method": m}
            if m == "hand":
                dl.update(rng.choice([{"miles": rng.choice(["8", "12.5", "13", "6.4"])}, {"cost": money(3, 9)}] * 4 + [{}, {"miles": "3.25"}]))
            if m == "uber":
                dl.update(rng.choice([{"cost": money(10, 18)}] * 6 + [{}]))
            if rng.random() < 0.3:
                dl["fee"] = money(3, 8)
            body = {"lines": lines, "delivery": dl, "payment": rng.choice(["cash", "card", "link", "card"] * 3 + ["iou"]),
                    "discount": rng.choice([None, "0", money(1, 10), None, money(1, 5)] * 2 + ["999"]), "tax": rng.choice([None, money(2, 9)]),
                    "packaging": rng.choice([None, "0", "2.00"]), "complete": rng.random() < 0.55, "reserve": rng.random() < 0.5, "hold_hours": rng.choice([None, 1, 24, 168, 169]),
                    "payment_ref": rng.choice([None, "pay-77", "bad ref"] if rng.random() < 0.1 else [None, "pay-77"]),
                    "ref": rng.choice([None, None, "IG-%d" % rng.randint(1, 5)]), "note": rng.choice([None, "met at cafe", "ana@example.com"])}
            ops.append({"at": at, "as": role, "op": rng.choice(["create_sale"] * 5 + ["quote"]), "args": {"body": body}})
        elif k < 0.85:
            act = rng.choice(["complete", "cancel", "reserve", "pay", "refund", "refund", "refund"])
            body = {"expected_version": rng.choice(["@current"] * 6 + [7])}
            if act == "refund":
                body.update({"restock": rng.choice([True, False, "yes"]), "reason": rng.choice(["unopened", "reaction", ""])})
                if rng.random() < 0.6:
                    body["lines"] = [{"sku": s3, "qty": rng.randint(1, 2), **({"restock": rng.random() < 0.5} if rng.random() < 0.4 else {}),
                                      **({"lot": rng.choice(["B1", "B2", "B9"])} if rng.random() < 0.2 else {})}
                                     for s3 in rng.sample(skus[:3], rng.randint(1, 2))]
                if rng.random() < 0.3:
                    body["refund_delivery_fee"] = rng.random() < 0.6
                if rng.random() < 0.2:
                    body.update({"payment_fee_returned": money(0, 1), "delivery_cost_returned": rng.choice(["0", money(0, 9)])})
            elif act == "reserve":
                body["hold_hours"] = rng.choice([None, 2, 72, 0, 500])
            elif act == "pay":
                body["payment_ref"] = rng.choice([None, "POS-9"])
            elif act == "complete" and rng.random() < 0.3:
                body["delivery"] = rng.choice([{"method": "uber", "cost": money(8, 20)}, {"method": "hand", "miles": "4.5"}, {"method": "pickup"}, {}])
            elif act == "cancel":
                body["reason"] = rng.choice(["changed mind", ""])
            ops.append({"at": at, "as": role, "op": "sale_action", "args": {"id": "LS-%06d" % rng.randint(1, max(2, i // 3)), "act": act, "body": body}})
        elif k < 0.875:      # V9.1 lots
            sku, lot = rng.choice(skus[:3]), rng.choice(["B1", "B2", "b3", "", "B9"])
            ops.append(rng.choice([
                {"at": at, "as": role, "op": "recall", "args": {"sku": sku, "body": {"lot": lot, "on": rng.choice([True, True, False, None]), "reason": rng.choice(["supplier notice", ""])}}},
                {"at": at, "as": role, "op": "trace", "args": {"sku": sku, "lot": lot}},
                {"at": at, "as": role, "op": "set_budget", "args": {"body": {"limit": rng.choice(["500", "750.50", "-1"])}}}]))
        elif k < 0.90:       # the same request sent again (double click, lost connection), sometimes with other content
            writes = [(n, o) for n, o in enumerate(ops) if o["op"] in ("create_item", "adjust", "create_sale", "sale_action")]
            n, o = rng.choice(writes)
            again = json.loads(json.dumps(o))
            again["at"] = at
            again["args"]["request_id"] = o["args"].get("request_id", "parity-%06d" % n)
            if rng.random() < 0.2:
                again["args"]["body"]["batch"] = "other"
            ops.append(again)
        else:
            day = L.local_date(at if rng.random() < 0.6 else at - 86400 * rng.randint(1, 20))   # today or an older period
            ops.append({"at": at, "as": role, "op": rng.choice(["report", "report", "summary", "check", "movements", "sales", "items", "lots"]),
                        "args": {"period": rng.choice(["day", "month"]), "date": None, "sku": rng.choice([None, "L-A5857"]), "limit": 50,
                                 "status": rng.choice([None, "completed", "open", "reserved"]), "_day": day}})
            a = ops[-1]["args"]
            a["date"] = day if a["period"] == "day" else day[:7]
    return ops


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("fixture", nargs="?")
    ap.add_argument("--random", type=int, default=0)
    ap.add_argument("--seed", type=int, default=89)
    ap.add_argument("--len", type=int, default=60)
    a = ap.parse_args(argv)
    scen = []
    if a.fixture:
        with open(a.fixture, encoding="utf-8") as f:
            for sc in json.load(f)["scenarios"]:
                scen.append({"name": sc["name"], "ops": sc["ops"]})
    rng = random.Random(a.seed)
    for i in range(a.random):
        scen.append({"name": f"random-{a.seed}-{i}", "ops": random_ops(rng, a.len)})
    for sc in scen:
        sc["results"] = run(sc["ops"])
    json.dump({"t0": T0, "scenarios": scen}, sys.stdout, sort_keys=True)


if __name__ == "__main__":
    main()
