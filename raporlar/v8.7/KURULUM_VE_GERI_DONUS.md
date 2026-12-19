# V8.7 yerel kurulum, çalıştırma ve geri dönüş

## Hızlı bakış (kurulum gerektirmez)
`ardora-v8.7-owner-panel.html` dosyasını tarayıcıda açın. Panel **tarayıcı demo** modunda açılır:
- Veriler yalnız o tarayıcıda (localStorage) tutulur.
- Sol alttaki rol seçimi (owner / operator / viewer) yalnız görünümü değiştirir.
- Gerçek yetki kontrolü yerel sunucu modundadır.

## Yerel sunucu modu (gerçek rol kontrolü)
Gereken: Python 3.11+ (yalnız standart kütüphane).

```
cd 03-kaynak/founders-server-v8.7
python3 build_panel.py                 # dist/ardora-v8.7-owner-panel.html
python3 admin_server.py --demo         # http://127.0.0.1:8787/
```

Komut owner, operator ve viewer için **bu çalıştırmaya özel** token yazdırır. Tarayıcıda giriş ekranına bu token yapıştırılır.
- Sunucu yalnız 127.0.0.1'de dinler. `--host 0.0.0.0` reddedilir.
- Veritabanı geçici bir klasörde oluşur. Gerçek veri yoktur.

## Testler
```
python3 -m unittest discover -p "test_*.py"     # 536 test
node tests_js/profit.test.js                     # 49 el hesabı vakası + 2000 Python=JS karşılaştırması
node tests_js/analytics.test.js                  # 12
node tests_js/panel.test.js                      # 79 (Playwright + Chrome + axe-core gerekir)
bandit -r . -x ./test_*.py,./tests_js,./tools,./fixtures,./results86,./results87
```

## Veri dosyalarını yeniden üretme
```
python3 tools/build_v87_data.py                  # lansman (73 ID), medya, SEO
python3 tools/profit_sweep.py results87/profit-sweep.json
python3 tools/export_v87.py <klasör>              # CSV/JSON/HTML dışa aktarımlar
```

## Sürüm ve yedek
- **Sunucu git deposu:** dal `v8.7`, etiket `v8.7-dev`. V8.6 dalı (`v8.6`) ve etiketi (`v8.6-dev`) değişmeden duruyor, `v8.5-dev` de korunuyor. Paket içindeki `founders-server-v8.7.gitbundle` hepsini içerir.
- **Tema, Coming Soon ve Member Club demosu:** V8.7'de değişmedi. V8.6 dosyaları ayrı duruyor (`ARDORA-WELLNESS-V8.6-DENETIM-PAKETI.zip`).
- **Veritabanı:**
  - V8.7'nin tek yeni tablosu `opsadmin` modülündeki ayrı migrasyon izidir.
  - V8.6 ve V8.5 tabloları değişmedi.
  - Migrasyon kuru testi (V8.5 → V8.7 → yedek → V8.5 ile açma → geri yükleme) sonucu `same_totals_everywhere: true`.

## Geri dönüş
1. Kodu geri almak için: `git checkout v8.6-dev` (ya da V8.6 ZIP'indeki bundle).
2. `ops-*.db` dosyası yalnız V8.7 paneline aittir. Silinmesi diğer modülleri etkilemez.
3. Gerçek mağazada geri alınacak bir şey yok, çünkü hiçbir bağlantı veya yayın yapılmadı.
