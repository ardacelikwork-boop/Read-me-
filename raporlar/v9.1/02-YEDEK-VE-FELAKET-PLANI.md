# Yedekleme, veri kurtarma ve felaket planı

## Otomatik yedek (kod hazır, gerçek sunucuda çalışmıyor)
`service.py` çalışırken:
- Her **6 saatte** bir şifreli yedek alır, ikinci klasöre kopyalar ve kopyayı açarak doğrular.
- Son 48 saatin hepsini, 30 gün boyunca günlük, 26 hafta boyunca haftalık yedeği saklar.
- **Haftada bir** yedeği boş klasöre geri yükleyip kontrol eder.
- Başarısız işi 15 dakikada bir yeniden dener. `/healthz` sorun varsa `ok: false` döner.

Hedef (K2, onay bekliyor): en fazla 6 saatlik veri kaybı, 4 saat içinde geri dönüş.

**Eksik:** İkinci klasör bugün aynı makinede. Gerçek kurulumda başka bir sağlayıcıdaki depoya bağlanmalı. Depoya yükleme ve alarm bildirimi kurulmadı.

## Denenen felaketler
Ham çıktılar: [felaket senaryoları](../../test-sonuclari/v9.1/felaket-senaryolari.txt) · [geri yükleme provası](../../test-sonuclari/v9.1/geri-yukleme-provasi.txt)

| Olay | Sonuç |
|---|---|
| Sunucu ve ilk yedek tamamen gitti | İkinci kopyadan yeni klasörde açıldı. Yedekten sonraki online sipariş Shopify yeniden gönderince işlendi. **Yedekten sonraki yerel satış kayboldu**, fişten elle girilmeli |
| Veritabanı kopyaları farklı anlardan | `--after-restore` son 48 saatin siparişlerini yeniden sunar; eksik puanlar geldi, hiçbir şey iki kez sayılmadı |
| Satış sırasında elektrik kesintisi (6 kez) | Stok, lot ve defter her seferinde uyumlu |
| Veritabanı dosyası bozuldu | Bozuk dosya yedeğe dönüşmedi, eski yedekler silinmedi, geri yükleme çalıştı |
| Yedek dosyası bozuldu veya yarım kaldı | Reddedildi, önceki yedek açıldı |
| V9.1 geçişi geri alınacak | V8.9 ve V9.0 kodu kendi yedeğini aynı raporla açtı |
| Owner telefonunu ve anahtarını kaybetti | `tools/owner_recovery.py`, yalnız sunucuda, kayıt bırakarak yeni giriş verir |

Denenmeyenler: dolu disk, sağlayıcı bölgesinin kapanması, gerçek veri boyutu, yeni sunucu kurma süresi. Geri yüklemenin saniyenin altında sürmesi küçük sentetik veri içindir, 4 saatlik hedefin kanıtı değildir.

## Geri dönüş adımları
1. Eski dosyaları silmeyin. Servisi durdurun.
2. `python3 backup.py verify <yedek>`; bozuksa bir öncekini deneyin.
3. `python3 backup.py restore <yedek> <boş klasör>`
4. Aynı gizli anahtarlarla bir kez `python3 service.py --data <klasör> --after-restore` başlatın.
5. Panelde stok, son satış ve "All breakdowns agree" işaretini kontrol edin.
6. Yedekten sonraki yerel satışları fişlerden girin. Shopify webhook'u yalnız 4 saat yinelediği için daha eski siparişleri Shopify listesiyle karşılaştırın.

## Kaybolursa geri getirilemeyenler
`ARDORA_BACKUP_KEY` olmadan yedekler **açılamaz**. `PRINT_KEY` olmadan basılmamış kart numaraları okunamaz. `PHONE_PEPPER` değişirse telefon eşleşmeleri bozulur. Bu anahtarları yedeklerden ayrı bir parola kasasında iki kopya tutun.
