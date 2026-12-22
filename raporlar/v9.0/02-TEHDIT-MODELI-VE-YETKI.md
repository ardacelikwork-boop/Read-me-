# Tehdit modeli, yetki ve veri saklama

## Korunanlar
Stok ve satış defteri, panel hesapları, üyelik verileri (telefon özeti, aktivasyon kodları), Shopify uygulama anahtarı, yedekler.

## Tehditler

| Tehdit | Önlem | Kalan risk |
|---|---|---|
| Çalınan anahtar | Anahtar tek başına yetmez, owner için ikinci adım gerekir; 90 günde biter, iptal edilebilir | Operator ve viewer için ikinci adım zorunlu değil |
| Parola/kod denemesi | 15 dakikada kişi+adres 5, kişi 20, adres 20 hata sınırı | Kişi adını bilen biri 20 hatayla o kişiyi 15 dakika kilitleyebilir. Panel internete açılırsa VPN veya IP sınırı eklenmeli |
| Çalınan oturum | HttpOnly + SameSite=Strict çerez, 30 dk hareketsizlik, 12 saat üst sınır, çıkışta iptal | Ele geçirilmiş bilgisayar açık oturumu kullanabilir |
| Sahte site üzerinden işlem | CSRF değeri, Origin kontrolü, JSON zorunluluğu, Host listesi | |
| Sayfaya kod enjeksiyonu | Her cevapta yeni CSP nonce, çıktıların kaçışlanması | Stil için `unsafe-inline` duruyor |
| Log şişirme | Bozuk token kaydı 15 dakikada en fazla 20 satır | |
| Aynı webhook'un tekrar gelmesi | HMAC, webhook kimliği, Shopify sipariş numarası tekil | Gerçek Shopify ile denenmedi |
| Yerel ürünün Selfnamed'e gitmesi | `L-` kuralı, karışık sipariş owner'a bırakılır | Gerçek mağazada **kanıtlanmadı**, bkz. 04 |
| Yedeğin çalınması veya bozulması | AES-256-GCM, değişen tek bayt reddedilir | Anahtar kaybolursa yedek açılamaz |
| Veritabanı dosyasının okunması | Oturum ve anahtarlar özet halinde, ikinci adım sırrı şifreli, dosya izni 0600 | Satış kayıtları dosyada açık; sunucu diski şifreli olmalı |
| Herkese açık depo | Gerçek sır, müşteri verisi, aktivasyon kodu konmaz; yüklemeden önce taranır | |

## Yetki matrisi (sunucuda uygulanır)

| İşlem | Viewer | Operator | Owner |
|---|---|---|---|
| Görme, rapor | ✓ | ✓ | ✓ |
| Ürün taslağı, kural gönderme, dışa aktarma | | ✓ | ✓ |
| Mal kabul, stok çıkışı, satış, rezervasyon, ödeme, teslim | | ✓ | ✓ |
| Ödenmemiş satışı iptal | | ✓ | ✓ |
| Ödenmiş satışı iptal, iade | | | ✓ |
| Sayım düzeltme, maliyet değiştirme | | | ✓ |
| Kural onayı, geri alma, CSV uygulama | | | ✓ |
| Personel, anahtar, oturum yönetimi | | | ✓ |

Kanıt: `test_role_matrix_for_local_stock`, `test_only_the_owner_manages_staff`, panel testi.

## Test ve üretim sınırı

| | Geliştirme | Üretim (`ARDORA_ENV=production`) |
|---|---|---|
| `--demo` | var | reddedilir |
| Erişim anahtarıyla doğrudan API | yalnız kod içi testlerde | reddedilir, oturum gerekir |
| `ARDORA_PUBLIC_ORIGIN` (https) | isteğe bağlı | yoksa başlamaz |
| Çerez | HttpOnly | Secure, `__Host-`, HSTS |
| Shopify / Selfnamed bağlantısı | yok | panel sunucusunda hâlâ yok |

Her ortamın ayrı veritabanı, `ARDORA_SECRET_KEY` ve yedek anahtarı olmalı. Üretim verisi test ortamına kopyalanmaz.

## Saklama (öneri, onay bekliyor)

| Veri | Süre | Durum |
|---|---|---|
| Satış, iade, vergi, stok hareketleri | En az 4 yıl. CDTFA satış vergisi kayıtları için bunu istiyor ([kaynak](https://cdtfa.ca.gov/industry/new-permit-and-license-holders/managing-your-sales.htm)) | Kod hiçbirini silmiyor |
| İşlem günlüğü | 4 yıl öneriyorum | Silinemez; otomatik temizlik yok |
| Webhook gövdeleri | 30 gün | Kodda var (`inbox.purge`), zamanlayıcı yok |
| Bitmiş oturumlar, hatalı girişler | 90 gün öneriyorum | Temizlik zamanlayıcısı yok |
| Yedekler | 30 günlük + 12 aylık öneriyorum | `prune` var, aylık kopya kuralı yok |

Local Inventory'de müşteri adı, telefon veya adres alanı yoktur. Not alanına yazılan e-posta ve telefon maskelenir, isim maskelenemez; bu yüzden isim yazmayın.
