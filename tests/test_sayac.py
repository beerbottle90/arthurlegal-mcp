"""Kimliksiz kullanım sayacı (sayac.py, T107) — ağa çıkmaz; yalnız 127.0.0.1'de sahte sayaç ucu, unittest.

    python3 -m unittest discover -s tests -p test_sayac.py -v        # depo kökünden

Kanıtlananlar: aile çevirisi; yalnız canlı uygulamada, adres ve anahtarla açılması; sayılan ve sayılmayan
yöntemler; açıkken yanıtların ve başlıkların master'ın (dc1a16d) mcpcore'uyla bayt bayt aynı olması; sahte
sayaç ucuna giden gövdenin yalnız izin verilen anahtarları taşıması ve araç girdisini, IP'yi, User-Agent'ı,
oturum kimliğini taşımaması; uç düşükken ya da yavaşken aracın aynen ve beklemeden dönmesi; yeniden deneme
numarası; bellek sınırı; kapanış gönderimi; 23 mcpcore.py kopyasının aynı kalması.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import signal
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTLER = os.path.join(KOK, "tests")
for _yol in (TESTLER, KOK):
    if _yol not in sys.path:
        sys.path.insert(0, _yol)

import mcpcore  # noqa: E402
import sayac  # noqa: E402
from mcpcore import Dispatcher, McpError, Tool  # noqa: E402
from test_denetim import (TABAN_BLOB, TABAN_MCPCORE, _ayir, _ham_istek, _rpc,  # noqa: E402
                          _sunucu, _tarihsiz)

SERVER_PY = os.path.join(KOK, "server.py")
SAAT = 1_796_940_000.0     # 2026-12-11 01:00 Türkiye; testler gün değişiminden etkilenmesin
DENEME_METNI = "KIMLIK-DENEME-7781"
DENEME_UA = "Claude-User/1.0 (KIMLIK-UA-5521)"
DENEME_OTURUM = "KIMLIK-OTURUM-3141"


def _arac(ad, sonuc=None, hata=None, tool_sinifi=Tool):
    def handler(args):
        if hata is not None:
            raise hata
        return sonuc(args) if callable(sonuc) else sonuc
    return tool_sinifi(ad, "açıklama: " + ad, {"type": "object", "properties": {}}, handler)


def _araclar(modul=mcpcore):
    return [_arac("tr_mevzuat_getir", lambda a: {"page": 1, "text": "MADDE 1- (1) Çalışanın önalım",
                                                 "girdi": a}, tool_sinifi=modul.Tool),
            _arac("hata", hata=modul.McpError("RATE_LIMITED: HTTP 429"), tool_sinifi=modul.Tool)]


class _SahteUc:
    """127.0.0.1'de sahte /api/sunucu-sayac: gelen her isteği (başlıklar, ham gövde) saklar."""

    def __init__(self, durumlar=(204,), gecikme=0.0):
        self.gelenler = []
        self.durumlar = list(durumlar)
        self.gecikme = gecikme
        ust = self

        class Isleyici(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):  # noqa: N802
                ham = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                ust.gelenler.append({"basliklar": dict(self.headers.items()), "ham": ham})
                if ust.gecikme:
                    time.sleep(ust.gecikme)
                durum = ust.durumlar.pop(0) if len(ust.durumlar) > 1 else ust.durumlar[0]
                self.send_response(durum)
                self.send_header("Content-Length", "0")
                self.end_headers()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Isleyici)
        self.url = "http://127.0.0.1:%d/api/sunucu-sayac" % self.httpd.server_address[1]

    def __enter__(self):
        self.is_ = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05},
                                    daemon=True)
        self.is_.start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.is_.join(5)

    def govdeler(self):
        return [json.loads(g["ham"]) for g in self.gelenler]


def _sayac(url="http://127.0.0.1:9/yok", **kw):
    kw.setdefault("saat", lambda: SAAT)
    return sayac.Sayac(url, "deneme-anahtari", **kw)


class _Temel(unittest.TestCase):
    def setUp(self):
        mcpcore._baglam.__dict__.clear()

    def tearDown(self):
        mcpcore._baglam.__dict__.clear()

    @contextlib.contextmanager
    def sessiz(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            yield out, err


# --------------------------------------------------------------------------- #
# A. Aile, gün, açılma koşulu                                                  #
# --------------------------------------------------------------------------- #
class AileTest(_Temel):
    def test_denetim_her_zaman_once(self):
        self.assertEqual(sayac.aile("dagitim", None), "denetim")
        self.assertEqual(sayac.aile("dagitim", "Claude-User/1.0"), "denetim")
        self.assertEqual(sayac.aile("claude-ai", "ArthurLegal-dagitim/1.0"), "denetim")
        self.assertEqual(sayac.aile(None, "ArthurLegal-dagitim/1.0"), "denetim")

    def test_al_kurulumu(self):
        self.assertEqual(sayac.aile("arthurlegal-yerel", "Python-urllib/3.11"), "al-kurulum")
        self.assertEqual(sayac.aile(None, "ArthurLegal-Yerel/3.7.0"), "al-kurulum")

    def test_claude_chatgpt_diger(self):
        for ad, beklenen in (("claude-ai", "claude"), ("Claude Desktop", "claude"), ("anthropic-mcp", "claude"),
                             ("openai-mcp", "chatgpt"), ("ChatGPT", "chatgpt"), ("codex-mcp-client", "chatgpt"),
                             ("mcp-inspector", "diger"), ("", "diger"), (None, "diger")):
            with self.subTest(ad=ad):
                self.assertEqual(sayac.aile(ad, None), beklenen)
        self.assertEqual(sayac.aile(None, "Claude-User (+https://support.anthropic.com/)"), "claude")
        self.assertEqual(sayac.aile(None, "openai-mcp/1.0.0"), "chatgpt")
        self.assertEqual(sayac.aile(None, "python-httpx/0.28.1"), "diger")
        self.assertEqual(sayac.aile(None, None), "diger")

    def test_ev_tani_ile_ayni_kural(self):
        """Claude/ChatGPT ayrımı arayuz/al_arayuz.py ev_tani ile aynı kalmalı."""
        sys.path.insert(0, os.path.join(KOK, "arayuz"))
        try:
            import al_arayuz
        finally:
            sys.path.remove(os.path.join(KOK, "arayuz"))
        for ad in ("claude-ai", "Claude", "anthropic", "openai-mcp", "ChatGPT", "Codex", "claude-openai",
                   "inspector", ""):
            with self.subTest(ad=ad):
                self.assertEqual(sayac.aile(ad, None), al_arayuz.ev_tani({"name": ad}) or "diger")

    def test_turkiye_gunu(self):
        # 2026-12-10 21:00 UTC = 2026-12-11 00:00 Türkiye
        self.assertEqual(sayac.turkiye_gunu(1_796_936_400.0), "2026-12-11")
        self.assertEqual(sayac.turkiye_gunu(1_796_936_399.0), "2026-12-10")


class OrtamTest(_Temel):
    TAM = {"FLY_APP_NAME": "arthurlegal-mcp", "SAYAC_URL": "https://arthurlegal.ai/api/sunucu-sayac",
           "SAYAC_ANAHTARI": "x"}

    def test_yalniz_uc_kosul_birlikte(self):
        self.assertIsInstance(sayac.ortamdan(self.TAM), sayac.Sayac)
        for eksik in ({"FLY_APP_NAME": None}, {"FLY_APP_NAME": "arthurlegal-mcp-denetim"},
                      {"FLY_APP_NAME": "baska"}, {"SAYAC_URL": None}, {"SAYAC_URL": ""},
                      {"SAYAC_URL": "http://arthurlegal.ai/api/sunucu-sayac"}, {"SAYAC_ANAHTARI": None},
                      {"SAYAC_ANAHTARI": "  "}):
            ortam = dict(self.TAM)
            for k, v in eksik.items():
                if v is None:
                    ortam.pop(k)
                else:
                    ortam[k] = v
            with self.subTest(**{k: str(v) for k, v in eksik.items()}):
                self.assertIsNone(sayac.ortamdan(ortam))

    def test_bu_bilgisayarda_ve_ci_da_kapali(self):
        ortam = {k: v for k, v in os.environ.items() if k not in ("FLY_APP_NAME",)}
        self.assertIsNone(sayac.ortamdan(ortam))

    def test_fly_toml_adres_ve_uygulama_adi(self):
        with open(os.path.join(KOK, "fly.toml"), encoding="utf-8") as f:
            metin = f.read()
        self.assertEqual(re.findall(r'(?m)^app\s*=\s*"([^"]+)"', metin), [sayac.CANLI_UYGULAMA])
        self.assertEqual(re.findall(r'(?m)^\s*SAYAC_URL\s*=\s*"([^"]+)"', metin),
                         ["https://arthurlegal.ai/api/sunucu-sayac"])
        self.assertNotIn("SAYAC_ANAHTARI", re.sub(r"(?m)^\s*#.*$", "", metin))   # anahtar yalnız gizli değer


# --------------------------------------------------------------------------- #
# B. Ne sayılır, ne sayılmaz                                                   #
# --------------------------------------------------------------------------- #
class SaymaTest(_Temel):
    def _disp(self, s, uc="mcp", modul=mcpcore):
        return s.dispatcher(uc)(_araclar(modul), name="arthurlegal-mcp", version="1.0.1", instructions="t")

    def test_oturum_arac_hata_ve_sayilmayanlar(self):
        s = _sayac()
        d = self._disp(s, "dizin")
        mcpcore._baglam.user_agent = DENEME_UA
        d.handle(_rpc(1, "initialize", protocolVersion="2025-06-18", clientInfo={"name": "claude-ai"}))
        d.handle(_rpc(None, "notifications/initialized"))
        d.handle(_rpc(2, "tools/list"))
        d.handle(_rpc(3, "ping"))
        d.handle(_rpc(4, "resources/list"))
        d.handle(_rpc(5, "tools/call", name="tr_mevzuat_getir", arguments={"q": DENEME_METNI}))
        d.handle(_rpc(6, "tools/call", name="tr_mevzuat_getir", arguments={}))
        d.handle(_rpc(7, "tools/call", name="hata", arguments={}))
        d.handle(_rpc(8, "tools/call", name="olmayan_arac", arguments={}))
        d.handle(_rpc(None, "tools/call", name="tr_mevzuat_getir", arguments={}))   # bildirim: yanıt yok
        d.handle(_rpc(9, "bilinmeyen/yontem"))
        gun = sayac.turkiye_gunu(SAAT)
        self.assertEqual(s.anlik(), {
            (gun, "dizin", "claude", "oturum", ""): 1,
            (gun, "dizin", "claude", "arac", "tr_mevzuat_getir"): 2,
            (gun, "dizin", "claude", "arac-hata", "hata"): 1,
        })
        self.assertNotIn(DENEME_METNI, repr(s.anlik()))

    def test_yanit_duz_dispatcherla_ayni_nesne_icerigi(self):
        s = _sayac()
        sayan, duz = self._disp(s), Dispatcher(_araclar(), "arthurlegal-mcp", "1.0.1", "t")
        for m in (_rpc(1, "initialize", clientInfo={"name": "x"}), _rpc(2, "tools/list"),
                  _rpc(3, "tools/call", name="tr_mevzuat_getir", arguments={"a": 1}),
                  _rpc(4, "tools/call", name="hata", arguments={}), _rpc(5, "tools/call", name="yok"),
                  _rpc(None, "notifications/initialized")):
            with self.subTest(m=m.get("method")):
                self.assertEqual(sayan.handle(dict(m)), duz.handle(dict(m)))

    def test_sayim_hatasi_yaniti_bozmaz(self):
        s = _sayac()
        d = self._disp(s)
        with self.sessiz() as (_, err), mock.patch.object(s, "artir", side_effect=RuntimeError("bozuk")):
            yanit = d.handle(_rpc(1, "tools/call", name="tr_mevzuat_getir", arguments={}))
        self.assertIn("result", yanit)
        self.assertEqual(err.getvalue(), "sayac: sayım başarısız (RuntimeError)\n")

    def test_bozuk_mesajda_davranis_ayni(self):
        s = _sayac()
        # İstek nesnesi olmayan mesaja düz Dispatcher -32600 döner; sayaçlı olan aynısını döner ve saymaz.
        for m in ([], 5, "x"):
            with self.subTest(m=m):
                beklenen = Dispatcher(_araclar(), "a", "1").handle(m)
                self.assertEqual(beklenen["error"]["code"], -32600)
                self.assertEqual(self._disp(s).handle(m), beklenen)
        self.assertEqual(s.anlik(), {})

    def test_satir_siniri_tasma(self):
        s = _sayac(satir_siniri=2)
        for ad in ("a1", "a2", "a3", "a4"):
            s.artir("mcp", "claude", "arac", ad)
        gun = sayac.turkiye_gunu(SAAT)
        self.assertEqual(s.anlik(), {(gun, "mcp", "claude", "arac", "a1"): 1,
                                     (gun, "mcp", "claude", "arac", "a2"): 1,
                                     (gun, "mcp", "diger", "arac", "tasma"): 2})

    def test_gecikme_10000_artirim_50_ms_alti(self):
        s = sayac.Sayac("http://127.0.0.1:9/yok", "k")
        bas = time.perf_counter()
        for _ in range(10_000):
            s.artir("mcp", "claude", "arac", "tr_ictihat_ara")
        sure = (time.perf_counter() - bas) * 1000
        sys.stderr.write("\n  10.000 artırım: %.1f ms\n" % sure)
        self.assertLess(sure, 50)


class SureTest(_Temel):
    def test_dilim_sinirlari(self):
        for saniye, tur in ((0, "sure-1"), (1, "sure-1"), (1.001, "sure-2"), (2, "sure-2"), (5, "sure-5"),
                            (5.1, "sure-10"), (30, "sure-30"), (60, "sure-60"), (100, "sure-100"), (100.1, "sure-uzun")):
            with self.subTest(saniye=saniye):
                self.assertEqual(sayac.sure_turu(saniye), tur)
        self.assertTrue(all(re.fullmatch(r"sure-(\d+|uzun)", t) for t in sayac.SURE_TURLERI))
        self.assertFalse(set(sayac.SURE_TURLERI) & set(sayac.TURLER))

    def test_her_arac_cagrisi_bir_dilime_yazilir_hata_dahil(self):
        s = _sayac()
        d = s.dispatcher("mcp")(_araclar(), "a", "1")
        saat = [100.0]
        ust = Dispatcher.handle

        def yavas(self_, msg):
            saat[0] += {1: 0.4, 2: 7.0, 3: 120.0}.get(msg.get("id"), 50.0)
            return ust(self_, msg)
        with mock.patch.object(Dispatcher, "handle", yavas), \
                mock.patch.object(sayac.time, "monotonic", lambda: saat[0]):
            d.handle(_rpc(1, "tools/call", name="tr_mevzuat_getir", arguments={"q": DENEME_METNI}))
            d.handle(_rpc(2, "tools/call", name="tr_mevzuat_getir", arguments={}))
            d.handle(_rpc(3, "tools/call", name="hata", arguments={}))
            d.handle(_rpc(4, "initialize", clientInfo={"name": "claude-ai"}))
            d.handle(_rpc(5, "tools/list"))
            d.handle(_rpc(6, "tools/call", name="olmayan_arac", arguments={}))
        gun = sayac.turkiye_gunu(SAAT)
        self.assertEqual(s.anlik_sureler(), {
            (gun, "mcp", "diger", "sure-1", "tr_mevzuat_getir"): 1,
            (gun, "mcp", "diger", "sure-10", "tr_mevzuat_getir"): 1,
            (gun, "mcp", "diger", "sure-uzun", "hata"): 1,
        })
        cagri = sum(n for k, n in s.anlik().items() if k[3] in ("arac", "arac-hata"))
        self.assertEqual(sum(s.anlik_sureler().values()), cagri)

    def test_sureleri_tanimayan_site_sayimlari_dusurmez(self):
        with _SahteUc(durumlar=(204, 400)) as uc, self.sessiz() as (_, err):
            s = _sayac(uc.url)
            s.artir("mcp", "claude", "arac", "a1")
            s.artir("mcp", "claude", "sure-2", "a1")
            self.assertTrue(s.gonder())
        g = uc.govdeler()
        self.assertEqual([[r["tur"] for r in x["satirlar"]] for x in g], [["arac"], ["sure-2"]])
        self.assertEqual(s.bekleyen_satir(), 0)
        self.assertEqual(err.getvalue(), "sayac: gönderim reddedildi (HTTP 400), 1 satır bırakıldı\n")

    def test_sure_satirlari_sayim_sinirini_doldurmaz(self):
        s = _sayac(satir_siniri=1)
        s.artir("mcp", "claude", "sure-1", "a1")
        s.artir("mcp", "claude", "sure-2", "a1")
        s.artir("mcp", "claude", "arac", "a1")
        gun = sayac.turkiye_gunu(SAAT)
        self.assertEqual(s.anlik(), {(gun, "mcp", "claude", "arac", "a1"): 1})
        self.assertEqual(s.anlik_sureler(), {(gun, "mcp", "claude", "sure-1", "a1"): 1,
                                             (gun, "mcp", "diger", "sure-2", "tasma"): 1})


# --------------------------------------------------------------------------- #
# C. Bayt eşitliği: sayaç AÇIKKEN yanıtlar master'ın mcpcore'uyla aynı         #
# --------------------------------------------------------------------------- #
class BaytEsitligiTest(_Temel):
    @unittest.skipUnless(os.path.exists(TABAN_MCPCORE), "taban mcpcore kopyası yok")
    def test_sayac_acikken_yanitlar_ve_basliklar_bayt_bayt_ayni(self):
        with open(TABAN_MCPCORE, "rb") as f:
            veri = f.read().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha1(b"blob %d\0" % len(veri) + veri).hexdigest(), TABAN_BLOB)
        spec = importlib.util.spec_from_file_location("mcpcore_taban", TABAN_MCPCORE)
        taban = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(taban)

        cagri = _rpc(4, "tools/call", name="tr_mevzuat_getir", arguments={"mevzuat_id": DENEME_METNI})
        ua = (("User-Agent", DENEME_UA),)
        istekler = [
            ("POST", "/mcp", _rpc(1, "initialize", protocolVersion="2025-06-18",
                                  clientInfo={"name": "claude-ai", "version": "1"}), ua),
            ("POST", "/mcp", _rpc(None, "notifications/initialized"), ua),
            ("POST", "/mcp", _rpc(2, "tools/list"), ()),
            ("POST", "/mcp", cagri, ua),
            ("POST", "/mcp", cagri, (("Mcp-Session-Id", DENEME_OTURUM), ("User-Agent", "ArthurLegal-dagitim/1.0"))),
            ("POST", "/mcp", _rpc(5, "tools/call", name="hata", arguments={}), ()),
            ("POST", "/mcp", _rpc(6, "tools/call", name="olmayan", arguments={}), ()),
            ("POST", "/mcp", [_rpc(6, "initialize"), _rpc(7, "ping"), cagri,
                              _rpc(None, "notifications/cancelled", requestId=4)], ()),
            ("POST", "/mcp", b"{bozuk", ()),
            ("GET", "/health", None, ()),
            ("GET", "/", None, ()),
            ("GET", "/mcp", None, ()),
            ("POST", "/mcp", _rpc(8, "resources/list"), ()),
            ("POST", "/mcp", _rpc(9, "resources/read", uri="ui://arthurlegal/kart.html"), ()),
            ("POST", "/directory/mcp", _rpc(10, "initialize", protocolVersion="2025-06-18",
                                            clientInfo={"name": "openai-mcp"}), ()),
            ("POST", "/directory/mcp", cagri, ()),
            ("POST", "/openai/mcp", cagri, (("User-Agent", "openai-mcp/1.0.0"),)),
        ]

        def calistir(modul, s=None):
            gorunum = modul.Resource("ui://arthurlegal/kart.html", "kart", "<p>kart</p>", mime_type="text/html")
            kur = (lambda uc: s.dispatcher(uc)) if s else (lambda uc: modul.Dispatcher)
            disp = kur("mcp")(_araclar(modul), "arthurlegal-mcp", "1.0.1", instructions="talimat",
                              resources=[gorunum])
            dizin = kur("dizin")(_araclar(modul)[:1], "arthurlegal-mcp", "1.0.1", instructions="dizin")
            openai = kur("openai")(_araclar(modul)[:1], "arthurlegal-mcp", "1.0.1", instructions="openai")
            with _sunucu(modul._make_handler(disp, {"/directory/mcp": dizin, "/openai/mcp": openai})) as port:
                return [_tarihsiz(_ham_istek(port, y, p, g, b)) for y, p, g, b in istekler]

        s = _sayac()
        with self.sessiz() as (out, err):
            acik, eski = calistir(mcpcore, s), calistir(taban)
        self.assertEqual(len(acik), len(istekler))
        for i, (a, b) in enumerate(zip(acik, eski)):
            self.assertEqual(a, b, "istek %d farklı" % i)
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))
        gun = sayac.turkiye_gunu(SAAT)
        self.assertEqual(s.anlik(), {
            (gun, "mcp", "claude", "oturum", ""): 1,
            (gun, "mcp", "diger", "oturum", ""): 1,                       # toplu istekteki initialize
            (gun, "mcp", "claude", "arac", "tr_mevzuat_getir"): 1,
            (gun, "mcp", "denetim", "arac", "tr_mevzuat_getir"): 1,
            (gun, "mcp", "diger", "arac", "tr_mevzuat_getir"): 1,         # toplu istekteki çağrı
            (gun, "mcp", "diger", "arac-hata", "hata"): 1,
            (gun, "dizin", "chatgpt", "oturum", ""): 1,
            (gun, "dizin", "diger", "arac", "tr_mevzuat_getir"): 1,
            (gun, "openai", "chatgpt", "arac", "tr_mevzuat_getir"): 1,
        })


class YonlendirmeTest(_Temel):
    def test_yonlendirme_izlenmez_anahtar_baska_adrese_gitmez(self):
        gelen = []

        class Isleyici(BaseHTTPRequestHandler):
            def _yanit(self):
                gelen.append((self.command, self.path, self.headers.get("Authorization")))
                if self.path == "/api/sunucu-sayac":
                    self.send_response(302)
                    self.send_header("Location", "http://127.0.0.1:%d/baska" % self.server.server_port)
                else:
                    self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_GET = do_POST = _yanit

            def log_message(self, *a):
                pass

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Isleyici)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            s = sayac.Sayac("http://127.0.0.1:%d/api/sunucu-sayac" % httpd.server_address[1], "deneme-anahtari")
            durum = s._post("k", [], 5)
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertEqual(durum, 302)
        self.assertEqual(gelen, [("POST", "/api/sunucu-sayac", "Bearer deneme-anahtari")])


# --------------------------------------------------------------------------- #
# D. Uçtan uca: gerçek HTTP sunucu + sahte sayaç ucu                           #
# --------------------------------------------------------------------------- #
class UctanUcaTest(_Temel):
    def _trafik(self, s):
        disp = s.dispatcher("mcp")(_araclar(), "arthurlegal-mcp", "1.0.1", "t")
        dizin = s.dispatcher("dizin")(_araclar()[:1], "arthurlegal-mcp", "1.0.1", "d")
        openai = s.dispatcher("openai")(_araclar()[:1], "arthurlegal-mcp", "1.0.1", "o")
        kimlikli = (("User-Agent", DENEME_UA), ("Mcp-Session-Id", DENEME_OTURUM),
                    ("X-Forwarded-For", "203.0.113.77"), ("Fly-Client-IP", "203.0.113.77"))
        with _sunucu(mcpcore._make_handler(disp, {"/directory/mcp": dizin, "/openai/mcp": openai})) as port:
            yanitlar = []
            for yol, govde, bas in (
                    ("/mcp", _rpc(1, "initialize", clientInfo={"name": "claude-ai " + DENEME_METNI}), kimlikli),
                    ("/mcp", _rpc(2, "tools/call", name="tr_mevzuat_getir",
                                  arguments={"q": DENEME_METNI, "ip": "203.0.113.77"}), kimlikli),
                    ("/mcp", _rpc(3, "tools/call", name="hata", arguments={"q": DENEME_METNI}), kimlikli),
                    ("/directory/mcp", _rpc(4, "initialize", clientInfo={"name": "dagitim"}),
                     (("User-Agent", "ArthurLegal-dagitim/1.0"),)),
                    ("/openai/mcp", _rpc(5, "tools/call", name="tr_mevzuat_getir", arguments={"x": DENEME_METNI}),
                     (("User-Agent", "openai-mcp/1.0.0"),))):
                yanitlar.append(_ayir(_ham_istek(port, "POST", yol, govde, bas)))
        return yanitlar

    def test_govde_yalniz_izinli_anahtarlar_kimlik_yok(self):
        with _SahteUc() as uc:
            s = _sayac(uc.url)
            yanitlar = self._trafik(s)
            self.assertTrue(all(d == 200 for d, _, _ in yanitlar))
            self.assertIn(DENEME_METNI.encode(), yanitlar[1][2])          # araç girdiyi aldı (yanıtta)
            self.assertTrue(s.gonder())
        self.assertEqual(len(uc.gelenler), 2)                              # sayımlar, sonra süreler
        for gelen in uc.gelenler:
            govde = json.loads(gelen["ham"])
            self.assertEqual(set(govde), set(sayac.GOVDE_ALANLARI))
            self.assertRegex(govde["gonderim"], r"^[0-9a-f]{32}$")
            for satir in govde["satirlar"]:
                self.assertEqual(list(satir), list(sayac.ALANLAR))
            ham = gelen["ham"].decode("ascii")
            for yasak in (DENEME_METNI, "KIMLIK", "203.0.113.77", "127.0.0.1", DENEME_UA, "Claude-User",
                          DENEME_OTURUM, "openai-mcp", "ArthurLegal-dagitim", "dagitim", "session", "ip",
                          "user_agent", "arguments"):
                self.assertNotIn(yasak, ham, yasak)
        gelen = uc.gelenler[0]
        govde = json.loads(gelen["ham"])
        ham = gelen["ham"].decode("ascii")
        gun = sayac.turkiye_gunu(SAAT)
        self.assertEqual(govde["satirlar"], [
            {"gun": gun, "uc": "dizin", "aile": "denetim", "tur": "oturum", "ad": "", "adet": 1},
            {"gun": gun, "uc": "mcp", "aile": "claude", "tur": "arac", "ad": "tr_mevzuat_getir", "adet": 1},
            {"gun": gun, "uc": "mcp", "aile": "claude", "tur": "arac-hata", "ad": "hata", "adet": 1},
            {"gun": gun, "uc": "mcp", "aile": "claude", "tur": "oturum", "ad": "", "adet": 1},
            {"gun": gun, "uc": "openai", "aile": "chatgpt", "tur": "arac", "ad": "tr_mevzuat_getir", "adet": 1},
        ])
        self.assertEqual(uc.govdeler()[1]["satirlar"], [
            {"gun": gun, "uc": "mcp", "aile": "claude", "tur": "sure-1", "ad": "hata", "adet": 1},
            {"gun": gun, "uc": "mcp", "aile": "claude", "tur": "sure-1", "ad": "tr_mevzuat_getir", "adet": 1},
            {"gun": gun, "uc": "openai", "aile": "chatgpt", "tur": "sure-1", "ad": "tr_mevzuat_getir", "adet": 1},
        ])
        self.assertEqual(gelen["basliklar"]["Authorization"], "Bearer deneme-anahtari")
        self.assertEqual(gelen["basliklar"]["User-Agent"], sayac.UA)
        self.assertEqual(gelen["basliklar"]["Content-Type"], "application/json")
        sys.stderr.write("\n  sahte uca giden gövde: %s\n" % ham)

    def test_gonderilecek_yoksa_istek_yok(self):
        with _SahteUc() as uc:
            self.assertTrue(_sayac(uc.url).gonder())
        self.assertEqual(uc.gelenler, [])

    def test_uc_duskunken_ayni_numarayla_yeniden_ve_yeni_sayilar_sonra(self):
        with _SahteUc(durumlar=(503, 204, 204)) as uc:
            s = _sayac(uc.url)
            s.artir("mcp", "claude", "arac", "a1")
            self.assertFalse(s.gonder())
            self.assertEqual(s.bekleyen_satir(), 1)
            s.artir("mcp", "claude", "arac", "a1")                     # yeni sayı ayrı pakete gider
            self.assertTrue(s.gonder())
            self.assertEqual(s.bekleyen_satir(), 0)
        g = uc.govdeler()
        self.assertEqual(len(g), 3)
        self.assertEqual(g[0], g[1])                                    # aynı numara, aynı satırlar
        self.assertNotEqual(g[2]["gonderim"], g[0]["gonderim"])
        self.assertEqual([r["adet"] for r in g[2]["satirlar"]], [1])

    def test_kalici_red_paketi_birakir(self):
        for kod in (400, 401, 413):
            with self.subTest(kod=kod), _SahteUc(durumlar=(kod,)) as uc, self.sessiz() as (_, err):
                s = _sayac(uc.url)
                s.artir("mcp", "claude", "arac", "a1")
                self.assertTrue(s.gonder())
                self.assertEqual(s.bekleyen_satir(), 0)
                self.assertEqual(err.getvalue(), "sayac: gönderim reddedildi (HTTP %d), 1 satır bırakıldı\n" % kod)

    def test_ag_hatasi_ve_zaman_asimi_bekletir_arac_beklemez(self):
        s = _sayac("http://127.0.0.1:9/kapali", istek_siniri=1.0)
        s.artir("mcp", "claude", "arac", "a1")
        self.assertFalse(s.gonder())
        self.assertEqual(s.bekleyen_satir(), 1)
        with _SahteUc(gecikme=1.5) as uc:
            s = _sayac(uc.url, istek_siniri=0.5)
            s.artir("mcp", "claude", "arac", "a1")
            d = s.dispatcher("mcp")(_araclar(), "a", "1")
            sonuc = {}

            def gonderici():
                sonuc["ok"] = s.gonder()
            t = threading.Thread(target=gonderici)
            t.start()
            time.sleep(0.1)                                             # gönderim ağda asılıyken
            bas = time.perf_counter()
            yanit = d.handle(_rpc(1, "tools/call", name="tr_mevzuat_getir", arguments={}))
            sure = time.perf_counter() - bas
            t.join(5)
        self.assertIn("result", yanit)
        self.assertLess(sure, 0.05)                                     # araç gönderimi beklemedi
        self.assertFalse(sonuc["ok"])
        self.assertEqual(s.bekleyen_satir(), 1)
        self.assertEqual(sum(s.anlik().values()), 1)                    # yeni çağrı sözlükte

    def test_paketler_gonderim_basina_satir_siniri(self):
        with _SahteUc() as uc:
            s = _sayac(uc.url, paket_satiri=2)
            for ad in ("a1", "a2", "a3", "a4", "a5"):
                s.artir("mcp", "claude", "arac", ad)
            self.assertTrue(s.gonder())
        g = uc.govdeler()
        self.assertEqual([len(x["satirlar"]) for x in g], [2, 2, 1])
        self.assertEqual(len({x["gonderim"] for x in g}), 3)


# --------------------------------------------------------------------------- #
# E. Kapanış gönderimi ve server.py anahtarı                                   #
# --------------------------------------------------------------------------- #
class KapanisTest(_Temel):
    def test_sinyalde_once_gonderir_sonra_eski_davranis(self):
        onceki = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
        try:
            with _SahteUc() as uc:
                s = _sayac(uc.url, aralik=3600)
                s.baslat()
                s.artir("mcp", "claude", "arac", "a1")
                isleyici = signal.getsignal(signal.SIGINT)
                self.assertIsNot(isleyici, onceki[signal.SIGINT])
                with self.assertRaises(KeyboardInterrupt):           # SIGINT'in eski davranışı sürer
                    isleyici(signal.SIGINT, None)
                s.durdur()
            self.assertEqual(len(uc.gelenler), 1)
            self.assertEqual(json.loads(uc.gelenler[0]["ham"])["satirlar"][0]["ad"], "a1")
        finally:
            for k, v in onceki.items():
                signal.signal(k, v)

    def test_kapanis_siniri(self):
        with _SahteUc(gecikme=2.0) as uc:
            s = _sayac(uc.url)
            s.artir("mcp", "claude", "arac", "a1")
            bas = time.monotonic()
            self.assertFalse(s.gonder(0.5))
            self.assertLess(time.monotonic() - bas, 1.5)


class ServerAnahtariTest(_Temel):
    def _ana_blok(self, ortam_ek):
        """server.py __main__ bloğunun tamamı (AST'den); ağır parçalar ve run sahte (test_denetim ile aynı yol)."""
        with open(SERVER_PY, encoding="utf-8") as f:
            agac = ast.parse(f.read(), SERVER_PY)
        (ana,) = [n for n in agac.body if isinstance(n, ast.If) and "__main__" in ast.unparse(n.test)]
        kod = compile(ast.Module(body=ana.body, type_ignores=[]), SERVER_PY, "exec")
        araclar = _araclar()
        cagrilar = []
        ad_alani = {
            "os": os, "sys": sys, "__version__": "1.6.0", "Dispatcher": Dispatcher,
            "DIRECTORY_PATH": "/directory/mcp", "INSTRUCTIONS_HEADER": "talimat", "_instructions": [],
            "_tools": araclar, "_loaded": [], "_failed": [], "_resources": [], "build": lambda: None,
            "_warm_resident": lambda: None, "_warm_epdk": lambda: None,
            "build_directory": lambda: (araclar[:1], "dizin", []), "OPENAI_PATH": "/openai/mcp",
            "build_openai": lambda: (araclar[:1], "openai", []),
            "run": lambda tools, **kw: cagrilar.append(kw),
        }
        ortam = {k: v for k, v in os.environ.items()
                 if k not in ("AUDIT_LOG", "FLY_APP_NAME", "SAYAC_URL", "SAYAC_ANAHTARI")}
        ortam.update(ortam_ek)
        with mock.patch.dict(os.environ, ortam, clear=True), self.sessiz() as (out, err), \
                mock.patch.object(sayac.Sayac, "baslat") as baslat, \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("ağ isteği")):
            exec(kod, ad_alani)
        (kw,) = cagrilar
        return kw, baslat, err.getvalue()

    def test_kapaliyken_duz_dispatcher_ve_ek_arguman_yok(self):
        for ortam in ({}, {"FLY_APP_NAME": "arthurlegal-mcp"},
                      {"FLY_APP_NAME": "arthurlegal-mcp", "SAYAC_URL": "https://arthurlegal.ai/api/sunucu-sayac"},
                      {"FLY_APP_NAME": "arthurlegal-mcp-denetim", "SAYAC_URL": "https://a/b", "SAYAC_ANAHTARI": "k"}):
            with self.subTest(**ortam):
                kw, baslat, err = self._ana_blok(ortam)
                self.assertEqual(set(kw), {"name", "version", "instructions", "resources", "routes"})
                self.assertEqual({type(d) for d in kw["routes"].values()}, {Dispatcher})
                baslat.assert_not_called()
                self.assertNotIn("sayac", err)

    def test_acikken_uc_uc_sayar(self):
        kw, baslat, err = self._ana_blok({"FLY_APP_NAME": "arthurlegal-mcp", "SAYAC_ANAHTARI": "k",
                                          "SAYAC_URL": "https://arthurlegal.ai/api/sunucu-sayac"})
        baslat.assert_called_once_with()
        self.assertEqual({p: (type(d), d._uc) for p, d in kw["routes"].items()},
                         {"/directory/mcp": (sayac.SayanDispatcher, "dizin"),
                          "/openai/mcp": (sayac.SayanDispatcher, "openai")})
        ana = kw["dispatcher_sinifi"](_araclar(), name="arthurlegal-mcp", version="1")
        self.assertEqual((type(ana), ana._uc), (sayac.SayanDispatcher, "mcp"))
        self.assertIn("kullanım sayacı açık", err)
        self.assertNotIn("k\n", err)                                     # anahtar yazılmaz


# --------------------------------------------------------------------------- #
# F. mcpcore kopyaları                                                         #
# --------------------------------------------------------------------------- #
class KopyaTest(unittest.TestCase):
    def test_23_mcpcore_kopyasi_ayni(self):
        kopyalar = []
        for kok, dizinler, dosyalar in os.walk(KOK):
            dizinler[:] = [d for d in dizinler if not d.startswith(".") and d not in ("tests", "__pycache__")]
            if "mcpcore.py" in dosyalar:
                with open(os.path.join(kok, "mcpcore.py"), "rb") as f:
                    kopyalar.append((os.path.relpath(kok, KOK), hashlib.sha256(f.read()).hexdigest()))
        self.assertEqual(len(kopyalar), 23, kopyalar)
        self.assertEqual(len({h for _, h in kopyalar}), 1, kopyalar)

    def test_gercek_arac_adlari_worker_bicimine_uyar(self):
        """Üç uçtaki bütün araç adları Worker'ın kabul ettiği biçimde (uymayan ad sayılmazdı)."""
        os.environ.setdefault("DE_ELI_URL", "off")
        import server
        if not server._tools:
            server.build()
        adlar = {t.name for t in server._tools}
        adlar |= {t.name for t in server.build_directory()[0]} | {t.name for t in server.build_openai()[0]}
        self.assertGreater(len(adlar), 50)
        self.assertEqual(sorted(a for a in adlar if not sayac.AD_BICIMI.match(a)), [])

    def test_istek_ua_varsayilan_bos_ve_kayit_yok(self):
        mcpcore._baglam.__dict__.clear()
        self.assertIsNone(mcpcore.istek_ua())


if __name__ == "__main__":
    unittest.main()
