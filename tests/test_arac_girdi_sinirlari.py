"""Araç girdisinin sınırları ve araç başına kapatma düğmesi (mcpcore).

Sınır: her metin ve liste alanı tools/list'te bir üst sınırla görünür (şema kendisi koymadıysa metinde 4.000 karakter,
listede 1.000 öğe; cevap, dosya ve soru alanları daha geniş). Daha uzun değer, NaN/Infinity, NUL karakteri ve metin
beklenen yerde liste ya da nesne işleyiciye ulaşmadan araç hatası olarak döner; model kısaltıp yeniden deneyebilir.

Kapatma: MCP_KAPALI_ARACLAR'daki araç (ad, "önek*" ya da "*") listede kalır, her çağrıya kısa bir hata döner.

    python -m unittest tests.test_arac_girdi_sinirlari
"""

from __future__ import annotations

import json
import math
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import mcpcore  # noqa: E402


def _cagri(dagitici, ad, args):
    return dagitici.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                            "params": {"name": ad, "arguments": args}})


def _metin(yanit):
    return yanit["result"]["content"][0]["text"]


SEMA = {"type": "object", "properties": {
    "sorgu": {"type": "string"},
    "kisa": {"type": "string", "maxLength": 10},
    "tur": {"type": "string", "enum": ["a", "b"]},
    "kalip": {"type": "string", "pattern": "^[0-9]+$"},
    "adet": {"type": "integer"},
    "oran": {"type": "number"},
    "liste": {"type": "array", "items": {"type": "string"}},
    "nesne": {"type": "object", "properties": {"not": {"type": "string"}}},
    "bos_ya_da_metin": {"type": ["string", "null"]},
}}


class Kayit:
    def __init__(self):
        self.gelen = []

    def __call__(self, args):
        self.gelen.append(args)
        return {"tamam": True}


class SemaSinirlariTesti(unittest.TestCase):
    def setUp(self):
        self.isleyici = Kayit()
        self.arac = mcpcore.Tool("tr_dene", "Dener.", SEMA, self.isleyici)
        self.ozellik = self.arac.input_schema["properties"]

    def test_sinirsiz_metin_ve_liste_varsayilan_alir(self):
        self.assertEqual(self.ozellik["sorgu"]["maxLength"], mcpcore.VARSAYILAN_METIN_SINIRI)
        self.assertEqual(self.ozellik["kalip"]["maxLength"], mcpcore.VARSAYILAN_METIN_SINIRI)
        self.assertEqual(self.ozellik["liste"]["maxItems"], mcpcore.VARSAYILAN_LISTE_SINIRI)
        self.assertEqual(self.ozellik["liste"]["items"]["maxLength"], mcpcore.VARSAYILAN_METIN_SINIRI)
        self.assertEqual(self.ozellik["nesne"]["properties"]["not"]["maxLength"], mcpcore.VARSAYILAN_METIN_SINIRI)
        self.assertEqual(self.ozellik["bos_ya_da_metin"]["maxLength"], mcpcore.VARSAYILAN_METIN_SINIRI)

    def test_kendi_siniri_enum_ve_sayi_dokunulmaz(self):
        self.assertEqual(self.ozellik["kisa"]["maxLength"], 10)
        self.assertNotIn("maxLength", self.ozellik["tur"])
        self.assertNotIn("maxLength", self.ozellik["adet"])

    def test_verilen_sema_degismez(self):
        self.assertNotIn("maxLength", SEMA["properties"]["sorgu"])

    def test_genis_alan(self):
        with mock.patch.dict(mcpcore.GENIS_ALANLAR, {("tr_genis", "nesne.not"): 50_000, ("tr_genis", "liste"): 7}):
            arac = mcpcore.Tool("tr_genis", "Dener.", SEMA, Kayit())
        ozellik = arac.input_schema["properties"]
        self.assertEqual(ozellik["nesne"]["properties"]["not"]["maxLength"], 50_000)
        self.assertEqual(ozellik["liste"]["maxItems"], 7)
        self.assertEqual(ozellik["sorgu"]["maxLength"], mcpcore.VARSAYILAN_METIN_SINIRI)

    def test_tools_list_sinirlari_gosterir(self):
        dagitici = mcpcore.Dispatcher([self.arac], name="t", version="0")
        liste = dagitici.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        self.assertEqual(liste[0]["inputSchema"]["properties"]["sorgu"]["maxLength"], mcpcore.VARSAYILAN_METIN_SINIRI)


class CagriDenetimiTesti(unittest.TestCase):
    def setUp(self):
        self.isleyici = Kayit()
        self.dagitici = mcpcore.Dispatcher([mcpcore.Tool("tr_dene", "Dener.", SEMA, self.isleyici)],
                                           name="t", version="0")

    def reddedilir(self, args, parca):
        yanit = _cagri(self.dagitici, "tr_dene", args)
        self.assertTrue(yanit["result"].get("isError"), yanit)
        self.assertIn("Invalid arguments", _metin(yanit))
        self.assertIn(parca, _metin(yanit))
        self.assertLess(len(_metin(yanit)), 300)
        self.assertEqual(self.isleyici.gelen, [], "geçersiz girdi işleyiciye ulaştı")

    def test_gecerli_girdi_isleyiciye_gider(self):
        args = {"sorgu": "kira tespit davası", "kisa": "0123456789", "tur": "a", "adet": 3, "oran": 1.5,
                "liste": ["x"] * 1000, "nesne": {"not": "n"}, "bos_ya_da_metin": None, "tanimsiz": 5}
        yanit = _cagri(self.dagitici, "tr_dene", args)
        self.assertNotIn("isError", yanit["result"])
        self.assertEqual(self.isleyici.gelen, [args])

    def test_uzun_metin(self):
        self.reddedilir({"sorgu": "x" * 1_000_000}, "arguments.sorgu is longer than 4000 characters (1000000)")

    def test_kendi_sinirindan_uzun(self):
        self.reddedilir({"kisa": "x" * 11}, "arguments.kisa is longer than 10")

    def test_tanimsiz_alanda_uzun_metin(self):
        self.reddedilir({"tanimsiz": "x" * 5000}, "arguments.tanimsiz")

    def test_enum_alaninda_uzun_metin(self):
        self.reddedilir({"tur": "a" * 5000}, "arguments.tur")

    def test_ic_ice_uzun_metin(self):
        self.reddedilir({"nesne": {"not": "x" * 5000}}, "arguments.nesne.not")
        self.reddedilir({"liste": ["kısa", "x" * 5000]}, "arguments.liste[1]")

    def test_fazla_oge(self):
        self.reddedilir({"liste": ["x"] * 1001}, "arguments.liste has more than 1000 items")

    def test_nan_ve_sonsuz(self):
        for deger in (math.nan, math.inf, -math.inf):
            self.reddedilir({"oran": deger}, "finite")
        self.reddedilir({"tanimsiz": [{"a": math.inf}]}, "arguments.tanimsiz[0].a must be a finite number")

    def test_json_nan_metni_de_reddedilir(self):
        args = json.loads('{"oran": NaN}')
        self.reddedilir(args, "arguments.oran must be a finite number")

    def test_nul_karakteri(self):
        self.reddedilir({"sorgu": "kira\x00"}, "NUL")

    def test_metin_yerine_liste_ya_da_nesne(self):
        self.reddedilir({"sorgu": ["a", "b"]}, "arguments.sorgu must be a string")
        self.reddedilir({"bos_ya_da_metin": {"a": 1}}, "must be a string")


class KapatmaDugmesiTesti(unittest.TestCase):
    def setUp(self):
        self.kayitlar = {ad: Kayit() for ad in ("tkgm_parsel_sorgula", "tkgm_kroki", "tr_ictihat_ara")}
        self.dagitici = mcpcore.Dispatcher(
            [mcpcore.Tool(ad, ad, {"type": "object", "properties": {}}, k) for ad, k in self.kayitlar.items()],
            name="t", version="0")

    def calisanlar(self, ortam):
        with mock.patch.dict(os.environ, {mcpcore.KAPALI_ARACLAR_ORTAMI: ortam}):
            sonuc = {}
            for ad in self.kayitlar:
                yanit = _cagri(self.dagitici, ad, {})
                sonuc[ad] = not yanit["result"].get("isError")
                if not sonuc[ad]:
                    self.assertIn("switched off by the operator", _metin(yanit))
                    self.assertIn("do not retry", _metin(yanit))
            liste = self.dagitici.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
            self.assertEqual(len(liste), 3, "kapalı araç listeden düşmemeli")
            return {ad for ad, calisti in sonuc.items() if calisti}

    def test_bos_ortam_hepsi_calisir(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(mcpcore.KAPALI_ARACLAR_ORTAMI, None)
            for ad in self.kayitlar:
                self.assertNotIn("isError", _cagri(self.dagitici, ad, {})["result"])
        self.assertEqual(self.calisanlar(""), set(self.kayitlar))
        self.assertEqual(self.calisanlar(" , "), set(self.kayitlar))

    def test_tek_arac(self):
        self.assertEqual(self.calisanlar("tkgm_kroki"), {"tkgm_parsel_sorgula", "tr_ictihat_ara"})
        self.assertEqual(self.kayitlar["tkgm_kroki"].gelen, [], "kapalı aracın işleyicisi çalıştı")

    def test_onek_ve_bosluk(self):
        self.assertEqual(self.calisanlar(" tkgm_* , yok_boyle"), {"tr_ictihat_ara"})

    def test_hepsi(self):
        self.assertEqual(self.calisanlar("*"), set())

    def test_ad_parcasi_kapatmaz(self):
        self.assertEqual(self.calisanlar("tkgm"), set(self.kayitlar))

    def test_her_cagrida_okunur(self):
        self.assertEqual(self.calisanlar("tr_ictihat_ara"), {"tkgm_parsel_sorgula", "tkgm_kroki"})
        self.assertEqual(self.calisanlar(""), set(self.kayitlar))


def _sinirsizlar(sema, yol="inputSchema"):
    if not isinstance(sema, dict):
        return []
    out = []
    tur = sema.get("type")
    turler = set(tur) if isinstance(tur, list) else {tur}
    if "string" in turler and not any(k in sema for k in ("maxLength", "enum", "const")):
        out.append(yol)
    if "array" in turler and "maxItems" not in sema:
        out.append(yol)
    for ad, alt in (sema.get("properties") or {}).items():
        out += _sinirsizlar(alt, yol + "." + ad)
    out += _sinirsizlar(sema.get("items"), yol + "[]")
    return out


class GecitTesti(unittest.TestCase):
    """Birleşik uçta her araç sınırlı ve geniş alanlar cevabı, dosyayı taşıyacak kadar geniş."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("DE_ELI_URL", "off")
        import server  # noqa: E402
        if not server._tools:
            server.build()
        cls.uclar = {"/mcp": server._tools, "/directory/mcp": server.build_directory()[0],
                     "/openai/mcp": server.build_openai()[0]}

    def test_sinirsiz_alan_yok(self):
        for uc, araclar in self.uclar.items():
            for arac in araclar:
                self.assertEqual(_sinirsizlar(arac.public()["inputSchema"]), [], "%s %s" % (uc, arac.name))

    def test_genis_alanlar(self):
        araclar = {t.name: t.input_schema for t in self.uclar["/mcp"]}
        if "al_masaya_yaz" in araclar:
            teslim = araclar["al_masaya_yaz"]["properties"]
            self.assertEqual(teslim["cevap"]["maxLength"], 500_000)
            self.assertEqual(teslim["dosyalar"]["items"]["properties"]["icerik"]["maxLength"], 1_000_000)
            self.assertEqual(teslim["soru"]["maxLength"], 20_000)
        if "tkgm_parsel_oku" in araclar:
            self.assertEqual(araclar["tkgm_parsel_oku"]["properties"]["icerik"]["maxLength"], 3_000_000)

    def test_uzun_cevap_masaya_ulasir(self):
        araclar = {t.name: t for t in self.uclar["/mcp"]}
        if "al_masaya_yaz" not in araclar:
            self.skipTest("masa araçları bu kurulumda yok")
        args = {"soru": "s" * 15_000, "cevap": "c" * 300_000, "adimlar": [{"metin": "a" * 10_000}],
                "dosyalar": [{"ad": "taslak", "bicim": "md", "icerik": "d" * 800_000}]}
        self.assertIsNone(mcpcore.girdi_hatasi(araclar["al_masaya_yaz"].input_schema, args))


if __name__ == "__main__":
    unittest.main()
