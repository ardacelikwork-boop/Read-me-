# Güvenlik değişiklikleri

| Alan | V9.1 | Kanıt |
|---|---|---|
| İki aşamalı giriş | Üretimde owner yanında operator için de zorunlu | `SignIn` testleri |
| Hesap kilitleme saldırısı | Son 30 günde bilinen adresten gelen kişi, yabancının denemeleri yüzünden kilitlenmez | `SignIn` |
| Yeni adres | Günlüğe `auth.new_address` yazılır (bildirim gönderilmez) | `SignIn` |
| Kayıp telefon | Yalnız sunucu konsolundan kurtarma; oturumlar kapanır, günlük tutulur | `SignIn` |
| Oturum | 30 dakika hareketsizlik, en fazla 12 saat (V9.0'dan) | `test_v90` |
| Webhook | HMAC, mağaza adı, tekrar kimliği, boyut sınırı; hatalı imzada adres başına 5 dakikada 30 deneme | `Edge` |
| Webhook yükü | 120 istek aynı anda: hepsi 200, tekrarlar bir kez sayıldı | [simülasyon](../../test-sonuclari/v9.1/yonlendirme-simulasyonu.txt) |
| Müşteri API'si | İmzalı app proxy; müşteri numarası yalnız Shopify imzasından okunur | `Edge` |
| Sahte yerel olay | Dışarıdan `local:` kimlikli webhook reddedilir | `Routing` |
| Gizli anahtarlar | Üretimde eksik, kısa veya iki kez kullanılmış anahtarla servis açılmaz | `SignIn` |
| Müşteri verisi silme | Shopify silme isteği yerel satış bağını da siler | `Operations` |

Yayımlanan kodda Bandit: üretim modüllerinde 0 bulgu. Geliştirici araçlarında 6 düşük, 5 orta (test betikleri; [ham çıktı](../../test-sonuclari/v9.1/bandit-tools.txt)).

## Test sırasında bulunan ve düzeltilen hatalar
- Yanlış üye kodu engeli, kodsuz satışları da durduruyordu.
- Yoğun webhook anında bağlantı kuyruğu (5) taşıyor, bağlantı kopuyordu. Kuyruk 128 yapıldı.
- Sağlık sayfası her istekte tam denetim yapıyordu; 30 saniye önbelleğe alındı.
- Founders eşiği servis içinde varsayılana bırakılmıştı; tam test koşusunda 3 test bu yüzden düştü. Artık onaylı kural dosyasından açıkça veriliyor. [İlk koşunun ham kaydı](../../test-sonuclari/v9.1/ilk-kosu-3-hata-unittest.txt)

## Kalanlar
TLS, güvenlik duvarı, VPN/IP sınırı ve alarm barındırma kurulunca yapılır. Bağımsız sızma testi yapılmadı.
