"""
Ardora gift policy (V8.2): which earned gifts a customer may add to the cart, and a server check that the paid order
only contains gifts the customer is entitled to.

Rules (owner brief 2026-12-17, provisional; editable per gift / campaign):
  * class minimums: small gift $50, premium collection gift $75, full-size free product $100 (inventory.CLASS_MIN_ORDER;
    a gift's own min_order overrides it);
  * a gift is added to the cart ONLY after the customer presses "Add my gift" (needs_consent=True; the theme then uses
    /cart/add.js with the gift's $0 variant). Nothing is added silently and no shipping is charged for a gift;
  * a $0 gift line in a paid order that the customer is not entitled to (added by hand, twice, below the minimum or
    out of stock) is flagged for review and NOT packed;
  * parcels: ops.route_single_parcel (Model D) reserves the whole cart + card + gifts together; no automatic second
    parcel and no extra shipping charge without the customer's choice. No logistics model is final (ops.MODEL_FINAL).
"""
import json

import founders as F
import inventory as INV


class GiftPolicy:
    def __init__(self, founders, inventory, milestones=None, rewards=None):
        self.f, self.inv, self.ms, self.rw = founders, inventory, milestones, rewards

    def _entitlements(self, db, cid):
        """Gifts this customer has earned and not received: monthly physical rewards waiting for an order, accepted or
        not-yet-accepted milestone awards and owner surprise gifts."""
        out = []
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='reward_claims'").fetchone():
            for claim_id, sku in db.execute("SELECT id, item FROM reward_claims WHERE customer_id=? AND status='waiting_for_order' "
                                            "AND item IS NOT NULL", (cid,)).fetchall():
                out.append({"source": "monthly", "id": claim_id, "sku": sku})
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='milestone_awards'").fetchone():
            for aid, sku in db.execute("SELECT id, gift_sku FROM milestone_awards WHERE customer_id=? AND status='earned'", (cid,)).fetchall():
                out.append({"source": "milestone", "id": aid, "sku": sku})
            for sid, sku in db.execute("SELECT id, gift_sku FROM surprise_gifts WHERE customer_id=? AND status='earned'", (cid,)).fetchall():
                out.append({"source": "surprise", "id": sid, "sku": sku})
        return out

    def offers(self, customer_id, cart_total):
        """What the cart drawer shows: each earned gift, whether the cart qualifies, how much is missing, and the $0
        variant to add AFTER the customer accepts. Costs are never shown to the customer."""
        cid = str(customer_id)
        db = self.f._connect()
        try:
            now = self.f._now()
            out = []
            for e in self._entitlements(db, cid):
                g = INV._row(db, e["sku"]) if e["sku"] else None
                if not g:
                    out.append(dict(e, available=False, reason="not_in_inventory", needs_consent=True))
                    continue
                ok, why = INV.open_for(db, e["sku"], now)
                # monthly rewards already hold a reservation; do not ask for a second piece
                if not ok and e["source"] == "monthly" and why == "sold_out" and g["reserved"] >= 1:
                    ok, why = True, None
                minimum = INV.min_order(g)
                out.append(dict(e, name=g["name"], photo_url=g["photo_url"], variant_id=g["shopify_variant_id"],
                                min_order=minimum, qualifies=bool(ok and cart_total >= minimum - 0.005),
                                missing=round(max(minimum - cart_total, 0.0), 2), available=ok, reason=why,
                                needs_consent=True, shipping_charge=0.0))
            return out
        finally:
            db.close()

    def verify_gift_lines(self, order):
        """Called from the orders/paid webhook. Every $0 line whose variant is a gift variant must match one entitlement
        of THIS customer and the order must reach the gift's minimum; otherwise the order is flagged and the line is
        not packed. Returns {"ok": [...], "flagged": [...]}. Duplicate deliveries queue nothing twice."""
        oid = str(order["id"])
        cust = order.get("customer")
        cid = str(cust["id"]) if isinstance(cust, dict) and cust.get("id") else None
        total, current = F.Founders._amounts(order)
        product_total = current if current is not None else total

        def tx(db):
            variants = {g[0]: g[1] for g in db.execute("SELECT shopify_variant_id, sku FROM reward_gifts WHERE shopify_variant_id IS NOT NULL")}
            ents = self._entitlements(db, cid) if cid else []
            ok, flagged = [], []
            for line in order.get("line_items", []):
                sku = variants.get(str(line.get("variant_id")))
                if not sku:
                    continue
                qty = int(line.get("quantity") or 1)
                for _ in range(qty):
                    match = next((e for e in ents if e["sku"] == sku), None)
                    g = INV._row(db, sku)
                    if match and product_total >= INV.min_order(g) - 0.005:
                        ents.remove(match)
                        ok.append({"sku": sku, "source": match["source"], "id": match["id"]})
                    else:
                        flagged.append({"sku": sku, "reason": "below_min_order" if match else "not_entitled"})
            if flagged:
                self.f._sec(db, "gift_line_rejected", "warning", "order:" + oid, {"lines": flagged})
                self.f._outbox(db, "order_flag_for_review", {"order_id": oid, "reason": "gift line without entitlement",
                                                              "lines": flagged}, key="giftflag:" + oid)
            return {"ok": ok, "flagged": flagged}
        return self.f._run(tx)

    @staticmethod
    def policy():
        return {"class_min_order": dict(INV.CLASS_MIN_ORDER), "needs_consent": True, "extra_shipping_without_consent": False,
                "auto_split": False, "status": "provisional_draft"}


def to_json(x):
    return json.dumps(x, sort_keys=True)
