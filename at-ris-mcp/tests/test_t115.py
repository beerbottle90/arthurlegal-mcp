"""T115 (13.12.2026): the second round for Austria.

What the live probe of 2026-12-13 showed and these tests pin down:
- Suchworte ANDs its words; a search that finds nothing is retried once per word left out.
- Without a Fassung date RIS returns historical versions; the client always sends one (today by default).
- A section ('§ 30', 'Art. 7') becomes RIS's Abschnitt filter.
- SucheInRechtssaetzen=false is ignored by RIS; judgments are filtered here.
- get_provision and get_decision read the official document file.
- Every request goes through the shared source limit.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
import urllib.parse
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import retrieval  # noqa: E402
import ris  # noqa: E402
from mcpcore import McpError  # noqa: E402
from sahte_saat import hizli  # noqa: E402


def _load_server():
    spec = importlib.util.spec_from_file_location("at_server_t115", os.path.join(ROOT, "server.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SERVER = _load_server()


def _law(nor: str, short: str, abbr: str, section: str) -> dict:
    return {"Data": {
        "Metadaten": {
            "Technisch": {"ID": nor, "Applikation": "BrKons"},
            "Allgemein": {"DokumentUrl": "https://ogd.ris.bka.gv.at/eli/bgbl/1981/520/P30/" + nor},
            "Bundesrecht": {"Kurztitel": short, "Titel": short,
                            "BrKons": {"Dokumenttyp": "Norm" if section == "§ 0" else "Paragraph",
                                       "ArtikelParagraphAnlage": section, "Abkuerzung": abbr,
                                       "Inkrafttretensdatum": "2024-01-01"}}},
        "Dokumentliste": {"ContentReference": {"Urls": {"ContentUrl": [
            {"DataType": "Html",
             "Url": "https://ogd.ris.bka.gv.at/Dokumente/Bundesnormen/%s/%s.html" % (nor, nor)}]}}}}}


def _case(doc_type: str, docket: str, date: str, doc: str) -> dict:
    return {"Data": {
        "Metadaten": {
            "Technisch": {"ID": doc, "Organ": "OGH"},
            "Allgemein": {"DokumentUrl": "https://www.ris.bka.gv.at/Dokument.wxe?Abfrage=Justiz&Dokumentnummer=" + doc},
            "Judikatur": {"Dokumenttyp": doc_type, "Geschaeftszahl": {"item": docket},
                          "Entscheidungsdatum": date, "EuropeanCaseLawIdentifier": "ECLI:AT:OGH0002:" + doc,
                          "Justiz": {"Gericht": "OGH"}}},
        "Dokumentliste": {"ContentReference": {"Urls": {"ContentUrl": [
            {"DataType": "Html", "Url": "https://ogd.ris.bka.gv.at/Dokumente/Justiz/%s/%s.html" % (doc, doc)}]}}}}}


def _page(refs: list) -> dict:
    return {"OgdSearchResult": {"OgdDocumentResults": {
        "Hits": {"#text": str(len(refs))}, "OgdDocumentReference": refs}}}


class FakeGet:
    """Answers RIS search URLs by their Suchworte; records the parameters asked."""

    def __init__(self, by_terms: dict, default: list = ()) -> None:
        self.by_terms, self.default, self.asked = by_terms, list(default), []

    def __call__(self, url: str, timeout: int = 60) -> dict:
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.asked.append(q)
        return _page(self.by_terms.get(q.get("Suchworte", ""), self.default))


class _Response:
    def __init__(self, body: str) -> None:
        self.body = body.encode("utf-8")
        self.headers = {"Content-Type": "text/html; charset=utf-8"}

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a) -> None:
        return None


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.saat = hizli(ris)
        p = mock.patch.object(retrieval, "_probe", lambda force=False: False)
        p.start()
        self.addCleanup(p.stop)

    def patch_get(self, fake: FakeGet) -> FakeGet:
        p = mock.patch.object(ris, "_get", fake)
        p.start()
        self.addCleanup(p.stop)
        return fake


class InForceAndSections(Base):
    def test_today_is_sent_when_no_date_is_given(self):
        fake = self.patch_get(FakeGet({}, [_law("NOR1", "Mietrechtsgesetz", "MRG", "§ 30")]))
        with mock.patch.object(ris, "bugun", lambda: "2026-12-13"):
            out = SERVER._t_search_legislation({"terms": "Kündigungsgrund Vermieter"})
        self.assertEqual(fake.asked[0]["Fassung.FassungVom"], "2026-12-13")
        self.assertEqual(out["in_force_on"], "2026-12-13")

    def test_as_of_is_sent_as_given(self):
        fake = self.patch_get(FakeGet({}, [_law("NOR1", "Mietrechtsgesetz", "MRG", "§ 30")]))
        SERVER._t_search_legislation({"title": "MRG", "as_of": "2020-01-01"})
        self.assertEqual(fake.asked[0]["Fassung.FassungVom"], "2020-01-01")

    def test_bad_date_is_refused(self):
        self.patch_get(FakeGet({}))
        with self.assertRaises(McpError):
            SERVER._t_search_legislation({"title": "MRG", "as_of": "13.12.2026"})

    def test_section_becomes_the_abschnitt_filter(self):
        self.assertEqual(ris._section_params("§ 30"),
                         {"Abschnitt.Von": "30", "Abschnitt.Bis": "30", "Abschnitt.Typ": "Paragraph"})
        self.assertEqual(ris._section_params("§12a")["Abschnitt.Von"], "12a")
        self.assertEqual(ris._section_params("Art. 7")["Abschnitt.Typ"], "Artikel")
        self.assertEqual(ris._section_params("Anl. 1")["Abschnitt.Typ"], "Anlage")
        self.assertEqual(ris._section_params("Kapitel 3"), {})


class RelaxedSearch(Base):
    def test_no_hit_retries_with_one_word_left_out_narrowest_first(self):
        fake = self.patch_get(FakeGet({
            "Eigenbedarf Kündigung Vermieter": [],
            "Kündigung Vermieter": [_law("NOR9", "Zahlreiche", "", "§ 1"), _law("NOR8", "Andere", "", "§ 2")],
            "Eigenbedarf Vermieter": [],
            "Eigenbedarf Kündigung": [_law("NOR7", "Mietrechtsgesetz", "MRG", "§ 30")],
        }))
        out = SERVER._t_search_legislation({"terms": "Eigenbedarf Kündigung Vermieter"})
        self.assertEqual(len(fake.asked), 4)       # the AND search, then one per word
        self.assertIn("relaxed", out)
        self.assertEqual([a["dropped"] for a in out["relaxed"]["attempts"]],
                         ["Eigenbedarf", "Kündigung", "Vermieter"])
        self.assertEqual(out["results"][0]["id"], "NOR7")      # 1 hit beats 2 hits
        self.assertEqual(out["results"][0]["dropped_term"], "Vermieter")

    def test_a_hit_found_in_more_attempts_comes_first(self):
        mrg = _law("NOR6", "Mietrechtsgesetz", "MRG", "§ 30")
        self.patch_get(FakeGet({
            "a b c": [],
            "b c": [mrg, _law("NOR2", "X", "", "§ 1")],
            "a c": [_law("NOR3", "Y", "", "§ 1")],
            "a b": [mrg],
        }))
        out = SERVER._t_search_legislation({"terms": "a b c"})
        self.assertEqual(out["results"][0]["id"], "NOR6")
        self.assertEqual(out["results"][0]["matched_in_attempts"], 2)
        self.assertEqual(out["results"][0]["dropped_term"], "c")       # its narrowest search left out c

    def test_at_most_relax_max_retries(self):
        fake = self.patch_get(FakeGet({}))
        SERVER._t_search_legislation({"terms": "a b c d e f g"})
        self.assertEqual(len(fake.asked), 1 + ris.RELAX_MAX)

    def test_a_hit_is_not_relaxed_and_operators_are_left_alone(self):
        fake = self.patch_get(FakeGet({"x ODER y": []}, [_law("NOR1", "A", "", "§ 1")]))
        out = SERVER._t_search_legislation({"terms": "Kündigungsgrund Vermieter"})
        self.assertNotIn("relaxed", out)
        SERVER._t_search_legislation({"terms": "x ODER y"})
        self.assertEqual(len(fake.asked), 2)


class Provision(Base):
    def test_exact_abbreviation_wins_and_text_is_read_from_the_file(self):
        fake = self.patch_get(FakeGet({}, [
            _law("NOR5", "Kategoriebeträge nach dem Mietrechtsgesetz", "", "§ 30"),
            _law("NOR6", "Mietrechtsgesetz", "MRG", "§ 30")]))
        urls = []

        def opener(req, timeout=60):
            urls.append(req.full_url)
            return _Response("<html><head><style>x</style></head><body><p>§ 30. (1) Der Vermieter kann "
                             "nur aus wichtigen Gründen den Mietvertrag kündigen.</p></body></html>")
        with mock.patch("urllib.request.urlopen", opener), mock.patch.object(ris, "bugun", lambda: "2026-12-13"):
            out = SERVER._t_get_provision({"title": "MRG", "section": "§ 30"})
        self.assertEqual(fake.asked[0]["Abschnitt.Von"], "30")
        self.assertEqual(fake.asked[0]["Titel"], "MRG")
        self.assertEqual(out["id"], "NOR6")
        self.assertIn("wichtigen Gründen", out["text"])
        self.assertNotIn("x", out["text"].split())
        self.assertEqual(out["citation"], "MRG § 30, idF gültig am 2026-12-13 (RIS NOR6)")
        self.assertEqual(urls, ["https://ogd.ris.bka.gv.at/Dokumente/Bundesnormen/NOR6/NOR6.html"])
        self.assertEqual(out["other_matches"][0]["id"], "NOR5")

    def test_missing_section_says_so_with_the_uyari_line(self):
        self.patch_get(FakeGet({}))
        with self.assertRaises(McpError) as ctx:
            SERVER._t_get_provision({"title": "MRG", "section": "§ 999"})
        self.assertIn("UYARI: veri çekilemedi", str(ctx.exception))


class NormPhrase(unittest.TestCase):
    def test_shapes(self):
        self.assertEqual(ris._norm_phrase("MRG §30"), '"§ 30 MRG"')
        self.assertEqual(ris._norm_phrase("ABGB § 1295"), '"§ 1295 ABGB"')
        self.assertEqual(ris._norm_phrase("§ 12a MRG"), '"§ 12a MRG"')
        self.assertEqual(ris._norm_phrase("Art. 7 B-VG"), "")


class Decisions(Base):
    REFS = [_case("Rechtssatz", "2Ob555/84; 1Ob707/87", "2026-10-28", "JJR_1"),
            _case("Text", "3Ob171/26g", "2026-10-28", "JJT_20261028_OGH0002_0030OB00171_26G0000_000"),
            _case("Rechtssatz", "3Ob508/88", "2026-10-28", "JJR_2")]

    def test_judgments_only_by_default_and_the_flag_is_sent(self):
        fake = self.patch_get(FakeGet({}, self.REFS))
        out = SERVER._t_search_caselaw({"terms": "Eigenbedarf", "norm": "MRG §30"})
        self.assertEqual(fake.asked[0]["Dokumenttyp.SucheInEntscheidungstexten"], "true")
        self.assertNotIn("Dokumenttyp.SucheInRechtssaetzen", fake.asked[0])   # it would bring both kinds
        # Judgments have no norm index: the norm goes into the text search as the court writes it.
        self.assertNotIn("Norm", fake.asked[0])
        self.assertEqual(fake.asked[0]["Suchworte"], 'Eigenbedarf "§ 30 MRG"')
        self.assertEqual(out["norm_as_text"], '"§ 30 MRG"')
        self.assertEqual([r["docket"] for r in out["results"]], ["3Ob171/26g"])
        self.assertEqual(out["rechtssaetze_on_page"], 2)

    def test_rechtssatz_on_request(self):
        fake = self.patch_get(FakeGet({}, self.REFS))
        out = SERVER._t_search_caselaw({"terms": "Eigenbedarf", "norm": "MRG §30", "document_type": "rechtssatz"})
        self.assertNotIn("Dokumenttyp.SucheInEntscheidungstexten", fake.asked[0])
        self.assertEqual(fake.asked[0]["Norm"], "MRG §30")      # Rechtssätze do carry the norm index
        self.assertEqual(len(out["results"]), 2)

    def test_get_decision_reads_the_judgment_file(self):
        self.patch_get(FakeGet({}, self.REFS))
        urls = []

        def opener(req, timeout=60):
            urls.append(req.full_url)
            return _Response("<html><body><p>Der Oberste Gerichtshof hat als Rekursgericht</p></body></html>")
        with mock.patch("urllib.request.urlopen", opener):
            out = SERVER._t_get_decision({"docket": "3 Ob 171/26g"})
        self.assertEqual(out["docket"], "3Ob171/26g")
        self.assertIn("Oberste Gerichtshof", out["text"])
        self.assertTrue(urls[0].startswith("https://ogd.ris.bka.gv.at/Dokumente/Justiz/JJT_"))

    def test_unknown_docket_is_an_error_not_a_rechtssatz(self):
        self.patch_get(FakeGet({}, self.REFS[:1]))
        with self.assertRaises(McpError):
            SERVER._t_get_decision({"docket": "2Ob555/84"})


class SourceLimit(unittest.TestCase):
    def test_every_search_and_file_goes_through_the_gate(self):
        saat = hizli(ris)
        calls = []

        def opener(req, timeout=60):
            calls.append(req.full_url)
            return _Response('{"OgdSearchResult": {"OgdDocumentResults": {"Hits": {"#text": "0"}}}}')
        with mock.patch("urllib.request.urlopen", opener):
            ris.RisClient().search_caselaw(terms="a")
            ris.RisClient().search_caselaw(terms="b")
        self.assertEqual(len(calls), 2)
        self.assertGreaterEqual(saat.uyunan, 2.0)      # the second request waited for the first


if __name__ == "__main__":
    unittest.main()
