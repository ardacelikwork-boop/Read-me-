# Ardora — İlk 30 / 60 / 90 gün hedef tablosu (V8.8)

**Hazırlanma:** 19 Aralık 2026 · **Durum:** Mağaza henüz açılmadı. Aşağıdaki her sayı **başlangıç hedefidir**; gerçekleşmiş sonuç yoktur. "Gerçekleşen" sütunları boştur ve lansmandan sonra Shopify Analytics'ten doldurulacaktır.

**Gün 0 = mağazanın gerçek müşteriye açıldığı gün** (yayın tarihi henüz belli değil; H06 onayı bekleniyor).

Hesap dosyaları: [hedef-senaryo-hunisi.csv](../../veri/v8.8/finans/hedef-senaryo-hunisi.csv) · [siparis-basina-katki.csv](../../veri/v8.8/finans/siparis-basina-katki.csv) · hesap betiği [finance_v88.py](../../veri/v8.8/finans/finance_v88.py) (V8.7 Profit Lab motoru `profit.py` değiştirilmeden kullanıldı).

## 1. Senaryolar ve varsayımlar

Rakip satış hacimleri kullanılmadı (doğrulanabilir veri yok). Hedefler yalnızca Ardora'nın kendi bütçesi, taslak maliyetleri ve açıkça yazılmış varsayımlarla hesaplandı.

| Varsayım | Muhafazakâr | Temel | İddialı | Türü |
|---|---|---|---|---|
| Bağlı lansman bütçesi | Ekonomik | Dengeli | Güçlü | KARAR |
| Reklam (90 gün) | $450 | $1,350 | $3,600 | KARAR |
| Tıklama başı maliyet (CPC) | $1.50 | $1.20 | $1.10 | VARSAYIM |
| Site dönüşüm oranı | %0.8 | %1.3 | %1.6 | VARSAYIM |
| Aylık organik/e-posta oturumu | 300 | 800 | 1,200 | VARSAYIM |
| Ortalama sepet | İki ürün $66 | İki ürün $66 | Üçlü ritüel $102 | VARSAYIM (taslak fiyat) |
| Tekrar sipariş payı (ilk siparişlere ek) | %5 | %10 | %12 | VARSAYIM |

**Dönüşüm oranı neden düşük seçildi:** Shopify'ın Ağustos 2026 yazısı, güzellik ve kişisel bakım için Dynamic Yield'in **%5.32** ortalamasını, genel e-ticaret için **%1.4 (Statista, 2026 Ç1)** ile **%2.66 (Dynamic Yield)** aralığını veriyor ([kaynak](https://www.shopify.com/blog/ecommerce-conversion-rate)). Bu rakamlar yerleşik markaları kapsıyor. Hiç yorumu ve bilinirliği olmayan yeni bir mağaza için %0.8–1.6 aralığı bilerek temkinli seçildi.

## 2. Hedef tablosu

| Metrik | Gün | Muhafazakâr | Temel | İddialı | Ölçüm yöntemi | Gerçekleşen |
|---|---|---|---|---|---|---|
| **İlk 10 gerçek müşteri** (aile/arkadaş ve test hariç) | — | 90. gün | 30. gün içinde | 15. gün içinde | Shopify Müşteriler, test etiketli siparişler hariç | |
| Toplam sipariş (kümülatif) | 30 | 3 | 16 | 41 | Shopify Analytics > Siparişler | |
| | 60 | 6 | 33 | 82 | | |
| | 90 | 10 | 50 | 123 | | |
| **İlk 100 sipariş** | — | 90 günde ulaşılmaz | 90 günde ulaşılmaz (~180. gün) | ~75. gün | Kümülatif sipariş sayısı | |
| Ortalama sipariş tutarı (AOV) | 30/60/90 | ≥ $60 | ≥ $66 | ≥ $90 | Shopify: net satış / sipariş | |
| Sipariş başına katkı kârı (reklam hariç) | 30/60/90 | ≥ $20 | ≥ $22 | ≥ $35 | Profit Lab'e gerçek fatura maliyetleri girildikten sonra | |
| Harmanlanmış CAC (reklam / sipariş) | 90 | ≤ $45 | ≤ $27 | ≤ $30 | Meta/Google reklam harcaması ÷ Shopify siparişi | |
| **CAC tavanı (ilk siparişte başabaş)** | — | $22.14 | $22.14 | $40.49 | = sipariş başına katkı (taslak) | |
| Site dönüşüm oranı | 30/60/90 | ≥ %0.8 | ≥ %1.3 | ≥ %1.6 | Shopify Analytics > Dönüşüm oranı | |
| E-posta bekleme listesi (lansman günü) | 0 | 100 | 300 | 750 | Coming Soon formu / Shopify Müşteriler (e-posta izni verenler) | |
| E-posta listesi (90. gün) | 90 | 250 | 700 | 1,800 | Aynı | |
| Bekleme listesinden ilk 30 günde siparişe dönüşüm | 30 | %2 | %4 | %6 | Listeden gelenlere özel UTM veya etiket | |
| Sosyal içerik sayısı (haftalık) | 30/60/90 | 3 gönderi + 2 kısa video | 5 gönderi + 4 kısa video | 7 gönderi + 7 kısa video | Instagram/TikTok yayın takvimi (V8.7 14 günlük plan devamı) | |
| Etkileşim oranı (beğeni+yorum+kayıt ÷ erişim) | 90 | ≥ %2 | ≥ %3 | ≥ %4 | Instagram Insights, TikTok Analytics | |
| Creator seeding (ürün gönderilen içerik üretici) | 30 | 5 | 15 | 30 | Gönderim listesi (kişisel veri depoya yazılmaz) | |
| Tekrar satın alma oranı (2+ sipariş veren müşteri) | 90 | ≥ %5 | ≥ %10 | ≥ %12 | Shopify: müşteri başına sipariş sayısı | |
| Müşteri memnuniyeti (sipariş sonrası anket, 1–5) | 90 | ≥ 4.2 | ≥ 4.4 | ≥ 4.5 | Shopify Forms veya e-posta anketi (araç kararı açık) | |
| İade / geri ödeme oranı | 90 | ≤ %8 | ≤ %6 | ≤ %5 | Shopify iade raporu: iade tutarı ÷ net satış | |
| Founders 100 kartı verilen üye | 90 | 3 | 15 | 60 | Founders sunucusu (şu an demo, canlı değil) | |

**Not: iade oranı** için güvenilir bir sektör kaynağı bulmadım. Eşikler iç kontrol sınırı olarak önerildi; rakam ilk 60 günün gerçek verisine göre güncellenmeli.

## 3. Bu hedeflerin parası (90 gün)

| Senaryo | Bilinen bütçe (yedekle) | Reklam sonrası katkı (90 gün) | Sabit gider ve seeding sonrası (90 gün) |
|---|---|---|---|
| Muhafazakâr | $944 | −$229 | −$637 |
| Temel | $2,575 | −$243 | −$1,234 |
| İddialı | $6,123 | +$1,380 | −$586 |

- "Bilinen bütçe" ambalaj, numune, çekim, Founders kartı ve hediye stoğunu **içermiyor** (maliyetleri henüz yok). Ayrıntı: [PAZAR_FINANS_TOPLANTISI.md](PAZAR_FINANS_TOPLANTISI.md).
- **Üç senaryoda da ilk 90 gün nakit açısından yatırımdır.** Bu tablo, reklamdan önce hangi sepet ve CAC ile kâra geçileceğini göstermek için var. Temel senaryoda AOV $66'da kalırsa reklam her siparişte zarar ettirir (CAC $27 > katkı $22.14). Kârlılığın ana kaldıraçları: sepeti $100 üstüne taşımak (üçlü ritüel, Founders eşiği) ve tekrar satın alma.

## 4. Karar kapıları (hangi sonuç neyi değiştirir)

| Gün | Ölçü | Eşik | Eşiğin altında kalırsa |
|---|---|---|---|
| 14 | Dönüşüm oranı | < %0.5 | Reklamı durdur; ürün sayfası, fiyat ve kargo eşiğini düzelt |
| 30 | Harmanlanmış CAC | > sipariş başına katkı | Reklam bütçesini artırma; organik ve e-posta ağırlığına geç |
| 30 | AOV | < $60 | Üçlü ritüel setini ana sayfada öne çıkar, eşik hediyesini test et |
| 60 | Tekrar satın alma | < %5 | Founders %10 kuponu hatırlatma akışı, rutin bitiş e-postası (30 ml ≈ 6–8 hafta, doğrulanacak) |
| 90 | İade oranı | > %8 | Ürün sayfası bilgisi ve numune kalitesini incele |

## 5. Gerçekleşenle karşılaştırma kuralı

- Her pazartesi Shopify Analytics ekran görüntüsü veya CSV dışa aktarımı alınır, "Gerçekleşen" sütununa yazılır (müşteri adı/e-postası yazılmaz).
- Test siparişleri, personel ve aile siparişleri ayrı etiketlenir ve sayılmaz.
- Hedef ile gerçekleşen arasındaki fark, varsayımı değiştirerek açıklanır; hedef geriye dönük değiştirilmez.
