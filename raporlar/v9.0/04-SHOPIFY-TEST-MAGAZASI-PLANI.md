# Shopify test mağazası planı (Selfnamed bağlı değil)

**Durum: uygulanmadı.** Mağaza, uygulama veya hesap açılmadı. A aşaması yerelde yapıldı; B'den itibaren her aşama Arda'nın ayrı onayını ister.

## Doğrulanan Shopify bilgileri (21.12.2026)
- Test mağazası (dev store) Dev Dashboard veya Shopify CLI ile açılır, her zaman parolalıdır, gerçek mağazaya **dönüştürülemez** ve gerçek ödeme almaz ([Shopify](https://shopify.dev/docs/apps/build/dev-dashboard/stores/development-stores)). Sayfa ücret belirtmiyor, açmadan önce ekranda kontrol edilmeli.
- Test ödeme geçidinde kart numarası `1` başarılı, `2` başarısız, `3` hata verir. Nakit ve elle ödeme yöntemleri test edilemez, bu geçit POS ile çalışmaz, panelde oluşturulan taslak siparişler test için kullanılamaz ([Shopify](https://help.shopify.com/en/partners/manage-clients-stores/development-stores/test-orders-in-dev-stores)).
- Shopify cevap alamazsa webhook'u 4 saat içinde 8 kez yineler, webhook kimliği aynı kalır, toplam süre sınırı 5 saniyedir ([Shopify](https://shopify.dev/docs/apps/build/webhooks/verify-deliveries)).

Sonuç: elden nakit satış ve POS akışı bu mağazada kanıtlanamaz.

## A. Yerel prova (yapıldı)
İmzalı sahte `orders/paid` olayı ile: aynı sipariş iki kez gelince stok bir kez düşüyor, tedarikçi siparişine dokunulmuyor, karışık veya belirsiz sipariş owner'a bırakılıyor, Shopify'daki iptal/iade uyarı üretiyor. Kanıt: `ShopifyOrders` testleri.

## B. Test mağazası (onay gerekir)
Güvenlik kuralları:
1. Selfnamed uygulaması **kurulmaz**. Selfnamed'in test modu yoktur, gönderilen her sipariş ücretlendirilir.
2. Canlı mağazanın anahtarı, müşterisi veya sipariş verisi kullanılmaz.
3. Shopify Payments ve başka gerçek ödeme açılmaz.
4. Yalnız gerekli izinler istenir: ürün, stok, sipariş okuma.

Adımlar:
1. Mağazayı açın, test ödeme geçidini etkinleştirin.
2. "Orange County" konumunu ekleyin; `L-` SKU'lu 3 sentetik ürün ve `L-` olmayan 1 sahte tedarikçi ürünü girin.
3. Webhook için HTTPS adresi gerekir; önce barındırma kararı verilmelidir. Uç nokta kodu bugün yok, yalnız kuyruk (`inbox.py`) var.
4. Aşağıdaki senaryoları çalıştırın, ham olay ve sonuçları kaydedin.

| # | Senaryo | Beklenen |
|---|---|---|
| 1 | 1 adet `L-` ürün, ödeme başarılı | 1 satış, 1 birim ayrılır |
| 2 | Aynı webhook'u yeniden gönder | Yeni satış yok |
| 3 | Kart `2` ile başarısız ödeme | Satış ve stok değişmez |
| 4 | Son birimi iki tarayıcıda al | Tek yerel satış, diğeri owner uyarısı |
| 5 | Karışık sepet (`L-` + tedarikçi) | Otomatik satış yok, owner uyarısı |
| 6 | Tam ve kısmi iade, iptal | Owner uyarısı, panelde elle işlem, rapor tutar |
| 7 | Sunucu 10 dakika kapalı | Yeniden denemeyle tek satış |
| 8 | Yalnız tedarikçi ürünü | Yerel stok değişmez |

Durdurma koşulu: çift satış, eksi stok, beklenmeyen dış istek veya rapor uyuşmazlığı.

## C. Selfnamed yönlendirmesi (ayrı onay, ayrı plan)
`L-` ürünlerin Selfnamed'e gitmediği yalnız Selfnamed bağlı bir mağazada kanıtlanabilir. Bu ücretli sipariş riski taşır. Önce Selfnamed desteğinden yazılı cevap alınmalı.
