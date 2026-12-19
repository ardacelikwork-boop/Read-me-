# V8.7 işletme kuralları (kodda uygulanan; onaysız olanlar işaretli)

## Katalog ve maliyet
- **Selfnamed kaynak SKU'su ve SKU değiştirilemez** (sunucu 403, Shopify planı da dokunmaz).
- **Eksik maliyet sıfır sayılmaz.** Durum "unknown" olur ve Profit Lab katkıyı hesaplamaz ("incomplete").
- **"Verified" maliyet için kaynak (fatura no) ve tarih gerekir.** Tarih gelecekte olamaz.
- Doğrulanmış bir maliyete yeni sayı girilirse durum tekrar "draft" olur.
- **Para birimi yalnız USD.** Başka para birimi önce kayıtlı kurla çevrilir ve kaynağa yazılır.
- **Setler bileşenlerden türetilmez.** Gift Box içeriği doğrulanmadı.

## Değişiklik güvenliği
- Her değişiklik şu sırayla işler: şema kontrolü → sürüm kontrolü (iyimser kilit) → atomik yazım → geçmiş satırı → audit satırı.
- İki admin aynı sürümü düzenlerse ikincisi "conflict" alır.
- Geri alma yalnız ileri yönlüdür: eski sürüm yeni sürüm olarak kopyalanır. Yalnız owner geri alabilir.
- **Audit yalnız eklenebilir** (veritabanı tetikleyicisi UPDATE ve DELETE'i durdurur).
  - E-posta, telefon ve kart kodu maskelenir.
  - Reddedilen çağrılar da kaydedilir.
- **Roller:** owner, operator, viewer.
  - Müşteri hesabı personel olamaz.
  - Token yalnız hash olarak saklanır ve yalnız kendi mağazasında geçerlidir.

## CSV içe aktarma
- Önce dry run yapılır: geçerli satırlar, fark ve geçersiz satırlar listelenir. Uygulamayı yalnız owner yapar.
- Uygulama yalnız incelenen planın hash'iyle ve 1 saat içinde yapılabilir. O arada ürün değiştiyse reddedilir.
- Bilinmeyen SKU ile ürün yaratılmaz. Boş maliyet 0 olarak alınmaz.

## Ödül kuralları (E08, E12)
- Akış: taslak → onay kuyruğu → **demo onayı** → **aktivasyon her zaman kapalı** (423).
- Minimum sepet, bütçe, adet, doğrulanmış maliyet ve puan değeri eksikse demo onayı da reddedilir.
- Onaylı sürüm düzenlenmez. Değişiklik yeni taslak açar.
- Bütçe ve stok kullanımı tek koşullu UPDATE ile yapılır. Testte 25 eşzamanlı istekten tam 10'u geçer.

## Founders 100 (D02, D03, D04, D07)
- Kartlar sentetik: seri 001–100, `DEMO-` kodlar. Gerçek aktivasyon için kullanılmaz ve üretimde reddedilir.
- Kod yalnız hash ve son 4 hane olarak saklanır. QR yok.
- **Kart rezervasyonu:**
  - Doğrulanmış telefon gerekir (mock bayrak).
  - Müşteri başına 1 kart, sipariş başına 1 kart (veritabanı tekil indeksi).
  - 100 kart dolunca "pool_full" döner.
- Rezerve bir numara başka müşteriye verilmez. Önce owner gerekçe yazarak serbest bırakır.
- **Aktivasyon:** yanlış müşteri aktive etmeye çalışırsa kart "in_review" olur. Yanlış kod reddedilir.
- **Onaysız (örnek akış):** kayıp kart, yenileme ve yeniden aktivasyon. Kart kayıp/iptal olsa bile yeni kart otomatik verilmez.

## Member Club ve Drops (E02, E07, E09, E10)
- **Puan:**
  - Uygun net ürün harcamasında $1 = 1 puan; vergi ve kargo dahil değil.
  - Puan ödemeden itibaren 30 gün bekler.
  - İade ve iptal puanı geri alır. Aynı olay tekrar gelirse bir kez sayılır.
- **Onaysız:** puanın para değeri (E06). Kullanım kapalı.
- **Monthly Ritual Drops:**
  - Her ay bir garantili, önceden tahsis edilmiş ödül.
  - Ücretli açılış, tekrar açılış, renk nadirliği ve near-miss yok.
  - Eşikler $100/200/300/400 taslak. Program kapalı. Fiziksel stoktan düşüm yok.

## Profit Lab (F01, F02)
- **Kâr tanımları:**
  - Gelir = net ürün + müşteriden alınan kargo. Vergi gelir değil.
  - Katkı oranı = katkı ÷ gelir. Gelir sıfır veya altındaysa N/A.
  - Hedef %30 bir katkı oranıdır, net kâr garantisi değil.
- **Ödeme ücreti:** sabit ücret sipariş başına bir kez alınır. Ücret, işlemcinin vergi üzerinden de kesip kesmediğine göre seçilebilir.
- **İade:** geri ödenen gelirden yeniden stoklanan maliyet düşülür. Ürün maliyeti iki kez düşülmez.
- **Yuvarlama:** cent bazında, yarım değer sıfırdan uzağa. Python ve tarayıcı aynı sonucu verir (2000 vaka).
- **Founders eşiği önerisi:** indirim sonrası net ürün; vergi ve kargo hariç. Nihai karar D04.
