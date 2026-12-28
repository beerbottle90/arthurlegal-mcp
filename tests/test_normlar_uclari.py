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

    def test_ictihat_baglayiciligi_ayni(self):
        bic = TR.bedesten_ictihat
        satirlar = [{"document_id": "1", "court_type": "YARGITAYKARARI", "court": "Yargıtay Kararı",
                     "chamber": "Yargıtay İçtihadı Birleştirme Büyük Genel Kurulu"},
                    {"document_id": "2", "court_type": "YARGITAYKARARI", "court": "Yargıtay Kararı",
                     "chamber": "9. Hukuk Dairesi"}]
        with mock.patch.dict(os.environ, {"ICTIHAT_ONBELLEK_PATH": "off"}), \
                mock.patch.object(bic, "_search_onbellekli", lambda a: {"total": 2, "results": [dict(r) for r in satirlar]}):
            a, b = self._iki("tr_ictihat_ara", {"query": "x"})
        a, b = (x if isinstance(x, dict) else json.loads(x) for x in (a, b))
        a.pop("bedesten_butce", None)
        b.pop("bedesten_butce", None)
        self.assertEqual(a, b)
        self.assertEqual([r["baglayicilik"] for r in a["results"]], ["bağlayıcı", "yol gösterici"])

    def test_aym_baglayiciligi_ayni(self):
        satir = {"id": "u1", "kararNo": "2023/188", "esasNo": "2020/75", "kararTarihi": "2023-11-08"}
        with mock.patch.object(TR.anayasa._http, "post_json", lambda url, body: {"data": [satir], "total": 1}):
            a, b = self._iki("tr_aym_ara", {"query": "4857"})
        self.assertEqual(a, b)
        veri = a if isinstance(a, dict) else json.loads(a)
        self.assertEqual(veri["results"][0]["baglayicilik_atfi"], "Anayasa m. 153/6")

    def test_uyusmazlik_baglayiciligi_ayni(self):
        uy = TR.uyusmazlik
        with mock.patch.object(uy._http, "get", lambda url, **k: (b"<p>Karar</p>", {}, None)):
            a, b = self._iki("tr_uyusmazlik_getir", {"document_url": uy.BASE + "/x"})
        a, b = (x if isinstance(x, dict) else json.loads(x) for x in (a, b))
        self.assertEqual(a, b)
        self.assertEqual(a["baglayicilik"], "bağlayıcı")
        self.assertEqual(a["baglayicilik_atfi"], "2247 sayılı Kanun m. 28/2 ve m. 29; Anayasa m. 158/1")
        self.assertIn("yol gösterici", a["baglayicilik_notu"]["tr"])
        self.assertNotIn("uyarilar", a)

    def test_madde_iptali_ayni(self):
        fx = json.load(open(os.path.join(ROOT, "arthur-tr-hukuk-mcp", "tests", "fixtures", "normlar",
                                         "iptal_iik_287.json"), encoding="utf-8"))

        def call(path, data, paging=False):
            if path == "/searchDocuments":
                return fx["search"]
            if path == "/mevzuatMaddeTree":
                return fx["tree"]
            if path == "/getDocumentContent" and data.get("documentType") == "MADDE":
                return fx["madde_%s" % data["id"]]
            raise MV.HttpError(404, "sahte" + path, b"Record not found")
        MV._call = call
        a, b = self._iki("tr_mevzuat_madde_getir", {"number": "2004", "madde_no": "287"})
        a, b = (x if isinstance(x, dict) else json.loads(x) for x in (a, b))
        for x in (a, b):
            x.pop("fetched_at", None)
            x.pop("requests", None)
            for it in x["items"]:
                it.pop("fetched_at", None)
                it.pop("cache_age_s", None)
        self.assertEqual(a, b)
        self.assertEqual(a["items"][0]["iptal"][0]["dipnot"], "88")

    def test_talimat_iki_ucta(self):
        for metin in (OPENAI_TEXT, server.INSTRUCTIONS_HEADER + "\n\n" + "\n\n".join(server._instructions)):
            self.assertIn("NORMLAR HİYERARŞİSİ", metin)
            self.assertIn("aykırılık şüphesi", metin)
            self.assertIn("yürürlükten kalkacağı tarih", metin)
            self.assertIn("2797 m. 45/5", metin)
            self.assertIn("2247 m. 28/2 ve m. 29", metin)


if __name__ == "__main__":
    unittest.main()
