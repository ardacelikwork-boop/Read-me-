# Parti, son kullanma, geri çağırma ve 500 dolarlık stok

**Nasıl çalışıyor**
- Mal kabulde parti numarası ve son kullanma tarihi girilir (`2028-06` yazılırsa ayın son günü alınır).
- Satışta önce tarihi en yakın parti düşer. Tarihi geçen parti satılamaz ve rezerve edilemez. 60 gün kala uyarı çıkar (taslak süre).
- **Recall** düğmesi partiyi hemen durdurur ve o partiden yapılan satışları, fiş numarasıyla listeler. Operator durdurabilir, yalnız owner geri açabilir.
- Müşteriye otomatik mesaj gitmez. Bağlı üyelere Shopify üzerinden, diğerlerine fişten ulaşılır.
- İade, ürünün satıldığı partiye döner. Geri çağrılmış partiye dönen ürün satışa açılmaz.
- V9.0'dan kalan stok "not recorded" adlı partiye geçer ve uyarı verir.

**500 dolar:** Panel mal kabul toplamını 500 dolarla karşılaştırır, kalanı ve aşımı gösterir. Aşım **engellenmez**, uyarı verir; fire ve iade bütçeyi geri açmaz. Tutarı owner değiştirebilir (bugün yalnız API ile, panelde düğmesi yok).

İlk alım önerisi değişmedi: 3 ürün, 25'er adet, kapıya geliş tahmini 341-417 dolar ([stok planı](../local-sales/LOCAL_STOCK_PLAN.md)). Fiyatlar tahmindir; sipariş verilmedi. Kalan 83-159 dolar numune, ambalaj ve kurye için ayrılabilir.

Seri numarası bazında takip ve Selfnamed'in online gönderdiği ürünlerin parti bilgisi kapsam dışındadır.
