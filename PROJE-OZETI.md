# TCMB Döviz Takip – Proje Özeti

**Tarih:** 09.12.2026
**Canlı site:** https://tcmb-doviz-takip.vercel.app
**GitHub:** https://github.com/senalimehmett-max/tcmb-doviz-takip

---

## 1. Ne yaptık?

Merkez Bankası'nın (TCMB) günlük kurlarından **Dolar, Euro ve Sterlin** kurlarını alan bir Python programı yazdık. Programın iki hali var:

- **Terminal sürümü:** Bilgisayarda `python tcmb_kur.py` komutuyla çalışır.
- **Web sürümü:** Vercel'de yayında, linke tıklayan herkes kurları görür.

## 2. Program ne yapıyor?

| İstek | Durum |
|---|---|
| Dolar, Euro, Sterlin verilerini TCMB'den al | Tamam |
| Alış ve satış kurlarını ekranda göster | Tamam |
| Verileri CSV dosyasına kaydet | Tamam (aynı gün tekrar yazılmaz, Excel'de açılır) |
| İnternet bağlantısı hatalarını yönet | Tamam (3 kez dener, anlaşılır hata mesajı verir) |
| %1'den fazla değişimde uyarı ver | Tamam (bir önceki iş gününe göre) |

**Veri kaynağı:**
- Günün kurları: `https://www.tcmb.gov.tr/kurlar/today.xml`
- Önceki gün (değişim hesabı için): TCMB arşivi. Hafta sonu ve tatiller otomatik atlanır.

## 3. Nasıl kullanılır?

**Web:** https://tcmb-doviz-takip.vercel.app adresini açmak yeterli.
- Sayfanın altında **CSV indir** ve **JSON** bağlantıları var.

**Terminal:**
```
python tcmb_kur.py               # kurları göster ve kurlar.csv'ye kaydet
python tcmb_kur.py --esik 0.5    # uyarı eşiğini %0.5 yap
```

## 4. Web sitesi (Vercel)

- **İlk sorun:** Site 404 veriyordu. Program terminal programı olduğu için web sayfası yoktu. Web sürümünü ekleyerek çözdük.
- **Hata vermemesi için:**
  - TCMB'ye ulaşılamazsa çökme yerine anlaşılır bir mesaj çıkıyor.
  - TCMB çökse bile son başarılı sayfa 1 gün boyunca gösteriliyor.
- **Hız:**

| | Önce | Şimdi |
|---|---|---|
| İlk açılış | ~7 sn | ~3,5 sn |
| Sonraki açılışlar | 0,2 sn | 0,2 sn |
| 10 dk sonraki açılış | ~7 sn | Anında |

- Hızlandırmak için yaptıklarımız:
  - İstekleri sırayla değil aynı anda atıyoruz.
  - Sunucu ABD'den Frankfurt'a taşındı.
  - Önbellek 1 güne uzatıldı.
- Kalan ~3 saniye TCMB'nin cevap süresinden kaynaklanıyor. Bu bekleme sadece uzun süre açılmayan sayfanın ilk açılışında yaşanıyor.

## 5. GitHub ve güvenlik

- Kod GitHub'da, `main` dalında. İki PR açılıp birleştirildi:
  - **PR #1:** Program ve web sürümü.
  - **PR #2:** Hızlandırma.
- **Otomatik testler:** 46 test var. Her değişiklikte Python 3.10, 3.12 ve 3.13 ile kendiliğinden çalışıyor.
- **Koruma kuralı:**
  - Testler geçmeden `main`'e birleştirme yapılamıyor. Kural depo sahibi dahil herkes için geçerli.
  - `main` dalı silinemez, geçmişi zorla değiştirilemez.
- **Yayın akışı:** `main`'e giren her değişiklik Vercel'de otomatik yayına alınıyor. Testler geçmeden `main`'e bir şey girmediği için site bozuk kodla yayına çıkmaz.
- Depo herkese açık (public) yapıldı. Kodda şifre veya anahtar yok. Commit geçmişinde e-posta adresi görünüyor.

## 6. Bilinmesi gerekenler

- **Patrona göstermeden önce linki bir kez kendiniz açın.** Böylece patron ilk açılış beklemesini görmez.
- **Kurlar ne zaman güncellenir?** TCMB kurları iş günlerinde 15:30 civarında günceller. Sayfanın üstündeki tarih hangi günün kurları olduğunu gösterir.
- **Değişim hangi kura göre?** Satış kurunun bir önceki iş gününe göre değişimi.
- **Web sürümünde kayıt:** Vercel dosya saklamadığı için web sürümü CSV'ye kayıt yapmaz. Kalıcı günlük kayıt için terminal sürümü kullanılır.

## 7. Dosyalar

| Dosya | Ne işe yarar |
|---|---|
| `tcmb_kur.py` | Ana program (terminal sürümü) |
| `api/index.py` | Web sürümü (Vercel) |
| `vercel.json` | Vercel ayarları (Frankfurt bölgesi, yönlendirme) |
| `tests/` | Otomatik testler |
| `.github/workflows/test.yml` | GitHub'da otomatik test çalıştırma |
| `README.md` | Kullanım kılavuzu |
