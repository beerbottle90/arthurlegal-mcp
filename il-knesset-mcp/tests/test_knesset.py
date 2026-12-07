"""il-knesset-mcp çevrimdışı: ada göre arama, temel yasalar, künye ve bağlar, kayıtlı OData yanıtlarıyla (T088)."""

from __future__ import annotations

import os
import sys
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import il_sahte as s  # noqa: E402

SRV = s.sunucu()
AD = (("KNS_IsraelLaw?", "substringof('חוק החוזים',Name)"), "israellaw_name_chozim.json")
TEMEL = (("KNS_IsraelLaw?", "$filter=IsBasicLaw eq true&"), "israellaw_basic_top5.json")
YASA = (("KNS_IsraelLaw?", "IsraelLawID eq 2000292", "$expand=KNS_DocumentIsraelLaws,KNS_LawBindings"),
        "israellaw_2000292_expand.json")
BOS = b'{"odata.metadata":"x","value":[]}'


class AramaTest(unittest.TestCase):
    def tearDown(self) -> None:
        s.birak()

    def test_ada_gore(self) -> None:
        sahte = s.kur([AD])
        out = s.arac(SRV, "search_laws", name_contains="חוק החוזים", limit=5)
        self.assertIn("$top=5", sahte.istekler[0]["url"])
        self.assertEqual(len(out["results"]), 4)
        ilk = out["results"][0]
        self.assertEqual(ilk["citation"], 'חוק החוזים (חלק כללי), התשל"ג-1973')
        self.assertEqual((ilk["israel_law_id"], ilk["publication_date"], ilk["validity"]),
                         (2000292, "1973-04-19", "תקף"))
        self.assertEqual(ilk["source_url"], "https://main.knesset.gov.il/Activity/Legislation/Laws/Pages/"
                                            "LawPrimary.aspx?lawitemid=2000292")

    def test_tirnak_kacisi(self) -> None:
        sahte = s.kur([(("KNS_IsraelLaw?",), BOS)])
        s.arac(SRV, "search_laws", name_contains="חוק' or 1 eq 1 or 'x")
        self.assertIn("substringof('חוק'' or 1 eq 1 or ''x',Name)", urllib.parse.unquote(sahte.istekler[0]["url"]))

    def test_temel_yasalar_adsiz(self) -> None:
        s.kur([TEMEL])
        out = s.arac(SRV, "search_laws", basic_law_only=True, limit=5)
        self.assertEqual(len(out["results"]), 5)
        self.assertTrue(all(r["is_basic_law"] and r["name"].startswith("חוק-יסוד") for r in out["results"]))

    def test_gecersiz_girdi_istek_gondermez(self) -> None:
        sahte = s.kur([])
        for args in ({}, {"name_contains": "ח"}, {"name_contains": "x" * 101}):
            self.assertEqual(s.arac(SRV, "search_laws", **args)["error_code"], "BAD_REQUEST", args)
        self.assertEqual(s.arac(SRV, "get_law", israel_law_id="abc")["error_code"], "BAD_REQUEST")
        self.assertEqual(sahte.istekler, [])


class YasaTest(unittest.TestCase):
    def tearDown(self) -> None:
        s.birak()

    def test_kunye_ve_baglar_tek_istekte(self) -> None:
        sahte = s.kur([YASA])
        out = s.arac(SRV, "get_law", israel_law_id=2000292)
        self.assertEqual(len(sahte.istekler), 1)
        self.assertTrue(out["found"])
        self.assertEqual(out["bindings_total"], 4)
        self.assertEqual(out["bindings"][0], {"law_id": 147391, "role": "original", "role_he": "מקורי",
                                              "amendment": "direct", "page": "118"})
        self.assertEqual({b["role"] for b in out["bindings"][1:]}, {"amending"})
        self.assertEqual(out["documents"], [])
        self.assertEqual(out["notes"][0]["kod"], "ATIF")

    def test_yok(self) -> None:
        s.kur([(("KNS_IsraelLaw?",), BOS)])
        out = s.arac(SRV, "get_law", israel_law_id=1)
        self.assertFalse(out["found"])
        self.assertEqual(out["uyarilar"][0]["kod"], "NOT_FOUND")

    def test_kaynak_hatasi(self) -> None:
        s.kur([(("KNS_IsraelLaw?",), 503)])
        out = s.arac(SRV, "get_law", israel_law_id=2000292)
        self.assertEqual(out["error_code"], "UPSTREAM_ERROR")
        self.assertIn("lawitemid=2000292", out["uyari"])


if __name__ == "__main__":
    unittest.main()
