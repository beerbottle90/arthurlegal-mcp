"""Rolling Bedesten request budget (T113 step 2b) -- offline.

Run: python -m unittest tests.test_bedesten_butce

Measured on 13 and 14 December 2026: Bedesten answers 429 after about 40 to 45 requests in 10 minutes from one IP,
whatever the spacing. What is pinned here: the shared bucket counts every request that leaves in a rolling window;
a full window refuses at once (no silent wait of minutes) with a "budget full, retry after HH:MM" answer in TR, AZ,
EN that is an unavailable state, never an empty list; decisions already in the learning cache still answer; a 429
from Bedesten stops: one request, no retry, the budget stays closed for the server's Retry-After. No network.
"""

from __future__ import annotations

import io
import os
import sys
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import net  # noqa: E402
import server  # noqa: E402
from sources import bedesten_ictihat as bic  # noqa: E402
from sources import bedesten_mevzuat  # noqa: E402
from test_ictihat_onbellek import OnbellekTest  # noqa: E402

DUVAR = 1_765_000_000.0   # a fixed wall clock for the HH:MM text


class Saat:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def kova(n=3, pencere=600.0, saat=None):
    return bic.BedestenKovasi(capacity=1000, refill_s=0.001, max_wait=1.0, pencere_istek=n, pencere_s=pencere,
                              zaman=saat or Saat(), duvar=lambda: DUVAR)


class PencereTest(unittest.TestCase):
    def test_pencere_sayar_ve_kayar(self):
        saat = Saat()
        k = kova(3, 600.0, saat)
        for i in range(3):
            k.acquire()
            saat.t += 100
        self.assertEqual(k.durum()["kalan"], 0)
        with self.assertRaises(bic.ButceDoldu) as cm:
            k.acquire()
        self.assertEqual(cm.exception.neden, "pencere")
        self.assertAlmostEqual(cm.exception.bekle_s, 300.0)     # the oldest of the three ages out at 1600
        self.assertEqual(cm.exception.status, 429)
        self.assertEqual(k.durum()["kullanilan"], 3)             # a refused call takes no slot
        saat.t = 1600.0
        self.assertEqual(k.durum()["kalan"], 1)
        k.acquire()
        self.assertEqual(k.durum(), {"kalan": 0, "kullanilan": 3, "pencere_istek": 3, "pencere_s": 600,
                                     "dolu": True, "yeniden_s": 100, "yeniden_saat": k._saat(100),
                                     "neden": "pencere"})

    def test_sifir_pencereyi_kapatir(self):
        k = kova(0)
        for _ in range(50):
            k.acquire()
        self.assertEqual(k.durum(), {"pencere": "kapalı"})

    def test_varsayilan_kova_ip_basina_olculen_degerin_altinda(self):
        # 2026-12-17: each Fly machine has its own egress IP, so each process keeps its own window under 40.
        self.assertEqual(bic.PENCERE_ISTEK, int(os.environ.get("BEDESTEN_PENCERE_ISTEK", "35")))
        self.assertLess(bic.PENCERE_ISTEK, 40)
        self.assertEqual(bic.BUCKET.pencere_istek, bic.PENCERE_ISTEK)
        self.assertEqual((bic.BUCKET.oturum_istek, bic.BUCKET.ortak_pay), (bic.OTURUM_ISTEK, bic.ORTAK_PAY))
        self.assertEqual(bic.BUCKET.kisa_bekleme, bic.KISA_BEKLEME_S)
        self.assertIsInstance(bic.BUCKET, bic.BedestenKovasi)
        self.assertIs(bedesten_mevzuat.BUCKET, bic.BUCKET)       # one budget for ictihat and mevzuat


class Oturum:
    def __init__(self):
        self.sid = None

    def __call__(self):
        return self.sid


def paylasimli(n=10, oturum_istek=3, ortak=4, bekleme=0.0, saat=None, oturum=None, uyku=None):
    return bic.BedestenKovasi(capacity=1000, refill_s=0.001, max_wait=1.0, pencere_istek=n, pencere_s=600.0,
                              zaman=saat or Saat(), duvar=lambda: DUVAR, oturum_istek=oturum_istek,
                              ortak_pay=ortak, kisa_bekleme=bekleme, oturum=oturum or Oturum(),
                              uyku=uyku or (lambda s: None))


class PaylasimTest(unittest.TestCase):
    """One window for every lawyer: a session past its share goes on only while the common slots stay free."""

    def test_yalniz_kullanici_payini_asar_ama_ortak_paya_dokunmaz(self):
        o = Oturum()
        o.sid = "a"
        k = paylasimli(10, 3, 4, oturum=o)
        for _ in range(6):                     # 3 of its share, then 3 more while more than 4 stay free
            k.acquire()
        with self.assertRaises(bic.ButceDoldu) as cm:
            k.acquire()
        self.assertEqual(cm.exception.neden, "oturum")
        self.assertEqual(cm.exception.kullanilan, 6)
        self.assertEqual(k.durum()["kalan"], 4)

    def test_ortak_pay_baskalarina_kalir(self):
        o = Oturum()
        k = paylasimli(10, 3, 4, oturum=o)
        o.sid = "a"
        for _ in range(6):
            k.acquire()
        o.sid = "b"                            # the next lawyer still gets the common slots
        for _ in range(3):
            k.acquire()
        o.sid = "c"
        k.acquire()
        with self.assertRaises(bic.ButceDoldu) as cm:
            k.acquire()
        self.assertEqual(cm.exception.neden, "pencere")

    def test_oturumsuz_cagiran_payla_sinirlanmaz(self):
        k = paylasimli(10, 3, 4)               # stdio, or a client that sends no session id
        for _ in range(10):
            k.acquire()
        with self.assertRaises(bic.ButceDoldu) as cm:
            k.acquire()
        self.assertEqual(cm.exception.neden, "pencere")

    def test_oturum_cevabi_uc_dilde_ve_onbellegi_soyler(self):
        out = bic.butce_cevabi(bic.ButceDoldu(120.0, "21:40", "oturum", 15, 600.0))
        self.assertEqual(out["kaynak_butcesi"], "dolu")
        self.assertIn("Bu sohbetin Bedesten payı dolu", out["hata_diller"]["tr"])
        self.assertIn("söhbətin Bedesten payı", out["hata_diller"]["az"])
        self.assertIn("share is used up", out["hata_diller"]["en"])
        for metin in out["hata_diller"].values():
            self.assertIn("21:40", metin)
            self.assertIn("ictihat_onbellek", metin)
            self.assertNotIn("—", metin)

    def test_durum_oturumun_kullanimini_gosterir(self):
        o = Oturum()
        o.sid = "a"
        k = paylasimli(10, 3, 4, oturum=o)
        k.acquire()
        d = k.durum()
        self.assertEqual((d["oturum_kullanilan"], d["oturum_istek"], d["ortak_pay"]), (1, 3, 4))
        with mock.patch.dict(os.environ, {"FLY_MACHINE_ID": "d89631ec365648"}):
            self.assertEqual(k.durum()["makine"], "d89631")


class KisaBeklemeTest(unittest.TestCase):
    def test_yer_yakinda_acilacaksa_bir_kez_bekler(self):
        saat = Saat()
        uykular = []

        def uyu(s):
            uykular.append(s)
            saat.t += s

        k = paylasimli(2, 0, 0, bekleme=45.0, saat=saat, uyku=uyu)
        k.acquire()
        saat.t += 570                          # the oldest slot ages out in 30 s
        k.acquire()
        k.acquire()                            # waits about 30 s instead of refusing
        self.assertEqual(len(uykular), 1)
        self.assertAlmostEqual(uykular[0], 30.05, places=2)
        with self.assertRaises(bic.ButceDoldu):  # the next slot is far: refused, no wait
            k.acquire()

    def test_uzak_yer_icin_beklemez(self):
        uykular = []
        k = paylasimli(1, 0, 0, bekleme=45.0, uyku=uykular.append)
        k.acquire()
        with self.assertRaises(bic.ButceDoldu) as cm:
            k.acquire()
        self.assertAlmostEqual(cm.exception.bekle_s, 600.0)
        self.assertEqual(uykular, [])

    def test_429_kapanisinda_beklemez(self):
        uykular = []
        k = paylasimli(10, 0, 0, bekleme=45.0, uyku=uykular.append)
        k.sunucu_429(5)
        with self.assertRaises(bic.ButceDoldu) as cm:
            k.acquire()
        self.assertEqual(cm.exception.neden, "sunucu_429")
        self.assertEqual(uykular, [])


class AramaOnbellegiTest(unittest.TestCase):
    """The same search is not sent twice within its freshness; the search text itself is never kept."""

    def setUp(self):
        self.saat = [DUVAR]
        self.on = bic.AramaOnbellegi(duvar=lambda: self.saat[0])
        self.cagri = []

        def canli(args):
            self.cagri.append(args.get("query"))
            return {"query": args.get("query"), "total": 1, "results": [{"document_id": "7"}],
                    "denenenler": [{"sorgu": "x"}, {"sorgu": "y"}]}

        self.yamalar = [mock.patch.object(bic, "ARAMA_ONBELLEGI", self.on),
                        mock.patch.object(bic, "_search_canli", canli)]
        for y in self.yamalar:
            y.start()

    def tearDown(self):
        for y in self.yamalar:
            y.stop()

    def test_ayni_arama_bir_kez_gider(self):
        ilk = bic.search({"query": "işe iade"})
        self.assertNotIn("onbellek_arama", ilk)
        ikinci = bic.search({"query": "işe iade", "courts": ["DANISTAYKARAR", "YARGITAYKARARI"]})
        self.assertEqual(self.cagri, ["işe iade"])
        self.assertEqual(ikinci["onbellek_arama"]["bedesten_istegi"], 0)
        self.assertNotIn("denenenler", ikinci)
        self.assertEqual(server._bedesten_istek(ikinci), 0)
        self.assertEqual(server._bedesten_istek(ilk), 2)
        bic.search({"query": "işe iade", "page": 2})            # another page is another search
        self.assertEqual(len(self.cagri), 2)

    def test_tazelik_suresi_ve_yeni_sirali_bir_saat(self):
        bic.search({"query": "kira"})
        bic.search({"query": "kira", "sort": "yeni"})
        self.saat[0] += 3601
        bic.search({"query": "kira"})                              # within 24 h: from memory
        bic.search({"query": "kira", "sort": "yeni"})              # newest first: 1 h, sent again
        self.assertEqual(self.cagri, ["kira", "kira", "kira"])
        self.saat[0] += 86400
        bic.search({"query": "kira"})
        self.assertEqual(len(self.cagri), 4)

    def test_butce_doluyken_eski_cevap_yasi_ve_uyarisiyla(self):
        bic.search({"query": "takas"})
        self.saat[0] += 2 * 86400
        dolu = bic.butce_cevabi(bic.ButceDoldu(300.0, "22:15", "pencere", 35, 600.0))
        with mock.patch.object(bic, "_search_canli", lambda a: dolu):
            out = bic.search({"query": "takas"})
        self.assertEqual(out["results"], [{"document_id": "7"}])
        self.assertTrue(out["onbellek_arama"]["bayat"])
        self.assertEqual(out["yeniden_saat"], "22:15")
        self.assertEqual(set(out["bayat_uyari_diller"]), {"tr", "az", "en"})
        self.assertIn("2 gün önce", out["bayat_uyari"])
        self.assertNotIn("error", out)
        self.assertEqual(server._bedesten_istek(out), 0)
        self.saat[0] += 6 * 86400                                   # past 7 days: nothing to give
        with mock.patch.object(bic, "_search_canli", lambda a: dolu):
            self.assertEqual(bic.search({"query": "takas"})["kaynak_butcesi"], "dolu")

    def test_hata_saklanmaz(self):
        with mock.patch.object(bic, "_search_canli", lambda a: {"error": "Bedesten: x"}):
            bic.search({"query": "haciz"})
        bic.search({"query": "haciz"})
        self.assertEqual(self.cagri, ["haciz"])

    def test_arama_metni_saklanmaz_anahtar_tuzlu(self):
        bic.search({"query": "gizli müvekkil konusu"})
        icerik = repr(list(self.on._kayit.keys()))
        self.assertNotIn("gizli", icerik)
        baska = bic.AramaOnbellegi()
        self.assertNotEqual(self.on.anahtar({"query": "a"}), baska.anahtar({"query": "a"}))
        self.assertEqual(len(self.on.anahtar({"query": "a"})), 64)


class DoluCevapTest(unittest.TestCase):
    def setUp(self):
        bic.ARAMA_ONBELLEGI.temizle()
        self.k = kova(1)
        self.k.acquire()
        self.yamalar = [mock.patch.object(bic, "BUCKET", self.k), mock.patch.object(bic._http, "bucket", self.k),
                        mock.patch.object(bedesten_mevzuat._http, "bucket", self.k)]
        for y in self.yamalar:
            y.start()

    def tearDown(self):
        for y in self.yamalar:
            y.stop()

    def _uc_dil(self, out):
        self.assertEqual(out["error_code"], "RATE_LIMITED")
        self.assertTrue(out["unavailable"])
        self.assertEqual(out["kaynak_butcesi"], "dolu")
        self.assertNotIn("results", out)                         # unavailable is not empty
        saat = out["yeniden_saat"]
        self.assertRegex(saat, r"^\d\d:\d\d$")
        self.assertEqual(set(out["hata_diller"]), {"tr", "az", "en"})
        self.assertIn("bütçesi dolu", out["hata_diller"]["tr"])
        self.assertIn("büdcəsi doludur", out["hata_diller"]["az"])
        self.assertIn("budget is full", out["hata_diller"]["en"])
        for metin in out["hata_diller"].values():
            self.assertIn(saat, metin)
            self.assertIn("ictihat_onbellek", metin)
            self.assertNotIn("—", metin)
        self.assertEqual(out["error"], out["hata_diller"]["tr"])
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi"))
        self.assertEqual(out["bedesten_butce"]["kalan"], 0)

    def test_ictihat_ara_hemen_doner_istek_gitmez(self):
        with mock.patch.object(bic._http.opener, "open", side_effect=AssertionError("istek gitmemeli")):
            out = server.t_ictihat_ara({"query": "işe iade"})
        self._uc_dil(out)
        self.assertEqual(out["retry_after_s"], 600)

    def test_ictihat_getir_ve_mevzuat_ayni_cevap(self):
        with mock.patch.object(bic._http.opener, "open", side_effect=AssertionError("istek gitmemeli")):
            self._uc_dil(bic.get({"document_id": "123"}))
        with mock.patch.object(bedesten_mevzuat._http.opener, "open", side_effect=AssertionError("istek gitmemeli")):
            try:
                bedesten_mevzuat._call("/searchDocuments", {"phrase": "x"}, paging=True)
                self.fail("ButceDoldu bekleniyordu")
            except bic.ButceDoldu as exc:
                self._uc_dil(bedesten_mevzuat._hata(exc))

    def test_status_kalan_butceyi_gosterir(self):
        out = server.t_status({})
        self.assertIn("40 istek / 10 dk", out["rate_limits"]["bedesten"])
        self.assertEqual(out["rate_limits"]["bedesten_butce"]["kalan"], 0)
        self.assertTrue(out["rate_limits"]["bedesten_butce"]["dolu"])


class Sunucu429Test(unittest.TestCase):
    def test_429_durur_yinelemez_retry_after_kadar_kapali(self):
        saat = Saat()
        k = kova(40, 600.0, saat)
        h = net.Http("https://bedesten.adalet.gov.tr", {}, bucket=k)
        cagri = []

        def ac(req, timeout=None):
            cagri.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many", {"Retry-After": "900"}, io.BytesIO(b""))

        with mock.patch.object(h.opener, "open", ac), mock.patch.object(net.time, "sleep", lambda s: None), \
                mock.patch.object(net.sinir, "al", lambda url: None):
            with self.assertRaises(net.HttpError) as cm:
                h.request("POST", "/emsal-karar/searchDocuments", data=b"{}", retries=3)
            self.assertEqual(cm.exception.status, 429)
            self.assertEqual(len(cagri), 1)                       # stop: no retry loop
            saat.t += 60
            with self.assertRaises(bic.ButceDoldu) as cm2:        # closed: nothing leaves
                h.request("POST", "/emsal-karar/searchDocuments", data=b"{}")
            self.assertEqual(len(cagri), 1)
        self.assertEqual(cm2.exception.neden, "sunucu_429")
        self.assertAlmostEqual(cm2.exception.bekle_s, 840.0)     # the uncapped Retry-After (900 s) is honoured
        d = k.durum()
        self.assertTrue(d["dolu"])
        self.assertEqual(d["neden"], "sunucu_429")
        saat.t += 841
        self.assertFalse(k.durum().get("dolu"))

    def test_429_pencere_bosalana_dek_kapali(self):
        saat = Saat()
        k = kova(40, 600.0, saat)
        k.acquire()
        saat.t += 500
        k.sunucu_429(5)
        self.assertAlmostEqual(k._kapali_kadar - saat.t, 100.0)   # the window drains later than Retry-After

    def test_429_cevabi_ne_zaman_diyor(self):
        k = kova(40)
        k.sunucu_429(300)
        with mock.patch.object(bic, "BUCKET", k):
            out = bic._http_error(net.HttpError(429, "x", b""))
        self.assertEqual(out["kaynak_butcesi"], "dolu")
        self.assertIn("HTTP 429", out["hata_diller"]["tr"])
        self.assertIn("A140", out["hata_diller"]["en"])
        self.assertEqual(out["retry_after_s"], 300)


class OnbellekDoluykenTest(OnbellekTest):
    """The learning cache answers while the budget is full: a cached decision costs no request."""

    def _dolu(self):
        k = kova(1)
        k.acquire()
        return k

    def _butce_hatasi(self, k):
        def at(path, payload):
            k.acquire()
            raise AssertionError("ulaşılmamalı")
        return at

    def test_onbellekteki_karar_butce_doluyken_okunur(self):
        server.t_ictihat_getir({"document_id": "1"})
        k = self._dolu()
        with mock.patch.object(bic, "BUCKET", k), mock.patch.object(self.fake, "post_json", self._butce_hatasi(k)):
            out = server.t_ictihat_getir({"document_id": "1"})
            self.assertTrue(out["onbellek"])
            self.assertIn("geçerli neden", out["text"])
            yeni = server.t_ictihat_getir({"document_id": "2"})
        self.assertEqual(yeni["kaynak_butcesi"], "dolu")
        self.assertNotIn("text", yeni)

    def test_semantik_onbellektekileri_siralar_yenileri_okumaz(self):
        server.t_ictihat_getir({"document_id": "1"})
        k = self._dolu()
        gercek = self.fake.post_json

        def ara_ama_getirme(path, payload):
            if path.endswith("searchDocuments"):
                return gercek(path, payload)
            k.acquire()
            raise AssertionError("ulaşılmamalı")

        with mock.patch.object(bic, "BUCKET", k), mock.patch.object(self.fake, "post_json", ara_ama_getirme):
            out = server.t_ictihat_semantik({"query": "işe iade", "initial_keyword": "işe iade", "max_docs": 3})
        self.assertEqual((out["onbellekten"], out["fetched"]), (1, 0))
        self.assertEqual([r["document_id"] for r in out["results"]], ["1"])
        self.assertEqual(out["bedesten_istek"], 1)               # the search; the refused fetch is not counted
        self.assertIn("bütçesi dolu", out["butce_notu"])
        self.assertEqual(set(out["butce_notu_diller"]), {"tr", "az", "en"})
        self.assertIn("kalan", out["bedesten_butce"])

    def test_semantik_arama_da_doluysa_hata_doner(self):
        k = self._dolu()
        with mock.patch.object(bic, "BUCKET", k), mock.patch.object(self.fake, "post_json", self._butce_hatasi(k)):
            out = server.t_ictihat_semantik({"query": "işe iade", "initial_keyword": "işe iade",
                                             "ifadeler": ["son çare"]})
        self.assertEqual(out["kaynak_butcesi"], "dolu")
        self.assertEqual(out["bedesten_istek"], 0)
        self.assertNotIn("results", out)


# Only the new cases run here; the inherited cache tests run in their own module.
for _ad in [a for a in dir(OnbellekTest) if a.startswith("test_")]:
    if not hasattr(OnbellekDoluykenTest, _ad) or getattr(OnbellekDoluykenTest, _ad) is getattr(OnbellekTest, _ad):
        setattr(OnbellekDoluykenTest, _ad, None)
del OnbellekTest


if __name__ == "__main__":
    unittest.main()
