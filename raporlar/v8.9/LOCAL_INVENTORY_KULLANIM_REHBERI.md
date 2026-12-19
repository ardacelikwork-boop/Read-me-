# Local Inventory: kısa kullanım rehberi (V8.9)

**Tarih:** 19.12.2026 · **Durum:** yerel prototip, yalnızca sahte veri · Canlı Shopify'a, Selfnamed'e, Uber'e veya ödeme sistemine bağlantı yoktur.

Owner Panel'e (V8.7) yeni bir menü bölümü eklendi: **Local Inventory**. Panel baştan yazılmadı; aynı giriş, aynı roller, aynı denetim kaydı ve aynı tasarım kullanılıyor. Bu bölüm, [LOCAL_STOCK_PLAN.md](../local-sales/LOCAL_STOCK_PLAN.md) içindeki **Faz 1** kuralını uygular: kendi aldığımız ürünler `L-` ile başlayan ayrı SKU'larla tutulur ve Selfnamed bu SKU'ları hiç görmez.

## 1. Nasıl açılır

| Yol | Komut / dosya | Veri nerede |
|---|---|---|
| Tarayıcı demosu | [onizleme/v8.9/ardora-v8.9-owner-panel.html](../../onizleme/v8.9/ardora-v8.9-owner-panel.html) dosyasını indirip açın | Yalnız o tarayıcıda (localStorage). "Reset demo data" ile sıfırlanır. Sol alttaki "Demo role" ile owner / operator / viewer denenir. |
| Yerel sunucu | `cd kaynak/founders-server && python3 admin_server.py --demo` | Geçici SQLite. Komut owner/operator/viewer token'larını yazar; tarayıcıda `http://127.0.0.1:8787` açılır. Sunucu yalnızca 127.0.0.1'e bağlanır. |

Demo stoğu yerel stok planındaki açılış stoğudur: L-A5857 Vitamin C (9 adet), L-A5861 Hydration Gel (8), L-S0024 AM/PM Cream (8), toplam 25 adet. Maliyetler taslaktır, fatura değildir.

## 2. Ekranda neler var

1. **Özet kartları:** local SKU sayısı, eldeki adet, stok değeri (maliyet ve satış fiyatıyla), düşük stok uyarısı sayısı, bugünkü ve bu ayki kâr. Yanında **"Separation check passed"** etiketi: local SKU'lar ile Selfnamed SKU'ları arasında çakışma olmadığını her açılışta kontrol eder.
2. **Low stock:** adet "Alert at" değerine eşit veya altına inince kırmızı uyarı kutusu çıkar (ekran okuyucu için `role=alert`).
3. **Local stock tablosu:** her ürün için
   - **Receive:** gelen mal. Adet, birim alış maliyeti (boşsa mevcut maliyet), parti/lot no. Maliyet **ağırlıklı ortalama** ile güncellenir. Örnek: 9 adet $18.10 + 3 adet $14.50 → 12 adet, ortalama $17.20.
   - **Decrease:** stoktan çıkış. Sebep zorunlu: damaged, tester, lost, expired, gift, other. Stok sıfırın altına inemez.
   - **Correct:** sayım düzeltmesi (yalnız owner, açıklama zorunlu). Fark hareket geçmişine yazılır.
   - **Edit:** ad, satış fiyatı, uyarı eşiği. Ortalama maliyeti değiştirmek ve ürünü pasif yapmak yalnız owner'a açık.
   - **History:** o ürünün tüm stok hareketleri.
4. **Record a local sale:** bir veya birden çok satır (ürün, adet, istenirse farklı birim fiyat), teslimat, ödeme, indirim, ambalaj, toplanan satış vergisi, isteğe bağlı referans (ör. `IG-DM-0001`) ve not. Sağdaki **Order check** kaydetmeden önce gelir, maliyet, ücretler ve kârı gösterir; stok yetmiyorsa "not enough stock" yazar. Bu hesap hiçbir şey kaydetmez.
   - **Completed now** işaretliyse satış kaydedildiği anda stok düşer. İşaretli değilse satış "open" olarak kalır; stok, tablodaki **Complete** ile düşer. **Cancel** yalnız açık satışlarda çalışır.
   - **Refund** yalnız owner içindir: "Unopened" işaretlenirse ürünler stoğa geri döner, işaretlenmezse zayi sayılır. Sebep zorunlu.
5. **Recent local sales:** son 25 satış, durumlarıyla birlikte.
6. **Add a local product:** katalogdan bir ürün seçilirse SKU `L-` + Selfnamed SKU olarak, ad ve fiyat da önerilerek doldurulur. Elle de girilebilir.
7. **Reports:** gün (YYYY-MM-DD) veya ay (YYYY-MM) seçilir. Rapor şunları gösterir: sipariş, adet, gelir, indirim, ürün maliyeti, ödeme ücreti, ambalaj, teslimat maliyeti, kâr, iadeler, net kâr, marj, ortalama sepet, teslimat türüne ve ürüne göre kırılım, ayda gün gün tablo ve dönem sonu stok değeri. **Download CSV** ile indirilir. Günler Los Angeles saatine göre sayılır (ör. 23:30 PST'deki satış o güne yazılır).
8. **Stock movement history:** son 30 hareket. Hareketler silinemez ve değiştirilemez (veritabanı tetikleyicisi).

## 3. Teslimat seçenekleri ve hesap kuralları

| Teslimat | Bize maliyeti | Not |
|---|---|---|
| Pickup (teslim noktası) | $0 (maliyet girilemez) | Ev adresi yerine halka açık nokta önerisi stratejide |
| Hand delivery (elden) | Mil × 72.5¢ (IRS 2026) veya girilen tutar | Gidiş-dönüş mil yazılır. 8 mil = $5.80 |
| Uber | Uber fişindeki tutar (zorunlu) | Uber Direct hesabı açılmadı; tutar elle girilir |

- **Gelir** = ürünler (indirimden sonra) + müşteriden alınan teslimat ücreti. **Satış vergisi gelir sayılmaz**, ayrı gösterilir (CDTFA).
- **Kâr** = gelir − ürün maliyeti (satış anındaki ortalama maliyet) − ödeme ücreti − ambalaj − teslimat maliyeti.
- **Ödeme ücreti** (taslak oranlar): kart (POS) %2.6 + 10¢, ödeme linki %2.9 + 30¢, nakit 0. Ücret müşterinin ödediği toplamın tamamına (vergi dahil) uygulanır.
- **Ambalaj** varsayılanı $1.50 (taslak).
- **İade:** iade tarihine yazılır. Gelir düşülür, stoğa dönen ürünün maliyeti geri eklenir. Ödeme ücreti ve ambalaj geri gelmez varsayılmıştır.
- Para her yerde tam sent olarak hesaplanır, yarım sent sıfırdan uzağa yuvarlanır (Profit Lab ile aynı kural).

Örnek (testlerde elle doğrulandı): 2 Vitamin C + 1 Gel, elden 8 mil, kart → 104.00 − 51.80 maliyet − 2.80 kart − 1.50 ambalaj − 5.80 yol = **$42.10 kâr**.

## 4. Selfnamed ile ayrım (kesin kurallar)

- Local SKU şu biçimde olmalıdır: `L-` + 2–20 harf/rakam (ör. `L-A5857`).
- Selfnamed katalogundaki bir SKU (`A5857`, `S0102` …) girilirse **"Selfnamed SKU refused"** hatası verilir. Bu, ürün eklerken, stok hareketinde ve satış satırında aynıdır.
- Local stok kendi tablolarında durur (`li_items`, `li_movements`, `li_sales`). Veritabanı da `L-` ile başlamayan satırı kabul etmez.
- Selfnamed katalog tablosu yalnızca "hangi SKU'lar reddedilsin" diye okunur, asla yazılmaz (testle kontrol edildi).
- Bu modülde Shopify, Selfnamed, Uber, ödeme, e-posta veya SMS çağrısı yoktur.
- Eski `ops.py` (V8.1 Model D) maliyet modeli olarak kalır. Bu bölüm onun yerine geçmez; gerçek adet takibini yapar.

## 5. Roller

| İşlem | Owner | Operator | Viewer |
|---|---|---|---|
| Görüntüleme, rapor, order check | ✓ | ✓ | ✓ |
| Ürün ekleme, Receive, Decrease, satış kaydı, Complete, Cancel | ✓ | ✓ | – |
| Fiyat ve uyarı eşiği düzenleme | ✓ | ✓ | – |
| Correct (sayım düzeltme), maliyet değiştirme, pasif yapma, Refund | ✓ | – | – |

Reddedilen denemeler dahil her işlem Audit Log'a yazılır. Notlardaki e-posta ve telefon numaraları maskelenir. Notlara müşteri kişisel verisi yazılmamalıdır.

## 6. API (yerel sunucu)

`GET /api/local/summary | items | movements?sku=&limit= | sales?status=&limit= | report?period=day|month&date= | check`
`POST /api/local/items` · `POST /api/local/items/<SKU>` (changes, expected_version) · `POST /api/local/items/<SKU>/adjust` (kind receive/decrease/correct) · `POST /api/local/quote` · `POST /api/local/sales` · `POST /api/local/sales/LS-000001/complete|cancel|refund`

Yazma isteklerinde `expected_version` zorunludur. Aynı kaydı iki kişi aynı anda değiştirirse ikincisi "changed; reload" alır. Satış `ref` alanı tekildir, böylece aynı satış iki kez girilemez.

## 7. Canlıya geçmeden önce sahibin kararları

| No | Karar |
|---|---|
| LI-1 | Kart ve ödeme linki oranları: Shopify planınızdaki gerçek POS ve online oranlarını teyit edin (şu an %2.6+10¢ / %2.9+30¢ taslak). |
| LI-2 | Ambalaj maliyeti ($1.50 taslak) ve demo alış maliyetleri: gerçek faturalardan girilecek (Pazar finans toplantısı). |
| LI-3 | Local satış gerçekten Shopify POS / draft order ile yapılacaksa "OC Local Stock" lokasyonu ve `L-` ürünleri Shopify'da açılmalı. Bu adım onayınız olmadan yapılmayacak (strateji L09). |
| LI-4 | Selfnamed'e sorulacak S-L1..S-L6 soruları yanıtlanmadan Faz 2 (aynı SKU ile stok) yok. |
| LI-5 | Bu prototip hangi sunucuda çalışacak: şimdilik yalnız yerel. Paylaşılan bir sunucuya taşımak ayrı onay ister. |

## 8. Testler

`python3 -m unittest discover -p "test_*.py"` (563) · `python3 -m unittest -v test_v89` (27) · `node tests_js/localinv.test.js` (Python = JS eşitliği) · `node tests_js/panel.test.js` (Playwright + axe). Sonuçlar: [test-sonuclari/v8.9/OZET.md](../../test-sonuclari/v8.9/OZET.md).
