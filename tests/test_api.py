import json
import threading
import unittest
import urllib.request
from http.server import HTTPServer
from datetime import date
from unittest import mock

import tcmb_kur
from api import index
from tests.test_tcmb_kur import DUNKU_XML, ORNEK_XML


def tcmb(url=tcmb_kur.TCMB_URL, deneme=None):
    if url == tcmb_kur.TCMB_URL:
        return ORNEK_XML
    if url == tcmb_kur.arsiv_url(date(2026, 12, 3)):
        return DUNKU_XML
    raise tcmb_kur.BultenYok(url)


class ApiTesti(unittest.TestCase):
    def _yanit(self, sorgu="", indir=tcmb):
        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=indir):
            return index.yanit_olustur(sorgu)

    def test_daha_az_deneme(self):
        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=tcmb) as indir:
            index.yanit_olustur("")
        self.assertTrue(all(c.args[1] == index.DENEME for c in indir.call_args_list))
        self.assertEqual(tcmb_kur.DENEME_SAYISI, 3)  # terminal sürümü etkilenmez

    def test_html(self):
        durum, tur, govde, basliklar = self._yanit()
        self.assertEqual(durum, 200)
        self.assertTrue(tur.startswith("text/html"))
        self.assertIn("TCMB Döviz Kurları - 04.12.2026", govde)
        self.assertIn("İNGİLİZ STERLİNİ (GBP)", govde)
        self.assertIn("+3.34%", govde)
        self.assertIn("UYARI: EURO (EUR)", govde)
        self.assertIn("s-maxage", basliklar["Cache-Control"])

    def test_json(self):
        durum, _, govde, _ = self._yanit("format=json")
        veri = json.loads(govde)
        self.assertEqual(durum, 200)
        self.assertEqual(veri["tarih"], "2026-12-04")
        self.assertEqual([k["kod"] for k in veri["kurlar"]], ["USD", "EUR", "GBP"])
        self.assertEqual(veri["kurlar"][1]["degisim_yuzde"], "3.34")
        self.assertEqual(len(veri["uyarilar"]), 1)

    def test_csv(self):
        durum, tur, govde, basliklar = self._yanit("format=csv")
        self.assertEqual(durum, 200)
        self.assertTrue(tur.startswith("text/csv"))
        self.assertIn("kurlar-2026-12-04.csv", basliklar["Content-Disposition"])
        satirlar = govde.lstrip("﻿").splitlines()
        self.assertEqual(satirlar[0], "tarih,kod,isim,alis,satis")
        self.assertEqual(len(satirlar), 4)

    def test_onceki_gun_yoksa_yine_gosterir(self):
        def indir(url=tcmb_kur.TCMB_URL, deneme=None):
            if url == tcmb_kur.TCMB_URL:
                return ORNEK_XML
            raise tcmb_kur.KurHatasi("TCMB yanıt vermedi")

        durum, _, govde, _ = self._yanit(indir=indir)
        self.assertEqual(durum, 200)
        self.assertIn("değişim hesaplanamadı", govde)

    def test_baglanti_hatasi(self):
        hata = tcmb_kur.KurHatasi("İnternet bağlantısı yok")
        durum, _, govde, basliklar = self._yanit(indir=mock.Mock(side_effect=hata))
        self.assertEqual(durum, 502)
        self.assertIn("Kurlar alınamadı", govde)
        self.assertEqual(basliklar["Cache-Control"], "no-store")  # hata sayfası önbelleğe alınmaz

        durum, _, govde, _ = self._yanit("format=json", indir=mock.Mock(side_effect=hata))
        self.assertEqual(durum, 502)
        self.assertEqual(json.loads(govde)["hata"], "İnternet bağlantısı yok")


class IstekTesti(unittest.TestCase):
    def test_beklenmeyen_hata_dostca_sayfa(self):
        with mock.patch.object(index, "degisimleri_getir", side_effect=ZeroDivisionError), \
                mock.patch.object(index.traceback, "print_exc"):
            durum, tur, govde, basliklar = index.istek_isle("/")
        self.assertEqual(durum, 500)
        self.assertIn("Beklenmeyen bir sorun", govde)
        self.assertNotIn("ZeroDivisionError", govde)
        self.assertEqual(basliklar["Cache-Control"], "no-store")

    def test_favicon_tcmbye_gitmez(self):
        with mock.patch.object(tcmb_kur, "xml_indir") as indir:
            durum, *_ = index.istek_isle("/favicon.ico")
        self.assertEqual(durum, 204)
        indir.assert_not_called()


class SunucuTesti(unittest.TestCase):
    """Vercel'in çağırdığı handler sınıfını gerçek bir HTTP sunucusunda dener."""

    def setUp(self):
        yama = mock.patch.object(tcmb_kur, "xml_indir", side_effect=tcmb)
        yama.start()
        self.addCleanup(yama.stop)
        self.sunucu = HTTPServer(("127.0.0.1", 0), index.handler)
        self.sunucu.RequestHandlerClass.log_message = lambda *a: None
        threading.Thread(target=self.sunucu.serve_forever, daemon=True).start()
        self.addCleanup(self.sunucu.server_close)
        self.addCleanup(self.sunucu.shutdown)
        self.adres = f"http://127.0.0.1:{self.sunucu.server_port}"
        self.acici = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def test_get(self):
        with self.acici.open(self.adres + "/") as yanit:
            self.assertEqual(yanit.status, 200)
            self.assertIn("text/html", yanit.headers["Content-Type"])
            self.assertIn("TCMB Döviz Kurları", yanit.read().decode())

    def test_head(self):
        istek = urllib.request.Request(self.adres + "/?format=json", method="HEAD")
        with self.acici.open(istek) as yanit:
            self.assertEqual(yanit.status, 200)
            self.assertEqual(yanit.read(), b"")


if __name__ == "__main__":
    unittest.main()
