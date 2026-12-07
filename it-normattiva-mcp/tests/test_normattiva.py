"""it-normattiva-mcp çevrimdışı: arama ve madde getirme, kayıtlı Normattiva yanıtlarıyla (T088)."""

from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import it_sahte as s  # noqa: E402

SRV = s.sunucu()
ARA = (("POST", "ricerca/semplice"), "ricerca_procedimento_amministrativo.json")
MADDE = (("POST", "dettaglio-atto-urn", ";241~art2\""), "urn_legge_1990_241_art2.json")
ILK = (("POST", "dettaglio-atto-urn", ";241~art2@originale"), "urn_legge_1990_241_art2_originale.json")


class AramaTest(unittest.TestCase):
    def tearDown(self) -> None:
        s.birak()

    def test_kunye_kaynak_alanlarindan(self) -> None:
        sahte = s.kur([ARA])
        out = s.arac(SRV, "search_acts", query="procedimento amministrativo", limit=3)
        self.assertEqual(len(sahte.istekler), 1)
        govde = json.loads(sahte.istekler[0]["body"])
        self.assertEqual(govde["testoRicerca"], "procedimento amministrativo")
        self.assertEqual(govde["paginazione"], {"paginaCorrente": 1, "numeroElementiPerPagina": 3})
        self.assertEqual(out["total"], 2179)
        self.assertEqual(out["results"][0]["citation"],
                         "DECRETO DEL PRESIDENTE DEL CONSIGLIO DEI MINISTRI 14 ottobre 2026, n. 223")
        self.assertEqual(out["results"][0]["gazette"], {"number": "282", "date": "2026-12-03"})
        self.assertNotIn("urn", out["results"][0])  # DPCM için URN üretilmez
        legge = next(r for r in out["results"] if r["act_type"] == "LEGGE")
        self.assertEqual(legge["citation"], "LEGGE 30 novembre 2026, n. 221")
        self.assertEqual(legge["urn"], "urn:nir:stato:legge:2026-11-30;221")
        self.assertTrue(legge["source_url"].startswith("https://www.normattiva.it/atto/caricaDettaglioAtto?"))
        self.assertIn("CC BY 4.0", out["licence"])
        self.assertEqual({"tr", "az", "en", "kod"}, set(out["notes"][0]))

    def test_suzgec_ve_sinir(self) -> None:
        sahte = s.kur([ARA])
        s.arac(SRV, "search_acts", query="ambiente", act_type_code="PLE", year=2024, limit=99, page=0)
        govde = json.loads(sahte.istekler[0]["body"])
        self.assertEqual(govde["filtriMap"], {"codice_tipo_provvedimento": "PLE", "anno_provvedimento": "2024"})
        self.assertEqual(govde["paginazione"], {"paginaCorrente": 1, "numeroElementiPerPagina": 20})

    def test_bos_sorgu_istek_gondermez(self) -> None:
        sahte = s.kur([])
        out = s.arac(SRV, "search_acts", query=" ")
        self.assertEqual(out["error_code"], "BAD_REQUEST")
        self.assertEqual(sahte.istekler, [])


class MaddeTest(unittest.TestCase):
    def tearDown(self) -> None:
        s.birak()

    def test_urn_ile_madde(self) -> None:
        sahte = s.kur([MADDE])
        out = s.arac(SRV, "get_article", urn="urn:nir:stato:legge:1990-08-07;241", article="2")
        self.assertEqual(json.loads(sahte.istekler[0]["body"]), {"urn": "urn:nir:stato:legge:1990-08-07;241~art2"})
        self.assertTrue(out["found"])
        self.assertEqual(out["citation"], "LEGGE 7 agosto 1990, n. 241, art. 2")
        self.assertTrue(out["text"].startswith("Art. 2"))
        self.assertIn("(Conclusione del procedimento)", out["text"])
        self.assertEqual(out["source_url"],
                         "https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:legge:1990-08-07;241~art2")
        self.assertEqual(out["gazette"]["date"], "1990-08-18")

    def test_tur_tarih_numara_ve_ilk_metin(self) -> None:
        sahte = s.kur([ILK])
        out = s.arac(SRV, "get_article", act_type="legge", date="1990-08-07", number="241", article="2",
                     original=True)
        self.assertEqual(json.loads(sahte.istekler[0]["body"])["urn"],
                         "urn:nir:stato:legge:1990-08-07;241~art2@originale")
        self.assertEqual(out["citation"], "LEGGE 7 agosto 1990, n. 241, art. 2 (testo originario)")
        self.assertLess(out["total_chars"], 2000)

    def test_dilim(self) -> None:
        s.kur([MADDE])
        out = s.arac(SRV, "get_article", urn="urn:nir:stato:legge:1990-08-07;241", article="2", max_chars=600)
        self.assertEqual(len(out["text"]), 600)
        self.assertEqual(out["next_offset"], 600)

    def test_gecersiz_girdi_istek_gondermez(self) -> None:
        sahte = s.kur([])
        for args in ({"urn": "urn:nir:stato:legge:1990-08-07;241~art1", "article": "2"},
                     {"urn": "javascript:alert(1)"},
                     {"act_type": "legge", "date": "07/08/1990", "number": "241"},
                     {"urn": "urn:nir:stato:legge:1990-08-07;241", "in_force_on": "dün"}):
            self.assertEqual(s.arac(SRV, "get_article", **args)["error_code"], "BAD_REQUEST", args)
        self.assertEqual(sahte.istekler, [])

    def test_kaynak_500_uyari_ve_ipucu(self) -> None:
        s.kur([(("dettaglio-atto-urn",), 500)])
        out = s.arac(SRV, "get_article", urn="urn:nir:stato:legge:1990-08-07;9999", article="1")
        self.assertEqual(out["error_code"], "UPSTREAM_ERROR")
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: "
                         "https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:legge:1990-08-07;9999~art1")
        self.assertEqual({u["kod"] for u in out["uyarilar"]}, {"VERI_CEKILEMEDI"})
        self.assertIn("it_search_acts", out["hint"])

    def test_sinir_doldu(self) -> None:
        s.kur([(("ricerca",), s.ck.KaynakHatasi("UPSTREAM_RATE_LIMIT", "UPSTREAM_RATE_LIMIT: api.normattiva.it"))])
        out = s.arac(SRV, "search_acts", query="ambiente")
        self.assertEqual(out["error_code"], "UPSTREAM_RATE_LIMIT")
        self.assertIn("UYARI: veri çekilemedi", out["uyari"])


if __name__ == "__main__":
    unittest.main()
