# V9.0 test özeti

Tarih (UTC): 2026-12-22T03:23:49Z · Kod: V9.0 commit'indeki dosyaların aynısı (testler commit'ten hemen önce koşuldu)

| Test | Sonuç | Çıkış kodu | Ham çıktı |
|---|---|---|---|
| Python unittest (tümü) | Ran 621 tests, OK | 0 | [unittest.txt](unittest.txt) |
| Local Inventory Python = JS | 18926 passed, 0 failed | 0 | [localinv-python-js.txt](localinv-python-js.txt) |
| profit.js vektörleri | 2159 passed, 0 failed | 0 | [node-profit.txt](node-profit.txt) |
| Analytics mock | 12 passed, 0 failed | 0 | [node-analytics.txt](node-analytics.txt) |
| Panel (Playwright + axe, tüm seviyeler) | 144 passed, 0 failed | 0 | [panel-playwright-axe.txt](panel-playwright-axe.txt) |
| Optik F01-F08 tekrar betiği | 0 of 10 checks reproduce | 0 | [optik-bulgulari.txt](optik-bulgulari.txt) |
| Yedekten dönme provası | 0 steps failed | 0 | [geri-yukleme-provasi.txt](geri-yukleme-provasi.txt) |
| Bandit, üretim modülleri | Düşük 0, Orta 0, Yüksek 0 | 0 | [bandit-prod.txt](bandit-prod.txt) |
| Bandit, geliştirici araçları (bilgi amaçlı) | Düşük 6, Orta 0, Yüksek 0 | 1 | [bandit-tools.txt](bandit-tools.txt) |

Genel sonuç: GEÇTİ

## Karşılaştırma ve notlar
- Aynı Optik betiği V8.9 üzerinde: **9 of 9** bulgu tekrar etti: [optik-bulgulari-v8.9.txt](optik-bulgulari-v8.9.txt). V9.0'da bir kontrol fazladır (anahtarsız satış denemesi), bu yüzden 10.
- Python 621 = V8.9'un 563 testi + 58 yeni test. Yalnız yeniler: [unittest-v90-yeni.txt](unittest-v90-yeni.txt).
- Python = JS testi iki uygulamanın aynı davrandığını gösterir, iş kuralının doğruluğunu tek başına göstermez.
- Bandit araç klasöründeki 6 düşük bulgu geliştirici betiklerindedir (assert, tohumlu rastgele sayı, subprocess); genel sonucu etkilemez, gizlenmedi.
- `unittest.txt` içindeki ResourceWarning satırları kapatılmayan SQLite bağlantılarıdır; hata sayılmaz, temizlenmedi.
- Koşulmayanlar: Lighthouse, ekran okuyucuyla elle test, yük testi, gerçek Shopify/ödeme/Selfnamed testi.
- Bütün veriler sentetiktir. Tekrar: `ci-taslak/run-tests.sh`.
