"""echr-hudoc-mcp çevrimdışı: arama, sorgu kurma, belge getirme, kayıtlı HUDOC yanıtlarıyla (T088)."""

from __future__ import annotations

import os
import sys
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import echr_sahte as s  # noqa: E402

SRV = s.sunucu()
import hudoc  # noqa: E402

APPNO = (("app/query/results", 'appno:"14305/17"'), "query_appno_14305_17.json")
BUYUK = (("app/query/results", 'documentcollectionid2:"GRANDCHAMBER"'), "query_detention_tur_grandchamber.json")
KIMLIK = (("app/query/results", 'itemid:"001-175731"'), "query_itemid_001_175731.json")
GOVDE = (("app/conversion/docx/html/body", "id=001-175731"), "body_001_175731.html")


def sorgu(istek):
    return urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlsplit(istek["url"]).query,
                                                      keep_blank_values=True)["query"][0])


class AramaTest(unittest.TestCase):
    def tearDown(self) -> None:
        s.birak()

    def test_basvuru_numarasiyla(self) -> None:
        sahte = s.kur([APPNO])
        out = s.arac(SRV, "search", application_number="14305/17")
        self.assertEqual(sorgu(sahte.istekler[0]), 'contentsitename:ECHR AND appno:"14305/17"')
        self.assertIn("&sort=&rankingModelId=" + hudoc.SIRALAMA_MODELI + "&", sahte.istekler[0]["url"])
        self.assertEqual(out["total"], 22)
        # HUDOC'un ilgi sırası: bağlayıcı Büyük Daire kararı ilk (sıralama modeli olmadan 22 sonucun sonuncusuydu).
        self.assertEqual(out["results"][0]["item_id"], "001-207173")
        self.assertEqual(out["results"][0]["citation"], "CASE OF SELAHATTİN DEMİRTAŞ v. TURKEY (No. 2), no. 14305/17, "
                                                        "2020-12-22, ECLI:CE:ECHR:2020:1222JUD001430517")
        cevirisi = [r for r in out["results"] if "Turkish Translation" in r["title"]]
        self.assertTrue(cevirisi)
        self.assertEqual(cevirisi[0]["ecli"], "ECLI:CE:ECHR:2020:1222JUD001430517")
        for r in out["results"]:
            self.assertIn("14305/17", r["application_numbers"])
            self.assertEqual(r["source_url"], "https://hudoc.echr.coe.int/eng?i=" + r["item_id"])
        self.assertEqual({n["kod"] for n in out["notes"]}, {"ATIF", "CEVIRI"})

    def test_buyuk_daire_tarih_araligi(self) -> None:
        sahte = s.kur([BUYUK])
        out = s.arac(SRV, "search", query="pre-trial detention", respondent="tur", collection="grandchamber",
                     date_from="2015-01-01", date_to="2026-12-01", limit=3)
        q = sorgu(sahte.istekler[0])
        self.assertIn('respondent:"TUR"', q)
        self.assertIn('kpdate>="2015-01-01T00:00:00.0Z" AND kpdate<="2026-12-01T00:00:00.0Z"', q)
        # Sıralama modeliyle metin araması resmî dillerdeki kararları verir (07.12.2026: 8; modelsiz 13, fark
        # yalnız beş çeviri).
        self.assertEqual(out["total"], 8)
        self.assertEqual(out["results"][0]["citation"],
                         "CASE OF KAVALA v. TÜRKİYE (No. 2), no. 2170/24, 2026-08-25, "
                         "ECLI:CE:ECHR:2026:0825JUD000217024")
        self.assertEqual(out["results"][0]["importance"], "key case")

    def test_yeni_once_tarihe_gore(self) -> None:
        sahte = s.kur([(("app/query/results", "sort=kpdate Descending"), "query_tur_decisions_newest.json")])
        out = s.arac(SRV, "search", respondent="TUR", collection="DECISIONS", newest_first=True, limit=5)
        self.assertNotIn("rankingModelId", sahte.istekler[0]["url"])
        tarihler = [r["date"] for r in out["results"]]
        self.assertTrue(tarihler)
        self.assertEqual(tarihler, sorted(tarihler, reverse=True))

    def test_serbest_metin_sorgu_diline_sizamaz(self) -> None:
        q = hudoc.sorgu_kur('detention") OR itemid:"001-1', tam_ifade=True)
        self.assertEqual(q.count('"'), 2)
        self.assertNotIn(":", q.split(" AND ", 1)[1])

    def test_gecersiz_girdi_istek_gondermez(self) -> None:
        sahte = s.kur([])
        for args in ({}, {"application_number": "14305-17"}, {"respondent": "Turkey"},
                     {"query": "x", "collection": "ALL"}, {"query": "x", "date_from": "1.1.2020"}):
            self.assertEqual(s.arac(SRV, "search", **args)["error_code"], "BAD_REQUEST", args)
        self.assertEqual(sahte.istekler, [])


class BelgeTest(unittest.TestCase):
    def tearDown(self) -> None:
        s.birak()

    def test_kunye_ve_govde(self) -> None:
        sahte = s.kur([KIMLIK, GOVDE])
        out = s.arac(SRV, "get_document", item_id="001-175731", max_chars=2000)
        self.assertEqual(len(sahte.istekler), 2)
        self.assertTrue(out["found"])
        self.assertTrue(out["citation"].startswith("DEMIRTAŞ c. TURQUIE et 11 autres affaires, no. 14305/17, "))
        self.assertTrue(out["text"].startswith("Communiquée le 29 juin 2017"))
        self.assertEqual(out["source_url"], "https://hudoc.echr.coe.int/eng?i=001-175731")
        self.assertEqual(out["next_offset"], 2000)

    def test_bulunamadi(self) -> None:
        s.kur([(("app/query/results",), b'{"resultcount":0,"results":[]}')])
        out = s.arac(SRV, "get_document", item_id="001-9999999")
        self.assertFalse(out["found"])
        self.assertEqual(out["uyarilar"][0]["kod"], "NOT_FOUND")

    def test_bicim_degisirse_uyari(self) -> None:
        s.kur([(("app/query/results",), b'{"hata":"yeni bicim"}')])
        out = s.arac(SRV, "search", query="torture")
        self.assertEqual(out["error_code"], "UPSTREAM_ERROR")
        self.assertIn("UYARI: veri çekilemedi", out["uyari"])

    def test_gecersiz_kimlik(self) -> None:
        sahte = s.kur([])
        self.assertEqual(s.arac(SRV, "get_document", item_id="../001")["error_code"], "BAD_REQUEST")
        self.assertEqual(sahte.istekler, [])


class AciklamaTest(unittest.TestCase):
    def test_turkce_ceviri_araci_adiyla_anilir(self) -> None:
        for t in SRV.TOOLS:
            self.assertIn('tr_kurum_karari_ara(kurum="aihm_ceviri")', t.description, t.name)
        self.assertIn('tr_kurum_karari_ara(kurum="aihm_ceviri")', SRV.INSTRUCTIONS)


class RakamTest(unittest.TestCase):
    """Güvenlik incelemesi I1 (07.12.2026): doğrulayıcılar yalnız ASCII rakam kabul eder."""

    def tearDown(self) -> None:
        s.birak()

    def test_ascii_olmayan_rakam_istek_gondermez(self) -> None:
        sahte = s.kur([])
        self.assertEqual(s.arac(SRV, "get_document", item_id="００１-１２")["error_code"],
                         "BAD_REQUEST")
        self.assertEqual(s.arac(SRV, "search", application_number="١٤٣/١٧")["error_code"],
                         "BAD_REQUEST")
        self.assertEqual(s.arac(SRV, "search", query="x", date_from="٢٠٢٠-01-01")["error_code"],
                         "BAD_REQUEST")
        self.assertEqual(sahte.istekler, [])


if __name__ == "__main__":
    unittest.main()
