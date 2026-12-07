"""United States backend without the network: answers recorded from the live APIs on 2026-12-07
(duman.py --kaydet).

    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import io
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

import server  # noqa: E402
import usfed  # noqa: E402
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
    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        a = self.answers.pop(0) if self.answers else b"{}"
        if isinstance(a, BaseException):
            raise a
        return _Resp(a)

    def url(self, i: int = -1) -> str:
        return self.requests[i].full_url

    def params(self, i: int = -1):
        return urllib.parse.parse_qsl(urllib.parse.urlsplit(self.url(i)).query)


class Clock:
    def __init__(self):
        self.t, self.slept = 1000.0, []

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s


def _client(fake: Fake, clock: Clock = None) -> usfed.UsClient:
    usfed.sinir_sifirla()
    clock = clock or Clock()
    for host in usfed.SINIRLAR:
        usfed.sinir_al(host, saat=clock.now, uyku=clock.sleep)
    return usfed.UsClient(opener=fake)


class FederalRegister(unittest.TestCase):
    def test_recorded_search(self):
        fake = Fake(_fx("fr_search.json"))
        out = _client(fake).search_federal_register("privacy act exemptions", "rule", "", "", 3)
        top = out["results"][0]
        self.assertEqual(top["document_number"], "2026-20469")
        self.assertEqual(top["citation"], "91 FR 63495")
        self.assertEqual(top["type"], "Rule")
        self.assertIn("Treasury Department", top["agencies"])
        self.assertTrue(top["url"].startswith("https://www.federalregister.gov/documents/"))
        self.assertTrue(top["pdf_url"].startswith("https://www.govinfo.gov/"))
        self.assertLessEqual(len(top["abstract"]), 600)
        self.assertGreater(out["total"], 0)
        params = fake.params()
        self.assertIn(("conditions[term]", "privacy act exemptions"), params)
        self.assertIn(("conditions[type][]", "RULE"), params)
        self.assertIn(("order", "relevance"), params)
        self.assertIn(("fields[]", "citation"), params)

    def test_date_filters_are_sent(self):
        fake = Fake(_fx("fr_search.json"))
        _client(fake).search_federal_register("privacy", "", "2026-11-01", "2026-11-30", 2)
        params = fake.params()
        self.assertIn(("conditions[publication_date][gte]", "2026-11-01"), params)
        self.assertIn(("conditions[publication_date][lte]", "2026-11-30"), params)

    def test_recorded_document(self):
        fake = Fake(_fx("fr_document.json"))
        out = _client(fake).get_federal_register_document("2026-23762")
        self.assertTrue(out["found"])
        self.assertEqual(out["citation"], "91 FR 75462")
        self.assertEqual(out["cfr_references"], ["29 CFR Part 2400"])
        self.assertEqual(out["comments_close_on"], "2026-12-23")
        self.assertEqual(out["full_citation"],
                         "Regulations Implementing the Privacy Act, 91 FR 75462 (2026-11-23), document 2026-23762")
        self.assertIsNone(out["text"])
        self.assertEqual(set(out["metin_notu"]), {"tr", "az", "en"})
        self.assertTrue(fake.url().endswith("/api/v1/documents/2026-23762.json"))
        self.assertNotIn("full_text", fake.url())

    def test_unknown_document_is_not_found_and_not_a_failure(self):
        err = urllib.error.HTTPError("x", 404, "nf", {}, io.BytesIO(b""))
        fake = Fake(err, err, err, _fx("fr_document.json"))
        c = _client(fake)
        for _ in range(3):
            self.assertFalse(c.get_federal_register_document("2026-00000")["found"])
        self.assertTrue(c.get_federal_register_document("2026-23762")["found"])   # 404s did not stop the source

    def test_bad_input_is_refused_without_a_request(self):
        fake = Fake()
        c = _client(fake)
        for call in (lambda: c.search_federal_register(""), lambda: c.search_federal_register("x", "law"),
                     lambda: c.search_federal_register("x", "", "2026/11/01"),
                     lambda: c.get_federal_register_document("../../x")):
            with self.assertRaises(usfed.UsHatasi):
                call()
        self.assertEqual(fake.requests, [])
        with self.assertRaises(McpError):
            server.TOOLS[1].handler({"document_number": "a b"})


class Ecfr(unittest.TestCase):
    def test_recorded_search(self):
        fake = Fake(_fx("ecfr_search.json"))
        out = _client(fake).search_cfr("truth in lending", 12, 3)
        top = out["results"][0]
        self.assertEqual(top["citation"], "12 CFR 1026.1")
        self.assertEqual(top["url"], "https://www.ecfr.gov/current/title-12/section-1026.1")
        self.assertNotIn("<strong>", top["heading"] + top["excerpt"] + top["part_heading"])
        self.assertEqual(set(out["ecfr_notu"]), {"tr", "az", "en"})
        params = fake.params()
        self.assertIn(("hierarchy[title]", "12"), params)
        self.assertTrue(fake.url().startswith("https://www.ecfr.gov/api/search/v1/results?"))

    def test_recorded_versions(self):
        fake = Fake(_fx("ecfr_versions.json"))
        out = _client(fake).cfr_history(12, "1026.1")
        self.assertTrue(out["found"])
        self.assertEqual(out["citation"], "12 CFR 1026.1")
        self.assertEqual(out["latest_amendment_date"], "2025-10-01")
        self.assertEqual(out["version_count"], 5)
        self.assertEqual(out["versions"][0]["date"], "2025-10-01")
        self.assertEqual(out["versions"][0]["url"], "https://www.ecfr.gov/on/2025-10-01/title-12/section-1026.1")
        self.assertEqual(out["url"], "https://www.ecfr.gov/current/title-12/section-1026.1")
        self.assertTrue(out["heading"].startswith("§ 1026.1"))
        self.assertEqual(fake.url(), "https://www.ecfr.gov/api/versioner/v1/versions/title-12.json?section=1026.1")

    def test_robots_closed_paths_are_never_asked(self):
        fake = Fake(_fx("ecfr_search.json"), _fx("ecfr_versions.json"))
        c = _client(fake)
        c.search_cfr("truth in lending")
        c.cfr_history(12, part="1026")
        for req in fake.requests:
            for closed in ("/api/versioner/v1/full/", "/api/renderer/v1/content/", "/search?", "/on/", "/compare/"):
                self.assertNotIn(closed, req.full_url)

    def test_bad_title_and_section(self):
        fake = Fake()
        c = _client(fake)
        for call in (lambda: c.cfr_history(51, "1"), lambda: c.cfr_history("x", "1"),
                     lambda: c.cfr_history(12, "1026.1/../x"), lambda: c.cfr_history(12)):
            with self.assertRaises(usfed.UsHatasi):
                call()
        self.assertEqual(fake.requests, [])


class Limit(unittest.TestCase):
    def test_hosts_have_their_own_limit_and_two_seconds_apart(self):
        clock = Clock()
        fake = Fake(_fx("fr_search.json"), _fx("ecfr_search.json"), _fx("fr_search.json"))
        c = _client(fake, clock)
        c.search_federal_register("privacy")
        c.search_cfr("truth in lending")          # another host: no wait
        self.assertEqual(clock.slept, [])
        c.search_federal_register("privacy")      # same host again: waits
        self.assertEqual(len(clock.slept), 1)
        self.assertGreaterEqual(clock.slept[0], 2.0)

    def test_three_failures_in_a_row_stop_the_source(self):
        err = urllib.error.HTTPError("x", 500, "err", {}, io.BytesIO(b""))
        fake = Fake(err, err, err, _fx("fr_search.json"))
        c = _client(fake)
        for _ in range(3):
            with self.assertRaises(usfed.UsHatasi):
                c.search_federal_register("privacy")
        with self.assertRaises(usfed.UsHatasi) as ctx:
            c.search_federal_register("privacy")
        self.assertEqual(ctx.exception.kod, "UPSTREAM_RATE_LIMIT")
        self.assertEqual(len(fake.requests), 3)

    def test_retry_after_is_obeyed(self):
        err = urllib.error.HTTPError("x", 429, "slow", {"Retry-After": "60"}, io.BytesIO(b""))
        fake = Fake(err, _fx("ecfr_search.json"))
        c = _client(fake)
        with self.assertRaises(usfed.UsHatasi):
            c.search_cfr("truth")
        with self.assertRaises(usfed.UsHatasi) as ctx:
            c.search_cfr("truth")
        self.assertEqual(ctx.exception.kod, "UPSTREAM_RATE_LIMIT")
        self.assertEqual(len(fake.requests), 1)

    def test_failure_answers_with_the_warning_in_three_languages(self):
        usfed.sinir_sifirla()
        usfed._KAYIT[usfed.ECFR_HOST] = usfed.sinir.KaynakSiniri(usfed.ECFR_HOST, gunluk=0)
        server._client = usfed.UsClient(opener=Fake())
        out = server.TOOLS[2].handler({"query": "truth"})
        self.assertEqual(out["error_code"], "UPSTREAM_RATE_LIMIT")
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.ecfr.gov/")
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})

    def test_values_are_not_looser_than_the_rule(self):
        for host, v in usfed.SINIRLAR.items():
            self.assertGreaterEqual(v["aralik_s"], 2.0, host)
            self.assertLessEqual(v["gunluk"], 1000, host)

    def test_other_hosts_are_refused(self):
        with self.assertRaises(usfed.UsHatasi):
            _client(Fake()).get_json("https://api.govinfo.gov/collections")


class Texts(unittest.TestCase):
    DASH = re.compile(r"\s[-–—]\s|—|–")

    def test_tools_and_notes(self):
        names = [t.name for t in server.TOOLS]
        self.assertEqual(names, ["search_federal_register", "get_federal_register_document", "search_cfr",
                                 "cfr_section_history", "server_status"])
        for t in server.TOOLS[:4]:
            self.assertIn("TR: ", t.description)
            self.assertIn("AZ: ", t.description)
        texts = [server.INSTRUCTIONS] + [t.description for t in server.TOOLS]
        texts += list(usfed.FR_METIN_NOTU.values()) + list(usfed.ECFR_NOTU.values()) + list(usfed.UYARI_DILLER.values())
        for text in texts:
            self.assertIsNone(self.DASH.search(text), text[:80])
            self.assertNotIn("ArthurLegal", text)


if __name__ == "__main__":
    unittest.main()
