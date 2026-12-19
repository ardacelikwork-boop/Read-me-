# V8.9 Local Inventory: test özeti

Tarih 19.12.2026 · Tüm testler yerelde, sahte veriyle koşuldu. Shopify, Selfnamed, Uber veya ödeme bağlantısı yok.

| Test | Sonuç | Ham çıktı |
|---|---|---|
| Python unittest (tümü) | **563 / 563** geçti (V8.7: 536 + V8.9: 27) | [unittest-tumu.txt](unittest-tumu.txt) |
| Python unittest (V8.9 yeni, `test_v89.py`) | **27 / 27** geçti: ayrım, stok, satış, rapor, HTTP | [unittest-v89-yeni.txt](unittest-v89-yeni.txt) |
| Python = JS eşitliği (`tests_js/localinv.test.js`) | **18.926 kontrol, 0 hata**. 302 senaryo (2 sabit + 300 rastgele), 18.924 işlem. Sunucu (localinv.py) ve tarayıcı demosu (localinv.js) her işlemde aynı sonucu veya aynı hata kodunu döndürüyor. | [localinv-python-js-esitlik.txt](localinv-python-js-esitlik.txt) |
| Sabit senaryo sonuçları (elle doğrulanan rakamlar) | Ortalama maliyet 17.20; satış kârları 43.90 / 5.46 / 13.70; 19.12 günü net kâr 63.06; 20.12 iade etkisi −54.00; aralık ayı net kâr 9.06 | [local-fixture-sonuclari.json](local-fixture-sonuclari.json) |
| Panel (Playwright + axe, demo ve sunucu modu) | **117 / 117** (V8.7: 79). Local Inventory akışları her iki modda: mal kabul, satış ve stok düşümü, düşük stok uyarısı, Selfnamed SKU reddi, rapor, geçmiş, rol kısıtları, mobil taşma yok, axe ihlali 0 | [panel-playwright-axe.txt](panel-playwright-axe.txt) |
| profit.js vektörleri + analytics mock | 2159 + 12 geçti (değişmedi) | [node-profit-analytics.txt](node-profit-analytics.txt) |
| Bandit (V8.9 modülleri: localinv, admin_server, opsadmin, build_panel) | **Düşük 0, Orta 0, Yüksek 0** (1860 satır) | [bandit-v89-moduller.txt](bandit-v89-moduller.txt) |
| Bandit (tüm klasör, testler ve araçlar dahil) | Düşük 12, Orta 2, Yüksek 0. Bulguların hepsi test ve araç dosyalarında. 2 Orta bulgu eski testlerde (test_v81 B608, test_v86 B104). V8.9'dan gelenler: test_v89 subprocess (B404/B603) ve parity aracının tohumlu random kullanımı (B311). | [bandit-tum-klasor.txt](bandit-tum-klasor.txt) |

Ekran görüntüleri: [masaüstü](../../onizleme/v8.9/local-desktop.png) · [mobil 390 px](../../onizleme/v8.9/local-mobile.png)

Testler sırasında bulunup düzeltilen hatalar:
1. Rastgele senaryolarda "database is locked" hatası çıktı. `update_item`, yetki reddini işlem açıkken ikinci bir bağlantıyla denetim kaydına yazıyordu. Yetki kontrolü işlemden önceye alındı, JS tarafı da aynı sıraya getirildi.
2. Rapor tarihi yalnız biçim olarak kontrol ediliyordu, bu yüzden `2026-13-01` ve `2026-02-30` kabul ediliyordu. Artık gerçek takvim kontrolü yapılıyor (Python ve JS aynı kural).

Makine tarafından okunabilir özet: [ozet.json](ozet.json)
