# V8.9: Local Inventory (Owner Panel'e yeni bölüm)

19.12.2026 · Yerel prototip, sahte veri. Canlı Shopify'a ve Selfnamed'e dokunulmadı; uygulama kurulmadı, hesap açılmadı, harcama yapılmadı.

**Ne yapıldı:** V8.7 Owner Panel'e "Local Inventory" menüsü eklendi. Bu bölümde kendi aldığımız ve elimizde tuttuğumuz ürünler yönetiliyor:
- ürün ekleme (SKU, alış ve satış fiyatı, stok)
- mal kabul, stok çıkışı ve sayım düzeltmesi
- düşük stok uyarısı
- elle local satış kaydı (teslim noktası, elden veya Uber teslimat)
- satış tamamlanınca stoğun otomatik düşmesi
- iptal ve iade
- günlük ve aylık satış, stok değeri ve kâr raporları (CSV indirilebilir)
- silinemeyen stok hareket geçmişi

Selfnamed stoğuyla ayrım kesin: local SKU'lar `L-` ile başlar ve Selfnamed SKU'ları her yerde reddedilir. Bu kural [LOCAL_STOCK_PLAN.md](../local-sales/LOCAL_STOCK_PLAN.md) içindeki Faz 1 kuralıdır.

| Okunacak | Bağlantı |
|---|---|
| Kullanım rehberi | [LOCAL_INVENTORY_KULLANIM_REHBERI.md](LOCAL_INVENTORY_KULLANIM_REHBERI.md) |
| Test özeti | [test-sonuclari/v8.9/OZET.md](../../test-sonuclari/v8.9/OZET.md) |
| Panel (tek dosya, tarayıcıda açılır) | [onizleme/v8.9/ardora-v8.9-owner-panel.html](../../onizleme/v8.9/ardora-v8.9-owner-panel.html) |
| Sunucu modülü | [kaynak/founders-server/localinv.py](../../kaynak/founders-server/localinv.py) |
| Tarayıcı demo motoru | [kaynak/founders-server/web/localinv.js](../../kaynak/founders-server/web/localinv.js) |
| Panel arayüzü (VIEWS.local) | [kaynak/founders-server/web/panel_src.html](../../kaynak/founders-server/web/panel_src.html) |
| API yolları | [kaynak/founders-server/admin_server.py](../../kaynak/founders-server/admin_server.py) (`route_local_get`, `route_local_post`) |
| Testler | [test_v89.py](../../kaynak/founders-server/test_v89.py), [tests_js/localinv.test.js](../../kaynak/founders-server/tests_js/localinv.test.js), [tools/local_parity.py](../../kaynak/founders-server/tools/local_parity.py), [fixtures/local_vectors.json](../../kaynak/founders-server/fixtures/local_vectors.json), [tests_js/panel.test.js](../../kaynak/founders-server/tests_js/panel.test.js) |

Değişen eski dosyalar: `opsadmin.py` (2 yeni izin: local, local_owner), `admin_server.py` (local yolları, demo stok, panel yolu), `build_panel.py` (localinv.js gömülüyor), `web/panel_src.html` (menü + bölüm), `tests_js/panel.test.js`. Diğer modüller değişmedi.

Optik için inceleme önerisi:
1. `localinv.py` `_complete`: stok düşümü tek işlemde yapılır ve `on_hand>=qty` koşulu vardır. Ya tüm satırlar düşer ya hiçbiri.
2. `_sku`: Selfnamed reddi.
3. `_report`: Los Angeles günü ve iadenin iade tarihine yazılması.
4. Rol kontrolleri.
5. `web/localinv.js` ile Python arasındaki eşitlik (parity) testi.
