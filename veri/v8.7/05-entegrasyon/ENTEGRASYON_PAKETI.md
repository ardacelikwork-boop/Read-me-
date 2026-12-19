# V8.7 Shopify ve Selfnamed entegrasyon paketi (yalnız yerel)

**Durum:** Bu dosya bir plandır, hiçbir bağlantı kurulmadı. Gerçek mağaza, Shopify API, Selfnamed hesabı, ödeme, e-posta veya SMS kullanılmadı. Her gerçek adım için Arda'nın ayrı onayı gerekir (B07, G04, G07, G08). İlgili ana liste ID'leri: B07, G04, G05, G06, G07, G08, G09, G10.

## 1. Resmi kaynaklardan doğrulanan bilgiler (19 Aralık 2026'da okundu)

| Konu | Doğrulanan bilgi | Kaynak |
|---|---|---|
| Selfnamed bağlantısı | Shopify App Store'daki Selfnamed uygulaması gerekir. Ürünler Selfnamed panelinden mağazaya gönderilir. Teslimat profilleri de bu senkronla oluşturulur. | [Selfnamed Shopify manual](https://help.selfnamed.com/en/articles/10009931-shopify-dropshipping-integration-manual) |
| Ürün senkronu | Senkron tek yönlüdür (Selfnamed → Shopify). Shopify'da elle açılan ürün Selfnamed'e **bağlanamaz**. Fiyat, başlık, açıklama ve görseller Shopify'da düzenlenebilir. **SKU asla değiştirilmez**: sipariş eşleşmesi SKU'ya dayanır ve değişen SKU geri eşlenemez. | [How does product sync work](https://help.selfnamed.com/en/articles/17577506-how-does-product-sync-work-between-selfnamed-and-shopify) |
| Test modu | **Selfnamed'de test modu yok.** Fulfillment için Selfnamed'e giden her sipariş gerçekten üretilir ve ücretlendirilir. Kurulumu denemek için numune siparişi önerilir. | aynı makale |
| Varyant gruplama | Selfnamed ürünleri tek bir Shopify ürününün varyantları olarak gruplanamaz. Her ürün ayrı listede kalmalı. | [Grouping as variants](https://help.selfnamed.com/en/articles/18696208-can-i-group-selfnamed-products-as-variants-of-one-shopify-product) |
| Bundle / multipack | Shopify Bundles ve üçüncü taraf bundle uygulamaları test edilmemiş, fulfillment garanti değil. Multipack eşlenmez. | product sync makalesi |
| Otomatik fulfillment | Shopify > Settings > General > Order processing > "Automatically fulfill the order's line items" açılırsa ödenmiş siparişler kendiliğinden Selfnamed'e gider. | [Automatic fulfillment](https://help.selfnamed.com/en/articles/10550631-how-to-enable-automatic-order-fulfillment-in-shopify) |
| Stok | Selfnamed profilinde "Stock sync" ve bölge seçilirse stok durumu gerçek zamanlı gelir. | Selfnamed manual |
| Shopify `productSet` | Liste alanlarında (variants, metafields, collections) girdide olmayan kayıtları **siler**. `write_products` kapsamı gerekir. Ürün başına varsayılan sınır 2048 varyant. | [productSet 2026-10](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/productSet) |
| Zorunlu gizlilik webhook'ları | `customers/data_request`, `customers/redact`, `shop/redact`. Yanıt 200 serisi olmalı, işlem 30 gün içinde tamamlanmalı. Geçersiz HMAC'e 401 dönülmeli. Webhook'lar app TOML'da `compliance_topics` ile tanımlanır. | [Privacy law compliance](https://shopify.dev/docs/apps/build/compliance/privacy-law-compliance) |
| Dev store ödeme testi | Yeni development store'larda yalnız Bogus Gateway veya test modundaki ödeme sağlayıcısı kullanılabilir. Gerçek işlem için ücretli plana geçiş gerekir. | [Shopify changelog](https://shopify.dev/changelog/changes-to-order-and-payment-testing-on-newly-created-development-stores) |
| API sürümü | En son kararlı sürüm 2026-10, 2027-01 sürüm adayı (V8.5'te kontrol edildi, 19 Aralık 2026). | shopify.dev |

### Belirsiz kalanlar (yapılmış sayılmaz)
- Selfnamed'in kendi kartımızı veya hediyemizi aynı pakete ekleyip ekleyemeyeceği **doğrulanmadı** (F03). Yardım sayfalarında yalnız etiket ve kutu şablonları geçiyor.
- Selfnamed setlerinin (S0143, S0012) içerik listesi ve Shopify'da tek SKU olarak nasıl geldiği gerçek hesapta görülmedi.
- Siparişin Selfnamed'e ne zaman ücretlendiği (sipariş anı mı, fulfillment isteği mi) yardım sayfasında yazmıyor.
- Selfnamed'in "Request fulfilment" yerine manuel bekletme seçeneği var mı, gerçek hesapta bakılmalı.
- Shopify `ProductSetIdentifiers` alanlarının tam listesi sayfada kapalı bölümde. Bu yüzden plan `productSet` kullanmıyor.

## 2. Bu bulgulardan çıkan kurallar
1. Ürün **asla** bizim tarafımızdan yaratılmaz. Eksik ürün Selfnamed uygulamasından eklenir. Dry run "missing" der ve durur.
2. SKU, varyant ve fulfillment ayarına hiçbir araç dokunmaz. Dry run'da bu alanlar her zaman `null`.
3. Değişiklik yalnız `productUpdate` (başlık ve açıklama) ile `metafieldsSet` (ardora.*) üzerinden yapılır. `productSet` tedarikçi ürünlerinde yasak, çünkü girdide olmayan metafield ve varyantları siler.
4. Test siparişi **Selfnamed'e gitmemeli**. Staging'de otomatik fulfillment kapalı tutulur. Test siparişleri Selfnamed uygulaması kurulu olmayan ayrı bir development store'da, Bogus Gateway ile yapılır. Selfnamed tarafı yalnız numune siparişiyle doğrulanır, ve bu Arda'nın harcama onayıyla olur.
5. Setler bundle uygulamasıyla değil, Selfnamed'in kendi set SKU'su olarak satılır. Bileşenlerden türetilmez.

## 3. Ürün ve koleksiyon eşlemesi (taslak)
Dosya: `shopify/urun-eslesme.csv`. 7 tekil + 2 set; her biri ayrı Shopify ürünü, tek varyant.

| SKU | Tedarikçi adı (nihai isim B05 bekliyor) | Tür | Handle taslağı | Koleksiyon |
|---|---|---|---|---|
| S0102 | Radiant Glow Facial Wash | tekil | radiant-glow-facial-wash | signature-collection |
| A5848 | Peptide Anti-Aging Serum | tekil | peptide-anti-aging-serum | signature-collection |
| A5857 | Vitamin C Serum | tekil | vitamin-c-serum | signature-collection |
| A5861 | Double Hydration Boost Gel + HA | tekil | double-hydration-boost-gel-ha | signature-collection |
| S0024 | Peptide Ageless AM/PM Cream | tekil | peptide-ageless-am-pm-cream | signature-collection |
| A5817 | Brightening Eye Cream | tekil | brightening-eye-cream | signature-collection |
| A5876 | Pigment Perfecting Serum | tekil | pigment-perfecting-serum | signature-collection |
| S0143 | Anti-Age Peptide Gift Box | set | anti-age-peptide-gift-box | ritual-sets |
| S0012 | Dark Spot Routine Duo | set | dark-spot-routine-duo | ritual-sets |

## 4. Metafield tanımları (namespace `ardora`)
Dosya: `shopify/metafield-tanimlari.json`. Temada kullanılanlar: `subtitle`, `category`, `complete_ritual`, `ritual_steps`, `routine_time` (ürün); `founders_open` (mağaza, sunucu yazar); `founders_number`, `collection` (müşteri, sunucu yazar). Müşteri metafield'larını tema yazmaz. Metaobject gerekmiyor.

## 5. Dry run ve fark önizlemesi
`shopify_plan.py` bir mağaza dışa aktarımını (salt okunur sorgu ya da örnek dosya) istenen katalogla karşılaştırır. Yakalanan riskler (`test_v87.ShopifyPlan`, örnek dosya `fixtures/store_export_fake.json`):
- eksik ürün → "Selfnamed uygulamasından ekle", asla yaratma;
- aynı SKU'da iki ürün (mükerrer) → elle temizle;
- varyant olarak gruplanmış Selfnamed ürünleri → desteklenmiyor;
- Selfnamed uygulaması dışından açılmış ürün → fulfill edilemez;
- ACTIVE (canlı) ürün → ayrı onay olmadan değişmez;
- katalogda olmayan ürün → dokunma.
Çıktı yalnız GraphQL metni gösterir ve hiçbir şey göndermez.

## 6. Adım adım staging kurulum planı (her adım Arda'nın onayıyla)
1. **Yedek:** canlı temanın kopyası indirilir (Online Store > Themes > Download). Canlı tema yayında kalır.
2. **Ayrı test ortamı:** sipariş ve ödeme testleri için Selfnamed uygulaması kurulu olmayan bir development store açılır (Bogus Gateway). Gerçek mağazada test siparişi yapılmaz.
3. **Yayınlanmamış tema:** V8.6 tema ZIP'i gerçek mağazaya **yayınlanmamış** tema olarak yüklenir. Önizleme bağlantısı yalnız ekip içinde paylaşılır. Not: yayınlanmamış tema müşteri, ürün ve ödeme verisini ayırmaz; aynı mağaza verisini görür.
4. **Ürünler:** Selfnamed panelinden 9 ürün **taslak (Draft)** olarak eklenir. Fiyatlar onaysız kalır.
5. **Dry run:** salt okunur ürün dışa aktarımı alınır ve `shopify_plan.py` ile fark çıkarılır. Arda farkı onaylar.
6. **Metafield tanımları** oluşturulur (yalnız tanım, yeni ürün değil).
7. **Otomatik fulfillment kapalı** kalır. Kart ve hediye gerektiren siparişler manuel kontrol kuyruğunda bekler.
8. **App (Founders/Club sunucusu):** gizli anahtarlar yalnız hosting ortam değişkeninde tutulur, kodda veya ZIP'te bulunmaz. SHOP_DOMAIN bağlanır ve compliance webhook'ları tanımlanır.
9. **QA:** gerçek Liquid, mobil/desktop (iPhone dahil), Lighthouse, erişilebilirlik ve JS hataları kontrol edilir (G09).
10. **Yayın kapısı:** test yayını gerçek yayın değildir. Yayın (H06) yalnız Arda'nın ayrı ve açık onayıyla yapılır.

### Erişim kapsamları (en az yetki önerisi)
`read_products`, `write_products` (yalnız metafield ve başlık için), `read_orders`, `read_customers`, `write_customers` (Founders/Club metafield'ları için). Varsayılan olarak `read_all_orders`, ödeme ve fulfillment yazma kapsamları istenmez. Kesin liste uygulama kurulurken Arda ile onaylanır.

## 7. Geri dönüş ve rollback
- Tema: önceki tema yayında kalır. Sorun olursa yeni tema silinir veya önceki sürüm geri yüklenir.
- Ürün metinleri: her `productUpdate` öncesi alanın eski değeri dry run çıktısında saklanır, ve aynı araçla geri yazılır.
- Metafield'lar: eski değerler dry run'da durur. Geri yazma da yine `metafieldsSet` ile yapılır.
- Sunucu: V8.6 etiketi `v8.6-dev` korunur. Veritabanı yedeği alınır ve `restore` ile döner (test: `test_v86.Restore`, `tools/migration_dryrun.py`).
- Selfnamed: SKU'ya dokunulmadığı için eşleşme bozulmaz. Bir ürün bozulursa Selfnamed'den silinip yeniden eklenir.

## 8. Test matrisi (yerel testler; gerçek ortam testi yok)
| Senaryo | Yerel test | Gerçek ortamda gerekli |
|---|---|---|
| Checkout simülasyonu | `test_v85.CheckoutSim` | Bogus Gateway ile dev store |
| İptal | `test_founders*: test_cancel_*`, `club.order_cancelled` | evet |
| Tam / kısmi iade | `test_v86.RefundedSnapshots`, `test_partial_refund_*` | evet |
| Misafir ve test siparişi | `test_guest_and_test_orders_never_count` | evet |
| Ödeme yeniden deneme / kuyruk tekrar | `test_retry_backoff_then_dead_letter_and_replay` | evet |
| Stok bitmesi / bütçe yarışı | `test_budget_and_stock_race`, `test_accept_without_stock_waits` | stok gerçek değil |
| Mükerrer webhook | `test_duplicate_webhook_processed_once`, `test_backfill_resend_and_duplicate_count_once` | evet |
| İmzalı mağaza uyuşmazlığı | `test_v86.Tenant`, `test_bad_hmac_and_wrong_shop` | evet |
| Gizlilik / redaksiyon | `test_v86.Privacy`, `test_redact_replay_is_harmless` | compliance webhook kaydı |
| Kuyruk lease / fencing | `test_v86.Fencing`, `test_crashed_worker_rows_come_back_after_lease` | evet |
| Yedek / geri yükleme | `test_v86.Restore`, `test_backup_restore_roundtrip` | barındırma ortamında |
| Zaman aşımı / kesinleşme (30 gün) | `test_hold_is_exactly_30_days_from_payment` | evet |
| Panel yetkisi / iki admin | `test_v87.Auth`, `Products`, `tests_js/panel.test.js` | gerçek personel girişi |

## 9. Gizli anahtarlar ve noindex
- Kodda ve ZIP'te gerçek anahtar yok. `.env.example` yalnız boş adları içerir.
- Yönetim paneli `noindex, nofollow` başlığı, sıkı CSP, yalnız 127.0.0.1 ve personel token'ı ile çalışır.
- Test sitesi ve URL'lerinden gerçek kampanyaya erişim yok: bütün kampanya ve ödül bayrakları kapalı.
