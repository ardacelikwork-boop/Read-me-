"""Builds the V8.7 panel data files from sources in the repo:
  fixtures/master_list_rev16.md -> web/data/launch.json  (73 IDs kept exactly; V8.7 notes in separate fields)
  catalog (profit.SAMPLE_CATALOG) -> web/data/media.json (9 SKUs x 8 shots + hero, videos, logo, card)
                                   -> web/data/seo.json   (draft titles/descriptions/handles, not final)
Run: python3 tools/build_v87_data.py
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import profit as PF  # noqa: E402

STATUS = {"✅": "done", "🟡": "dev_test", "🔵": "decision_external", "⬜": "waiting"}
STATUS_TR = {"done": "Tamam", "dev_test": "Geliştirme/test", "decision_external": "Karar/harici yanıt", "waiting": "Bekliyor"}

# V8.7 notes. They never change the owner's status column; they only add evidence / next step.
V87 = {
    "A03": {"blocker": "UCI IPAT intake form closed; emails sent 18 Dec to San Diego, San Francisco and Akron clinics; awaiting replies.",
            "next": "Track replies; legal review not complete.", "date": "2026-12-18"},
    "B02": {"evidence": "V8.7 Catalog & Pricing: 9 reference SKUs (7 singles + 2 sets) with immutable source SKU.",
            "next": "Match against the real order list (B07)."},
    "B07": {"evidence": "V8.7 integration package: mapping + dry-run diff plan (local only).", "integration": "real_needed"},
    "B08": {"evidence": "Profit Lab: Pro plan on/off and +10/+20 % cost scenarios are editable examples.",
            "next": "Enter real invoices on Sunday 20 Dec (cost form).", "date": "2026-12-20"},
    "C04": {"evidence": "V8.7 media plan: 72 target shots, all status 'waiting' (no real photos yet)."},
    "C05": {"evidence": "V8.7 media plan: hero (2), 5 short video ideas, logo and Founders card shots."},
    "C09": {"evidence": "V8.6 Coming Soon delivered (local); visual approval pending."},
    "D03": {"evidence": "V8.7 card pool requires verified phone flag (mock) and one card per customer.", "integration": "real_needed"},
    "D04": {"blocker": "Lost/replacement/reactivation rules not signed: V8.7 leaves them as sample flows only."},
    "D07": {"evidence": "V8.7 Founders 100 synthetic pool: 7 states, release/flag, audit, parallel reservation test.",
            "next": "Real code generation, supplier hand-off and storage need separate approval (D06)."},
    "E06": {"blocker": "Point value and tier thresholds wait for the owner (Profit Lab shows the cost of each option)."},
    "E08": {"blocker": "Minimum basket, thresholds and monthly gift budget wait for the owner; V8.7 rule editor blocks demo approval until filled."},
    "E09": {"evidence": "V8.7 rule editor: budget/stock reservation is one conditional update (25 parallel calls -> exactly 10)."},
    "E10": {"evidence": "V8.7 member ops view: pending/available/reversed/lifetime on synthetic members via club.py."},
    "E12": {"evidence": "V8.7 owner panel: versioned drafts, approval queue, rollback, audit; activation button disabled."},
    "F01": {"evidence": "Profit Lab with editable costs and suggested prices (unapproved)."},
    "F02": {"evidence": "Profit Lab: 22 normal + 27 edge hand-calculated cases; $100/$102 and threshold scenarios.",
            "next": "Real invoices, logistics, ad and return costs on 20 Dec.", "date": "2026-12-20"},
    "F03": {"blocker": "Selfnamed insert / single parcel not confirmed; Profit Lab models 1 vs 2 shipments."},
    "F04": {"evidence": "V8.7 Inventory view (stock field per SKU, unknown stays unknown); no automatic fulfilment decision."},
    "F05": {"blocker": "First stock, reorder level and cash budget are owner decisions."},
    "G05": {"evidence": "V8.6 regressions still pass in V8.7 (see test results)."},
    "G06": {"evidence": "V8.7 panel: server-side roles, store isolation, hashed tokens, local-only bind, redacted audit."},
    "G07": {"evidence": "V8.7 integration package (plan only).", "integration": "real_needed"},
    "G10": {"evidence": "V8.6 tag kept; V8.7 on its own branch; rollback notes in package."},
    "H01": {"evidence": "V8.7 SEO drafts for 9 products + 2 collections (not final)."},
    "H02": {"evidence": "V8.7 Google checklist from official docs; mock analytics debugger.", "integration": "real_needed"},
    "H03": {"evidence": "V8.7 14-day pre-launch social plan (drafts)."},
}
REAL = {"A02", "A03", "A04", "B01", "B03", "B05", "B06", "B07", "B08", "D05", "D06", "D08", "G04", "G07", "G08", "G09",
        "H02", "H03", "H05", "H06"}


def responsible(owner_field):
    head = owner_field.split(";")[0]
    return [n for n in ("Arda", "Claude", "Optik", "Selfnamed", "uzman", "tedarikçi") if n.lower() in head.lower()] or [head.strip()]


def launch():
    rows, section = [], None
    for line in open(os.path.join(HERE, "fixtures", "master_list_rev16.md"), encoding="utf-8"):
        h = re.match(r"^### ([A-H]) — (.+)", line)
        if h:
            section = h.group(2).strip()
            continue
        m = re.match(r"^\| ([A-H]\d\d) \| (\S+) \| (P\d) \| (.+?) \| (.+?) \|\s*$", line)
        if not m:
            continue
        i, st, pr, task, own = m.groups()
        status = STATUS.get(st, "waiting")
        note = V87.get(i, {})
        rows.append({"id": i, "section": section, "status": status, "status_tr": STATUS_TR[status], "priority": pr,
                     "task": task, "owner_evidence": own, "responsible": responsible(own),
                     "integration": note.get("integration", "real_needed" if i in REAL else "local"),
                     "v87_evidence": note.get("evidence"), "blocker": note.get("blocker"), "next_step": note.get("next"),
                     "date": note.get("date"), "decision": "pending" if status == "decision_external" else None})
    assert len(rows) == 73 and len({r["id"] for r in rows}) == 73, len(rows)
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    sunday = {
        "title": "Sunday 20 Dec decision meeting: real cost data form",
        "note": "Unknown stays empty and marked 'decision pending'. The Sunday decision is recorded separately.",
        "skus": [{"sku": s, "supplier_name": n, "kind": k, "old_scenario_cost": c, "suggested_price": p,
                  "invoice_cost": None, "packaging": None, "shipping_to_us": None, "invoice_ref": None,
                  "status": "decision_pending"} for s, n, k, c, p in PF.SAMPLE_CATALOG],
        "questions": [
            {"id": "founders_threshold", "q": "Founders $100: net product after discounts, excluding tax and shipping?", "ref": "D01/D04"},
            {"id": "point_value", "q": "Point value options to compare: none yet / 100 pts = $1 / 100 pts = $2 (old proposal)", "ref": "E06"},
            {"id": "gift_levels", "q": "Gift levels: number of levels, minimum basket, monthly budget, stock per level, shipping", "ref": "E08/F09/F10"},
            {"id": "card_quotes", "q": "Card supplier quotes: total landed cost per card for 100 (with print, freight, duties)", "ref": "D05"},
            {"id": "samples_brand", "q": "Product samples received and brand/name approval", "ref": "B03/B05"},
            {"id": "pro_plan", "q": "Selfnamed Pro plan yes/no; payment fee contract (example 2.9% + $0.30)", "ref": "B08"},
        ],
    }
    monday = {
        "title": "Monday 21 Dec technical readiness",
        "gates": [
            {"gate": "V8.6 audit fixes and old regressions", "state": "local tests pass", "needs": "independent re-test"},
            {"gate": "V8.7 owner panel + Profit Lab", "state": "local demo + tests", "needs": "owner review"},
            {"gate": "Independent audit of V8.7 package", "state": "package ready", "needs": "auditor"},
            {"gate": "Unpublished Shopify staging theme", "state": "not started", "needs": "Arda's separate approval + access"},
            {"gate": "Selfnamed mapping test", "state": "not started", "needs": "Arda's approval; no live product change"},
            {"gate": "Publish", "state": "closed", "needs": "Arda's explicit publish approval (H06). Test publish is not real publish."},
        ],
        "p0_open": [r["id"] for r in rows if r["priority"] == "P0" and r["status"] != "done"],
    }
    return {"source": "ARDORA master list rev 1.6 (in the V8.6 plan); IDs and owner status unchanged",
            "counts": counts, "items": rows, "sunday": sunday, "monday": monday,
            "warning": "Counts are work items, not a production-readiness percentage."}


SINGLE_SHOTS = [
    ("front", "Front, straight on", "soft box 45°, even", "Soft Ivory seamless", "none", "2000x2500 (4:5)", "P0"),
    ("back", "Back label readable", "even, no glare", "Soft Ivory seamless", "none", "2000x2500 (4:5)", "P0"),
    ("box", "Retail box + bottle", "soft box 45°", "Soft Ivory seamless", "none", "2000x2500 (4:5)", "P0"),
    ("pack_detail", "Packaging / closure detail (macro)", "raking light", "Warm Stone", "none", "2000x2000 (1:1)", "P1"),
    ("texture", "Real product texture swatch", "diffused top light", "Obsidian or glass", "glass slab", "2000x2000 (1:1)", "P0"),
    ("in_use", "Application on skin (hands)", "window light", "neutral", "hand model, consent form", "2000x2500 (4:5)", "P1"),
    ("lifestyle", "Ritual scene", "warm morning light", "stone / linen", "towel, tray (no medical props)", "2400x1600 (3:2)", "P1"),
    ("extra", "Size reference in hand or shelf", "even", "Soft Ivory", "hand", "2000x2500 (4:5)", "P2"),
]
SET_SHOTS = [
    ("front", "Set closed, front", "soft box 45°", "Soft Ivory seamless", "none", "2000x2500 (4:5)", "P0"),
    ("contents", "Real contents laid out (only what is in the box)", "even", "Soft Ivory seamless", "none", "2400x1600 (3:2)", "P0"),
    ("box", "Box opened", "soft box", "Soft Ivory", "none", "2000x2500 (4:5)", "P0"),
    ("pack_detail", "Insert / closure detail", "raking light", "Warm Stone", "none", "2000x2000 (1:1)", "P1"),
    ("back", "Back of box (contents and warnings readable)", "even, no glare", "Soft Ivory", "none", "2000x2500 (4:5)", "P0"),
    ("lifestyle", "Gift moment", "warm light", "stone / linen", "ribbon (no fake contents)", "2400x1600 (3:2)", "P1"),
    ("texture", "N/A: textures are shot on the single SKUs", None, None, None, None, "N/A"),
    ("in_use", "N/A: in-use shots come from the single SKUs", None, None, None, None, "N/A"),
]


def media():
    shots = []
    for sku, name, kind, _, _ in PF.SAMPLE_CATALOG:
        for key, angle, light, bg, prop, size, pri in (SET_SHOTS if kind == "set" else SINGLE_SHOTS):
            na = pri == "N/A"
            shots.append({"sku": sku, "supplier_name": name, "kind": kind, "asset": f"ardora-{sku.lower()}-{key}",
                          "angle": angle, "light": light, "background": bg, "model_prop": prop, "size": size,
                          "web_formats": None if na else "AVIF + WebP (JPEG fallback), lazy-loaded below the fold",
                          "priority": pri, "status": "n/a" if na else "waiting", "source_approval": None if na else "pending",
                          "alt_text_draft": None if na else f"{name} — {angle.lower()}"})
    extra = [
        {"asset": "ardora-hero-landscape", "what": "Hero, horizontal 16:9 (2880x1620)", "priority": "P0", "status": "waiting"},
        {"asset": "ardora-hero-portrait", "what": "Hero, vertical 4:5 alternative for mobile (1600x2000)", "priority": "P0", "status": "waiting"},
        {"asset": "video-texture", "what": "6-8 s macro texture loop (no sound needed)", "priority": "P1", "status": "waiting"},
        {"asset": "video-ritual", "what": "15 s morning ritual with 3 products", "priority": "P1", "status": "waiting"},
        {"asset": "video-set-unboxing", "what": "10 s set / box opening, real contents only", "priority": "P1", "status": "waiting"},
        {"asset": "video-founders-card", "what": "8 s Founders metal card light sweep (after sample approval, D06)", "priority": "P2", "status": "waiting"},
        {"asset": "video-brand", "what": "6 s logo reveal for social (original or licensed music only)", "priority": "P2", "status": "waiting"},
        {"asset": "logo-shots", "what": "Logo on packaging, gold foil detail", "priority": "P1", "status": "waiting"},
        {"asset": "founders-card-front-back", "what": "Card front/back, code area masked, no real code visible", "priority": "P1", "status": "waiting"},
    ]
    checklist = [
        "Shoot only real samples with final labels; never invent a label, INCI list or product effect.",
        "Mockups are marked 'demo mockup' and never used in the live catalog.",
        "Sets: show only the real contents; do not assume the Gift Box contains the eye cream.",
        "Customer-facing captions never mention 3D printing, handwritten notes, hand packing or free shipping (F06).",
        "Model release / consent form for hands or faces; music and video licences recorded (see MUZIK_LISANS_KAYDI).",
        "Colour check against Obsidian / Champagne Gold / Soft Ivory; no colour-coded rarity.",
        "Export AVIF + WebP, max 300 KB per image on mobile, width/height set, lazy loading below the fold.",
        "Alt text describes the product and angle, no claims.",
    ]
    targets = [s for s in shots if s["status"] != "n/a"]
    return {"target_photo_slots": len(shots), "applicable": len(targets), "na": len(shots) - len(targets),
            "shots": shots, "extra": extra, "checklist": checklist,
            "status_rule": "Nothing is 'done' until a real, approved file exists."}


def _trim(text, n):
    if len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0].rstrip(",.;") + "…"


def seo():
    items = []
    for sku, name, kind, _, _ in PF.SAMPLE_CATALOG:
        handle = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        items.append({
            "sku": sku, "supplier_name": name, "handle_draft": handle, "url_draft": f"/products/{handle}",
            "title_draft": f"{name} | Ardora Wellness"[:60],
            "meta_description_draft": _trim(f"{name} from Ardora Wellness for a simple daily skincare ritual. "
                                            "Ingredients, size and directions follow the final product label.", 155),
            "status": "draft — final product name, label and price not approved",
            "structured_data": "Product JSON-LD only after price and availability are verified (no Offer before that)",
        })
    collections = [
        {"handle_draft": "signature-collection", "title_draft": "Our Signature Collection | Ardora Wellness",
         "meta_description_draft": "Ardora Wellness skincare essentials for a daily ritual. Product details follow the final labels."},
        {"handle_draft": "ritual-sets", "title_draft": "Ritual Sets | Ardora Wellness",
         "meta_description_draft": "Ardora Wellness sets. Each set lists its real contents from the product label."},
    ]
    return {"products": items, "collections": collections,
            "technical": ["Shopify generates sitemap.xml and robots.txt; keep store password/noindex until launch approval.",
                          "Canonical: one URL per product (/products/handle); collection-scoped URLs canonicalise to it.",
                          "No Merchant Center feed or Offer markup until price, stock and shipping are verified.",
                          "Do not touch the real store or Google settings without Arda's approval."]}


def main():
    out = os.path.join(HERE, "web", "data")
    os.makedirs(out, exist_ok=True)
    for name, fn in (("launch.json", launch), ("media.json", media), ("seo.json", seo)):
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            json.dump(fn(), f, ensure_ascii=False, indent=1)
        print("wrote", name)


if __name__ == "__main__":
    main()
