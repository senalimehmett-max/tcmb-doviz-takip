import io
import socket
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

import tcmb_kur
from tcmb_kur import Degisim, Kur

ORNEK_XML = (Path(__file__).parent / "ornek_kur.xml").read_bytes()
GUN = date(2026, 12, 4)


# 03.12.2026 (Perşembe) bülteni: EUR satışı %3.34 düşük, diğerleri %1'in altında
DUNKU_XML = (ORNEK_XML.decode()
             .replace('Tarih="04.12.2026"', 'Tarih="03.12.2026"')
             .replace("<ForexSelling>42.6077<", "<ForexSelling>42.5000<")
             .replace("<ForexSelling>49.6012<", "<ForexSelling>48.0000<")
             .replace("<ForexSelling>57.0996<", "<ForexSelling>57.0000<")).encode()


def _404(url, deneme=None):
    raise tcmb_kur.BultenYok(url)


def kur(kod="USD", tarih=GUN, satis="42.6077", alis="42.5310"):
    return Kur(tarih, kod, kod, Decimal(alis), Decimal(satis))


class XmlCozTesti(unittest.TestCase):
    def test_uc_doviz_sirayla_gelir(self):
        kurlar = tcmb_kur.xml_coz(ORNEK_XML)
        self.assertEqual([k.kod for k in kurlar], ["USD", "EUR", "GBP"])
        self.assertTrue(all(k.tarih == GUN for k in kurlar))

    def test_alis_satis(self):
        gbp = tcmb_kur.xml_coz(ORNEK_XML)[2]
        self.assertEqual(gbp.isim, "İNGİLİZ STERLİNİ")
        self.assertEqual(gbp.alis, Decimal("56.8034"))
        self.assertEqual(gbp.satis, Decimal("57.0996"))

    def test_eksik_doviz_hata(self):
        with self.assertRaisesRegex(tcmb_kur.KurHatasi, "CHF"):
            tcmb_kur.xml_coz(ORNEK_XML, ("USD", "CHF"))

    def test_bos_kur_hata(self):
        with self.assertRaisesRegex(tcmb_kur.KurHatasi, "satış"):
            tcmb_kur.xml_coz(ORNEK_XML, ("XDR",))

    def test_bozuk_xml(self):
        with self.assertRaises(tcmb_kur.KurHatasi):
            tcmb_kur.xml_coz(b"<html>bakim</html")


class IndirmeTesti(unittest.TestCase):
    def setUp(self):
        self.uyku = mock.patch.object(tcmb_kur.time, "sleep").start()
        self.addCleanup(mock.patch.stopall)
        self.stderr = io.StringIO()
        yonlendirme = redirect_stderr(self.stderr)
        yonlendirme.__enter__()
        self.addCleanup(yonlendirme.__exit__, None, None, None)

    def _urlopen(self, *etkiler):
        return mock.patch.object(tcmb_kur.urllib.request, "urlopen", side_effect=list(etkiler))

    @staticmethod
    def _yanit(veri):
        yanit = mock.MagicMock()
        yanit.__enter__.return_value.read.return_value = veri
        return yanit

    def test_internet_yok(self):
        hata = urllib.error.URLError(socket.gaierror(-3, "Temporary failure in name resolution"))
        with self._urlopen(hata, hata, hata) as acici:
            with self.assertRaisesRegex(tcmb_kur.KurHatasi, "İnternet bağlantısı yok.*3 deneme"):
                tcmb_kur.xml_indir()
        self.assertEqual(acici.call_count, 3)
        self.assertEqual([c.args[0] for c in self.uyku.call_args_list], [2, 4])

    def test_zaman_asimi_sonra_basari(self):
        with self._urlopen(TimeoutError(), self._yanit(b"tamam")) as acici:
            self.assertEqual(tcmb_kur.xml_indir(), b"tamam")
        self.assertEqual(acici.call_count, 2)
        self.assertIn("yanıt vermedi", self.stderr.getvalue())

    def test_baglanti_kopmasi_tekrar_denenir(self):
        with self._urlopen(ConnectionResetError(), self._yanit(b"tamam")):
            self.assertEqual(tcmb_kur.xml_indir(), b"tamam")

    def test_sunucu_hatasi_tekrar_denenir(self):
        hata = urllib.error.HTTPError(tcmb_kur.TCMB_URL, 503, "Unavailable", None, None)
        with self._urlopen(hata, self._yanit(b"tamam")):
            self.assertEqual(tcmb_kur.xml_indir(), b"tamam")

    def test_404_bulten_yok(self):
        hata = urllib.error.HTTPError(tcmb_kur.TCMB_URL, 404, "Not Found", None, None)
        with self._urlopen(hata) as acici:
            with self.assertRaises(tcmb_kur.BultenYok):
                tcmb_kur.xml_indir()
        self.assertEqual(acici.call_count, 1)
        self.uyku.assert_not_called()

    def test_4xx_tekrar_denenmez(self):
        hata = urllib.error.HTTPError(tcmb_kur.TCMB_URL, 403, "Forbidden", None, None)
        with self._urlopen(hata) as acici:
            with self.assertRaisesRegex(tcmb_kur.KurHatasi, "403"):
                tcmb_kur.xml_indir()
        self.assertEqual(acici.call_count, 1)
        self.uyku.assert_not_called()


class ArsivTesti(unittest.TestCase):
    def test_url(self):
        self.assertEqual(tcmb_kur.arsiv_url(date(2026, 3, 7)),
                         "https://www.tcmb.gov.tr/kurlar/202603/07032026.xml")

    def test_hafta_sonunu_atlar(self):
        istenen = []

        def indir(url, deneme=None):
            istenen.append(url.rsplit("/", 1)[1])
            return ORNEK_XML if url.endswith("04122026.xml") else _404(url)

        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=indir):
            kurlar = tcmb_kur.onceki_bulten(date(2026, 12, 7))  # Pazartesi
        self.assertEqual(kurlar[0].tarih, GUN)
        self.assertEqual(istenen, ["06122026.xml", "05122026.xml", "04122026.xml"])

    def test_hic_bulunamazsa_hata(self):
        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=_404) as indir:
            with self.assertRaises(tcmb_kur.KurHatasi):
                tcmb_kur.onceki_bulten(GUN, geri_gun=3)
        self.assertEqual(indir.call_count, 3)

    def test_baglanti_hatasi_yukari_iletilir(self):
        hata = tcmb_kur.KurHatasi("İnternet bağlantısı yok")
        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=hata) as indir:
            with self.assertRaisesRegex(tcmb_kur.KurHatasi, "İnternet"):
                tcmb_kur.onceki_bulten(GUN)
        self.assertEqual(indir.call_count, 1)


class CsvTesti(unittest.TestCase):
    def setUp(self):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        self.yol = Path(gecici.name) / "alt" / "kurlar.csv"

    def test_kaydet_ve_oku(self):
        kurlar = tcmb_kur.xml_coz(ORNEK_XML)
        self.assertEqual(tcmb_kur.csv_kaydet(self.yol, kurlar, []), 3)
        self.assertEqual(tcmb_kur.csv_oku(self.yol), kurlar)
        ilk_satir = self.yol.read_text(encoding="utf-8-sig").splitlines()[0]
        self.assertEqual(ilk_satir, "tarih,kod,isim,alis,satis")

    def test_ayni_gun_tekrar_yazilmaz(self):
        kurlar = tcmb_kur.xml_coz(ORNEK_XML)
        tcmb_kur.csv_kaydet(self.yol, kurlar, [])
        self.assertEqual(tcmb_kur.csv_kaydet(self.yol, kurlar, tcmb_kur.csv_oku(self.yol)), 0)
        self.assertEqual(len(tcmb_kur.csv_oku(self.yol)), 3)

    def test_yeni_gun_eklenir(self):
        tcmb_kur.csv_kaydet(self.yol, [kur(tarih=date(2026, 12, 3))], [])
        tcmb_kur.csv_kaydet(self.yol, [kur()], tcmb_kur.csv_oku(self.yol))
        self.assertEqual([k.tarih for k in tcmb_kur.csv_oku(self.yol)], [date(2026, 12, 3), GUN])

    def test_bozuk_satir_atlanir(self):
        self.yol.parent.mkdir(parents=True)
        self.yol.write_text("tarih,kod,isim,alis,satis\nbozuk,USD,x,1,abc\n2026-12-03,USD,x,1,2\n")
        self.assertEqual(len(tcmb_kur.csv_oku(self.yol)), 1)

    def test_yazilamazsa_hata(self):
        with mock.patch.object(Path, "open", side_effect=PermissionError("kilitli")):
            with self.assertRaisesRegex(tcmb_kur.KurHatasi, "Excel"):
                tcmb_kur.csv_kaydet(self.yol, [kur()], [])

    def test_onceki_kurlar(self):
        kayitlar = [kur(tarih=date(2026, 12, 2)), kur(tarih=date(2026, 12, 3)), kur(tarih=GUN),
                    kur("EUR", tarih=date(2026, 12, 1))]
        onceki = tcmb_kur.onceki_kurlar(kayitlar, GUN)
        self.assertEqual(onceki["USD"].tarih, date(2026, 12, 3))  # aynı gün sayılmaz
        self.assertEqual(onceki["EUR"].tarih, date(2026, 12, 1))


class UyariTesti(unittest.TestCase):
    def test_yuzde(self):
        d = Degisim(kur(satis="101"), kur(satis="100", tarih=date(2026, 12, 3)))
        self.assertEqual(d.yuzde, Decimal("1"))

    def test_esik(self):
        dun = date(2026, 12, 3)
        degisimler = [
            Degisim(kur("USD", satis="101.00"), kur("USD", dun, satis="100")),  # tam %1: uyarı yok
            Degisim(kur("EUR", satis="101.50"), kur("EUR", dun, satis="100")),  # +%1.5
            Degisim(kur("GBP", satis="98.00"), kur("GBP", dun, satis="100")),   # -%2
        ]
        mesajlar = tcmb_kur.uyarilar(degisimler)
        self.assertEqual(len(mesajlar), 2)
        self.assertIn("EUR", mesajlar[0])
        self.assertIn("%1.50 arttı", mesajlar[0])
        self.assertIn("%2.00 düştü", mesajlar[1])

    def test_onceki_yoksa_uyari_yok(self):
        self.assertEqual(tcmb_kur.uyarilar([Degisim(kur(), None)]), [])


class ProgramTesti(unittest.TestCase):
    def setUp(self):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        self.yol = Path(gecici.name) / "kurlar.csv"

    @staticmethod
    def _tcmb(url=tcmb_kur.TCMB_URL, deneme=None):
        if url == tcmb_kur.TCMB_URL:
            return ORNEK_XML
        if url == tcmb_kur.arsiv_url(date(2026, 12, 3)):
            return DUNKU_XML
        raise AssertionError(f"beklenmeyen adres: {url}")

    def _calistir(self, *argumanlar, indir=None):
        cikti, hata = io.StringIO(), io.StringIO()
        indirme = indir or mock.Mock(side_effect=self._tcmb)
        with mock.patch.object(tcmb_kur, "xml_indir", indirme), \
                redirect_stdout(cikti), redirect_stderr(hata):
            kod = tcmb_kur.main(["--csv", str(self.yol), *argumanlar])
        return kod, cikti.getvalue(), hata.getvalue()

    def test_ilk_gunden_arsivle_degisim(self):
        kod, cikti, hata = self._calistir()  # CSV boş
        self.assertEqual(kod, 0, hata)
        self.assertIn("TCMB Döviz Kurları - 04.12.2026", cikti)
        self.assertIn("Değişim: 03.12.2026 satış kuruna göre", cikti)
        self.assertIn("ABD DOLARI (USD)", cikti)
        self.assertIn("+0.25%", cikti)
        self.assertIn("+3.34%", cikti)
        self.assertIn("UYARI: EURO (EUR) satış kuru %3.34 arttı", cikti)
        self.assertNotIn("UYARI: ABD", cikti)
        self.assertIn("3 kayıt", cikti)
        self.assertEqual({k.tarih for k in tcmb_kur.csv_oku(self.yol)}, {GUN})  # sadece bugün kaydedilir

    def test_arsive_ulasilamazsa_csv_kullanilir(self):
        tcmb_kur.csv_kaydet(self.yol, [kur("USD", date(2026, 12, 2), satis="40.0000")], [])

        def indir(url=tcmb_kur.TCMB_URL, deneme=None):
            if url == tcmb_kur.TCMB_URL:
                return ORNEK_XML
            raise tcmb_kur.KurHatasi("TCMB 10 saniye içinde yanıt vermedi")

        kod, cikti, hata = self._calistir(indir=indir)
        self.assertEqual(kod, 0)
        self.assertIn("arşivinden alınamadı", hata)
        self.assertIn("Değişim: 02.12.2026", cikti)
        self.assertIn("UYARI: ABD DOLARI (USD) satış kuru %6.52 arttı", cikti)

    def test_hic_onceki_yoksa_not_duser(self):
        def indir(url=tcmb_kur.TCMB_URL, deneme=None):
            return ORNEK_XML if url == tcmb_kur.TCMB_URL else _404(url)

        kod, cikti, _ = self._calistir(indir=indir)
        self.assertEqual(kod, 0)
        self.assertIn("önceki gün kuru bulunamadı", cikti)

    def test_baglanti_hatasi(self):
        indir = mock.Mock(side_effect=tcmb_kur.KurHatasi("İnternet bağlantısı yok"))
        kod, _, hata = self._calistir(indir=indir)
        self.assertEqual(kod, 1)
        self.assertIn("İnternet bağlantısı yok", hata)
        self.assertFalse(self.yol.exists())


if __name__ == "__main__":
    unittest.main()
