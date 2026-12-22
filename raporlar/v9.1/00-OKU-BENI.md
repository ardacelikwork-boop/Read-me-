# V9.1: önce bunu okuyun

22.12.2026 · **Optik denetimine hazır. Canlıya hazır DEĞİL.**

Canlı mağaza değişmedi, site yayınlanmadı, gerçek sipariş oluşturulmadı, SMS gönderilmedi, sunucu kurulmadı, harcama yapılmadı, GitHub Actions etkinleştirilmedi. Bütün veriler sentetiktir.

| Dosya | İçerik |
|---|---|
| [01-ALTYAPI-VE-MALIYET.md](01-ALTYAPI-VE-MALIYET.md) | SQLite / PostgreSQL ölçümü, DigitalOcean / Railway, aylık maliyet |
| [02-YEDEK-VE-FELAKET-PLANI.md](02-YEDEK-VE-FELAKET-PLANI.md) | Otomatik yedek, denenen felaketler, geri dönüş adımları |
| [03-ORTAK-UYELIK-VE-KURALLAR.md](03-ORTAK-UYELIK-VE-KURALLAR.md) | Yerel müşterinin üyelik hakları, onaylanan kurallar |
| [04-GUVENLIK.md](04-GUVENLIK.md) | Giriş, API ve webhook; testte bulunan hatalar |
| [05-PARTI-GERI-CAGIRMA-VE-500-DOLAR.md](05-PARTI-GERI-CAGIRMA-VE-500-DOLAR.md) | Parti, son kullanma, geri çağırma, başlangıç stoku |
| [06-SHOPIFY-TEST-VE-SELFNAMED.md](06-SHOPIFY-TEST-VE-SELFNAMED.md) | Test mağazası planı, yönlendirme simülasyonu |
| [07-KARARLAR-VE-ACIK-RISKLER.md](07-KARARLAR-VE-ACIK-RISKLER.md) | K1-K8 yeniden değerlendirme, yeni kararlar, açık riskler |
| [08-PANEL-KILAVUZU.md](08-PANEL-KILAVUZU.md) | Panelde yeni işler |
| [seo-performans/01](seo-performans/01-SONUC-VE-KARSILASTIRMA.md) | SEO ve hız sonucu, V9.0 / V9.1 karşılaştırması, ölçülemeyenler |
| [seo-performans/02](seo-performans/02-GOOGLE-KURULUM-REHBERI.md) | Search Console, Merchant Center, GA4 hazırlığı |
| [seo-performans/03](seo-performans/03-ORANGE-COUNTY-YEREL-GORUNURLUK.md) | Orange County yerel arama |

## Tek dosyada teslim
[V9.1 master ZIP](https://raw.githubusercontent.com/ardacelikwork-boop/Read-me-/main/paketler/ARDORA-WELLNESS-V9.1-MASTER.zip): kaynak kod, tema, raporlar, önizlemeler, ham sonuçlar. Bütünlük: içindeki `SHA256SUMS.txt`. Önizlemeler: [panel](../../onizleme/v9.1/) ve [mağaza](../../onizleme/v9.1/magaza/) (`index.html`). GitHub HTML'i çalıştırmaz, ZIP'i açıp tarayıcıda açın.

## Mağaza hızı (mobil Lighthouse, yerel test ortamı, 3 koşunun ortancası)

| Sayfa | V9.0 | V9.1 | LCP V9.1 | CLS V9.1 |
|---|---|---|---|---|
| Ana sayfa | 82 | **90** (sınırda) | 2,12 sn | 0,001 |
| Ürün | 89 | **97** | 1,97 sn | 0 |
| Koleksiyon | 91 | **97** | 2,04 sn | 0 |
| Sepet | 92 | **97** | 2,11 sn | 0 |

Bu **gerçek Shopify ölçümü değildir**. Gerçek ziyaretçi INP'si, uygulamaların yükü, gerçek fotoğraf ve video, Safari ve gerçek telefon ölçülmedi.

Başarısız veya açık kalan kontroller: tıklama testi ikinci tam koşuda 4'te 2 kaldı, düzeltilip geçti ([kayıt](../../test-sonuclari/v9.1/seo-performans/test-tiklama-gecikmesi-ILK-BASARISIZ.txt)); Shopify Theme Check'te Sense'ten gelen 2 hata ve 9 uyarı duruyor; Merchant ürün dosyası taslaktır, yüklenmeye hazır değildir.

## Test sonucu ([ham çıktılar](../../test-sonuclari/v9.1/OZET.md))

| Sunucu ve panel | V9.0 | V9.1 |
|---|---|---|
| Sunucu testleri | 621 | **670 geçti** (49 yeni) |
| Python = tarayıcı eşitliği | 18.926 | 18.926 geçti |
| Panel (tarayıcı + erişilebilirlik) | 144 | 165 geçti |
| Kâr hesabı / analytics | 2.159 / 12 | aynı, geçti |
| Optik F01-F08 tekrarı | 0 / 10 | 0 / 10 |
| Felaket ve yönlendirme | yoktu | 18 adım ve 32 senaryo, 0 hata |

İlk tam koşuda 3 sunucu testi başarısız oldu, düzeltildi: [ilk kayıt](../../test-sonuclari/v9.1/ilk-kosu-3-hata-unittest.txt).

Eski testlerde değişenler: `test_v85.py` içinde 3 beklenti, 100 puan = 2 dolar onayı yüzünden değişti (puan yükümlülüğü artık dolar olarak hesaplanıyor). `test_v87.py` içinde bir kurulum satırı, operator'a ikinci adım zorunlu olduğu için değişti.

## Optik için yeniden çalıştırma
```
cd kaynak/founders-server && pip install -r requirements.txt
python3 -m unittest discover -p "test_*.py"     # 670 test, OK
python3 -m unittest -v test_v91                 # yalnız yeni testler
python3 tools/routing_sim.py                    # 32 senaryo
python3 tools/dr_scenarios.py                   # felaket senaryoları
python3 tools/repro_v90.py .                    # beklenen: 0 of 10
```
Tümü: `ci-taslak/run-tests.sh`. Tarayıcı testi Playwright, axe-core ve Chrome ister.
