# Test özeti

Tarih (UTC): 2026-12-22T06:13:14Z · Commit: V9.1 çalışma ağacı

| Test | Sonuç | Çıkış kodu | Ham çıktı |
|---|---|---|---|
| Python unittest (tümü) | Ran 670 tests, OK | 0 | [unittest.txt](unittest.txt) |
| Local Inventory Python = JS | 18926 passed, 0 failed | 0 | [localinv-python-js.txt](localinv-python-js.txt) |
| profit.js vektörleri | 2159 passed, 0 failed | 0 | [node-profit.txt](node-profit.txt) |
| Analytics mock | 12 passed, 0 failed | 0 | [node-analytics.txt](node-analytics.txt) |
| Panel (Playwright + axe, tüm seviyeler) | 165 passed, 0 failed | 0 | [panel-playwright-axe.txt](panel-playwright-axe.txt) |
| Optik F01-F08 tekrar betiği | 0 of 10 checks reproduce | 0 | [optik-bulgulari.txt](optik-bulgulari.txt) |
| Yedekten dönme provası | 0 steps failed | 0 | [geri-yukleme-provasi.txt](geri-yukleme-provasi.txt) |
| Felaket senaryoları | 0 steps failed | 0 | [felaket-senaryolari.txt](felaket-senaryolari.txt) |
| Selfnamed yönlendirme ve karma satış günü | 32 scenarios, 0 scenarios failed | 0 | [yonlendirme-simulasyonu.txt](yonlendirme-simulasyonu.txt) |
| Bandit, üretim modülleri | Düşük 0, Orta 0, Yüksek 0 | 0 | [bandit-prod.txt](bandit-prod.txt) |
| Bandit, geliştirici araçları (bilgi amaçlı) | Düşük 6, Orta 5, Yüksek 0 | 1 | [bandit-tools.txt](bandit-tools.txt) |

Genel sonuç: GEÇTİ

Ek dosyalar: [ilk tam koşu, 3 başarısız test](ilk-kosu-3-hata-unittest.txt) (sonra düzeltildi) · [SQLite / PostgreSQL ölçümü](sqlite-postgresql.json) · SEO ve site hızı: `seo-performans/` klasörü
