# Altyapı karşılaştırması ve aylık maliyet

Fiyatlar 21-22.12.2026 tarihinde sağlayıcıların kendi sayfalarından alındı, vergi hariçtir. Hesap açılmadı, hiçbir şey satın alınmadı.

**Durum: Arda 22.12.2026'da DigitalOcean satın alma işlemini şimdilik bekletti.** Aşağısı yalnız karşılaştırmadır.

## Önerim
**Tek DigitalOcean sunucusu + bugünkü SQLite + iki ayrı yerde şifreli yedek: ayda yaklaşık 23-28 dolar.** 50 dolarlık hedefin yaklaşık yarısı boş kalır. PostgreSQL'e geçiş koşulları aşağıda yazılı.

## Seçenekler

| | A. DO sunucu + SQLite (öneri) | B. DO sunucu + yönetilen PostgreSQL | C. Railway + SQLite (volume) | D. Railway + PostgreSQL |
|---|---|---|---|---|
| Sunucu | 2 GiB / 2 vCPU: 18,00 | 18,00 | 1 GB RAM + ort. 0,2 vCPU: 14,00 | aynı: 14,00 |
| Veritabanı | 0 | tek düğüm: 15,00 | volume 10 GB: 1,50 | 1 GB RAM + 0,2 vCPU + 10 GB: 15,50 |
| Sunucu yedeği | günlük, %30: 5,40 | 5,40 | volume yedeği (kullanıma göre) | PITR (kullanıma göre) |
| Dış yedek | B2: ilk 10 GB ücretsiz, veya Spaces 5,00 | aynı | B2: 0 | B2: 0 |
| **Aylık toplam** | **23,40 - 28,40** | **38,40 - 43,40** | **20,00** (Pro planın alt sınırı) | **yaklaşık 29,50** |
| Kesintisiz çift düğüm | yok | DB çift düğüm (yaklaşık 60) ile toplam yaklaşık 83, bütçe dışı | volume tek kopyaya bağlı | bu çalışmada fiyatlanmadı |

C ve D'deki işlemci ve bellek kullanımı **tahmindir**, ölçülmedi. Alan adı, e-posta/SMS ve izleme servisi tabloda yok.

Kaynaklar: [DO sunucu](https://www.digitalocean.com/pricing/droplets) · [DO yedek](https://docs.digitalocean.com/products/backups/details/pricing/) · [DO PostgreSQL](https://docs.digitalocean.com/products/databases/postgresql/details/pricing/) · [DO Spaces](https://docs.digitalocean.com/products/spaces/details/pricing/) · [Railway fiyat](https://docs.railway.com/pricing/plans) · [Railway volume yedeği](https://docs.railway.com/volumes/backups) · [Backblaze B2](https://www.backblaze.com/cloud-storage/pricing)

| Ölçüt | DigitalOcean sunucu | Railway |
|---|---|---|
| Maliyet | Sabit, önceden belli | Kullanıma göre değişir, üst sınır konmalı |
| Güvenlik | Güvenlik duvarı ve SSH bizde; işletim sistemi güncellemesi de **bizim işimiz** | İşletim sistemi onlarda; sabit IP ve güvenlik duvarı bilgisi okuduğum sayfalarda yoktu |
| Yedek | Sağlayıcı yedeği + bizim şifreli yedek | Volume silinirse yedekleri de silinir, aynı projede kalır; dış kopya şart |
| Performans | Ölçülmedi (hesap açmak gerekir) | Ölçülmedi |
| Büyüme | Sunucuyu büyüt, sonra yönetilen PostgreSQL ekle | Kaynak otomatik artar, fatura da artar |
| Günlük işletme | Biraz teknik bakım ister | Daha kolay |

Railway'i seçmek için geçerli neden: sunucu güncellemesiyle kimsenin ilgilenemeyecek olması.

## SQLite ve PostgreSQL 16 ölçümü
Aynı iş yükü, aynı makine: 2.000 sipariş denemesi, 1.200 adet stok. Her sipariş tek işlemde stok, satış, defter ve kuyruk yazar.

| Aynı anda yazan | Veritabanı | Ortanca | %95 | En yavaş | Fazla satış |
|---|---|---|---|---|---|
| 1 | SQLite | 0,50 ms | 1,18 ms | 3,9 ms | 0 |
| 1 | PostgreSQL | 0,68 ms | 1,66 ms | 4,8 ms | 0 |
| 4 | SQLite | 0,59 ms | 2,21 ms | 232 ms | 0 |
| 4 | PostgreSQL | 0,50 ms | 1,23 ms | 4,1 ms | 0 |
| 16 | SQLite | 0,66 ms | 34,7 ms | **1.043 ms** | 0 |
| 16 | PostgreSQL | 0,69 ms | 5,5 ms | 15,5 ms | 0 |

Okunuşu: İkisi de fazla satmadı. PostgreSQL yoğun eşzamanlı yazmada açıkça daha düzenli. SQLite'ta en kötü bekleme 1 saniye oldu; Shopify'ın 5 saniyelik webhook sınırının altında. Ardora'nın ilk aşamadaki sipariş sayısında 16 kişinin aralıksız aynı anda yazması beklenmez.

Sınırlar: Her satır tek koşudur, test konteynerinde yapıldı ve ağ gecikmesi içermez. Yönetilen PostgreSQL'de her sorguya ağ süresi eklenir. Barındırma performansı kanıtı değildir. [Ham sonuç](../../test-sonuclari/v9.1/sqlite-postgresql.json) · betik: `tools/db_compare.py`

## PostgreSQL'e ne zaman geçilmeli
Şunlardan biri olunca: ikinci uygulama sunucusu gerekirse; webhook cevabı %95'te 1 saniyeyi geçerse; başka bir uygulama aynı veriye bağlanacaksa; 6 saatten az veri kaybı istenirse. Geçiş küçük değil: kod SQLite'a özgü işlem ve şema komutları kullanıyor, bütün testlerin PostgreSQL üzerinde de geçmesi gerekir. Bu sürümde PostgreSQL desteği **yazılmadı**, yalnız karşılaştırıldı.
