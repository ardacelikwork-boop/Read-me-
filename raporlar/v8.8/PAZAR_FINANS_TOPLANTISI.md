# Pazar 20 Aralık — Finans toplantısı hazırlık dosyası (V8.8)

**Amaç:** Lansman bütçesini seçmek, gerçek maliyetleri Profit Lab'e girmek, Founders 100 indirim kuralını kâr etkisini görerek onaylamak.

**Bu dosya ne değildir:** Fiyat, eşik veya ödül kararı değildir. Tüm fiyatlar V8.7'deki **onaysız** örnek fiyatlardır.

Hesap: V8.7 Profit Lab motoru (`kaynak/founders-server/profit.py`), değiştirilmeden. Betik ve çıktılar: [veri/v8.8/finans/](../../veri/v8.8/finans/). Ödeme ücreti %2.9 + $0.30, kargo gönderi başı $10.15, hedef katkı marjı %30.

## 1. Maliyet sınıfları: gerçek mi, tahmin mi?

| Kalem | Değer | Sınıf | Kaynak / durum |
|---|---|---|---|
| Shopify Basic planı | $39/ay (aylık ödeme) · $29/ay (yıllık ödeme) | **GERÇEK** (yayımlanmış fiyat) | [shopify.com/pricing](https://www.shopify.com/pricing), 19.12.2026 |
| Ödeme komisyonu (Shopify Payments, Basic, online kart) | %2.9 + 30¢ | **GERÇEK** (yayımlanmış oran) | Aynı sayfa. Üçüncü taraf ödeme sağlayıcıda ek %2 |
| E-posta (Shopify Messaging) | ayda ilk 10,000 e-posta ücretsiz, sonra $1 / 1,000 | **GERÇEK** (yayımlanmış) | [apps.shopify.com/shopify-email](https://apps.shopify.com/shopify-email) |
| Klaviyo (alternatif) | Ücretsiz: 250 profil, 500 e-posta/ay · ilk ücretli $20/ay | **GERÇEK** (yayımlanmış) | [klaviyo.com/pricing](https://www.klaviyo.com/pricing). Kurulum onay gerektirir |
| Selfnamed Pro | $34/ay | **SAHİP** (Arda doğruladı, fatura yok) | ana liste B08 |
| Ürün maliyetleri (9 SKU) | $13.50–$48.30 | **TASLAK** | Selfnamed sitesinde 16.12.2026'da görülen fiyatlar; hesaba özel fatura değil |
| ABD kargo (gönderi başı) | $10.15 | **SAHİP / örnek** | Plan örneği; "ABD kargo tarifesi doğrulandı" notu var, fatura yok |
| Ambalaj (dış kutu, dolgu) | — | **EKSİK** | Uydurulmadı. Her $1 ambalaj, katkıyı sipariş başına $1 düşürür |
| Founders kartı (100 adet, baskı+navlun+gümrük) | — | **EKSİK** | D05 tedarikçi teklifi bekleniyor |
| Hediye (Ardora Ritual Collection) | — | **EKSİK** | E08/F10; malzeme + işçilik + fire |
| Numune siparişi, ürün çekimi | — | **EKSİK** | B03/B05, C08 |
| Domain | ödendi | **GERÇEK** (A02 tamam) | tutar kayıtlı değil |
| İade, ters ibraz (chargeback) oranı | %0 alındı | **EKSİK** | Lansman sonrası gerçek veriyle |
| Satış vergisi | gelire dahil değil | Kural | Toplanır ve devlete ödenir (Profit Lab tanımı) |

## 2. Sipariş başına katkı (reklam hariç, taslak maliyetle)

| Sepet | Gelir | Ürün | Ödeme ücreti | Kargo | Ambalaj / hediye / kart | **Katkı** | Marj | %30 hedef |
|---|---|---|---|---|---|---|---|---|
| Tek ürün: Facial Wash | $32.00 | $15.70 | $1.23 | $10.15 | EKSİK | **$4.92** | %15.38 | Altında |
| İki ürün | $66.00 | $31.50 | $2.21 | $10.15 | EKSİK | **$22.14** | %33.55 | Karşılıyor |
| Üçlü ritüel | $102.00 | $48.10 | $3.26 | $10.15 | EKSİK | **$40.49** | %39.70 | Karşılıyor |
| Gift Box | $89.00 | $48.30 | $2.88 | $10.15 | EKSİK | **$27.67** | %31.09 | Karşılıyor |
| Routine Duo | $55.00 | $27.20 | $1.90 | $10.15 | EKSİK | **$15.75** | %28.64 | Altında |

**Sonuç:** Tek ürünlük sipariş kargo yüzünden neredeyse kâr bırakmıyor. Ücretsiz kargo verilirse ve kargo Ardora'ya kalırsa tek ürün siparişi doğrudan zarar olur. Eşik kararı (ücretsiz kargo, hediye veya hiçbiri) bu tabloya göre verilmeli.

## 3. Üç lansman bütçesi (ilk 90 gün)

| Kalem | Ekonomik | Dengeli | Güçlü | Sınıf |
|---|---|---|---|---|
| Shopify Basic (3 ay, aylık ödeme) | $117 | $117 | $117 | GERÇEK |
| Selfnamed Pro (3 ay) | — | — | $102 | SAHİP (B08 kararına bağlı) |
| E-posta (Shopify Messaging) | $0 | $0 | $0 | GERÇEK (10k/ay altı) |
| Reklam (Meta/TikTok/Google) | $450 (≈$5/gün) | $1,350 (≈$15/gün) | $3,600 (≈$40/gün) | KARAR |
| Creator seeding (üçlü ritüel ürün + kargo, kit başı $58.25) | 5 kit · $291.25 | 15 kit · $873.75 | 30 kit · $1,747.50 | TASLAK |
| Numune, çekim, ambalaj, Founders kartları, hediye stoğu | EKSİK | EKSİK | EKSİK | EKSİK |
| **Bilinen toplam** | **$858.25** | **$2,340.75** | **$5,566.50** | |
| %10 yedek | $85.83 | $234.08 | $556.65 | |
| **Bilinen toplam + yedek** | **$944.08** | **$2,574.83** | **$6,123.15** | |

Yıllık Shopify ödemesi seçilirse her bütçede 3 aylık maliyet $87'ye düşer, ancak 12 aylık peşin ödeme gerekir.

**Senaryo sonuçları (90 gün, varsayımlar [HEDEFLER_30_60_90.md](HEDEFLER_30_60_90.md) dosyasında):**

| Bütçe | Tahmini sipariş | Harmanlanmış CAC | Reklam sonrası katkı | Sabit gider ve seeding sonrası |
|---|---|---|---|---|
| Ekonomik | 10 | $45.00 | −$228.60 | −$636.85 |
| Dengeli | 50 | $27.00 | −$243.00 | −$1,233.75 |
| Güçlü | 123 | $29.27 | +$1,380.27 | −$586.23 |

Bu tahminler **gerçek sonuç değildir**; varsayımdır. Güçlü bütçe, AOV'yi $102'ye (üçlü ritüel) taşıyabildiği varsayımıyla öne çıkıyor. Bu varsayım tutmazsa Güçlü bütçe en çok zarar eden seçenek olur.

**Öneri:** Dengeli bütçeyle başlayıp 14. ve 30. günde karar kapılarını uygulamak (CAC katkıyı aşarsa reklam artırılmaz). Reklam harcamasını haftalık açmak; tek seferde harcamamak.

## 4. Founders 100: sonraki alışverişte %10 indirimin kâra etkisi

Kural taslağı: Net ürün tutarı $100 ve üstü ilk siparişte Founders kartı; bir sonraki siparişte bir kez %10 indirim. Hesap, ikinci siparişin hangi sepet olduğuna göre yapıldı.

| İkinci sipariş sepeti | Katkı (indirimsiz) | Katkı (%10 indirimle) | Sipariş başına kâr kaybı | Marj indirimsiz → indirimli | **Başabaş ek sipariş oranı** | 100 kartın tamamı kullanılırsa azami kayıp |
|---|---|---|---|---|---|---|
| Tek ürün $32 | $4.92 | $1.81 | $3.11 | %15.38 → %6.28 | %63.2 | $311 |
| İki ürün $66 | $22.14 | $15.73 | $6.41 | %33.55 → %26.48 | %29.0 | $641 |
| Üçlü ritüel $102 | $40.49 | $30.59 | $9.90 | %39.70 → %33.32 | %24.5 | $990 |
| Gift Box $89 | $27.67 | $19.03 | $8.64 | %31.09 → %23.76 | %31.2 | $864 |
| Routine Duo $55 | $15.75 | $10.41 | $5.34 | %28.64 → %21.03 | %33.9 | $534 |

**Nasıl okunur:**
- **Kâr kaybı**, indirimsiz de alışveriş yapacak bir müşteriye indirim verildiğinde kaybedilen katkıdır (indirim tutarı eksi küçülen ödeme ücreti).
- **Başabaş ek sipariş oranı**: Kuponu kullananların en az bu kadarının, kupon olmasaydı ikinci siparişi **hiç vermeyecek** kişiler olması gerekir. Örneğin üçlü ritüelde, kupon kullananların en az %24.5'i "kupon sayesinde gelen" müşteriyse indirim kendini öder.
- **Azami kayıp**, 100 kartın hepsinin indirimi kullandığı ve hiçbirinin ek sipariş olmadığı en kötü durumdur. Üçlü ritüelde $990.
- Ödül maliyeti **sınırlı**: 100 kart × tek kullanım. Kalıcı bir indirim değil.

**Öneriler (karar sizde):**
1. %10 indirimi **minimum sepetle** sınırlamak (ör. net ürün ≥ $60). Tek ürün siparişinde %10 indirim marjı %6'ya düşürüyor.
2. Kuponu **süreli** yapmak (ör. 60 gün). Tekrar satın almayı öne çeker, sonsuz yükümlülük bırakmaz.
3. Founders kartı ve kurucu hediyesinin birim maliyeti (D05, E08) gelmeden Founders paketi toplam maliyeti hesaplanamaz. Formül hazır: **Founders üyesi başına toplam maliyet = kart + hediye (+ ayrı gönderilirse kargo) + %10 kupon kaybı.**
4. Coming Soon sayfasından "%10" ifadesi V8.6'da çıkarılmıştı (avantajlar kesinleşmediği için). Karar verilirse geri eklenebilir.

## 5. Hediye eşiği hesabı (Profit Lab `min_basket_for_gift`)

Üçlü ritüelin taslak maliyet oranıyla (%47.16), %30 katkı hedefini koruyan en düşük net sepet:

| Hediye maliyeti | En düşük sepet |
|---|---|
| $0 | $52.38 |
| $3 | $67.46 |
| $5 | $77.47 |
| $8 | $92.50 |
| $10 | $102.51 |

## 6. Toplantıda karar verilecekler

| # | Karar | ID | Hazır veri |
|---|---|---|---|
| 1 | Lansman bütçesi: Ekonomik / Dengeli / Güçlü | yeni | Bölüm 3 |
| 2 | Gerçek fatura maliyetleri Profit Lab'e girilmesi | B08, F02 | [maliyet formu](../../veri/v8.7/07-lansman/pazar-20-aralik-maliyet-formu.csv) |
| 3 | Founders $100 eşiğinin tanımı (indirim sonrası net ürün, vergi ve kargo hariç önerisi) | D04 | V8.7 iş kuralları |
| 4 | Founders %10: minimum sepet ve süre | D04 (yeni alt madde) | Bölüm 4 |
| 5 | Ücretsiz kargo veya eşik hediyesi (müşteriye duyurulmadan önce onay, F06) | E08, F05, F10 | Bölüm 2 ve 5 |
| 6 | Puan değeri | E06 | V8.7 Profit Lab |
| 7 | Kart tedarikçisi teklifi | D05 | eksik |
| 8 | Selfnamed Pro evet/hayır | B08 | Bölüm 3 |
| 9 | Kahraman ürün seçimi (numune sonrası) | B03/B05 | Rakip analizi bölüm 5 |
| 10 | Satış fiyatları (taslaktan onaylıya) | F01 | Rakip fiyat tablosu |
