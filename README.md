# Ardora Wellness – denetim deposu (salt okunur)

Ardora Wellness geliştirme paketlerinin bağımsız denetim (Optik) için herkese açık kopyası. Tüm veriler sahte/demo verisidir; gerçek API anahtarı, token, şifre veya müşteri verisi yoktur. Canlı mağazaya bağlı değildir.

**Güncel sürüm: V9.1 SEO, Performance & Production Infrastructure** (**canlıya hazır değil**, Optik denetimi bekleniyor) · Başlangıç: [raporlar/v9.1/00-OKU-BENI.md](raporlar/v9.1/00-OKU-BENI.md) · [Master ZIP](https://raw.githubusercontent.com/ardacelikwork-boop/Read-me-/main/paketler/ARDORA-WELLNESS-V9.1-MASTER.zip) · Test özetleri: [sunucu ve panel](test-sonuclari/v9.1/OZET.md), [SEO ve hız](raporlar/v9.1/seo-performans/01-SONUC-VE-KARSILASTIRMA.md) · Tüm sürümler: [SURUMLER.md](SURUMLER.md) · Her dosyanın doğrudan bağlantısı: [DOSYA-LISTESI.md](DOSYA-LISTESI.md)

Önceki: V9.0 Production Readiness · [raporlar/v9.0/00-OKU-BENI.md](raporlar/v9.0/00-OKU-BENI.md)

**V9.0 öncesi durum raporu (mimari, testler, bilinen eksikler):** [raporlar/v9.0-hazirlik/V9_0_ONCESI_DURUM_RAPORU.md](raporlar/v9.0-hazirlik/V9_0_ONCESI_DURUM_RAPORU.md)

Önceki: V8.8 (araştırma, denetim ve finans hazırlığı) · [raporlar/v8.8/00-OKU-BENI.md](raporlar/v8.8/00-OKU-BENI.md)

| Klasör | İçerik |
|---|---|
| [kaynak/founders-server/](kaynak/founders-server/) | Sunucu ve panel kaynak kodu (her sürümde aynı yolda güncellenir, böylece commit farkları görünür) |
| [kaynak/theme/](kaynak/theme/) | Shopify teması (V9.1 geliştirme kopyası, canlı değil); test ortamı [kaynak/theme-lab/](kaynak/theme-lab/) |
| [raporlar/v9.1/](raporlar/v9.1/) | **V9.1:** altyapı maliyeti, felaket planı, ortak üyelik, güvenlik, parti takibi, test planı, kararlar, SEO ve hız |
| [test-sonuclari/v9.1/](test-sonuclari/v9.1/) | V9.1 ham çıktılar (başarısız ilk koşular dahil), [OZET.md](test-sonuclari/v9.1/OZET.md) |
| [onizleme/v9.1/](onizleme/v9.1/) | V9.1 owner panel (tek HTML) ve [mağaza önizlemesi](onizleme/v9.1/magaza/) |
| [veri/v9.1/](veri/v9.1/) | SEO metinleri, yönlendirmeler, Google hazırlık dosyaları |
| [raporlar/v9.0/](raporlar/v9.0/) | **V9.0:** bulgu kapanışı, tehdit modeli, yedek ve geri dönüş, Shopify test mağazası planı, kılavuz, kararlar |
| [test-sonuclari/v9.0/](test-sonuclari/v9.0/) | V9.0 ham test çıktıları, [OZET.md](test-sonuclari/v9.0/OZET.md) |
| [onizleme/v9.0/](onizleme/v9.0/) | V9.0 owner panel (tek HTML dosyası) ve ekran görüntüleri |
| [raporlar/v8.9/](raporlar/v8.9/) | **V8.9 Local Inventory:** [00-OKU-BENI.md](raporlar/v8.9/00-OKU-BENI.md), [kullanım rehberi](raporlar/v8.9/LOCAL_INVENTORY_KULLANIM_REHBERI.md) |
| [test-sonuclari/v8.9/](test-sonuclari/v8.9/) | V8.9 ham test çıktıları, [OZET.md](test-sonuclari/v8.9/OZET.md) |
| [onizleme/v8.9/](onizleme/v8.9/) | V8.9 owner panel (tek HTML dosyası) ve Local Inventory ekran görüntüleri |
| [raporlar/local-sales/](raporlar/local-sales/) | **Orange County local satış (19.12.2026, araştırma/plan):** [LOCAL_SALES_STRATEGY.md](raporlar/local-sales/LOCAL_SALES_STRATEGY.md), [LOCAL_DELIVERY_COMPARISON.md](raporlar/local-sales/LOCAL_DELIVERY_COMPARISON.md), [LOCAL_STOCK_PLAN.md](raporlar/local-sales/LOCAL_STOCK_PLAN.md); hesaplar [veri/local-sales/](veri/local-sales/) |
| [raporlar/v8.8/](raporlar/v8.8/) | V8.8: denetim/test raporu, rakip analizi, fiyat karşılaştırması, 30/60/90 hedefler, araç listesi, Pazar finans dosyası, Pazartesi staging listesi, ana görev listesi |
| [test-sonuclari/v8.8/](test-sonuclari/v8.8/) | V8.8 yeniden koşulan testlerin ham çıktıları, [OZET.md](test-sonuclari/v8.8/OZET.md) |
| [veri/v8.8/](veri/v8.8/) | Finans hesapları (CSV/JSON + betik), rakip fiyatları, ana liste, araç metaverisi |
| [ci-taslak/](ci-taslak/) | GitHub Actions test iş akışı **taslağı (etkin değil)** |
| [raporlar/v8.7/](raporlar/v8.7/) | Sonuç raporu, sabah raporu, iş kuralları, kurulum ve geri dönüş |
| [test-sonuclari/v8.7/](test-sonuclari/v8.7/) | Test çıktıları (Markdown + JSON), [OZET.md](test-sonuclari/v8.7/OZET.md), [ozet.json](test-sonuclari/v8.7/ozet.json) |
| [onizleme/v8.7/](onizleme/v8.7/) | HTML önizlemeler ve ekran görüntüleri |
| [veri/v8.7/](veri/v8.7/) | Profit Lab, entegrasyon, medya/SEO, lansman verileri (CSV/JSON/MD) |
| [paketler/](paketler/) | Sürüm ZIP dosyaları |

## Değişiklikleri inceleme
- V9.1 sunucu ve panel: [cbcb762...d0e70d4](https://github.com/ardacelikwork-boop/Read-me-/compare/cbcb762...d0e70d4) · V9.1 tema: [8a1b297...776a0ce](https://github.com/ardacelikwork-boop/Read-me-/compare/8a1b297...776a0ce)
- V9.0, tüm değişiklikler: [3c92223...2979a17](https://github.com/ardacelikwork-boop/Read-me-/compare/3c92223...2979a17)
- V8.9 kod yedeği: [yedek/v8.9 dalı](https://github.com/ardacelikwork-boop/Read-me-/tree/yedek/v8.9)
- V8.9 Local Inventory, tüm değişiklikler (kod, testler, belgeler): [3374bea...2299c79](https://github.com/ardacelikwork-boop/Read-me-/compare/3374bea...2299c79)
- Sunucu kodu V8.6 → V8.7: [V8.6 → V8.7 (sunucu)](https://github.com/ardacelikwork-boop/Read-me-/compare/474da9e...dafe7bc)
- Sunucu commit geçmişi: [founders-server dalı](https://github.com/ardacelikwork-boop/Read-me-/commits/founders-server)
- Paket farkı V8.7 → V8.8: [https://github.com/ardacelikwork-boop/Read-me-/compare/5d366e5...70caf72](https://github.com/ardacelikwork-boop/Read-me-/compare/5d366e5...70caf72)
- Paketler arası fark: SURUMLER.md tablosunda her sürüm için compare bağlantısı

## İndirme
- V9.1 master ZIP: https://raw.githubusercontent.com/ardacelikwork-boop/Read-me-/main/paketler/ARDORA-WELLNESS-V9.1-MASTER.zip
- SHA-256 (V9.1 master ZIP): `b6a3aad96c3319e5e814c3718b7b9ae32deb3f249be15cbc9eb9a5b5545f212c`
- V9.1 tema ZIP (geliştirme kopyası, canlıya yüklemeyin): https://raw.githubusercontent.com/ardacelikwork-boop/Read-me-/main/paketler/ardora-v9.1-theme-dev.zip
- V8.7 ZIP: https://raw.githubusercontent.com/ardacelikwork-boop/Read-me-/main/paketler/ARDORA-WELLNESS-V8.7-OPERASYON-PAKETI.zip
- Deponun tamamı ZIP olarak: https://github.com/ardacelikwork-boop/Read-me-/archive/64d2fd3fd15f226d01c09507e1cafb3be66d63b0.zip
- SHA-256 (V8.7 paketi): `90bbe9ae656faebe7994c67ac084b93798d7070ffe0cc6b535ee3c7bc84fa73f`
- Eski bağlantı da çalışır: https://raw.githubusercontent.com/ardacelikwork-boop/Read-me-/main/ARDORA-WELLNESS-V8.7-OPERASYON-PAKETI.zip
