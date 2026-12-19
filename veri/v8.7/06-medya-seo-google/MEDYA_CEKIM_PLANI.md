# Fotoğraf ve video çekim planı (C04, C05, C06, B04)

- **Hedef:** 9 SKU × 8 = **72 fotoğraf yuvası**. 68'i uygulanabilir. 4 tanesi N/A, çünkü setlerde doku ve kullanım kareleri tekil ürünlerden gelir.
- **Hepsinin durumu "bekliyor".** Gerçek ve onaylı dosya gelene kadar hiçbiri tamamlanmış sayılmaz.
- **Ek medya:**
  - Hero: 1 yatay (16:9) ve 1 dikey (4:5).
  - 5 kısa video önerisi: doku, ritüel, set açılışı, Founders kart ışık geçişi, logo.
  - Logo ve kart çekimleri (kod alanı maskeli).
- **Tam liste:** `exports/medya/cekim-listesi.csv` ve `exports/medya/hero-video-kart.csv`. Aynı veri panelde **Media** bölümünde.

## Tekil ürün başına 8 kare
1. Ön
2. Arka (etiket okunur)
3. Kutu + şişe
4. Ambalaj detayı
5. Doku
6. Kullanım (eller)
7. Yaşam tarzı
8. Boy referansı

## Set başına
1. Ön
2. Gerçek içerik serimi
3. Açık kutu
4. Insert detayı
5. Kutu arkası
6. Hediye anı

Doku ve kullanım kareleri N/A. Gift Box'ın göz kremi içerdiği **varsayılmaz**.

## Teknik
- **Boyut:** 2000×2500 (4:5) veya 2000×2000.
- **Format:** web için AVIF + WebP (JPEG yedek). Mobilde görsel başına en fazla ~300 KB.
- **Yükleme:** width/height tanımlı, ekranın altındaki görseller lazy loading ile.
- **Alt metin:** ürün adı ve açı. Etki iddiası yazılmaz.

## Çekim kontrol listesi
- [ ] Yalnız nihai etiketli gerçek numuneler çekilir. Etiket, INCI veya etki hayal edilmez.
- [ ] Mockup "demo mockup" olarak işaretlenir ve canlı katalogda kullanılmaz.
- [ ] Yüz veya el modelinden yazılı izin alınır. Müzik ve video lisansları `MUZIK_LISANS_KAYDI` (V8.6) dosyasına eklenir.
- [ ] Renk kontrolü: Obsidian, Champagne Gold ve Soft Ivory. Renk kodlu nadirlik yok.
- [ ] Müşteri metninde 3D baskı, el yazısı not, elle paketleme veya ücretsiz kargo geçmez (F06). Malzeme ve zorunlu açıklamalar doğru kalır.
- [ ] Founders kartında gerçek aktivasyon kodu görünmez.
