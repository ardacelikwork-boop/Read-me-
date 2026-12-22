# Gerçek satışa hazırlık

## Simülasyonda kanıtlananlar
Sahte siparişler, bizim sunucumuz. **Shopify ve Selfnamed'e hiç bağlanılmadı.** 32 senaryo, 0 hata: [ham çıktı](../../test-sonuclari/v9.1/yonlendirme-simulasyonu.txt), [JSON](../../test-sonuclari/v9.1/yonlendirme-simulasyonu.json)

| Sipariş | Karar |
|---|---|
| Online, Selfnamed ürünü | Tedarikçi |
| Online + Ardora kartı veya hediyesi | Tedarikçiye yalnız kendi ürünü, kalanı bize |
| Yerel satış veya yalnız `L-` ürün | Yerel stok, tedarikçiye 0 satır |
| `L-` ile tedarikçi ürünü birlikte | Beklet, owner karar verir |
| Bilinmeyen veya boş SKU | Beklet |
| Ödenmemiş, iptal, iade, Shopify test siparişi | Hiçbir yere |

Aynı koşuda: başarısız ödeme, yinelenen ve sahte webhook, iptal, kısmi iade, 120 eşzamanlı webhook, stoktan fazla alıcı.

Kanıtlanmayan: Shopify'da Selfnamed uygulaması siparişi **kendisi** alır. Bizim kararımız onu durdurmaz. `L-` ürünün gitmediği ancak Selfnamed'in yazılı cevabı ve kontrollü testle kesinleşir. Gönderildikten sonra iptal ve Selfnamed'de stok bitmesi de simüle edilemedi.

## Shopify test mağazası planı (uygulanmadı)
[V9.0 planı](../v9.0/04-SHOPIFY-TEST-MAGAZASI-PLANI.md) geçerli. V9.1 ile webhook ucu yazıldığı için değişenler:

| Adım | İş | Onay |
|---|---|---|
| 1 | Barındırma, TLS ve ayrı test anahtarları (K3) | Arda |
| 2 | Selfnamed'siz test mağazası (K5), test ödeme geçidi | Arda |
| 3 | `python3 service.py --data ...`; webhook: `/webhooks/shopify`, app proxy: `/apps/club` | |
| 4 | Konular: orders/paid, orders/updated, orders/cancelled, refunds/create ve üç zorunlu gizlilik konusu | |
| 5 | V9.0 planındaki 8 senaryo + aşağıdakiler | |
| 6 | Ham olaylar ve sonuçlar Optik'e | |

Ek senaryolar: üye kodu ve fiş kodu gerçek müşteri oturumuyla; 74,99 ve 75,00 dolarlık sepette kargo; 100 dolarlık sipariş ve kısmi iadeyle Founders; sunucu kapalıyken gelen sipariş ve `--after-restore`; aynı müşteriye online + yerel satış.

Durdurma koşulu: çift satış, eksi stok, beklenmeyen dış istek veya rapor uyuşmazlığı. Test mağazası nakit, POS ve taslak siparişi kanıtlayamaz. Üretim için gerçek Shopify istemcisi (etiket, kart gönderimi) henüz yazılmadı; servis bunu sağlık raporunda `no_shopify_client` diye bildirir.
