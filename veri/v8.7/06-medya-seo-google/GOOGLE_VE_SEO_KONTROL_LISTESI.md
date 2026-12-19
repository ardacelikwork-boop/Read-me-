# Google, SEO ve ölçüm hazırlık listesi (V8.7, H01–H04)

Hiçbir Google hesabına, Search Console'a, GA4'e, Merchant Center'a veya mağaza ayarına dokunulmadı. Her kurulum Arda'nın izni ve kendi hesabıyla yapılacak. Kaynaklar 19 Aralık 2026'da okundu.

## Search Console (H02)
- [ ] Arda'nın Google hesabıyla URL-prefix mülkü ekle (`https://` ile tam domain).
- [ ] Doğrulama: HTML etiketi `theme.liquid` içinde `<head>` hemen altına konur. V8.3 temasındaki `ardora_google_site_verification` ayarı aynı işi tema editöründen yapar. Etiket boş bırakıldı. [Shopify: sitemap ve doğrulama](https://help.shopify.com/en/manual/promoting-marketing/seo/find-site-map)
- [ ] Mağaza **private mode**'dayken Google sitemap'i okuyamaz. Doğrulama için şifre geçici kalkar, sonra geri açılabilir. Bu yüzden şifreyi kaldırmak Arda'nın ayrı kararıdır.
- [ ] Sitemap: Shopify otomatik üretir (`/sitemap.xml`). Search Console > Indexing > Sitemaps'e gönderilir.
- [ ] Lansman onayından önce indeksleme istenmez. Coming Soon sayfası `noindex` kalır.

## Google & YouTube kanalı / Merchant Center (H02)
Shopify'ın şartları ([Google & YouTube channel requirements](https://help.shopify.com/en/manual/online-sales-channels/marketplaces/google/requirements)):
- [ ] Mağaza private mode'da olmamalı. Bu, lansman kararı demek.
- [ ] Geçerli ödeme sağlayıcısı.
- [ ] Refund Policy ve Terms of Service footer menüsünde olmalı (A05 taslakları onay bekliyor).
- [ ] Müşteriye görünen iletişim bilgisi (e-posta, telefon, adres veya form).
- [ ] Desteklenen ülkeye kargo, para birimi eşleşmeli (US/USD). Kargo ücretleri General shipping profile'da olmalı.
- [ ] Ürün: Google kategori + benzersiz kimlik (GTIN varsa GTIN, yoksa MPN + marka). Selfnamed barkodları B04'te doğrulanmalı.
- [ ] Ana görsel en az 500×500 px (Google 31 Ocak 2027'den itibaren daha küçükleri onaylamıyor). Medya planındaki 2000×2500 hedefi bunu karşılar.
- [ ] Merchant Center iade ve kargo ayarları: [Google iade politikası kurulumu](https://support.google.com/merchants/answer/14011730), [kargo ve iade en iyi uygulama](https://support.google.com/merchants/answer/15254380).
- [ ] Fiyat ve stok doğrulanmadan feed yayınlanmaz ve Offer markup eklenmez.

## GA4 ve izin
- [ ] GA4, Shopify'da Google & YouTube uygulaması üzerinden bağlanır ([kurulum](https://help.shopify.com/en/manual/online-sales-channels/marketplaces/google/getting-setup/connect), [Google: Shopify'da Google tag](https://support.google.com/google-ads/answer/12183125)).
- [ ] Çerez/izin banner'ı (Shopify Customer Privacy) açılmadan ölçüm yapılmaz. V8.7 sahte debugger izin yokken olayları tutuyor.
- [ ] Olaylar: `view_item`, `add_to_cart`, `begin_checkout`, `purchase`, `refund`. `purchase` ve `refund` aynı `transaction_id` ile bir kez sayılır. Yerel kurallar `tests_js/analytics.test.js` (12/12) ile test edildi, gerçek gönderim yok.

## SEO taslakları (H01)
- `exports/seo-google/seo-taslaklari.csv`: 9 ürün için URL, başlık (≤60) ve açıklama (≤155) taslağı. Etki iddiası yok, içerik nihai etiketten alınacak.
- Koleksiyonlar: `signature-collection`, `ritual-sets`.
- Canonical: tek ürün URL'si (`/products/handle`). Shopify koleksiyon içi ürün URL'lerini buna canonical eder.
- Product JSON-LD fiyat ve stok doğrulanınca eklenir. Önce yanlış markup yok.
- Gerçek ürün adı ve etiketi kesinleşene kadar (B05) tedarikçi referans adları kullanılır.

## Pazarlama (H03/H04)
- 14 günlük ön lansman planı: `SOSYAL_MEDYA_14_GUN.md`. Tarihler ve vaatler taslak.
- E-posta şablonları yalnız önizleme. Hiçbir gönderim, liste veya otomasyon açık değil.
