"""
Ardora operations reference (V8.1): per-order cost and contribution margin, local stock (gifts, metal cards,
packaging), low-stock alerts, reorder SUGGESTIONS and an order routing plan.

Nothing here places a supplier order, sends an order to Selfnamed or changes Shopify. The logistics model is not
decided yet (the owner asked Selfnamed whether they can store our gifts and add them to orders), so routing returns
the options and their cost, and `logistics_model` stays None until the owner chooses.

Cost inputs the owner has not confirmed are None. A margin computed with a missing input is returned with
`complete: False` and the list of missing inputs, never as a final number.

V8.1 (audit P1-1): Model D "local hybrid, single parcel". Ardora would keep its own stock of the products per SKU and
location and pack the whole cart + Founders card + gift in ONE box. Stock is reserved per order, all or nothing;
if anything is short the order is held and the customer is offered explicit options (wait, remove the short item,
or a split shipment only with their consent). Nothing is split automatically. No Selfnamed order or stock purchase
is made anywhere in this module, and no logistics model is final until Selfnamed answers (MODEL_FINAL = False).
Open point for Model D: products synced from the Selfnamed app are forwarded to Selfnamed automatically when ordered,
so locally stocked units need their own Shopify location / fulfilment route (to be confirmed with Selfnamed).
"""
import json
import math

# Selfnamed product cost (USD, from the Selfnamed catalog, V5 report) and TEMPORARY prices (not final).
CATALOG = {
    "S0102": ("Radiant Glow Facial Wash", 15.70, 24.0),
    "A5848": ("Peptide Anti-Aging Serum", 15.80, 24.0),
    "A5857": ("Vitamin C Serum", 16.60, 26.0),
    "A5861": ("Double Hydration Boost Gel + HA", 14.10, 22.0),
    "S0024": ("Peptide Ageless AM/PM Cream", 14.60, 23.0),
    "A5817": ("Brightening Eye Cream", 13.50, 21.0),
    "A5876": ("Pigment Perfecting Serum", 17.40, 27.0),
    "S0143": ("Anti-Age Peptide Gift Box", 48.30, 73.0),
    "S0012": ("Dark Spot Routine Duo", 27.20, 41.0),
}

COSTS = {
    "payment_pct": 0.029,             # ASSUMPTION: Shopify Payments US online rate depends on the plan; confirm in admin
    "payment_fixed": 0.30,
    "selfnamed_shipping": None,       # per Selfnamed shipment, from Selfnamed's shipping table (not confirmed)
    "local_shipping": None,           # per local shipment (card / gifts sent by Ardora)
    "packaging": None,                # Ardora insert / sleeve per order, if any
    "note_card": None,                # handwritten note card (Founders)
    "metal_card": None,               # one black-gold metal card incl. printing (supplier not chosen)
    "gift": {},                       # sku -> unit cost of 3D-printed gifts
}
LOW_MARGIN_PCT = 20.0                  # admin warning below this contribution margin
MODEL_FINAL = False                    # V8.1: no logistics model is final until Selfnamed answers the owner's question


def order_cost(lines, shipping_charged=0.0, discounts=0.0, extras=(), costs=None, separate_local_shipment=False,
               fulfilment="selfnamed", unit_costs=None):
    """lines: [(sku, qty, unit_price)] ; extras: ['metal_card', 'note_card', ('gift', sku), ...].
    fulfilment="local" (Model D): products come from Ardora's own stock at `unit_costs` (sku -> landed cost, else the
    Selfnamed catalog cost as an ASSUMPTION) and everything ships as one local parcel (no Selfnamed shipping).
    Returns revenue, every cost line, contribution margin and whether all inputs were known."""
    c = dict(COSTS, **(costs or {}))
    missing = []

    def need(key, value):
        if value is None:
            missing.append(key)
            return 0.0
        return float(value)

    revenue_products = sum(q * p for _, q, p in lines) - discounts
    revenue = round(revenue_products + shipping_charged, 2)
    uc = dict((s, v[1]) for s, v in CATALOG.items())
    uc.update(unit_costs or {})
    product_cost = sum(q * uc[s] for s, q, _ in lines if uc.get(s) is not None)
    for s, _, _ in lines:
        if uc.get(s) is None:
            missing.append("product_cost:" + s)
    rows = {"products": round(product_cost, 2)}
    if lines and fulfilment == "selfnamed":
        rows["selfnamed_shipping"] = need("selfnamed_shipping", c["selfnamed_shipping"])
    elif lines or extras:
        rows["local_shipping"] = need("local_shipping", c["local_shipping"])   # Model D: one parcel for everything
    local = [e for e in extras]
    for e in local:
        if e == "metal_card":
            rows["metal_card"] = need("metal_card", c["metal_card"])
        elif e == "note_card":
            rows["note_card"] = need("note_card", c["note_card"])
        elif isinstance(e, tuple) and e[0] == "gift":
            rows["gift:" + e[1]] = need("gift:" + e[1], c["gift"].get(e[1]))
    if local and separate_local_shipment and fulfilment == "selfnamed":
        rows["local_shipping"] = need("local_shipping", c["local_shipping"])
    rows["packaging"] = need("packaging", c["packaging"])
    rows["payment_fee"] = round(revenue * c["payment_pct"] + c["payment_fixed"], 2) if revenue > 0 else 0.0
    total_cost = round(sum(rows.values()), 2)
    margin = round(revenue - total_cost, 2)
    pct = round(100 * margin / revenue, 1) if revenue else 0.0
    warnings = []
    if pct < LOW_MARGIN_PCT:
        warnings.append("low_margin")
    if margin < 0:
        warnings.append("negative_margin")
    if local and separate_local_shipment and fulfilment == "selfnamed":
        warnings.append("double_shipping")
    return {"revenue": revenue, "costs": rows, "total_cost": total_cost, "contribution_margin": margin,
            "margin_pct": pct, "warnings": warnings, "complete": not missing, "missing_inputs": sorted(set(missing))}


class Stock:
    """Local stock that Ardora holds itself (Selfnamed products are dropshipped and not counted here)."""

    def __init__(self):
        self.items = {}
        self.moves = []

    def add_item(self, sku, name, on_hand, reorder_point, lead_days, safety_days=7, kind="gift"):
        self.items[sku] = {"sku": sku, "name": name, "on_hand": int(on_hand), "reserved": 0, "reorder_point": int(reorder_point),
                           "lead_days": int(lead_days), "safety_days": int(safety_days), "kind": kind}

    def reserve(self, sku, qty=1, ref=None):
        it = self.items[sku]
        if it["on_hand"] - it["reserved"] < qty:
            raise ValueError("out_of_stock:" + sku)
        it["reserved"] += qty
        self.moves.append(("reserve", sku, qty, ref))

    def ship(self, sku, qty=1, ref=None):
        it = self.items[sku]
        it["reserved"] -= qty
        it["on_hand"] -= qty
        self.moves.append(("ship", sku, qty, ref))

    def release(self, sku, qty=1, ref=None):
        self.items[sku]["reserved"] -= qty
        self.moves.append(("release", sku, qty, ref))

    def available(self, sku):
        it = self.items[sku]
        return it["on_hand"] - it["reserved"]

    def alerts(self):
        return [{"sku": s, "name": it["name"], "available": self.available(s), "reorder_point": it["reorder_point"]}
                for s, it in self.items.items() if self.available(s) <= it["reorder_point"]]

    def reorder_suggestions(self, daily_usage):
        """Suggestion only: quantity to cover lead time + safety days, minus what is available. No order is placed."""
        out = []
        for s, it in self.items.items():
            use = float(daily_usage.get(s, 0))
            target = math.ceil(use * (it["lead_days"] + it["safety_days"]))
            qty = max(target - self.available(s), 0)
            if qty and self.available(s) <= max(it["reorder_point"], math.ceil(use * it["lead_days"])):
                out.append({"sku": s, "suggested_qty": qty, "reason": "covers %d lead + %d safety days at %.1f/day"
                            % (it["lead_days"], it["safety_days"], use), "auto_order": False})
        return out


class LocationStock:
    """V8.1 Model D: stock per (SKU, location) with all-or-nothing reservations per order. Suggestions only:
    nothing here buys stock or orders from Selfnamed."""

    def __init__(self):
        self.levels = {}
        self.orders = {}   # order_id -> {"location", "lines": {sku: qty}, "state": reserved|shipped|released}
        self.moves = []

    def add(self, sku, location, on_hand, reorder_point, lead_days, unit_cost=None, safety_days=7, kind="product"):
        self.levels[(sku, location)] = {"sku": sku, "location": location, "on_hand": int(on_hand), "reserved": 0,
                                        "reorder_point": int(reorder_point), "lead_days": int(lead_days),
                                        "safety_days": int(safety_days), "unit_cost": unit_cost, "kind": kind}

    def available(self, sku, location):
        lv = self.levels.get((sku, location))
        return lv["on_hand"] - lv["reserved"] if lv else 0

    def shortages(self, needs, location):
        return {s: q - self.available(s, location) for s, q in needs.items() if self.available(s, location) < q}

    def reserve_order(self, order_id, needs, location):
        """All lines or nothing; the same order reserved twice (webhook retry) changes nothing."""
        if order_id in self.orders and self.orders[order_id]["state"] == "reserved":
            return True
        if self.shortages(needs, location):
            return False
        for s, q in needs.items():
            self.levels[(s, location)]["reserved"] += q
            self.moves.append(("reserve", s, location, q, order_id))
        self.orders[order_id] = {"location": location, "lines": dict(needs), "state": "reserved"}
        return True

    def release_order(self, order_id):
        o = self.orders.get(order_id)
        if not o or o["state"] != "reserved":
            return False
        for s, q in o["lines"].items():
            self.levels[(s, o["location"])]["reserved"] -= q
            self.moves.append(("release", s, o["location"], q, order_id))
        o["state"] = "released"
        return True

    def ship_order(self, order_id):
        o = self.orders.get(order_id)
        if not o or o["state"] != "reserved":
            return False
        for s, q in o["lines"].items():
            lv = self.levels[(s, o["location"])]
            lv["reserved"] -= q
            lv["on_hand"] -= q
            self.moves.append(("ship", s, o["location"], q, order_id))
        o["state"] = "shipped"
        return True

    def alerts(self):
        return [{"sku": lv["sku"], "location": lv["location"], "available": self.available(*k), "reorder_point": lv["reorder_point"]}
                for k, lv in self.levels.items() if self.available(*k) <= lv["reorder_point"]]

    def reorder_suggestions(self, daily_usage):
        """daily_usage: {sku: units/day}. Quantity to cover lead + safety days, with its cost when the unit cost is
        known. Suggestion only (auto_order False)."""
        out = []
        for (s, loc), lv in self.levels.items():
            use = float(daily_usage.get(s, 0))
            avail = self.available(s, loc)
            qty = max(math.ceil(use * (lv["lead_days"] + lv["safety_days"])) - avail, 0)
            if qty and avail <= max(lv["reorder_point"], math.ceil(use * lv["lead_days"])):
                cost = None if lv["unit_cost"] is None else round(qty * lv["unit_cost"], 2)
                out.append({"sku": s, "location": loc, "suggested_qty": qty, "estimated_cost": cost, "auto_order": False,
                            "reason": "covers %d lead + %d safety days at %.1f/day" % (lv["lead_days"], lv["safety_days"], use)})
        return out


EXTRA_SKUS = {"metal_card": "FOUNDERS-CARD", "note_card": "NOTE-CARD"}
CUSTOMER_OPTIONS = ("wait_for_restock", "remove_short_items", "split_with_consent")


def _needs(order_lines, extras):
    needs = {}
    for sku, qty, _ in order_lines:
        needs[sku] = needs.get(sku, 0) + int(qty)
    for e in extras:
        sku = ("GIFT:" + e[1]) if isinstance(e, tuple) else EXTRA_SKUS.get(e, e)
        needs[sku] = needs.get(sku, 0) + 1
    return needs


def route_single_parcel(order_id, order_lines, extras, stock, location="ARDORA-LOCAL-1", costs=None, customer_choice=None):
    """Model D. Whole cart + card + gift reserved together and packed in one parcel, or the order is held and the
    customer is asked. A split shipment happens only with customer_choice='split_with_consent'."""
    needs = _needs(order_lines, extras)
    unit_costs = {s: lv["unit_cost"] for (s, loc), lv in stock.levels.items() if loc == location and lv["unit_cost"] is not None}
    plan = {"order_id": order_id, "model": "D_local_single_parcel", "model_final": MODEL_FINAL, "location": location,
            "needs": needs}
    if stock.reserve_order(order_id, needs, location):
        plan.update(decision="pack_single_parcel", parcels=1,
                    estimate=order_cost(order_lines, extras=extras, costs=costs, fulfilment="local", unit_costs=unit_costs))
        return plan
    short = stock.shortages(needs, location)
    lead = max((stock.levels[(s, location)]["lead_days"] for s in short if (s, location) in stock.levels), default=None)
    plan.update(decision="hold_or_customer_choice", parcels=0, shortages=short, restock_lead_days=lead,
                options=list(CUSTOMER_OPTIONS), auto_split=False)
    if customer_choice is None:
        return plan
    if customer_choice not in CUSTOMER_OPTIONS:
        raise ValueError("unknown customer choice")
    if customer_choice == "wait_for_restock":
        plan["decision"] = "on_hold_waiting_for_stock"
    elif customer_choice == "remove_short_items":
        kept = [l for l in order_lines if l[0] not in short]
        kept_extras = [e for e in extras if _needs([], [e]).keys().isdisjoint(short)]
        sub = route_single_parcel(order_id, kept, kept_extras, stock, location, costs)
        sub["removed"] = sorted(short)
        sub["needs_refund_for_removed"] = True
        return sub
    else:  # split only because the customer said so: in-stock part now, the rest later (second parcel cost shown)
        now = {s: q for s, q in needs.items() if s not in short}
        stock.reserve_order(order_id, now, location)
        plan.update(decision="split_with_customer_consent", parcels=2, customer_consented=True,
                    estimate=order_cost(order_lines, extras=extras, costs=costs, fulfilment="local", unit_costs=unit_costs,
                                        separate_local_shipment=True))
        plan["estimate"]["costs"]["second_local_parcel"] = (costs or {}).get("local_shipping", COSTS["local_shipping"])
    return plan


LOGISTICS_MODELS = {
    "A_selfnamed_stores_gifts": "Selfnamed keeps our card/gifts and packs them with the products (asked, not confirmed).",
    "B_local_ships_extras": "Products from Selfnamed, card/gifts from Ardora in a second parcel (double shipping cost).",
    "C_hold_extras_for_next_local_batch": "Card/gift wait and go out with Ardora's weekly local batch (slower, one extra parcel per batch).",
    "D_local_single_parcel": "V8.1: Ardora keeps local product stock; whole cart + card + gift in one parcel (needs a local "
                             "Shopify location and confirmation that Selfnamed will not also ship those orders).",
}


def route(order_lines, extras, logistics_model=None, costs=None):
    """Order routing plan. Selfnamed SKUs are always fulfilled by Selfnamed (synced products). Extras (metal card,
    note, gifts) depend on the logistics model, which is not chosen yet -> manual review with costed options."""
    selfnamed = [l for l in order_lines if l[0] in CATALOG]
    unknown = [l for l in order_lines if l[0] not in CATALOG]
    plan = {"selfnamed": selfnamed, "unknown_lines": unknown, "extras": list(extras)}
    if not extras:
        plan["decision"] = "selfnamed_only"
        return plan
    if logistics_model is None:
        plan["decision"] = "manual_review"
        plan["options"] = {k: {"note": v, "estimate": order_cost(order_lines, extras=extras, costs=costs,
                                                                  separate_local_shipment=(k != "A_selfnamed_stores_gifts"),
                                                                  fulfilment="local" if k.startswith("D_") else "selfnamed")}
                           for k, v in LOGISTICS_MODELS.items()}
        plan["model_final"] = MODEL_FINAL
        return plan
    if logistics_model not in LOGISTICS_MODELS:
        raise ValueError("unknown logistics model")
    if logistics_model == "D_local_single_parcel":
        raise ValueError("Model D needs order_id and stock: use route_single_parcel()")
    plan["decision"] = logistics_model
    return plan


def daily_ops_report(stock, daily_usage, orders):
    """orders: list of order_cost() results. Summary for the admin dashboard."""
    low = [o for o in orders if "low_margin" in o["warnings"]]
    incomplete = [o for o in orders if not o["complete"]]
    return {"orders": len(orders), "low_margin_orders": len(low), "orders_with_missing_cost_inputs": len(incomplete),
            "stock_alerts": stock.alerts(), "reorder_suggestions": stock.reorder_suggestions(daily_usage)}


if __name__ == "__main__":
    print(json.dumps(order_cost([("A5857", 2, 26.0), ("S0024", 1, 23.0)], extras=["metal_card", "note_card"]), indent=2))
