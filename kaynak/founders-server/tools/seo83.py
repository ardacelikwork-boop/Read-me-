"""V8.3 technical SEO audit of the development theme + Merchant Center feed draft validation (static, local).
Usage: python3 seo83.py <theme dir> <feed tsv> <server dir> <out json>
Checks what can be checked without a live store. Every finding says whether it blocks launch."""
import csv, json, os, re, sys

theme, feed, server, out = sys.argv[1:5]
sys.path.insert(0, server)
import ops  # noqa: E402  Selfnamed SKU catalogue (source of truth for the SKU mapping)

R = []


def add(area, check, ok, detail="", blocks_launch=False):
    R.append({"area": area, "check": check, "ok": bool(ok), "detail": detail, "blocks_launch": bool(blocks_launch and not ok)})


def rd(p):
    return open(os.path.join(theme, p), encoding="utf-8").read()


# ------------------------------------------------------------------ head / indexing
head = rd("layout/theme.liquid")
schema = json.loads(rd("config/settings_schema.json"))
settings = {s.get("id"): s for g in schema for s in g.get("settings", []) if isinstance(s, dict)}
add("indexing", "canonical link on every page", 'rel="canonical" href="{{ canonical_url }}"' in head)
add("indexing", "meta description from Shopify SEO fields", "page_description" in head)
add("indexing", "Open Graph / Twitter tags (Sense meta-tags snippet)", "render 'meta-tags'" in head and os.path.exists(os.path.join(theme, "snippets/meta-tags.liquid")))
add("indexing", "title includes page title and shop name", "page_title" in head and "shop.name" in head)
add("indexing", "draft noindex switch exists and defaults ON (dev)", settings.get("ardora_draft_noindex", {}).get("default") is True,
    "Must be turned OFF on launch day or Google will not index the store.", blocks_launch=False)
add("indexing", "draft noindex must be OFF at launch", False, "Owner action on launch day: Theme settings > Ardora Launch & Shopping > untick draft mode.", blocks_launch=True)
add("google", "Search Console verification meta setting", "google-site-verification" in head and "ardora_google_site_verification" in settings)
add("google", "verification value sanitised (quotes and tags removed, escaped)", "remove: '\"'" in head and "| escape" in head.split("google-site-verification")[1][:300])
add("google", "sitemap.xml", True, "Generated automatically by Shopify at /sitemap.xml; submit it in Search Console after launch (owner account).")
robots = os.path.exists(os.path.join(theme, "templates/robots.txt.liquid"))
add("google", "robots.txt", True, "Shopify default robots.txt (no custom robots.txt.liquid)" if not robots else "custom robots.txt.liquid present: review")

# ------------------------------------------------------------------ structured data
mp = rd("sections/main-product.liquid")
add("structured data", "Product JSON-LD (Shopify structured_data filter: offers, price, availability, sku, gtin when set)", "product | structured_data" in mp)
add("structured data", "Article JSON-LD", "article | structured_data" in rd("sections/main-article.liquid"))
add("structured data", "BreadcrumbList JSON-LD (Ardora snippet)", "BreadcrumbList" in rd("snippets/ardora-structured-data.liquid"))
faq = rd("sections/ardora-faq.liquid")
fj = rd("templates/page.faq.json"); fj = json.loads(fj[fj.index("{"):])
add("structured data", "FAQPage JSON-LD available but OFF (pending answers must not be marked up)",
    "FAQPage" in faq and all(not s.get("settings", {}).get("schema_markup") for s in fj["sections"].values() if s["type"] == "ardora-faq"),
    "Turn on per FAQ section after the owner approves the answers; only 'ready' answers are output.")
add("structured data", "FAQPage markup skips pending answers", re.search(r"status\s*==\s*'ready'", faq) is not None)

# ------------------------------------------------------------------ content / images in Ardora files
alt_missing, h1_sections = [], []
for d in ("sections", "snippets"):
    for f in sorted(os.listdir(os.path.join(theme, d))):
        if not f.startswith("ardora-"):
            continue
        s = rd(d + "/" + f)
        for m in re.finditer(r"image_tag:([^}]*)\}\}", s):
            if "alt:" not in m.group(1):
                alt_missing.append(f)
        if re.search(r"<h1\b", s):
            h1_sections.append(f)
add("content", "every Ardora image_tag sets alt (decorative = empty alt)", not alt_missing, ", ".join(sorted(set(alt_missing))))
add("content", "Ardora sections that can output <h1> (one per page expected)", True, ", ".join(h1_sections) or "none",)
H1_SECTIONS = {f[:-7] for f in h1_sections}
for t in sorted(os.listdir(os.path.join(theme, "templates"))):
    if not t.endswith(".json"):
        continue
    try:
        j = rd("templates/" + t); j = json.loads(j[j.index("{"):])
        n = sum(1 for s in j["sections"].values() if s["type"] in H1_SECTIONS and not s.get("disabled")
                and s.get("settings", {}).get("heading_tag", "h1") == "h1")
        add("content", "template %s: at most one Ardora <h1> section" % t, n <= 1, "%d h1 sections" % n)
    except (ValueError, KeyError) as e:
        add("content", "template parses: " + t, False, str(e))

# ------------------------------------------------------------------ Merchant Center feed draft
REQ = ["id", "title", "description", "link", "image_link", "availability", "price", "brand", "condition"]
rows = list(csv.DictReader(open(feed, encoding="utf-8"), delimiter="\t"))
cols = rows[0].keys() if rows else []
add("merchant center", "required columns present", all(c in cols for c in REQ), ", ".join(c for c in REQ if c not in cols))
skus = set(ops.CATALOG)
problems = {}
for r in rows:
    p = []
    if r["id"] not in skus:
        p.append("id not a Selfnamed SKU in ops.CATALOG")
    if not (0 < len(r["title"]) <= 150):
        p.append("title length")
    if not (0 < len(r["description"]) <= 5000):
        p.append("description length")
    if not r["link"].startswith("https://"):
        p.append("link not https")
    if not r["image_link"].startswith("https://"):
        p.append("image missing")
    if r["availability"] not in ("in_stock", "out_of_stock", "preorder", "backorder"):
        p.append("availability value")
    if not re.fullmatch(r"\d+\.\d{2} USD", r["price"]):
        p.append("price format")
    if r["condition"] != "new":
        p.append("condition")
    if r.get("identifier_exists") == "no" and r.get("gtin"):
        p.append("identifier_exists=no with a gtin")
    if "DRAFT" in r.get("status_note", ""):
        p.append("marked DRAFT (temporary price / not verified)")
    problems[r["id"]] = p
ok_rows = [k for k, v in problems.items() if not v]
add("merchant center", "rows matched to Selfnamed SKUs", all("id not a Selfnamed SKU in ops.CATALOG" not in v for v in problems.values()),
    "%d rows, %d catalogue SKUs" % (len(rows), len(skus)))
add("merchant center", "rows ready to upload", len(ok_rows) == len(rows),
    "; ".join("%s: %s" % (k, ", ".join(v)) for k, v in problems.items() if v), blocks_launch=True)
add("merchant center", "claims check: no medical / unverified claims in feed text", not any(re.search(r"\b(cure|treat|heal|clinically|dermatologist|FDA)\b", r["description"], re.I) for r in rows))

json.dump({"results": R, "summary": {"checks": len(R), "ok": sum(r["ok"] for r in R), "launch_blockers": [r["check"] for r in R if r["blocks_launch"]]}},
          open(out, "w"), indent=1)
for r in R:
    print(("OK   " if r["ok"] else ("BLOCK" if r["blocks_launch"] else "WARN ")), r["area"], "|", r["check"], ("| " + r["detail"][:160]) if r["detail"] else "")
