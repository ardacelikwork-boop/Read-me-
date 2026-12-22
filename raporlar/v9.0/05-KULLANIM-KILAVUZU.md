# Panel kılavuzu (V9.0)

Panelin düğmeleri İngilizcedir. Demo dosyası (`onizleme/v9.0/ardora-v9.0-owner-panel.html`) giriş istemez ve verisi yalnız o tarayıcıda durur; gerçek satış için kullanmayın.

## Giriş
1. Personel adınızı ve erişim anahtarınızı yazın.
2. Owner ilk girişte ekrandaki kodu telefonundaki doğrulayıcı uygulamaya ekler ve 6 haneli kodu girer.
3. Bir kez gösterilen 8 kurtarma kodunu parola kasasına kaydedin. Tek owner varsa, telefon ve kurtarma kodları birlikte kaybolursa panelden içeri girmenin yolu yoktur.

30 dakika işlem yapılmazsa oturum kapanır. Anahtar 90 gün geçerlidir; **Staff & Security** bölümünden yenileyin.

## Günlük işler (Local Inventory)
| İş | Nasıl |
|---|---|
| Mal geldi | **Receive**: adet, birim maliyet, parti |
| Satış, hemen teslim | **Record a local sale**, "Paid and handed over now" |
| Müşteri için ayırma | "Save as" alanından ayırmayı seçin. Birim 48 saat tutulur (en çok 168), süre bitince kendiliğinden boşalır |
| Ödeme geldi, teslim sonra | Önce ödeme, sonra teslim düğmesi. Ödenmiş ürün başkasına satılamaz |
| İade (yalnız owner) | **Refund**: adet, stoğa dönüyor mu, gerekçe |
| Hasar, tester, hediye | **Decrease** ve neden |
| Sayım farkı (yalnız owner) | **Correct** ve gerekçe |

Açılmış ürünü stoğa döndürmeyin. Notlara müşteri adı, telefon veya adres yazmayın.

## Gün sonu
1. **Reports** > Day > **Show report**. "All breakdowns agree" görünmeli.
2. **By payment** tablosunu kart ve nakit toplamıyla karşılaştırın.
3. **Download CSV** ile dosyayı saklayın.

"Net order profit" sipariş katkısıdır: sabit gider, pazarlama, işçilik, ödüller ve zayi dahil değildir. "Sales tax to remit" yalnız sizin girdiğiniz vergiyi toplar, oranı hesaplamaz.

## Bağlantı koparsa
Hata görürseniz formu değiştirmeden yeniden kaydedin; ikinci satış oluşmaz. Sayfa yenilendiyse önce **Recent local sales** listesine bakın, çünkü yenileme sonrası bu koruma biter.

## Biri ayrılırsa veya anahtar kaybolursa
**Staff & Security** > **Deactivate** veya **New key**. Açık oturumlar hemen kapanır.
