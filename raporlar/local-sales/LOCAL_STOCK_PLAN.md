# Ardora Wellness — Local Stock Plan (Orange County)

**Hazırlanma:** 19 Aralık 2026 · **Durum:** Plan. Ürün satın alınmadı, Shopify'da konum/ürün oluşturulmadı, Selfnamed ayarı değiştirilmedi.

**Kardeş dosyalar:** [LOCAL_SALES_STRATEGY.md](LOCAL_SALES_STRATEGY.md) · [LOCAL_DELIVERY_COMPARISON.md](LOCAL_DELIVERY_COMPARISON.md) · Hesaplar: [acilis-stogu.csv](../../veri/local-sales/acilis-stogu.csv), betik [local_sales_calc.py](../../veri/local-sales/local_sales_calc.py)

**Etiketler:** GERÇEK (kaynaklı) · TASLAK (onaysız Ardora rakamı) · VARSAYIM.

---

## 0. Kısa sonuç

1. **Selfnamed'den kendi adresinize toplu sipariş mümkün:** minimum yok, Pro planda 25+ adette "%70'e kadar" indirim, onaydan sevkiyata 2–5 iş günü. Kişiye özel (custom) siparişler iade edilemiyor; sorun olursa Selfnamed yeniden gönderiyor ([Selfnamed wholesale](https://www.selfnamed.com/en/private-label-cosmetics-wholesale), [fulfillment](https://www.selfnamed.com/en/fulfillment-shipping), [pricing](https://www.selfnamed.com/en/pricing)).
2. **Shopify aynı ürünü hem fulfillment uygulaması konumunda hem kendi konumunuzda ayrı sayımlarla tutabiliyor** ([Shopify Help](https://help.shopify.com/en/manual/inventory-and-locations/setup/multi-managed-inventory)). Ama Selfnamed uygulamasının farklı konuma yönlenen siparişleri yok sayıp saymadığı **belgelenmemiş**. Selfnamed'in test modu yok; gönderilen her sipariş ücretlendiriliyor (V8.7'de doğrulandı).
3. **Bu yüzden Faz 1: Selfnamed'e bağlı olmayan "gölge SKU"lar** (`L-` ön ekli), yalnızca POS ve taslak sipariş kanalında, yalnızca "OC Local Stock" konumunda. Selfnamed bu ürünleri görmez; yanlış sipariş riski yapısal olarak sıfır.
4. **İlk stok: 3 SKU, 25 adet** — Vitamin C Serum (Hero adayı), Double Hydration Boost Gel, Peptide Ageless AM/PM Cream. İniş maliyeti **$416.50** (indirimsiz) / **$340.70** (%20 toplu indirim, VARSAYIM). Perakende değeri $852 (TASLAK fiyat).
5. Saklama: serin, kuru, karanlık; parti numarası ve teslim tarihiyle FEFO (ilk süresi dolan ilk çıkar). İade: açılmamış ürün 14 gün; açılmış ürün yalnızca tepki/kusur durumunda, parti numarasıyla Selfnamed'e bildirim.

---

## 1. Selfnamed ile local stok ayırma

| Konu | Bulgu | Kaynak |
|---|---|---|
| Kendi adrese toplu sipariş | Ürünler mağaza, salon, spa veya etkinlik için kendi adresinize gönderilebilir; "No minimum order" | [Fulfillment & shipping](https://www.selfnamed.com/en/fulfillment-shipping) |
| Toplu indirim | Pro'da 25+ ürün siparişinde "up to 70% off", miktar arttıkça artar. Free planda ilk siparişte %15 | [Pricing](https://www.selfnamed.com/en/pricing) |
| Pro ücreti | $29/ay yıllık ($348/yıl) veya ~$34/ay aylık. Kod PROFIRST30 31.12.2026'ya kadar ilk ayda %30 | [Pricing](https://www.selfnamed.com/en/pricing), [Wholesale](https://www.selfnamed.com/en/private-label-cosmetics-wholesale) |
| Süre | Onaydan sevkiyata 2–5 iş günü; ABD içinde 2–5 gün kargo (Charlotte, NC) | [Wholesale](https://www.selfnamed.com/en/private-label-cosmetics-wholesale), [Fulfillment](https://www.selfnamed.com/en/fulfillment-shipping) |
| İade | Kişiye özel siparişler iade edilemez; bir sorun olursa yeniden gönderim | [Fulfillment](https://www.selfnamed.com/en/fulfillment-shipping) |
| Parti numarası | Şikâyette "sipariş numarası ve ambalajdaki parti numarası" isteniyor → parti numarası ambalajda | [Selfnamed yardım](https://help.selfnamed.com/en/articles/18445057-who-is-responsible-if-there-s-a-problem-with-a-product-i-sell) |
| Birim toplu fiyat | Sayfada yok; "Bulk calculator" Selfnamed hesabında. **25 adette gerçek indirim oranı bilinmiyor** | — |

**Önce Selfnamed destekten yazılı cevap istenecek sorular (S-L1…S-L6):**
1. 25, 40 ve 60 adette (bu 3 SKU için) birim fiyat nedir? Charlotte'tan Orange County'ye toplu kargo ücreti nedir?
2. Toplu siparişte her ürünün parti numarası, üretim tarihi ve raf ömrü/PAO bilgisi nedir? Ürüne özel saklama sıcaklığı var mı?
3. Shopify'da aynı ürün bizim "OC Local Stock" konumumuzdan karşılanırsa (fulfillment order bizim konumumuza atanırsa) Selfnamed uygulaması bu siparişi içe aktarır mı, ücretlendirir mi?
4. Uygulamada siparişleri otomatik değil, tek tek onaylayarak göndermek mümkün mü; varsayılan ayar ne?
5. Manuel oluşturulmuş (uygulamadan push edilmemiş) Shopify ürünlerini içeren siparişler uygulamaya hiç düşer mi?
6. ABD siparişlerinde menşe ülke etikette ne yazıyor (Charlotte'ta üretim mi, Latvia mı)?

---

## 2. Shopify Locations, inventory ve fulfillment routing

| Konu | Bulgu (GERÇEK) | Kaynak |
|---|---|---|
| Çok konumlu stok | Aynı ürün hem mağaza konumlarınızda hem fulfillment uygulamasında aynı anda yönetilebilir | [Multi-managed inventory](https://help.shopify.com/en/manual/inventory-and-locations/setup/multi-managed-inventory) |
| Ayrı sayım | "Each location's inventory is independent and can't be shared or pooled"; konumlar arası transfer yapılabilir | Aynı |
| Satılabilirlik | Ürün yalnızca **aktif** olduğu konumdan satılır ve karşılanır; yeni konumda ürünler otomatik aktif olmaz | Aynı |
| Fulfillment servis geçişi | Şubat 2026'dan itibaren fulfillment servisleri çok konumlu stoğa taşınıyordu (Mart 2026 ortası bitiş beklentisi) | Aynı |
| Sipariş yönlendirme | Kurallar: bölünmeyi azalt → aynı pazarda kal → en yakın konum; ayrıca sıralı konumlar ve konum metafield kuralları | [Understanding order routing](https://help.shopify.com/en/manual/fulfillment/setup/order-routing/understanding-order-routing) |
| Local delivery / pickup | Tüm fiziksel ürünler tek konumdan çıkmalı; pickup normalde tüm siparişin o konumda stokta olmasını ister | [Local delivery](https://help.shopify.com/en/manual/fulfillment/setup/delivery-methods/local-delivery), [Pickup](https://help.shopify.com/en/manual/fulfillment/setup/delivery-methods/pickup-in-store) |

**Risk:** "En yakın konum" kuralı açıkken OC'deki bir müşterinin **normal kargolu** online siparişi, stok varsa "OC Local Stock" konumuna yönlenebilir. Bu durumda siparişi sizin paketleyip kargolamanız gerekir; Selfnamed yapmaz. Faz 2'de yönlendirme "ranked locations" ile Selfnamed konumunu 1. sıraya koymalı; OC konumu yalnızca local delivery/pickup için kullanılmalı.

**Doğrulanmadı:** Shopify Basic planın konum sınırı bu çalışmada okunmadı; Faz 2 öncesi kontrol edilmeli.

---

## 3. Yanlışlıkla Selfnamed'e gerçek sipariş gitmesini engelleyen sistem

### 3.1 Faz 1 — Gölge SKU modeli (önerilen başlangıç)

```
                    ┌─────────────────────────────┐
 Online Store  ───► │ Selfnamed'e bağlı ürünler   │ ──► Selfnamed uygulaması ──► Charlotte sevkiyat
 (kargo)            │ SKU: A5857, A5861, S0024... │
                    └─────────────────────────────┘
                    ┌─────────────────────────────┐
 POS / Taslak  ───► │ Gölge ürünler (manuel)      │ ──► OC Local Stock ──► pickup / elden / kurye
 sipariş (local)    │ SKU: L-A5857, L-A5861, ...  │      (Selfnamed bu ürünleri hiç görmez)
                    └─────────────────────────────┘
```

| Kural | Uygulama |
|---|---|
| R1. Ayrı ürün | Her local ürün Shopify'da **elle** oluşturulur (Selfnamed uygulamasından push edilmez). V5 notu: elle oluşturulan ürünler Selfnamed'e bağlanamıyor → Selfnamed siparişi alamaz |
| R2. Ayrı SKU | `L-` ön eki (ör. `L-A5857`). Selfnamed'e bağlı ürünlerin SKU'su **asla değiştirilmez** |
| R3. Ayrı kanal | Gölge ürünler yalnızca **Point of Sale** kanalında yayınlı; Online Store, Google, Shop kanallarında **yayınlı değil** (müşteri ve SEO için kopya sayfa oluşmaz) |
| R4. Ayrı konum | Gölge ürünler yalnızca "OC Local Stock" konumunda aktif ve stoklu. Selfnamed ürünleri bu konumda **aktif değil** |
| R5. Satış yolu | Yüz yüze: Shopify POS. DM/telefon: taslak sipariş (draft order) → müşteriye ödeme bağlantısı. Sipariş etiketi `local` |
| R6. Fiyat | Online fiyatla aynı (TASLAK fiyat onayına bağlı) |

**Bu modelin sınırı:** Müşteri local ürünü web sitesinin sepetinden alamaz; DM/QR ile taslak sipariş linki alır. İlk 90 gün için bu kabul edilebilir (local hacim küçük ve kişisel).

### 3.2 Ek korumalar (her iki fazda)

| # | Koruma | Neden |
|---|---|---|
| G1 | Selfnamed bağlı ürünle **asla test siparişi verilmez** | Selfnamed'de test modu yok; her sipariş ücretli (V8.7 doğrulaması) |
| G2 | Pilot boyunca Shopify'da "Automatically fulfill the order's line items" **kapalı**; Selfnamed siparişleri elle onaylanır (Selfnamed'de mümkün olduğu S-L4 ile doğrulanacak) | Otomatik akış açıkken ödeme yapılan her sipariş Selfnamed'e gider ([Selfnamed](https://help.selfnamed.com/en/articles/10550631-how-to-enable-automatic-order-fulfillment-in-shopify)) |
| G3 | Taslak siparişe yalnızca `L-` SKU eklenir; her taslak sipariş gönderilmeden önce SKU kontrolü | Taslağa yanlışlıkla bağlı ürün eklenirse Selfnamed'e gidebilir |
| G4 | Günlük 2 dakikalık mutabakat: Shopify'daki `local` etiketli siparişler Selfnamed panelinde **görünmemeli** | Erken uyarı |
| G5 | Taslak sipariş oluşturma yetkisi yalnızca sahipte | İnsan hatası yüzeyini daraltır |
| G6 | Ardora sunucusundaki `SelfnamedTestAdapter` (V8.5) sipariş/fiyat/silme çağrısını zaten reddediyor; bu kural korunur | Kod tarafında da ikinci kilit |

### 3.3 Faz 2 — Aynı ürünü online mağazada local delivery/pickup ile satmak (şartlı)

Yalnızca şu şartların **hepsi** sağlandığında, staging kontrol listesiyle ve sahip onayıyla:
1. Selfnamed, S-L3 ve S-L5'e yazılı olarak "farklı konuma atanan fulfillment order'ları içe aktarmayız" cevabı verdi.
2. Shopify sipariş yönlendirmesi: **ranked locations** ile Selfnamed konumu 1. sırada; OC konumu kargolu siparişlerde kullanılmıyor (kargo profili yalnızca Selfnamed konumundan).
3. OC konumunda yalnızca Local Delivery ve Pickup açık.
4. İlk 10 Faz 2 siparişinde G4 mutabakatı her sipariş sonrası yapılır.
5. Geri dönüş planı: OC konumunda ürünleri pasifleştirmek tek adımda Faz 1'e döner.

---

## 4. Hero Product seçim kriterleri

### 4.1 Kriterler ve ağırlıklar

| Kriter | Ağırlık | Nasıl ölçülür | Eşik |
|---|---|---|---|
| **Kalite** | %25 | Sahip + 5 kişilik deneme paneli: doku, koku, emilim, ambalaj, 7 günlük kullanım puanı (1–5) | Ortalama ≥ 4.0 |
| **Talep** | %20 | Selfnamed "Bestseller" işareti; ortak/estheticianların tercihi; pop-up'ta deneme → satın alma oranı; Instagram kaydetme/DM | İlk 30 günde en çok sorulan 2 ürün |
| **Kâr marjı** | %20 | Pickup'ta birim katkı (ambalaj hariç) | ≥ $15/adet |
| **Tekrar satın alma** | %15 | Tahmini bitiş süresi; 60 günde ikinci sipariş oranı | Bitiş ≤ 8 hafta; tekrar ≥ %15 |
| **İddia / mevzuat riski** (5 = düşük risk) | %10 | İlaç iddiasına kayma riski ("leke", "pigment", "akne") ve MoCRA göz bölgesi istisnası | ≥ 4 |
| **Saklama dayanıklılığı** | %10 | Isı/ışık duyarlılığı, raf ömrü (Selfnamed'den istenecek) | ≥ 3 |

### 4.2 Ön puanlama (kalite henüz bilinmiyor → herkese 3 verildi)

| Ürün (SKU) | Fiyat / maliyet (TASLAK) | Pickup birim katkı* | Kalite | Talep | Marj | Tekrar | Risk | Saklama | **Ağırlıklı** |
|---|---|---|---|---|---|---|---|---|---|
| Vitamin C Serum (A5857) | $36 / $16.60 | $16.86 | 3 | 5 | 5 | 4 | 4 | 3 | **4.05** |
| Double Hydration Boost Gel + HA (A5861) | $32 / $14.10 | $15.47 | 3 | 4 | 4 | 4 | 5 | 4 | **3.85** |
| Peptide Ageless AM/PM Cream (S0024) | $34 / $14.60 | $16.92 | 3 | 3 | 5 | 4 | 4 | 4 | **3.75** |
| Peptide Anti-Aging Serum (A5848) | $34 / $15.80 | $15.72 | 3 | 4 | 4 | 4 | 4 | 4 | **3.75** |
| Radiant Glow Facial Wash (S0102) | $32 / $15.70 | $13.87 | 3 | 3 | 3 | 5 | 5 | 4 | **3.60** |

\* Fiyat − (maliyet + $1.50 gelen kargo) − POS komisyonu (%2.6 + 10¢). Ambalaj sipariş başına ayrı.

**Puan gerekçeleri:** Vitamin C, Selfnamed sitesinin "Featured formulas" bölümünde "Bestseller" olarak işaretli (19.12.2026, [Selfnamed](https://www.selfnamed.com/en/sample-sets)); ama ışık/ısıya duyarlı olduğu için saklama 3. Hydration Gel düşük iddia riski ve geniş kitle. Talep ve tekrar puanları VARSAYIM; 30. günde gerçek veriyle güncellenecek.

**İlk etapta stoklanmaması önerilenler:**
| Ürün | Neden |
|---|---|
| Brightening Eye Cream (A5817) | Göz çevresi ürünü: MoCRA küçük işletme muafiyeti "göz mukozasına düzenli temas eden" ürünleri kapsamıyor ([21 U.S.C. 364h](https://uscode.house.gov/us/usc/119-124/t21/s364h/)); Selfnamed listeleme yapıyor olsa da iddia ve şikâyet hassasiyeti yüksek |
| Pigment Perfecting Serum (A5876), Dark Spot Routine Duo (S0012) | "Leke/pigment" dili kolayca ilaç iddiasına kayar; local sözlü satışta kontrol zor |
| Anti-Age Peptide Gift Box (S0143) | Yüksek maliyet ($48.30), sezonluk; local'de önce tekli ürünle talep ölçülmeli |

---

## 5. İlk 2–4 ürün için düşük bütçeli stok planı

Kaynak: [acilis-stogu.csv](../../veri/local-sales/acilis-stogu.csv). İniş maliyeti = Selfnamed maliyeti × (1 − toplu indirim) + $1.50/adet gelen kargo (VARSAYIM).

| Seçenek | İçerik | Adet | İniş maliyeti (indirim %0 / %20) | Perakende değeri | Ne zaman |
|---|---|---|---|---|---|
| Mini | Vitamin C ×6, Hydration Gel ×6 | 12 | $202.20 / $165.36 | $408 | Sadece A bütçesi, en temkinli |
| **Başlangıç (önerilen)** | Vitamin C ×9, Gel ×8, AM/PM Cream ×8 | **25** | **$416.50 / $340.70** | $852 | Pro toplu indirim eşiği; üçlü ritüel seti kurulabilir |
| Geniş | 4 SKU ×10 (+ Peptide Serum) | 40 | $671.00 / $548.80 | $1,360 | 30. günde satış hızı ≥ 2 adet/hafta/SKU ise |

**Not:** Tester kitleri stoktan çıkar (kit başına 2 adet). Başlangıç seçeneğinde 2 ortak kiti = 4 adet → satılabilir stok 21 adet.

**Yeniden sipariş kuralı:** Selfnamed süresi 2–5 iş günü üretim + 2–5 gün kargo ≈ **10 gün**. Bir SKU **3 adede** düştüğünde yeniden sipariş (haftada ~2 adet satış varsayımıyla, VARSAYIM). İlk 60 gün tek seferde 25'ten fazla alma; satış hızı ölçülmeden stok büyütme.

**Nakit akışı:** Başlangıç stoğunun tamamı satılırsa (21 satılabilir adet, ortalama ~$34) yaklaşık $714 ciro ve pickup ağırlıklı ~$330 katkı (TASLAK). Stok, pazarlama harcamasından ayrı tutulur; bkz. [LOCAL_SALES_STRATEGY §5.2](LOCAL_SALES_STRATEGY.md).

---

## 6. Saklama, parti numarası ve son kullanma

| Konu | Uygulama | Kaynak |
|---|---|---|
| Ortam | Serin, kuru, güneş görmeyen kapalı dolap; banyo, garaj ve araç bagajı **değil**. FDA: ısı koruyucuları bozabilir, nem bakteri/mantar üremesini kolaylaştırır | [FDA Shelf Life](https://www.fda.gov/cosmetics/cosmetics-labeling/shelf-life-and-expiration-dating-cosmetics?) |
| Ürüne özel koşul | Vitamin C için özellikle ışık/ısı; ürüne özel sıcaklık Selfnamed'den istenecek (S-L2) | — |
| Düzen | SKU + parti numarasına göre etiketli kapaklı kutular; **FEFO** (ilk süresi dolan ilk çıkar) | — |
| Kayıt (özel tablo, depoya kişisel veri yazılmaz) | Teslim tarihi · Selfnamed sipariş no · SKU · parti no · adet · raf ömrü/PAO · çıkış (sipariş no, tarih) | — |
| Son kullanma tarihi | ABD'de kozmetikte zorunlu değil; raf ömrünü belirlemek üreticinin sorumluluğu. Yine de Selfnamed'den üretim tarihi + raf ömrü alınıp kayda geçirilmeli | [FDA Shelf Life](https://www.fda.gov/cosmetics/cosmetics-labeling/shelf-life-and-expiration-dating-cosmetics?) |
| Geri çağırma hazırlığı | Her local siparişte satılan parti numarası kaydedilir → bir parti sorunu olursa hangi müşterilere ulaşılacağı bilinir | [FDA MoCRA](https://www.fda.gov/cosmetics/cosmetics-laws-regulations/modernization-cosmetics-regulation-act-2022-mocra) (zorunlu geri çağırma yetkisi) |
| Tester'lar | "TESTER – NOT FOR SALE" etiketi, açılış tarihi yazılır; tek kullanımlık spatula; 3 ayda veya bozulma belirtisinde imha (VARSAYIM süre) | — |
| Ürünü bölmek | Yapılmaz (packer sorumluluğu, hijyen); bkz. [LOCAL_SALES_STRATEGY §1.5](LOCAL_SALES_STRATEGY.md) | [FDA etiket özeti](https://www.fda.gov/cosmetics/labeling-regulations/summary-labeling-requirements) |

---

## 7. İade süreci (local)

**Yasal çerçeve:** California'da tam iade/değişim ve **en az 7 gün** iade süresi "olağan beklenti" sayılıyor; bundan farklı bir politika görünür şekilde (kasa, etiket veya sipariş formunda) belirtilmeli. Sağlık nedeniyle yeniden satılamayan ürünler istisna ([DCA Legal Guide S-6](https://www.dca.ca.gov/publications/legal_guides/s_6.shtml), [Civil Code 1723](https://law.justia.com/codes/california/code-civ/division-3/part-3/section-1723)).

**Önerilen local iade politikası (taslak, sahip onayı; müşteriye görünen metin İngilizce olacak):**
| Durum | Ne yapılır |
|---|---|
| Açılmamış, mühürlü, 14 gün içinde | Tam iade veya değişim; ürün mühür kontrolünden sonra stoğa döner |
| Açılmış, memnun değil | Hijyen nedeniyle iade yok (politikada açıkça yazılır); bir defalık değişim teklifi sahip takdirinde |
| Cilt tepkisi | Kullanımı bıraktırılır, tam iade; **sipariş no + parti no** ile hemen Selfnamed'e bildirim (Selfnamed sorumlu kişi olarak ciddi vakaları FDA'ya bildirir). Müşteri bilgisi depoya yazılmaz |
| Hasarlı/kusurlu teslim | Fotoğraf + parti no; müşteriye yenisi; toplu siparişte gelen hasar için Selfnamed'den yeniden gönderim talebi |
| İade edilen açık ürün | Karantina, kayıt, imha. Selfnamed kişiye özel ürünü geri almaz; maliyet zarar olarak yazılır |

**Görünürlük:** Politika Shopify iade politikası sayfasında, POS fişinde ve pop-up masasında basılı kartta yer alır.

---

## 8. Evden stok tutma — kontrol listesi

- [ ] Yaşanılan şehrin business license ve home occupation kuralı okundu (Irvine, Santa Ana, Laguna Niguel örnekleri: [LOCAL_SALES_STRATEGY §4.2](LOCAL_SALES_STRATEGY.md))
- [ ] Müşteri trafiği evde değil, halka açık pickup noktasında
- [ ] Ev sigortasının ticari stoğu kapsayıp kapsamadığı soruldu; ürün sorumluluk sigortası teklifi alındı (Selfnamed markayı kendi sigortasına eklemiyor: [kaynak](https://help.selfnamed.com/en/articles/18445057-who-is-responsible-if-there-s-a-problem-with-a-product-i-sell))
- [ ] Saklama dolabı: serin, kuru, karanlık; çocuk ve evcil hayvanın ulaşamayacağı yer
- [ ] Stok ve parti kayıt tablosu hazır
- [ ] Seller's permit alındı; satışlar Shopify'da vergiyle kaydediliyor

---

## 9. Sahibin onayını bekleyenler

| # | Karar |
|---|---|
| L05 | Başlangıç stoğu (3 SKU × 25 adet) ve Selfnamed toplu siparişi |
| L08 | Shopify'da "OC Local Stock" konumu ve gölge `L-` ürünlerinin oluşturulması (Faz 1) |
| L10 | Selfnamed destek ekibine S-L1…S-L6 sorularının gönderilmesi (sahibin hesabından) |
| L11 | Pilot boyunca otomatik fulfillment'ın kapalı tutulması (G2) |
| L12 | Local iade politikası metni |

## 10. Kaynaklar (erişim 19 Aralık 2026)

- Selfnamed: [Wholesale](https://www.selfnamed.com/en/private-label-cosmetics-wholesale) · [Fulfillment & shipping](https://www.selfnamed.com/en/fulfillment-shipping) · [Pricing](https://www.selfnamed.com/en/pricing) · [Sample sets](https://www.selfnamed.com/en/sample-sets) · [Automatic fulfillment](https://help.selfnamed.com/en/articles/10550631-how-to-enable-automatic-order-fulfillment-in-shopify) · [Responsibility](https://help.selfnamed.com/en/articles/18445057-who-is-responsible-if-there-s-a-problem-with-a-product-i-sell)
- Shopify: [Multi-managed inventory](https://help.shopify.com/en/manual/inventory-and-locations/setup/multi-managed-inventory) · [Order routing](https://help.shopify.com/en/manual/fulfillment/setup/order-routing/understanding-order-routing) · [Local delivery](https://help.shopify.com/en/manual/fulfillment/setup/delivery-methods/local-delivery) · [Pickup in store](https://help.shopify.com/en/manual/fulfillment/setup/delivery-methods/pickup-in-store)
- FDA: [Shelf life](https://www.fda.gov/cosmetics/cosmetics-labeling/shelf-life-and-expiration-dating-cosmetics?) · [MoCRA](https://www.fda.gov/cosmetics/cosmetics-laws-regulations/modernization-cosmetics-regulation-act-2022-mocra) · [Labeling summary](https://www.fda.gov/cosmetics/labeling-regulations/summary-labeling-requirements) · [21 U.S.C. 364h](https://uscode.house.gov/us/usc/119-124/t21/s364h/)
- California: [DCA Legal Guide S-6](https://www.dca.ca.gov/publications/legal_guides/s_6.shtml) · [Civil Code 1723](https://law.justia.com/codes/california/code-civ/division-3/part-3/section-1723)

---
**Ek (V8.9, 19.12.2026):** Bu plandaki Faz 1 stok takibi Owner Panel'e "Local Inventory" bölümü olarak eklendi (yerel prototip). Bkz. [LOCAL_INVENTORY_KULLANIM_REHBERI.md](../v8.9/LOCAL_INVENTORY_KULLANIM_REHBERI.md).
