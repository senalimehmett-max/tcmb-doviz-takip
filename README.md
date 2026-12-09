# tcmb-doviz-takip

TCMB'nin günlük kurlarından **Dolar (USD), Euro (EUR) ve İngiliz Sterlini (GBP)** alış/satış
kurlarını çeken, CSV'ye kaydeden ve büyük değişimlerde uyarı veren Python programı.
Sadece standart kütüphane kullanır, kurulum gerektirmez (Python 3.10+).

Veri kaynağı:
- Günün kurları: `https://www.tcmb.gov.tr/kurlar/today.xml`
- Önceki iş günü (değişim için): `https://www.tcmb.gov.tr/kurlar/YYYYAA/GGAAYYYY.xml`

Projenin sade bir özeti için: [PROJE-OZETI.md](PROJE-OZETI.md)

## Kullanım

```bash
python tcmb_kur.py
python tcmb_kur.py --csv kayitlar/kurlar.csv   # farklı CSV dosyası
python tcmb_kur.py --esik 0.5                  # uyarı eşiği %0.5
```

Örnek çıktı:

```
TCMB Döviz Kurları - 09.12.2026
Değişim: 08.12.2026 satış kuruna göre

Döviz                          Alış      Satış   Değişim
--------------------------------------------------------
ABD DOLARI (USD)            50.9776    51.0695    +0.53%
EURO (EUR)                  55.3863    55.4861    +2.00%
İNGİLİZ STERLİNİ (GBP)      66.2748    66.6203    +0.00%

UYARI: EURO (EUR) satış kuru %2.00 arttı (54.4000 → 55.4861, önceki kayıt 08.12.2026)
3 kayıt kurlar.csv dosyasına eklendi.
```

## Nasıl çalışır

- **Kurlar:** Döviz alış (`ForexBuying`) ve döviz satış (`ForexSelling`) kurları kullanılır.
- **CSV:** Her çalıştırmada `kurlar.csv` dosyasına `tarih,kod,isim,alis,satis` satırları eklenir.
  Aynı günün kurları zaten kayıtlıysa tekrar yazılmaz; günde birkaç kez çalıştırmak sorun olmaz.
  Dosya UTF-8 (BOM'lu) yazılır, Excel Türkçe karakterleri doğru gösterir.
- **%1 uyarısı:** Bugünkü satış kuru, bir önceki iş gününün satış kuruyla karşılaştırılır.
  Değişim %1'den fazlaysa (artış veya düşüş) uyarı verilir. Önceki günün kurları TCMB arşivinden
  çekildiği için değişim ilk çalıştırmadan itibaren görünür. Hafta sonu ve tatil günleri (arşivde
  bülten yok, HTTP 404) atlanarak en fazla 10 gün geriye gidilir. Arşive ulaşılamazsa CSV'deki
  son kayıt kullanılır ve bu durum ekrana yazılır.
- **Bağlantı hataları:** İnternet yokken, zaman aşımında, bağlantı koptuğunda veya TCMB sunucu
  hatası (5xx) verdiğinde program 2 ve 4 saniye bekleyerek toplam 3 kez dener; olmazsa anlaşılır
  bir hata mesajı yazar ve 1 koduyla çıkar. CSV dosyası Excel'de açık olduğu için yazılamazsa
  bu da ayrıca bildirilir.

## Her gün otomatik çalıştırma

TCMB kurları iş günlerinde 15:30 civarında yayımlar. Örneğin Linux/macOS'ta `crontab -e` ile:

```
45 15 * * 1-5  cd /yol/tcmb-doviz-takip && python3 tcmb_kur.py >> kur.log 2>&1
```

Windows'ta aynı komut Görev Zamanlayıcı ile ayarlanabilir.

## Web sürümü (Vercel)

`api/index.py` aynı kurları bir web sayfasında gösterir; `vercel.json` tüm adresleri bu sayfaya yönlendirir.

| Adres | İçerik |
|---|---|
| `/` | Kur tablosu, değişim ve %1 uyarıları |
| `/?format=json` | JSON |
| `/?format=csv` | Günün kurlarını CSV olarak indir |

Vercel'de dosyalar kalıcı saklanmadığı için web sürümü CSV'ye kayıt yapmaz; kalıcı kayıt için
terminal sürümü kullanılır. Sayfa Vercel önbelleğinde 10 dakika tutulur, böylece her ziyarette
TCMB'ye istek atılmaz.

Yerelde denemek için: `vercel dev` (Vercel CLI) ya da

```bash
python -c "from http.server import HTTPServer; from api.index import handler; HTTPServer(('127.0.0.1', 8000), handler).serve_forever()"
```

## Testler

```bash
python -m unittest discover -s tests -t .
```
