# Google kurulum rehberi (V9.1, hazırlık)

Hiçbir Google hesabına veya canlı mağazaya dokunulmadı. Aşağıdaki adımların hepsi Arda'nın hesabı ve onayıyla yapılır. Kaynaklar 20–22 Aralık 2026'da okundu.

## Sıra önemli

| Sıra | Adım | Ne zaman | Neyi bekliyor |
|---|---|---|---|
| 1 | SEO metinlerini ve yönlendirmeleri Shopify'a girmek | Lansmandan önce | Metin onayı |
| 2 | Search Console mülkünü açıp doğrulamak | Lansman günü, şifre kalkınca | Alan adı, lansman onayı |
| 3 | GA4'ü Google & YouTube uygulamasıyla bağlamak | Lansman günü | Çerez izni ayarı |
| 4 | Temadaki "Keep the store out of search engines" anahtarını kapatmak | **Yalnız lansman onayıyla** | Arda + Optik onayı |
| 5 | "Prices and stock are final" anahtarını açmak | Kesin fiyat ve stoktan sonra | Fiyat onayı |
| 6 | Merchant Center ve ücretsiz ürün listeleri | 4 ve 5'ten sonra | Gerçek fotoğraf, barkod/MPN, kargo ve iade politikası |

## Temada hazır olan anahtarlar (Theme settings > Ardora Launch & Shopping)

| Anahtar | Şimdi | Etkisi |
|---|---|---|
| Keep the store out of search engines | **Açık** | Her sayfa `noindex, nofollow` |
| Google site verification | Boş | Search Console kodunun yeri |
| Prices and stock are final | **Kapalı** | Açılınca Google'ın okuduğu ürün verisine fiyat ve stok eklenir |
| Refund policy approved | **Kapalı** | Açılınca iade politikası mağaza verisine bağlanır |
| Standard shipping rate | Boş | Girilirse kargo ücreti ve $75 kuralı ürün verisine eklenir |
| Orange County local service is live | **Kapalı** | Açılınca yerel sayfa aramaya açılır |

**robots.txt'e dokunulmadı.** Google bir sayfadaki `noindex` işaretini ancak sayfayı okuyabilirse görür. Bu yüzden robots.txt ile engellemek ters etki yapar ([Google: noindex](https://developers.google.com/search/docs/crawling-indexing/block-indexing)). Shopify'ın standart robots.txt ve sitemap.xml dosyaları yeterli.

## Search Console
1. search.google.com/search-console adresinde alan adını ekle.
2. "HTML tag" yönteminde verilen kodun yalnız `content` değerini temadaki Google site verification alanına yapıştır.
3. Doğrulama için mağaza şifresi kalkmış olmalı.
4. Lansmandan sonra Sitemaps bölümüne `sitemap.xml` yaz.
5. İlk hafta "Pages" raporunda noindex kalan sayfaların yalnız sepet, arama, hesap, üye araçları ve kapalı kampanya sayfaları olduğunu kontrol et.

## GA4
- Bağlantı yolu Shopify'ın Google & YouTube uygulamasıdır. Merchant Center'a bağlanmak şart değildir. Mağaza şifreliyken GA4 veri toplamaz ([Shopify](https://help.shopify.com/en/manual/reports-and-analytics/google-analytics/google-analytics-setup)).
- Temaya ayrıca GA4 veya GTM kodu **eklenmemeli**. Uygulama ürün görüntüleme, sepete ekleme ve satın almayı kendisi gönderir. İkinci kod aynı satışı iki kez sayar.
- Uygulamanın bilmediği tek olay "Build your ritual" setinin sepete eklenmesi. Bunun için `ga4-ozel-olay-pikseli-TASLAK.js` hazır: ölçüm kimliği boş, izin yoksa veri göndermiyor, kişisel veri içermiyor. 6 testi sahte Shopify nesneleriyle geçti, gerçek Shopify'da **denenmedi**.
- Kurmadan önce Settings > Customer privacy bölümünde çerez bandını ayarla. Kurduktan sonra GA4 DebugView'da bir satın almanın bir kez göründüğünü kontrol et.

## Merchant Center ve ücretsiz listeler
`merchant-center-TASLAK-YUKLEMEYIN.tsv` 9 ürünü Google'ın alan yapısında gösterir. **Yüklenmeye hazır değil** ve kontrol aracı da "hazır değil" diyor. Her üründe eksik olanlar:

| Eksik | Neden gerekli |
|---|---|
| Gerçek ürün fotoğrafı | Ana görsel zorunlu. 31 Ocak 2027'den sonra 500×500 pikselden küçükler reddedilir |
| Kesin fiyat ve stok | Sitedeki fiyatla birebir aynı olmalı. Mevcut fiyatlar geçici |
| GTIN veya onaylı MPN | Selfnamed'e "barkod var mı?" diye sorulmalı. Taslakta MPN alanına SKU yazıldı, bu varsayım |
| Alan adı | Taslakta `DOMAIN-NOT-SET` |
| Kargo ve iade ayarları | ABD'de kargo bilgisi zorunlu, iade politikası sitede yayımlanmış olmalı |

Setler `is_bundle = yes` olarak işaretlendi. Google kategorileri Shopify'ın yayımladığı [Google kategori listesiyle](https://github.com/Shopify/product-taxonomy) karşılaştırıldı. Serum, jel ve göz kremi için ayrı kategori olmadığından en yakın olan "Lotion & Moisturizer" seçildi.

Normal yol dosya yüklemek değil, Google & YouTube uygulamasının ürünleri Shopify'dan okumasıdır. Dosya, eksikleri önceden görmek için hazırlandı. Kaynaklar: [ürün veri kuralları](https://support.google.com/merchants/answer/7052112), [ücretsiz listeler](https://support.google.com/merchants/answer/13889434), [açılış sayfası kuralları](https://support.google.com/merchants/answer/4752265).

## Shopify'a girilecek SEO dosyaları
- `seo-metinleri.csv`: ana sayfa, 9 ürün, 11 koleksiyon ve 15 sayfa için başlık (en çok 60 karakter) ve açıklama (70–155 karakter). Hepsi taslak. "Search engine listing" alanına girilir.
- `yonlendirmeler.csv`: 17 yönlendirme, Shopify'ın içe aktarma biçiminde (Online Store > Navigation > URL Redirects). Shopify yalnız var olmayan adresleri yönlendirir. Eski canlı sitede başka adresler varsa listeye eklenmeli, onları göremedim.
