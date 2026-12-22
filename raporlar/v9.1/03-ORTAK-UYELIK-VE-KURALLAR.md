# Ortak üyelik ve onaylanan kurallar

## Yerel satış üyeye nasıl bağlanıyor
Ortak anahtar Shopify müşteri numarasıdır. İki güvenli yol var:
1. **Üye kodu:** Müşteri kendi hesabında 8 karakterlik kod görür (10 dakika geçerli, bir kez kullanılır), satış girerken yazılır.
2. **Fiş kodu:** Panel satış için 12 karakterlik kod verir (30 gün geçerli, taslak süre). Müşteri hesabına girip kodu yazar.

Personel ad, telefon veya e-posta yazmaz. Panel yalnız `…1234` gösterir. Bir satış tek hesaba bağlanır. Yanlış kod saatte 10 denemeyle sınırlıdır.

Kod ekranlarının **mağaza temasındaki müşteri sayfası henüz yok**; sunucu ucu ve paneldeki "Customer side (demo only)" kutusu hazır.

## Yerel ve online aynı sonuç

| Hak | Yerel satışta |
|---|---|
| Ritual Points | 1 dolar net ürün = 1 puan, 30 gün beklemede |
| Rozetler | Online ile aynı kural |
| Founders 100 | 100 dolar net, doğrulanmış telefon şartı aynı |
| Monthly Drops | Hak hesabı bağlı, **program kapalı** |
| İade | Puan geri alınır; ilk uygun alışveriş 100 doların altına inerse Founders numarası iptal olur; stok aynı lota, para aynı deftere döner |

İki kanal aynı 100 numarayı kullanır. Son numara için 8 kişi aynı anda iki kanaldan yarıştırıldı, yalnız biri aldı. Aynı müşteri veya aynı telefon ikinci kart alamaz.

Yerel satış puanı kendi kuyruğuna yazılır (`LS-` numaralı). Selfnamed listesine hiç girmez, `L-` stoğu ile Selfnamed kataloğu ayrıdır.

## Onaylanan kurallar (`rules.py`)

| Kural | Durum |
|---|---|
| Founders: 100 dolar net, toplam 100 kişi | Uygulandı, test edildi |
| QR yok, 16 haneli rastgele tek kullanımlık numara | Uygulandı, test edildi |
| 1 dolar = 1 puan, 30 gün bekleme | Uygulandı, test edildi |
| 100 puan = 2 dolar | Yükümlülük hesabında kullanılıyor; **harcama kapalı** |
| 75 dolar ve üzeri standart online kargo ücretsiz | Sunucuda hesap kuralı var; **Shopify kargo ayarı yapılmadı** |
| Kurye ayrı | Yerel teslimat ücreti ve maliyeti ayrı satırda, ücretsiz kargo kuralı uygulanmıyor |
| Aylık ödül maliyet kontrolü | Bütçe sınırları korunuyor |
| Fiziksel ödüller kendi envanterimizden | Selfnamed'e ödül satırı gitmiyor |

Onaylanmamış kararlar kapalı tutuldu. Liste: [07-KARARLAR-VE-ACIK-RISKLER.md](07-KARARLAR-VE-ACIK-RISKLER.md)
