"""cz-esbirka-mcp çevrimdışı: e-Sbírka yasa ve sürüm seçimi, mahkeme kararları, kayıtlı yanıtlarla (T088)."""

from __future__ import annotations

import os
import sys
import unittest
import urllib.parse
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cz_sahte as s  # noqa: E402

SRV = s.sunucu()
import esbirka  # noqa: E402

BUGUN = mock.patch.object(esbirka, "bugun", return_value="2026-12-07")
K526 = (("SELECT ?cit", "/sb/1990/526>"), "sparql_kunye_1990_526.json")
P526 = (("SELECT ?frag", "/sb/1990/526/", '"/par_1/"'), "sparql_parcalar_1990_526_par1.json")
K89 = (("SELECT ?cit", "/sb/2012/89>"), "sparql_kunye_2012_89.json")
P89 = (("SELECT ?frag", "/sb/2012/89/", '"/par_2991/"'), "sparql_parcalar_2012_89_par2991.json")
BOS = b'{"head":{"vars":[]},"results":{"bindings":[]}}'
GUN = (("/api/opendata/2026/12/01?page=1",), "opendata_2026_12_01_page1.json")
KARAR = (("/api/finaldoc/f7ed6d6b-8489-421a-beac-5abc6f84841b",), "finaldoc_f7ed6d6b.json")


def sparql(istek):
    return urllib.parse.unquote(istek["url"].split("?query=", 1)[1])


class YasaTest(unittest.TestCase):
    def setUp(self) -> None:
        BUGUN.start()

    def tearDown(self) -> None:
        BUGUN.stop()
        s.birak()

    def test_bugun_yururlukteki_surum_ve_paragraf(self) -> None:
        sahte = s.kur([K526, P526])
        out = s.arac(SRV, "get_act", year=1990, number=526, paragraph="1")
        self.assertEqual(len(sahte.istekler), 2)
        self.assertIn("LIMIT 10000", sparql(sahte.istekler[1]))
        self.assertEqual(out["version"], "2026-05-13")
        self.assertEqual(out["citation"], "526/1990 Sb., § 1, ve znění účinném od 13. 5. 2026")
        self.assertTrue(out["text"].startswith("§ 1\nPředmět úpravy"))
        self.assertEqual(out["source_url"], "https://e-sbirka.gov.cz/sb/1990/526/2026-05-13")
        self.assertTrue(out["eli"].startswith("https://opendata.eselpoint.gov.cz/esel-esb/eli/cz/sb/1990/526/"))
        self.assertTrue(out["text_available"])
        self.assertEqual(out["notes"][0]["kod"], "ATIF")

    def test_medeni_kanun_paragraf_2991(self) -> None:
        s.kur([K89, P89])
        out = s.arac(SRV, "get_act", year=2012, number=89, paragraph="§ 2991")
        self.assertEqual(out["citation"], "89/2012 Sb., § 2991, ve znění účinném od 1. 1. 2026")
        self.assertIn("Kdo se na úkor jiného bez spravedlivého důvodu obohatí, musí ochuzenému vydat", out["text"])
        self.assertNotIn("§ 2992", out["text"])

    def test_gecmis_tarihteki_surum(self) -> None:
        sahte = s.kur([K526, (("SELECT ?frag",), "sparql_parcalar_1990_526_par1.json")])
        out = s.arac(SRV, "get_act", year=1990, number=526, paragraph="1", in_force_on="2015-06-30")
        adaylar = [v for v in out["versions"] if v["in_force_from"] and v["in_force_from"] <= "2015-06-30"]
        self.assertEqual(out["in_force_from"], max(v["in_force_from"] for v in adaylar))
        self.assertIn(out["version"], sparql(sahte.istekler[1]))

    def test_olmayan_surum_istek_gondermez_metin_icin(self) -> None:
        sahte = s.kur([K526])
        out = s.arac(SRV, "get_act", year=1990, number=526, version="1999-09-09")
        self.assertEqual(out["error_code"], "BAD_REQUEST")
        self.assertEqual(len(sahte.istekler), 1)

    def test_yasa_yok(self) -> None:
        s.kur([(("SELECT ?cit",), BOS)])
        out = s.arac(SRV, "get_act", year=2026, number=99999)
        self.assertFalse(out["found"])
        self.assertEqual(out["uyarilar"][0]["kod"], "NOT_FOUND")

    def test_metin_acik_veride_yoksa_uyari(self) -> None:
        s.kur([K89, (("SELECT ?frag",), BOS)])
        out = s.arac(SRV, "get_act", year=2012, number=89)
        self.assertFalse(out["text_available"])
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: "
                         "https://e-sbirka.gov.cz/sb/2012/89/2026-01-01")
        self.assertEqual(out["uyarilar"][0]["kod"], "METIN_YOK")
        self.assertEqual(out["citation"], "89/2012 Sb., ve znění účinném od 1. 1. 2026")

    def test_gecersiz_girdi(self) -> None:
        sahte = s.kur([])
        for args in ({"year": 2012}, {"year": 1800, "number": 1}, {"year": 2012, "number": 89, "paragraph": "x;"},
                     {"year": 2012, "number": 89, "in_force_on": "2020"}):
            self.assertEqual(s.arac(SRV, "get_act", **args)["error_code"], "BAD_REQUEST", args)
        self.assertEqual(sahte.istekler, [])


class KararTest(unittest.TestCase):
    def tearDown(self) -> None:
        s.birak()

    def test_gun_listesi_sayfa_ve_suzgec(self) -> None:
        sahte = s.kur([GUN])
        out = s.arac(SRV, "court_decisions_by_date", date="2026-12-01", page=1, provision="89/2012")
        self.assertTrue(sahte.istekler[0]["url"].endswith("/api/opendata/2026/12/01?page=1"))
        self.assertEqual((out["page"], out["pages"], out["total"]), (1, 3, 296))
        self.assertEqual(out["page_size_before_filters"], 100)
        self.assertEqual(len(out["results"]), 68)
        ilk = out["results"][0]
        self.assertEqual(ilk["citation"], "Okresní soud v Ústí nad Labem, 30 C 136/2026-41, ze dne 27. 8. 2026, "
                                          "ECLI:CZ:OSUL:2026:30.C.136.2026.41")
        self.assertEqual(ilk["decision_id"], "f7ed6d6b-8489-421a-beac-5abc6f84841b")
        self.assertTrue(all(any("89/2012" in p for p in r["cited_provisions"]) for r in out["results"]))

    def test_mahkeme_suzgeci(self) -> None:
        s.kur([GUN])
        out = s.arac(SRV, "court_decisions_by_date", date="2026-12-01", page=1, court_contains="ústí nad labem")
        self.assertTrue(out["results"])
        self.assertTrue(all("Ústí nad Labem" in r["court"] for r in out["results"]))

    def test_karar_metni(self) -> None:
        s.kur([KARAR])
        out = s.arac(SRV, "get_court_decision", decision_id="F7ED6D6B-8489-421A-BEAC-5ABC6F84841B")
        self.assertEqual(out["citation"], "30 C 136/2026-41, ze dne 27. 8. 2026, ECLI:CZ:OSUL:2026:30.C.136.2026.41")
        self.assertEqual(out["court_code"], "OSUL")
        self.assertIn("[Jméno žalobkyně]", out["text"])
        for bolum in ("VÝROK", "ODŮVODNĚNÍ"):
            self.assertIn("\n%s\n" % bolum, "\n" + out["text"])
        self.assertEqual(out["notes"][0]["kod"], "ATIF")

    def test_gecersiz_girdi(self) -> None:
        sahte = s.kur([])
        self.assertEqual(s.arac(SRV, "court_decisions_by_date", date="1.12.2026")["error_code"], "BAD_REQUEST")
        self.assertEqual(s.arac(SRV, "get_court_decision", decision_id="../x")["error_code"], "BAD_REQUEST")
        self.assertEqual(sahte.istekler, [])

    def test_kaynak_404(self) -> None:
        s.kur([(("/api/finaldoc/",), 404)])
        out = s.arac(SRV, "get_court_decision", decision_id="00000000-0000-0000-0000-000000000000")
        self.assertFalse(out["found"])


class SurumAdresiTest(unittest.TestCase):
    """Güvenlik incelemesi I4 (07.12.2026): kaynaktan gelen sürüm adresi ikinci sorguya yalnız ELI biçimindeyse girer."""

    def tearDown(self) -> None:
        s.birak()

    def test_bicim(self) -> None:
        a = esbirka.akt_iri(2012, 89)
        self.assertTrue(esbirka.surum_iri_dogru(a + "/2026-01-01", a))
        self.assertTrue(esbirka.surum_iri_dogru(a + "/0000-00-00"))
        for kotu in (a + "/2026-01-01> } ; DROP", a + "/2026-01-01 x", a + "/x", "https://evil.example/a/2026-01-01",
                     esbirka.akt_iri(2012, 90) + "/2026-01-01", a + '/2026-01-01"'):
            self.assertFalse(esbirka.surum_iri_dogru(kotu, a), kotu)
        self.assertFalse(esbirka.surum_iri_dogru(a + "/2026-01-01>"))

    def test_kotu_adres_sorgulanmaz(self) -> None:
        sahte = s.kur([])
        with self.assertRaises(s.ck.KaynakHatasi):
            esbirka.parcalar(esbirka.akt_iri(2012, 89) + "/2026-01-01> } UNION { ?s ?p ?o")
        with self.assertRaises(s.ck.KaynakHatasi):
            esbirka.parcalar(esbirka.akt_iri(2012, 89) + "/2026-01-01", '1") || true || ("')
        self.assertEqual(sahte.istekler, [])


if __name__ == "__main__":
    unittest.main()
