# V8.7 test özeti

| Test | Sonuç | Kaynak |
|---|---|---|
| Python unittest (tümü) | 536 / 536 geçti | [unittest-v87-full.md](unittest-v87-full.md) |
| Python unittest (V8.7 yeni) | 63 / 63 geçti | [unittest-v87-new.md](unittest-v87-new.md) |
| profit.js vektörleri (Node) | 2159 geçti, 0 hata | [node-tests.md](node-tests.md) |
| analytics mock (Node) | 12 geçti, 0 hata | [node-tests.md](node-tests.md) |
| panel.test.js (Playwright + axe) | 79 / 79 | [Sonuç raporu](../../raporlar/v8.7/V8_7_SONUC_RAPORU.md) (ham çıktı pakette yok) |
| Bandit (statik güvenlik) | Düşük 0, Orta 0, Yüksek 0 (9179 satır) | [bandit-v87.md](bandit-v87.md) |
| Lighthouse panel (mobil) | 100 / 100 / 96, SEO 50 (noindex, bilerek) | [lighthouse-panel-mobile.md](lighthouse-panel-mobile.md) |
| V8.6 repro, V8.7 üzerinde | V8.6 ile aynı | [repro-v86-on-v87.json](repro-v86-on-v87.json) |
| Migrasyon dry run | | [migration-dryrun.json](migration-dryrun.json) |
| Profit Python = JS (2000 vaka) | | [profit-sweep.json](profit-sweep.json) |

Makine tarafından okunabilir özet: [ozet.json](ozet.json)
