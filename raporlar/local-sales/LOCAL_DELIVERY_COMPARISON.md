# Ardora Wellness — Local Delivery Comparison (Orange County)

**Hazırlanma:** 19 Aralık 2026 · **Durum:** Araştırma. Hiçbir kurye hesabı açılmadı, uygulama kurulmadı, Shopify ayarı değiştirilmedi.

**Kardeş dosyalar:** [LOCAL_SALES_STRATEGY.md](LOCAL_SALES_STRATEGY.md) · [LOCAL_STOCK_PLAN.md](LOCAL_STOCK_PLAN.md) · Hesaplar: [teslimat-maliyeti.csv](../../veri/local-sales/teslimat-maliyeti.csv), [yerel-siparis-katki.csv](../../veri/local-sales/yerel-siparis-katki.csv), [min-karli-sepet.csv](../../veri/local-sales/min-karli-sepet.csv), betik [local_sales_calc.py](../../veri/local-sales/local_sales_calc.py)

**Etiketler:** GERÇEK (kaynaklı) · TASLAK (onaysız Ardora rakamı) · VARSAYIM.

---

## 0. Kısa sonuç

| Sıra | Yöntem | Ne zaman | Sipariş başı maliyet (0–5 mil) |
|---|---|---|---|
| 1 | **Teslim alma (pickup), halka açık nokta** | Varsayılan | **$0** |
| 2 | **Elden teslim, sabit pencereler** | 0–8 mil, haftada 2 gün | **$5.80** (IRS 72.5¢/mil, 8 mil gidiş-dönüş; sahibin zamanı hariç) |
| 3 | **DoorDash Drive** | Acil/uzak, sepet ≥ $55 | **$9.75** (≤5 mil) |
| 4 | **Uber Direct (Dashboard)** | Acil/uzak, sepet ≥ $62 | **$13.00** (Shopify kanal tarifesi $10 + California $3; bizim hesabımızın fiyatı farklı olabilir) |
| — | Uber Direct Shopify uygulaması | **Uygun değil** | Shopify Plus gerektiriyor |
| — | Uber Courier (bireysel paket) | Yalnızca istisna | Fiyat sabit değil; Uber kayıp/hasar sigortası tutmuyor |

---

## 1. Shopify özellikleri

### 1.1 Shopify Local Delivery (yerleşik, ücretsiz)

Kaynak: [Shopify Help — Local delivery](https://help.shopify.com/en/manual/fulfillment/setup/delivery-methods/local-delivery) (GERÇEK, 19.12.2026 okundu)

| Özellik | Değer |
|---|---|
| Bölge tanımı | Yarıçap **veya** posta kodu |
| Maksimum yarıçap | **100 mil (160 km)** |
| Posta kodu listesi | En fazla 3,000 karakter |
| Konum başına bölge | En fazla **10** |
| Fiyat | Bölge başına teslimat ücreti (0 = ücretsiz), isteğe bağlı **minimum sipariş tutarı**, bölge başına **3 ek tutar kuralı** |
| Çakışan bölgeler | Müşteri en düşük fiyattan ücretlendirilir |
| Şartlar | Konum aktif olmalı, stok bulunmalı ve online sipariş karşılayabilmeli; müşteri adresi Google ile doğrulanabilmeli; tüm fiziksel ürünler **tek konumdan** çıkmalı; Shop Pay dışındaki hızlı ödeme yöntemleri local delivery ile çalışmaz |
| Teslimatçı | Kendi personeliniz veya üçüncü taraf; siparişi teslim edildi olarak işaretleyen herkes Shopify admin erişimine ihtiyaç duyar |

**Shopify Local Delivery uygulaması** (rota planı, müşteriye durum e-postası, 100 durağa kadar): ücretsiz, **2.9/5 (38 değerlendirme)** ([App Store](https://apps.shopify.com/local-delivery)). Haftada birkaç teslimatta gerekli değil; kurmak sahip onayı ister.

### 1.2 Shopify Local Pickup (Pickup in store)

Kaynak: [Shopify Help — Pickup in store](https://help.shopify.com/en/manual/fulfillment/setup/delivery-methods/pickup-in-store) (GERÇEK)

- Her pickup konumu ayrı ayarlanır; konum online sipariş karşılayabilmeli.
- Hazırlık süresi (müşteriye gösterilir) ve "Ready for pickup" bildirimine özel talimat yazılabilir.
- Pickup normalde **tüm siparişin o konumda stokta olmasını** ister; mağazalar arası transfer varsayılan kapalı.
- Her pickup konumu için bir kargo bölgesi (shipping zone) olmalı; yoksa müşteri "Your order isn't available for pickup" görür.
- Müşteri ödeme sırasında pickup konumunu değiştiremez; yalnızca satıcı değiştirebilir.
- **Gizlilik:** Pickup konumunun adresi ödeme sayfasında ve bildirimlerde müşteriye gösterilir. Ev adresini pickup konumu yapmayın.

**Öneri:** Shopify'da "Ardora OC Pickup" adlı konum yerine (adres gösterme sorunu), Faz 1'de pickup'ı **POS satışı veya taslak sipariş** olarak yönetin; buluşma noktası ve saati DM/e-posta ile verilir. Faz 2'de halka açık bir adres (ör. paylaşımlı stüdyo veya ortak salon, yazılı izinle) pickup konumu olarak açılabilir.

---

## 2. Kurye seçenekleri

### 2.1 Uber Direct

| Konu | Bulgu | Kaynak |
|---|---|---|
| Fiyat (Shopify kanal tarifesi, ABD) | 0–5 mil **$10**, 5–8 **$12**, 8–11 **$14**, 11–14 **$16**, 14–17 **$18.50**, 17–20 **$20**; 20 mil üstü +$1/mil | [Uber Direct Shopify Order Form (US), son değişiklik 25.11.2025](https://www.uber.com/us/en/legal/uber-direct-shopify-order-form/) |
| California ek ücreti | Teslimat başına **+$3** | Aynı |
| İptal | Kurye kabul edip almadan önce iptal **$5**; aldıktan sonra tam ücret | Aynı |
| Geri dönüş | Müşteri yoksa ve geri getirilirse teslimat ücreti kadar | Aynı |
| Kayıp/hasar | Uber'in Refund Matrix'i dışında sorumluluğu yok | Aynı |
| Yarıçap | Kuş uçuşu 20 mil | Aynı |
| "Başlangıç" fiyatı | Uber pazarlama sayfası "as low as $6.99" diyor; mesafe, hız ve bölgeye göre değişiyor | [Uber Direct](https://merchants.uber.com/uber-direct.html) |
| Bağlantı yolları | (1) POS/OMS ortağı, (2) API, (3) **Uber Direct Dashboard (manuel sipariş)** | Aynı |
| Shopify uygulaması | Ücretsiz kurulum, teslimat başına ödeme, **yalnızca Shopify Plus**; puan 2.9/5 (6 değerlendirme) | [Shopify App Store](https://apps.shopify.com/uber-direct) |
| Kısıtlı ürünler | İlaç, alkol, tütün bölgeye göre kısıtlı olabilir; paket en fazla bavul boyu, 50 lb. Kozmetik için ayrı yasak görmedim | [Uber Direct](https://merchants.uber.com/uber-direct.html) |

**Çıkarım:** Ardora Shopify Basic'te olduğu için tek gerçekçi yol **Dashboard'dan manuel sipariş**. Dashboard fiyatı bu çalışmada doğrulanamadı (hesap açmadan görünmüyor). Hesaplarda Shopify kanal tarifesi + CA $3 kullanıldı (VARSAYIM: benzer).

### 2.2 DoorDash Drive (On-Demand)

| Konu | Bulgu | Kaynak |
|---|---|---|
| Fiyat | 5 mil içinde **$9.75**; 5 mil üstü **+$0.75/mil**, en fazla 15 mil | [DoorDash Drive Pricing](https://developer.doordash.com/en-US/docs/drive/overview/pricing_payment/) |
| Bahşiş indirimi | Alıcı bahşiş verebiliyorsa ve bahşişin tamamı Dasher'a gidiyorsa taban ücret **$2.75 düşer** | Aynı |
| Geri dönüş | Orijinal ücretin %60'ı | Aynı |
| Shopify | DoorDash'in Shopify uygulaması bir **pazar yeri satış kanalı** (DoorDash uygulamasında listelenme), fiziksel mağazalar için; bizim modele uymuyor | [Shopify App Store — DoorDash](https://apps.shopify.com/doordash) |

**Çıkarım:** Drive'ın API/portal yolu Uber Direct'ten birkaç dolar ucuz görünüyor. California'ya özel ek ücret sayfada yok; hesap açılırken kontrol edilmeli.

### 2.3 Uber Courier (bireysel paket gönderimi)

Uber, küçük işletmelerin yerel müşteriye ürün göndermesi için kullanılabileceğini yazıyor, ama **kayıp, hırsızlık veya hasar için sigorta tutmadığını** belirtiyor; fiyat ve değer limiti şartlarda, sayfada yok ([Uber item delivery](https://www.uber.com/us/en/item-delivery/)). **Öneri:** yalnızca istisnai durumda, düşük değerli siparişte değil, müşteri onayıyla.

### 2.4 Diğer yerel kurye seçenekleri

OC'de bağımsız aynı gün kurye firmaları var, ancak fiyatlar teklif usulü ve kamuya açık resmî tarife bulamadım. Bu yüzden karşılaştırmaya alınmadı. Hacim haftada 15–20 teslimatı geçerse 2–3 yerel kuryeden yazılı teklif alınmalı.

---

## 3. Elden teslim, teslim alma ve kurye karşılaştırması

| Ölçüt | Pickup (halka açık nokta) | Elden teslim (sahip) | DoorDash Drive | Uber Direct (Dashboard) |
|---|---|---|---|---|
| Maliyet 0–5 mil | $0 | $5.80 | $9.75 | $13.00 |
| Maliyet 8–11 mil | $0 | $13.78 | $14.25 | $17.00 |
| Müşteri deneyimi | Buluşma gerekiyor | Kişisel, marka hissi yüksek | Hızlı, takip var | Hızlı, takip var |
| Sahibin zamanı | Düşük (toplu saatler) | Yüksek (30–45 dk/teslimat, VARSAYIM) | Düşük | Düşük |
| Ürün güvenliği (ısı) | İyi (kısa süre) | İyi (araçta bekletmeyin) | Orta (bilinmeyen bekleme) | Orta |
| Kayıp/hasar | Yok | Sahip | DoorDash şartları | Uber Refund Matrix |
| Kurulum | Yok | Yok | Hesap (onay gerekli) | Hesap (onay gerekli) |
| Vergide teslimat ücreti | — | Kendi aracınızla teslimde ücret **vergiye tabi** ([CDTFA Pub 100](https://cdtfa.ca.gov/formspubs/pub100/applying-sales-tax.htm)) | Belirsiz, CDTFA'ya sorulmalı | Belirsiz, CDTFA'ya sorulmalı |
| Öneri | **Varsayılan** | **0–8 mil, haftada 2 pencere** | Acil/uzak, sepet ≥ $55 | DoorDash yoksa, sepet ≥ $62 |

**Isı uyarısı:** FDA, kozmetiği sıcak arabada bırakmamayı öneriyor; ısı koruyucuları bozabilir ([FDA Shelf Life](https://www.fda.gov/cosmetics/cosmetics-labeling/shelf-life-and-expiration-dating-cosmetics?)). Vitamin C serum ışık ve ısıya duyarlıdır (genel bilgi, Selfnamed'den ürüne özel saklama koşulu istenmeli). OC yazlarında teslimatları sabah/akşam pencerelerine koyun, kurye siparişini ürün hazır olmadan çağırmayın.

---

## 4. Sipariş başına teslimat maliyeti ve minimum kârlı sipariş

### 4.1 Sipariş başına katkı (toplu indirim %0, TASLAK maliyetler)

Kaynak: [yerel-siparis-katki.csv](../../veri/local-sales/yerel-siparis-katki.csv)

| Sepet | Yöntem | 0–5 mil katkı | 8–11 mil katkı |
|---|---|---|---|
| Tek ürün $34 | Pickup | $14.22 | $14.22 |
| | Elden | $8.11 | $0.13 |
| | DoorDash | $4.16 | **−$0.34** |
| | Uber Direct | $0.91 | **−$3.09** |
| İkili $68 | Pickup | $30.93 | $30.93 |
| | Elden | $24.73 | $16.75 |
| | DoorDash | $20.78 | $16.28 |
| | Uber Direct | $17.53 | $13.53 |
| Üçlü $102 | Pickup | $47.95 | $47.95 |
| | Elden | $41.64 | $33.66 |
| | DoorDash | $37.69 | $33.19 |
| | Uber Direct | $34.44 | $30.44 |
| (Referans) | Selfnamed online kargo $10.15 | tek $6.76 · ikili $24.88 · üçlü $43.29 | aynı |

Hesap: gelir − ürün iniş maliyeti (Selfnamed maliyeti + $1.50/adet gelen kargo, VARSAYIM) − ödeme komisyonu (online %2.9+30¢, POS %2.6+10¢, GERÇEK) − local ambalaj $1.50 (VARSAYIM) − teslimat. Müşteriden teslimat ücreti alınmadığı varsayıldı.

### 4.2 Minimum kârlı sepet

Kaynak: [min-karli-sepet.csv](../../veri/local-sales/min-karli-sepet.csv). Ürün maliyet oranı üçlü ritüelin oranı (%44.4) alınarak hesaplandı.

| Yöntem | Mesafe | Başabaş sepet | $15 katkı için sepet | %30 katkı marjı için sepet |
|---|---|---|---|---|
| Pickup | tümü | $3.29 | **$34.17** | $8.61 |
| Elden | 0–5 | $15.74 | **$46.81** | $41.58 |
| Elden | 5–8 | $23.26 | $54.33 | $61.44 |
| Elden | 8–11 | $32.27 | $63.34 | $85.24 |
| DoorDash | 0–5 | $23.92 | **$54.99** | $63.19 |
| DoorDash | 8–11 | $33.24 | $64.31 | $87.81 |
| Uber Direct | 0–5 | $30.65 | **$61.72** | $80.97 |
| Uber Direct | 8–11 | $38.94 | $70.01 | $102.86 |

**Okuma:** Tek ürünlük ($32–36) bir sipariş yalnızca pickup ile hedef katkıya ulaşır. Elden teslimde ~$47, kuryede $55–62 altı sepetler için ya teslimat ücreti alınmalı ya da kurye kullanılmamalı.

---

## 5. Önerilen local teslimat kuralları (taslak, sahip onayı gerekli)

Shopify Local Delivery'nin "minimum sipariş + 3 tutar kuralı" yapısına uyar. Müşteriye görünen metinler İngilizce olacak; "free delivery/free shipping" ifadesi F06 kuralı nedeniyle onaysız kullanılmaz.

| Bölge | Yöntem | Minimum sepet | Teslimat ücreti (müşteri) | Not |
|---|---|---|---|---|
| Pickup (halka açık nokta) | Sahip | Yok | $0 | Sabit saatler (ör. Çar 18–19, Cmt 10–12) |
| Bölge 1: 0–5 mil | Elden, haftada 2 pencere | $30 | $5 (sepet < $68), $0 (≥ $68 — ifade onaya bağlı) | Ücret vergiye tabi (kendi araç) |
| Bölge 2: 5–10 mil | Elden veya DoorDash | $50 | $8 | Sepet < $50 ise pickup öner |
| Acil / 10+ mil | DoorDash Drive / Uber Direct | $60 | Kurye fiyatı aynen (≈ $12–17) | Ücret ayrı gösterilmeli; vergi durumu CDTFA'ya sorulacak |

---

## 6. Açık sorular (hesap açmadan önce)

| # | Soru | Kime |
|---|---|---|
| D-L1 | Uber Direct Dashboard fiyatı OC için Shopify tarifesiyle aynı mı, CA $3 burada da var mı? | Uber Direct satış (hesap açma onayı sonrası) |
| D-L2 | DoorDash Drive'da California ek ücreti var mı; küçük hacimde portal kullanımı mümkün mü? | DoorDash |
| D-L3 | Üçüncü taraf kurye ile yapılan teslimatta ayrı gösterilen teslimat ücreti vergiye tabi mi? | CDTFA (1-800-400-7115 veya online soru) |
| D-L4 | Shopify Local Delivery'yi Faz 2'de açarsak, Selfnamed bağlı ürünler bu siparişleri yine de içe aktarır mı? | Selfnamed destek (bkz. [LOCAL_STOCK_PLAN §3](LOCAL_STOCK_PLAN.md)) |

## 7. Kaynaklar (erişim 19 Aralık 2026)

- Shopify: [Local delivery](https://help.shopify.com/en/manual/fulfillment/setup/delivery-methods/local-delivery) · [Pickup in store](https://help.shopify.com/en/manual/fulfillment/setup/delivery-methods/pickup-in-store) · [Shopify Local Delivery app](https://apps.shopify.com/local-delivery) · [POS payments](https://www.shopify.com/pos/payments)
- Uber: [Uber Direct Shopify Order Form (US)](https://www.uber.com/us/en/legal/uber-direct-shopify-order-form/) · [Uber Direct](https://merchants.uber.com/uber-direct.html) · [Uber Direct Shopify app](https://apps.shopify.com/uber-direct) · [Item delivery](https://www.uber.com/us/en/item-delivery/)
- DoorDash: [Drive pricing](https://developer.doordash.com/en-US/docs/drive/overview/pricing_payment/) · [DoorDash Shopify app](https://apps.shopify.com/doordash)
- CDTFA: [Publication 100 — Shipping and Delivery Charges](https://cdtfa.ca.gov/formspubs/pub100/applying-sales-tax.htm)
- IRS: [2026 standard mileage rate](https://www.irs.gov/newsroom/irs-sets-2026-business-standard-mileage-rate-at-725-cents-per-mile-up-25-cents)
- FDA: [Shelf life and expiration dating](https://www.fda.gov/cosmetics/cosmetics-labeling/shelf-life-and-expiration-dating-cosmetics?)
- İkincil (rakamları birincil kaynakla karşılaştırmak için): [Katalyst, 09.09.2026](https://www.katalystos.com/blog/white-label-delivery-doordash-drive-uber-direct-break-even)
