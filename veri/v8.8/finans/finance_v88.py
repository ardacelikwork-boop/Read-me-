"""V8.8 finance prep: uses the V8.7 Profit Lab engine (profit.py) unchanged.
Usage: python3 -I finance_v88.py <server_dir> <out_dir>
Every number is tagged with a source class: GERCEK (verified, with source), SAHIP (owner-stated, not invoiced),
TASLAK (draft/unapproved), KARAR (a budget choice, not a cost), VARSAYIM (assumption), EKSIK (missing -> not invented)."""
import sys, json, csv, importlib.util, os
srv, out = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("profit", os.path.join(srv, "profit.py"))
profit = importlib.util.module_from_spec(spec); spec.loader.exec_module(profit)
cat = profit.sample_catalog()
BASE = {"payment_pct": "2.9", "payment_fixed": "0.30", "shipping_cost_per_shipment": "10.15", "target_pct": "30"}

def calc(skus, extra=None):
    o = profit.order_from(skus, cat, dict(BASE, **(extra or {})))
    return profit.calculate(o)

def c(r, k):  # cents -> float
    return r[k] / 100 if isinstance(r[k], int) else r[k]

rows = []
baskets = [("Tek ürün: Facial Wash $32", ["S0102"]), ("İki ürün $66", ["S0102", "A5848"]),
           ("Üçlü ritüel $102", ["S0102", "A5848", "A5857"]), ("Gift Box $89", ["S0143"]), ("Routine Duo $55", ["S0012"])]
per_order = {}
for name, skus in baskets:
    r = calc(skus)
    vc = r["variable_costs"]
    row = {"sepet": name, "gelir": c(r, "revenue"), "urun_maliyeti_TASLAK": vc["product_cost"] / 100,
           "odeme_komisyonu_GERCEK_oran": vc["payment_fee"] / 100, "kargo_SAHIP": vc["shipping_cost"] / 100,
           "ambalaj_EKSIK": "", "hediye_EKSIK": "", "founders_karti_EKSIK": "", "reklam_CAC_haric": 0,
           "katki": c(r, "contribution"), "katki_marji_pct": r["margin_pct"], "durum": r["status"],
           "founders_esigi": r["founders_threshold_met"]}
    rows.append(row); per_order[name] = r
with open(os.path.join(out, "siparis-basina-katki.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

# Founders 10% next-order analysis
fr = []
for name, skus in baskets:
    full = calc(skus); disc = calc(skus, {"order_discount": {"kind": "pct", "value": "10"}})
    cf, cd = full["contribution"], disc["contribution"]
    loss = cf - cd
    be = None if cf <= 0 else round(100 * loss / cf, 1)
    fr.append({"ikinci_siparis_sepeti": name, "katki_indirimsiz": cf / 100, "katki_10pct_indirimle": cd / 100,
               "indirim_tutari": disc["discount"] / 100, "siparis_basina_kar_kaybi": loss / 100,
               "marj_indirimsiz_pct": full["margin_pct"], "marj_indirimli_pct": disc["margin_pct"],
               "basabas_ek_siparis_orani_pct": be,
               "100_kart_tam_kullanim_azami_kayip": round(loss * 100 / 100, 2)})
with open(os.path.join(out, "founders-10-indirim-analizi.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(fr[0])); w.writeheader(); w.writerows(fr)

# Launch budgets (90 days)
trio_cost = 48.10 + 10.15  # draft product cost + owner shipping example per seeding kit
B = {
 "Ekonomik": {"reklam_90g_KARAR": 450, "seeding_kit_adet_KARAR": 5, "selfnamed_pro": False, "shopify_aylik": 39},
 "Dengeli": {"reklam_90g_KARAR": 1350, "seeding_kit_adet_KARAR": 15, "selfnamed_pro": False, "shopify_aylik": 39},
 "Güçlü": {"reklam_90g_KARAR": 3600, "seeding_kit_adet_KARAR": 30, "selfnamed_pro": True, "shopify_aylik": 39},
}
br = []
for k, b in B.items():
    shopify = 3 * b["shopify_aylik"]; pro = 3 * 34 if b["selfnamed_pro"] else 0
    seed = round(b["seeding_kit_adet_KARAR"] * trio_cost, 2)
    known = shopify + pro + b["reklam_90g_KARAR"] + seed
    br.append({"butce": k, "shopify_basic_3ay_GERCEK": shopify, "selfnamed_pro_3ay_SAHIP": pro,
               "eposta_shopify_messaging_GERCEK": 0, "reklam_90g_KARAR": b["reklam_90g_KARAR"],
               "creator_seeding_TASLAK": seed, "numune_ve_cekim_EKSIK": "", "founders_kart_100_EKSIK": "",
               "hediye_stogu_EKSIK": "", "ambalaj_EKSIK": "", "bilinen_toplam": round(known, 2),
               "yedek_10pct": round(known * 0.10, 2), "bilinen_toplam_yedekli": round(known * 1.10, 2)})
with open(os.path.join(out, "lansman-butceleri.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(br[0])); w.writeheader(); w.writerows(br)

# Funnel scenarios for 30/60/90 targets (all VARSAYIM except budget)
S = {
 "Muhafazakâr": {"butce": "Ekonomik", "cpc": 1.50, "cr": 0.8, "aov_sepet": "İki ürün $66", "organik_oturum_ay": 300, "tekrar_pct": 5},
 "Temel": {"butce": "Dengeli", "cpc": 1.20, "cr": 1.3, "aov_sepet": "İki ürün $66", "organik_oturum_ay": 800, "tekrar_pct": 10},
 "İddialı": {"butce": "Güçlü", "cpc": 1.10, "cr": 1.6, "aov_sepet": "Üçlü ritüel $102", "organik_oturum_ay": 1200, "tekrar_pct": 12},
}
gr = []
for name, s in S.items():
    ad = B[s["butce"]]["reklam_90g_KARAR"]
    r = per_order[s["aov_sepet"]]
    aov, contrib = r["revenue"] / 100, r["contribution"] / 100
    for day, share in ((30, 1 / 3), (60, 2 / 3), (90, 1.0)):
        paid_sessions = ad * share / s["cpc"]; org = s["organik_oturum_ay"] * day / 30
        orders = (paid_sessions + org) * s["cr"] / 100
        orders = int(orders * (1 + s["tekrar_pct"] / 100))
        spend = ad * share
        cac = round(spend / orders, 2) if orders else None
        gr.append({"senaryo": name, "gun": day, "butce": s["butce"], "reklam_harcamasi": round(spend, 2),
                   "cpc_VARSAYIM": s["cpc"], "donusum_pct_VARSAYIM": s["cr"], "organik_oturum_VARSAYIM": int(org),
                   "toplam_oturum": int(paid_sessions + org), "siparis_tahmini": orders, "ort_siparis_tutari": aov,
                   "katki_siparis_basina_CAC_oncesi": contrib, "harmanlanmis_CAC": cac,
                   "katki_toplam_reklam_sonrasi": round(orders * contrib - spend, 2), "sabit_ve_seeding_sonrasi": round(orders * contrib - spend - (B[s["butce"]]["shopify_aylik"] * day / 30) - (34 * day / 30 if B[s["butce"]]["selfnamed_pro"] else 0) - B[s["butce"]]["seeding_kit_adet_KARAR"] * trio_cost * min(1, day / 30), 2), "tekrar_pct_VARSAYIM": s["tekrar_pct"]})
with open(os.path.join(out, "hedef-senaryo-hunisi.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(gr[0])); w.writeheader(); w.writerows(gr)

# min basket for a gift at 30% target (draft cost ratio of trio)
ratio = round(100 * 48.10 / 102, 2)
mb = {g: profit.min_basket_for_gift(str(g), str(ratio)) for g in (0, 3, 5, 8, 10)}
json.dump({"per_order": rows, "founders": fr, "budgets": br, "funnel": gr, "min_basket_for_gift": mb,
           "cost_ratio_pct_trio_draft": ratio}, open(os.path.join(out, "finans-v88.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps({"min_basket": mb, "founders": fr, "budgets": br}, ensure_ascii=False, indent=1))
for g in gr: print(g["senaryo"], g["gun"], g["toplam_oturum"], g["siparis_tahmini"], g["harmanlanmis_CAC"], g["katki_toplam_reklam_sonrasi"], g["sabit_ve_seeding_sonrasi"])
