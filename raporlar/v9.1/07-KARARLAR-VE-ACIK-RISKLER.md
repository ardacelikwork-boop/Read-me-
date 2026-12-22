# Kararlar ve açık riskler

## K1-K8 yeniden değerlendirme

| # | Durum | Not |
|---|---|---|
| K1 İade maliyeti | Bekliyor | Öneri aynı: birim, satıldığı maliyetle döner. Muhasebeci doğrulamalı |
| K2 Veri kaybı / dönüş süresi | Bekliyor | Önerim güncellendi: 24 saat yerine **6 saat**, 4 saatte dönüş. Ek maliyeti yok |
| K3 Barındırma | **Beklemede: Arda 22.12.2026'da satın almayı şimdilik durdurdu** | Hesap açılmadı. Önerim değişmedi: DigitalOcean 2 GiB + dış yedek, ayda 23-28 dolar ([rapor](01-ALTYAPI-VE-MALIYET.md)) |
| K4 GitHub Actions | Bekliyor | Betik güncel, gizli anahtar kullanmaz |
| K5 Test mağazası | Beklemede | K3'e bağlı |
| K6 Süreler (48 saat, 30 dk/12 saat, 90 gün) | Bekliyor, taslak çalışıyor | |
| K7 Yerel satışta aynı haklar | **Onaylandı, yapıldı** | |
| K8 Parti ve geri çağırma | **Altyapı yapıldı** | Kalan karar: parti girişi zorunlu mu. Önerim evet |

## Yeni kararlar

| # | Karar | Önerim |
|---|---|---|
| K9 | Puan nasıl harcanır | Ayrı tasarım; o zamana kadar kapalı |
| K10 | 75 dolar indirimden önce mi sonra mı, hangi eyaletler | İndirimden sonra, kıta ABD'si |
| K11 | Monthly Drops hediye ve bütçesi | Bütçe onaylanana kadar kapalı |
| K12 | Founders'ın kalıcı faydası | Karar sizin |
| K13 | Yerel satışı hesaba ekleme süresi | 30 gün |
| K14 | Operator için ikinci adım zorunlu, son kullanma uyarısı 60 gün | Kabul |
| K15 | Smile.io temada açık, kendi puan sistemimizle çakışıyor | Kapat |
| K16 | Judge.me ve Inbox kalsın mı | Test mağazasında hız ölçülünce karar |
| K17 | 36 SEO başlık ve açıklama taslağı | Gözden geçirip onayla |
| K18 | Yerel teslimat modeli (Google Business Profile buna bağlı) | [Yerel görünürlük raporu](seo-performans/03-ORANGE-COUNTY-YEREL-GORUNURLUK.md) |

## Açık riskler

| Risk | Önem | Kapanma koşulu |
|---|---|---|
| Gerçek Shopify, ödeme ve webhook denenmedi | P0 | K3 + K5 |
| `L-` ürünün Selfnamed'e gitmediği kanıtlanmadı | P0 | Selfnamed yazılı cevabı ve kontrollü test |
| Barındırma, TLS, dış yedek, alarm yok | P0 | K3 |
| Üretim Shopify istemcisi yazılmadı | P0 | Test mağazası aşaması |
| Yedekten sonraki yerel satış felakette kaybolur (en fazla 6 saat) | P1 | Fiş tutmak; sonra sürekli yedek |
| Üye ve fiş kodu ekranı temada yok | P1 | Tema işi |
| Yanlış üyeye bağlanan satışı ayırma yok | P1 | İade edip yeniden girmek; sonra owner düzeltmesi |
| Gerçek fatura, komisyon ve ambalaj maliyeti yok | P1 | Faturalar |
| Hız yalnız yerel ortamda ölçüldü, ana sayfa 90 sınırında | P1 | Test mağazasında ölçüm |
| 75 dolar çizgisi sepette görünüyor, Shopify kargo ayarı yok | P1 | Yayından önce kargo ayarı |
| Google Shopping için GTIN eksik | P1 | Selfnamed'den bilgi |
| CI etkin değil | P1 | K4 |
| Sunucu yük ve sızma testi yapılmadı | P1 | Barındırma sonrası |
| Ekran okuyucuyla elle panel testi yapılmadı | P2 | Elle test |
| Veritabanları birkaç saniye arayla yedeklenir | P2 | `--after-restore` kapatıyor, test edildi |

## Lansman kapısı
**Karar: canlı yayın yok.** Optik denetimi ve Arda'nın açık onayı gerekir.
