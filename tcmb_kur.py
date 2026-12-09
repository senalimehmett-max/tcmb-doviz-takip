"""TCMB (Türkiye Cumhuriyet Merkez Bankası) günlük döviz kurlarını çeker.

Sadece standart kütüphane kullanır.

Kullanım:
    python tcmb_kur.py                     # bugünün kurları
    python tcmb_kur.py USD EUR             # sadece seçilen dövizler
    python tcmb_kur.py --tarih 2026-12-01  # geçmiş bir günün kurları
    python tcmb_kur.py --json              # JSON çıktı
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

BUGUN_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
ARSIV_URL = "https://www.tcmb.gov.tr/kurlar/{yilay}/{gunayyil}.xml"
ZAMAN_ASIMI = 15  # saniye


class KurHatasi(Exception):
    """Kurlar alınamadığında veya okunamadığında fırlatılır."""


@dataclass
class Kur:
    kod: str
    isim: str
    birim: int
    doviz_alis: Decimal | None
    doviz_satis: Decimal | None
    efektif_alis: Decimal | None
    efektif_satis: Decimal | None


@dataclass
class KurBulteni:
    tarih: date
    bulten_no: str
    kurlar: dict[str, Kur]


def _ondalik(metin: str | None) -> Decimal | None:
    """XML'deki sayı metnini Decimal'e çevirir; boşsa None döner."""
    if metin is None or not metin.strip():
        return None
    try:
        return Decimal(metin.strip())
    except InvalidOperation:
        return None


def xml_coz(xml_verisi: bytes | str) -> KurBulteni:
    """TCMB kur XML'ini KurBulteni nesnesine çevirir."""
    try:
        kok = ET.fromstring(xml_verisi)
    except ET.ParseError as hata:
        raise KurHatasi(f"XML okunamadı: {hata}") from hata

    try:
        tarih = datetime.strptime(kok.attrib["Tarih"], "%d.%m.%Y").date()
    except (KeyError, ValueError) as hata:
        raise KurHatasi("XML'de geçerli bir tarih bulunamadı") from hata

    kurlar: dict[str, Kur] = {}
    for doviz in kok.iter("Currency"):
        kod = doviz.attrib.get("CurrencyCode") or doviz.attrib.get("Kod")
        if not kod:
            continue
        kurlar[kod] = Kur(
            kod=kod,
            isim=(doviz.findtext("Isim") or "").strip(),
            birim=int(doviz.findtext("Unit") or 1),
            doviz_alis=_ondalik(doviz.findtext("ForexBuying")),
            doviz_satis=_ondalik(doviz.findtext("ForexSelling")),
            efektif_alis=_ondalik(doviz.findtext("BanknoteBuying")),
            efektif_satis=_ondalik(doviz.findtext("BanknoteSelling")),
        )

    return KurBulteni(tarih=tarih, bulten_no=kok.attrib.get("Bulten_No", ""), kurlar=kurlar)


def url_olustur(tarih: date | None = None) -> str:
    """Verilen tarih için TCMB XML adresini döner (None ise bugün)."""
    if tarih is None:
        return BUGUN_URL
    return ARSIV_URL.format(yilay=tarih.strftime("%Y%m"), gunayyil=tarih.strftime("%d%m%Y"))


def _indir(url: str) -> bytes:
    istek = urllib.request.Request(url, headers={"User-Agent": "tcmb-doviz-takip/1.0"})
    with urllib.request.urlopen(istek, timeout=ZAMAN_ASIMI) as yanit:
        return yanit.read()


def kurlari_getir(tarih: date | None = None, geri_gun: int = 7) -> KurBulteni:
    """Kurları TCMB'den çeker.

    Hafta sonu ve resmi tatillerde TCMB kur yayımlamaz (arşivde 404 döner).
    Bu durumda en fazla `geri_gun` gün geriye giderek son yayımlanan bülteni bulur.
    """
    if tarih is None:
        try:
            return xml_coz(_indir(BUGUN_URL))
        except urllib.error.URLError as hata:
            raise KurHatasi(f"TCMB'ye bağlanılamadı: {hata}") from hata

    for fark in range(geri_gun + 1):
        gun = tarih - timedelta(days=fark)
        try:
            return xml_coz(_indir(url_olustur(gun)))
        except urllib.error.HTTPError as hata:
            if hata.code == 404:
                continue  # o gün bülten yok, bir gün geri git
            raise KurHatasi(f"TCMB HTTP hatası {hata.code}: {url_olustur(gun)}") from hata
        except urllib.error.URLError as hata:
            raise KurHatasi(f"TCMB'ye bağlanılamadı: {hata}") from hata

    raise KurHatasi(f"{tarih:%d.%m.%Y} ve önceki {geri_gun} gün için kur bulunamadı")


def _bicimle(deger: Decimal | None) -> str:
    return "-" if deger is None else f"{deger:.4f}"


def tablo_yazdir(bulten: KurBulteni, kodlar: list[str] | None = None) -> str:
    """Kurları okunaklı bir tablo olarak döner."""
    satirlar = [
        f"TCMB Kurları - {bulten.tarih:%d.%m.%Y} (Bülten {bulten.bulten_no})",
        "",
        f"{'Kod':<5} {'Birim':>5}  {'Döviz Alış':>12} {'Döviz Satış':>12} "
        f"{'Efektif Alış':>12} {'Efektif Satış':>13}  İsim",
        "-" * 90,
    ]
    for kur in _secilenler(bulten, kodlar):
        satirlar.append(
            f"{kur.kod:<5} {kur.birim:>5}  {_bicimle(kur.doviz_alis):>12} "
            f"{_bicimle(kur.doviz_satis):>12} {_bicimle(kur.efektif_alis):>12} "
            f"{_bicimle(kur.efektif_satis):>13}  {kur.isim}"
        )
    return "\n".join(satirlar)


def json_yazdir(bulten: KurBulteni, kodlar: list[str] | None = None) -> str:
    veri = {
        "tarih": bulten.tarih.isoformat(),
        "bulten_no": bulten.bulten_no,
        "kurlar": [asdict(kur) for kur in _secilenler(bulten, kodlar)],
    }
    return json.dumps(veri, ensure_ascii=False, indent=2, default=str)


def _secilenler(bulten: KurBulteni, kodlar: list[str] | None) -> list[Kur]:
    if not kodlar:
        return list(bulten.kurlar.values())
    eksik = [k for k in kodlar if k not in bulten.kurlar]
    if eksik:
        raise KurHatasi(f"Bültende bulunmayan döviz kodu: {', '.join(eksik)}")
    return [bulten.kurlar[k] for k in kodlar]


def main(argv: list[str] | None = None) -> int:
    ayristirici = argparse.ArgumentParser(description="TCMB günlük döviz kurlarını gösterir.")
    ayristirici.add_argument("kodlar", nargs="*", metavar="KOD", help="Döviz kodları (ör. USD EUR)")
    ayristirici.add_argument(
        "--tarih", type=date.fromisoformat, help="Geçmiş tarih, YYYY-AA-GG biçiminde"
    )
    ayristirici.add_argument("--json", action="store_true", help="Çıktıyı JSON olarak ver")
    argumanlar = ayristirici.parse_args(argv)

    kodlar = [k.upper() for k in argumanlar.kodlar]
    try:
        bulten = kurlari_getir(argumanlar.tarih)
        cikti = json_yazdir(bulten, kodlar) if argumanlar.json else tablo_yazdir(bulten, kodlar)
    except KurHatasi as hata:
        print(f"Hata: {hata}", file=sys.stderr)
        return 1

    print(cikti)
    return 0


if __name__ == "__main__":
    sys.exit(main())
