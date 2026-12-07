"""canli_kaynak: her istek sınır katmanından geçer, yalnız izinli ana bilgisayara gider, tek denenir (T088).

Bu dizindeki kopya asıl kopyadır; öteki dört arka uçtaki kopyalar kök ``tests/test_canli_kaynak_kopyalari.py`` ile
bayt bayt denetlenir.
"""

from __future__ import annotations

import io
import os
import sys
import unittest
import urllib.error
import urllib.request
from email.message import Message
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import it_sahte as s  # noqa: E402

ck = s.ck


class _Kapi:
    def __init__(self, gunluk, olay, dolu=None):
        self.olay, self.dolu = olay, dolu

    def gir(self):
        self.olay.append("gir")
        if self.dolu:
            raise self.dolu

    def cik(self, durum=200, retry_after=None):
        self.olay.append(("cik", durum, retry_after))


class _SahteSinir:
    """sinir.py ile aynı yüz: al, SinirDoldu, mesaj."""

    class SinirDoldu(Exception):
        def __init__(self, host, neden, bekle_s):
            super().__init__(neden)
            self.host, self.neden, self.bekle_s = host, neden, bekle_s

    def __init__(self, dolu=False):
        self.olay = []
        self._dolu = self.SinirDoldu("hudoc.echr.coe.int", "istekler arası en az 2.0 sn", 1.5) if dolu else None

    def al(self, url):
        self.olay.append(("al", url))
        return _Kapi(1000, self.olay, self._dolu)

    @staticmethod
    def mesaj(host, neden, bekle_s):
        return "UPSTREAM_RATE_LIMIT: %s (%s). UYARI: veri çekilemedi, teyidiniz gerekli: https://%s/" % (
            host, neden, host)


class _Yanit(io.BytesIO):
    status = 200
    headers = Message()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class GondermeTest(unittest.TestCase):
    URL = "https://hudoc.echr.coe.int/app/query/results?query=x"

    def setUp(self) -> None:
        self.eski = sys.modules.get("sinir")

    def tearDown(self) -> None:
        if self.eski is None:
            sys.modules.pop("sinir", None)
        else:
            sys.modules["sinir"] = self.eski
        s.birak()

    def _gonder(self, opener):
        with mock.patch.object(urllib.request, "build_opener", return_value=opener):
            return ck._gonder("GET", self.URL, None, {"User-Agent": ck.UA}, 5, 1000, ("hudoc.echr.coe.int",))

    def test_once_sinir_sonra_istek_sonra_cikis(self) -> None:
        sinir = _SahteSinir()
        sys.modules["sinir"] = sinir
        opener = mock.Mock()
        opener.open.side_effect = lambda req, timeout: (sinir.olay.append("open"), _Yanit(b'{"a":1}'))[1]
        durum, _, veri = self._gonder(opener)
        self.assertEqual((durum, veri), (200, b'{"a":1}'))
        self.assertEqual(sinir.olay, [("al", self.URL), "gir", "open", ("cik", 200, None)])

    def test_sinir_doluysa_istek_gitmez(self) -> None:
        sinir = _SahteSinir(dolu=True)
        sys.modules["sinir"] = sinir
        opener = mock.Mock()
        with self.assertRaises(ck.KaynakHatasi) as cm:
            self._gonder(opener)
        self.assertEqual(cm.exception.kod, "UPSTREAM_RATE_LIMIT")
        self.assertIn("UYARI: veri çekilemedi", cm.exception.mesaj)
        opener.open.assert_not_called()

    def test_http_hatasi_eslenir_ve_retry_after_iletilir(self) -> None:
        for kod, beklenen in ((404, "NOT_FOUND"), (429, "UPSTREAM_RATE_LIMIT"), (403, "UPSTREAM_REFUSED"),
                              (500, "UPSTREAM_ERROR")):
            sinir = _SahteSinir()
            sys.modules["sinir"] = sinir
            bas = Message()
            bas["Retry-After"] = "7"
            opener = mock.Mock()
            opener.open.side_effect = urllib.error.HTTPError(self.URL, kod, "x", bas, io.BytesIO(b"hata"))
            with self.assertRaises(ck.KaynakHatasi) as cm:
                self._gonder(opener)
            self.assertEqual(cm.exception.kod, beklenen)
            self.assertEqual(sinir.olay[-1], ("cik", kod, "7"))
            self.assertEqual(opener.open.call_count, 1)  # yeniden deneme yok

    def test_buyuk_yanit_okunmaz(self) -> None:
        sys.modules["sinir"] = _SahteSinir()
        opener = mock.Mock()
        opener.open.return_value = _Yanit(b"x" * 2000)
        with self.assertRaises(ck.KaynakHatasi) as cm:
            self._gonder(opener)
        self.assertEqual(cm.exception.kod, "UPSTREAM_ERROR")

    def test_hicbir_yonlendirme_izlenmez(self) -> None:
        # Aynı ana bilgisayar da olsa: http'ye düşürme, başka kapı, kullanıcı bilgili adres (güvenlik incelemesi L1).
        y = ck._Yonlendirme(("hudoc.echr.coe.int",))
        req = urllib.request.Request(self.URL)
        for hedef in ("https://evil.example/x", "https://hudoc.echr.coe.int/eng?i=001-1",
                      "http://hudoc.echr.coe.int/x", "ftp://hudoc.echr.coe.int/x", "https://hudoc.echr.coe.int:8443/",
                      "https://evil.example\\@hudoc.echr.coe.int/x"):
            with self.assertRaises(ck.KaynakHatasi) as cm:
                y.redirect_request(req, None, 302, "Found", Message(), hedef)
            self.assertEqual(cm.exception.kod, "UPSTREAM_ERROR")
            self.assertIn("izlenmedi", cm.exception.mesaj)

    def test_yonlendirmede_ikinci_istek_gitmez(self) -> None:
        # Gerçek bir yerel sunucu 302 döndürür: istemci tek istek gönderir ve sınır kapısından bir kez çıkar.
        import http.server
        import threading

        gelen = []

        class _Isleyici(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 (http.server imzası)
                gelen.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/ikinci")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass

        sunucu = http.server.HTTPServer(("127.0.0.1", 0), _Isleyici)
        threading.Thread(target=sunucu.serve_forever, daemon=True).start()
        try:
            sinir = _SahteSinir()
            sys.modules["sinir"] = sinir
            url = "http://127.0.0.1:%d/ilk" % sunucu.server_address[1]
            with self.assertRaises(ck.KaynakHatasi) as cm:
                ck._gonder("GET", url, None, {"User-Agent": ck.UA}, 5, 1000, ("127.0.0.1",))
            self.assertIn("HTTP 302", cm.exception.mesaj)
            self.assertEqual(gelen, ["/ilk"])
            self.assertEqual([o for o in sinir.olay if o == "gir"], ["gir"])
            self.assertEqual(sinir.olay[-1][0], "cik")
        finally:
            sunucu.shutdown()
            sunucu.server_close()


class GercekSinirTest(unittest.TestCase):
    def test_gercek_sinir_dosyasi_ve_varsayilanlar(self) -> None:
        eski = sys.modules.pop("sinir", None)
        try:
            mod = ck.sinir_modulu()
            self.assertTrue(mod.__file__.replace("\\", "/").endswith("arthur-tr-hukuk-mcp/sinir.py"))
            for url in ("https://api.normattiva.it/x", "https://hudoc.echr.coe.int/x",
                        "https://opendata.eselpoint.gov.cz/sparql", "https://rozhodnuti.justice.cz/api/x",
                        "https://adilet.zan.kz/api/documents/by-ngr/K", "https://knesset.gov.il/Odata/x"):
                kapi = mod.al(url)
                self.assertIsNotNone(kapi, url)
                self.assertGreaterEqual(kapi.aralik_s, 2.0, url)
                self.assertLessEqual(kapi.gunluk, 1000 * 2, url)
        finally:
            if eski is not None:
                sys.modules["sinir"] = eski


class IstekTest(unittest.TestCase):
    def tearDown(self) -> None:
        s.birak()

    def test_izinli_olmayan_adres_reddedilir(self) -> None:
        sahte = s.kur([])
        for url in ("http://api.normattiva.it/x", "https://evil.example/x", "https://api.normattiva.it.evil/x"):
            with self.assertRaises(ck.KaynakHatasi):
                ck.istek("GET", url, izinli=("api.normattiva.it",))
        self.assertEqual(sahte.istekler, [])

    def test_acik_istemci_adi_ve_json_govde(self) -> None:
        sahte = s.kur([(("x",), b"{}")])
        ck.istek("POST", "https://api.normattiva.it/x", izinli=("api.normattiva.it",), govde={"a": "ç"})
        bas = sahte.istekler[0]["headers"]
        self.assertEqual(bas["User-Agent"], ck.UA)
        self.assertNotIn("Mozilla", bas["User-Agent"])
        self.assertEqual(bas["Content-Type"], "application/json")
        self.assertEqual(sahte.istekler[0]["body"], '{"a": "ç"}')

    def test_onbellek_ayni_istegi_tekrarlamaz_hatayi_saklamaz(self) -> None:
        sahte = s.kur([(("/iyi",), b"{}"), (("/kotu",), 500)])
        for _ in range(3):
            ck.json_al("GET", "https://api.normattiva.it/iyi", izinli=("api.normattiva.it",))
        self.assertEqual(len(sahte.istekler), 1)
        for _ in range(2):
            with self.assertRaises(ck.KaynakHatasi):
                ck.json_al("GET", "https://api.normattiva.it/kotu", izinli=("api.normattiva.it",))
        self.assertEqual(len(sahte.istekler), 3)

    def test_onbellek_bayt_ile_sinirli(self) -> None:
        # Güvenlik incelemesi M1: beş arka uç tek önbelleği paylaşır; toplam bayt ve tek kayıt boyutu sınırlı.
        rotalar = [(("/k%d" % i,), b"x" * 1000) for i in range(8)] + [(("/buyuk",), b"y" * 2000)]
        with mock.patch.object(ck, "ONBELLEK_TOPLAM_BAYT", 3500), mock.patch.object(ck, "ONBELLEK_KAYIT_BAYT", 1500):
            sahte = s.kur(rotalar)
            for i in range(8):
                ck.istek("GET", "https://api.normattiva.it/k%d" % i, izinli=("api.normattiva.it",))
                self.assertLessEqual(ck.onbellek_durumu()["bayt"], 3500)
            self.assertEqual(ck.onbellek_durumu()["kayit"], 3)
            ck.istek("GET", "https://api.normattiva.it/k7", izinli=("api.normattiva.it",))
            self.assertEqual(len(sahte.istekler), 8)  # en yenisi önbellekte
            for _ in range(2):
                ck.istek("GET", "https://api.normattiva.it/buyuk", izinli=("api.normattiva.it",))
            self.assertEqual(len(sahte.istekler), 10)  # büyük yanıt saklanmaz
            self.assertEqual(ck.onbellek_durumu()["kayit"], 3)

    def test_suresi_gecen_kayit_eklemede_atilir(self) -> None:
        s.kur([])
        sonuc = (200, {}, b"z" * 100)
        ck._onbellege_koy(("GET", "https://a/1", b""), 0.0, sonuc)
        ck._onbellege_koy(("GET", "https://a/2", b""), 10.0, sonuc)
        self.assertEqual(ck.onbellek_durumu()["kayit"], 2)
        ck._onbellege_koy(("GET", "https://a/3", b""), ck.ONBELLEK_S + 5.0, sonuc)
        self.assertEqual(ck.onbellek_durumu()["kayit"], 2)  # 1 atıldı, 2 ve 3 kaldı
        ck._onbellege_koy(("GET", "https://a/3", b""), ck.ONBELLEK_S + 6.0, sonuc)
        self.assertEqual(ck.onbellek_durumu(), {"kayit": 2, "bayt": 2 * (len("https://a/2") + 100)})

    def test_json_olmayan_yanit(self) -> None:
        s.kur([(("x",), b"<html>")])
        with self.assertRaises(ck.KaynakHatasi) as cm:
            ck.json_al("GET", "https://api.normattiva.it/x", izinli=("api.normattiva.it",))
        self.assertEqual(cm.exception.kod, "UPSTREAM_ERROR")


class SonucTest(unittest.TestCase):
    def test_uc_dilli_uyari_ve_bulunamadi(self) -> None:
        out = ck.hata_sonucu(ck.KaynakHatasi("UPSTREAM_ERROR", "HTTP 500"), "https://kaynak.example/")
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: https://kaynak.example/")
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})
        self.assertTrue(all("https://kaynak.example/" in v for v in out["uyari_diller"].values()))
        out = ck.hata_sonucu(ck.KaynakHatasi("NOT_FOUND", "HTTP 404"), "https://kaynak.example/")
        self.assertFalse(out["found"])
        self.assertEqual(out["uyarilar"][0]["kod"], "NOT_FOUND")

    def test_html_metne(self) -> None:
        t = ck.html_metne("<head><title>x</title></head><script>alert(1)</script><p>Bir&nbsp;iki</p><p>üç</p>")
        self.assertEqual(t, "Bir iki\nüç")
        t = ck.html_metne("<SCRIPT type=x>a</script ><Style>b</STYLE><header>Baş</header><p>son</p>")
        self.assertEqual(t, "Baş son")  # <header> bir <head> değildir, atılmaz
        # Kapanmayan blok metni yutmaz (</head> yazılmamış sayfa gövdeyi kaybetmez).
        self.assertEqual(ck.html_metne("<head><title>x</title><p>gövde</p>"), "x gövde")

    def test_bozuk_html_dogrusal(self) -> None:
        # Güvenlik incelemesi L2: eski desenler 80 bin "<" ile 4 sn sürüyordu (ikinci dereceden).
        import time as _t

        for bozuk in ("<" * 200000, "<script" * 50000, "<style>" * 50000 + "x", "<a " * 100000,
                      "<head>" * 30000 + "</head>"):
            bas = _t.perf_counter()
            ck.html_metne(bozuk)
            self.assertLess(_t.perf_counter() - bas, 1.5, bozuk[:12])

    def test_parcala_kotu_girdi(self) -> None:
        out = ck.parcala("a" * 1000, "abc", None)
        self.assertEqual((out["offset"], out["total_chars"], out["next_offset"]), (0, 1000, None))
        out = ck.parcala("a" * 1000, 400, 10)
        self.assertEqual((len(out["text"]), out["next_offset"]), (500, 900))

    def test_tam_sayi_tasma(self) -> None:
        # JSON çözücü Infinity kabul eder; int(inf) OverflowError verir (güvenlik incelemesi I2).
        self.assertEqual(ck.tam_sayi(float("inf"), 10, 1, 20), 10)
        self.assertEqual(ck.tam_sayi(float("nan"), 10, 1, 20), 10)
        self.assertEqual(ck.tam_sayi("15", 10, 1, 20), 15)

    def test_metinde_tire_yok(self) -> None:
        for sablon in (ck.UYARI, ck.BULUNAMADI):
            for metin in sablon.values():
                self.assertNotRegex(metin, "[–—]| - ")


if __name__ == "__main__":
    unittest.main()
