"""T115 (2026-12-13), 2nd round: the Netherlands searches with the question, live.

Fixtures are live responses of 2026-12-13 (wetten.overheid.nl text search, the BWB SRU record of BW Boek 7,
a trimmed BWB XML, uitspraken.rechtspraak.nl /api/zoek); nothing here touches the network.

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import unittest
import urllib.parse
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import rechtspraak  # noqa: E402
from mcpcore import McpError  # noqa: E402


def _load_server():
    spec = importlib.util.spec_from_file_location("nl_server_t115", os.path.join(ROOT, "server.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SERVER = _load_server()


def _fixture(name: str) -> str:
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as fh:
        return fh.read()


EMPTY_PAGE = "<html><body><p>0 resultaten gevonden</p></body></html>"


class FakeWetten:
    """Stands in for rechtspraak._fetch: a text search answers from `pages` by its words and phrase flag."""

    def __init__(self, pages=None, routes=None):
        self.pages = pages or {}
        self.routes = routes or {}
        self.urls = []

    def __call__(self, url, timeout=90):
        self.urls.append(url)
        if "/zoeken/zoekresultaat/" in url:
            parts = url.split("/")
            words = urllib.parse.unquote(parts[parts.index("tekst") + 1])
            phrase = parts[parts.index("tekstf") + 1] == "1"
            return self.pages.get((words, phrase), EMPTY_PAGE)
        for needle, name in self.routes.items():
            if needle in url:
                return _fixture(name)
        raise AssertionError("unexpected upstream URL: %s" % url)


class Base(unittest.TestCase):
    def setUp(self):
        # A fresh cache for every test: get_provision keeps parsed XML in memory.
        SERVER._laws = rechtspraak.WettenClient()

    def patch_fetch(self, fake):
        patcher = mock.patch.object(rechtspraak, "_fetch", fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake


class TextSearch(Base):
    PAGE = _fixture("wetten_tekst_dringend_eigen_gebruik.html")

    def test_the_exact_phrase_is_asked_first_and_finds_bw7_274(self):
        fake = self.patch_fetch(FakeWetten({("dringend eigen gebruik", True): self.PAGE}))
        out = SERVER._t_search_legislation({"query": "dringend eigen gebruik", "limit": 5})
        self.assertEqual(out["match"], "phrase")
        self.assertEqual(len(fake.urls), 1)
        self.assertIn("/tekstf/1/", fake.urls[0])
        first = out["results"][0]
        self.assertEqual((first["title"], first["article"], first["bwb_id"]),
                         ("Burgerlijk Wetboek Boek 7", "274", "BWBR0005290"))
        self.assertEqual(first["path"], "Boek7/Titeldeel4/Afdeling5/ParagraafOnderafdeling4/Artikel274")
        self.assertEqual(first["kind"], "Wetten")
        self.assertTrue(first["url"].startswith("https://wetten.overheid.nl/BWBR0005290/2026-12-09/0#Boek7_"))
        self.assertEqual(first["citation"], "Burgerlijk Wetboek Boek 7, artikel 274 (BWBR0005290)")
        self.assertEqual(out["regulations"], 8)
        self.assertLessEqual(out["returned"], 5)

    def test_the_date_is_always_sent(self):
        fake = self.patch_fetch(FakeWetten({("dringend eigen gebruik", True): self.PAGE}))
        SERVER._t_search_legislation({"query": "dringend eigen gebruik", "as_of": "2020-03-01"})
        self.assertIn("/d/01-03-2020/", fake.urls[0])
        with mock.patch.object(rechtspraak, "bugun", return_value="2026-12-13"):
            out = SERVER._t_search_legislation({"query": "dringend eigen gebruik"})
        self.assertIn("/d/13-12-2026/", fake.urls[-1])
        self.assertEqual(out["in_force_on"], "2026-12-13")

    def test_no_phrase_hit_falls_back_to_all_words(self):
        fake = self.patch_fetch(FakeWetten({("eigen dringend gebruik", False): self.PAGE}))
        out = SERVER._t_search_legislation({"query": "eigen dringend gebruik"})
        self.assertEqual(out["match"], "all_words")
        self.assertEqual([t["phrase"] for t in out["tried"]], [True, False])
        self.assertIn("/tekstf/0/", fake.urls[-1])

    def test_nothing_found_leaves_out_one_word_at_a_time_and_says_which(self):
        fake = self.patch_fetch(FakeWetten({("opzegging woonruimte", False): self.PAGE}))
        out = SERVER._t_search_legislation({"query": "opzegging eigenbedarf woonruimte"})
        self.assertEqual(out["match"], "relaxed")
        self.assertEqual(out["relaxed"]["dropped"], ["eigenbedarf"])
        self.assertEqual(len(fake.urls), 3)          # phrase, all words, one word out
        self.assertTrue(out["results"])

    def test_a_search_that_never_finds_stops_after_the_relax_limit(self):
        fake = self.patch_fetch(FakeWetten())
        out = SERVER._t_search_legislation({"query": "aaa bbbb ccccc dddddd eeeeeee ffffffff"})
        self.assertEqual(out["match"], "none")
        self.assertEqual(out["results"], [])
        self.assertEqual(len(fake.urls), 2 + rechtspraak.RELAX_MAX)

    def test_a_bad_date_is_refused_with_the_warning_line(self):
        self.patch_fetch(FakeWetten())
        with self.assertRaises(McpError) as ctx:
            SERVER._t_search_legislation({"query": "huur", "as_of": "13-12-2026"})
        self.assertIn("UYARI: veri çekilemedi, teyidiniz gerekli: https://wetten.overheid.nl/", str(ctx.exception))

    def test_the_result_page_parser_reads_kind_title_and_articles(self):
        total, hits = rechtspraak._parse_hits(self.PAGE)
        self.assertEqual(total, 8)
        self.assertEqual(len(hits), 8)
        self.assertEqual(hits[0]["parts"][1]["label"], "Artikel 296")
        self.assertTrue(all(h["bwb_id"].startswith("BWBR") for h in hits))


class Provision(Base):
    ROUTES = {"zoekservice.overheid.nl/sru/Search": "bwb_bw7_2026-12-13.xml",
              "repository.officiele-overheidspublicaties.nl/bwb/BWBR0005290": "bwb_bw7_trimmed.xml"}

    def test_the_official_text_of_the_version_valid_today(self):
        fake = self.patch_fetch(FakeWetten(routes=self.ROUTES))
        with mock.patch.object(rechtspraak, "bugun", return_value="2026-12-13"):
            out = SERVER._t_get_provision({"act": "BWBR0005290", "article": "274"})
        self.assertIn('overheidbwb.geldigheidsdatum = "2026-12-13"',
                      urllib.parse.parse_qs(urllib.parse.urlparse(fake.urls[0]).query)["query"][0])
        self.assertEqual(out["label"], "Artikel 274")
        self.assertEqual(out["version"], "2026-12-09")
        self.assertEqual(out["article_in_force_since"], "2024-07-01")
        self.assertIn("zo dringend nodig heeft voor eigen gebruik", out["text"])
        self.assertTrue(out["text"].startswith("Artikel 274\n1 De rechter kan de vordering"))
        self.assertEqual(out["citation"],
                         "Burgerlijk Wetboek Boek 7, artikel 274 (BWBR0005290), geldend op 2026-12-13")
        self.assertEqual(out["matches"][0]["article"], "274")
        self.assertNotIn("warning", out)

    def test_book_colon_article_and_a_search_path_find_the_same_article(self):
        self.patch_fetch(FakeWetten(routes=self.ROUTES))
        a = SERVER._t_get_provision({"act": "BWBR0005290", "article": "7:274"})
        b = SERVER._t_get_provision({"act": "BWBR0005290",
                                     "path": "Boek7/Titeldeel4/Afdeling5/ParagraafOnderafdeling4/Artikel274"})
        c = SERVER._t_get_provision({"act": "", "path": "BWBR0005290/2026-12-09/0/Boek7/Titeldeel4/Afdeling5/"
                                                        "ParagraafOnderafdeling4/Artikel274"})
        self.assertEqual(a["text"], b["text"])
        self.assertEqual(a["text"], c["text"])

    def test_the_xml_is_fetched_once_for_two_articles(self):
        fake = self.patch_fetch(FakeWetten(routes=self.ROUTES))
        SERVER._t_get_provision({"act": "BWBR0005290", "article": "274"})
        SERVER._t_get_provision({"act": "BWBR0005290", "article": "275"})
        self.assertEqual(sum("repository.officiele" in u for u in fake.urls), 1)

    def test_a_repealed_article_is_flagged(self):
        self.patch_fetch(FakeWetten(routes=self.ROUTES))
        out = SERVER._t_get_provision({"act": "BWBR0005290", "article": "46a"})
        self.assertEqual(out["status"], "vervallen")
        self.assertIn("repealed", out["warning"])

    def test_a_missing_article_is_an_error_not_a_guess(self):
        self.patch_fetch(FakeWetten(routes=self.ROUTES))
        with self.assertRaises(McpError) as ctx:
            SERVER._t_get_provision({"act": "BWBR0005290", "article": "9999"})
        self.assertIn("has no article", str(ctx.exception))

    def test_act_and_article_are_required(self):
        self.patch_fetch(FakeWetten(routes=self.ROUTES))
        for args in ({"article": "274"}, {"act": "BWBR0005290"}):
            with self.assertRaises(McpError):
                SERVER._t_get_provision(args)


class FakePost:
    def __init__(self, data):
        self.data = data
        self.bodies = []

    def __call__(self, url, body, timeout=60):
        self.assertions_url = url
        self.bodies.append(body)
        return self.data


class CaseSearch(Base):
    DATA = json.loads(_fixture("zoek_dringend_eigen_gebruik.json"))

    def patch_post(self):
        fake = FakePost(self.DATA)
        patcher = mock.patch.object(rechtspraak, "_post_json", fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def test_the_request_has_the_site_shape(self):
        fake = self.patch_post()
        SERVER._t_search_caselaw({"query": "dringend  eigen gebruik", "court": "HR", "date_from": "2020-01-01",
                                  "date_to": "2023-12-31", "limit": 7})
        body = fake.bodies[0]
        self.assertEqual(fake.assertions_url, "https://uitspraken.rechtspraak.nl/api/zoek")
        self.assertEqual(body["SearchTerms"], [{"Term": "dringend eigen gebruik", "Field": "AlleVelden"}])
        self.assertEqual(body["SortOrder"], "Relevance")
        self.assertEqual(body["PageSize"], 7)
        self.assertEqual(body["Instanties"],
                         [{"NodeType": 1, "Identifier": "Spirit.Npi.Ecli.Domain.TypeHr", "level": 1}])
        self.assertEqual(body["Contentsoorten"], [{"NodeType": 7, "Identifier": "uitspraak", "level": 1}])
        self.assertEqual(body["Advanced"]["UitspraakdatumRange"], {"From": "01-01-2020", "To": "31-12-2023"})

    def test_opinions_all_and_newest(self):
        fake = self.patch_post()
        SERVER._t_search_caselaw({"query": "x", "kind": "opinions", "sort": "newest"})
        SERVER._t_search_caselaw({"query": "x", "kind": "all"})
        self.assertEqual(fake.bodies[0]["Contentsoorten"][0]["Identifier"], "conclusie")
        self.assertEqual(fake.bodies[0]["SortOrder"], "UitspraakDatumDesc")
        self.assertEqual(fake.bodies[1]["Contentsoorten"], [])
        self.assertNotIn("UitspraakdatumRange", fake.bodies[1]["Advanced"])

    def test_results_carry_ecli_court_date_and_related(self):
        self.patch_post()
        out = SERVER._t_search_caselaw({"query": "dringend eigen gebruik"})
        first = out["results"][0]
        self.assertEqual(first["ecli"], "ECLI:NL:GHSGR:2006:AV4672")
        self.assertEqual(first["court"], "Gerechtshof 's-Gravenhage")
        self.assertEqual(first["date"], "2006-02-03")
        self.assertEqual(first["docket"], "C04/1705")
        self.assertEqual(first["related"][0]["ecli"], "ECLI:NL:HR:2007:AZ6530")
        self.assertEqual(first["url"], "https://uitspraken.rechtspraak.nl/details?id=ECLI:NL:GHSGR:2006:AV4672")
        self.assertEqual(out["total"], 1218)

    def test_an_inactive_ecli_is_dropped(self):
        self.patch_post()
        out = SERVER._t_search_caselaw({"query": "dringend eigen gebruik"})
        self.assertNotIn("ECLI:NL:RBAMS:2020:1", [r["ecli"] for r in out["results"]])
        self.assertEqual(out["returned"], 3)

    def test_bad_filters_are_refused(self):
        self.patch_post()
        for args in ({"query": ""}, {"query": "x", "court": "kantonrechter"}, {"query": "x", "sort": "best"},
                     {"query": "x", "date_from": "1-1-2020"}):
            with self.assertRaises(McpError, msg=args) as ctx:
                SERVER._t_search_caselaw(args)
            self.assertIn("https://uitspraken.rechtspraak.nl/", str(ctx.exception))


class SourceLimit(unittest.TestCase):
    def test_every_known_host_goes_through_the_gate(self):
        seen = []

        def fake_gecit(host, fn):
            seen.append(host)
            return b"{}"
        with mock.patch.object(rechtspraak, "_gecit", fake_gecit):
            rechtspraak._fetch("https://wetten.overheid.nl/zoeken/x")
            rechtspraak._post_json("https://uitspraken.rechtspraak.nl/api/zoek", {})
            rechtspraak._fetch("https://data.rechtspraak.nl/uitspraken/content?id=x")
        self.assertEqual(seen, ["wetten.overheid.nl", "uitspraken.rechtspraak.nl", "data.rechtspraak.nl"])

    def test_wetten_waits_longer_than_the_others(self):
        self.assertGreaterEqual(rechtspraak.SINIRLAR["wetten.overheid.nl"]["aralik_s"], 3.0)
        self.assertTrue(all(v["aralik_s"] >= 2.0 for v in rechtspraak.SINIRLAR.values()))

    def test_four_tools_and_status(self):
        self.assertEqual([t.name for t in SERVER.TOOLS],
                         ["search_legislation", "get_provision", "search_caselaw", "get_decision", "server_status"])
        for t in SERVER.TOOLS[:4]:
            self.assertIn("TR: ", t.description)
            self.assertIn("AZ: ", t.description)


if __name__ == "__main__":
    unittest.main()
