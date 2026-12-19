# V9.0 öncesi durum raporu (V8.9 sonu)

19.12.2026 · Yeni özellik eklenmedi. Bu belge Optik'in teknik denetimi ve V9.0 Production Readiness planı için hazırlandı. Canlı mağazada hiçbir değişiklik yapılmadı. Optik denetimi tamamlanıp Arda onay vermeden de yapılmayacak.

## 1. Depo ve son commit

- Depo (herkese açık): https://github.com/ardacelikwork-boop/Read-me-
- Dal: `main`. Son commit `d43df79` (19.12.2026 20:37 UTC, "V8.9: SURUMLER and README links"). Kod commit'i `2299c79`.
- V8.9 değişiklikleri: https://github.com/ardacelikwork-boop/Read-me-/compare/3374bea...2299c79
- Sunucu kodu: `kaynak/founders-server/`. Her dosyanın ham bağlantısı: [DOSYA-LISTESI.md](../../DOSYA-LISTESI.md)
- Not: `founders-server` dalı yalnız V8.4–V8.7 geçmişini içerir. V8.8 ve V8.9 yalnızca `main` dalında.

## 2. Backend mimarisi (bugünkü hali)

| Katman | Ne | Durum |
|---|---|---|
| Dil / bağımlılık | Python 3.11+ standart kütüphane, harici paket yok | Geliştirme |
| Owner Panel sunucusu | `admin_server.py` (stdlib HTTP). Yalnız 127.0.0.1/::1'e bağlanır. Bearer token zorunlu; yazma istekleri JSON + `X-Ardora-Ops` başlığı ister. Origin kontrolü, CSP, noindex başlıkları var. | Yalnız yerel |
| Panel arayüzü | `web/panel_src.html` → `build_panel.py` → tek HTML dosyası. İki modu var: **sunucu modu** (API'ye bağlanır) ve **demo modu** (veri tarayıcının localStorage'ında). | Çalışıyor |
| İş kuralları | `opsadmin.py` (katalog, fiyat versiyonları, kurallar, kart havuzu, denetim kaydı, CSV içe aktarma), `localinv.py` (local stok), `profit.py` (kâr, tam sent) | Test edildi |
| Üye / Founders tarafı | `founders.py`, `club.py`, `drops.py`, `rewards.py`, `milestones.py`, `inventory.py`, `support.py`, `privacy.py`, `events.py` | Yerel simülasyon |
| Dış sistem köprüsü | `outbox.py` (kuyruk, yeniden deneme, dead letter), `inbox.py` (HMAC webhook kuyruğu), `security.py` (app proxy imzası, rate limit), `adapters.py` (**sahte** adaptörler), `shopify_plan.py` (yalnız dry run) | Gerçek bağlantı yok |

## 3. Veritabanı mimarisi

- **SQLite.** Şema `migrations.py` ile versiyonlanır ve checksum'la kontrol edilir. WAL modu, busy_timeout 60 sn.
- **Owner Panel dosyası (mağaza başına bir dosya):** `ops_staff`, `ops_products`, `ops_history`, `ops_rules`, `ops_rule_usage`, `ops_imports`, `ops_cards`, `ops_audit` (ekleme dışı işlemler tetikleyiciyle engelli) + V8.9 `li_items`, `li_movements` (ekleme dışı işlemler engelli), `li_sales`.
- **Üye tarafı:** `founders.py` ve diğer modüllerin kendi tabloları vardır (toplam 32 `CREATE TABLE`). Bunlar ayrı bir veritabanı dosyasındadır, Owner Panel dosyasıyla birleşik değildir.
- Para tam sent (integer) olarak tutulur. Kişisel veri en az düzeyde: telefon pepper'lı hash, denetim kaydında maskeleme.
- **Kalıcılık bugün:** sunucu modunda veri yerel diskteki SQLite dosyasındadır. Demo modunda veri yalnız o tarayıcıdadır. Paylaşılan sunucu, otomatik yedek ve cihazlar arası senkron yoktur.

## 4. Tamamlanan testler (V8.9, 19.12.2026)

| Test | Sonuç |
|---|---|
| Python unittest (tümü) | 563 / 563 |
| Local Inventory Python = JS eşitliği | 302 senaryo, 18.924 işlem, 18.926 kontrol, 0 hata |
| Panel Playwright + axe (demo ve sunucu modu) | 117 / 117, axe ihlali 0 |
| profit.js vektörleri / analytics mock | 2159 / 12, 0 hata |
| Bandit (üretim modülleri) | 0 / 0 / 0 |
| Bandit (tüm klasör, testler dahil) | Düşük 12, Orta 2 (eski testlerde), Yüksek 0 |
| Lighthouse panel (V8.7'de) | 100 / 100 / 96. V8.9'da tekrar koşulmadı. |

Ham çıktılar: [test-sonuclari/v8.9/OZET.md](../../test-sonuclari/v8.9/OZET.md)

## 5. Bilinen eksikler (V9.0 önceliklerine göre)

### Güvenlik
1. Staff token'larının **süresi dolmuyor**. Token iptal ve yenileme yok, staff silme yok.
2. Owner Panel girişinde **deneme sınırı (rate limit) yok**. Rate limit yalnız üye tarafında (`security.py`) var.
3. HTTPS yok: sunucu yalnız localhost'ta çalışıyor. Yayına alırken TLS, reverse proxy, oturum ve CSRF modeli tasarlanmalı.
4. 2FA / owner için ikinci doğrulama yok. `owner_console.py`'deki iki adımlı onay simülasyonu panele bağlı değil.
5. 30 adet `# nosec` işareti tek tek gözden geçirilmeli (28'i B608 SQL uyarısı; V8.8 I08).
6. Gizli bilgiler yalnız ortam değişkeninden okunuyor, ama gerçek bir gizli bilgi kasası (secret manager) seçilmedi.

### Veri kalıcılığı
7. Barındırılan bir veritabanı yok. SQLite tek makinede; çok kullanıcılı yayın için Postgres veya yönetilen SQLite (ör. LiteFS) kararı gerekli.
8. Owner Panel verisi için otomatik yedek ve geri yükleme yok. Elle snapshot dışa aktarma var; `club.py` yedeği yalnız üye tarafı için.
9. Owner Panel ve üye tarafı ayrı veritabanlarında. Ortak kimlik ve şema planı yok.
10. Panelin demo modundaki veri kalıcı değil (localStorage).

### Shopify test entegrasyonu
11. Hiçbir modül gerçek Shopify'a bağlı değil; adaptörler sahte. Dev store, custom app, OAuth/token ve webhook kaydı yapılmadı.
12. `shopify_plan.py` yalnız dry run. productSet, listede olmayan kayıtları siler; bu kural testte korunmalı.
13. **Selfnamed'in test modu yok, gönderilen her sipariş ücretlendirilir.** Uçtan uca testler Selfnamed'e bağlı olmayan bir dev store'da yapılmalı. Yerel stok ürünleri (`L-`) için Shopify lokasyonu açılmadı (L09).
14. Shopify API sürümü: son kontrol 2026-10 stable / 2027-01 RC. V9.0 başında yeniden doğrulanmalı.

### Cihazlar arası senkron
15. Demo modu cihazlar arası senkron yapmıyor. Sunucu modu tek makinede. Senkron, ancak barındırılan sunucu (madde 7) ile gelir. İyimser kilit (`expected_version`) ve çakışma mesajı zaten var.
16. Çevrimdışı kullanım ve mobil uygulama yok. Panel mobil tarayıcıda çalışıyor.

### Uçtan uca satış testleri
17. Gerçek ödeme, vergi ve kargo akışı test edilmedi. `checkout_sim.py` yalnız simülasyon.
18. Ücret oranları (kart %2.6+10¢, link %2.9+30¢) ve ambalaj $1.50 taslak. Ürün maliyetleri site fiyatı, fatura değil.
19. CI taslağı (`ci-taslak/`) etkin değil (V8.8 I01, onay bekliyor).

### Diğer
20. Tema: V5 dev teması ve Coming Soon sayfası yüklenmedi; görsel onay bekliyor (C09).
21. Bekleyen sahip kararları: LI-1..LI-5 (local stok), L01–L12 (local satış), I02/I03/I05 (konumlandırma, bütçe, Founders %10), D04/E06/E08 (fatura maliyetleri).

## 6. V9.0 için önerilen sıra (taslak, onay gerekir)

1. **Güvenlik:** token süresi ve iptali, giriş rate limit, nosec temizliği.
2. **Kalıcılık:** barındırma ve veritabanı kararı, otomatik yedek ve geri yükleme testi.
3. **Shopify:** dev store'da custom app, salt okunur bağlantı, webhook'lar inbox'a.
4. **Senkron:** iki cihazdan aynı sunucuya erişim, çakışma testi.
5. **Uçtan uca:** dev store'da satış → webhook → panel → rapor (Selfnamed bağlı değilken).

Her adım ayrı onayla ilerler. Canlı mağazaya dokunulmaz.
