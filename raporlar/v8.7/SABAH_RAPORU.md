# Günaydın Arda — V8.7 sabah raporu (19 Aralık 2026)

## Ne bitti
- **V8.6 bitti ve ayrı teslim edildi.** V8.7 yeni `v8.7` dalında yapıldı. V8.6'nın hiçbir dosyası değişmedi, sadece yeni dosya eklendi.
- **Sahip/operasyon paneli** (E12, F04, G06), 10 bölüm. İki şekilde açılıyor:
  - Tek HTML dosyası olarak (tarayıcı demosu).
  - Yerel sunucuyla, gerçek rol kontrolü ve kalıcı veriyle.
- **Panel özellikleri:**
  - Sürüm, onay kuyruğu, geri alma ve audit.
  - Kaynak SKU kilitli. Eksik maliyet hiçbir yerde 0 sayılmıyor.
  - CSV önce dry run, sonra owner onayıyla uygulanıyor.
  - JSON snapshot ve HTML rapor alınabiliyor.
  - Aktivasyon düğmesi kapalı.
- **Profit Lab** (F01, F02, E06, E08): bütün maliyetler düzenlenebilir.
  - Plandaki örnek doğrulandı: $34.30 → $3.20 → $10.15 → katkı $20.95.
  - $99.99 / $100.00 / $100.01, indirimler, Pro, +%10/+%20, aylık 10–250 sipariş ve maksimum hediye bütçesi senaryoları var.
- **Founders 100 sentetik kart havuzu** (D03, D07): 7 durum, tek kart kuralı, owner'a özel serbest bırakma. Member Club puan görünümü (E10) ve Drops kuralları (E07, E09).
- **Shopify ve Selfnamed entegrasyon paketi** (B07, G04–G10), resmi kaynaklarla. Önemli bulgular:
  - **Selfnamed'de test modu yok:** fulfillment'a giden her sipariş üretilip ücretleniyor.
  - **SKU değişirse eşleşme kalıcı bozuluyor.**
- **Diğer hazırlıklar:**
  - Medya planı: 72 kare (C04, C05).
  - SEO taslakları ve Google kontrol listesi (H01, H02).
  - 14 günlük sosyal plan (H03).
  - 73 ID'lik lansman panosu.
  - Pazar formu ve Pazartesi kapıları.

## Ne test edildi
- **Python:** 536/536 (V8.6'nın 473 testi + 63 yeni).
- **Profit Lab:** 49 el hesabı vakası (22 normal, 27 uç). Ayrıca 2000 rastgele vakada Python ve tarayıcı aynı sonucu verdi.
- **Panel tarayıcı testi:** 79/79. Kapsam:
  - Gerçek yerel sunucuda iki admin çakışması.
  - Yetkisiz erişimde 401/403.
  - Erişilebilirlik ve mobil.
  - Konsol hatası yok.
- **Diğer kontroller:**
  - Bandit: 0 bulgu.
  - Lighthouse: 100/100/96.
  - V8.6 denetim bulguları tekrar çalıştırıldı, sonuç birebir aynı (hiçbiri yeniden açılmadı).

## Ne eksik (gerçek ortam veya senin kararın gerekiyor)
- Gerçek Shopify staging ve dev store test siparişleri.
- Selfnamed eşleme ve numune siparişi.
- Gerçek personel girişi ve telefon doğrulaması.
- Gerçek fotoğraflar: hepsi "bekliyor".
- Kart/hediyenin tek pakette gönderilmesi (F03) doğrulanmadı.

## Senden beklediklerim
1. **Pazar 20 Aralık:** 9 SKU'nun fatura maliyeti, ambalaj ve kargo bilgisi (form: `lansman/pazar-20-aralik-karar-formu.html`). Panelde CSV veya satır satır girilebilir.
2. **Kararlar:**
   - Founders $100 eşiği tanımı (D04).
   - Puan değeri (E06).
   - Hediye seviyeleri, minimum sepet ve bütçe (E08, F10).
   - Kart tedarikçisi teklifi (D05).
   - Pro plan (B08).
3. **Pazartesi:** Shopify staging için ayrı onay ve erişim (G04, G07). Test siparişleri Selfnamed'e gitmemeli.
4. Coming Soon'daki "%10 indirim" satırı V8.6'dan beri kaldırılmış durumda. Founders faydaları kesinleşince geri eklenir.
