# Ardora Wellness — Orange County Local Sales Strategy

**Hazırlanma:** 19 Aralık 2026 · **Durum:** Yalnızca araştırma ve plan. Canlı Shopify'a dokunulmadı; uygulama kurulmadı; ürün, kurye hesabı veya harcama yapılmadı. Her uygulama adımı sahibin onayını bekler.

**Kardeş dosyalar:** [LOCAL_DELIVERY_COMPARISON.md](LOCAL_DELIVERY_COMPARISON.md) · [LOCAL_STOCK_PLAN.md](LOCAL_STOCK_PLAN.md) · Hesaplar: [veri/local-sales/](../../veri/local-sales/) (betik [local_sales_calc.py](../../veri/local-sales/local_sales_calc.py), çıktı CSV'leri)

**Etiketler:** **GERÇEK** = resmî/kamuya açık kaynakta doğrulandı (bağlantılı) · **TASLAK** = Ardora'nın onaysız taslak fiyat/maliyeti (fatura değil) · **VARSAYIM** = benim tahminim, gerçek veriyle değiştirilmeli.

---

## 0. Kısa sonuç

1. **İlk kanal: yakın çevre + esthetician/salon ortaklıkları + teslim alma (pickup).** Bu üçü en düşük nakitle başlar, müşteriye ürünü elle dokundurur ve teslimat maliyetini sıfıra indirir. Pickup ile ikili sepette sipariş başına katkı **$30.93**, aynı sepeti Selfnamed online kargoyla göndermekte **$24.88** (TASLAK maliyetlerle, [yerel-siparis-katki.csv](../../veri/local-sales/yerel-siparis-katki.csv)).
2. **Kurye (Uber Direct / DoorDash Drive) tek ürünlük siparişte zarar ettirir.** Uber Direct 0–5 mil **$13** (California ek ücreti dahil, GERÇEK tarife), tek serumda katkı **$0.91**'e düşer. Kurye yalnızca ≥ $68 sepette ya da ücreti müşteri ödediğinde mantıklı.
3. **TikTok ücretli reklam bu bütçelere sığmaz:** TikTok'ta kampanya günlük bütçesi **$50'ın üstünde** olmalı ([TikTok Ads yardım](https://ads.tiktok.com/help/article/budget?lang=en)), ayda ~$1,500 eder. TikTok yalnızca organik içerik ve creator iş birliği için kullanılmalı.
4. **Numune için ürünü küçük kaplara bölmeyin (decant).** Bunu yapan kişi "packer" sayılır, etiket ve sorumluluk Ardora'ya geçer. Bunun yerine tam boy tester şişe + tek kullanımlık spatula kullanın (bkz. §1.5).
5. **Yasal sıra:** CDTFA seller's permit (ücretsiz) → yaşanılan şehrin business license + home occupation kuralları → (gerekirse) fictitious business name → ürün sorumluluk sigortası. Selfnamed ABD'de "Responsible Person" ve FDA listelemesini kendisi yapıyor; ama iddialar ve sigorta Ardora'nın sorumluluğunda (§4).
6. **İlk 90 gün hedefi (temel senaryo, $250–500 bütçe):** ~49 yeni local müşteri, ~56 sipariş; temkinli senaryoda ~24 müşteri. Bütün verim oranları VARSAYIM'dır ve 30. günde gerçek veriyle güncellenmelidir (§5).

---

## 1. Local müşteri kazanma

### 1.1 Orange County'de skincare nasıl satılır — kanal haritası

| Kanal | Ne zaman | Nakit ihtiyacı | Güçlü yanı | Zayıf yanı |
|---|---|---|---|---|
| Yakın çevre + yönlendirme (referral) | 1. hafta | Çok düşük | Güven hazır, hızlı ilk 10 müşteri | Ölçeklenmez; aile/arkadaş "gerçek müşteri" sayılmamalı |
| Esthetician / spa / salon ortaklığı | 2.–8. hafta | Düşük (tester kiti) | Uzman tavsiyesi, tekrar eden trafik | Komisyon/indirim marjı yer; ilişki kurmak zaman alır |
| Ev/stüdyo deneme günü (trunk show) | 3.–6. hafta | Çok düşük | Ürünü denetme, sepet büyütme | Ev adresi gizliliği; home occupation kuralları (§4.3) |
| Pop-up / makers market | 6.+ hafta | Orta ($125–250 stant) | Yeni kitleye ulaşma, içerik malzemesi | Hava, stant ücreti, ekipman; satış garantisi yok |
| Instagram / TikTok organik | Sürekli | Zaman | Ücretsiz; yerel etiket ve konumla bulunma | Yavaş; düzenli içerik ister |
| Mikro creator seeding (OC) | 4.+ hafta | Ürün maliyeti | Sosyal kanıt | Dönüşüm belirsiz; FTC açıklama kuralı |
| Meta yerel yarıçap reklamı | 60.+ gün | $3–5/gün | Yeniden hedefleme | Yeni hesapta pahalı tıklama |

**Neden bu sıra:** Online tarafta V8.8 hesabına göre CAC tavanı ikili sepette $22.14 idi ([HEDEFLER_30_60_90](../v8.8/HEDEFLER_30_60_90.md)). Local'de pickup ile katkı daha yüksek ($30.93), ama tanınmayan bir marka için ilk satışı getiren şey reklam değil, **güvenilen bir kişinin tavsiyesi ve ürünü elde denemek**. Bu yüzden önce insan temelli kanallar, sonra ücretli kanallar.

### 1.2 Instagram ve TikTok ile yerel müşteriye ulaşma

**Hesap kurulumu (müşteriye görünen dil İngilizce):**
- Bio'ya şehir ve teslim alma bilgisini ekleyin: örnek *"Orange County · Local pickup & delivery · DM to order"*. ("Free delivery" yazılmaz: F06 kuralı, onay gerekiyor.)
- Instagram'da "Location" ve iletişim butonu, öne çıkan hikâyeler: **How to order locally**, **Ritual guide**, **Where to find us** (ortak salonlar, pop-up tarihleri).
- Gönderi ve videolarda **konum etiketi** (Irvine, Newport Beach, Costa Mesa, Huntington Beach, Tustin vb.) kullanın. Konum etiketi, o konumu arayan kişilere içerik gösterir.

**İçerik planı (haftalık, ilk 8 hafta):**
| Gün | Format | Fikir |
|---|---|---|
| 2 gün | Reels/TikTok 15–30 sn | "AM ritual in 60 seconds", doku yakın çekimi, ürün sırası |
| 1 gün | Yerel içerik | Ortak esthetician'ın kısa tavsiyesi (onaylı metinle), OC sabah ışığında çekim |
| 1 gün | Carousel | İçerik bilgisi: Vitamin C nasıl saklanır, AM/PM sırası (iddia değil, kullanım bilgisi) |
| 1 gün | Story | Pickup/delivery günleri, stok durumu, pop-up duyurusu |

**Yerel etkileşim taktiği (ücretsiz):**
- OC güzellik ve yaşam hesaplarının gönderilerine her gün 15 dakika anlamlı yorum.
- Yerel etiketler: `#orangecountyskincare #irvineskincare #newportbeachbeauty #ocesthetician #huntingtonbeachlocal` (etiket hacmi doğrulanmadı, VARSAYIM; ilk 2 haftada her birinin son gönderi yoğunluğu kontrol edilmeli).
- DM sipariş akışı: hazır cevap şablonu → Shopify'da taslak sipariş (draft order) veya POS ödeme bağlantısı (bkz. [LOCAL_STOCK_PLAN §3](LOCAL_STOCK_PLAN.md)).

**Ücretli:**
- **TikTok:** kampanya günlük min. **$50**, reklam grubu min. **$20** ([kaynak](https://ads.tiktok.com/help/article/budget?lang=en)). En küçük bütçe senaryosunda bile mümkün değil. **Öneri: TikTok'ta ücretli reklam yok.**
- **Meta (Instagram/Facebook):** küçük günlük bütçelerle yarıçap hedeflemesi mümkün. Yalnızca C senaryosunda, 60. günden sonra, profil ziyaretçilerini ve video izleyenleri yeniden hedefleyen $3/gün test öneriyorum. Meta'nın kendi minimumlarını kampanya kurulurken kontrol edin (bu çalışmada resmî Meta sayfası okunmadı).

### 1.3 Esthetician, spa, kuaför ve butik ortaklıkları

**Neden en güçlü kanal:** Esthetician'ın müşterisi zaten cilt rutini için tavsiye bekliyor ve düzenli geri geliyor. Selfnamed'in kendi sitesinde de "Spas & estheticians", "Beauty salons" başlıkları var; yani bu kitle private label ürün satmaya alışık.

**Üç ortaklık modeli (birini seçmek sahip kararı):**

| Model | Nasıl çalışır | Ardora'ya etkisi (ikili sepet $68) | Ne zaman uygun |
|---|---|---|---|
| **A. Referans kodu (önerilen başlangıç)** | Ortak kendi kodunu verir (ör. `GLOWJESS`), müşteri Ardora'dan alır, ortak %15–20 pay alır | %20 pay = $13.60; pickup katkısı $30.93 → **$17.33** | İlk 2–3 ortak; stok riski yok |
| B. Konsinye | Ürün ortakta durur, satılınca ödeme yapılır | Stok dışarıda, takip zor; kayıp riski | Güvenilen, düzenli satış yapan ortak |
| C. Toptan (wholesale) | Ortak ürünü indirimli satın alır (genelde perakendenin ~%50'si, VARSAYIM) | Birim katkı düşük ama nakit peşin | 3 ay düzenli talepten sonra |

**Tester kiti (ortak başına, VARSAYIM ~$40):** 2 tam boy tester (ör. Vitamin C Serum + Hydration Gel), tek kullanımlık spatulalar, 20 adet QR kartı (ortağın kodu ile), küçük masa standı. Tester şişelere "TESTER – NOT FOR SALE" etiketi.

**Yaklaşım (sırayla):**
1. Liste: evinizin 10 mil çevresinde, Instagram'da aktif, bağımsız (zincir olmayan) esthetician, lash/brow stüdyosu, küçük spa, kuaför ve butik — 30 isim.
2. Önce Instagram'dan takip + 1 hafta yorum, sonra kısa DM.
3. Kabul edenlere 15 dakikalık yüz yüze tanışma, kit teslimi.
4. 2. ve 6. haftada kontrol: kaç kod kullanıldı, tester bitti mi.

**DM taslağı (İngilizce, müşteriye/ortağa görünen metin; iddia ve F06 kurallarına uygun):**
> Hi [Name], I'm Arda from Ardora Wellness, a small skincare brand based here in Orange County. I love how you talk about simple, consistent routines. Would you be open to trying our Vitamin C Serum and Hydration Gel? If you like them, we offer a personal code for your clients and a share of every order. No stock to hold. Happy to drop off testers this week.

**Ortaklıkta dikkat:** Ortak ürün hakkında Ardora'nın onaylı iddialarının dışına çıkmamalı (ör. "leke tedavi eder" gibi ilaç iddiası). Kısa bir "claims sheet" verin. Selfnamed de iddiaların markanın sorumluluğunda olduğunu yazıyor ([Selfnamed yardım](https://help.selfnamed.com/en/articles/18445057-who-is-responsible-if-there-s-a-problem-with-a-product-i-sell)).

### 1.4 Pop-up etkinlikler, beauty market'ler ve yerel fuarlar mantıklı mı?

**Kısa cevap:** İlk 30 günde hayır; 45.–60. günden sonra, en az 3 ortaklık ve 10+ müşteri yorumu oluştuktan sonra **evet, ayda en fazla 1–2 gün**.

| Konu | Bulgu | Kaynak |
|---|---|---|
| Stant ücreti (OC) | Mahalle pop-up'ı $75–125; seçilmiş (curated) market $125–250; tatil/festival $250+ (tek gün) | Bir market organizatörünün yazısı, resmî değil: [Dreamers Markets](https://www.dreamersmarkets.com/state-of-socal-markets-2026), [OC vendor rehberi](https://www.dreamersmarkets.com/blog/how-to-become-a-vendor-orange-county) |
| Ek ekipman | Masa, sandalye, tente, ağırlık, elektrik çoğu zaman stant ücretine dahil değil | Aynı kaynak |
| Sigorta | Birçok market $1M genel sorumluluk sigortası istiyor | Aynı kaynak |
| Satış izni | Her etkinlik yeri için seller's permit **alt izni (sub-permit)** gerekir; ücretsiz. Etkinlik operatörüne CDTFA-410-D bilgisi verilir | [CDTFA Temporary Sellers](https://cdtfa.ca.gov/industry/temporary-sellers) |
| Kart ile ödeme | Shopify POS, Basic planda yüz yüze kart oranı **%2.6 + 10¢** | [Shopify POS payments](https://www.shopify.com/pos/payments) |

**Pop-up başabaş hesabı:** Üçlü ritüel pickup katkısı $47.95, ikili $30.93. $190'lık bir gün (stant $150 + ekipman/baskı $40, VARSAYIM) için yaklaşık **5 ikili sepet ya da 4 üçlü ritüel** başabaş noktasıdır. Bu sayıya ulaşılmayan bir market tekrarlanmamalı.

**Pop-up seçimi:** Kitle (25–45 yaş, kendine bakım harcaması yapan) ve "curated" yapı önemli. Yemek ağırlıklı gece pazarları (ör. OC Night Market) skincare için zayıf aday; makers/lifestyle marketleri daha uygun (VARSAYIM, ilk etkinlikte ölçülecek).

### 1.5 Numune ve influencer iş birlikleri

**Numune:**
- Selfnamed'de numuneler tam ürün siparişi olarak geliyor ("Order samples of any product", [Selfnamed sample sets](https://www.selfnamed.com/en/sample-sets)); ayrı mini boy görmedim.
- **Ürünü küçük kaplara bölmeyin.** Kendi doldurduğunuz kap için siz "packer" olursunuz; etiket (içerik listesi, isim-adres, net miktar) ve güvenlik sorumluluğu size geçer ([FDA etiket özeti](https://www.fda.gov/cosmetics/labeling-regulations/summary-labeling-requirements)). Hijyen ve mikrobiyolojik risk de var.
- **Önerilen yöntem:** Tam boy tester + tek kullanımlık spatula/pipet, pop-up ve ortak salonlarda yerinde deneme. Satın alma kararına yakın müşteriye "ilk siparişte küçük indirim kodu" (ör. %10), ücretsiz ürün yerine.

**Influencer / creator:**
- Hedef: OC'de yaşayan **1k–10k takipçili** mikro creator'lar (yerel kitlesi gerçek olan). Takipçi sayısından çok yorumların yerelliği ve etkileşim önemli.
- Teklif: 1 ürün seti + kişisel kod (%10 müşteri indirimi + her siparişten pay). Ücretli gönderi yok.
- **FTC kuralı:** Ücretsiz ürün alan creator, ilişkiyi açıkça belirtmeli (#ad, "gifted" vb.). Bunu yazılı olarak söyleyin ([FTC Disclosures 101](https://ftc.gov/business-guidance/resources/disclosures-101-social-media-influencers/)).
- Creator'a da iddia listesi verin; "acne'yi tedavi eder", "leke siler" gibi ilaç iddiaları yasak.
- Kişisel veriler (isim, adres) bu depoya yazılmaz; ayrı özel listede tutulur.

### 1.6 En düşük bütçeyle ilk 10, 50 ve 100 local müşteri

Not: aile, yakın arkadaş ve test siparişleri **müşteri sayılmaz** (V8.8 kuralı ile aynı).

| Hedef | Plan | Tahmini harcama | Tahmini süre |
|---|---|---|---|
| **İlk 10** | (1) Yakın çevrenin çevresi: 20 kişiye kişisel mesaj, "bir arkadaşına öner, ikiniz de $5 kazanın" (2) 1 ev/stüdyo deneme günü, 6–8 davetli (3) Instagram'da "How to order locally" hikâyesi | $50–150 (tester + basılı kart + ikram) | 2–4 hafta |
| **İlk 50** | + 3–4 esthetician/salon ortağı (referans kodu) + 1 pop-up + 4 mikro creator + haftada 5 içerik | $300–500 | 6–10 hafta |
| **İlk 100** | + 6–8 ortak + ayda 1–2 pop-up + yönlendirme programı tüm müşterilere + $3/gün Meta yeniden hedefleme + tekrar siparişi hatırlatma (rutin bitiş, 30 ml ≈ 6–8 hafta, doğrulanacak) | $700–1,000 toplam | 12–16 hafta |

---

## 2. Local teslimat (özet)

Ayrıntı ve tüm hesaplar: **[LOCAL_DELIVERY_COMPARISON.md](LOCAL_DELIVERY_COMPARISON.md)**.

- **Varsayılan: Teslim alma (pickup)** — maliyet $0.
- **Elden teslim:** 0–5 mil, haftada 2 sabit teslim penceresi (ör. Salı/Cumartesi akşamı), IRS 2026 oranıyla 8 mil gidiş-dönüş ≈ $5.80 ([IRS](https://www.irs.gov/newsroom/irs-sets-2026-business-standard-mileage-rate-at-725-cents-per-mile-up-25-cents)).
- **Kurye:** Uber Direct Dashboard veya DoorDash Drive, yalnızca ≥ $68 sepette veya ücreti müşteri öderse. Uber Direct'in Shopify uygulaması **Shopify Plus** istiyor ([Shopify App Store](https://apps.shopify.com/uber-direct)); bizim için uygun değil.

---

## 3. Stok ve sipariş yönetimi (özet)

Ayrıntı: **[LOCAL_STOCK_PLAN.md](LOCAL_STOCK_PLAN.md)**.

- **Faz 1 (önerilen):** Local satış için Selfnamed'e bağlı olmayan ayrı "gölge SKU"lar (ör. `L-A5857`), yalnızca POS ve taslak sipariş kanalında, "OC Local Stock" konumunda. Selfnamed bu ürünleri hiç görmez → yanlışlıkla Selfnamed siparişi oluşamaz.
- **Faz 2 (sonra, şartlı):** Aynı ürünü online mağazada Local Delivery/Pickup ile satmak; ancak Selfnamed destek ekibi yazılı olarak doğrularsa ve otomatik fulfillment kapalıyken.
- **İlk stok önerisi:** 3 SKU, 25 adet (Selfnamed Pro toplu indirim eşiği): Vitamin C Serum, Double Hydration Boost Gel, Peptide AM/PM Cream. İniş maliyeti **$341–417** (toplu indirim %20 / %0, VARSAYIM).

---

## 4. Yasal ve operasyonel gereklilikler

> Bu bölüm hukuki danışmanlık değildir. Resmî kaynaklardan derlenmiştir; başvuru öncesi ilgili kurumla veya bir muhasebeci/avukatla doğrulayın. Sahibin yaşadığı şehir bilinmediği için şehir örnekleri verildi.

### 4.1 Satış izni ve satış vergisi (California)

| Gereklilik | Ne diyor | Kaynak |
|---|---|---|
| **Seller's permit** | 12 ayda 3+ vergiye tabi satış yapan çoğu satıcının sürekli izne ihtiyacı var. İzin ücretsiz. Etkinlik yerleri için ücretsiz alt izin | [CDTFA Temporary Sellers](https://cdtfa.ca.gov/industry/temporary-sellers), [CDTFA Obtaining a Seller's Permit](https://cdtfa.ca.gov/taxes-and-fees/faqseller.htm), [ca.gov başvuru](https://www.ca.gov/departments/287/services/26/) |
| **Satış vergisi oranı (OC)** | 1 Ekim 2026 itibarıyla çoğu OC şehri **%7.75**; Buena Park, Fountain Valley, Garden Grove, La Habra, Placentia **%8.75**; Santa Ana, Seal Beach, Los Alamitos **%9.25**. Vergi teslim edilen adrese göre değişir | [CDTFA oran tablosu](https://cdtfa.ca.gov/taxes-and-fees/rates.aspx) |
| **Teslimat ücreti vergisi** | Kendi aracınızla teslimde teslimat ücreti **vergiye tabi**. Ortak taşıyıcı (common carrier) ile, ayrı gösterilen ve gerçek maliyeti aşmayan ücret vergisiz. Uber/DoorDash gibi üçüncü taraflar sayfada açıkça ele alınmıyor → CDTFA'ya sorulmalı | [CDTFA Publication 100](https://cdtfa.ca.gov/formspubs/pub100/applying-sales-tax.htm) |
| **Shopify'da vergi** | Local satışlar Shopify Tax ile teslim adresine göre hesaplanmalı; POS satışlarında konum adresi esas alınır (ayar onayla yapılacak) | — (uygulama adımı) |

### 4.2 İşletme izinleri (şehir / ilçe)

| Gereklilik | Bulgu | Kaynak |
|---|---|---|
| **Şehir business license** | Şehre göre değişir. **Irvine:** evden çalışan işletme de lisans almalı ve Home Occupation Standards'a uymalı; küçük işletme ücreti **$78.37** (yeni ve yenileme, $4 eyalet ADA ücreti dahil). **Laguna Niguel:** business license yok, home occupation permit var. **Santa Ana:** önce Home Occupation Permit, sonra business license | [Irvine](https://www.cityofirvine.gov/node/2161), [Laguna Niguel](https://cityoflagunaniguel.org/1810/No-Business-License), [Santa Ana](https://www.santa-ana.org/question/what-is-a-home-occupation-permit-and-who-is-required-to-have-one) |
| **Unincorporated OC** | İş lisansları Sheriff's Department'ta, yalnızca bazı işletme türleri için. Konut bölgesinde yalnızca izin verilen home occupation'lar (Zoning Code 7-9-146.6) | [OC Development Services FAQ](https://pwds.oc.gov/service-areas/oc-development-services/permitting-services/faqs) |
| **Fictitious Business Name (DBA)** | İşletme sahibinin soyadını içermeyen bir adla (ör. "Ardora Wellness", şirket değilse) satış yapılıyorsa OC Clerk-Recorder'a dosyalanır. Ücret **$23** (31 Aralık 2026'ya kadar eFBN ödenirse), **1 Ocak 2027'den itibaren $30**; dosyalamadan sonra 45 gün içinde gazetede 4 hafta ilan | [OC Clerk-Recorder FBN](https://ocrecorder.com/services/fictitious-business-name) |
| **LLC / şirket** | Bu çalışmada araştırılmadı. Ardora zaten bir şirket olarak kayıtlıysa FBN gerekmeyebilir | — |

### 4.3 Evden stok tutma ve satış

- Home occupation kuralları şehirden şehre değişir; çoğu müşteri trafiğini, tabela ve depolamayı sınırlar. Irvine'in standartları bir PDF'te; detayı okumadan **evden pickup** sunmayın, Planning ekibine sorun (949-724-6308, [Irvine](https://www.cityofirvine.gov/node/2161)).
- **Pratik öneri:** Müşteri pickup'ını evde değil, halka açık bir noktada (kafe, alışveriş merkezi otoparkı) sabit saatlerde yapın. Bu hem home occupation riskini hem de ev adresi gizliliğini çözer. Shopify'da pickup konumunun adresi müşteriye gösterilir; bu yüzden ev adresini pickup konumu olarak açmayın (bkz. [LOCAL_DELIVERY_COMPARISON §2.2](LOCAL_DELIVERY_COMPARISON.md)).
- Evde depolama için eyalet düzeyinde ayrı bir kozmetik deposu lisansı bulamadım. FDA tesis kaydı **üretici ve işleyiciler** için ([FDA Registration & Listing](https://www.fda.gov/cosmetics/registration-listing-cosmetic-product-facilities-and-products)); kapalı ürünü depolayıp satan bir perakendeci bu tanımda görünmüyor. Ürünü açıp yeniden paketlerseniz durum değişir (§1.5).
- Ev sigortası ticari stoku kapsamayabilir; sigortacıya sorun.

### 4.4 Kozmetik etiketleme ve FDA / MoCRA

| Konu | Bulgu | Kaynak |
|---|---|---|
| **Zorunlu etiket öğeleri** | Ürün kimliği (ön panel), net miktar (ABD birimi, oz), İngilizce içerik listesi, üretici/paketleyici/dağıtıcı adı ve adresi ("Distributed by" vb.), gerekli uyarılar, ithal ise menşe ülke | [FDA Summary of Labeling Requirements](https://www.fda.gov/cosmetics/labeling-regulations/summary-labeling-requirements), [21 CFR 701](https://www.ecfr.gov/current/title-21/chapter-I/subchapter-G/part-701) |
| **Responsible Person (ABD)** | Selfnamed'in ABD sorumlu kişisi POD Skincare Lab Inc. (Lewes, DE). Selfnamed ürünleri FDA'ya kendisi listeliyor; tesis FEI 3032756209. Sorumlu kişi bilgisi etiketin kilitli teknik alanında | [Selfnamed: Selling in the US](https://help.selfnamed.com/en/articles/18696206-selling-selfnamed-products-in-the-us-fda-mocra-fei-numbers-and-spf), [Selfnamed: RP details](https://help.selfnamed.com/en/articles/18696203-responsible-person-details-for-your-product-pages-and-marketplaces-eu-uk-us) |
| **Kim neyden sorumlu** | Selfnamed: ürün kusuru, formül, ürün güvenliği. Ardora: marka, mağaza, ambalaj ve pazarlamadaki iddialar. Selfnamed markayı kendi sigortasına eklemiyor → **Ardora kendi ürün sorumluluk sigortasını almalı** | [Selfnamed: responsibility](https://help.selfnamed.com/en/articles/18445057-who-is-responsible-if-there-s-a-problem-with-a-product-i-sell) |
| **MoCRA küçük işletme muafiyeti** | Son 3 yılda ABD kozmetik satışı ortalama < $1,000,000 (enflasyona göre) olanlar kayıt/listelemeden muaf; **göz mukozasına düzenli temas eden** ürünlerde muafiyet yok | [21 U.S.C. 364h](https://uscode.house.gov/us/usc/119-124/t21/s364h/) |
| **Ciddi yan etki bildirimi** | Sorumlu kişi ciddi yan etkiyi 15 iş günü içinde FDA'ya bildirir. Pratikte: Ardora müşteriden gelen her tepki şikâyetini sipariş ve **parti numarasıyla** hemen Selfnamed'e iletmeli | [FDA MoCRA](https://www.fda.gov/cosmetics/cosmetics-laws-regulations/modernization-cosmetics-regulation-act-2022-mocra), [Selfnamed](https://help.selfnamed.com/en/articles/18445057-who-is-responsible-if-there-s-a-problem-with-a-product-i-sell) |
| **California Safe Cosmetics Act** | Raporlama yükümlülüğü yıllık dünya çapı kozmetik satışı **$1,000,000+** olan ve adı etikette bulunan şirketler için. Ardora şu an eşiğin altında | [CDPH CSCP](https://www.cdph.ca.gov/Programs/CCDPHP/DEODC/OHB/CSCP/Pages/WhoNeedsToSubmit.aspx) |
| **Son kullanma tarihi** | ABD'de kozmetikte son kullanma tarihi zorunlu değil; raf ömrünü belirlemek üreticinin sorumluluğu | [FDA Shelf Life](https://www.fda.gov/cosmetics/cosmetics-labeling/shelf-life-and-expiration-dating-cosmetics?) |

**Açık kontrol:** Selfnamed sayfası ABD siparişlerinin Charlotte'ta "make, pack and ship" edildiğini yazıyor ([Selfnamed US](https://www.selfnamed.com/en/private-label-cosmetics-us)); önceki çalışmada Latvia üretimi not edilmişti. Menşe ülke ifadesi için Selfnamed'e yazılı soru gerekli. "Made in USA" sahip onayı olmadan kullanılmaz.

### 4.5 İade, saklama, parti/son kullanma

Ayrıntı: [LOCAL_STOCK_PLAN §6–7](LOCAL_STOCK_PLAN.md). Özet: California'da "7 gün içinde tam iade/değişim" beklentisini karşılamayan iade politikası görünür şekilde yazılmalı; sağlık nedeniyle yeniden satılamayan ürünler istisna ([DCA Legal Guide S-6](https://www.dca.ca.gov/publications/legal_guides/s_6.shtml)).

---

## 5. Satış hedefleri

### 5.1 Birim ekonomisi (local, TASLAK maliyetler)

Kaynak: [yerel-siparis-katki.csv](../../veri/local-sales/yerel-siparis-katki.csv). Toplu indirim %0 (temkinli), 0–5 mil.

| Sepet (TASLAK fiyat) | Pickup | Elden teslim | DoorDash Drive | Uber Direct | Selfnamed online (referans) |
|---|---|---|---|---|---|
| Tek ürün $34 | $14.22 | $8.11 | $4.16 | $0.91 | $6.76 |
| İkili $68 | **$30.93** | $24.73 | $20.78 | $17.53 | $24.88 |
| Üçlü ritüel $102 | **$47.95** | $41.64 | $37.69 | $34.44 | $43.29 |

Dahil: ürün iniş maliyeti (ürün + $1.50/adet gelen kargo, VARSAYIM), ödeme komisyonu (GERÇEK oranlar), local ambalaj $1.50 (VARSAYIM), teslimat. **Hariç:** satış vergisi (müşteriden alınıp devlete ödenir), sahibin zamanı, ortak komisyonu (bütçe tablosunda ayrıca düşüldü), sabit giderler.

**Minimum kârlı sipariş** ([min-karli-sepet.csv](../../veri/local-sales/min-karli-sepet.csv), $15 katkı hedefi): pickup **$34**, elden teslim 0–5 mil **$47**, DoorDash 0–5 mil **$55**, Uber Direct 0–5 mil **$62**.

### 5.2 Bütçe senaryoları (90 gün, yalnızca local pazarlama)

Kaynak: [butce-senaryolari.csv](../../veri/local-sales/butce-senaryolari.csv). Ortalama sepet $79.33 (1/3 üçlü, 2/3 ikili, VARSAYIM), pickup ağırlıklı ortalama katkı $36.60, 90 günde tekrar sipariş %15 (VARSAYIM). Ortak kaynaklı siparişlerden %20 pay, yönlendirme siparişlerinden $5 ödül düşüldü.

| Senaryo | Harcama | Kanal dağılımı | Yeni müşteri (temel / temkinli) | Harmanlanmış CAC (temel / temkinli) | 90 gün katkı, pazarlama sonrası (temel / temkinli) |
|---|---|---|---|---|---|
| **A: $0–250** | $200 | Yakın çevre $60, 2 ortak kiti $80, deneme günü $40, yedek $20 | 28 / 14 | $7.14 / $14.28 | $816 / $308 |
| **B: $250–500** | $500 | Yakın çevre $80, 4 kit $160, 1 pop-up $190, 4 creator $60, yedek $10 | 49 / 24 | $10.20 / $20.83 | $1,253 / $379 |
| **C: $500–1,000** | $1,000 | Yakın çevre $100, 6 kit $240, 2 pop-up $380, 8 creator $120, Meta $90, yedek $70 | 81 / 40 | $12.34 / $25.00 | $1,965 / $464 |

**Bu rakamlara dahil olmayanlar (ayrıca bütçelenmeli):** açılış stoğu ($341–417, ama stok satıldıkça katkıya dönüşür), şehir lisansı (ör. Irvine $78.37), FBN ($23–30 + gazete ilanı, ilan ücreti araştırılmadı), sorumluluk sigortası (fiyat araştırılmadı), POS kart okuyucu (gerekirse).

**CAC tavanı:** Pickup ağırlıklı local siparişte ilk siparişte başabaş CAC ≈ **$30** (ikili sepet, ortak payı yok). Bütün senaryolar temkinli verimde bile bu tavanın altında. Ana risk verim varsayımlarının kendisi; 30. gün kapısında kontrol edilecek.

### 5.3 30 / 60 / 90 gün planı

Gün 0 = local satışın başladığı gün (seller's permit, lisans ve ilk stok hazır olduğunda).

| Dönem | Odak | Somut işler | Hedef (temel / temkinli) | Ölçüm |
|---|---|---|---|---|
| **Gün −14 → 0** | Hazırlık (onaylarla) | Seller's permit, şehir lisansı, sigorta teklifi; ilk stok siparişi; gölge SKU taslağı; DM şablonları; pickup noktası; claims sheet | — | Kontrol listesi |
| **1–30** | İlk 10 müşteri + ortak bulma | Yakın çevre yönlendirme; 1 deneme günü; 30 ortak listesi → 8 DM/hafta; 2 ortak kiti; haftada 5 içerik | 10–15 müşteri / 6; 2 ortak | Shopify: `local` etiketli siparişler; kod kullanımları |
| **31–60** | Ortaklık ve sosyal kanıt | 4 ortak; 4 mikro creator; ilk pop-up (B/C); müşteri yorumları (izinle); tekrar sipariş hatırlatması | Kümülatif 30 / 15 müşteri | Kanal bazlı CAC; pop-up başabaş (≥5 ikili sepet) |
| **61–90** | Ölçek ve tekrar | 6+ ortak; ayda 1–2 pop-up; tüm müşterilere yönlendirme; Meta $3/gün test (yalnızca C) | Kümülatif 49 / 24 müşteri (B), tekrar oranı ≥ %15 | Tekrar sipariş oranı, ortalama sepet ≥ $75 |

**Karar kapıları:**
| Gün | Ölçü | Eşik altı ise |
|---|---|---|
| 30 | Ortak başına kod kullanımı | < 2 → teklifi değiştir (tester yerine ortak için ücretsiz tam boy ürün) veya ortağı bırak |
| 45 | Pop-up satış adedi | < 5 ikili sepet eşdeğeri → o tür etkinliği tekrarlama |
| 60 | Kurye siparişlerinin katkısı | < $15 → kurye minimum sepetini yükselt veya ücreti müşteriye yansıt |
| 90 | Tekrar sipariş | < %10 → rutin bitiş hatırlatma akışı, ikinci ürün önerisi |

### 5.4 Hangi kanaldan başlamalıyız?

**Öneri: Yakın çevre yönlendirmesi + esthetician/salon referans kodu, teslim alma ağırlıklı.**

Gerekçe:
1. **Nakit:** İlk 10 müşteri $50–150 ile mümkün; pop-up tek günü $190 ister.
2. **Marj:** Pickup, Selfnamed online kargodan bile kârlı (ikili sepette $30.93 vs $24.88).
3. **Güven:** Yeni, yorumsuz bir marka için uzman tavsiyesi reklamdan daha inandırıcı; esthetician kanalı tekrar eden trafik getirir.
4. **Öğrenme:** Ortak ve yakın çevre müşterilerinden gelen geri bildirim, Hero Product seçimini (bkz. [LOCAL_STOCK_PLAN §4](LOCAL_STOCK_PLAN.md)) gerçek veriyle doğrular.
5. **Risk:** Stok küçük (25 adet), kurye hesabı veya uygulama gerekmez; Faz 1 sistemi Selfnamed'e yanlış sipariş riskini sıfırlar.

---

## 6. Sahibin onayını bekleyen kararlar

| # | Karar | Önerim |
|---|---|---|
| L01 | Local satış başlasın mı, hangi bütçe (A/B/C)? | B ($500), A ile başlayıp 30. günde B'ye geç |
| L02 | Ortaklık modeli ve pay oranı | Referans kodu, %15–20 |
| L03 | Local teslimat ücreti politikası (müşteriye görünen metin) | Önerilen ücret tablosu [LOCAL_DELIVERY_COMPARISON §5](LOCAL_DELIVERY_COMPARISON.md)'te. "Free delivery / free shipping" gibi ifadeler F06 kuralı gereği sahip onayı olmadan müşteriye yazılmaz |
| L04 | Pickup noktası (ev değil, halka açık nokta) | Evet |
| L05 | İlk stok (3 SKU, 25 adet) ve satın alma | Onay sonrası Selfnamed toplu sipariş |
| L06 | Seller's permit, şehir lisansı, FBN başvuruları | Sahip başvurur (kişisel bilgi gerektirir) |
| L07 | Ürün sorumluluk sigortası teklifleri | 2–3 teklif alınsın |
| L08 | Gölge SKU'lar ve "OC Local Stock" konumunun Shopify'da oluşturulması | Faz 1, staging/kontrol listesiyle |
| L09 | Local fiyat = online fiyat mı? | Evet (fiyat tutarlılığı); local'e özel sadece paket/ritüel seti |

## 7. Kaynaklar (erişim 19 Aralık 2026)

- CDTFA: [Temporary Sellers](https://cdtfa.ca.gov/industry/temporary-sellers) · [Seller's permit FAQ](https://cdtfa.ca.gov/taxes-and-fees/faqseller.htm) · [Rates](https://cdtfa.ca.gov/taxes-and-fees/rates.aspx) · [Publication 100](https://cdtfa.ca.gov/formspubs/pub100/applying-sales-tax.htm) · [Publication 111 (etkinlik)](https://cdtfa.ca.gov/formspubs/pub111/sellers-and-vendors.htm)
- FDA: [Labeling summary](https://www.fda.gov/cosmetics/labeling-regulations/summary-labeling-requirements) · [21 CFR 701](https://www.ecfr.gov/current/title-21/chapter-I/subchapter-G/part-701) · [Registration & Listing](https://www.fda.gov/cosmetics/registration-listing-cosmetic-product-facilities-and-products) · [MoCRA](https://www.fda.gov/cosmetics/cosmetics-laws-regulations/modernization-cosmetics-regulation-act-2022-mocra) · [Shelf life](https://www.fda.gov/cosmetics/cosmetics-labeling/shelf-life-and-expiration-dating-cosmetics?) · [21 U.S.C. 364h](https://uscode.house.gov/us/usc/119-124/t21/s364h/)
- California: [CDPH Safe Cosmetics](https://www.cdph.ca.gov/Programs/CCDPHP/DEODC/OHB/CSCP/Pages/WhoNeedsToSubmit.aspx) · [DCA Legal Guide S-6](https://www.dca.ca.gov/publications/legal_guides/s_6.shtml)
- Orange County ve şehirler: [OC Clerk-Recorder FBN](https://ocrecorder.com/services/fictitious-business-name) · [OC Development Services](https://pwds.oc.gov/service-areas/oc-development-services/permitting-services/faqs) · [Irvine](https://www.cityofirvine.gov/node/2161) · [Santa Ana](https://www.santa-ana.org/question/what-is-a-home-occupation-permit-and-who-is-required-to-have-one) · [Laguna Niguel](https://cityoflagunaniguel.org/1810/No-Business-License)
- FTC: [Disclosures 101 for Social Media Influencers](https://ftc.gov/business-guidance/resources/disclosures-101-social-media-influencers/)
- IRS: [2026 mileage rate](https://www.irs.gov/newsroom/irs-sets-2026-business-standard-mileage-rate-at-725-cents-per-mile-up-25-cents)
- Platformlar: [TikTok Ads budgets](https://ads.tiktok.com/help/article/budget?lang=en) · [Shopify POS payments](https://www.shopify.com/pos/payments)
- Selfnamed: [US](https://www.selfnamed.com/en/private-label-cosmetics-us) · [Sample sets](https://www.selfnamed.com/en/sample-sets) · [US/MoCRA](https://help.selfnamed.com/en/articles/18696206-selling-selfnamed-products-in-the-us-fda-mocra-fei-numbers-and-spf) · [Responsibility](https://help.selfnamed.com/en/articles/18445057-who-is-responsible-if-there-s-a-problem-with-a-product-i-sell) · [RP details](https://help.selfnamed.com/en/articles/18696203-responsible-person-details-for-your-product-pages-and-marketplaces-eu-uk-us)
- Resmî olmayan (yalnızca yön gösterici): [Dreamers Markets SoCal 2026](https://www.dreamersmarkets.com/state-of-socal-markets-2026) · [Dreamers OC vendor rehberi](https://www.dreamersmarkets.com/blog/how-to-become-a-vendor-orange-county)
