"""Normlar hiyerarşisi alanları (T064) /mcp ve /openai/mcp uçlarında aynı; ağsız, unittest.

    python -m unittest discover -s tests -p test_normlar_uclari.py -v      # depo kökünden

Bedesten ve Resmî Gazete istemcileri sahte; iki ucun aracı aynı girdiyle çağrılır ve yanıtlar birebir
karşılaştırılır. Talimat metninde normlar hiyerarşisi bölümü iki uçta da bulunur.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DE_ELI_URL"] = "off"

import server  # noqa: E402

if not server._tools:   # one gateway per process: build() appends, a second call doubles tools and views
    server.build()
MCP = {t.name: t for t in server._tools}
OPENAI_TOOLS, OPENAI_TEXT, _ = server.build_openai()
OPENAI = {t.name: t for t in OPENAI_TOOLS}
TR = sys.modules["srv_tr"]
MV = TR.bedesten_mevzuat
RG = TR.resmi_gazete
FX = json.load(open(os.path.join(ROOT, "arthur-tr-hukuk-mcp", "tests", "fixtures", "normlar",
                                 "bedesten_kayitlari.json"), encoding="utf-8"))
RG_GUN = open(os.path.join(ROOT, "arthur-tr-hukuk-mcp", "tests", "fixtures", "rg_20250724.htm"),
              encoding="cp1254", errors="replace").read()


def _sahte_bedesten(path, data, paging=False):
    if path == "/searchDocuments":
        kayitlar = [FX[a]["kayit"] for a in ("anayasa", "olagan_cbk", "tuzuk", "yonetmelik")]
        return {"mevzuatList": kayitlar, "total": len(kayitlar)}
    raise MV.HttpError(404, "sahte" + path, b"Record not found")


class IkiUc(unittest.TestCase):
    def setUp(self):
        self._eski = MV._call
        MV._call = _sahte_bedesten
        MV._CACHE.clear()

    def tearDown(self):
        MV._call = self._eski
        MV._CACHE.clear()

    def _iki(self, ad, args):
        a = MCP[ad].handler(dict(args))
        MV._CACHE.clear()
        b = OPENAI[ad].handler(dict(args))
        return a, b

    def test_mevzuat_ara_ayni(self):
        a, b = self._iki("tr_mevzuat_ara", {"query": "örnek"})
        self.assertEqual(a, b)
        veri = a if isinstance(a, dict) else json.loads(a)
        self.assertEqual([r["kademe"] for r in veri["results"]], ["Anayasa", "olağan CBK", "tüzük", "yönetmelik"])
        self.assertIn("kademe_sozlugu", veri)

    def test_resmi_gazete_fihrist_ayni(self):
        with mock.patch.object(RG, "gun_sayfasi", lambda d, u, f: (RG_GUN, "")):
            a, b = self._iki("tr_resmi_gazete_fihrist", {"date": "2025-07-24"})
        self.assertEqual(a, b)
        veri = a if isinstance(a, dict) else json.loads(a)
        self.assertIn("milletlerarası andlaşma", [i.get("kademe") for i in veri["items"]])

    def test_rehber_uyarilari_iki_ucta(self):
        a, b = self._iki("tr_hukuk_arastirma_rehberi", {})
        self.assertEqual(a, b)
        veri = a if isinstance(a, dict) else json.loads(a)
        self.assertEqual(set(veri["normlar_uyarilari"]["AS"]), {"tr", "az", "en"})

    def test_talimat_iki_ucta(self):
        for metin in (OPENAI_TEXT, server.INSTRUCTIONS_HEADER + "\n\n" + "\n\n".join(server._instructions)):
            self.assertIn("NORMLAR HİYERARŞİSİ", metin)
            self.assertIn("aykırılık şüphesi", metin)


if __name__ == "__main__":
    unittest.main()
