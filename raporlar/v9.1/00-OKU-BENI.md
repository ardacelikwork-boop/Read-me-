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

## Test sonucu ([ham çıktılar](../../test-sonuclari/v9.1/OZET.md))

| Test | V9.0 | V9.1 |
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
