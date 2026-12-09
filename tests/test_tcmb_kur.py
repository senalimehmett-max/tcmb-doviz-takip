import io
import json
import unittest
import urllib.error
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

import tcmb_kur

ORNEK_XML = (Path(__file__).parent / "ornek_kur.xml").read_bytes()


def _http_404(url):
    raise urllib.error.HTTPError(url, 404, "Not Found", None, None)


class XmlCozTesti(unittest.TestCase):
    def setUp(self):
        self.bulten = tcmb_kur.xml_coz(ORNEK_XML)

    def test_baslik_bilgileri(self):
        self.assertEqual(self.bulten.tarih, date(2026, 12, 4))
        self.assertEqual(self.bulten.bulten_no, "2026/229")
        self.assertEqual(list(self.bulten.kurlar), ["USD", "JPY", "EUR", "XDR"])

    def test_kur_degerleri(self):
        usd = self.bulten.kurlar["USD"]
        self.assertEqual(usd.isim, "ABD DOLARI")
        self.assertEqual(usd.doviz_alis, Decimal("42.5310"))
        self.assertEqual(usd.efektif_satis, Decimal("42.6716"))

    def test_birim(self):
        self.assertEqual(self.bulten.kurlar["JPY"].birim, 100)

    def test_bos_alanlar_none_olur(self):
        xdr = self.bulten.kurlar["XDR"]
        self.assertEqual(xdr.isim, "ÖZEL ÇEKME HAKKI (SDR)")
        self.assertIsNone(xdr.doviz_satis)
        self.assertIsNone(xdr.efektif_alis)

    def test_bozuk_xml(self):
        with self.assertRaises(tcmb_kur.KurHatasi):
            tcmb_kur.xml_coz(b"<bozuk")


class UrlTesti(unittest.TestCase):
    def test_bugun(self):
        self.assertEqual(tcmb_kur.url_olustur(), tcmb_kur.BUGUN_URL)

    def test_arsiv(self):
        self.assertEqual(
            tcmb_kur.url_olustur(date(2026, 3, 7)),
            "https://www.tcmb.gov.tr/kurlar/202603/07032026.xml",
        )


class KurlariGetirTesti(unittest.TestCase):
    def test_hafta_sonu_geri_gider(self):
        istenen = []

        def sahte_indir(url):
            istenen.append(url)
            if url.endswith("04122026.xml"):
                return ORNEK_XML
            _http_404(url)

        with mock.patch.object(tcmb_kur, "_indir", side_effect=sahte_indir):
            bulten = tcmb_kur.kurlari_getir(date(2026, 12, 6))  # Pazar

        self.assertEqual(bulten.tarih, date(2026, 12, 4))
        self.assertEqual(
            [u.rsplit("/", 1)[1] for u in istenen],
            ["06122026.xml", "05122026.xml", "04122026.xml"],
        )

    def test_hic_bulunamazsa_hata(self):
        with mock.patch.object(tcmb_kur, "_indir", side_effect=_http_404):
            with self.assertRaises(tcmb_kur.KurHatasi):
                tcmb_kur.kurlari_getir(date(2026, 12, 7), geri_gun=2)

    def test_baglanti_hatasi(self):
        hata = urllib.error.URLError("bağlantı yok")
        with mock.patch.object(tcmb_kur, "_indir", side_effect=hata):
            with self.assertRaises(tcmb_kur.KurHatasi):
                tcmb_kur.kurlari_getir()


class CliTesti(unittest.TestCase):
    def _calistir(self, *argumanlar):
        cikti = io.StringIO()
        with mock.patch.object(tcmb_kur, "_indir", return_value=ORNEK_XML), redirect_stdout(cikti):
            kod = tcmb_kur.main(list(argumanlar))
        return kod, cikti.getvalue()

    def test_tablo(self):
        kod, cikti = self._calistir("usd", "eur")
        self.assertEqual(kod, 0)
        self.assertIn("04.12.2026", cikti)
        self.assertIn("42.5310", cikti)
        self.assertNotIn("JPY", cikti)

    def test_json(self):
        kod, cikti = self._calistir("--json", "XDR")
        self.assertEqual(kod, 0)
        veri = json.loads(cikti)
        self.assertEqual(veri["tarih"], "2026-12-04")
        self.assertEqual(veri["kurlar"][0]["doviz_alis"], "58.1043")
        self.assertIsNone(veri["kurlar"][0]["doviz_satis"])

    def test_bilinmeyen_kod(self):
        with mock.patch("sys.stderr", new_callable=io.StringIO) as hata:
            kod, _ = self._calistir("ABC")
        self.assertEqual(kod, 1)
        self.assertIn("ABC", hata.getvalue())


if __name__ == "__main__":
    unittest.main()
