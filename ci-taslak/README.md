# CI taslağı (etkin değil)

Bu klasördeki iş akışı **çalışmıyor**. GitHub Actions yalnızca `.github/workflows/` altındaki dosyaları çalıştırır; bu dosya oraya bilerek konmadı.

## İçerik
- `ardora-tests.yml`: GitHub Actions iş akışı taslağı.
- `run-tests.sh`: Testleri çalıştıran betik. Yerelde de aynı şekilde çalışır:
  ```
  PW_PATH=<playwright yolu> AXE_PATH=<axe-core yolu> bash ci-taslak/run-tests.sh kaynak/founders-server test-ciktisi
  ```

## Ne yapar
V9.1 ile güncellendi: Python unittest (tümü), Local Inventory Python = JS eşitliği, profit.js, analytics, panel Playwright + axe (tüm ihlal seviyeleri), Optik F01-F08 tekrar betiği, yedekten dönme provası, felaket senaryoları, Selfnamed yönlendirme simülasyonu, Bandit (üretim + tools ayrı). Biri başarısız olsa da hepsini çalıştırır; sonuçta biri bile başarısızsa iş kırmızı olur. Ham çıktılar ve `OZET.md` / `ozet.json` 30 gün saklanan artefakt olarak yüklenir.

## Güvenlik
- Yalnız okuma izni (`contents: read`), gizli anahtar yok, dış servise veri yok.
- Eylemler commit SHA ile sabit. Araçlar sabit sürümle kurulur.
- Herkese açık depoda standart runner ücretsiz (docs.github.com, 19.12.2026).

## Etkinleştirme (yalnız Arda'nın onayıyla)
1. GitHub'da depo > Add file > Create new file: `.github/workflows/ardora-tests.yml`.
2. Bu klasördeki `ardora-tests.yml` içeriğini yapıştırıp ilk iki yorum satırını silin, commit edin.
3. Actions sekmesinde "ardora-tests" > "Run workflow" ile elle bir kez çalıştırın.
4. Geri almak için dosyayı silmek yeterli.

Aynı adımları Claude da yapabilir; bu oturumun GitHub erişimi `.github/workflows/` için ayrıca `workflow` yetkisi isteyebilir.
