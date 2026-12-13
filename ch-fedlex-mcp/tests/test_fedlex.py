"""Fedlex backend without the network: answers recorded from the live endpoint on 2026-12-07 (duman.py --kaydet).

    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import unittest
import urllib.error
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.pop("FLY_APP_NAME", None)
os.environ["KAYNAK_MAKINE_SAYISI"] = "1"

import fedlex  # noqa: E402
import opencaselaw  # noqa: E402
import server  # noqa: E402
from mcpcore import McpError  # noqa: E402

FX = os.path.join(HERE, "fixtures")


def _fx(name: str) -> bytes:
    with open(os.path.join(FX, name), "rb") as fh:
        return fh.read()


class _Resp:
    def __init__(self, body: bytes, status: int = 200):
        self.body, self.status = body, status

    def read(self, n: int = -1) -> bytes:
        return self.body if n is None or n < 0 else self.body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *e):
        return False


class Fake:
    """Opener that answers from fixtures (or raises) and remembers every request."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        a = self.answers.pop(0) if self.answers else b'{"results": {"bindings": []}}'
        if isinstance(a, BaseException):
            raise a
        return _Resp(a)

    def query(self, i: int = -1) -> str:
        body = self.requests[i].data.decode("utf-8")
        return urllib.parse.parse_qs(body)["query"][0]


class Clock:
    def __init__(self):
        self.t, self.slept = 1000.0, []

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s


def _client(fake: Fake, clock: Clock = None) -> fedlex.FedlexClient:
    fedlex.sinir_sifirla()
    clock = clock or Clock()
    fedlex.sinir_al(fedlex.DATA_HOST, saat=clock.now, uyku=clock.sleep)
    return fedlex.FedlexClient(opener=fake, today=lambda: "2026-12-07")


class Search(unittest.TestCase):
    def test_recorded_search_ranks_the_act_before_its_ordinances(self):
        fake = Fake(_fx("search_datenschutz.json"))
        out = _client(fake).search_laws("Datenschutz", "de", True, 5)
        top = out["results"][0]
        self.assertEqual(top["sr_number"], "235.1")
        self.assertEqual(top["short_title"], "DSG")
        self.assertEqual(top["status"], {"code": "0", "label": "in force"})
        self.assertEqual(top["eli"], "https://fedlex.data.admin.ch/eli/cc/2022/491")
        self.assertEqual(top["url"], "https://www.fedlex.admin.ch/eli/cc/2022/491/de")
        self.assertTrue(top["citation"].startswith("SR 235.1, Bundesgesetz"), top["citation"])
        self.assertTrue(top["citation"].endswith(top["eli"]))
        self.assertEqual([r["sr_number"] for r in out["results"][:3]], ["235.1", "235.11", "235.13"])

    def test_request_is_one_post_with_words_and_in_force_filter(self):
        fake = Fake(_fx("search_datenschutz.json"))
        _client(fake).search_laws("Datenschutz", "de", True, 5)
        self.assertEqual(len(fake.requests), 1)
        req = fake.requests[0]
        self.assertEqual(req.full_url, fedlex.SPARQL_URL)
        self.assertEqual(req.get_method(), "POST")
        self.assertIn("Arthur", req.get_header("User-agent"))
        q = fake.query()
        self.assertIn('CONTAINS(LCASE(STR(?t)), "datenschutz")', q)
        self.assertIn("enforcement-status/0", q)
        self.assertIn("language/DEU", q)

    def test_sr_number_uses_the_taxonomy_notation_and_the_old_id(self):
        fake = Fake(_fx("search_datenschutz.json"))
        _client(fake).search_laws("235.1", "fr", False, 5)
        q = fake.query()
        self.assertIn('FILTER(STR(?x) = "235.1")', q)
        self.assertIn("classifiedByTaxonomyEntry/skos:notation", q)
        self.assertIn("historicalLegalId", q)
        self.assertIn("language/FRA", q)
        self.assertNotIn("enforcement-status/0>)", q)

    def test_quotes_cannot_leave_the_string(self):
        fake = Fake(_fx("search_datenschutz.json"))
        _client(fake).search_laws('foo" } } DROP ALL #', "de", True, 5)
        q = fake.query()
        self.assertNotIn('foo" }', q)
        self.assertNotIn("DROP ALL", q)
        self.assertIn('"foo"', q)

    def test_bad_language_is_refused_without_a_request(self):
        fake = Fake()
        with self.assertRaises(fedlex.FedlexHatasi):
            _client(fake).search_laws("x", "tr")
        self.assertEqual(fake.requests, [])


class GetLaw(unittest.TestCase):
    def test_recorded_code_of_obligations(self):
        fake = Fake(_fx("get_220.json"))
        out = _client(fake).get_law(sr_number="220")
        self.assertTrue(out["found"])
        self.assertEqual(out["sr_number"], "220")
        self.assertEqual(out["short_title"], "OR")
        self.assertEqual(set(out["titles"]), {"de", "fr", "it", "rm", "en"})
        self.assertEqual(out["titles"]["fr"]["short_title"], "CO")
        self.assertEqual(out["date_document"], "1911-03-30")
        self.assertEqual(out["in_force_since"], "1912-01-01")
        self.assertEqual(out["basic_act"]["eli"], "https://fedlex.data.admin.ch/eli/oc/27/317_321_377")
        self.assertEqual(out["current_version"]["date"], "2026-10-01")
        self.assertEqual(out["current_version"]["url"],
                         "https://www.fedlex.admin.ch/eli/cc/27/317_321_377/20261001/de")
        self.assertEqual([v["date"] for v in out["upcoming_versions"]], ["2027-07-01", "2029-01-01"])
        self.assertEqual(len(out["recent_versions"]), 5)
        self.assertEqual(out["version_count"], 102)
        self.assertIsNone(out["text"])
        self.assertEqual(set(out["metin_notu"]), {"tr", "az", "en"})
        self.assertIn("2027-07-01", out["gelecek_notu"]["az"])
        self.assertTrue(out["citation"].startswith("SR 220, Bundesgesetz vom 30. März 1911"))
        self.assertIn("(OR)", out["citation"])

    def test_sr_anchor_and_eli_anchor(self):
        fake = Fake(_fx("get_220.json"), _fx("get_220.json"))
        c = _client(fake)
        c.get_law(sr_number="220")
        self.assertIn('FILTER(STR(?x) = "220")', fake.query(0))
        c.get_law(eli="https://www.fedlex.admin.ch/eli/cc/27/317_321_377/20260101/de")
        self.assertIn("VALUES ?ca { <https://fedlex.data.admin.ch/eli/cc/27/317_321_377> }", fake.query(1))

    def test_english_carries_the_language_note(self):
        out = _client(Fake(_fx("get_220.json"))).get_law(sr_number="220", language="en")
        self.assertEqual(out["short_title"], "CO")
        self.assertIn("not an official language", out["language_note"])

    def test_unknown_number_is_not_found_not_an_error(self):
        out = _client(Fake(b'{"results": {"bindings": []}}')).get_law(sr_number="999.999")
        self.assertFalse(out["found"])
        self.assertNotIn("error", out)

    def test_bad_input_is_refused(self):
        for kw in ({"sr_number": "abc"}, {"eli": "https://example.com/eli/cc/1"}, {}):
            fake = Fake()
            with self.assertRaises(fedlex.FedlexHatasi):
                _client(fake).get_law(**kw)
            self.assertEqual(fake.requests, [])
        with self.assertRaises(McpError):
            server.TOOLS[1].handler({"sr_number": "abc"})


class Limit(unittest.TestCase):
    def test_two_calls_are_two_seconds_apart(self):
        clock = Clock()
        c = _client(Fake(_fx("search_datenschutz.json"), _fx("search_datenschutz.json")), clock)
        c.search_laws("Datenschutz")
        c.search_laws("Datenschutz")
        self.assertEqual(len(clock.slept), 1)
        self.assertGreaterEqual(clock.slept[0], 2.0)

    def test_three_failures_in_a_row_stop_the_source(self):
        err = urllib.error.URLError("down")
        fake = Fake(err, err, err, _fx("search_datenschutz.json"))
        c = _client(fake)
        for _ in range(3):
            with self.assertRaises(fedlex.FedlexHatasi):
                c.search_laws("Datenschutz")
        with self.assertRaises(fedlex.FedlexHatasi) as ctx:
            c.search_laws("Datenschutz")
        self.assertEqual(ctx.exception.kod, "UPSTREAM_RATE_LIMIT")
        self.assertEqual(len(fake.requests), 3)

    def test_retry_after_is_obeyed(self):
        err = urllib.error.HTTPError(fedlex.SPARQL_URL, 503, "busy", {"Retry-After": "120"}, io.BytesIO(b""))
        fake = Fake(err, _fx("search_datenschutz.json"))
        c = _client(fake)
        with self.assertRaises(fedlex.FedlexHatasi):
            c.search_laws("Datenschutz")
        with self.assertRaises(fedlex.FedlexHatasi) as ctx:
            c.search_laws("Datenschutz")
        self.assertEqual(ctx.exception.kod, "UPSTREAM_RATE_LIMIT")
        self.assertEqual(len(fake.requests), 1)

    def test_daily_cap_answers_with_the_warning_in_three_languages(self):
        fedlex.sinir_sifirla()
        fedlex._KAYIT[fedlex.DATA_HOST] = fedlex.sinir.KaynakSiniri(fedlex.DATA_HOST, gunluk=0)
        server._client = fedlex.FedlexClient(opener=Fake())
        out = server.TOOLS[0].handler({"query": "Datenschutz"})
        self.assertEqual(out["error_code"], "UPSTREAM_RATE_LIMIT")
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://"))
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})

    def test_values_are_not_looser_than_the_rule(self):
        for host, v in fedlex.SINIRLAR.items():
            self.assertGreaterEqual(v["aralik_s"], 2.0, host)
            self.assertLessEqual(v["gunluk"], 1000, host)


class Texts(unittest.TestCase):
    DASH = re.compile(r"\s[-–—]\s|—|–")

    def test_tools_and_notes(self):
        names = [t.name for t in server.TOOLS]
        self.assertEqual(names, ["search_laws", "get_law", "get_article", "search_articles", "search_decisions",
                                 "get_decision", "server_status"])
        for t in server.TOOLS[:6]:
            self.assertIn("TR: ", t.description)
            self.assertIn("AZ: ", t.description)
        texts = [server.INSTRUCTIONS] + [t.description for t in server.TOOLS]
        texts += list(fedlex.METIN_NOTU.values()) + list(fedlex.GELECEK_NOTU.values()) + list(fedlex.UYARI_DILLER.values())
        texts += list(opencaselaw.KAYNAK_NOTU.values()) + list(opencaselaw.UYARI_DILLER.values())
        for text in texts:
            self.assertIsNone(self.DASH.search(text), text[:80])
            self.assertNotIn("ArthurLegal", text)

    def test_robots_closed_file_store_is_never_asked(self):
        fake = Fake(_fx("get_220.json"))
        _client(fake).get_law(sr_number="220")
        for req in fake.requests:
            self.assertNotIn("/filestore/", req.full_url)
            self.assertNotIn("filestore", fake.query())


if __name__ == "__main__":
    unittest.main()


# --------------------------------------------------------------------------- #
# T115: official article text (version in force) and OpenCaseLaw
# --------------------------------------------------------------------------- #
def _client_on(fake: Fake, today: str) -> fedlex.FedlexClient:
    fedlex.sinir_sifirla()
    fedlex._HTML_CACHE.clear()
    clock = Clock()
    fedlex.sinir_al(fedlex.DATA_HOST, saat=clock.now, uyku=clock.sleep)
    return fedlex.FedlexClient(opener=fake, today=lambda: today)


class Article(unittest.TestCase):
    """sparql_220_html.json: recorded 2026-12-13 (versions 2025-10-01 .. 2027-07-01, ca/t/s columns added);
    or_20261001_parca.html: three <article> blocks cut from the 2026-10-01 German HTML file."""

    def test_future_version_is_not_the_law(self):
        fake = Fake(_fx("sparql_220_html.json"), _fx("or_20261001_parca.html"))
        out = _client_on(fake, "2026-12-13").get_article("220", "201")
        self.assertEqual(out["version_date"], "2026-10-01")          # not 2027-07-01
        self.assertIn("/20261001/", fake.requests[1].full_url)
        self.assertEqual([v["date"] for v in out["upcoming_versions"]], ["2027-07-01"])
        self.assertIn("2027-07-01", out["gelecek_notu"]["tr"])
        self.assertTrue(out["found"])
        self.assertTrue(out["text"].startswith("1 Der Käufer soll"))
        self.assertIn("\n2 Versäumt dieses der Käufer", out["text"])
        self.assertNotIn("74", out["text"].split("unwirksam.")[-1])   # footnote mark left out
        self.assertEqual(out["citation"], "Art. 201 OR (SR 220), Fassung vom 2026-10-01")

    def test_as_of_reads_the_older_version(self):
        fake = Fake(_fx("sparql_220_html.json"), _fx("or_20261001_parca.html"))
        out = _client_on(fake, "2026-12-13").get_article("220", "41", as_of="2026-05-01")
        self.assertEqual(out["version_date"], "2026-01-01")
        self.assertIn("/20260101/", fake.requests[1].full_url)

    def test_on_the_day_of_the_future_version_it_is_used(self):
        fake = Fake(_fx("sparql_220_html.json"), _fx("or_20261001_parca.html"))
        out = _client_on(fake, "2027-07-01").get_article("220", "41")
        self.assertEqual(out["version_date"], "2027-07-01")
        self.assertNotIn("upcoming_versions", out)

    def test_article_with_letter(self):
        fake = Fake(_fx("sparql_220_html.json"), _fx("or_20261001_parca.html"))
        out = _client_on(fake, "2026-12-13").get_article("220", "6a")
        self.assertTrue(out["text"].startswith("1 Die Zusendung einer unbestellten Sache"))

    def test_missing_article_says_so(self):
        fake = Fake(_fx("sparql_220_html.json"), _fx("or_20261001_parca.html"))
        out = _client_on(fake, "2026-12-13").get_article("220", "999")
        self.assertFalse(out["found"])
        self.assertIn("note", out)

    def test_bad_input_is_refused_before_any_request(self):
        fake = Fake()
        c = _client_on(fake, "2026-12-13")
        for args in (("22x", "1"), ("220", "1; DROP"), ("220", "41", "en")):
            with self.assertRaises(fedlex.FedlexHatasi):
                c.get_article(*args)
        self.assertEqual(fake.requests, [])

    def test_only_the_file_store_host_is_read(self):
        with self.assertRaises(fedlex.FedlexHatasi):
            _client_on(Fake(), "2026-12-13")._html("https://example.org/filestore/x.html")


def _ocl(fake: Fake) -> opencaselaw.OpenCaseLawClient:
    fedlex.sinir_sifirla()
    clock = Clock()
    fedlex.sinir_al(opencaselaw.HOST, saat=clock.now, uyku=clock.sleep)
    return opencaselaw.OpenCaseLawClient(opener=fake)


class OpenCaseLaw(unittest.TestCase):
    """Answers recorded from https://mcp.opencaselaw.ch/api on 2026-12-13 (decision text cut to 6,000 chars)."""

    def test_decision_search_keeps_the_court_link_and_the_source_note(self):
        fake = Fake(_fx("ocl_decisions.json"))
        out = _ocl(fake).search_decisions("Mängelrüge Kaufvertrag", court="bger", limit=3)
        first = out["results"][0]
        self.assertEqual(first["decision_id"], "bger_4A_399_2018")
        self.assertEqual(first["citation_string_de"], "BGer 4A_399/2018 vom 8. Februar 2019")
        self.assertIn("source_url", first)
        self.assertIn("resmî yayını değil", out["kaynak_notu"]["tr"])
        url = fake.requests[0].full_url
        self.assertTrue(url.startswith("https://mcp.opencaselaw.ch/api/decisions?"))
        self.assertIn("court=bger", url)

    def test_decision_text(self):
        out = _ocl(Fake(_fx("ocl_decision.json"))).get_decision("bger_4A_399_2018", 3000)
        self.assertTrue(out["found"])
        self.assertEqual(len(out["text"]), 3000)
        self.assertTrue(out["truncated"])
        self.assertEqual(out["ecli"], "ECLI:CH:BGER:2019:4A_399.2018")
        self.assertIn("Art. 201 Abs. 3 OR", out["statutes"])

    def test_article_search_points_to_the_official_text(self):
        out = _ocl(Fake(_fx("ocl_laws_search.json"))).search_articles("Mängel Kaufsache Rüge")
        first = out["results"][0]
        self.assertEqual(first["next_step"]["tool"], "ch_get_article")
        self.assertEqual(first["next_step"]["arguments"]["sr_number"], first["sr_number"])
        self.assertNotIn(">>>", first["snippet"])

    def test_upstream_failure_gives_the_uyari_line(self):
        err = urllib.error.HTTPError("https://mcp.opencaselaw.ch/api/decisions", 503, "x", None, None)
        tool = [t for t in server.TOOLS if t.name == "search_decisions"][0]
        eski, server._ocl = server._ocl, _ocl(Fake(err))
        try:
            out = tool.handler({"query": "Mietzins"})
        finally:
            server._ocl = eski
        self.assertTrue(out["unavailable"])
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi"))

    def test_bad_id_is_refused(self):
        with self.assertRaises(fedlex.FedlexHatasi):
            _ocl(Fake()).get_decision("../../etc")
