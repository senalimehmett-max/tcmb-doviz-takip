# tcmb-doviz-takip

TCMB (Türkiye Cumhuriyet Merkez Bankası) günlük döviz kurlarını çeken küçük bir Python programı.
Sadece standart kütüphane kullanır, kurulum gerektirmez (Python 3.10+).

## Kullanım

```bash
python tcmb_kur.py                     # bugünün tüm kurları
python tcmb_kur.py USD EUR GBP         # sadece seçilen dövizler
python tcmb_kur.py --tarih 2026-12-06  # geçmiş bir gün (hafta sonu/tatilse son iş gününe döner)
python tcmb_kur.py USD --json          # JSON çıktı
```

Örnek çıktı:

```
TCMB Kurları - 09.12.2026 (Bülten 2026/232)

Kod   Birim    Döviz Alış  Döviz Satış Efektif Alış Efektif Satış  İsim
------------------------------------------------------------------------------------------
USD       1       50.9776      51.0695      50.9419       51.1461  ABD DOLARI
JPY     100       31.5422      31.7510      31.4255       31.8717  JAPON YENİ
```

> Not: `Birim` sütununa dikkat edin. Örneğin JPY kuru 100 Yen içindir.

## Python içinden kullanım

```python
from datetime import date
import tcmb_kur

bulten = tcmb_kur.kurlari_getir()                  # bugün
usd = bulten.kurlar["USD"]
print(usd.doviz_satis)                              # ör. Decimal('51.0695')

eski = tcmb_kur.kurlari_getir(date(2026, 1, 15))   # geçmiş tarih
```

## Veri kaynağı

- Bugün: `https://www.tcmb.gov.tr/kurlar/today.xml`
- Geçmiş: `https://www.tcmb.gov.tr/kurlar/YYYYAA/GGAAYYYY.xml`

## Testler

```bash
python -m unittest discover -s tests -t .
```
