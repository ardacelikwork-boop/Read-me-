# V8.8 denetim ve test raporu

**Tarih:** 19 Aralık 2026 · **Kapsam:** V8.8 araştırma, denetim ve finans hazırlık sprinti · **Önceki sürüm:** V8.7 (paket commit'i `64d2fd3`, sunucu `dafe7bc`)

## 1. Bu sürümde ne değişti?

| Alan | V8.7 → V8.8 | Kanıt |
|---|---|---|
| Sunucu ve panel kaynak kodu (`kaynak/founders-server/`) | **Değişmedi.** Tek satır kod değişikliği yok | Paket compare bağlantısında `kaynak/` altında fark yok (SURUMLER.md) |
| Tema, Coming Soon, Member Club | Değişmedi (V8.6'daki hâli) | — |
| Yeni: CI taslağı | `ci-taslak/ardora-tests.yml` (etkin değil) + `ci-taslak/run-tests.sh` + README | Bölüm 3 |
| Yeni: raporlar | `raporlar/v8.8/` altında 8 belge | Bölüm 6 |
| Yeni: veri | `veri/v8.8/` (finans CSV/JSON + hesap betiği, rakip fiyatları, ana liste, araç metaverisi) | Bölüm 6 |
| Yeni: test çıktıları | `test-sonuclari/v8.8/` (ham çıktılar + OZET.md + ozet.json) | Bölüm 2 |

Kod değişmediği için V8.8 testleri, **V8.7 kodunun bu ortamda yeniden ve bağımsız çalıştırılmasıdır.** Amaç: sonuçların tekrarlanabildiğini ve CI betiğinin doğru raporladığını göstermek.

## 2. Test sonuçları (19.12.2026, bu oturumda yeniden koşuldu)

| Test | V8.7 raporu | V8.8 yeniden koşu | Ham çıktı |
|---|---|---|---|
| Python unittest (tümü) | 536/536 | **536/536 geçti** (≈20 sn) | [unittest.txt](../../test-sonuclari/v8.8/unittest.txt) |
| profit.js vektörleri (el hesabı + 2000 Python=JS) | 2159 geçti | **2159 geçti, 0 hata** | [node-profit.txt](../../test-sonuclari/v8.8/node-profit.txt) |
| analytics mock | 12 | **12 geçti, 0 hata** | [node-analytics.txt](../../test-sonuclari/v8.8/node-analytics.txt) |
| Panel (Playwright + axe-core) | 79/79 (ham çıktı pakette yoktu) | **79/79**, ham çıktı bu kez eklendi | [panel-playwright-axe.txt](../../test-sonuclari/v8.8/panel-playwright-axe.txt) |
| Bandit, üretim modülleri | 0 sorun | **0/0/0** (Düşük/Orta/Yüksek), 9065 satır | [bandit-prod.txt](../../test-sonuclari/v8.8/bandit-prod.txt) |
| Bandit, `tools/` geliştirici betikleri | taranmamıştı | **5 Düşük, 0 Orta, 0 Yüksek** | [bandit-tools.txt](../../test-sonuclari/v8.8/bandit-tools.txt) |
| CI betiği kasıtlı hata kontrolü | — | Bir test bozulduğunda **"BAŞARISIZ" raporladı** (çıkış kodu 1) | Bölüm 3 |

Özet: [OZET.md](../../test-sonuclari/v8.8/OZET.md) · makine okunur: [ozet.json](../../test-sonuclari/v8.8/ozet.json)

**Araç sürümleri:** Python 3.13.18 · Node 22.23.5 · Playwright 1.63.0 · axe-core 4.14.1 · Bandit 1.9.4. Playwright ortamda hazırdı; axe-core ve Bandit yalnız bu geçici sanal makinede `/tmp` altına test için kuruldu (V8.5–V8.7'de de aynı şekilde kullanılmıştı). Projeye veya depoya bağımlılık eklenmedi.

**Çalıştırılmayanlar (gizlenmeden):** Lighthouse (kod değişmedi; V8.7 sonucu 100/100/96 geçerli), Theme Check (tema değişmedi), V8.6 repro betiği (kod değişmedi). Bunlar CI etkinleşince ikinci aşamada eklenecek.

## 3. GitHub Actions otomatik test altyapısı

**Araştırma sonucu:** Herkese açık depolarda standart GitHub barındırmalı runner'lar ücretsiz ("Standard GitHub-hosted runners in public repositories" ücretsiz kullanım listesinde, [docs.github.com](https://docs.github.com/en/billing/concepts/product-billing/github-actions), 19.12.2026). Read-me- deposu herkese açık olduğu için **ücret çıkmaz.** Özel depoya geçilirse aylık $12'lik ücretsiz kota uygulanır.

**Hazırlanan (etkin değil):**
- [`ci-taslak/ardora-tests.yml`](../../ci-taslak/ardora-tests.yml): push (yalnız `kaynak/` ve `ci-taslak/` değişince), pull request ve elle tetikleme.
- [`ci-taslak/run-tests.sh`](../../ci-taslak/run-tests.sh): yerelde ve CI'de aynı betik. Bütün testleri, biri başarısız olsa bile sonuna kadar çalıştırır; her testin çıkış kodunu ve ham çıktısını saklar; herhangi biri başarısızsa iş başarısız olur.
- Nasıl etkinleştirilir: [ci-taslak/README.md](../../ci-taslak/README.md).

**Güvenlik tasarımı:**
- `permissions: contents: read`: depoya yazamaz, yorum yapamaz.
- Gizli anahtar kullanmaz; `actions/checkout` `persist-credentials: false`.
- Üçüncü taraf eylemler **commit SHA ile sabitlendi** (checkout v7.0.1 `3d3c42e`, setup-python v7.1.0 `6d4fd22`, setup-node v7.2.0 `8fccf15`, upload-artifact v7.0.2 `cf430e0`). SHA'lar `git ls-remote` ile doğrulandı.
- Test araçları sabit sürümle kurulur (bandit 1.9.4, playwright 1.63.0, axe-core 4.14.1).
- Sonuç özeti iş sayfasına yazılır, ham çıktılar 30 gün saklanan artefakt olarak yüklenir. Başarısız testte de yüklenir (`if: always()`).
- Dış servise veri göndermez.

**Neden etkinleştirilmedi:** Talimat "onayım olmadan hiçbir şeyi yayınlama veya etkinleştirme" diyor. Ayrıca `.github/workflows/` altına dosya göndermek, bu oturumun GitHub erişiminde ayrıca `workflow` yetkisi gerektirebilir; denenmedi.

## 4. Açık riskler ve denetim notları

| # | Bulgu | Önem | Durum / öneri |
|---|---|---|---|
| R1 | V8.7 test özeti Bandit kapsamında `tools/` klasörünün hariç tutulduğunu yazmıyordu (kurulum belgesinde yazıyordu). `tools/` taranınca 5 Düşük bulgu çıktı: `assert` kullanımı (2), `subprocess` (2, migration_dryrun.py), `random` (1, profit_sweep.py test üreticisi) | Düşük | Üretim kodu değil. V8.8 raporunda iki kapsam ayrı gösteriliyor |
| R2 | Üretim modüllerinde **30 `# nosec`** bastırması var (28× B608 SQL metin birleştirme, 1× B101, 1× B110). Örnekleme kontrolünde (club.py:798, milestones.py:182, founders.py:401, privacy.py:140, shopify_sync.py:131) tablo/sütun adları sabit listelerden veya `sqlite_master`'dan geliyor, değerler `?` parametresiyle bağlanıyor | Orta (doğrulama) | **Optik'in bağımsız incelemesi önerilir** (I08). Satır listesi: [nosec-listesi.md](../../test-sonuclari/v8.8/nosec-listesi.md) |
| R3 | `privacy.py:_wipe` `shop/redact` sonrası tüm tabloları boşaltır (schema_migrations hariç). Tasarım gereği; `legal_hold` bayrağıyla korunuyor | Bilgi | Yanlış tetiklenmeye karşı V8.6 testleri var; canlıda yedekleme önce |
| R4 | Testler yerel; gerçek Shopify, App Proxy imzası, webhook teslimi ve Selfnamed fulfillment gerçek ortamda test edilmedi | Yüksek (lansman) | Staging kontrol listesi bölüm F |
| R5 | Finans hesapları taslak maliyetlerle; ambalaj, kart, hediye maliyeti eksik | Yüksek | Pazar faturaları |
| R6 | Herkese açık depo: her push öncesi gizli anahtar taraması elle yapılıyor | Orta | Gitleaks'i CI'ye eklemek (araç listesi #2) |
| R7 | Rakip araştırması sırasında bir rakip sitesinin sayfa metninde otomatik araçlara yönelik talimat benzeri bir meta etiket görüldü; dikkate alınmadı | Bilgi | Web içeriği veri olarak işlendi |

**Başarısız test:** Yok. Gizlenen veya atlanan test yok; çalıştırılmayanlar bölüm 2'de yazılı.

## 5. Optik için doğrudan bağlantılar

Bağlantıların tam listesi [DOSYA-LISTESI.md](../../DOSYA-LISTESI.md) dosyasındadır. V8.8 paket commit'i ve V8.7 → V8.8 farkı: [SURUMLER.md](../../SURUMLER.md).

## 6. V8.8 belgeleri

| Belge | Dosya |
|---|---|
| V8.8 denetim ve test raporu | bu dosya |
| Rakip analiz raporu | [RAKIP_ANALIZI.md](RAKIP_ANALIZI.md) |
| Rakip fiyat karşılaştırması | [RAKIP_FIYAT_KARSILASTIRMASI.md](RAKIP_FIYAT_KARSILASTIRMASI.md) |
| 30/60/90 gün hedef tablosu | [HEDEFLER_30_60_90.md](HEDEFLER_30_60_90.md) |
| GitHub araçları birleşik listesi | [GITHUB_ARACLARI_BIRLESIK_LISTE.md](GITHUB_ARACLARI_BIRLESIK_LISTE.md) |
| Pazar finans toplantısı hazırlık dosyası | [PAZAR_FINANS_TOPLANTISI.md](PAZAR_FINANS_TOPLANTISI.md) |
| Pazartesi staging kontrol listesi | [PAZARTESI_STAGING_KONTROL_LISTESI.md](PAZARTESI_STAGING_KONTROL_LISTESI.md) |
| Güncellenmiş ana görev listesi | [ANA_GOREV_LISTESI_V8_8.md](ANA_GOREV_LISTESI_V8_8.md) |

## 7. Kesin sınırlar (bu sprintte uyuldu)

Canlı Shopify'a dokunulmadı · Selfnamed'e sipariş gönderilmedi · para harcanmadı · gerçek müşteri verisi kullanılmadı · gizli anahtar yayımlanmadı · yeni uygulama veya GitHub aracı kurulmadı, etkinleştirilmedi.
