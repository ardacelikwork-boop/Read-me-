# Bulgu bulgu sonuç

"Önce" ve "sonra" sütunları aynı betiğin (`tools/repro_v90.py`) V8.9 ve V9.0 çıktısıdır: [önce](../../test-sonuclari/v9.0/optik-bulgulari-v8.9.txt), [sonra](../../test-sonuclari/v9.0/optik-bulgulari.txt).

| ID | Önce (V8.9) | Sonra (V9.0) | Nasıl düzeltildi | Test |
|---|---|---|---|---|
| F01 P0 geçmiş stok değeri | 162,90 → 216,45 $ | 162,90 → 162,90 $ | Her stok hareketi kendi değer değişimini ve sonrasındaki toplam değeri saklıyor. Geçmiş rapor bugünkü maliyeti hiç okumuyor. | `F01History` (rastgele geçmişler dahil) |
| F02 P0 iade | stok 24,05 / kâr 18,10 $ | 18,10 / 18,10 $ | İade edilen birim, satıldığı maliyetle stoğa dönüyor. Kısmi iade kuruşu kuruşuna toplanıyor. Kart ve kargo iadesi ayrı giriliyor. | `F02Refunds` |
| F03 P0 tekrar koruması | aynı istek 2 satış | 1 satış | Her stok ve satış yazmasında işlem anahtarı zorunlu. Aynı anahtar ve içerik ilk cevabı döndürür, farklı içerik reddedilir. | `F03Requests`, `ShopifyOrders`, panelde çift tıklama |
| F04 P0 yedek | geri yüklenebilir yedek yok | boş klasöre birebir dönüş | `backup.py`: şifreli tam yedek (AES-256-GCM). Geri yüklemede hash, bütünlük, satır sayısı ve toplamlar kontrol ediliyor. | `F04Backup`, [prova](../../test-sonuclari/v9.0/geri-yukleme-provasi.txt) |
| F05 P1 vergi | alan yok | toplanan, iade edilen, net | Rapor ve CSV'de vergi toplamları ve sipariş numaralı vergi satırları var. | `F05Tax` |
| F06 P1 rezervasyon | 9 ürüne 18 söz | ikinci söz reddedildi | Durumlar ayrıldı: açık, rezerve (süreli), ödendi, teslim edildi, iptal, kısmi/tam iade. Ödeme fişi numarası ayrı. | `F06Reservations` |
| F07 P1 kırılımlar | iade sonrası ürün geliri 36,00 $, gerekçe yok | 0,00 $, gerekçe kayıtlı | Bütün kırılımlar net ve birbirini tutuyor; tutmazsa raporda uyarı çıkıyor. Gerekçe, kişi ve zaman saklanıyor, e-posta/telefon maskeleniyor. | `F07Reports` |
| F08 P0 panel girişi | anahtar 365 gün sonra geçerli | reddedildi | 90 günlük anahtar, owner için 6 haneli ikinci adım, 30 dk / 12 saat oturum, iptal, deneme sınırı, HttpOnly çerez, CSRF, CSP nonce. | `F08Auth`, `Http`, panel testi |

**F06'nın kapanmayan kısmı:** lot, son kullanma tarihi ve geri çağırma takibi yok. Parti numarası yalnız mal kabulde yazılıyor; hangi müşteriye hangi parti gittiği izlenmiyor. İzleme ayrıca kararlaştırılmalı.

**F08'in kapanmayan kısmı:** TLS bu sunucunun içinde değil. Sunucu yalnız `127.0.0.1` dinler, telefondan erişim için önüne TLS vekili gerekir; bu barındırma kararına bağlıdır.

## İş listesi

| ID | Durum | Not |
|---|---|---|
| PR-01 | Yerelde tamam | F06'da lot takibi hariç |
| PR-02 | Kısmen | Kalıcı DB, geçiş, yedek ve prova tamam. **Ortak müşteri kimliği yapılmadı**, tasarım 03 numaralı belgede. "İki cihaz" testi iki ayrı tarayıcı oturumuyla aynı makinede yapıldı. |
| PR-03 | Yerelde tamam | TLS vekili ve gerçek staging ortamı yok |
| PR-04 | Yerelde tamam, sahte Shopify verisiyle | Gerçek webhook ve gerçek tedarikçi faturası yok; maliyetler taslak |
| PR-05 | Taslak güncellendi | Etkinleştirme Arda'nın onayını bekliyor |
| PR-06 | Plan yazıldı, sahte sipariş akışı test edildi | Test mağazası açılmadı |
| PR-07 | Tamam | 144 kontrol, axe'de hiçbir seviyede ihlal yok. axe her erişilebilirlik sorununu bulamaz, ekran okuyucuyla elle test yapılmadı. Lighthouse koşulmadı. |
| PR-08 | Yerelde tamam | Kılavuz, geri dönüş provası, yedek yaşı kontrolü var. Otomatik zamanlama ve alarm gönderimi barındırmayla kurulacak. |
| PR-09 | Optik'i ve Arda'yı bekliyor | |

## Çalışma sırasında bulunan ve düzeltilen hatalar
1. Paneldeki "sipariş kontrolü" kutusu, sayfa hızlı değiştirilince konsola hata yazıyordu. Tarayıcı testi yakaladı.
2. "Confirm?" yazısı 5 saniye sonra eski haline dönmüyordu.
3. Boş tablo başlıkları, aynı adı taşıyan bölgeler ve giriş ekranında eksik ana bölge vardı. V8.9 testi bunları saymıyordu, çünkü yalnız ciddi seviyelere bakıyordu.

## `nosec` işaretleri
Üretim modüllerinde 32 satırda işaret var (Bandit çıktısı 31 atlanan bulgu sayıyor). 30'u B608 (SQL metni birleştirme), biri B101, biri B110. B608 satırlarını inceledim: birleştirilen parçalar sabit tablo/sütun adları, izin listesinden geçmiş alan adları, `?` yer tutucuları veya veritabanının kendi tablo listesi. Kullanıcı değerleri `?` ile gidiyor. Yeni olan tek işaret `backup.py` içinde ve tablo adını tırnaklıyor. Optik'in bağımsız bakması yine de yararlıdır.
