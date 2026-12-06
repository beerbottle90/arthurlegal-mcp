"""T063: kaynak sınırı (sinir.py) ve net.Http, mcpcore bağlantısı. Ağa çıkmaz: saat ve uyku sahte, açıcı taklit."""

import io
import os
import sys
import threading
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mcpcore  # noqa: E402
import net  # noqa: E402
import sinir  # noqa: E402


class _Saat:
    def __init__(self):
        self.t = 1000.0
        self.uykular = []

    def __call__(self):
        return self.t

    def uyu(self, s):
        self.uykular.append(round(s, 3))
        self.t += s


_TEK = {"KAYNAK_MAKINE_SAYISI": "1"}       # tablo değerlerini doğrudan okuyan testler tek makine kabul eder


def _sinir(saat, gun="2026-12-06", **kw):
    gunler = {"g": gun}
    s = sinir.KaynakSiniri("ornek.gov.tr", saat=saat, uyku=saat.uyu, gun=lambda: gunler["g"], **kw)
    return s, gunler


class Aralik(unittest.TestCase):
    def test_istekler_arasi_en_az_aralik(self):
        saat = _Saat()
        s, _ = _sinir(saat, aralik_s=2.0)
        s.gir(); s.cik(200)
        saat.t += 0.5
        s.gir(); s.cik(200)
        self.assertEqual(saat.uykular, [1.5])            # önceki istek bitişinden 2 sn

    def test_aralik_iki_saniyenin_altina_inmez(self):
        s, _ = _sinir(_Saat(), aralik_s=0.2)
        self.assertEqual(s.aralik_s, 2.0)
        with mock.patch.dict(os.environ, _TEK):
            self.assertEqual(sinir.ayar("bilinmeyen.gov.tr")["aralik_s"], 2.0)
            self.assertEqual(sinir.ayar("bedesten.adalet.gov.tr")["aralik_s"], 3.5)

    def test_aralik_bekleme_sinirini_asarsa_hata(self):
        saat = _Saat()
        s, _ = _sinir(saat, aralik_s=60.0, bekleme_s=5.0)
        s.gir(); s.cik(200)
        with self.assertRaises(sinir.SinirDoldu) as c:
            s.gir()
        self.assertIn("UPSTREAM_RATE_LIMIT", str(c.exception))
        saat.t += 61
        s.gir(); s.cik(200)


class TekIstek(unittest.TestCase):
    def test_ayni_anda_tek_istek(self):
        s = sinir.KaynakSiniri("ornek.gov.tr", bekleme_s=0.2)
        s.gir()                                           # ilk istek sürüyor
        sonuc = {}

        def ikinci():
            try:
                s.gir()
                sonuc["girdi"] = True
                s.cik(200)
            except sinir.SinirDoldu as exc:
                sonuc["hata"] = str(exc)

        t = threading.Thread(target=ikinci)
        t.start(); t.join(5)
        self.assertIn("önceki istek sürüyor", sonuc.get("hata", ""))
        s.cik(200)

    def test_cik_sirayi_birakir(self):
        saat = _Saat()
        s, _ = _sinir(saat)
        for _ in range(3):
            s.gir(); s.cik(200)
        self.assertEqual(s.durum()["bugun"], 3)


class Gunluk(unittest.TestCase):
    def test_gunluk_ust_sinir_ve_gun_donumu(self):
        saat = _Saat()
        s, gunler = _sinir(saat, gunluk=2)
        for _ in range(2):
            s.gir(); s.cik(200)
            saat.t += 10
        with self.assertRaises(sinir.SinirDoldu) as c:
            s.gir()
        self.assertIn("günlük üst sınır 2", str(c.exception))
        gunler["g"] = "2026-12-07"
        s.gir(); s.cik(200)

    def test_ortam_degiskeni_yalniz_daraltir(self):
        with mock.patch.dict(os.environ, {"KAYNAK_GUNLUK_ADALET_GOV_TR": "10", **_TEK}):
            self.assertEqual(sinir.ayar("bedesten.adalet.gov.tr")["gunluk"], 10)
        with mock.patch.dict(os.environ, {"KAYNAK_GUNLUK_ADALET_GOV_TR": "999999", **_TEK}):
            self.assertEqual(sinir.ayar("bedesten.adalet.gov.tr")["gunluk"], 6000)


class RetryAfter(unittest.TestCase):
    def test_429_retry_after_beklenir(self):
        saat = _Saat()
        s, _ = _sinir(saat)
        s.gir(); s.cik(429, "120")
        saat.t += 30
        with self.assertRaises(sinir.SinirDoldu) as c:
            s.gir()
        self.assertIn("Retry-After", str(c.exception))
        self.assertAlmostEqual(c.exception.bekle_s, 90, delta=1)
        saat.t += 91
        s.gir(); s.cik(200)

    def test_503_tarihli_retry_after(self):
        self.assertGreater(sinir._retry_after_s("Wed, 21 Oct 2099 07:28:00 GMT"), 0)
        self.assertEqual(sinir._retry_after_s("bozuk"), 0.0)

    def test_retry_after_ust_siniri(self):
        saat = _Saat()
        s, _ = _sinir(saat)
        s.gir(); s.cik(503, "999999")
        self.assertLessEqual(s.durum()["bekleme_kalan_s"], sinir.RETRY_AFTER_EN_COK)


class ArdisikHata(unittest.TestCase):
    def test_uc_hatada_durur_basari_sayaci_sifirlar(self):
        saat = _Saat()
        s, _ = _sinir(saat)
        for kod in (500, 0):
            s.gir(); s.cik(kod)
        s.gir(); s.cik(200)                               # başarı sıfırlar
        for kod in (502, 0, 504):
            s.gir(); s.cik(kod)
        with self.assertRaises(sinir.SinirDoldu) as c:
            s.gir()
        self.assertIn("art arda 3 hata", str(c.exception))
        saat.t += sinir.DURMA_S + 1
        s.gir(); s.cik(200)

    def test_404_hata_sayilmaz(self):
        saat = _Saat()
        s, _ = _sinir(saat)
        for _ in range(4):
            s.gir(); s.cik(404)
        s.gir(); s.cik(200)


class _Yanit(io.BytesIO):
    status = 200
    headers = {}

    def geturl(self):
        return "https://ornek.gov.tr/x"

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class HttpBaglantisi(unittest.TestCase):
    def setUp(self):
        sinir.sifirla()
        self.saat = _Saat()
        sinir._KAYIT["ornek.gov.tr"] = sinir.KaynakSiniri("ornek.gov.tr", gunluk=2, saat=self.saat,
                                                          uyku=self.saat.uyu)
        self.h = net.Http("https://ornek.gov.tr", allowed_domains=["ornek.gov.tr"])

    def tearDown(self):
        sinir.sifirla()

    def test_yerel_adres_sinirsiz(self):
        self.assertIsNone(sinir.al("http://127.0.0.1:8790/mcp"))
        self.assertIsNone(sinir.al("http://localhost:1/"))

    def test_ayni_alan_tek_sinir(self):
        sinir.sifirla()
        self.assertIs(sinir.al("https://bedesten.adalet.gov.tr/a"), sinir.al("https://www.adalet.gov.tr/b"))

    def test_gunluk_sinir_429_ve_uyari(self):
        with mock.patch.object(self.h.opener, "open", lambda req, timeout=None: _Yanit(b"ok")):
            self.h.request("GET", "/a"); self.h.request("GET", "/b")
            with self.assertRaises(net.HttpError) as c:
                self.h.request("GET", "/c")
        self.assertEqual(c.exception.status, 429)
        self.assertIn("UPSTREAM_RATE_LIMIT", str(c.exception))
        self.assertIn("UYARI: veri çekilemedi, teyidiniz gerekli: https://ornek.gov.tr/", str(c.exception))
        self.assertEqual(self.saat.uykular, [2.0])        # ikinci istek 2 sn bekledi

    def test_503_retry_after_yeniden_denenmez(self):
        cagri = []

        def ac(req, timeout=None):
            cagri.append(1)
            raise urllib.error.HTTPError(req.full_url, 503, "x", {"Retry-After": "40"}, io.BytesIO(b""))

        with mock.patch.object(self.h.opener, "open", ac):
            with self.assertRaises(net.HttpError) as c:
                self.h.request("GET", "/a", retries=1)
        self.assertEqual(c.exception.status, 503)
        self.assertEqual(len(cagri), 1)
        self.assertGreater(sinir._KAYIT["ornek.gov.tr"].durum()["bekleme_kalan_s"], 30)

    def test_ag_hatasi_sayilir(self):
        def ac(req, timeout=None):
            raise urllib.error.URLError("timed out")

        with mock.patch.object(self.h.opener, "open", ac), mock.patch.object(net.time, "sleep", lambda s: None):
            for _ in range(2):
                with self.assertRaises(net.HttpError):
                    self.h.request("GET", "/a", retries=0)
        self.assertEqual(sinir._KAYIT["ornek.gov.tr"].durum()["ardisik_hata"], 2)


class MakineSayisi(unittest.TestCase):
    """r3 N3: tablo bütün sunucunun toplamı; her makine payını alır, toplam kurala sığar."""

    _ADLAR = ("KAYNAK_MAKINE_SAYISI", "TKGM_MAKINE_SAYISI", "FLY_APP_NAME")

    def _ortam(self, **kw):
        temiz = {k: v for k, v in os.environ.items() if k not in self._ADLAR}
        temiz.update(kw)
        return mock.patch.dict(os.environ, temiz, clear=True)

    def test_yerelde_tek_makine(self):
        with self._ortam():
            self.assertEqual(sinir.makine_sayisi(), 1)
            a = sinir.ayar("bedesten.adalet.gov.tr")
        self.assertEqual((a["aralik_s"], a["gunluk"], a["makine"]), (3.5, 6000, 1))

    def test_fly_toml_iki_makine_araligi_carpar_gunlugu_boler(self):
        with self._ortam(TKGM_MAKINE_SAYISI="2"):
            a = sinir.ayar("bedesten.adalet.gov.tr")
            b = sinir.ayar("bilinmeyen.gov.tr")
        self.assertEqual((a["aralik_s"], a["gunluk"]), (7.0, 3000))
        self.assertEqual((b["aralik_s"], b["gunluk"]), (4.0, 500))
        self.assertEqual(a["gunluk"] * 2, 6000)                 # iki makinenin toplamı tablodaki sınır

    def test_fly_adi_varsa_degisken_yoksa_iki(self):
        with self._ortam(FLY_APP_NAME="arthurlegal-mcp"):
            self.assertEqual(sinir.makine_sayisi(), 2)

    def test_kaynak_degiskeni_once_gecersiz_deger_siki_tarafta(self):
        with self._ortam(KAYNAK_MAKINE_SAYISI="3", TKGM_MAKINE_SAYISI="1"):
            self.assertEqual(sinir.makine_sayisi(), 3)
        for kotu in ("0", "-1", "iki"):
            with self._ortam(KAYNAK_MAKINE_SAYISI=kotu):
                self.assertEqual(sinir.makine_sayisi(), 2)

    def test_ortam_daraltmasi_toplama_uygulanir_sonra_bolunur(self):
        with self._ortam(TKGM_MAKINE_SAYISI="2", KAYNAK_GUNLUK_ADALET_GOV_TR="10"):
            self.assertEqual(sinir.ayar("bedesten.adalet.gov.tr")["gunluk"], 5)

    def test_al_yeni_sinira_makine_payini_verir(self):
        sinir.sifirla()
        try:
            with self._ortam(TKGM_MAKINE_SAYISI="2"):
                s = sinir.al("https://www.resmigazete.gov.tr/x")
            self.assertEqual((s.aralik_s, s.gunluk), (4.0, 750))
        finally:
            sinir.sifirla()


class RequestKurulumu(unittest.TestCase):
    """r3 N1: Request kurulamazsa (geçersiz başlık) sınır bırakılır, sıradaki istek beklemeden girer."""

    def setUp(self):
        sinir.sifirla()
        self.saat = _Saat()
        sinir._KAYIT["ornek.gov.tr"] = sinir.KaynakSiniri("ornek.gov.tr", saat=self.saat, uyku=self.saat.uyu)
        self.h = net.Http("https://ornek.gov.tr", allowed_domains=["ornek.gov.tr"])

    def tearDown(self):
        sinir.sifirla()

    def test_kurulum_hatasi_kilidi_birakir(self):
        def kotu(*a, **kw):
            raise ValueError("geçersiz başlık")

        with mock.patch.object(net.urllib.request, "Request", kotu):
            with self.assertRaises(ValueError):
                self.h.request("GET", "/a")
        with mock.patch.object(self.h.opener, "open", lambda req, timeout=None: _Yanit(b"ok")):
            self.assertEqual(self.h.request("GET", "/b")[0], 200)   # "önceki istek sürüyor" değil


class McpEsitleme(unittest.TestCase):
    def test_kaynak_kodu_ne_olursa_olsun_esitlenir(self):
        msg = sinir.mesaj("bedesten.adalet.gov.tr", "günlük üst sınır 6000 istek doldu", 3600)
        out = mcpcore.sinir_esitle({"error": "Bedesten hız sınırı: HTTP 429 from u: " + msg,
                                    "error_code": "RATE_LIMITED", "retry_after_s": 30})
        self.assertEqual(out["error_code"], "UPSTREAM_RATE_LIMIT")
        self.assertEqual(out["retry_after_s"], 3600)
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: https://bedesten.adalet.gov.tr/")

    def test_kalem_listesi_ve_dokunulmayan_sonuc(self):
        msg = sinir.mesaj("ornek.gov.tr", "x", 5)
        out = mcpcore.sinir_esitle({"items": [{"ok": False, "error_code": "UPSTREAM_ERROR", "message": msg},
                                              {"ok": True}]})
        self.assertEqual(out["items"][0]["error_code"], "UPSTREAM_RATE_LIMIT")
        self.assertNotIn("error_code", out["items"][1])
        self.assertEqual(mcpcore.sinir_esitle({"error": "başka", "error_code": "NOT_FOUND"})["error_code"],
                         "NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
