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
TCMB Kurları - 04.12.2026 (Bülten 2026/229)

Kod   Birim    Döviz Alış  Döviz Satış Efektif Alış Efektif Satış  İsim
------------------------------------------------------------------------------------------
USD       1       42.5310      42.6077      42.5012       42.6716  ABD DOLARI
```

> Not: `Birim` sütununa dikkat edin. Örneğin JPY kuru 100 Yen içindir.

## Python içinden kullanım

```python
from datetime import date
import tcmb_kur

bulten = tcmb_kur.kurlari_getir()                  # bugün
usd = bulten.kurlar["USD"]
print(usd.doviz_satis)                              # Decimal('42.6077')

eski = tcmb_kur.kurlari_getir(date(2026, 1, 15))   # geçmiş tarih
```

## Veri kaynağı

- Bugün: `https://www.tcmb.gov.tr/kurlar/today.xml`
- Geçmiş: `https://www.tcmb.gov.tr/kurlar/YYYYAA/GGAAYYYY.xml`

## Testler

```bash
python -m unittest discover -s tests -t .
```
