import json
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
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


class _Ortak(unittest.TestCase):
    """Testlerde 'bugün' 04.12.2026 Cuma, yedek istek aralıkları kısa."""

    def setUp(self):
        for hedef, deger in [("bugun_turkiye", lambda: date(2026, 12, 4)),
                             ("YEDEK_ISTEK_ARALIKLARI", (0.05, 0.1))]:
            yama = mock.patch.object(index, hedef, deger)
            yama.start()
            self.addCleanup(yama.stop)


class ApiTesti(_Ortak):
    def _yanit(self, sorgu="", indir=tcmb):
        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=indir):
            return index.yanit_olustur(sorgu)

    def test_istekler_paralel(self):
        istenen = []

        def yavas(url=tcmb_kur.TCMB_URL, deneme=None):
            istenen.append(url.rsplit("/", 1)[1])
            time.sleep(0.3)
            return tcmb(url, deneme)

        baslangic = time.monotonic()
        durum, _, govde, _ = self._yanit("format=json", indir=yavas)
        sure = time.monotonic() - baslangic
        self.assertEqual(durum, 200)
        self.assertEqual(json.loads(govde)["kurlar"][1]["onceki_tarih"], "2026-12-03")
        # 6 istek (bugün + 5 iş günü) aynı anda: sıralı olsa 1.8 sn sürerdi.
        self.assertLess(sure, 1.0)
        self.assertIn("today.xml", istenen)
        self.assertNotIn("29112026.xml", istenen)  # Pazar istenmez
        self.assertNotIn("28112026.xml", istenen)  # Cumartesi istenmez

    def test_tatil_atlanir(self):
        def tatil(url=tcmb_kur.TCMB_URL, deneme=None):
            if url.endswith("03122026.xml"):  # Perşembe tatil
                raise tcmb_kur.BultenYok(url)
            if url == tcmb_kur.arsiv_url(date(2026, 12, 2)):
                return DUNKU_XML.replace(b'Tarih="03.12.2026"', b'Tarih="02.12.2026"')
            return tcmb(url, deneme)

        durum, _, govde, _ = self._yanit("format=json", indir=tatil)
        self.assertEqual(json.loads(govde)["kurlar"][0]["onceki_tarih"], "2026-12-02")

    def test_uzun_tatilde_sirali_yedek(self):
        aday = {tcmb_kur.arsiv_url(g) for g in index.aday_gunler(date(2026, 12, 4))}

        def bayram(url=tcmb_kur.TCMB_URL, deneme=None):
            if url in aday:
                raise tcmb_kur.BultenYok(url)
            if url == tcmb_kur.arsiv_url(date(2026, 11, 26)):
                return DUNKU_XML.replace(b'Tarih="03.12.2026"', b'Tarih="26.11.2026"')
            return tcmb(url, deneme)

        durum, _, govde, _ = self._yanit("format=json", indir=bayram)
        self.assertEqual(json.loads(govde)["kurlar"][0]["onceki_tarih"], "2026-11-26")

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


class HizliIndirTesti(_Ortak):
    def test_takilan_istek_beklenmez(self):
        cagri = []

        def ilki_takilir(url, deneme):
            if url != "takilan-adres":
                return tcmb(url, deneme)  # önceki testlerden kalan işler sayılmasın
            cagri.append(time.monotonic())
            if len(cagri) == 1:
                time.sleep(1.0)  # TCMB'nin takılan bağlantısı
                return b"gec"
            return b"hizli"

        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=ilki_takilir):
            baslangic = time.monotonic()
            self.assertEqual(index.hizli_indir("takilan-adres"), b"hizli")
        self.assertLess(time.monotonic() - baslangic, 0.5)
        self.assertEqual(len(cagri), 2)

    @staticmethod
    def _sahte(adres, sonuclar):
        """Sadece `adres` için sırayla `sonuclar`ı döndüren/fırlatan sahte indirici ve çağrı listesi.

        Önceki testlerden kalan arka plan işleri başka adresler istediği için sayılmaz.
        """
        cagrilar, kalan = [], list(sonuclar)

        def indir(url=tcmb_kur.TCMB_URL, deneme=None):
            if url != adres:
                return tcmb(url, deneme)
            cagrilar.append(url)
            sonuc = kalan.pop(0) if len(kalan) > 1 else kalan[0]
            if isinstance(sonuc, Exception):
                raise sonuc
            return sonuc

        return indir, cagrilar

    def test_hata_sonrasi_tekrar_dener(self):
        indir, cagrilar = self._sahte("a1", [tcmb_kur.KurHatasi("bağlantı koptu"), b"tamam"])
        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=indir):
            self.assertEqual(index.hizli_indir("a1"), b"tamam")
        self.assertEqual(len(cagrilar), 2)

    def test_hepsi_basarisizsa_hata(self):
        indir, cagrilar = self._sahte("a2", [tcmb_kur.KurHatasi("İnternet bağlantısı yok")])
        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=indir):
            with self.assertRaisesRegex(tcmb_kur.KurHatasi, "İnternet"):
                index.hizli_indir("a2")
        self.assertEqual(len(cagrilar), 1 + len(index.YEDEK_ISTEK_ARALIKLARI))

    def test_404_hemen_iletilir(self):
        indir, cagrilar = self._sahte("a3", [tcmb_kur.BultenYok("a3")])
        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=indir):
            with self.assertRaises(tcmb_kur.BultenYok):
                index.hizli_indir("a3")
        self.assertEqual(len(cagrilar), 1)

    def test_aday_gunler_hafta_sonunu_atlar(self):
        self.assertEqual(index.aday_gunler(date(2026, 12, 7), 3),  # Pazartesi
                         [date(2026, 12, 4), date(2026, 12, 3), date(2026, 12, 2)])

    def test_eszamanli_isteklerde_kilitlenmez(self):
        def yavas(url=tcmb_kur.TCMB_URL, deneme=None):
            time.sleep(0.05)
            return tcmb(url, deneme)

        with mock.patch.object(tcmb_kur, "xml_indir", side_effect=yavas), \
                ThreadPoolExecutor(max_workers=30) as ziyaretciler:
            sonuclar = list(ziyaretciler.map(lambda _: index.yanit_olustur("")[0], range(30)))
        self.assertEqual(sonuclar, [200] * 30)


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


class SunucuTesti(_Ortak):
    """Vercel'in çağırdığı handler sınıfını gerçek bir HTTP sunucusunda dener."""

    def setUp(self):
        super().setUp()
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
