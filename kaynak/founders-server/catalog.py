"""V8.5 catalog record and Selfnamed test adapter (development only, no network).

Catalog: 7 single products + 2 sets, the verified Selfnamed SKUs from ops.CATALOG. Prices are TEMPORARY (formula
from V5, not owner-approved) and every product image is a placeholder until real branded photos exist. Nothing here
writes to Shopify or Selfnamed.

SelfnamedTestAdapter mirrors what the real Selfnamed Shopify app does, without calling it:
  * products must be pushed FROM the Selfnamed app (products created by CSV are not fulfilled), so the adapter only
    checks the SKU <-> Shopify variant mapping and reports problems;
  * Selfnamed has no test mode: every order it receives is produced and charged. The adapter therefore refuses
    create_order / set_price / delete_product / change_sku with "owner_approval_required" and records the refusal;
  * dry_run_order() shows what WOULD be sent (SKUs, quantities, which lines Selfnamed fulfils and which are Ardora's
    own items such as the Founders card or a 3D gift) so the routing can be tested end to end.
"""
import ops as O

SINGLES = ("S0102", "A5848", "A5857", "A5861", "S0024", "A5817", "A5876")
SETS = {"S0143": "Peptide Age-Defying Eye Cream S0025 inside (not sold separately)", "S0012": "Dark Spot Routine Duo"}
OWN_ITEMS = ("ARD-",)   # Ardora's own SKUs (Founders card, 3D gifts, note cards): never sent to Selfnamed

CATALOG = {sku: {"sku": sku, "title": t, "type": "set" if sku in SETS else "single", "unit_cost_usd": c,
                 "price_usd": p, "price_status": "temporary_not_approved", "image_status": "placeholder_no_real_photo",
                 "supplier": "selfnamed", "sku_locked": True}
           for sku, (t, c, p) in O.CATALOG.items()}


class Refused(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class SelfnamedTestAdapter:
    BLOCKED = ("create_order", "set_price", "delete_product", "change_sku", "push_product")

    def __init__(self):
        self.refusals = []

    def check_mapping(self, shopify_variants):
        """shopify_variants: [{"sku", "variant_id", "title", "created_by"}]. created_by="selfnamed_app" is required."""
        by_sku = {}
        for v in shopify_variants:
            by_sku.setdefault(v.get("sku"), []).append(v)
        out = {"ok": [], "missing": [], "duplicate": [], "not_from_selfnamed_app": [], "unknown": [], "changes_made": 0}
        for sku in CATALOG:
            vs = by_sku.get(sku, [])
            if not vs:
                out["missing"].append(sku)
            elif len(vs) > 1:
                out["duplicate"].append(sku)
            elif vs[0].get("created_by") != "selfnamed_app":
                out["not_from_selfnamed_app"].append(sku)
            else:
                out["ok"].append(sku)
        out["unknown"] = sorted(s for s in by_sku if s and s not in CATALOG and not str(s).startswith(OWN_ITEMS))
        return out

    def route(self, order):
        """V9.1 routing decision for one paid order. Selfnamed only ever gets its own SKUs from an ONLINE order.
        supplier = all lines are Selfnamed's (own extras are packed by Ardora); local = our own shelf; hold = the owner decides."""
        lines = [li for li in order.get("line_items") or [] if isinstance(li, dict)]
        skus = [str(li.get("sku") or "").strip().upper() for li in lines]
        paid = order.get("financial_status") == "paid" and not order.get("cancelled_at") and not order.get("test")
        base = {"supplier_lines": [], "sent": False}
        if str(order.get("id")).startswith("LS-") or order.get("source_name") == "ardora-local":
            return dict(base, route="local", reason="local sale")
        if not paid:
            return dict(base, route="none", reason="not paid, cancelled or test order")
        if not lines:
            return dict(base, route="hold", reason="no lines")
        shelf = [s for s in skus if s.startswith("L-")]
        unknown = [s for s in skus if s not in CATALOG and not s.startswith(OWN_ITEMS + ("L-",))]
        if unknown:
            return dict(base, route="hold", reason="unknown SKU")
        if shelf:
            whole = all(s.startswith(OWN_ITEMS + ("L-",)) for s in skus)
            return dict(base, route="local" if whole else "hold", reason="local stock" if whole else "local and supplier products in one order")
        out = [{"sku": s, "quantity": int(li.get("quantity", 1))} for s, li in zip(skus, lines) if s in CATALOG]
        return dict(base, route="supplier" if out else "own", supplier_lines=out, reason="Selfnamed products" if out else "Ardora items only")

    def dry_run_order(self, order):
        lines = order.get("line_items") or []
        supplier = [{"sku": li["sku"], "quantity": int(li.get("quantity", 1))} for li in lines if li.get("sku") in CATALOG]
        own = [{"sku": li["sku"], "quantity": int(li.get("quantity", 1))} for li in lines if str(li.get("sku", "")).startswith(OWN_ITEMS)]
        unknown = [li.get("sku") for li in lines if li.get("sku") not in CATALOG and not str(li.get("sku", "")).startswith(OWN_ITEMS)]
        return {"would_send_to_selfnamed": supplier, "ardora_own_items": own, "unknown_skus": unknown,
                "sent": False, "note": "dry run only: Selfnamed has no test mode and every real order is charged"}

    def __getattr__(self, name):
        if name in self.BLOCKED:
            def refuse(*a, **kw):
                self.refusals.append(name)
                raise Refused("owner_approval_required")
            return refuse
        raise AttributeError(name)


def catalog_report():
    singles = [CATALOG[s] for s in SINGLES]
    sets = [CATALOG[s] for s in SETS]
    return {"singles": len(singles), "sets": len(sets), "temporary_prices": sum(1 for x in CATALOG.values() if x["price_status"] != "approved"),
            "placeholder_images": sum(1 for x in CATALOG.values() if x["image_status"].startswith("placeholder")),
            "products": singles + sets}
