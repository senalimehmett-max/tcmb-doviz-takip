import json
import unittest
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
        self.assertNotIn("Cache-Control", basliklar)  # hata sayfası önbelleğe alınmaz

        durum, _, govde, _ = self._yanit("format=json", indir=mock.Mock(side_effect=hata))
        self.assertEqual(durum, 502)
        self.assertEqual(json.loads(govde)["hata"], "İnternet bağlantısı yok")


if __name__ == "__main__":
    unittest.main()
