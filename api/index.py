"""Vercel için web sürümü: TCMB Dolar, Euro ve Sterlin kurlarını bir sayfada gösterir.

Adresler:
    /             HTML sayfa (tablo, değişim, %1 uyarıları)
    /?format=json JSON
    /?format=csv  CSV dosyası indir

Vercel'de dosya sistemi kalıcı olmadığı için CSV'ye kayıt yapılmaz; bunun yerine günün
kurları CSV olarak indirilebilir. Hesaplamalar tcmb_kur.py'deki fonksiyonlarla yapılır.
"""

from __future__ import annotations

import csv
import html
import io
import json
import sys
import traceback
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tcmb_kur  # noqa: E402
from tcmb_kur import Degisim, KurHatasi  # noqa: E402

# Sunucusuz fonksiyonun süre sınırı kısa olduğu için terminal sürümünden daha az denenir.
DENEME = 2

# Vercel CDN sayfayı 10 dk saklar; TCMB'ye ulaşılamazsa 1 gün boyunca son başarılı sayfayı gösterir.
ONBELLEK = "public, s-maxage=600, stale-while-revalidate=3600, stale-if-error=86400"


def degisimleri_getir() -> tuple[list[Degisim], str | None]:
    """Günün kurlarını ve önceki iş gününe göre değişimleri döner.

    Önceki gün alınamazsa değişimsiz devam eder ve nedenini ikinci değer olarak döner.
    """
    kurlar = tcmb_kur.xml_coz(tcmb_kur.xml_indir(tcmb_kur.TCMB_URL, DENEME))
    try:
        onceki = {k.kod: k for k in tcmb_kur.onceki_bulten(kurlar[0].tarih, deneme=DENEME)}
        not_ = None
    except KurHatasi as hata:
        onceki, not_ = {}, f"Önceki günün kurları alınamadı, değişim hesaplanamadı ({hata})."
    return [Degisim(k, onceki.get(k.kod)) for k in kurlar], not_


def json_cikti(degisimler: list[Degisim], not_: str | None) -> str:
    veri = {
        "tarih": degisimler[0].kur.tarih.isoformat(),
        "kurlar": [{
            "kod": d.kur.kod,
            "isim": d.kur.isim,
            "alis": str(d.kur.alis),
            "satis": str(d.kur.satis),
            "onceki_tarih": d.onceki.tarih.isoformat() if d.onceki else None,
            "onceki_satis": str(d.onceki.satis) if d.onceki else None,
            "degisim_yuzde": None if d.yuzde is None else f"{d.yuzde:.2f}",
        } for d in degisimler],
        "uyarilar": tcmb_kur.uyarilar(degisimler),
        "not": not_,
    }
    return json.dumps(veri, ensure_ascii=False, indent=2)


def csv_cikti(degisimler: list[Degisim]) -> str:
    tampon = io.StringIO()
    yazici = csv.writer(tampon)
    yazici.writerow(tcmb_kur.CSV_BASLIKLARI)
    for d in degisimler:
        k = d.kur
        yazici.writerow([k.tarih.isoformat(), k.kod, k.isim, k.alis, k.satis])
    return "﻿" + tampon.getvalue()  # BOM: Excel Türkçe karakterleri doğru göstersin


SAYFA = """<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TCMB Döviz Kurları</title>
<style>
  body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; max-width: 640px;
         margin: 2rem auto; padding: 0 1rem; color: #1f2328; }}
  h1 {{ font-size: 1.4rem; margin-bottom: .25rem; }}
  .alt {{ color: #59636e; margin-top: 0; }}
  table {{ width: 100%; border-collapse: collapse; margin: 1rem 0; }}
  th, td {{ padding: .55rem .5rem; border-bottom: 1px solid #d1d9e0; text-align: right; }}
  th:first-child, td:first-child {{ text-align: left; }}
  td {{ font-variant-numeric: tabular-nums; }}
  .artis {{ color: #1a7f37; }} .dusus {{ color: #cf222e; }}
  .uyari {{ background: #fff8c5; border: 1px solid #d4a72c; border-radius: 6px;
            padding: .6rem .8rem; margin: .5rem 0; }}
  .hata {{ background: #ffebe9; border: 1px solid #cf222e; border-radius: 6px; padding: .8rem; }}
  .not {{ color: #59636e; font-size: .9rem; }}
  a {{ color: #0969da; }}
</style>
</head>
<body>
{icerik}
</body>
</html>
"""


def html_cikti(degisimler: list[Degisim], not_: str | None) -> str:
    tarih = degisimler[0].kur.tarih
    onceki_tarihler = sorted({d.onceki.tarih for d in degisimler if d.onceki})
    parcalar = [f"<h1>TCMB Döviz Kurları - {tarih:%d.%m.%Y}</h1>"]
    if onceki_tarihler:
        tarihler = ", ".join(f"{t:%d.%m.%Y}" for t in onceki_tarihler)
        parcalar.append(f'<p class="alt">Değişim: {tarihler} satış kuruna göre</p>')

    satirlar = []
    for d in degisimler:
        if d.yuzde is None:
            degisim = "-"
        else:
            sinif = "artis" if d.yuzde > 0 else "dusus" if d.yuzde < 0 else ""
            degisim = f'<span class="{sinif}">{d.yuzde:+.2f}%</span>'
        satirlar.append(
            f"<tr><td>{html.escape(d.kur.isim)} ({d.kur.kod})</td>"
            f"<td>{d.kur.alis:.4f}</td><td>{d.kur.satis:.4f}</td><td>{degisim}</td></tr>"
        )
    parcalar.append(
        "<table><thead><tr><th>Döviz</th><th>Alış</th><th>Satış</th><th>Değişim</th></tr></thead>"
        f"<tbody>{''.join(satirlar)}</tbody></table>"
    )
    parcalar += [f'<div class="uyari">{html.escape(m)}</div>' for m in tcmb_kur.uyarilar(degisimler)]
    if not_:
        parcalar.append(f'<p class="not">{html.escape(not_)}</p>')
    parcalar.append('<p><a href="?format=csv">CSV indir</a> · <a href="?format=json">JSON</a></p>')
    parcalar.append('<p class="not">Kaynak: Türkiye Cumhuriyet Merkez Bankası. '
                    "Kurlar iş günlerinde 15:30 civarında güncellenir.</p>")
    return SAYFA.format(icerik="\n".join(parcalar))


def hata_html(mesaj: str) -> str:
    return SAYFA.format(icerik=(
        "<h1>TCMB Döviz Kurları</h1>"
        f'<div class="hata"><strong>Kurlar alınamadı.</strong><br>{html.escape(mesaj)}</div>'
        '<p class="not">Birkaç dakika sonra sayfayı yenileyin.</p>'
    ))


def _hata_yaniti(bicim: str, durum: int, mesaj: str) -> tuple[int, str, str, dict[str, str]]:
    basliklar = {"Cache-Control": "no-store"}  # hata sayfası önbelleğe alınmaz
    if bicim == "json":
        return durum, "application/json; charset=utf-8", json.dumps({"hata": mesaj}, ensure_ascii=False), basliklar
    return durum, "text/html; charset=utf-8", hata_html(mesaj), basliklar


def yanit_olustur(sorgu: str) -> tuple[int, str, str, dict[str, str]]:
    """(durum kodu, içerik türü, gövde, ek başlıklar) döner. Testlerde de kullanılır."""
    bicim = parse_qs(sorgu).get("format", ["html"])[0].lower()
    try:
        degisimler, not_ = degisimleri_getir()
    except KurHatasi as hata:
        return _hata_yaniti(bicim, 502, str(hata))

    basliklar = {"Cache-Control": ONBELLEK}
    if bicim == "json":
        return 200, "application/json; charset=utf-8", json_cikti(degisimler, not_), basliklar
    if bicim == "csv":
        dosya = f"kurlar-{degisimler[0].kur.tarih.isoformat()}.csv"
        basliklar["Content-Disposition"] = f'attachment; filename="{dosya}"'
        return 200, "text/csv; charset=utf-8", csv_cikti(degisimler), basliklar
    return 200, "text/html; charset=utf-8", html_cikti(degisimler, not_), basliklar


def istek_isle(yol: str) -> tuple[int, str, str, dict[str, str]]:
    """Her isteğin giriş noktası; beklenmeyen hiçbir hata Vercel'in çökme sayfasına düşmez."""
    adres = urlparse(yol)
    if adres.path in ("/favicon.ico", "/favicon.png", "/robots.txt"):
        return 204, "text/plain; charset=utf-8", "", {"Cache-Control": "public, max-age=86400"}
    try:
        return yanit_olustur(adres.query)
    except Exception:  # noqa: BLE001 - kullanıcıya teknik hata göstermemek için
        traceback.print_exc()  # Vercel "Logs" ekranında görünür
        bicim = parse_qs(adres.query).get("format", ["html"])[0].lower()
        return _hata_yaniti(bicim, 500, "Beklenmeyen bir sorun oluştu.")


class handler(BaseHTTPRequestHandler):  # Vercel bu sınıf adını arar
    def _gonder(self, govde_yaz: bool) -> None:
        durum, tur, govde, basliklar = istek_isle(self.path)
        veri = govde.encode("utf-8")
        self.send_response(durum)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(len(veri)))
        for ad, deger in basliklar.items():
            self.send_header(ad, deger)
        self.end_headers()
        if govde_yaz:
            self.wfile.write(veri)

    def do_GET(self):
        self._gonder(govde_yaz=True)

    def do_HEAD(self):  # site izleme servisleri HEAD isteği atar
        self._gonder(govde_yaz=False)
