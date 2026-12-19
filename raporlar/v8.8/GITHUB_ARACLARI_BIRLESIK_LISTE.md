# GitHub araçları — birleşik liste (V8.8)

**Tarih:** 19 Aralık 2026 · Lisans, yıldız ve son etkinlik bilgisi GitHub arama API'sinden (salt okuma) aynı gün alındı: [repo-meta.tsv](../../veri/v8.8/repo-meta.tsv). npm sürümleri registry.npmjs.org'dan.

**Bu belge kurulum değildir.** Hiçbir araç kurulmadı, etkinleştirilmedi, dış servise bağlanmadı. Ücretli araç, geniş erişim izni veya dış servise veri aktarımı gerektiren her aday için ayrı onay gerekir.

## 0. "Önceki araç listesi" hakkında

Proje dosyalarında, proje sohbetinde ve önceki thread'lerde **yazılı bir GitHub araç listesi bulamadım.** Bu yüzden V4–V8.7 boyunca **gerçekten kullanılan** araçları "önceki liste" olarak aldım ve yeni araştırmayla birleştirdim. Elinizde ayrı bir liste varsa (başka bir sohbette), gönderin; bu dosyada birleştiririm. Hiçbir eski aday silinmedi.

| Önceki araç (V4–V8.7'de kullanıldı) | Nerede | V8.8 kararı |
|---|---|---|
| Python `unittest` | Sunucu testleri (536) | **Devam.** Ek kurulum yok |
| Playwright (Microsoft) | Panel, Coming Soon, demo testleri | **Devam.** CI taslağına alındı |
| axe-core (Deque) | Erişilebilirlik testleri | **Devam.** CI taslağına alındı |
| Lighthouse (Google) | Performans/SEO/erişilebilirlik ölçümleri | **Devam.** Lighthouse CI'ye geçiş "sonra" sınıfında |
| Bandit (PyCQA) | Python güvenlik taraması | **Devam.** CI taslağında üretim + tools ayrı raporlanıyor |
| Shopify Theme Check | Tema denetimi (Ardora dosyalarında 0 hata) | **Devam.** `@shopify/theme-check-node` 4.2.0 |
| svgo | Logo SVG küçültme | **Devam** (gerektiğinde, CI'de değil) |
| Node test betikleri (`profit.test.js` vb.) | Profit Lab Python=JS eşitliği | **Devam.** CI taslağına alındı |

## 1. Değerlendirme tablosu

Sütunlar: ne işe yarar · Ardora'ya somut katkısı · lisans ve ticari kullanım · bakım (yıldız, son push) · kurulum zorluğu · güvenlik/izin riski · ücret · mevcut sistemle çakışma.

### Claude Code skills, hooks ve agent sistemleri

| Aday | Ne yapar | Ardora'ya katkı | Lisans | Bakım | Kurulum | Risk | Ücret | Çakışma | Sınıf |
|---|---|---|---|---|---|---|---|---|---|
| [anthropics/skills](https://github.com/anthropics/skills) | Resmî örnek skill'ler (belge, test, tasarım) | Rapor/belge üretimi; çoğu bu ortamda zaten yerleşik | Apache-2.0 (README); depo genelinde tek lisans dosyası yok | 209k★, 17.12.2026 | Kolay (plugin) | Düşük; skill'ler talimat + betik içerir, okunmadan kurulmamalı | Ücretsiz | Yerleşik skill'lerle büyük ölçüde aynı | **Sonra** |
| [obra/superpowers](https://github.com/obra/superpowers) | Skill çerçevesi ve geliştirme metodolojisi (TDD, plan, alt ajan) | Disiplinli test-önce çalışma | MIT | 341k★, 18.12.2026 | Orta | Orta: davranışı geniş ölçüde değiştirir, alt ajan başlatır | Ücretsiz | Mevcut çalışma düzeniyle çakışır; "gerekmedikçe agent sistemi kurma" kuralı | **Gereksiz/riskli** |
| [wshobson/agents](https://github.com/wshobson/agents) | Çok sayıda hazır ajan/komut | — | MIT | 44k★, 14.12.2026 | Orta | Orta-yüksek: çok sayıda üçüncü taraf talimatı | Ücretsiz | Aynı kural | **Gereksiz/riskli** |
| [hesreallyhim/awesome-claude-code](https://github.com/hesreallyhim/awesome-claude-code) | Kaynak listesi | Araç keşfi için başvuru | NOASSERTION (lisans net değil) | 60k★, 19.12.2026 | Yok (okuma) | Yok | Ücretsiz | Yok | **Sonra** (yalnız başvuru) |
| [anthropics/claude-code-action](https://github.com/anthropics/claude-code-action) | PR/issue'larda Claude'u GitHub Actions'ta çalıştırır | Otomatik PR incelemesi | MIT | 10k★, 18.12.2026 | Orta | **Yüksek:** API anahtarı (gizli), depoya yazma izni, kodun Anthropic API'sine gitmesi | **Ücretli** (API kullanımı) | Optik'in bağımsız denetimiyle çakışabilir | **Sonra** (onay gerekir) |

### Kod inceleme ve güvenlik

| Aday | Ne yapar | Ardora'ya katkı | Lisans | Bakım | Kurulum | Risk | Ücret | Çakışma | Sınıf |
|---|---|---|---|---|---|---|---|---|---|
| [gitleaks/gitleaks](https://github.com/gitleaks/gitleaks) | Gizli anahtar taraması (commit geçmişi dahil) | Herkese açık Read-me- deposuna anahtar sızmasını engeller | MIT | 32k★, 09.12.2026 | Kolay (tek ikili dosya) | Düşük; yerel çalışır | Ücretsiz | Yok (şu an elle tarama yapılıyor) | **Hemen** |
| [gitleaks/gitleaks-action](https://github.com/gitleaks/gitleaks-action) | Gitleaks'in Actions sürümü | Aynı, her push'ta | Özel lisans (NOASSERTION) | 698★, 07.12.2026 | Kolay | Düşük; kişisel hesapta lisans anahtarı gerekmez (README) | Kişisel hesapta ücretsiz | — | **Sonra** (CLI'yı doğrudan çalıştırmak yeterli) |
| [PyCQA/bandit](https://github.com/PyCQA/bandit) | Python güvenlik taraması | Zaten kullanılıyor | Apache-2.0 | 8k★, 13.12.2026 | Kolay | Düşük | Ücretsiz | Yok | **Hemen** (CI'de) |
| [github/codeql-action](https://github.com/github/codeql-action) | GitHub'ın anlamsal kod taraması | Python + JS'de veri akışı hataları | MIT (eylem); CodeQL herkese açık depolarda ücretsiz | 1.7k★, 18.12.2026 | Kolay | Düşük; `security-events: write` izni ister | Herkese açık depoda ücretsiz | Bandit ile kısmen örtüşür | **Hemen** (ikinci aşama) |
| [semgrep/semgrep](https://github.com/semgrep/semgrep) | Kural tabanlı statik analiz | Ek kurallar | LGPL-2.1 (motor); bazı kural setleri farklı lisanslı | 18k★, 18.12.2026 | Orta | Düşük-orta; bulut sürümü hesap ister | Motor ücretsiz | CodeQL ile örtüşür | **Sonra** |
| [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog) | Gizli anahtar bulma + doğrulama | Gitleaks'e alternatif | **AGPL-3.0** | 30k★, 19.12.2026 | Kolay | Orta: anahtarları doğrulamak için dış servislere istek atar | Ücretsiz | Gitleaks ile aynı iş | **Gereksiz** |
| [anthropics/claude-code-security-review](https://github.com/anthropics/claude-code-security-review) | Claude ile PR güvenlik incelemesi (Action) | — | MIT | 7k★, son push 11.02.2026 (10 ay önce) | Orta | Yüksek: API anahtarı, kod dış API'ye gider | Ücretli (API) | Bandit/CodeQL + Optik | **Gereksiz/riskli** |
| [ossf/scorecard-action](https://github.com/ossf/scorecard-action) | Deponun güvenlik pratiklerini puanlar | İzin/pinleme kontrolü | Apache-2.0 | 439★, 16.12.2026 | Kolay | Düşük | Ücretsiz | Yok | **Sonra** |
| [step-security/harden-runner](https://github.com/step-security/harden-runner) | Actions runner ağ trafiğini izler | CI tedarik zinciri koruması | Apache-2.0 | 1.3k★, 18.12.2026 | Kolay | Düşük-orta; verileri StepSecurity'ye gönderebilir | Temel ücretsiz | — | **Sonra** |

### Otomatik test ve Playwright

| Aday | Ne yapar | Ardora'ya katkı | Lisans | Bakım | Kurulum | Risk | Ücret | Çakışma | Sınıf |
|---|---|---|---|---|---|---|---|---|---|
| [microsoft/playwright](https://github.com/microsoft/playwright) | Tarayıcı testi | Zaten kullanılıyor (79 panel testi) | Apache-2.0 | 103k★, 19.12.2026 | Kolay | Düşük | Ücretsiz | Yok | **Hemen** (CI'de) |
| [microsoft/playwright-mcp](https://github.com/microsoft/playwright-mcp) | Claude'un tarayıcıyı MCP ile sürmesi | Elle görsel kontrol | Apache-2.0 | 41k★, 17.12.2026 | Orta | Orta: tarayıcı oturumlarına erişim | Ücretsiz | Bu ortamda tarayıcı araçları zaten var | **Sonra** |
| [HypothesisWorks/hypothesis](https://github.com/HypothesisWorks/hypothesis) | Özellik tabanlı (property-based) test | Profit Lab yuvarlama, eşik ve indirim kurallarında rastgele uç durum arar | MPL-2.0 (GitHub NOASSERTION gösteriyor) | 9k★, 17.12.2026 | Kolay (pip) | Düşük | Ücretsiz | Mevcut 2000 vakalık sweep'i tamamlar | **Hemen** |
| [dequelabs/axe-core](https://github.com/dequelabs/axe-core) | Erişilebilirlik motoru | Zaten kullanılıyor | MPL-2.0 | 8k★, 17.12.2026 | Kolay | Düşük | Ücretsiz | Yok | **Hemen** (CI'de) |
| [pa11y/pa11y](https://github.com/pa11y/pa11y) | Erişilebilirlik CLI | — | LGPL-3.0 | 4.6k★, 10.12.2026 | Kolay | Düşük | Ücretsiz | axe-core ile aynı iş | **Gereksiz** |

### Shopify geliştirme

| Aday | Ne yapar | Ardora'ya katkı | Lisans | Bakım | Kurulum | Risk | Ücret | Çakışma | Sınıf |
|---|---|---|---|---|---|---|---|---|---|
| [Shopify/cli](https://github.com/Shopify/cli) | Tema yükleme, önizleme, geliştirme sunucusu | Pazartesi staging için yayımlanmamış tema yükleme (`shopify theme push --unpublished`) | MIT | 789★, 19.12.2026 | Orta | **Yüksek:** mağazaya yazma erişimi; yalnız onaylı staging için | Ücretsiz | Yok | **Hemen** (yalnız Pazartesi onayıyla) |
| [Shopify/theme-tools](https://github.com/Shopify/theme-tools) (Theme Check) | Liquid/tema denetimi | Zaten kullanılıyor | MIT | 249★, 18.12.2026 | Kolay | Düşük | Ücretsiz | Yok | **Hemen** (CI'ye tema eklenince) |
| [Shopify/lighthouse-ci-action](https://github.com/Shopify/lighthouse-ci-action) | Mağazada Lighthouse | Staging teması performans ölçümü | MIT | 132★, son push 13.04.2026 | Orta | **Yüksek:** mağaza erişim tokeni gizli olarak gerekir | Ücretsiz | Lighthouse CI | **Sonra** |
| Shopify Dev MCP (`@shopify/dev-mcp`, npm 1.19.8, ISC) | Shopify dokümanı ve API şemasını Claude'a verir | GraphQL/Liquid doğruluğu | ISC | 17.12.2026 sürümü; kaynak deposu herkese açık bulunamadı | Kolay | Düşük; mağazaya erişmez | Ücretsiz | Yok | **Sonra** |

### UI/UX, erişilebilirlik ve performans

| Aday | Ne yapar | Ardora'ya katkı | Lisans | Bakım | Kurulum | Risk | Ücret | Çakışma | Sınıf |
|---|---|---|---|---|---|---|---|---|---|
| [GoogleChrome/lighthouse](https://github.com/GoogleChrome/lighthouse) | Performans/SEO/erişilebilirlik denetimi | Zaten kullanılıyor | Apache-2.0 | 31k★, 19.12.2026 | Kolay | Düşük | Ücretsiz | Yok | **Hemen** |
| [GoogleChrome/lighthouse-ci](https://github.com/GoogleChrome/lighthouse-ci) | Her commit'te Lighthouse + bütçe | Coming Soon ve panel için performans gerilemesini yakalar | Apache-2.0 | 7k★, 17.12.2026 | Orta | Düşük (geçici herkese açık depolama isteğe bağlı; kapalı tutulmalı) | Ücretsiz | Lighthouse | **Hemen** (ikinci aşama) |
| [svg/svgo](https://github.com/svg/svgo) | SVG küçültme | Zaten kullanıldı | MIT | 23k★, 06.12.2026 | Kolay | Düşük | Ücretsiz | Yok | **Sonra** (gerektiğinde) |
| [harlan-zw/unlighthouse](https://github.com/harlan-zw/unlighthouse) | Tüm siteyi Lighthouse ile tarar | Canlı sonrası tüm sayfa taraması | MIT | 5k★, 19.12.2026 | Kolay | Düşük | Ücretsiz | Lighthouse CI | **Sonra** (yayından sonra) |

### SEO ve analitik

| Aday | Ne yapar | Ardora'ya katkı | Lisans | Bakım | Kurulum | Risk | Ücret | Çakışma | Sınıf |
|---|---|---|---|---|---|---|---|---|---|
| Shopify Analytics + Google Search Console (GitHub aracı değil) | Satış, dönüşüm, arama görünürlüğü | 30/60/90 hedeflerinin ölçümü | — | — | Kolay | Düşük | Ücretsiz | Yok | **Hemen** (H02, yayından sonra) |
| [umami-software/umami](https://github.com/umami-software/umami) | Gizlilik odaklı web analitiği (kendi sunucunda) | Coming Soon ziyaret ölçümü | MIT | 41k★, 19.12.2026 | Orta-zor (sunucu + DB) | Orta: barındırma ve bakım | Kendi sunucunda ücretsiz, barındırma ücretli | Shopify Analytics ile örtüşür | **Sonra** |
| [plausible/analytics](https://github.com/plausible/analytics) | Gizlilik odaklı analitik | Aynı | **AGPL-3.0** | 30k★, 18.12.2026 | Zor (kendi sunucu) | Orta | Bulut sürümü ücretli | Umami ile aynı iş | **Gereksiz** |

### Dokümantasyon ve proje yönetimi

| Aday | Ne yapar | Ardora'ya katkı | Lisans | Bakım | Kurulum | Risk | Ücret | Çakışma | Sınıf |
|---|---|---|---|---|---|---|---|---|---|
| [DavidAnson/markdownlint-cli2](https://github.com/DavidAnson/markdownlint-cli2) | Markdown denetimi | Optik'in okuduğu raporlarda bozuk tablo/bağlantı yakalar | MIT | 1k★, 19.12.2026 | Kolay | Düşük | Ücretsiz | Yok | **Hemen** |
| [googleapis/release-please](https://github.com/googleapis/release-please) | Sürüm notu ve CHANGELOG otomasyonu | SURUMLER.md otomasyonu | Apache-2.0 | 8k★, 18.12.2026 | Orta | Orta: depoya yazma ve PR açma izni | Ücretsiz | Mevcut el ile sürüm tablosu; bu oturumda etiket/sürüm oluşturma 403 | **Sonra** |
| [pre-commit/pre-commit](https://github.com/pre-commit/pre-commit) | Commit öncesi kontroller | Gitleaks + markdownlint'i commit'ten önce çalıştırır | MIT | 16k★, 11.12.2026 | Kolay | Düşük; kancalar üçüncü taraf kodu indirir (sürüm sabitlenmeli) | Ücretsiz | Yok | **Sonra** |
| [renovatebot/renovate](https://github.com/renovatebot/renovate) | Bağımlılık güncelleme PR'ları | — | **AGPL-3.0** | 24k★, 19.12.2026 | Orta | Orta: depoya yazma | Ücretsiz | GitHub'ın yerleşik Dependabot'u yeterli | **Gereksiz** |

### Finans ve veri doğrulama

| Aday | Ne yapar | Ardora'ya katkı | Lisans | Bakım | Kurulum | Risk | Ücret | Çakışma | Sınıf |
|---|---|---|---|---|---|---|---|---|---|
| [frictionlessdata/frictionless-py](https://github.com/frictionlessdata/frictionless-py) | CSV şema doğrulama | Pazar maliyet formu, ana liste ve rakip fiyat CSV'lerinde boş/yanlış hücre yakalar | MIT | 864★, 24.11.2026 | Kolay | Düşük | Ücretsiz | Yok | **Hemen** |
| [unionai-oss/pandera](https://github.com/unionai-oss/pandera) | DataFrame doğrulama | Aynı iş, pandas gerektirir | MIT | 4.6k★, 19.12.2026 | Orta | Düşük | Ücretsiz | Frictionless ile örtüşür | **Sonra** |
| Hypothesis | (yukarıda) | Profit Lab | | | | | | | **Hemen** |

## 2. En faydalı 10 araç (öncelik sırası)

| # | Araç | Neden şimdi | Kurulum yeri | Onay gerekir mi |
|---|---|---|---|---|
| 1 | GitHub Actions + `ci-taslak/run-tests.sh` (Playwright, axe-core, Bandit, unittest, Node) | Her sürümde testler Optik'in göreceği yerde otomatik koşar. Hazır, etkin değil | Read-me- deposu | **Evet**: etkinleştirmek için |
| 2 | Gitleaks (CLI) | Depo herkese açık; gizli anahtar sızıntısı en pahalı hata | CI adımı + elle | Evet (CI'ye eklemek) |
| 3 | Hypothesis | Profit Lab para hesabında uç durumları otomatik bulur | Yalnız test bağımlılığı | Evet (yeni paket) |
| 4 | Frictionless | Pazar maliyet formunda boş/yanlış hücre fiyat hatasına dönüşür | Yerel betik | Evet (yeni paket) |
| 5 | Shopify CLI | Pazartesi yayımlanmamış staging teması için gerekli tek araç | Arda'nın bilgisayarı | **Evet**: mağaza erişimi |
| 6 | Shopify Theme Check | Tema CI'ye eklenince her değişiklikte Liquid denetimi | CI | Evet |
| 7 | CodeQL | Herkese açık depoda ücretsiz anlamsal güvenlik taraması | CI | Evet |
| 8 | Lighthouse CI | Coming Soon / panel performans gerilemesini yakalar | CI | Evet |
| 9 | markdownlint-cli2 | Raporların Optik için okunabilirliği | CI | Evet |
| 10 | Shopify Dev MCP | Shopify API/Liquid sorularında resmî dokümanla doğrulama | Claude Code yapılandırması | Evet |

## 3. Üç sınıf

**1. Hemen önerilenler:** GitHub Actions CI taslağı (Playwright, axe-core, Bandit, unittest, Node testleri) · Gitleaks · Hypothesis · Frictionless · Shopify CLI (yalnız staging onayıyla) · Theme Check · CodeQL · Lighthouse/Lighthouse CI · markdownlint-cli2 · Shopify Analytics + Search Console.

**2. Daha sonra değerlendirilecekler:** anthropics/skills · awesome-claude-code (başvuru) · claude-code-action (ücretli, API anahtarı) · gitleaks-action · Semgrep · OpenSSF Scorecard · Harden-Runner · Playwright MCP · Shopify Lighthouse CI Action · Shopify Dev MCP · svgo · Unlighthouse · Umami · release-please · pre-commit · Pandera.

**3. Gereksiz veya riskli olanlar:** obra/superpowers ve wshobson/agents (yeni agent sistemi; "gerekmedikçe kurma" kuralı) · claude-code-security-review (10 aydır güncellenmiyor, kod dış API'ye gider, ücretli) · TruffleHog (AGPL, Gitleaks ile aynı iş, dış doğrulama istekleri) · Pa11y (axe-core ile aynı iş) · Plausible (AGPL, barındırma) · Renovate (AGPL, Dependabot yeterli).

## 4. Kurulum öncesi güvenlik ve uyumluluk kontrol listesi (her araç için)

1. Lisans ticari kullanıma izin veriyor mu? (AGPL araçlar ağ üzerinden hizmet verilirse kaynak paylaşımı ister; kaçınılıyor.)
2. Son 90 günde commit var mı, arşivlenmiş mi?
3. Hangi izinleri istiyor (depoya yazma, mağaza tokeni, `security-events`)? En az izin.
4. Dış servise veri gidiyor mu (kod, müşteri verisi, telemetri)?
5. GitHub Actions'ta eylem **commit SHA ile sabitlendi mi** (etiketle değil)?
6. Ücretli katman veya kullanım bazlı ücret var mı?
7. Mevcut bir araçla aynı işi mi yapıyor?
8. Geri alma: kaldırınca iz bırakıyor mu?
