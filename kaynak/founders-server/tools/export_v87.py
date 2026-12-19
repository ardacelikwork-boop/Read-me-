"""Write the V8.7 package exports (CSV/JSON/HTML) into the folder given: python3 tools/export_v87.py <outdir>"""
import csv, json, os, sys, html
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import profit as PF
import shopify_plan as SP

out = sys.argv[1]
W = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "data")
L, M, S = (json.load(open(os.path.join(W, n + ".json"), encoding="utf-8")) for n in ("launch", "media", "seo"))
for d in ("shopify", "profit-lab", "medya", "seo-google", "lansman"):
    os.makedirs(os.path.join(out, d), exist_ok=True)

def wcsv(path, head, rows):
    with open(os.path.join(out, path), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(head); w.writerows(rows)

desired = SP.desired_catalog(PF.SAMPLE_CATALOG, S)
wcsv("shopify/urun-eslesme.csv", ["source_sku", "supplier_name", "kind", "handle_draft", "collection", "variants", "created_by", "sku_editable", "status_on_import"],
     [[d["source_sku"], d["supplier_name"], d["kind"], d["handle"], d["collections"][0], 1, "Selfnamed app only", "never", "DRAFT"] for d in desired])
json.dump({"namespace": SP.METAFIELD_NAMESPACE, "definitions": [{"key": k, "type": t, "owner": o, "note": n} for k, (t, o, n) in SP.METAFIELDS.items()]},
          open(os.path.join(out, "shopify/metafield-tanimlari.json"), "w"), indent=1)
fake = json.load(open(os.path.join(os.path.dirname(W), "..", "fixtures", "store_export_fake.json")))
json.dump(SP.plan(desired, fake), open(os.path.join(out, "shopify/dry-run-ornek-sonuc.json"), "w"), indent=1)

# Profit Lab: cost input CSV + scenario report
wcsv("profit-lab/maliyet-girdi-sablonu.csv", ["sku", "unit_cost", "currency", "unit", "cost_status", "cost_source", "cost_date", "packaging", "shipping"],
     [[s, "", "USD", "each", "", "", "", "", ""] for s, *_ in PF.SAMPLE_CATALOG])
wcsv("profit-lab/onceki-senaryo-maliyetleri.csv", ["sku", "supplier_name", "kind", "old_scenario_cost_usd", "suggested_price_usd", "status"],
     [[s, n, k, c, p, "UNAPPROVED example from previous price plan"] for s, n, k, c, p in PF.SAMPLE_CATALOG])
book = PF.scenario_book()
json.dump(book, open(os.path.join(out, "profit-lab/senaryo-defteri.json"), "w"), indent=1)
rows = [[r["group"], r["name"], r["status"], r.get("usd", {}).get("revenue"), r.get("usd", {}).get("contribution"), r.get("margin_pct"),
         r.get("usd", {}).get("max_gift_budget"), r.get("founders")] for r in book["rows"]]
wcsv("profit-lab/senaryo-defteri.csv", ["group", "scenario", "status", "revenue", "contribution", "margin_pct", "max_gift_budget", "founders_threshold_met"], rows)
e = html.escape
tr = "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in rows)
mt = "".join(f"<tr><td>{m['orders']}</td><td>{m['revenue_total']}</td><td>{m['contribution_total']}</td><td>{m['founders_cards_used']}</td><td>{m['max_gift_exposure']}</td></tr>" for m in book["monthly"])
open(os.path.join(out, "profit-lab/senaryo-raporu.html"), "w").write(f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex"><title>Ardora Profit Lab scenarios</title>
<style>body{{font:14px/1.5 system-ui,sans-serif;max-width:1100px;margin:24px auto;padding:0 16px}}table{{border-collapse:collapse;width:100%;margin:10px 0}}td,th{{border:1px solid #d5ccbf;padding:4px 6px;text-align:left}}th{{background:#f4efe6}}.w{{background:#fff6e0;border:1px solid #d7b98a;padding:8px}}</style></head><body>
<h1>Ardora Profit Lab — scenario report (V8.7)</h1><p class="w">{e(book['warning'])} Assumptions: {e(json.dumps(book['assumptions']))}. Contribution margin = contribution / revenue (net product + shipping charged, tax excluded). 30% target is a contribution margin, not a guaranteed net profit.</p>
<table><tr><th>#</th><th>Scenario</th><th>Status</th><th>Revenue</th><th>Contribution</th><th>Margin %</th><th>Max gift</th><th>Founders</th></tr>{tr}</table>
<h2>Monthly ($102 trio)</h2><table><tr><th>Orders</th><th>Revenue</th><th>Contribution</th><th>Founders cards (cap 100)</th><th>Gift exposure, level 1 example</th></tr>{mt}</table>
<p>Minimum basket per example gift cost (keeps 30%, 47.157% avg cost ratio, fee 2.9%+$0.30, $10.15 shipping): {e(json.dumps(book['min_basket_examples']))}. Proposals only.</p></body></html>""")

# Media
wcsv("medya/cekim-listesi.csv", ["sku", "supplier_name", "kind", "asset", "angle", "light", "background", "model_prop", "size", "web_formats", "priority", "status", "source_approval", "alt_text_draft"],
     [[x[k] for k in ("sku", "supplier_name", "kind", "asset", "angle", "light", "background", "model_prop", "size", "web_formats", "priority", "status", "source_approval", "alt_text_draft")] for x in M["shots"]])
wcsv("medya/hero-video-kart.csv", ["asset", "what", "priority", "status"], [[x["asset"], x["what"], x["priority"], x["status"]] for x in M["extra"]])
# SEO
wcsv("seo-google/seo-taslaklari.csv", ["sku", "supplier_name", "url_draft", "title_draft", "meta_description_draft", "status", "structured_data"],
     [[p[k] for k in ("sku", "supplier_name", "url_draft", "title_draft", "meta_description_draft", "status", "structured_data")] for p in S["products"]])
# Launch board
wcsv("lansman/ana-liste-73.csv", ["id", "section", "status", "priority", "task", "owner_evidence", "integration", "v87_evidence", "blocker", "next_step", "date"],
     [[i[k] for k in ("id", "section", "status_tr", "priority", "task", "owner_evidence", "integration", "v87_evidence", "blocker", "next_step", "date")] for i in L["items"]])
json.dump(L, open(os.path.join(out, "lansman/lansman-panosu.json"), "w"), ensure_ascii=False, indent=1)
wcsv("lansman/pazar-20-aralik-maliyet-formu.csv", ["sku", "supplier_name", "kind", "old_scenario_cost", "suggested_price", "invoice_cost", "packaging", "shipping_to_us", "invoice_ref", "status"],
     [[x["sku"], x["supplier_name"], x["kind"], x["old_scenario_cost"], x["suggested_price"], "", "", "", "", "karar bekliyor"] for x in L["sunday"]["skus"]])
print("exports written to", out)
