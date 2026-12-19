"""Generate 2000 random Profit Lab inputs with the Python engine's answers (seeded), for the JS parity test."""
import json, random, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import profit

rnd = random.Random(87)
def m(lo, hi): return f"{rnd.randint(lo, hi) / 100:.2f}"
out = []
for _ in range(2000):
    lines = [{"sku": f"S{i}", "qty": rnd.choice([1, 1, 2, 3, 100, 0, 101]) if rnd.random() < .05 else rnd.randint(1, 5),
              "price": m(0, 12000), "unit_cost": rnd.choice([m(0, 5000), m(0, 5000), None]),
              "item_discount_pct": rnd.choice(["0", "0", "5", "12.5", "33.333"]), "free": rnd.random() < .08}
             for i in range(rnd.randint(1, 4))]
    inp = {"lines": lines, "payment_pct": rnd.choice(["2.9", "3.49", "0", "1.234"]), "payment_fixed": m(0, 50),
           "shipping_charged": rnd.choice(["0", m(0, 1500)]), "shipments": rnd.randint(0, 3),
           "shipping_cost_per_shipment": m(0, 2000), "tax_collected": m(0, 1500), "fee_on_tax": rnd.random() < .3,
           "return_pct": rnd.choice(["0", "5", "7.5"]), "restock_pct": rnd.choice(["0", "50", "100"]),
           "points_per_dollar": rnd.choice([0, 1, 2]), "point_value": rnd.choice(["0", "0.01", "0.005", "0.0125"]),
           "discount_mode": rnd.choice(["stack", "best"]), "packaging": m(0, 300), "cac": m(0, 2000),
           "chargeback_pct": rnd.choice(["0", "0.5"]), "chargeback_fee": rnd.choice(["0", "15"])}
    if rnd.random() < .4:
        inp["order_discount"] = rnd.choice([{"kind": "pct", "value": rnd.choice(["5", "10", "15", "100"])},
                                            {"kind": "fixed", "value": rnd.choice(["5", "10", "500"])}])
    if rnd.random() < .2:
        inp["discount_cap_pct"] = rnd.choice(["10", "20"])
    if rnd.random() < .3:
        inp["gift"] = {"material": m(0, 800), "labor": m(0, 300), "print": m(0, 200),
                       "failure_pct": rnd.choice(["0", "7", "33.3"]), "separate_shipping": rnd.choice(["0", "8.50"])}
    if rnd.random() < .2:
        inp["fixed_monthly"], inp["monthly_orders"] = m(0, 50000), rnd.choice([0, 7, 100])
    try:
        r = profit.calculate(inp)
        res = {"c": r["usd"].get("contribution"), "m": r["margin_pct"], "f": r["usd"]["payment_fee"], "st": r["status"]}
    except profit.ProfitError as e:
        res = {"error": e.field}
    out.append({"input": inp, "out": res})
json.dump(out, open(sys.argv[1], "w"))
print(len(out), "cases;", sum("error" in o["out"] for o in out), "rejected")
