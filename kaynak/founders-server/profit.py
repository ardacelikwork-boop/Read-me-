"""Profit Lab: per-order and monthly contribution model for Ardora (V8.7).

All money is handled as integer cents after strict Decimal parsing. Percentages are integer milli-percent
(2.9 % -> 2900). Every rounding goes through one helper (half away from zero), so the browser port
(profit.js) can reproduce the same numbers exactly. Shared vectors live in fixtures/profit_vectors.json.

Nothing here sets a price, a reward or a threshold. The numbers in SAMPLE_CATALOG are the previous,
unapproved scenario costs and suggested prices from the owner's plan; they are not sale prices.

Definitions (shown in the panel too):
- net product revenue = list price x qty of paid lines - discounts. Tax and shipping are not in it.
- revenue = net product revenue + shipping charged to the customer. Sales tax collected is a pass-through
  (collected and remitted), never revenue. It can be put in the payment-fee base when the processor charges
  on it (fee_on_tax).
- contribution = revenue - variable costs. contribution margin = contribution / revenue (N/A if revenue <= 0).
- target (default 30 %) is a contribution margin on revenue, not a guaranteed net profit.
- operating estimate = contribution - fixed monthly costs / monthly orders (only costs that were entered).
- max gift budget = the gift cost that would bring the margin exactly to the target, never below 0.
- Founders threshold check uses net product revenue (after discounts, tax and shipping excluded). That is a
  proposal; the final rule is the owner's decision (D04).
- Expected returns: refunded revenue x return rate, minus product cost recovered by restocking. Product cost
  itself is not deducted a second time.
"""
import re
from decimal import Decimal, InvalidOperation

MAX_QTY = 100
_NUM = re.compile(r"^-?[0-9]+(\.[0-9]+)?$")
MAX_CENTS = 1_000_000_00
CURRENCY = "USD"
COST_STATUSES = ("verified", "draft", "unknown")


class ProfitError(ValueError):
    def __init__(self, field, message):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


def div_round(n, d):
    """Integer division rounded half away from zero."""
    if d <= 0:
        raise ZeroDivisionError("d must be positive")
    sign = -1 if n < 0 else 1
    return sign * ((2 * abs(n) + d) // (2 * d))


def _dec(value, field, places):
    if isinstance(value, bool) or value is None:
        raise ProfitError(field, "missing or not a number")
    if isinstance(value, float):
        value = repr(value)
    if not _NUM.match(str(value).strip()):
        raise ProfitError(field, "not a plain decimal number")
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ProfitError(field, "not a number")
    if not d.is_finite():
        raise ProfitError(field, "not a finite number")
    if d.as_tuple().exponent < -places:
        raise ProfitError(field, f"more than {places} decimal places")
    return d


def money(value, field="amount", allow_negative=False):
    d = _dec(value, field, 2)
    if d < 0 and not allow_negative:
        raise ProfitError(field, "negative amount")
    c = int(d * 100)
    if abs(c) > MAX_CENTS:
        raise ProfitError(field, "amount too large")
    return c


def pct(value, field="percent", maximum=100):
    d = _dec(value, field, 3)
    if d < 0 or d > maximum:
        raise ProfitError(field, f"must be between 0 and {maximum}")
    return int(d * 1000)


def micro(value, field):
    """Per-unit money with up to 4 decimals (point value) -> integer 1/10000 dollars."""
    d = _dec(value, field, 4)
    if d < 0:
        raise ProfitError(field, "negative amount")
    return int(d * 10000)


def of_pct(cents, milli):
    return div_round(cents * milli, 100000)


def fmt(cents):
    if cents is None:
        return None
    sign = "-" if cents < 0 else ""
    c = abs(cents)
    return f"{sign}{c // 100}.{c % 100:02d}"


def fmt_pct(bp):
    """bp = hundredths of a percent."""
    if bp is None:
        return None
    sign = "-" if bp < 0 else ""
    b = abs(bp)
    return f"{sign}{b // 100}.{b % 100:02d}"


SAMPLE_CATALOG = [
    # sku, supplier reference name, kind, old scenario cost, suggested price (both UNAPPROVED)
    ("S0102", "Radiant Glow Facial Wash", "single", "15.70", "32"),
    ("A5848", "Peptide Anti-Aging Serum", "single", "15.80", "34"),
    ("A5857", "Vitamin C Serum", "single", "16.60", "36"),
    ("A5861", "Double Hydration Boost Gel + HA", "single", "14.10", "32"),
    ("S0024", "Peptide Ageless AM/PM Cream", "single", "14.60", "34"),
    ("A5817", "Brightening Eye Cream", "single", "13.50", "29"),
    ("A5876", "Pigment Perfecting Serum", "single", "17.40", "39"),
    ("S0143", "Anti-Age Peptide Gift Box", "set", "48.30", "89"),
    ("S0012", "Dark Spot Routine Duo", "set", "27.20", "55"),
]
# Set contents are NOT inferred from single SKUs: the Gift Box contents (eye cream or not) are unverified.
SET_CONTENTS = {"S0143": None, "S0012": None}


def sample_catalog():
    return {s: {"sku": s, "name": n, "kind": k, "unit_cost": c, "price": p, "cost_status": "draft",
                "cost_source": "previous price plan (scenario, not an invoice)", "currency": CURRENCY}
            for s, n, k, c, p in SAMPLE_CATALOG}


DEFAULTS = {
    "currency": CURRENCY,
    "shipping_charged": "0", "payment_pct": "0", "payment_fixed": "0", "fee_on_tax": False,
    "tax_collected": "0", "shipments": 1, "shipping_cost_per_shipment": "0", "inbound_share": "0",
    "packaging": "0", "duties": "0", "card_cost": "0", "points_per_dollar": 0, "point_value": "0",
    "return_pct": "0", "restock_pct": "0", "chargeback_pct": "0", "chargeback_fee": "0", "cac": "0",
    "fixed_monthly": "0", "monthly_orders": 0, "target_pct": "30", "founders_threshold": "100.00",
    "discount_mode": "stack", "discount_cap_pct": None, "order_discount": None, "gift": None,
}


def _parse_lines(lines):
    if not isinstance(lines, list) or not lines:
        raise ProfitError("lines", "at least one product line is needed")
    out = []
    for i, ln in enumerate(lines):
        f = f"lines[{i}]"
        if not isinstance(ln, dict):
            raise ProfitError(f, "not an object")
        qty = ln.get("qty")
        if isinstance(qty, bool) or not isinstance(qty, int) or not 1 <= qty <= MAX_QTY:
            raise ProfitError(f + ".qty", f"whole number 1..{MAX_QTY}")
        status = ln.get("cost_status", "draft")
        if status not in COST_STATUSES:
            raise ProfitError(f + ".cost_status", "verified, draft or unknown")
        raw_cost = ln.get("unit_cost")
        cost = None if raw_cost in (None, "") or status == "unknown" else money(raw_cost, f + ".unit_cost")
        out.append({
            "sku": str(ln.get("sku", f"line{i}")), "qty": qty, "kind": ln.get("kind", "single"),
            "price": money(ln.get("price"), f + ".price"),
            "unit_cost": cost, "cost_status": status if cost is not None else "unknown",
            "item_pct": pct(ln.get("item_discount_pct", "0"), f + ".item_discount_pct"),
            "free": bool(ln.get("free", False)),
        })
    return out


def _parse(inp):
    if not isinstance(inp, dict):
        raise ProfitError("input", "not an object")
    unknown = set(inp) - set(DEFAULTS) - {"lines"}
    if unknown:
        raise ProfitError(sorted(unknown)[0], "unknown field")
    o = dict(DEFAULTS)
    o.update(inp)
    if o["currency"] != CURRENCY:
        raise ProfitError("currency", "only USD is modelled; convert with a recorded rate first")
    p = {"lines": _parse_lines(o["lines"])}
    for k in ("shipping_charged", "payment_fixed", "tax_collected", "shipping_cost_per_shipment", "inbound_share",
              "packaging", "duties", "card_cost", "chargeback_fee", "cac", "fixed_monthly", "founders_threshold"):
        p[k] = money(o[k], k)
    for k in ("payment_pct", "return_pct", "restock_pct", "chargeback_pct"):
        p[k] = pct(o[k], k)
    p["target_pct"] = pct(o["target_pct"], "target_pct", maximum=99)
    p["fee_on_tax"] = bool(o["fee_on_tax"])
    sh = o["shipments"]
    if isinstance(sh, bool) or not isinstance(sh, int) or not 0 <= sh <= 5:
        raise ProfitError("shipments", "whole number 0..5")
    p["shipments"] = sh
    ppd = o["points_per_dollar"]
    if isinstance(ppd, bool) or not isinstance(ppd, int) or not 0 <= ppd <= 10:
        raise ProfitError("points_per_dollar", "whole number 0..10")
    p["points_per_dollar"] = ppd
    p["point_value"] = micro(o["point_value"], "point_value")
    mo = o["monthly_orders"]
    if isinstance(mo, bool) or not isinstance(mo, int) or mo < 0:
        raise ProfitError("monthly_orders", "whole number >= 0")
    if p["fixed_monthly"] > 0 and mo == 0:
        raise ProfitError("monthly_orders", "needed to spread fixed monthly costs")
    p["monthly_orders"] = mo
    if o["discount_mode"] not in ("stack", "best"):
        raise ProfitError("discount_mode", "stack or best")
    p["discount_mode"] = o["discount_mode"]
    p["discount_cap"] = None if o["discount_cap_pct"] is None else pct(o["discount_cap_pct"], "discount_cap_pct")
    od = o["order_discount"]
    if od is None:
        p["order_discount"] = None
    else:
        if not isinstance(od, dict) or od.get("kind") not in ("pct", "fixed"):
            raise ProfitError("order_discount", "kind must be pct or fixed")
        val = pct(od.get("value"), "order_discount.value") if od["kind"] == "pct" else \
            money(od.get("value"), "order_discount.value")
        p["order_discount"] = (od["kind"], val)
    g = o["gift"]
    if g is None:
        p["gift"] = None
    else:
        if not isinstance(g, dict):
            raise ProfitError("gift", "not an object")
        p["gift"] = {"material": money(g.get("material", "0"), "gift.material"),
                     "labor": money(g.get("labor", "0"), "gift.labor"),
                     "print": money(g.get("print", "0"), "gift.print"),
                     "failure": pct(g.get("failure_pct", "0"), "gift.failure_pct", maximum=90),
                     "separate_shipping": money(g.get("separate_shipping", "0"), "gift.separate_shipping")}
    return p


def calculate(inp):
    """Returns a dict of cents (ints) + formatted strings. Raises ProfitError on bad input.
    A missing cost gives status 'incomplete' and no contribution: it is never treated as 0."""
    p = _parse(inp)
    lines = p["lines"]
    gross = sum(l["price"] * l["qty"] for l in lines if not l["free"])
    promo_value = sum(l["price"] * l["qty"] for l in lines if l["free"])
    item_disc = sum(of_pct(l["price"] * l["qty"], l["item_pct"]) for l in lines if not l["free"])
    od = p["order_discount"]
    notes = []
    if p["discount_mode"] == "stack":
        base = gross - item_disc
        if od is None:
            order_disc = 0
        elif od[0] == "pct":
            order_disc = of_pct(base, od[1])
        else:
            if od[1] > base:
                raise ProfitError("order_discount.value", "fixed discount is larger than the product subtotal")
            order_disc = od[1]
        discount = item_disc + order_disc
    else:
        if od is None:
            order_disc = 0
        elif od[0] == "pct":
            order_disc = of_pct(gross, od[1])
        else:
            if od[1] > gross:
                raise ProfitError("order_discount.value", "fixed discount is larger than the product subtotal")
            order_disc = od[1]
        discount = max(item_disc, order_disc)
        if item_disc and order_disc:
            notes.append("best_discount_only")
    if p["discount_cap"] is not None:
        cap = of_pct(gross, p["discount_cap"])
        if discount > cap:
            discount = cap
            notes.append("discount_capped")
    net_product = gross - discount
    shipping_rev = p["shipping_charged"]
    revenue = net_product + shipping_rev
    fee_base = revenue + (p["tax_collected"] if p["fee_on_tax"] else 0)
    fee = of_pct(fee_base, p["payment_pct"]) + p["payment_fixed"] if fee_base > 0 else 0
    founders_ok = net_product >= p["founders_threshold"]

    missing = [l["sku"] for l in lines if l["unit_cost"] is None]
    unverified = sorted({l["sku"] for l in lines if l["cost_status"] == "draft"})
    result = {
        "currency": CURRENCY, "gross_product": gross, "discount": discount, "item_discount": item_disc,
        "order_discount": order_disc, "net_product_revenue": net_product, "shipping_revenue": shipping_rev,
        "revenue": revenue, "tax_collected_pass_through": p["tax_collected"], "promo_value_free_items": promo_value,
        "payment_fee": fee, "payment_fee_base": fee_base, "shipments": p["shipments"],
        "founders_threshold_met": founders_ok, "notes": notes, "missing_costs": missing,
        "unverified_costs": unverified, "target_pct": fmt_pct(p["target_pct"] // 10),
    }
    if missing:
        result.update(status="incomplete", contribution=None, margin_pct=None, gross_contribution=None,
                      operating_estimate=None, max_gift_budget=None, variable_costs=None)
        return _formatted(result)

    product_cost = sum(l["unit_cost"] * l["qty"] for l in lines)
    shipping_cost = p["shipments"] * p["shipping_cost_per_shipment"]
    g = p["gift"]
    if g:
        made = g["material"] + g["labor"] + g["print"]
        gift_cost = div_round(made * 100000, 100000 - g["failure"]) + g["separate_shipping"]
    else:
        gift_cost = 0
    points = (net_product // 100) * p["points_per_dollar"]
    points_reserve = div_round(points * p["point_value"], 100)
    refund_expected = of_pct(net_product, p["return_pct"])
    recovered = div_round(product_cost * p["return_pct"] * p["restock_pct"], 100000 * 100000)
    returns = refund_expected - recovered
    chargeback = of_pct(revenue + p["chargeback_fee"], p["chargeback_pct"]) if p["chargeback_pct"] else 0
    costs = {
        "product_cost": product_cost, "payment_fee": fee, "shipping_cost": shipping_cost,
        "inbound_share": p["inbound_share"], "packaging": p["packaging"], "duties": p["duties"],
        "card_cost": p["card_cost"], "gift_cost": gift_cost, "points_reserve": points_reserve,
        "expected_returns": returns, "expected_chargebacks": chargeback, "cac": p["cac"],
    }
    variable = sum(costs.values())
    contribution = revenue - variable
    fixed_alloc = div_round(p["fixed_monthly"], p["monthly_orders"]) if p["monthly_orders"] else 0
    margin_bp = div_round(contribution * 10000, revenue) if revenue > 0 else None
    target_cents = of_pct(revenue, p["target_pct"]) if revenue > 0 else None
    max_gift = max(0, contribution + gift_cost - target_cents) if revenue > 0 else 0
    if revenue <= 0:
        status = "no_revenue"
    elif contribution < 0:
        status = "loss"
    elif contribution == 0:
        status = "breakeven"
    elif contribution < target_cents:
        status = "below_target"
    else:
        status = "meets_target"
    result.update(
        status=status, variable_costs=costs, variable_total=variable, contribution=contribution,
        gross_contribution=net_product - product_cost, margin_pct=fmt_pct(margin_bp),
        fixed_allocation=fixed_alloc, operating_estimate=contribution - fixed_alloc,
        target_contribution=target_cents, max_gift_budget=max_gift, points_earned=points,
        refund_expected=refund_expected, restock_recovered=recovered,
    )
    return _formatted(result)


def _formatted(r):
    money_keys = ("gross_product", "discount", "item_discount", "order_discount", "net_product_revenue",
                  "shipping_revenue", "revenue", "tax_collected_pass_through", "promo_value_free_items",
                  "payment_fee", "payment_fee_base", "contribution", "gross_contribution", "variable_total",
                  "fixed_allocation", "operating_estimate", "target_contribution", "max_gift_budget",
                  "refund_expected", "restock_recovered")
    r["usd"] = {k: fmt(r[k]) for k in money_keys if k in r}
    if r.get("variable_costs"):
        r["usd"]["variable_costs"] = {k: fmt(v) for k, v in r["variable_costs"].items()}
    return r


# ---------------------------------------------------------------- scenarios

def order_from(skus, catalog=None, base=None, cost_factor_pct="100", cost_discount_pct="0"):
    """Build an order input from catalog SKUs. cost_factor_pct=110 -> +10 % cost scenario; cost_discount_pct
    models a supplier plan discount on product cost (e.g. a Pro plan example)."""
    cat = catalog or sample_catalog()
    factor, disc = pct(cost_factor_pct, "cost_factor_pct", maximum=1000), pct(cost_discount_pct, "cost_discount_pct")
    counts = {}
    for s in skus:
        counts[s] = counts.get(s, 0) + 1
    lines = []
    for s, q in counts.items():
        c = cat[s]
        cost = c.get("unit_cost")
        if cost not in (None, "") and c.get("cost_status") != "unknown":
            cc = money(cost, s)
            cc = of_pct(cc, factor)
            cc = cc - of_pct(cc, disc)
            cost = fmt(cc)
        lines.append({"sku": s, "qty": q, "price": c["price"], "unit_cost": cost,
                      "cost_status": c.get("cost_status", "draft"), "kind": c.get("kind", "single")})
    o = dict(base or {})
    o["lines"] = lines
    return o


def monthly(order_input, orders, founders_already=0, founders_cap=100, gift_tiers=None, monthly_gift_budget=None):
    """Monthly totals for N identical orders. gift_tiers = [{"name","min_net","cost"}] (unapproved examples).
    Returns reward consumption, founders cards used (cap 100) and worst-case gift exposure."""
    if isinstance(orders, bool) or not isinstance(orders, int) or not 1 <= orders <= 100000:
        raise ProfitError("orders", "whole number 1..100000")
    if not isinstance(founders_already, int) or not 0 <= founders_already <= founders_cap:
        raise ProfitError("founders_already", f"0..{founders_cap}")
    one = calculate(order_input)
    out = {"orders": orders, "per_order": one["usd"], "status": one["status"]}
    founders = min(orders, founders_cap - founders_already) if one["founders_threshold_met"] else 0
    out["founders_cards_used"] = founders
    out["founders_left"] = founders_cap - founders_already - founders
    if one["contribution"] is None:
        out["contribution_total"] = None
        return out
    out["revenue_total"] = fmt(one["revenue"] * orders)
    out["contribution_total"] = fmt(one["contribution"] * orders)
    out["operating_total"] = fmt(one["contribution"] * orders - (one["fixed_allocation"] * orders))
    tiers = []
    exposure = 0
    for t in gift_tiers or []:
        min_net, cost = money(t["min_net"], "gift.min_net"), money(t["cost"], "gift.cost")
        qualifies = one["net_product_revenue"] >= min_net
        n = orders if qualifies else 0
        exposure = max(exposure, cost * n)
        after = one["contribution"] - cost
        margin = div_round(after * 10000, one["revenue"]) if one["revenue"] > 0 else None
        tiers.append({"name": t["name"], "qualifies": qualifies, "gifts": n, "gift_total": fmt(cost * n),
                      "margin_after_gift_pct": fmt_pct(margin), "loss_per_order": after < 0})
    out["gift_tiers"] = tiers
    out["max_gift_exposure"] = fmt(exposure)
    if monthly_gift_budget is not None:
        budget = money(monthly_gift_budget, "monthly_gift_budget")
        out["gift_budget_ok"] = exposure <= budget
    return out


def min_basket_for_gift(gift_cost, avg_cost_ratio_pct, payment_pct="2.9", payment_fixed="0.30",
                        shipping_cost="10.15", packaging="0", target_pct="30"):
    """Smallest net product basket (whole cents) where contribution after a gift still meets the target.
    Proposal only; it never sets a threshold."""
    g, ship, pack, fixed = (money(gift_cost, "gift_cost"), money(shipping_cost, "shipping_cost"),
                            money(packaging, "packaging"), money(payment_fixed, "payment_fixed"))
    ratio, fee, tgt = pct(avg_cost_ratio_pct, "avg_cost_ratio_pct"), pct(payment_pct, "payment_pct"), \
        pct(target_pct, "target_pct", maximum=99)

    def ok(b):
        contrib = b - of_pct(b, ratio) - (of_pct(b, fee) + fixed) - ship - pack - g
        return contrib >= of_pct(b, tgt)

    lo, hi = 1, MAX_CENTS
    if not ok(hi):
        return None
    while lo < hi:
        mid = (lo + hi) // 2
        if ok(mid):
            hi = mid
        else:
            lo = mid + 1
    return fmt(lo)


def scenario_book(catalog=None, settings=None):
    """The scenario set from the V8.7 plan, computed with editable example inputs. Used by the report."""
    cat = catalog or sample_catalog()
    base = {"payment_pct": "2.9", "payment_fixed": "0.30", "shipping_cost_per_shipment": "10.15",
            "target_pct": "30"}
    base.update(settings or {})
    rows = []

    def add(group, name, skus, extra=None, **kw):
        o = order_from(skus, cat, dict(base, **(extra or {})), **kw)
        try:
            r = calculate(o)
            rows.append({"group": group, "name": name, "skus": skus, "status": r["status"], "usd": r["usd"],
                         "margin_pct": r["margin_pct"], "founders": r["founders_threshold_met"],
                         "missing": r["missing_costs"]})
        except ProfitError as e:
            rows.append({"group": group, "name": name, "skus": skus, "status": "rejected", "error": str(e)})

    add("1", "Single product (Facial Wash)", ["S0102"])
    add("1", "Two products", ["S0102", "A5848"])
    add("1", "Three products ($102 trio)", ["S0102", "A5848", "A5857"])
    add("1", "Set: Gift Box", ["S0143"])
    add("1", "Set: Routine Duo", ["S0012"])
    for v in ("99.99", "100.00", "100.01"):
        o = {"lines": [{"sku": "BASKET", "qty": 1, "price": v, "unit_cost": "65.70", "cost_status": "draft"}]}
        o.update(base)
        r = calculate(o)
        rows.append({"group": "2", "name": f"Founders threshold, net basket ${v}", "skus": ["BASKET"],
                     "status": r["status"], "usd": r["usd"], "margin_pct": r["margin_pct"],
                     "founders": r["founders_threshold_met"], "missing": []})
    trio = ["S0102", "A5848", "A5857"]
    for d in ("5", "10", "15"):
        add("3", f"{d}% order discount on trio", trio, {"order_discount": {"kind": "pct", "value": d}})
    for d in ("5", "10"):
        add("3", f"${d} off trio", trio, {"order_discount": {"kind": "fixed", "value": d}})
    add("3", "Free shipping on trio (charged $0)", trio)
    add("3", "Own-inventory gift with trio (example $6 gift)", trio, {"gift": {"material": "4.00", "labor": "1.50",
                                                                               "print": "0.50"}})
    add("4", "Separate gift parcel (2 shipments)", trio, {"shipments": 2})
    add("4", "Local single parcel (1 shipment, inbound share $2)", trio, {"inbound_share": "2.00"})
    add("5", "No Pro plan, base cost", trio)
    add("5", "Pro plan example: 15% off product cost, $34/mo over 100 orders", trio,
        {"fixed_monthly": "34.00", "monthly_orders": 100}, cost_discount_pct="15")
    add("5", "Cost +10%", trio, cost_factor_pct="110")
    add("5", "Cost +20%", trio, cost_factor_pct="120")
    month = []
    tiers = [{"name": "Tier 1 (example)", "min_net": "100.00", "cost": "4.00"},
             {"name": "Tier 2 (example)", "min_net": "200.00", "cost": "7.00"},
             {"name": "Tier 3 (example)", "min_net": "300.00", "cost": "11.00"}]
    for n in (10, 50, 100, 250):
        m = monthly(order_from(trio, cat, base), n, gift_tiers=tiers)
        m["name"] = f"{n} trio orders / month"
        month.append(m)
    return {"assumptions": base, "rows": rows, "monthly": month,
            "min_basket_examples": {t["name"]: min_basket_for_gift(t["cost"], "47.157") for t in tiers},
            "warning": "Example inputs from the previous price plan. Not invoices, not approved prices."}
