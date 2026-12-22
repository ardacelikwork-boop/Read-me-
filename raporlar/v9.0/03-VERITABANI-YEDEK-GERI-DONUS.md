# Veritabanı, yedek ve geri dönüş

## Bugünkü yapı
Tek makinede dört SQLite dosyası (WAL): `owner` (panel, Local Inventory, günlük), `members` (Founders ve ödüller), `club` (puanlar), `inbox` (webhook kuyruğu). Bütün cihazlar aynı sunucuya bağlanır, bu yüzden stok tek yerde durur. İki kişi aynı kaydı değiştirirse ikincisi "sürüm değişti" uyarısı alır.

Kalıcı çalıştırma:
```
export SHOP_DOMAIN=... ARDORA_SECRET_KEY=$(python3 backup.py new-key)     # bir kez üretin, parola kasasında saklayın
python3 admin_server.py --db /data/owner.db --init-owner arda             # anahtar bir kez görünür
```
`--init-owner` yalnız ilk açılışta gerekir.

## Öneri: ilk aşamada SQLite, tek sunucu
Tek kişilik ekip ve düşük sipariş sayısı için yeterli ve en az parçalı seçenek budur. Birden çok sunucu gerektiğinde veya veritabanına başka uygulamalar bağlandığında PostgreSQL'e geçilmeli. Barındırma seçilmedi, hesap açılmadı.

## Ortak kimlik (tasarım, kod yok)
Ortak anahtar Shopify müşteri numarası olacak. Yerel satışa isteğe bağlı `customer_id` eklenir, satış tamamlanınca bir olay kuyruğa yazılır, puan ve Founders modülleri bu olayı bir kez işler, iade ters olay üretir. Ad, telefon ve adres yerel deftere yazılmaz. Önce şu karar gerekir: elden satış puan ve Founders hakkı kazandırsın mı?

## Şema geçişi
Panel açıldığında eksik geçişler sağlama toplamı kontrolüyle bir kez çalışır. V8.9 veritabanı V9.0'a geçince stok, maliyet, satış ve aralık raporu aynı kalıyor (`Migration` testi). V8.9'un saklamadığı bilgiler (eski hareket değeri, iade gerekçesi) hesaplanıp `estimated` diye işaretleniyor.

## Yedekleme
```
export ARDORA_BACKUP_KEY=...        # yedeklerle aynı yerde tutmayın
python3 backup.py create  /yedek owner=/data/owner.db members=/data/founders.db club=/data/club.db inbox=/data/inbox.db
python3 backup.py verify  /yedek/<dosya>
python3 backup.py status  /yedek --max-age-hours 26      # eskiyse çıkış kodu 1
python3 backup.py prune   /yedek --keep 30 --yes
```
Sunucu çalışırken alınabilir. Her veritabanı kendi içinde tutarlıdır; dört dosya birkaç saniye farkla kopyalanabilir.

Öneri (onay bekliyor): günde bir yedek, en fazla 24 saatlik veri kaybı (RPO), 4 saat içinde geri dönüş (RTO). İkinci konuma kopyalama kurulmadı.

## Felaketten dönüş
1. Panel sunucusunu durdurun, eski dosyaları silmeyin.
2. `backup.py status` ile son yedeği bulun, `backup.py verify` ile kontrol edin.
3. `python3 backup.py restore <dosya> <yeni boş klasör>`. Dolu klasöre asla yazmaz.
4. Sunucuyu aynı `ARDORA_SECRET_KEY` ile yeni klasördeki `owner.db` üzerinde başlatın. Bu anahtar kaybolduysa ikinci adım yeniden kurulmalıdır.
5. Panelde "All breakdowns agree" işaretine, stok adetlerine ve son satışa bakın.
6. Yedekten sonraki satışları fişlerden yeniden girin.

Prova sonucu: dört veritabanı silindi, boş klasöre geri yüklendi, bütün tablolar aynı çıktı ve panel yeniden açıldı. İşlem küçük sentetik veriyle bir saniyenin altında sürdü. Bu süre gerçek RTO kanıtı değildir; yeni makine kurma ve kopya indirme süresi ölçülmedi. [Ham çıktı](../../test-sonuclari/v9.0/geri-yukleme-provasi.txt)

## V9.0'dan V8.9'a dönüş
1. **Geçişten hemen önce yedek alın.** V8.9 kodunu V9.0'ın dönüştürdüğü dosya üzerinde çalıştırmayın.
2. Geri dönerken bu yedeği boş klasöre açın, `yedek/v8.9` dalındaki kodu çalıştırın.
3. Geçişten sonra girilen satışlar bu yedekte yoktur; V9.0 CSV raporundan elle girilir.

Provası yapıldı: V8.9 kodu geri dönen dosyayı açtı ve raporu aynı çıktı.

V8.9'un kod yedeği `yedek/v8.9` dalıdır (commit `3c92223`). Ayrıca proje klasöründe doğrulanmış bir git paketi vardır.

## İzleme

| Kontrol | Nasıl | Alarm |
|---|---|---|
| Sunucu ayakta mı | `GET /api/health` | 2 kez cevap yok |
| Yedek güncel mi | `backup.py status` | çıkış kodu 1 |
| Defter tutuyor mu | Panelde stok defteri ve rapor kontrolü | "do not agree" veya "mismatch" |
| İşlenemeyen webhook | inbox kuyruğundaki `dead` kayıtlar | 1 veya fazlası |
| Hatalı giriş | Audit Log | aynı kişide 5 veya fazlası |

Zamanlayıcı ve bildirim barındırma kurulunca bağlanacak, bugün otomatik alarm yok.
