# Ana görev listesi — V8.8 güncellemesi

**Tarih:** 19 Aralık 2026 · **Kaynak:** V8.7 ana listesi (73 madde, rev 1.6) + V8.8'de eklenen 8 madde (I01–I08). Hiçbir eski madde silinmedi; durumlar V8.7'deki gibi bırakıldı, V8.8 kanıtı ve sonraki adım ayrı sütunlarda.

Tam tablo (CSV): [ana-liste-v8.8.csv](../../veri/v8.8/ana-liste-v8.8.csv)

**Toplam:** 81 madde · Bekliyor: 28 · Geliştirme/test: 27 · Karar/harici yanıt: 13 · Tamam: 13

**Açık P0 (46):** A03, A04, A05, B02, B03, B04, B05, B06, B07, B08, C02, C04, C06, C08, D03, D04, D06, D07, D08, E04, E05, E06, E07, E08, E09, E10, E11, F01, F02, F03, F04, F05, F10, G04, G05, G06, G07, G08, G09, G10, H05, H06, I02, I03, I05, I07

## V8.8'de eklenen maddeler

| ID | Öncelik | Durum | Görev | Kanıt | Engel |
|---|---|---|---|---|---|
| I01 | P1 | Bekliyor | GitHub Actions test iş akışını etkinleştir (taslak hazır, etkin değil). | ci-taslak/ardora-tests.yml; yerel koşu geçti; kasıtlı hata testinde BAŞARISIZ raporladı | Arda onayı |
| I02 | P0 | Karar/harici yanıt | Konumlandırma: "erişilebilir fiyatlı günlük lüks ritüel" önerisini onayla veya değiştir. | RAKIP_ANALIZI.md bölüm 5 | Arda kararı |
| I03 | P0 | Karar/harici yanıt | Lansman bütçesi seç: Ekonomik $944 / Dengeli $2,575 / Güçlü $6,123 (bilinen kalemler + %10 yedek). | PAZAR_FINANS_TOPLANTISI.md bölüm 3 | Pazar toplantısı |
| I04 | P1 | Bekliyor | 30/60/90 hedeflerini yayından sonra haftalık gerçekleşenle doldur. | HEDEFLER_30_60_90.md | Yayın (H06) |
| I05 | P0 | Karar/harici yanıt | Founders %10 sonraki sipariş kuponu: minimum sepet ve geçerlilik süresi. | PAZAR_FINANS_TOPLANTISI.md bölüm 4 | Pazar toplantısı |
| I06 | P1 | Bekliyor | Hemen önerilen araçlar (Gitleaks, Hypothesis, Frictionless, CodeQL, Lighthouse CI, markdownlint) için kurulum onayı. | GITHUB_ARACLARI_BIRLESIK_LISTE.md bölüm 2–4 | Arda onayı |
| I07 | P0 | Karar/harici yanıt | Kahraman ürün seç (öneri: Peptide Anti-Aging Serum veya Vitamin C Serum), numune incelemesinden sonra. | RAKIP_ANALIZI.md bölüm 5 | B03 numuneler |
| I08 | P1 | Bekliyor | Bandit "nosec" ile atlanan 30 satırın bağımsız gözden geçirilmesi. | V8_8_DENETIM_VE_TEST_RAPORU.md bölüm 4 | Optik |

## V8.8'de kanıt eklenen mevcut maddeler

| ID | Durum | Görev (kısa) | V8.8 kanıtı | Sonraki adım |
|---|---|---|---|---|
| A05 | Geliştirme/test | Gizlilik, şartlar, iade, kargo ve Founders/ödül şartları taslaklarını ürün ve iş… | Staging listesi risk #8 | Politikaları Pazar kararlarından sonra sabitle |
| B03 | Bekliyor | Numuneleri teslim al; görsel kalite, koku, kıvam, paket, kullanım ve olası reaks… | Rakip analizi: koku/doku şikâyetleri; kahraman ürün önerisi | Numune gelince koku/doku notu; kahraman ürün kararı (I07) |
| B07 | Bekliyor | Gerçek marka etiketli ürünleri Selfnamed uygulaması üzerinden Shopify ürünleriyl… | Staging listesi D1–D7 | Pazartesi onayıyla Draft ürün senkronu |
| B08 | Karar/harici yanıt | Pro/üretim maliyeti, paket, sevkiyat, toplu alım, numune farkları ve şartları te… | Finans dosyası: Pro $34/ay SAHİP sınıfında; Güçlü bütçede | Pazar: evet/hayır |
| C04 | Bekliyor | Her ürün için hedef 8 kullanılabilir medya: ön/arka, kutu, detay, doku, kullanım… | Rakip analizi: video dönüşüm gözlemi (Summer Fridays) | Doku videosu her ürün için |
| D04 | Karar/harici yanıt | İade/iptal, indirimin eşik hesabına etkisi, kart hakkının kesinleşmesi, kayıp ka… | Finans dosyası bölüm 4: %10 kupon başabaş oranları | Minimum sepet ve süre kararı |
| D05 | Karar/harici yanıt | Alibaba tedarikçilerinden 100 mat siyah metal, şampanya altın logo/yazı, seri ve… | Finans: kart maliyeti EKSİK, formül hazır | Teklif gelince Profit Lab |
| E06 | Karar/harici yanıt | Nihai Member/Gold/Elite seviyeleri, harcama dönemi, eşikler, ödül değeri ve puan… | Hedef tablosu ve finans dosyası | Pazar kararı |
| E08 | Karar/harici yanıt | Fiziksel ödül minimum sepeti, net alışveriş seviye eşikleri, sabit indirim/ücret… | Finans bölüm 5: hediye eşiği tablosu | Pazar kararı |
| F01 | Geliştirme/test | Geçici USD katalog fiyatları ve yaklaşık %30 marj hedefi var; bunlar gerçek niha… | Rakip fiyat tablosu (31 satır, kaynaklı) | Fiyat onayı gerçek maliyetten sonra |
| F02 | Geliştirme/test | Ürün başına net kazanç: ürün, paket, sevkiyat, ödeme, indirim, iade, hediyeler, … | Finans: sipariş başına katkı, maliyet sınıfları | Faturalar Profit Lab'e |
| F05 | Karar/harici yanıt | İlk stok miktarı, yeniden sipariş seviyesi, nakit bütçesi, paket malzemesi, karg… | Finans: kargo eşiği etkisi (tek ürün katkı $4.92) | Eşik kararı |
| F10 | Bekliyor | Gift Atelier eşikleri, ücretsiz kargo, hediye stok rezervi, kombinasyonlar ve ma… | Finans bölüm 5 | Pazar kararı |
| G04 | Bekliyor | V8.4 tasarım onayından sonra yeni, yayınlanmamış Shopify teması ve ayrı Member C… | Staging kontrol listesi A–C | Pazartesi onayı |
| G07 | Bekliyor | Gerçek Shopify ürün/menü/koleksiyon/metafield/uygulama bağlantıları ve kontrollü… | Staging kontrol listesi D–F | Pazartesi onayı |
| G08 | Bekliyor | Checkout/ödeme test modu, vergi/kargo/indirim, sipariş onayı, iptal ve iade; can… | Staging E2: ayrı dev store + Bogus Gateway | Dev store açma onayı |
| G09 | Bekliyor | Mobil/desktop (iPhone dahil), erişilebilirlik, gerçek Liquid, Lighthouse, yük, J… | Staging C6–C9 | Pazartesi |
| G10 | Geliştirme/test | Sürüm kilidi, geri dönüş planı, hata izleme, güvenlik son kontrolü, test ve yayı… | CI taslağı (ci-taslak/), test raporu V8.8 | CI etkinleştirme onayı (I01) |
| H02 | Bekliyor | Google Search Console, GA4, Merchant Center, sitemap; yayın öncesi taslak noinde… | Araç listesi: Shopify Analytics + Search Console hemen sınıfında | Yayından sonra |
| H07 | Bekliyor | İlk 100 uygun müşteri, müşteri memnuniyeti, sepet ortalaması, gerçek katkı marjı… | 30/60/90 hedef tablosu (3 senaryo, ölçüm yöntemi) | Yayından sonra haftalık doldur |
| H08 | Bekliyor | Gerçek veriye göre reklam, yeniden pazarlama, yeni ürünler ve ödüller; bütçe ona… | Hedef tablosu karar kapıları; 3 bütçe | Bütçe onayı |

## Bu haftanın sırası

1. **Pazar 20 Aralık:** I03 bütçe, B08/F02 faturalar, D04 + I05 Founders kuralı, E08/F05/F10 eşik, E06 puan değeri, I02 konumlandırma.
2. **Pazartesi 21 Aralık:** G04/G07/G08/G09 staging ([kontrol listesi](PAZARTESI_STAGING_KONTROL_LISTESI.md)). Selfnamed'e sipariş yok.
3. **Onay bekleyen teknik adımlar:** I01 CI etkinleştirme, I06 araç kurulumları.
4. **Numune gelince:** B03, I07 kahraman ürün, C04 çekim.
