"""Geçmiş gün fihristlerinin kaydı (rg_onbellek) — ağsız, unittest.

    python -m unittest discover -s tests -p test_rg_onbellek.py -v      # arthur-tr-hukuk-mcp'den
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import rg_onbellek as onb  # noqa: E402
from net import HttpError  # noqa: E402
from sources import mevzuat_guncellik as g, resmi_gazete as rg  # noqa: E402

with open(os.path.join(HERE, "fixtures", "rg_20250724.htm"), "rb") as _f:
    HAM = _f.read()
SAYFA = HAM.decode("cp1254")
SIMDI = datetime(2025, 8, 10, 12, 0, tzinfo=timezone(timedelta(hours=3))).timestamp()
GUN = "2025-07-24"


class _Ag:
    """rg._http yerine: adres -> sayfa ya da durum kodu; istekleri sayar. İki istemci yolu da buradan geçer."""

    def __init__(self, cevap=SAYFA):
        self.cevap, self.istek = cevap, []

    def _al(self, url):
        self.istek.append(url.rsplit("/", 1)[1])
        c = self.cevap(url) if callable(self.cevap) else self.cevap
        if isinstance(c, int):
            raise HttpError(c, url, b"")
        return c

    def get_text(self, url, **_kw):
        return self._al(url)

    def request(self, _method, url, **_kw):
        return 200, {"Content-Type": "text/html; charset=windows-1254"}, self._al(url).encode("cp1254"), url


class _Temel(unittest.TestCase):
    def setUp(self):
        self.dizin = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dizin, True)
        self.saat = SIMDI
        self.ag = _Ag()
        for y in (mock.patch.dict(os.environ, {"RG_ONBELLEK_PATH": os.path.join(self.dizin, "rg.db")}),
                  mock.patch.object(onb, "_simdi", lambda: self.saat),
                  mock.patch.object(rg, "_http", self.ag)):
            y.start()
            self.addCleanup(y.stop)


class Saklama(_Temel):
    def test_gecmis_gun_bir_kez_istenir(self):
        ilk, ikinci = rg.fihrist({"date": GUN}), rg.fihrist({"date": GUN})
        self.assertEqual(len(self.ag.istek), 1)
        self.assertNotIn("okundu", ilk)
        self.assertEqual(ikinci.pop("okundu"), "2025-08-10")
        self.assertEqual(ilk, ikinci)                       # künye, kalemler, bağlantılar aynı
        self.assertEqual(ikinci["total"], 18)

    def test_kayit_sorguyu_degil_sayfayi_tutar(self):
        rg.fihrist({"date": GUN, "query": "7555"})
        self.assertEqual(rg.fihrist({"date": GUN})["total"], 18)
        self.assertEqual(len(self.ag.istek), 1)
        with open(os.environ["RG_ONBELLEK_PATH"], "rb") as f:
            self.assertNotIn(b"7555", f.read())

    def test_son_uc_gun_hep_canli(self):
        for geri in (0, 1, 2):
            gun = (date(2025, 8, 10) - timedelta(days=geri)).isoformat()
            self.ag.istek.clear()
            for _ in range(2):
                self.assertNotIn("okundu", rg.fihrist({"date": gun}))
            self.assertEqual(len(self.ag.istek), 2, gun)
        self.assertEqual((onb.durum()["sayfa"], onb.durum()["yok_kaydi"]), (0, 0))

    def test_gun_turkiye_saatiyle_degisir(self):
        """UTC'de 12 Ağustos 21.30, Türkiye'de 13 Ağustos 00.30: 10 Ağustos artık saklanabilir."""
        self.saat = datetime(2025, 8, 12, 21, 30, tzinfo=timezone.utc).timestamp()
        rg.fihrist({"date": "2025-08-10"})
        self.assertIn("okundu", rg.fihrist({"date": "2025-08-10"}))

    def test_yok_kaydi_bir_gun_yasar(self):
        self.ag.cevap = 404
        for _ in range(2):
            self.assertIn("Resmî Gazete yok", rg.fihrist({"date": GUN, "mukerrer": 1})["error"])
        self.assertEqual(self.ag.istek, ["20250724M1.htm"])
        self.saat += 86401
        self.ag.cevap = SAYFA
        self.assertEqual(rg.fihrist({"date": GUN, "mukerrer": 1})["total"], 18)

    def test_hata_saklanmaz_ve_yok_sayilmaz(self):
        for kod in (429, 503, 0):
            self.ag.cevap = kod
            self.assertTrue(rg.fihrist({"date": GUN})["unavailable"])
        self.ag.cevap = SAYFA
        self.assertEqual(rg.fihrist({"date": GUN})["total"], 18)

    def test_fihrist_olmayan_sayfa_saklanmaz(self):
        for sayfa in ("<html><body><p>Bakım çalışması</p></body></html>",
                      "<p>24 Temmuz 2025 Tarihli ve 32965 Sayılı Resmî Gazete</p>",       # kalem yok
                      SAYFA.replace("Tarihli ve 32965", "")):                             # başlık yok
            self.ag.cevap = sayfa
            rg.fihrist({"date": GUN})
        self.ag.cevap = SAYFA
        self.assertNotIn("okundu", rg.fihrist({"date": GUN}))
        self.assertEqual(len(self.ag.istek), 4)

    def test_eski_kopya_yenilenir_gazete_kapaliysa_kullanilir(self):
        rg.fihrist({"date": GUN})
        self.saat += 31 * 86400
        self.ag.cevap = 429
        r = rg.fihrist({"date": GUN})
        self.assertEqual((r["total"], r["okundu"]), (18, "2025-08-10"))
        self.ag.cevap = SAYFA
        self.assertNotIn("okundu", rg.fihrist({"date": GUN}))           # yeniden okundu
        self.assertEqual(rg.fihrist({"date": GUN})["okundu"], "2025-09-10")
        self.assertEqual(len(self.ag.istek), 3)


class Araclar(_Temel):
    def test_tarama_ikinci_kez_istek_gondermez(self):
        a = {"query": "kanun", "date_from": "2025-07-20", "date_to": "2025-07-24"}
        ilk, ikinci = rg.scan(a), rg.scan(a)
        self.assertEqual(len(self.ag.istek), 5)
        self.assertNotIn("kayitli_gun", ilk)
        self.assertEqual((ikinci["days_scanned"], ikinci.pop("kayitli_gun")), (5, 5))
        self.assertEqual(ilk, ikinci)

    def test_guncellik_kaydi_ortak_kullanir(self):
        """Güncellik denetimi ve fihrist aracı aynı kaydı okur; mükerrer yoksa o da yeniden sorulmaz."""
        self.ag.cevap = lambda url: 404 if "M1" in url else SAYFA
        rg.fihrist({"date": "2025-07-23"})
        def tara():
            return g._rg_tara(date(2025, 7, 23), date(2025, 7, 24), "7555", "", 15, time.monotonic() + 60)
        ilk, ikinci = tara(), tara()
        self.assertEqual(self.ag.istek, ["20250723.htm", "20250723M1.htm", "20250724.htm", "20250724M1.htm"])
        self.assertEqual((ilk.pop("kayitli_gun"), ikinci.pop("kayitli_gun")), (1, 2))
        self.assertEqual(ilk, ikinci)
        self.assertEqual(ilk["okunan_gun"], 2)
        self.assertTrue(ilk["adaylar"])

    def test_sinir_dolunca_kayitli_gunler_okunur(self):
        self.ag.cevap = lambda url: 404 if "M1" in url else SAYFA
        def tara():
            return g._rg_tara(date(2025, 7, 23), date(2025, 7, 25), "7555", "", 15, time.monotonic() + 60)
        g._rg_tara(date(2025, 7, 23), date(2025, 7, 24), "7555", "", 15, time.monotonic() + 60)
        self.ag.cevap = 429
        r = tara()
        self.assertEqual((r["okunan_gun"], [x["gun"] for x in r["okunamayan_gunler"]]), (2, ["2025-07-25"]))
        self.assertIn("uyari", r)


class SureButcesi(_Temel):
    """26.12.2026 ölçümü: 47 taramanın 27'si istemcinin 180 sn sınırına takılıp hiçbir şey döndürmedi."""

    def setUp(self):
        super().setUp()
        self.an = 0.0

    def yavas(self, url):
        self.an += 10
        return 404 if "M1" in url else SAYFA

    def tara(self, **a):
        return rg.scan(dict({"query": "7555"}, **a), _saat=lambda: self.an)

    def test_sure_dolunca_yeni_gunler_doner_kalani_soylenir(self):
        self.ag.cevap = self.yavas
        r = self.tara(date_from="2025-06-01", date_to="2025-07-24")
        self.assertEqual(len(self.ag.istek), 8)                       # 75 sn, gün başına 10 sn
        self.assertEqual((r["days_scanned"], r["total"]), (8, 8))
        self.assertEqual((r["results"][0]["date"], r["results"][-1]["date"]), ("2025-07-17", "2025-07-24"))
        self.assertEqual(r["taranmayan"], ["2025-06-01", "2025-07-16"])
        self.assertEqual(r["devam"], {"date_from": "2025-06-01", "date_to": "2025-07-16"})
        self.assertIn("söylenemez", r["sure_uyarisi"])

    def test_yavas_gun_beklenir_ama_kalan_sureyi_asmaz(self):
        sureler = []

        def indir(url, timeout=None):
            sureler.append(timeout)
            self.an += 20
            return SAYFA
        with mock.patch.object(rg._http, "get_text", indir):
            r = self.tara(date_from="2025-07-15", date_to="2025-07-24")
        self.assertEqual(sureler, [30.0, 30.0, 30.0, 15.0])           # 75 sn bütçe, gün başına 20 sn
        self.assertEqual(r["days_scanned"], 4)
        self.assertNotIn("okunamayan_gunler", r)

    def test_devam_ve_kayit_araligi_tamamlar(self):
        self.ag.cevap = self.yavas
        a = {"date_from": "2025-07-10", "date_to": "2025-07-24"}
        ilk = self.tara(**a)
        son = self.tara(**ilk["devam"])
        self.assertNotIn("devam", son)
        self.assertEqual(ilk["days_scanned"] + son["days_scanned"], 15)
        self.ag.istek.clear()
        tam = self.tara(**a)
        self.assertEqual((tam["days_scanned"], self.ag.istek), (15, []))
        self.assertNotIn("taranmayan", tam)

    def test_hic_gun_okunmadan_sure_dolarsa_bos_sonuc_degil_hata(self):
        def gec(url):
            self.an += 80
            return 503
        self.ag.cevap = gec
        r = self.tara(date_from="2025-07-10", date_to="2025-07-24")
        self.assertTrue(r["unavailable"])
        self.assertNotIn("results", r)
        self.assertEqual(r["devam"], {"date_from": "2025-07-10", "date_to": "2025-07-23"})

    def test_es_zamanli_iki_tarama_ayni_gunu_bir_kez_ister(self):
        def getir(url):
            time.sleep(0.02)
            return SAYFA
        self.ag.cevap = getir
        a, sonuc = {"query": "7555", "date_from": "2025-07-15", "date_to": "2025-07-24"}, []
        isler = [threading.Thread(target=lambda: sonuc.append(rg.scan(a))) for _ in range(3)]
        for i in isler:
            i.start()
        for i in isler:
            i.join()
        self.assertEqual([r["days_scanned"] for r in sonuc], [10, 10, 10])
        self.assertEqual(len(self.ag.istek), 10)


class Yer(unittest.TestCase):
    def ortam(self, **k):
        temiz = {a: v for a, v in os.environ.items() if a not in ("RG_ONBELLEK_PATH", "ICTIHAT_ONBELLEK_PATH")}
        return mock.patch.dict(os.environ, dict(temiz, **k), clear=True)

    def test_yer(self):
        with tempfile.TemporaryDirectory() as d:
            with self.ortam():
                self.assertEqual((onb.yol(), onb.durum()), ("", {"acik": False}))
            with self.ortam(ICTIHAT_ONBELLEK_PATH=os.path.join(d, "ictihat_onbellek.db")):
                self.assertEqual(os.path.realpath(onb.yol()), os.path.realpath(os.path.join(d, "rg_fihrist.db")))
                self.assertEqual(onb.durum()["sayfa"], 0)
            with self.ortam(ICTIHAT_ONBELLEK_PATH=os.path.join(d, "x.db"), RG_ONBELLEK_PATH="off"):
                self.assertEqual(onb.yol(), "")
            with self.ortam(ICTIHAT_ONBELLEK_PATH="off"):
                self.assertEqual(onb.yol(), "")
            with self.ortam(RG_ONBELLEK_PATH=os.path.join(d, "yok", "rg.db")):
                self.assertEqual(onb.yol(), "")

    def test_bozuk_dosya_araci_bozmaz(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "rg.db")
            with open(p, "wb") as f:
                f.write(b"bu bir veritabani degil" * 100)
            ag = _Ag()
            with self.ortam(RG_ONBELLEK_PATH=p), mock.patch.object(rg, "_http", ag), \
                    mock.patch.object(onb.sys, "stderr"):
                for _ in range(2):
                    self.assertEqual(rg.fihrist({"date": GUN})["total"], 18)
                self.assertIn("error", onb.durum())
            self.assertEqual(len(ag.istek), 2)


if __name__ == "__main__":
    unittest.main()
