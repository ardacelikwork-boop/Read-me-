# V9.1 SEO ve site hızı: sonuç ve öncesi/sonrası

**Kısa sonuç:** Dört sayfa da yerel test ortamında hedefleri tutuyor. Tasarım ve dört saniyelik açılış korundu. Mağaza hâlâ aramaya kapalı. Bu sayılar **gerçek Shopify ölçümü değildir**; canlıya geçmeden önce Shopify test mağazasında tekrarlanmalıdır.

## Mobil Lighthouse: V9.0 ve V9.1

Koşul: Lighthouse 13, mobil, yavaş 4G ve 4 kat yavaş işlemci gerçekten uygulanarak. Sayfa ve sürüm başına 3 koşu, ortanca değer, koşular tek tek ve sırayla.

| Sayfa | Puan (hedef ≥90) | LCP (hedef ≤2,5 sn) | CLS (hedef ≤0,1) | Ana iş parçacığı beklemesi (TBT) | İndirilen | İstek |
|---|---|---|---|---|---|---|
| Ana sayfa | 82 → **90** | 3,13 → **2,12 sn** | 0,082 → **0,001** | 162 → 112 ms | 382 → 317 KB | 66 → 59 |
| Ürün | 89 → **97** | 3,37 → **1,97 sn** | 0 → 0 | 98 → 101 ms | 316 → 274 KB | 69 → 60 |
| Koleksiyon | 91 → **97** | 2,90 → **2,04 sn** | 0 → 0 | 142 → 59 ms | 280 → 232 KB | 78 → 66 |
| Sepet | 92 → **97** | 2,83 → **2,11 sn** | 0 → 0 | 151 → 41 ms | 232 → 186 KB | 55 → 48 |

Tek tek koşu puanları (V9.1): ana sayfa 90, 90, 93; ürün 97, 97, 98; koleksiyon 98, 97, 97; sepet 97, 97, 93. **Ana sayfa hedefin tam sınırında.** Gerçek fotoğraf, uygulama ve Shopify kodları eklenince 90'ın altına inebilir.

### Lighthouse'un varsayılan (simülasyon) yöntemi
Sayfa başına 1 koşu. Bu yöntemde V9.0 da 99–100 alıyor, yani sorunu göstermiyor. Ana sayfada V9.1 burada biraz **daha kötü**: 99 → 98, LCP 2,13 → 2,36 sn. Gizlenmemesi için yazıldı.

| Sayfa | V9.0 | V9.1 |
|---|---|---|
| Ana sayfa | 99 | 98 |
| Ürün | 99 | 99 |
| Koleksiyon | 100 | 100 |
| Sepet | 100 | 100 |

## Tıklama gecikmesi (hedef ≤200 ms)

INP gerçek ziyaretçi verisiyle ölçülür, elimizde yok. Aşağıdakiler 4 kat yavaş işlemcide yapılan laboratuvar denemeleri, 5 koşunun ortancası:

| İşlem | V9.0 | V9.1 | V9.1 en kötü koşu |
|---|---|---|---|
| Ana sayfada menüyü açma | 272 ms | **72 ms** | 96 ms |
| Koleksiyonda menüyü açma | 176 ms | **64 ms** | 72 ms |
| Koleksiyonda filtreyi açma | 176 ms | **104 ms** | 136 ms |
| Açılışı dokunarak geçme | 88 ms | 96 ms | 112 ms |

**Başarısız ara sonuç:** V9.1'in ikinci tam koşusunda menü açılışı ana sayfada 376 ms, koleksiyonda 352 ms çıktı ve test başarısız oldu. Neden, menü açılınca bütün sayfanın stilinin yeniden hesaplanmasıydı (V9.0'da da vardı). Düzeltildi ve test yeniden geçti. Başarısız kayıt: `test-tiklama-gecikmesi-ILK-BASARISIZ.txt`.

## Ölçülemeyenler (başarılı sayılmaz)
- **Gerçek Shopify:** sunucu yanıt süresi, CDN, ödeme sayfası ve Shopify'ın eklediği kodlar. Test ortamı tema dosyalarını yerelde çalıştırıyor ve 200 ms sunucu süresi varsayıyor.
- **Uygulamalar:** Tema ayarlarında Shopify Inbox, Smile.io ve Judge.me açık. Hiçbirinin yükü ölçülmedi.
- **Gerçek ziyaretçi INP, LCP ve CLS değerleri:** en erken lansmandan sonra birikir.
- **Gerçek fotoğraf ve video:** Ölçümler etiketli test görselleriyle yapıldı. Tema fotoğrafları küçültüp WebP olarak ister, ama ağır hero görseli sonucu bozar.
- **Gerçek telefon ve Safari:** Yalnız Chromium kullanıldı.
- **Google tarafı:** Search Console, zengin sonuç testi ve Merchant Center denenmedi. Alan adı ve canlı sayfa gerekiyor.
- **Hero görseli ve LCP:** Ana sayfada Chrome, LCP olarak açılışın arkasındaki başlığı sayıyor. Açılışı geçmeyen ziyaretçi hero alanını yaklaşık 4. saniyede görür. Bu, istenen tasarımın sonucu; Speed Index bu yüzden 5,6 sn.

## Ne değişti
**Açılış:** 4 saniye korunuyor (ölçülen 3,99 sn). Dokunma, tekerlek, kaydırma veya herhangi bir tuş anında bitiriyor, tekerlek hareketi sayfayı kaydırmaya devam ediyor. Aynı oturumda tekrar oynamıyor ve dosyaları tekrar indirilmiyor.

**Hız:** Her sayfa yalnız kendi stil dosyalarını yüklüyor, sepet çekmecesi arkadan geliyor, ilk fotoğraf öncelikli yükleniyor, kullanılmayan yazı tipi istenmiyor, başlık yüksekliği baştan belli olduğu için sayfa kaymıyor.

**SEO:** Tek H1, tek canonical, 36 sayfa için ayrı başlık ve açıklama taslağı, ürün verisi (fiyatsız), mağaza verisi, 17 yönlendirme. Lansmandan sonra da sepet, arama, hesap, üye araçları ve filtreli listeler aramaya kapalı kalıyor. Aramaya açılmış deneme kopyasında Lighthouse SEO puanı ana sayfa, ürün ve koleksiyonda 100. Şu anki 69 ve 61 puanın nedeni bilerek açık tutulan noindex.

**Sepet:** Onaylı $75 kuralı için ilerleme çizgisi eklendi. **Yalnız görüntüdür**; ücretsiz kargo ücreti Shopify kargo ayarlarında ayrıca tanımlanmalı.

**Test sırasında bulunan ve düzeltilen hatalar:** Founders 100 ve Gift Atelier sayfalarında H1 yoktu. Sepet sayfasındaki ilerleme çizgileri adet değişince eski kalıyordu. Menü bütün sayfayı yeniden hesaplatıyordu.

## Tasarım korundu mu?
V9.0 ve V9.1 ekran görüntüleri nokta nokta karşılaştırıldı (mobil ve masaüstü, 5 sayfa). Sepet dışındaki sayfalarda fark en çok %0,001. Sepette fark %9–16, çünkü $75 çizgisi 71 piksel yer ekliyor.

**Bilmen gereken:** Temadaki logo SVG kopyaları sıkıştırıldı. Gözle fark yok, ama 3 kat büyütmede en çok 12 nokta değişiyor. Ana logo dosyalarına dokunulmadı. İstemezsen eski kopyalar tek adımda geri konur.

## Test özeti

| Test | Sonuç |
|---|---|
| Açılış davranışı | 18/18 |
| SEO, bağlantı ve yönlendirme (44 sayfa, 32 iç bağlantı) | 28/28 |
| Sepet | 5/5 |
| Tıklama gecikmesi | 4/4 (ilk tam koşu 2/4) |
| Erişilebilirlik (axe, 5 sayfa) | 5/5 |
| Statik önizleme (41 sayfa) | 6/6 |
| GA4 taslak pikseli | 6/6 |
| Shopify Theme Check | Ardora dosyalarında 0. Sense'ten gelen 2 hata ve 9 uyarı V9.0'daki gibi duruyor |
| Eski denetim aracı `check2.py` | 1 uyarı: `theme.liquid` içindeki and/or sırası. İncelendi, istenen sonuç veriyor |

Kontrol edilmeyen 3 bağlantı Shopify'ın kendi hesap sayfalarıdır.

## Açık riskler ve kararlar

| Konu | Neden önemli | Kim |
|---|---|---|
| Smile.io uygulaması temada açık | Kendi puan sisteminle çakışır, müşteri iki farklı puan görebilir | Arda |
| Judge.me ve Inbox açık | Yük getirir, etkisi test mağazasında ölçülmeli | Arda |
| SEO metinleri | 36 taslak onay bekliyor | Arda |
| $75 kargo kuralı | Shopify ayarına girilmezse sepet yanlış söz verir | Arda |
| Selfnamed GTIN/barkod | Google Shopping için gerekli | Arda sorar |
| Yerel teslimat modeli | Google Business Profile açılıp açılamayacağını belirler | Arda |
| Ana sayfa puanı 90 sınırında | Uygulama ve gerçek görsellerle düşebilir | Test mağazasında ölçüm |
