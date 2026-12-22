# V9.0 Production Readiness: önce bunu okuyun

22.12.2026 · Kaynak: `kaynak/founders-server/` · Durum: **Optik yeniden denetimine hazır. Canlıya hazır DEĞİL.**

Optik'in V9.0 raporundaki F01-F08 bulguları yerel kodda düzeltildi ve test edildi. Gerçek mağaza, gerçek ödeme, barındırma ve dış yedek henüz yok; bunlar Arda'nın kararını bekliyor. Bu çalışmada Shopify ve Selfnamed üzerinde işlem yapılmadı, harcama yapılmadı, GitHub Actions etkinleştirilmedi, tema ve canlı mağaza değişmedi. Bütün veriler sentetiktir.

| Dosya | İçerik |
|---|---|
| [01-BULGU-KAPANIS.md](01-BULGU-KAPANIS.md) | F01-F08 ve PR-01..PR-09: önce/sonra sonuç, kanıt, kalan eksik |
| [02-TEHDIT-MODELI-VE-YETKI.md](02-TEHDIT-MODELI-VE-YETKI.md) | Tehditler, yetki matrisi, test/üretim sınırı, veri ve log saklama |
| [03-VERITABANI-YEDEK-GERI-DONUS.md](03-VERITABANI-YEDEK-GERI-DONUS.md) | Veritabanı mimarisi, geçiş, yedek, geri dönüş, izleme |
| [04-SHOPIFY-TEST-MAGAZASI-PLANI.md](04-SHOPIFY-TEST-MAGAZASI-PLANI.md) | Selfnamed bağlı olmayan test mağazası planı (uygulanmadı) |
| [05-KULLANIM-KILAVUZU.md](05-KULLANIM-KILAVUZU.md) | Arda için panel kılavuzu |
| [06-KARARLAR-VE-ACIK-RISKLER.md](06-KARARLAR-VE-ACIK-RISKLER.md) | Onay bekleyen kararlar ve kapanmamış riskler |

Ham test çıktıları: [test-sonuclari/v9.0/](../../test-sonuclari/v9.0/OZET.md) · Panel ve ekran görüntüleri: [onizleme/v9.0/](../../onizleme/v9.0/)

## Optik için yeniden çalıştırma
```
cd kaynak/founders-server
pip install -r requirements.txt                 # tek ek paket: cryptography
python3 tools/repro_v90.py .                    # F01-F08 senaryoları; beklenen: 0 of 10
python3 -m unittest discover -p "test_*.py"     # beklenen: 621 test, OK
node tests_js/localinv.test.js                  # Python = JS
python3 tools/restore_drill.py                  # yedekle, sil, geri yükle, karşılaştır
```
Aynı betiği V8.9 üzerinde çalıştırmak için `yedek/v8.9` dalını ayrı klasöre alıp yolunu verin: `python3 tools/repro_v90.py <v8.9 klasörü>/kaynak/founders-server`. Beklenen: 9 of 9. Geri dönüş bölümü için `tools/restore_drill.py --v89 <aynı yol>`.

Tarayıcı testi Playwright, axe-core ve Chrome ister (`PW_PATH`, `AXE_PATH`, `CHROME` değişkenleri): `node tests_js/panel.test.js`. Hepsini tek komutla çalıştıran betik: `ci-taslak/run-tests.sh`.

## Test dosyalarında değişenler
Eski beklentiler gevşetilmedi. `test_v89.py` ve `test_v87.py` içinde yalnız kurulum değişti: zorunlu işlem anahtarı ekleniyor, üretim testinde oturumla giriş yapılıyor. `panel.test.js` yeni giriş ekranına ve yeni etiketlere uyarlandı; axe artık bütün ihlal seviyelerini sayıyor.
