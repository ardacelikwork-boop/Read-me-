# ARDORA WELLNESS — V8.7 gece operasyon sprinti sonuç raporu
**19 Aralık 2026 · yalnız yerel geliştirme ve sahte veri · canlı mağaza yayınlanmadı**

## 0. V8.6 durumu ve yedek
- V8.6 bitti ve ayrı teslim edildi (`ARDORA-WELLNESS-V8.6-DENETIM-PAKETI.zip`).
- V8.7, V8.6'nın üstünde yeni bir `v8.7` dalında geliştirildi.
- Etiketler: `v8.5-dev` = 7616724, `v8.6-dev` = 474da9e, `v8.7-dev` = dafe7bc.
- `git diff v8.6-dev v8.7-dev`: 34 dosya, **yalnız ekleme** (10392 satır). V8.6'nın hiçbir mevcut dosyası, test beklentisi veya güvenlik düzeltmesi değişmedi.
- V8.6 denetim probu (`results86/repro_v86.py`) V8.7 kodunda yeniden çalıştırıldı. Çıktısı V8.6'daki sonuçla **birebir aynı** (`results87/repro-v86-on-v87.json`). 7 bulgunun hiçbiri yeniden açılmadı.
- Migrasyon kuru testi (V8.5 → V8.7 → yedek → V8.5 ile açma → geri yükleme): `same_totals_everywhere: true`.
- Tema, Coming Soon ve Member Club demosu V8.7'de değişmedi.

## 1. P0 — Sahip/operasyon paneli (E12, F02, F04, G05, G06)
- **Kod:** `opsadmin.py` (kalıcı SQLite deposu), `admin_server.py` (yerel API) ve `web/panel_src.html` → `ardora-v8.7-owner-panel.html`.
- **Menü:** Overview, Catalog & Pricing, Profit Lab, Founders 100, Member Club, Monthly Rewards, Inventory & Fulfillment, Media, Launch Readiness, Audit Log.
- **Görünüm:** siyah, şampanya altın ve fildişi; sade, okunur tipografi.
- **Ürün düzenleme:** draft fiyat, maliyet, maliyet durumu (verified / draft / unknown), kaynak, tarih, para birimi, ambalaj, kargo, stok ve görsel durumu. Kaynak SKU kilitli.
- **Her değişiklik:** şema → sürüm kontrolü → atomik yazım → geçmiş → audit.
  - Geri alma ileri yönlü ve yalnız owner'a açık.
  - İki admin çakışırsa ikincisi conflict alır.
- **Ödül kuralı editörü:** ay, kitle, minimum harcama, ödül türü, hediye SKU'su, puan/indirim, bütçe, adet, maliyet, geçerlilik ve birleştirme.
  - Akış: taslak → onay kuyruğu → demo onayı.
  - **Activate düğmesi devre dışı**, sunucu da 423 döner.
  - Arda kararı eksikse demo onayı da reddedilir.
- **Güvenlik:**
  - Sunucu tarafında rol ve token kontrolü (token yalnız hash olarak saklanır).
  - Mağaza izolasyonu.
  - Yalnız 127.0.0.1'e bağlanır.
  - JSON + özel başlık + Origin kontrolü (CSRF).
  - noindex, CSP ve no-store başlıkları; güvenli hata mesajları.
  - Audit redakte ediliyor ve yalnız eklenebilir.
- **İçe/dışa aktarma:** CSV maliyet dry run + fark + geçersiz satır listesi (uygulama yalnız owner, hash ve 1 saat sınırıyla). JSON snapshot (kişisel veri yok). HTML rapor.

## 2. P0 — Profit Lab (F01, F02, F03, F05, E06, E08)
- **Motor:** `profit.py` (Decimal → tam sayı cent) ve aynısının tarayıcı sürümü `web/profit.js` (BigInt).
- **Girdiler:** planın istediği tüm alanlar düzenlenebilir.
  - Adet, fiyat ve maliyet; satır ve sipariş indirimi (birleştirme ve tavan).
  - Müşteri kargosu; ödeme yüzdesi ve sabit ücret (sipariş başına 1 kez).
  - Vergi (gelir değil; istenirse ücret tabanına dahil); gerçek kargo × paket sayısı; tedarik kargo payı.
  - Ambalaj, gümrük, kart maliyeti.
  - Hediye: malzeme, işçilik, üretim süresi, arıza oranı, ayrı kargo.
  - Puan rezervi, iade, yeniden stoklama, chargeback, reklam maliyeti.
  - Aylık sabit gider dağıtımı.
- **Çıktılar:** net ürün geliri, kargo geliri, değişken maliyet kalemleri, katkı (USD), katkı oranı, sabit gider sonrası tahmin, zarar / başabaş / hedef altı / hedefte durumu, %30 için gereken katkı ve **maksimum hediye bütçesi**.
- **Senaryolar:** tek, 2, 3 ürün ve set; $99.99 / $100.00 / $100.01; %5/%10/%15 ve $5/$10 indirim; ücretsiz ürün; ücretsiz kargo; kendi hediyemiz; 2 paket ve tek yerel paket; Pro var/yok; maliyet +%10/+%20; ayda 10/50/100/250 sipariş; Founders 100 üst sınırı; 3 örnek hediye seviyesi.
- **Plan örneği doğrulandı:** $100 − $65.70 = $34.30; ücret $3.20; kargo $10.15; katkı **$20.95**. Her ek maliyet kalemi katkıyı tam o kadar düşürüyor (test).

## 3. P0 — Founders 100 ve Member Club operasyonu (D03, D07, E09–E12)
- **Kart havuzu:** 100 sentetik kart (001–100), DEMO kodlar maskeli, QR yok.
  - 7 durum: hazır, rezerve, gönderim bekliyor, gönderildi, aktive, kayıp/iptal, incelemede.
  - Kurallar: doğrulanmış telefon (mock), müşteri ve sipariş başına 1 kart, 100 kapasitesi.
  - Serbest bırakma yalnız owner'da ve gerekçeyle. Rezerve numara başka müşteriye verilmez. Yanlış müşteri aktivasyonu kartı incelemeye alır.
  - Paralel rezervasyon testi: 30 eşzamanlı istek, numaralar tekrarsız.
- **Member Club görünümü:** sahte üyeler gerçek puan motorundan (club.py) geçiyor.
  - Gösterilenler: bekleyen, kullanılabilir, geri alınmış, harcanmış ve ömür boyu puan.
  - Senaryolar: iade, iptal, 3 kez gelen aynı webhook.
- **Drops:** seviye yalnız "program açık olsaydı" diye gösteriliyor. Program, kullanım ve hediye promosyonları kapalı.

## 4. P0 — Shopify ve Selfnamed entegrasyon paketi (B07, G04–G10)
Ayrıntı `ENTEGRASYON_PAKETI.md` dosyasında. Resmi kaynaklarla doğrulanan kritik noktalar:
- **Selfnamed'de test modu yok:** fulfillment'a giden her sipariş üretilir ve ücretlendirilir.
- **SKU asla değişmez.** Elle açılan Shopify ürünü Selfnamed'e bağlanamaz.
- Varyant gruplama ve bundle desteklenmiyor.
- Shopify `productSet` girdide olmayan varyant ve metafield'ları siler. Bu yüzden plan bunu kullanmıyor.

`shopify_plan.py` dry run aracı eksik, mükerrer, gruplanmış, uygulama dışı, canlı ve eşlenmemiş ürünleri yakalıyor. SKU, varyant ve fulfillment'a dokunmuyor, ve hiçbir şey göndermiyor.

Pakette ayrıca: ürün/koleksiyon eşleme CSV'si, metafield tanımları, adım adım staging planı, en az yetki kapsamları, geri dönüş adımları ve test matrisi var.

**Belirsiz kalanlar:** kart/hediyenin aynı pakete eklenmesi (F03), set içerikleri, Selfnamed ücretlendirme anı.

## 5. P1 — Medya, SEO/Google, sosyal
- **Medya:** 72 hedef kare (68 uygulanabilir, 4 N/A), hero 2, video 5, logo ve kart. Hepsi "bekliyor".
- **SEO:** 9 ürün ve 2 koleksiyon için başlık, açıklama ve URL taslağı.
- **Google kontrol listesi:** resmi kaynaklarla. Private mode, politika, GTIN/MPN, 500×500 görsel şartı ve doğrulama adımları var.
- **Analytics:** sahte debugger. İzin yoksa olay tutulmuyor; purchase ve refund tekrarı bir kez sayılıyor. Hiçbir şey gönderilmiyor.
- **Sosyal:** 14 günlük ön lansman planı (taslak). F06 kurallarına uyuyor; puan değeri, eşik ve tarih vaadi yok.

## 6. P1 — Lansman panosu
- Ana listenin 73 ID'si aynen korundu. Sayım: 13 tamam, 27 geliştirme/test, 9 karar/yanıt, 24 bekliyor; ana listeyle aynı.
- V8.7 kanıtı, blokaj ve sonraki adım ayrı sütunlarda. Durum sütunu değiştirilmedi.
- Filtreler: öncelik, durum, sorumlu, yerel/gerçek.
- A03: UCI formu kapalı. 18 Aralık'ta San Diego, San Francisco ve Akron'a e-posta gitti, yanıt bekleniyor. Hukuki inceleme bitmedi.
- **Pazar 20 Aralık:** tek sayfalık yazdırılabilir maliyet ve karar formu (boş alan = karar bekliyor).
- **Pazartesi 21 Aralık:** teknik kapılar. Test yayını gerçek yayın değil.

## 7. Testler (komut → ham sonuç dosyası)
| Komut | Sonuç | Dosya |
|---|---|---|
| `python3 -m unittest discover -p "test_*.py"` | **536/536 geçti** (V8.6: 473 + yeni 63) | `results87/unittest-v87-full.txt` |
| `python3 -m unittest test_v87 test_profit -v` | 63/63 | `results87/unittest-v87-new.txt` |
| `node tests_js/profit.test.js` | 2159/2159 kontrol (49 el hesabı vakası: 22 normal + 27 uç, 4 aylık, 2000 rastgele Python = JS) | `results87/node-tests.txt` |
| `node tests_js/analytics.test.js` | 12/12 | `results87/node-tests.txt` |
| `node tests_js/panel.test.js` | **79/79**: demo + gerçek yerel sunucu, 2 tarayıcıda iki admin çakışması, viewer 403, yetkisiz 401, CSRF/Origin, 423 aktivasyon, axe (20 ekran, ciddi/kritik 0), mobil 390 px taşma yok, konsol hatası yok | test çıktısı + ekran görüntüleri |
| `bandit -r .` (üretim kodu) | 0 bulgu | `results87/bandit-v87.txt` |
| V8.6 denetim probu yeniden | V8.6 ile birebir aynı | `results87/repro-v86-on-v87.json` |
| Migrasyon kuru testi | aynı toplamlar | `results87/migration-dryrun.json` |
| Lighthouse (panel, mobil, gzip) | 100 / 100 / 96 / SEO 50 (noindex bilerek) | `results87/lighthouse-panel-mobile.txt` |

- **Başarısız veya çalışmayan test yok.** Gerçek ortam gerektiren testler çalıştırılmadı (aşağıda).
- **Not:** panel testlerinde 2 beklentiyi kendi yazdığım yeni testte düzelttim. Bunlar test sırasından doğuyordu (CSV içe aktarma S0102 maliyetini değiştirdiği için Profit Lab sonucu $40.24 oldu). Eski testlere dokunulmadı.

## 8. Yerel ve gerçek uçtan uca ayrımı
- **Yerelde doğrulandı:** iş kuralları, yetki, çakışma, rollback, audit, hesaplar, kart havuzu, puan defteri, dry run, tarayıcı arayüzü.
- **Gerçek ortam gerekiyor (yapılmadı):**
  - Shopify staging teması ve dev store test siparişleri (Bogus Gateway).
  - Selfnamed eşleme ve numune siparişi.
  - Gerçek personel girişi.
  - Gerçek telefon doğrulaması ve SMS sağlayıcısı.
  - Gizli anahtarların hosting'de saklanması.
  - Compliance webhook kaydı.
  - Google hesapları.
  - Gerçek cihaz (iPhone) testi.

## 9. Güvenlik ve gizlilik kontrolü
- ZIP'te gerçek anahtar, gerçek aktivasyon kodu, müşteri verisi veya kişisel veri yok (taranarak doğrulandı).
- Örnek token'lar her çalıştırmada yeniden üretilir ve dosyaya yazılmaz.
- Testlerdeki sahte değerler açıkça sahte.
- Hiçbir ağ çağrısı, gönderim, harcama, aktivasyon veya yayın yapılmadı.
