#!/usr/bin/env python3
"""Ardora V9.1: builds the SEO, redirect and Merchant Center DRAFT files from the V5 catalog, then checks them.
Nothing is uploaded anywhere.   python3 build_google.py CATALOG.json OUT_DIR   (exit 1 when a check fails)"""
import csv, json, re, sys
from pathlib import Path

BRAND = 'Ardora Wellness'
DOMAIN = 'https://DOMAIN-NOT-SET'
S = ' | ' + BRAND

HOME = {'': ('Ardora Wellness | Everyday Skincare Rituals', 'Skincare rituals from Ardora Wellness: a considered collection of cleansers, serums, creams and sets for quiet mornings and evenings.')}
PRODUCTS = {
 'radiant-glow-facial-wash': ('Radiant Glow Facial Wash, 145 ml', 'A light mousse cleanser with aloe leaf juice and blackberry fruit extract. Lifts away impurities and make-up while skin stays comfortable. 145 ml.'),
 'peptide-anti-aging-serum': ('Peptide Anti-Aging Serum, 30 ml', 'A smoothing face serum with 2% Hexapeptide-11 and hyaluronic acid, for plumper-looking skin and the look of fewer fine lines. 30 ml.'),
 'vitamin-c-serum': ('Vitamin C Serum with Ferulic Acid', 'A lightweight morning serum with 2% natural vitamin C and 1% ferulic acid, for a brighter, more even-looking tone. 30 ml.'),
 'double-hydration-boost-gel-ha': ('Hyaluronic Acid Hydration Gel', 'Double Hydration Boost Gel + HA: a fresh gel with multi-molecular hyaluronic acid, aloe and white tea extract that helps hold moisture in. 30 ml.'),
 'peptide-ageless-am-pm-cream': ('Peptide Ageless AM/PM Cream, 50 ml', 'One peptide face cream for morning and night, with hyaluronic acid and vitamins C and E. Balanced hydration and a smoother look. 50 ml.'),
 'brightening-eye-cream': ('Brightening Eye Cream, 15 ml', 'An eye cream with horse chestnut, grape leaf and ginkgo extracts, for a rested, refreshed look around the eyes. 15 ml.'),
 'pigment-perfecting-serum': ('Alpha-Arbutin Pigment Serum', 'Pigment Perfecting Serum: a lightweight alpha-arbutin serum that targets the look of dark spots for a more even-looking tone. 30 ml.'),
 'anti-age-peptide-gift-box': ('Anti-Age Peptide Gift Box', 'A complete peptide ritual in one box: Peptide Anti-Aging Serum 30 ml, Peptide Ageless AM/PM Cream 50 ml and Peptide Age-Defying Eye Cream 15 ml.'),
 'dark-spot-routine-duo': ('Dark Spot Routine Duo', 'Two serums, one brightening ritual: Vitamin C Serum 30 ml and Pigment Perfecting Serum 30 ml, for a more even-looking tone.'),
}
COLLECTIONS = {
 'all': ('Shop All Skincare', 'Shop the full Ardora Wellness skincare range: cleanser, serums, moisturizer, eye care and ritual sets for morning and evening.'),
 'signature': ('Signature Skincare Collection', 'The Ardora Wellness Signature Collection: the skincare essentials chosen to begin a simple morning and evening ritual.'),
 'sets': ('Skincare Sets and Gift Boxes', 'Skincare sets from Ardora Wellness: a peptide gift box and a serum duo, each put together as one complete ritual.'),
 'cleansers': ('Face Cleansers', 'Face cleansers from Ardora Wellness. Start every ritual with a light mousse that lifts away impurities and make-up.'),
 'serums': ('Face Serums', 'Face serums from Ardora Wellness with vitamin C, peptides and alpha-arbutin. Compare textures, key ingredients and when to use each one.'),
 'moisturizers': ('Face Moisturizers', 'Face moisturizers from Ardora Wellness for morning and night, with peptides, hyaluronic acid and vitamins C and E.'),
 'eye-care': ('Eye Creams', 'Eye care from Ardora Wellness: creams with plant extracts and hyaluronic acid for a rested, refreshed look around the eyes.'),
 'concern-fine-lines': ('Skincare for the Look of Fine Lines', 'Peptide serums, creams and sets from Ardora Wellness, chosen for smoother-looking skin and the look of fewer fine lines.'),
 'concern-dark-spots': ('Skincare for Uneven-Looking Tone', 'Vitamin C and alpha-arbutin skincare from Ardora Wellness, chosen for the look of dark spots and a more even-looking tone.'),
 'concern-hydration': ('Hydrating Skincare', 'Hydrating skincare from Ardora Wellness with hyaluronic acid, aloe and sodium PCA, for skin that looks and feels comfortable.'),
 'concern-eye-area': ('Skincare for the Eye Area', 'Ardora Wellness care for the delicate eye area, for a rested and refreshed look, morning and evening.'),
}
PAGES = {
 'our-story': ('Our Story', 'The story behind Ardora Wellness, and why we believe a few quiet minutes of skincare can make every day a ritual.'),
 'about': ('About Us', 'About Ardora Wellness: who we are, how we choose our formulas, and what you can expect from every order.'),
 'contact': ('Contact Us', 'Contact Ardora Wellness with a question about a product, an order or your membership. We are here to help.'),
 'faq': ('Frequently Asked Questions', 'Answers about Ardora Wellness products, orders, shipping, returns, membership and rewards, all in one place.'),
 'ingredients': ('Skincare Ingredients Guide', 'A plain-language guide to the key ingredients in Ardora Wellness skincare: peptides, vitamin C, hyaluronic acid, alpha-arbutin and more.'),
 'ritual-guide': ('Morning and Evening Ritual Guide', 'Build a simple morning and evening skincare ritual with Ardora Wellness: which product comes first, and when to use it.'),
 'founders-100': ('Founders 100', 'Founders 100 by Ardora Wellness: one hundred numbered founding memberships. See how to qualify and what is included.'),
 'gift-atelier': ('Gift Atelier', 'The Gift Atelier by Ardora Wellness: skincare sets and gift ideas for someone who deserves a quiet moment of care.'),
 'rewards': ('Rewards', 'How Ardora Wellness rewards work: earn points on eligible orders and use them toward a future skincare ritual.'),
 'shipping': ('Shipping', 'Ardora Wellness shipping information: where we ship, how rates work and how to follow your order.'),
 'returns': ('Returns', 'How returns work at Ardora Wellness: what can be returned, how to start a return and how refunds are handled.'),
 'journal': ('Journal', 'The Ardora Wellness Journal: skincare ritual ideas, ingredient notes and simple guides for morning and evening.'),
 'support': ('Customer Support', 'Get help from Ardora Wellness with an order, a return, a product question or your member account.'),
 'legal': ('Legal Information', 'Ardora Wellness legal information: terms of service, privacy, refund policy and program terms.'),
 'orange-county': ('Skincare in Orange County, CA', 'Ardora Wellness skincare in Orange County, California. See which local delivery options are open and shop the full range online.'),
}
NOINDEX_PAGES = {'saved': 'Saved', 'activate-card': 'Activate Card', 'founders-card': 'Founders Card', 'track-order': 'Track Order'}

# Taxonomy IDs and names checked against Shopify's own copy of the Google taxonomy (2021-09-21).
GCAT = {'Cleanser': (2526, 'Facial Cleansers'), 'Serum': (2592, 'Lotion & Moisturizer'), 'Treatment': (2592, 'Lotion & Moisturizer'),
        'Moisturizer': (2592, 'Lotion & Moisturizer'), 'Eye Care': (2592, 'Lotion & Moisturizer'), 'Set': (567, '')}
GSETS = {'anti-age-peptide-gift-box': (7429, 'Anti-Aging Skin Care Kits')}
GBASE = 'Health & Beauty > Personal Care > Cosmetics > Skin Care'

REDIRECTS = [
 ('/collections/signature-collection', '/collections/signature', 'V8.7 draft handle'),
 ('/collections/ritual-sets', '/collections/sets', 'V8.7 draft handle'),
 ('/collections/gift-sets', '/collections/sets', 'common guess'),
 ('/collections/best-sellers', '/collections/signature', 'no sales data, so there is no best seller page'),
 ('/collections/cleanser', '/collections/cleansers', 'singular'),
 ('/collections/serum', '/collections/serums', 'singular'),
 ('/collections/moisturizer', '/collections/moisturizers', 'singular'),
 ('/collections/eye-cream', '/collections/eye-care', 'common guess'),
 ('/pages/story', '/pages/our-story', 'template name'),
 ('/pages/about-us', '/pages/about', 'Shopify default handle'),
 ('/pages/contact-us', '/pages/contact', 'common guess'),
 ('/pages/founders', '/pages/founders-100', 'short link'),
 ('/pages/faqs', '/pages/faq', 'common guess'),
 ('/pages/ingredients-guide', '/pages/ingredients', 'common guess'),
 ('/pages/shipping-policy', '/pages/shipping', 'common guess'),
 ('/pages/return-policy', '/pages/returns', 'common guess'),
 ('/products/peptide-age-defying-eye-cream', '/products/anti-age-peptide-gift-box', 'sold only inside the gift box'),
]

BANNED = re.compile(r"\b(cure|treats?|heals?|eczema|acne|dermatolog|clinical|fda|medical|made in|best[- ]?sell|guarantee|free shipping|3d|handwritten|hand[- ]pack|#1|miracle|organic|natural(?! vitamin c))", re.I)
errors, blockers = [], []


def write(path, head, rows, delim=','):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, delimiter=delim, lineterminator='\n'); w.writerow(head); w.writerows(rows)


def main(catalog, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    sold = [p for p in json.load(open(catalog, encoding='utf-8')) if p.get('price_usd')]
    if {p['handle'] for p in sold} != set(PRODUCTS): errors.append('SEO texts and sold products do not match')
    rows, seo, seen = [], {}, {}
    for kind, group, base in (('home', HOME, '/'), ('product', PRODUCTS, '/products/'), ('collection', COLLECTIONS, '/collections/'), ('page', PAGES, '/pages/')):
        for h, (t, d) in group.items():
            title, url = (t if kind == 'home' else t + S), base + h
            if len(title) > 60: errors.append(f'{url}: title {len(title)} > 60')
            if not 70 <= len(d) <= 155: errors.append(f'{url}: description {len(d)} not in 70-155')
            for text in (title, d):
                if text in seen: errors.append(f'{url}: same text as {seen[text]}')
                seen[text] = url
                if BANNED.search(text): errors.append(f'{url}: unapproved wording: {BANNED.search(text).group()}')
            seo[url] = {'title': title, 'description': d}
            rows.append([kind, h, url, title, len(title), d, len(d), 'DRAFT: owner approval needed'])
    write(out / 'seo-metinleri.csv', ['type', 'handle', 'url', 'seo_title', 'title_length', 'meta_description', 'description_length', 'status'], rows)
    (out / 'seo.json').write_text(json.dumps(seo, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')

    src = [r[0] for r in REDIRECTS]
    known = set(seo)
    for a, b, _ in REDIRECTS:
        if b not in known: errors.append(f'redirect target missing: {b}')
        if a in known: errors.append(f'redirect hides a real page: {a}')
        if b in src: errors.append(f'redirect chain: {a} > {b}')
    if len(src) != len(set(src)): errors.append('duplicate redirect')
    write(out / 'yonlendirmeler.csv', ['Redirect from', 'Redirect to'], [r[:2] for r in REDIRECTS])
    write(out / 'yonlendirmeler-aciklama.csv', ['from', 'to', 'why'], REDIRECTS)

    head = ['id', 'title', 'description', 'link', 'image_link', 'availability', 'price', 'condition', 'brand', 'gtin', 'mpn', 'google_product_category', 'product_type', 'is_bundle', 'shipping_label', 'ardora_draft_status']
    feed = []
    for p in sold:
        c = GSETS.get(p['handle']) or GCAT[p['type']]
        path = GBASE + (' > ' + c[1] if c[1] else '')
        desc = ' '.join(p['body'])
        row = [p['selfnamed_sku'], f"{BRAND} {p['title']}, {p['size'].split(' / ')[0]}", desc, f"{DOMAIN}/products/{p['handle']}", '', '', f"{p['price_usd']:.2f} USD", 'new', BRAND, '', p['selfnamed_sku'], path, f"Skincare > {p['type']}", 'yes' if p['type'] == 'Set' else 'no', 'standard', 'DRAFT: DO NOT UPLOAD (temporary price)']
        feed.append(row)
        if len(row[0]) > 50 or len(row[1]) > 150 or len(desc) > 5000: errors.append(f"{p['handle']}: feed length limit")
        for label, bad in (('real domain', DOMAIN in row[3]), ('product photo (500x500 or larger)', not row[4]), ('stock status', not row[5]), ('final price', True), ('GTIN or confirmed MPN', not row[9])):
            if bad: blockers.append(f"{p['handle']}: {label}")
    if len({r[0] for r in feed}) != len(feed): errors.append('duplicate feed id')
    write(out / 'merchant-center-TASLAK-YUKLEMEYIN.tsv', head, feed, '\t')
    kinds = sorted({b.split(': ')[1] for b in blockers})
    res = {'seo_rows': len(rows), 'redirects': len(REDIRECTS), 'feed_products': len(feed), 'format_errors': errors, 'feed_ready_to_upload': not blockers, 'feed_missing_for_every_product': kinds}
    (out / 'kontrol-sonucu.json').write_text(json.dumps(res, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(res, indent=1)); return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:3]))
