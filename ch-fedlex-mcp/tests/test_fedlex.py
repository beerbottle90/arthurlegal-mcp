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
        self.assertEqual(names, ["search_laws", "get_law", "server_status"])
        for t in server.TOOLS[:2]:
            self.assertIn("TR: ", t.description)
            self.assertIn("AZ: ", t.description)
        texts = [server.INSTRUCTIONS] + [t.description for t in server.TOOLS]
        texts += list(fedlex.METIN_NOTU.values()) + list(fedlex.GELECEK_NOTU.values()) + list(fedlex.UYARI_DILLER.values())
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
