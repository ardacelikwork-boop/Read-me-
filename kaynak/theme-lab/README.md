# Tema test ortamı (V9.1)

`kaynak/theme` dosyalarını yerelde gerçek şablonlarıyla çalıştırır. **Shopify değildir:** ödeme, uygulama, CDN ve Shopify'ın eklediği kodlar yoktur. Fiyatlar geçici, şişe görselleri üretilmiş test görselidir.

```bash
cd kaynak/theme-lab && npm install
mkdir -p tls && openssl req -x509 -newkey rsa:2048 -nodes -keyout tls/key.pem -out tls/cert.pem -days 30 -subj /CN=localhost
python3 make_images.py                                   # test görselleri (img/)
R=../../veri/v9.1/seo-google/yonlendirmeler.csv
./up.sh ../theme 9191                                    # V9.1, aramaya kapalı
./up.sh /tmp/theme-v90 9186                              # V9.0: git worktree ile kaynak/theme'in ilk sürümü
./up.sh ../theme 9192 --indexable 1 --redirects $R
./up.sh ../theme 9193 --indexable 1 --set ardora_schema_offers_live=true --set ardora_schema_shipping_rate='"6.95"' --set ardora_local_service_live=true
node v91.test.js sonuc.json                              # bütün testler (Playwright gerekir)
node inp.js 5                                            # tıklama gecikmesi ayrıntısı
./official.sh                                            # öncesi/sonrası Lighthouse, tek tek
node export-static.js https://localhost:9191 /tmp/magaza # statik önizleme
```
Playwright yolu test dosyalarının ilk satırlarındadır, kendi kurulumuna göre değiştir.
