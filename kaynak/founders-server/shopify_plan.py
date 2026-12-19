"""V8.7 Shopify / Selfnamed mapping dry run (local only; no network, no token, no mutation is executed).

Selfnamed facts this follows (help.selfnamed.com, read 2026-12-19; see docs ENTEGRASYON_PAKETI.md):
  * products reach Shopify only from the Selfnamed app; sync is one-way Selfnamed -> Shopify;
  * a product created by hand in Shopify can't be linked; the Selfnamed SKU must never change
    (order matching depends on it, a changed SKU can't be remapped);
  * price, title, description and images may be edited in Shopify; grouping Selfnamed products as variants of one
    Shopify product is not supported; bundles/multipacks are not guaranteed;
  * there is no test mode: every order sent to Selfnamed is produced and charged.
Shopify fact: productSet deletes list entries (variants, metafields) that are left out of its input, so this plan
never uses productSet on supplier products; it drafts only productUpdate(title/description) and metafieldsSet.

plan(desired, export) compares the wanted catalog with a store export (JSON from a read-only query, or a fixture)
and returns actions; nothing is applied by this module.
"""
import json

ALLOWED_PRODUCT_FIELDS = ("title", "descriptionHtml")
METAFIELD_NAMESPACE = "ardora"
METAFIELDS = {
    # key: (type, owner, note)
    "subtitle": ("single_line_text_field", "PRODUCT", "short line under the title"),
    "category": ("single_line_text_field", "PRODUCT", "ritual step category (cleanse, treat, ...)"),
    "complete_ritual": ("list.product_reference", "PRODUCT", "pairings for PDP and cart (V5)"),
    "ritual_steps": ("list.product_reference", "PRODUCT", "routine order on PDP (V8.3)"),
    "routine_time": ("single_line_text_field", "PRODUCT", "AM / PM / AM+PM"),
    "founders_open": ("boolean", "SHOP", "server-written; cart Founders progress shows only when true"),
    "founders_number": ("single_line_text_field", "CUSTOMER", "server-written after verified activation"),
    "collection": ("json", "CUSTOMER", "server-written Ritual Collection state"),
}


def desired_catalog(catalog_rows, seo):
    """catalog_rows: [(sku, supplier_name, kind, cost, price)]; seo: web/data/seo.json content."""
    by = {p["sku"]: p for p in seo.get("products", [])}
    out = []
    for sku, name, kind, _, _ in catalog_rows:
        s = by.get(sku, {})
        out.append({"source_sku": sku, "supplier_name": name, "kind": kind,
                    "title": name,  # supplier reference name until the owner's final names (B05)
                    "handle": s.get("handle_draft"),
                    "metafields": {"subtitle": None, "category": None},
                    "collections": ["ritual-sets"] if kind == "set" else ["signature-collection"]})
    return out


def plan(desired, export, allow_live=False):
    products = export.get("products", [])
    by_sku = {}
    for p in products:
        for v in p.get("variants", []):
            by_sku.setdefault(v.get("sku"), []).append(p)
    actions, problems = [], []
    wanted = {d["source_sku"] for d in desired}
    for d in desired:
        sku = d["source_sku"]
        found = by_sku.get(sku, [])
        if not found:
            problems.append({"sku": sku, "issue": "missing",
                             "do": "Add this product from the Selfnamed app (never create it by hand: it could not be linked)."})
            continue
        if len({p["id"] for p in found}) > 1:
            problems.append({"sku": sku, "issue": "duplicate",
                             "do": "Several Shopify products carry this SKU: keep the one the Selfnamed app created, remove the copy by hand."})
            continue
        p = found[0]
        if len(p.get("variants", [])) != 1:
            problems.append({"sku": sku, "issue": "grouped_variants",
                             "do": "Selfnamed products must stay one listing each; do not group them as variants."})
            continue
        if p.get("app") != "selfnamed":
            problems.append({"sku": sku, "issue": "not_from_selfnamed_app",
                             "do": "Listing was not created by the Selfnamed app; it can't be fulfilled. Delete and re-add from Selfnamed."})
            continue
        if p.get("status") == "ACTIVE" and not allow_live:
            problems.append({"sku": sku, "issue": "live_product",
                             "do": "Product is ACTIVE on the store: any change needs Arda's separate approval."})
        changes = []
        for f in ALLOWED_PRODUCT_FIELDS:
            want = d.get(f)
            if want is not None and p.get(f) != want:
                changes.append({"field": f, "before": p.get(f), "after": want})
        mf_now = p.get("metafields", {})
        mf_changes = [{"key": k, "before": mf_now.get(k), "after": v} for k, v in d.get("metafields", {}).items()
                      if v is not None and mf_now.get(k) != v]
        actions.append({"sku": sku, "product_id": p["id"], "status": p.get("status"), "product_changes": changes,
                        "metafield_changes": mf_changes, "sku_change": None, "variant_change": None,
                        "fulfillment_change": None})
    for sku, ps in by_sku.items():
        if sku not in wanted:
            for p in ps:
                problems.append({"sku": sku, "issue": "unmapped", "product_id": p["id"],
                                 "do": "Store product not in the Ardora catalog: leave it untouched, review by hand."})
    return {"actions": actions, "problems": problems,
            "summary": {"matched": len(actions), "problems": len(problems),
                        "changes": sum(len(a["product_changes"]) + len(a["metafield_changes"]) for a in actions)},
            "applies_nothing": True}


def mutation_preview(action):
    """GraphQL text the owner can review; never sent by this code."""
    out = []
    if action["product_changes"]:
        fields = ", ".join(f'{c["field"]}: {json.dumps(c["after"])}' for c in action["product_changes"])
        out.append("mutation { productUpdate(product: {id: %s, %s}) { userErrors { field message } } }"
                   % (json.dumps(action["product_id"]), fields))
    if action["metafield_changes"]:
        mfs = ", ".join('{ownerId: %s, namespace: "%s", key: "%s", type: "%s", value: %s}'
                        % (json.dumps(action["product_id"]), METAFIELD_NAMESPACE, c["key"], METAFIELDS[c["key"]][0],
                           json.dumps(str(c["after"]))) for c in action["metafield_changes"])
        out.append("mutation { metafieldsSet(metafields: [%s]) { userErrors { field message } } }" % mfs)
    return out
