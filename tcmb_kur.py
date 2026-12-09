"""TCMB'den Dolar, Euro ve Sterlin kurlarını çeker.

- Alış ve satış kurlarını ekranda gösterir.
- Verileri CSV dosyasına kaydeder (aynı günü iki kez yazmaz).
- İnternet bağlantısı hatalarında tekrar dener ve anlaşılır mesaj verir.
- Bir önceki iş gününe göre %1'den fazla değişimde uyarı verir. Önceki günün kurları
  TCMB arşivinden alınır; arşive ulaşılamazsa CSV'deki son kayıt kullanılır.

Sadece standart kütüphane kullanır.

Kullanım:
    python tcmb_kur.py
    python tcmb_kur.py --csv kayitlar/kurlar.csv --esik 0.5
"""

from __future__ import annotations

import argparse
import csv
import http.client
import socket
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

TCMB_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
ARSIV_URL = "https://www.tcmb.gov.tr/kurlar/{yilay}/{gunayyil}.xml"
GERI_GUN = 10  # bayram tatilleri 9 güne kadar uzayabiliyor
DOVIZLER = ("USD", "EUR", "GBP")
CSV_DOSYASI = Path("kurlar.csv")
CSV_BASLIKLARI = ["tarih", "kod", "isim", "alis", "satis"]
UYARI_ESIGI = Decimal("1")  # yüzde
ZAMAN_ASIMI = 10  # saniye
DENEME_SAYISI = 3
BEKLEME = 2  # saniye; her başarısız denemede iki katına çıkar


class KurHatasi(Exception):
    """Kurlar alınamadığında, okunamadığında veya kaydedilemediğinde fırlatılır."""


class BultenYok(KurHatasi):
    """İstenen gün için TCMB bülten yayımlamamış (hafta sonu, tatil): HTTP 404."""


@dataclass(frozen=True)
class Kur:
    tarih: date
    kod: str
    isim: str
    alis: Decimal
    satis: Decimal


@dataclass(frozen=True)
class Degisim:
    kur: Kur
    onceki: Kur | None

    @property
    def yuzde(self) -> Decimal | None:
        """Satış kurundaki yüzde değişim; önceki kayıt yoksa None."""
        if self.onceki is None or self.onceki.satis == 0:
            return None
        return (self.kur.satis - self.onceki.satis) / self.onceki.satis * 100


# ---------------------------------------------------------------- İndirme


def _baglanti_mesaji(neden: object) -> str:
    if isinstance(neden, socket.gaierror):
        return "İnternet bağlantısı yok veya TCMB adresi çözümlenemedi"
    if isinstance(neden, TimeoutError):
        return f"TCMB {ZAMAN_ASIMI} saniye içinde yanıt vermedi"
    if isinstance(neden, ConnectionRefusedError):
        return "TCMB sunucusu bağlantıyı reddetti"
    return f"TCMB'ye bağlanılamadı ({neden})"


def xml_indir(url: str = TCMB_URL, deneme: int = DENEME_SAYISI) -> bytes:
    """XML'i indirir; geçici ağ hatalarında bekleyerek tekrar dener."""
    son_hata = ""
    for sira in range(1, deneme + 1):
        try:
            istek = urllib.request.Request(url, headers={"User-Agent": "tcmb-doviz-takip/1.0"})
            with urllib.request.urlopen(istek, timeout=ZAMAN_ASIMI) as yanit:
                return yanit.read()
        except urllib.error.HTTPError as hata:
            if hata.code == 404:
                raise BultenYok(f"Bülten bulunamadı: {url}") from hata
            if hata.code < 500:  # 4xx: tekrar denemek işe yaramaz
                raise KurHatasi(f"TCMB isteği reddetti (HTTP {hata.code})") from hata
            son_hata = f"TCMB sunucu hatası (HTTP {hata.code})"
        except urllib.error.URLError as hata:
            son_hata = _baglanti_mesaji(hata.reason)
        except TimeoutError:
            son_hata = _baglanti_mesaji(TimeoutError())
        except (OSError, http.client.HTTPException) as hata:
            son_hata = f"Bağlantı yarıda kesildi ({hata.__class__.__name__})"

        if sira < deneme:
            bekle = BEKLEME * 2 ** (sira - 1)
            print(f"{son_hata}. {bekle} sn sonra tekrar denenecek ({sira}/{deneme})...",
                  file=sys.stderr)
            time.sleep(bekle)

    raise KurHatasi(f"{son_hata}. {deneme} deneme de başarısız oldu.")


# ---------------------------------------------------------------- XML


def _ondalik(metin: str | None, kod: str, alan: str) -> Decimal:
    try:
        return Decimal((metin or "").strip())
    except InvalidOperation as hata:
        raise KurHatasi(f"{kod} için {alan} değeri okunamadı: {metin!r}") from hata


def xml_coz(veri: bytes | str, kodlar: tuple[str, ...] = DOVIZLER) -> list[Kur]:
    """TCMB XML'inden istenen dövizlerin döviz alış/satış kurlarını çıkarır."""
    try:
        kok = ET.fromstring(veri)
    except ET.ParseError as hata:
        raise KurHatasi(f"TCMB'den gelen veri okunamadı: {hata}") from hata

    try:
        tarih = datetime.strptime(kok.attrib["Tarih"], "%d.%m.%Y").date()
    except (KeyError, ValueError) as hata:
        raise KurHatasi("TCMB verisinde geçerli bir tarih yok") from hata

    bulunan = {d.attrib.get("CurrencyCode") or d.attrib.get("Kod"): d for d in kok.iter("Currency")}
    kurlar = []
    for kod in kodlar:
        doviz = bulunan.get(kod)
        if doviz is None:
            raise KurHatasi(f"TCMB verisinde {kod} bulunamadı")
        kurlar.append(Kur(
            tarih=tarih,
            kod=kod,
            isim=(doviz.findtext("Isim") or kod).strip(),
            alis=_ondalik(doviz.findtext("ForexBuying"), kod, "alış"),
            satis=_ondalik(doviz.findtext("ForexSelling"), kod, "satış"),
        ))
    return kurlar


# ---------------------------------------------------------------- Arşiv


def arsiv_url(gun: date) -> str:
    return ARSIV_URL.format(yilay=gun.strftime("%Y%m"), gunayyil=gun.strftime("%d%m%Y"))


def onceki_bulten(tarih: date, geri_gun: int = GERI_GUN, deneme: int = DENEME_SAYISI) -> list[Kur]:
    """Verilen tarihten önceki son iş gününün kurlarını TCMB arşivinden çeker.

    Hafta sonu ve tatillerde bülten yoktur (404); o günler atlanır.
    """
    for fark in range(1, geri_gun + 1):
        try:
            return xml_coz(xml_indir(arsiv_url(tarih - timedelta(days=fark)), deneme))
        except BultenYok:
            continue
    raise KurHatasi(f"{tarih:%d.%m.%Y} öncesindeki {geri_gun} günde arşivde bülten bulunamadı")


# ---------------------------------------------------------------- CSV


def csv_oku(yol: Path) -> list[Kur]:
    """CSV'deki kayıtları okur; dosya yoksa boş liste döner, bozuk satırları atlar."""
    if not yol.exists():
        return []
    kayitlar = []
    try:
        with yol.open(newline="", encoding="utf-8-sig") as dosya:
            for satir in csv.DictReader(dosya):
                try:
                    kayitlar.append(Kur(
                        tarih=date.fromisoformat(satir["tarih"]),
                        kod=satir["kod"],
                        isim=satir["isim"],
                        alis=Decimal(satir["alis"]),
                        satis=Decimal(satir["satis"]),
                    ))
                except (KeyError, TypeError, ValueError, InvalidOperation):
                    continue
    except OSError as hata:
        raise KurHatasi(f"CSV dosyası okunamadı ({yol}): {hata}") from hata
    return kayitlar


def onceki_kurlar(kayitlar: list[Kur], tarih: date) -> dict[str, Kur]:
    """Her döviz için verilen tarihten önceki en son kaydı döner."""
    sonuc: dict[str, Kur] = {}
    for kayit in kayitlar:
        if kayit.tarih < tarih and (kayit.kod not in sonuc or kayit.tarih > sonuc[kayit.kod].tarih):
            sonuc[kayit.kod] = kayit
    return sonuc


def csv_kaydet(yol: Path, kurlar: list[Kur], mevcut: list[Kur]) -> int:
    """Daha önce kaydedilmemiş kurları CSV'ye ekler; eklenen satır sayısını döner."""
    kayitli = {(k.tarih, k.kod) for k in mevcut}
    yeniler = [k for k in kurlar if (k.tarih, k.kod) not in kayitli]
    if not yeniler:
        return 0

    yeni_dosya = not yol.exists() or yol.stat().st_size == 0
    try:
        yol.parent.mkdir(parents=True, exist_ok=True)
        with yol.open("a", newline="", encoding="utf-8-sig" if yeni_dosya else "utf-8") as dosya:
            yazici = csv.writer(dosya)
            if yeni_dosya:
                yazici.writerow(CSV_BASLIKLARI)
            for k in yeniler:
                yazici.writerow([k.tarih.isoformat(), k.kod, k.isim, k.alis, k.satis])
    except OSError as hata:
        raise KurHatasi(f"CSV dosyasına yazılamadı ({yol}): {hata}. "
                        "Dosya başka bir programda (ör. Excel) açık olabilir.") from hata
    return len(yeniler)


# ---------------------------------------------------------------- Ekran


def tablo(degisimler: list[Degisim]) -> str:
    tarih = degisimler[0].kur.tarih
    onceki_tarihler = sorted({d.onceki.tarih for d in degisimler if d.onceki})
    satirlar = [f"TCMB Döviz Kurları - {tarih:%d.%m.%Y}"]
    if onceki_tarihler:
        karsilastirma = ", ".join(f"{t:%d.%m.%Y}" for t in onceki_tarihler)
        satirlar.append(f"Değişim: {karsilastirma} satış kuruna göre")
    satirlar += [
        "",
        f"{'Döviz':<24} {'Alış':>10} {'Satış':>10} {'Değişim':>9}",
        "-" * 56,
    ]
    for d in degisimler:
        degisim = "-" if d.yuzde is None else f"{d.yuzde:+.2f}%"
        satirlar.append(f"{d.kur.isim + ' (' + d.kur.kod + ')':<24} "
                        f"{d.kur.alis:>10.4f} {d.kur.satis:>10.4f} {degisim:>9}")
    return "\n".join(satirlar)


def uyarilar(degisimler: list[Degisim], esik: Decimal = UYARI_ESIGI) -> list[str]:
    mesajlar = []
    for d in degisimler:
        if d.yuzde is not None and abs(d.yuzde) > esik:
            yon = "arttı" if d.yuzde > 0 else "düştü"
            mesajlar.append(
                f"UYARI: {d.kur.isim} ({d.kur.kod}) satış kuru %{abs(d.yuzde):.2f} {yon} "
                f"({d.onceki.satis} → {d.kur.satis}, önceki kayıt {d.onceki.tarih:%d.%m.%Y})"
            )
    return mesajlar


# ---------------------------------------------------------------- Program


def main(argv: list[str] | None = None) -> int:
    ayristirici = argparse.ArgumentParser(description="TCMB Dolar, Euro ve Sterlin kurlarını gösterir ve kaydeder.")
    ayristirici.add_argument("--csv", type=Path, default=CSV_DOSYASI,
                             help=f"Kayıt dosyası (varsayılan: {CSV_DOSYASI})")
    ayristirici.add_argument("--esik", type=Decimal, default=UYARI_ESIGI,
                             help=f"Uyarı eşiği, yüzde (varsayılan: {UYARI_ESIGI})")
    argumanlar = ayristirici.parse_args(argv)

    try:
        kurlar = xml_coz(xml_indir())
        mevcut = csv_oku(argumanlar.csv)
    except KurHatasi as hata:
        print(f"Hata: {hata}", file=sys.stderr)
        return 1

    try:
        onceki = {k.kod: k for k in onceki_bulten(kurlar[0].tarih)}
    except KurHatasi as hata:
        print(f"Uyarı: Önceki günün kurları TCMB arşivinden alınamadı ({hata}). "
              "CSV'deki son kayıt kullanılıyor.", file=sys.stderr)
        onceki = onceki_kurlar(mevcut, kurlar[0].tarih)
    degisimler = [Degisim(k, onceki.get(k.kod)) for k in kurlar]

    print(tablo(degisimler))
    print()
    for mesaj in uyarilar(degisimler, argumanlar.esik):
        print(mesaj)
    if not onceki:
        print("Not: Karşılaştırılacak önceki gün kuru bulunamadı; değişim hesaplanamadı.")

    try:
        eklenen = csv_kaydet(argumanlar.csv, kurlar, mevcut)
    except KurHatasi as hata:
        print(f"Hata: {hata}", file=sys.stderr)
        return 1

    if eklenen:
        print(f"{eklenen} kayıt {argumanlar.csv} dosyasına eklendi.")
    else:
        print(f"Bu günün kurları {argumanlar.csv} dosyasında zaten kayıtlı.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
