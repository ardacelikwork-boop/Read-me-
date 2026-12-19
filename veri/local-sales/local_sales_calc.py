"""Ardora Orange County local sales - unit economics (draft).

Run:  python3 local_sales_calc.py   (writes CSV files next to this script)

All money is handled in integer cents with half-away-from-zero rounding.
Every input is labelled: GERCEK (verified public price, source in the reports),
TASLAK (draft Ardora number, not invoice-backed), VARSAYIM (assumption).
Sales tax is excluded: it is collected from the customer and paid to CDTFA.
"""
import csv
import os
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__))


def c(x):
    """dollars (str/float/Decimal) -> int cents, half away from zero"""
    return int((Decimal(str(x)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def d(cents):
    return f"{cents / 100:.2f}"


# ---------- inputs ----------
PRODUCTS = {  # sku: (name, draft price $, draft Selfnamed cost $)   both TASLAK
    "A5857": ("Vitamin C Serum", 36, 16.60),
    "A5861": ("Double Hydration Boost Gel + HA", 32, 14.10),
    "S0024": ("Peptide Ageless AM/PM Cream", 34, 14.60),
    "A5848": ("Peptide Anti-Aging Serum", 34, 15.80),
    "S0102": ("Radiant Glow Facial Wash", 32, 15.70),
}
INBOUND_FREIGHT_PER_UNIT = c(1.50)      # VARSAYIM: Charlotte -> OC bulk box, per unit
PACKAGING_PER_LOCAL_ORDER = c(1.50)     # VARSAYIM: bag + tissue + card
ONLINE_FEE = (Decimal("0.029"), c(0.30))  # GERCEK Shopify Basic online card rate
POS_FEE = (Decimal("0.026"), c(0.10))     # GERCEK Shopify Basic in-person rate
SELFNAMED_SHIP = c(10.15)                # SAHIP plan example (V8.8), dropship order
MILEAGE = Decimal("0.725")               # GERCEK IRS 2026 business rate $/mile

BASKETS = {  # name: list of skus
    "Tek urun (Peptide Serum)": ["A5848"],
    "Iki urun (Vit C + Gel)": ["A5857", "A5861"],
    "Uclu rituel (Vit C + Gel + Cream)": ["A5857", "A5861", "S0024"],
}

# delivery cost to Ardora per order, by distance band (one-way miles from stock)
DELIVERY = {
    "Musteri teslim alma (pickup)": {"0-5": 0, "5-8": 0, "8-11": 0},
    # round trip = 2x one-way upper-mid; owner time NOT costed (see report)
    "Elden teslim (kendi araci, IRS 72.5c/mil)": {
        "0-5": c(MILEAGE * 8), "5-8": c(MILEAGE * 13), "8-11": c(MILEAGE * 19)},
    # GERCEK: Uber Direct Shopify order form (US, mod. 11/25/2025) + $3 California surcharge.
    # Dashboard/API price for our account may differ (VARSAYIM that it is similar).
    "Uber Direct (Shopify tarife + CA $3)": {"0-5": c(13), "5-8": c(15), "8-11": c(17)},
    # GERCEK: DoorDash Drive developer docs: $9.75 <=5 mi, +$0.75/mi to 15 mi
    "DoorDash Drive (gelistirici tarifesi)": {
        "0-5": c(9.75), "5-8": c(9.75 + 0.75 * 3), "8-11": c(9.75 + 0.75 * 6)},
    # Online order shipped by Selfnamed (reference line)
    "Referans: Selfnamed online kargo": {"0-5": SELFNAMED_SHIP, "5-8": SELFNAMED_SHIP, "8-11": SELFNAMED_SHIP},
}


def fee(amount_cents, kind):
    pct, fixed = ONLINE_FEE if kind == "online" else POS_FEE
    return int((Decimal(amount_cents) * pct).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) + fixed


def landed(sku, discount):
    _, _, cost = PRODUCTS[sku]
    return int((Decimal(c(cost)) * (1 - Decimal(str(discount)))).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP)) + INBOUND_FREIGHT_PER_UNIT


def contribution(skus, method, band, discount=0.0, fee_charged=0):
    price = sum(c(PRODUCTS[s][1]) for s in skus)
    selfnamed = method.startswith("Referans")
    if selfnamed:  # dropship: no local landed cost, no inbound freight, no local packaging
        goods = sum(c(PRODUCTS[s][2]) for s in skus)
        pack = 0
    else:
        goods = sum(landed(s, discount) for s in skus)
        pack = PACKAGING_PER_LOCAL_ORDER
    kind = "pos" if method.startswith("Musteri") else "online"
    pay = fee(price + fee_charged, kind)
    deliv = DELIVERY[method][band]
    contrib = price + fee_charged - goods - pay - pack - deliv
    return price, goods, pay, pack, deliv, contrib


def write(name, header, rows):
    with open(os.path.join(HERE, name), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main():
    # 1) delivery cost table
    write("teslimat-maliyeti.csv", ["yontem", "0-5 mil", "5-8 mil", "8-11 mil"],
          [[m] + [d(v[b]) for b in ("0-5", "5-8", "8-11")] for m, v in DELIVERY.items()])

    # 2) contribution per order, 0-5 mi band, discount 0% and 20%
    rows = []
    for disc in (0.0, 0.20):
        for bname, skus in BASKETS.items():
            for m in DELIVERY:
                for band in ("0-5", "8-11"):
                    p, g, pay, pack, dl, k = contribution(skus, m, band, disc)
                    rows.append([f"{int(disc*100)}%", bname, m, band, d(p), d(g), d(pay), d(pack), d(dl), d(k),
                                 f"{k / p * 100:.1f}"])
    write("yerel-siparis-katki.csv",
          ["toplu_indirim_VARSAYIM", "sepet", "teslimat", "mesafe_mil", "gelir", "urun_maliyeti_inis",
           "odeme_komisyonu", "ambalaj", "teslimat_maliyeti", "katki", "katki_marji_pct"], rows)

    # 3) minimum profitable basket per method (0% discount, hero-set average cost ratio)
    hero = BASKETS["Uclu rituel (Vit C + Gel + Cream)"]
    price_sum = sum(c(PRODUCTS[s][1]) for s in hero)
    cost_sum = sum(c(PRODUCTS[s][2]) for s in hero)
    ratio = Decimal(cost_sum) / Decimal(price_sum)             # goods cost per $ of sales
    avg_unit_price = Decimal(price_sum) / len(hero)             # cents per unit
    freight_ratio = Decimal(INBOUND_FREIGHT_PER_UNIT) / avg_unit_price
    rows = []
    for m in DELIVERY:
        if m.startswith("Referans"):
            continue
        pct, fixed = POS_FEE if m.startswith("Musteri") else ONLINE_FEE
        var = 1 - ratio - freight_ratio - pct                   # contribution per $ of basket
        for band in ("0-5", "5-8", "8-11"):
            fixed_cost = DELIVERY[m][band] + PACKAGING_PER_LOCAL_ORDER + fixed
            be = Decimal(fixed_cost) / var
            t15 = (Decimal(fixed_cost) + c(15)) / var
            # 30% contribution margin: P*var - fixed >= 0.30P  -> P >= fixed/(var-0.30)
            m30 = Decimal(fixed_cost) / (var - Decimal("0.30"))
            rows.append([m, band, d(int(be)), d(int(t15)), d(int(m30))])
    write("min-karli-sepet.csv",
          ["teslimat", "mesafe_mil", "basabas_sepet", "15_dolar_katki_icin_sepet", "yuzde30_marj_icin_sepet"], rows)

    # 4) marketing budget scenarios (90 days, local only)  -- all channel yields VARSAYIM
    hero_trio = contribution(hero, "Musteri teslim alma (pickup)", "0-5")[5]
    two = contribution(BASKETS["Iki urun (Vit C + Gel)"], "Musteri teslim alma (pickup)", "0-5")[5]
    avg_contrib = (hero_trio + two * 2) // 3       # mix: 1/3 trio, 2/3 two-item  (VARSAYIM)
    avg_basket = (c(102) + c(68) * 2) // 3
    # extra cost per order by channel (VARSAYIM): partner referral commission 20% of basket,
    # referral reward $5 credit to referrer
    partner_cut = avg_basket * 20 // 100
    scen = {
        # name: {channel: (spend $, new customers expected, extra cost per order in cents)}
        "A: $0-250": {"Yakin cevre + yonlendirme (test urunu, $5 odul)": (60, 12, c(5)),
                      "Esthetician/salon ortak (2 tester kiti, %20 pay)": (80, 6, partner_cut),
                      "Ev/studyo deneme gunu (trunk show)": (40, 6, 0),
                      "Organik Instagram/TikTok (zaman)": (0, 4, 0),
                      "Yedek": (20, 0, 0)},
        "B: $250-500": {"Yakin cevre + yonlendirme ($5 odul)": (80, 15, c(5)),
                        "Esthetician/salon ortak (4 kit, %20 pay)": (160, 14, partner_cut),
                        "Pop-up market (1 gun, ~$150 stant + masa/tente)": (190, 10, 0),
                        "Mikro creator seeding (4 kisi)": (60, 4, 0),
                        "Organik Instagram/TikTok": (0, 6, 0),
                        "Yedek": (10, 0, 0)},
        "C: $500-1,000": {"Yakin cevre + yonlendirme ($5 odul)": (100, 18, c(5)),
                          "Esthetician/salon ortak (6 kit, %20 pay)": (240, 22, partner_cut),
                          "Pop-up market (2 gun)": (380, 22, 0),
                          "Mikro creator seeding (8 kisi)": (120, 8, 0),
                          "Meta yerel yaricap reklam ($3/gun x 30)": (90, 3, 0),
                          "Organik Instagram/TikTok": (0, 8, 0),
                          "Yedek": (70, 0, 0)},
    }
    rows = []
    for s, chans in scen.items():
        tot_spend = sum(c(v[0]) for v in chans.values())
        for label, factor in (("Temel", 1.0), ("Temkinli (%50 verim)", 0.5)):
            tot_cust = 0
            extra = 0
            for ch, (spend, cust, add) in chans.items():
                n = int(cust * factor)
                tot_cust += n
                extra += n * add
                if factor == 1.0:
                    cac = d(c(spend) // n) if n else "-"
                    rows.append([s, label, ch, d(c(spend)), n, cac, "", "", "", ""])
            repeat = round(tot_cust * 0.15)           # VARSAYIM 15% reorder within 90 days
            orders = tot_cust + repeat
            gross = orders * avg_contrib - extra
            rows.append([s, label, "TOPLAM", d(tot_spend), tot_cust, d(tot_spend // tot_cust), orders,
                         d(orders * avg_basket), d(gross), d(gross - tot_spend)])
    write("butce-senaryolari.csv",
          ["senaryo", "verim", "kanal", "harcama", "yeni_musteri_VARSAYIM", "CAC", "siparis_90g(tekrar %15)",
           "ciro_90g", "katki_pazarlama_oncesi(kanal payi dusulmus)", "katki_pazarlama_sonrasi"], rows)

    # 5) opening stock options (landed, 0% and 20% bulk discount)
    stock = {
        "Mini (2 SKU x 6)": {"A5857": 6, "A5861": 6},
        "Baslangic (3 SKU, 25 adet = Pro toplu esigi)": {"A5857": 9, "A5861": 8, "S0024": 8},
        "Genis (4 SKU x 10)": {"A5857": 10, "A5861": 10, "S0024": 10, "A5848": 10},
    }
    rows = []
    for nm, mix in stock.items():
        units = sum(mix.values())
        for disc in (0.0, 0.20):
            cost = sum(landed(s, disc) * q for s, q in mix.items())
            retail = sum(c(PRODUCTS[s][1]) * q for s, q in mix.items())
            rows.append([nm, units, f"{int(disc*100)}%", d(cost), d(retail)])
    write("acilis-stogu.csv", ["secenek", "adet", "toplu_indirim_VARSAYIM", "inis_maliyeti", "perakende_degeri"], rows)

    print("avg contribution (pickup mix):", d(avg_contrib), "avg basket:", d(avg_basket))
    print("cost ratio hero trio:", f"{ratio:.4f}")


if __name__ == "__main__":
    main()
