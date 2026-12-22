# Arda'nın kararları ve açık riskler

Aşağıdaki değerler kodda **taslaktır**, onaylanmış iş kararı değildir.

| # | Karar | Önerim | Neyi durduruyor |
|---|---|---|---|
| K1 | İade maliyeti: birim satıldığı maliyetle döner, stok ağırlıklı ortalama | Muhasebeciye doğrulatın | Gerçek muhasebe kaydı |
| K2 | En fazla 24 saat veri kaybı, 4 saatte geri dönüş | Kabul | Yedek zamanlaması |
| K3 | Barındırma, TLS ve ikinci yedek konumu | Tek küçük sunucu; fiyat karşılaştırmasını ayrıca sunayım | Telefondan erişim, webhook, otomatik yedek |
| K4 | GitHub Actions testleri | Etkinleştir (gizli anahtar kullanmıyor) | Her commit'te otomatik test |
| K5 | Selfnamed'siz Shopify test mağazası | Optik denetiminden sonra aç | Gerçek webhook testi |
| K6 | Ayırma süresi 48 saat, oturum 30 dk / 12 saat, anahtar 90 gün | Kabul | |
| K7 | Elden satış puan ve Founders hakkı kazandırsın mı | Karar sizin | Ortak kimlik |
| K8 | Lot, son kullanma ve geri çağırma takibi | Gerçek satıştan önce ekle | Müşteriye gerçek ürün satışı |

## Açık riskler

| Risk | Önem | Kapanma koşulu |
|---|---|---|
| Gerçek Shopify, ödeme ve webhook hiç denenmedi | P0 | K3 + K5 |
| `L-` ürünün Selfnamed'e gitmediği kanıtlanmadı | P0 | Selfnamed yazılı cevabı ve kontrollü test |
| Barındırma, TLS, otomatik ve dış yedek, alarm yok | P0 | K3 |
| Owner ve üyelik verileri ortak kimlik kullanmıyor | P1 | K7 |
| Lot ve geri çağırma takibi yok | P1 | K8 |
| Gerçek fatura, komisyon ve ambalaj maliyeti girilmedi | P1 | Faturalar |
| CI etkin değil | P1 | K4 |
| Tek owner telefonunu ve kurtarma kodlarını kaybederse giriş yolu yok | P1 | İkinci owner veya acil durum prosedürü |
| Kişi adını bilen biri o hesabı 15 dakika kilitleyebilir | P2 | VPN veya IP sınırı |
| Ödeme almadan teslim edilen satış durumu yok | P2 | İhtiyaç olursa |
| Sayfa yenilenince işlem anahtarı kaybolur | P2 | Kılavuzdaki kontrol |
| Dört veritabanı aynı anda değil, birkaç saniye arayla yedeklenir | P2 | Ortak veritabanı |

## Lansman kapısı
- [x] Finansal tutarlılık, rezervasyon, tekrar koruması (yerel, Optik doğrulaması bekliyor)
- [x] Panel girişi ve yetkiler (yerel; TLS hariç)
- [ ] Kalıcılık, geri yükleme, cihazlar arası kullanım (yerelde test edildi, barındırma yok)
- [ ] Shopify test mağazasında uçtan uca test, Selfnamed'e sıfır gönderim
- [ ] Gerçek maliyetler ve onaylı ödül bütçesi
- [ ] CI ve bağımsız tarayıcı/güvenlik testi
- [ ] Optik son denetimi ve Arda'nın açık yayın onayı

**Karar: canlı yayın yok.**
