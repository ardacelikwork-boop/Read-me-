# Pazartesi 21 Aralık — Shopify staging kontrol listesi (V8.8)

**Kural:** Canlı mağaza yayında kalır. Hiçbir adım tema yayınlamaz, ürün aktifleştirmez, Selfnamed'e sipariş göndermez veya para harcamaz. Her **[ONAY]** işaretli adım Arda'nın o gün ayrıca verdiği onayla yapılır.

Bu liste V8.7 [entegrasyon paketi](../../veri/v8.7/05-entegrasyon/ENTEGRASYON_PAKETI.md) ve [Pazartesi görünümü](../../veri/v8.7/07-lansman/pazartesi-21-aralik-teknik-hazirlik.md) üzerine kurulu; oradaki doğrulanmış bilgiler burada tekrarlanmadı, adımlara çevrildi.

İşaretler: 🟢 yerelde yapılabilir · 🔴 **GERÇEK ORTAM GEREKİR** (Shopify hesabı, mağaza veya Selfnamed paneli) · 💲 para harcar

## A. Başlamadan önce (Pazar akşamına kadar)

| # | Kontrol | Tür | Sorumlu | Durum |
|---|---|---|---|---|
| A1 | Pazar finans toplantısı kararları yazıldı (bütçe, D04, F10, fiyatlar onaysız kalabilir) | 🟢 | Arda | ☐ |
| A2 | V8.7 paketinin Optik denetimi okundu; P0 bulgu varsa staging ertelenir | 🟢 | Arda / Optik | ☐ |
| A3 | Kullanılacak tema ZIP'i belirlendi (V8.6 tema, V8.7'de değişmedi) ve SHA-256 kaydedildi | 🟢 | Claude | ☐ |
| A4 | Gizli anahtar taraması: tema ZIP'i ve Read-me- deposu (Gitleaks veya elle) | 🟢 | Claude | ☐ |
| A5 | Geri dönüş planı okundu ([KURULUM_VE_GERI_DONUS.md](../v8.7/KURULUM_VE_GERI_DONUS.md)) | 🟢 | Arda | ☐ |

## B. Erişim ve yedek

| # | Kontrol | Tür | Durum |
|---|---|---|---|
| B1 | **[ONAY]** Claude'a hangi erişimin verileceği: önerilen yol, Arda'nın kendi bilgisayarında Shopify CLI veya Shopify Admin'den elle yükleme. Claude'a mağaza tokeni verilmez | 🔴 | ☐ |
| B2 | Canlı temanın yedeği indirildi (Online Store > Themes > Download theme file) ve dosya adı/tarihi kaydedildi | 🔴 | ☐ |
| B3 | Mağaza planı ve ödeme ayarları ekran görüntüsü (değiştirmeden) | 🔴 | ☐ |
| B4 | Settings > General > Order processing: **"Automatically fulfill the order's line items" KAPALI** olduğu doğrulandı | 🔴 | ☐ |
| B5 | Selfnamed uygulaması kurulu mu? Kuruluysa otomatik fulfillment ayarına dokunulmadı | 🔴 | ☐ |

## C. Yayımlanmamış tema (staging)

| # | Kontrol | Tür | Durum |
|---|---|---|---|
| C1 | **[ONAY]** Tema ZIP'i **yayımlanmamış** tema olarak yüklendi (Add theme > Upload zip, ya da `shopify theme push --unpublished`). "Publish" düğmesine basılmadı | 🔴 | ☐ |
| C2 | Önizleme bağlantısı alındı; yalnız ekip içinde | 🔴 | ☐ |
| C3 | Tema düzenleyicide (Customize) hata yok; "Ardora Design Settings" açılıyor | 🔴 | ☐ |
| C4 | Ana sayfa intro: yalnız ana sayfa, oturum başına bir kez, Atla + Esc çalışıyor | 🔴 | ☐ |
| C5 | Müşteriye görünen metinlerde yasak ifade yok (3D baskı, el yazısı not, elle paketleme, ücretsiz kargo, sahte yorum, doğrulanmamış iddia, Made in USA) | 🔴 | ☐ |
| C6 | Mobil (iPhone Safari dahil) ve masaüstü görünüm; yapışkan mobil sepete ekle | 🔴 | ☐ |
| C7 | Lighthouse mobil (önizleme bağlantısında) ve sonuçların kaydı | 🔴 | ☐ |
| C8 | axe ile erişilebilirlik taraması (önizleme bağlantısında) | 🔴 | ☐ |
| C9 | Tarayıcı konsolunda JS hatası yok | 🔴 | ☐ |
| C10 | Tema Check (yerelde, aynı ZIP) 0 hata | 🟢 | ☐ |

**Bilinmesi gereken:** Yayımlanmamış tema mağazanın gerçek ürün, müşteri ve sipariş verisini görür. Ayrı bir veri ortamı değildir. Bu yüzden ürünler Draft kalmalı ve önizlemede sipariş verilmemeli.

## D. Ürünler (Selfnamed → Shopify), sipariş göndermeden

| # | Kontrol | Tür | Durum |
|---|---|---|---|
| D1 | **[ONAY]** 9 ürün Selfnamed panelinden **Draft** olarak gönderildi (Shopify'da elle ürün açılmadı) | 🔴 | ☐ |
| D2 | Her ürünün SKU'su Selfnamed'deki ile aynı (S0102, A5848, A5857, A5861, S0024, A5817, A5876, S0143, S0012) ve **değiştirilmedi** | 🔴 | ☐ |
| D3 | Varyant olarak gruplanmadı; her ürün ayrı liste | 🔴 | ☐ |
| D4 | Salt okunur ürün dışa aktarımı alındı; `shopify_plan.py` dry run farkı çıkarıldı; Arda farkı onayladı | 🔴→🟢 | ☐ |
| D5 | Fiyatlar onaysız kaldı veya Pazar kararına göre elle girildi (CSV ile fiyat/SKU yazılmaz) | 🔴 | ☐ |
| D6 | Setlerin (S0143, S0012) Shopify'da tek SKU olarak geldiği ve içerik listesi görüldü (V8.7'de doğrulanamamıştı) | 🔴 | ☐ |
| D7 | Teslimat profilleri Selfnamed senkronuyla geldi; kargo ücretleri ekran görüntüsü | 🔴 | ☐ |

## E. Selfnamed'e gerçek sipariş göndermeden test planı

Selfnamed'de **test modu yok**: fulfillment için Selfnamed'e giden her sipariş üretilir ve ücretlendirilir (help.selfnamed.com, V8.7'de doğrulandı). Bu yüzden test üç ayrı katmanda yapılır.

| Katman | Ne test edilir | Nerede | Selfnamed'e gider mi | Durum |
|---|---|---|---|---|
| E1. Yerel | Founders eşiği, puan, hediye kademesi, %10 kupon, iade/iptal etkisi, webhook imzası, tekrar işlem engeli | `kaynak/founders-server` testleri (536) + CI taslağı | Hayır | 🟢 Geçti (V8.8) |
| E2. Ayrı development store 🔴 | Sepet, checkout, indirim kodları, vergi/kargo hesabı, sipariş onay e-postası, iptal ve iade akışı | **Selfnamed uygulaması kurulu olmayan** ayrı dev store, Bogus Gateway | Hayır (uygulama yok) | ☐ **[ONAY]** dev store açılması |
| E3. Gerçek mağazada salt okuma 🔴 | Ürün eşlemesi, SKU, set içeriği, teslimat profilleri | Gerçek mağaza, Draft ürünler | Hayır (sipariş yok) | ☐ |
| E4. Numune siparişi 🔴💲 | Uçtan uca fulfillment, etiket, kutu, süre, takip | Selfnamed'in önerdiği numune siparişi | **Evet, ücretli** | ☐ **Ayrı harcama onayı**, Pazartesi kapsamı dışında |

**Gerçek mağazada yasak olanlar (Pazartesi):** test siparişi, Bogus Gateway'i canlı mağazada açmak, otomatik fulfillment'ı açmak, ürünü Active yapmak, temayı yayınlamak.

**Test siparişlerinin ayrılması:** Dev store'daki her test siparişine `test` etiketi; e-posta adresleri `+test` takma adlı ekip adresleri. Gerçek müşteri verisi kullanılmaz.

## F. Gerçek ortam gerektiren testler (yerelde kanıtlanamayanlar)

| Test | Neden yerelde yapılamaz | Ne zaman |
|---|---|---|
| Gerçek Liquid render ve tema düzenleyici | Shopify sunucusu gerekir | Pazartesi (C1–C9) |
| Selfnamed ürün senkronu ve SKU eşlemesi | Selfnamed paneli | Pazartesi (D1–D7) |
| Checkout, vergi, kargo, indirim birleşimi | Shopify checkout | Dev store (E2) |
| Founders sunucusunun App Proxy imzası ve müşteri kimliği | Shopify app kurulumu | Ayrı onay, Pazartesi sonrası |
| Zorunlu gizlilik webhook'ları (`customers/redact` vb.) | Shopify app kurulumu | Ayrı onay |
| Fulfillment, paket içeriği, kart/hediye ekleme (F03) | Gerçek sipariş | Numune siparişi (E4) |
| Gerçek kargo süresi ve maliyeti | Gerçek gönderi | Numune siparişi |
| E-posta teslim edilebilirliği | Gerçek gönderim | Dev store / yayından önce |

## G. Lansmanı engelleyen riskler (önem sırasıyla)

| # | Risk | Etki | Olasılık | Azaltma | ID |
|---|---|---|---|---|---|
| 1 | Gerçek maliyetler bilinmiyor (ürün faturası, ambalaj, kart, hediye) | Her satış zarar olabilir | Yüksek | Pazar faturaları Profit Lab'e; fiyatlar ancak bundan sonra onaylanır | B08, F02 |
| 2 | Hukuki: marka adı benzerlik kontrolü ve işletme/vergi kaydı tamamlanmadı | Satış durdurulabilir | Orta | Avukat yanıtı ve kayıtlar yayından önce | A03, A04 |
| 3 | Ürün etiketi, INCI, uyarılar ve kozmetik iddia uyumu | Ürün sayfası/etiket hatası | Orta | Numune ve Selfnamed resmi bilgileriyle doğrulama; iddia yok | B04, C06 |
| 4 | Numuneler henüz incelenmedi (koku, doku, ambalaj) | Kahraman ürün ve fotoğraf yok | Yüksek | Numune gelince hızlı değerlendirme | B03 |
| 5 | Ürün fotoğraf/medya yok | Dönüşüm çok düşük kalır | Yüksek | Çekim planı (8 medya/ürün) | C04, C05 |
| 6 | Selfnamed SKU değişikliği veya Shopify'da elle ürün açılması | Siparişler fulfill edilmez | Orta | D2/D3 kontrolü; araçlar SKU'ya dokunmuyor | B07, G07 |
| 7 | Yanlışlıkla gerçek mağazada test siparişi + otomatik fulfillment açık | Ücretli gerçek üretim | Düşük | B4 kontrolü; testler ayrı dev store'da | G08 |
| 8 | Politikalar (iade, kargo, gizlilik, Founders şartları) son hâlinde değil | Yasal ve müşteri hizmetleri riski | Orta | Pazar kararlarından sonra metinleri sabitle | A05, D04 |
| 9 | Founders kartı tedarikçisi seçilmedi | Founders vaadi yerine getirilemez | Orta | Founders'ı kart gelene kadar "dijital üyelik" olarak başlatmak (karar) | D05, D06, D08 |
| 10 | Founders/Club sunucusu üretim ortamında değil | Üye paneli çalışmaz | Yüksek (lansman günü) | Lansmanda üye panelini kapalı tutmak, sunucuyu sonraki aşamaya almak (karar) | G05, G06, E11 |
| 11 | Herkese açık denetim deposunda gizli anahtar sızması | Güvenlik ihlali | Düşük | Her push öncesi tarama; CI'ye Gitleaks | G06 |
| 12 | Reklam CAC'i katkıyı aşıyor | Nakit kaybı | Orta-yüksek | 14/30. gün karar kapıları (hedef tablosu) | H08 |

**En kritik 3 karar (Pazartesi'den önce):** (1) gerçek maliyetler ve fiyatlar, (2) lansmanda Founders kartı fiziksel mi dijital mi, (3) üye paneli lansmanda açık mı kapalı mı.
