"""United States backend without the network.

Two kinds of recorded answers: the first four fixtures from the live APIs on 2026-12-07, and the folder
``canli_2026_12_09`` written by ``duman.py --kaydet`` on 2026-12-09 (three real questions, their searches and the
full texts, gzip bodies as the servers sent them, ``index.json`` maps each request to its answer).

    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import gzip
import io
import json
import os
import re
import sys
import unittest
import urllib.error
import urllib.parse
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.pop("FLY_APP_NAME", None)
os.environ["KAYNAK_MAKINE_SAYISI"] = "1"

import server  # noqa: E402
import usfed  # noqa: E402
from mcpcore import McpError  # noqa: E402

FX = os.path.join(HERE, "fixtures")
CANLI = os.path.join(FX, "canli_2026_12_09")
TOOLS = {t.name: t for t in server.TOOLS}
S1 = "non-compete clause rule"
S2 = "credit card late payment fee safe harbor"
S3 = "civil action deprivation of rights under color of state law"


def _fx(name: str) -> bytes:
    with open(os.path.join(FX, name), "rb") as fh:
        return fh.read()


class _Resp:
    def __init__(self, body: bytes, status: int = 200, headers=None):
        self.body, self.status, self.headers = body, status, headers or {}

    def read(self, n: int = -1) -> bytes:
        return self.body if n is None or n < 0 else self.body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *e):
        return False


def _http(code: int, headers=None, body: bytes = b""):
    return urllib.error.HTTPError("x", code, "x", headers or {}, io.BytesIO(body))


class Fake:
    """Answers in order; an answer is bytes, (bytes, headers) or an exception."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        a = self.answers.pop(0) if self.answers else b"{}"
        if isinstance(a, BaseException):
            raise a
        if isinstance(a, tuple):
            return _Resp(a[0], headers=a[1])
        return _Resp(a)

    def url(self, i: int = -1) -> str:
        return self.requests[i].full_url

    def params(self, i: int = -1):
        return urllib.parse.parse_qsl(urllib.parse.urlsplit(self.url(i)).query)


class Kayit:
    """Answers from canli_2026_12_09 by request; ``ek`` overrides single requests (url substring -> answer)."""

    def __init__(self, ek=None):
        with open(os.path.join(CANLI, "index.json"), encoding="utf-8") as fh:
            self.index = json.load(fh)
        self.ek = ek or {}
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        for parca, a in self.ek.items():
            if parca in req.full_url:
                if isinstance(a, BaseException):
                    raise a
                return _Resp(a[0], headers=a[1]) if isinstance(a, tuple) else _Resp(a)
        key = "%s %s" % (req.get_method(), req.full_url) + ((" " + req.data.decode("utf-8")) if req.data else "")
        e = self.index.get(key)
        if e is None:
            raise AssertionError("no recorded answer for %s" % key)
        with open(os.path.join(CANLI, e["file"]), "rb") as fh:
            body = fh.read()
        hdrs = {"Content-Type": e["content_type"] or ""}
        if e["status"] != 200:
            if e["location"]:
                hdrs["Location"] = e["location"]
            raise urllib.error.HTTPError(req.full_url, e["status"], "x", hdrs, io.BytesIO(body))
        return _Resp(body, headers=hdrs)

    def urls(self):
        return [r.full_url for r in self.requests]


class Clock:
    def __init__(self):
        self.t, self.slept = 1000.0, []

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s


def _client(fake, clock: Clock = None) -> usfed.UsClient:
    usfed.sinir_sifirla()
    clock = clock or Clock()
    for host in usfed.SINIRLAR:
        usfed.sinir_al(host, saat=clock.now, uyku=clock.sleep)
    return usfed.UsClient(opener=fake)


# --------------------------------------------------------------------------- #
# Federal Register
# --------------------------------------------------------------------------- #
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
        self.assertIn("get_federal_register_document", out["next_step"])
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

    def test_question_s1_finds_the_rule_and_its_removal_first(self):
        out = _client(Kayit()).search_federal_register(S1, limit=5)
        nums = [r["document_number"] for r in out["results"]]
        self.assertEqual(nums[:2], ["2026-02866", "2024-09171"])

    def test_document_with_full_text(self):
        fake = Kayit()
        out = _client(fake).get_federal_register_document("2025-24127")
        self.assertTrue(out["found"])
        self.assertEqual(out["citation"], "90 FR 61299")
        self.assertEqual(out["text_source"], "https://www.govinfo.gov/content/pkg/FR-2025-12-31/html/2025-24127.htm")
        self.assertEqual(out["text_date"], "2025-12-31")
        self.assertEqual(out["total_chars"], 16927)
        self.assertTrue(out["text"].startswith("[Federal Register Volume 90"))
        self.assertIn("[FR Doc No: 2025-24127]", out["text"])
        self.assertNotIn("<", out["text"][:500])
        self.assertNotIn("next_offset", out)
        self.assertNotIn("uyari", out)
        self.assertEqual(out["notes"][0]["kod"], "METIN")
        self.assertIn("2025-12-31", out["notes"][0]["tr"])
        for r in fake.requests:   # the Federal Register's own full text pages are never asked
            self.assertNotIn("full_text", r.full_url)
            self.assertEqual(r.headers["User-agent"], usfed.UA)

    def test_govinfo_404_keeps_the_fields_and_warns(self):
        fake = Fake(_fx("fr_document.json"), _http(404))
        out = _client(fake).get_federal_register_document("2026-23762")
        self.assertTrue(out["found"])
        self.assertEqual(out["citation"], "91 FR 75462")
        self.assertEqual(out["cfr_references"], ["29 CFR Part 2400"])
        self.assertEqual(out["comments_close_on"], "2026-12-23")
        self.assertIsNone(out["text"])
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.govinfo.gov/")
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})
        self.assertEqual(set(out["metin_notu"]), {"tr", "az", "en"})
        self.assertEqual(fake.url(1), "https://www.govinfo.gov/content/pkg/FR-2026-11-23/html/2026-23762.htm")

    def test_unknown_document_is_not_found_and_not_a_failure(self):
        fake = Fake(_http(404), _http(404), _http(404), _fx("fr_document.json"), _http(404))
        c = _client(fake)
        for _ in range(3):
            self.assertFalse(c.get_federal_register_document("2026-00000")["found"])
        self.assertTrue(c.get_federal_register_document("2026-23762")["found"])   # 404s did not stop the source

    def test_bad_input_is_refused_without_a_request(self):
        fake = Fake()
        c = _client(fake)
        for call in (lambda: c.search_federal_register(""), lambda: c.search_federal_register("x", "law"),
                     lambda: c.search_federal_register("x", "", "2026/11/01"),
                     lambda: c.get_federal_register_document("../../x"),
                     lambda: c.get_federal_register_document("2026-23762", offset="x")):
            with self.assertRaises(usfed.UsHatasi):
                call()
        self.assertEqual(fake.requests, [])
        with self.assertRaises(McpError):
            TOOLS["get_federal_register_document"].handler({"document_number": "a b"})


# --------------------------------------------------------------------------- #
# Paging
# --------------------------------------------------------------------------- #
class Paging(unittest.TestCase):
    def test_two_windows_join_without_gap_or_overlap_and_the_second_is_not_fetched_again(self):
        fake = Kayit()
        c = _client(fake)
        whole = c.get_federal_register_document("2026-02866", max_chars=100000)
        a = c.get_federal_register_document("2026-02866", max_chars=15000)
        self.assertEqual(a["next_offset"], 15000)
        self.assertIn("offset=15000", a["truncated"])
        b = c.get_federal_register_document("2026-02866", offset=a["next_offset"], max_chars=15000)
        self.assertNotIn("next_offset", b)
        self.assertEqual(a["text"] + b["text"], whole["text"])
        self.assertEqual(whole["total_chars"], 28484)   # 18 NULs of the page dropped
        self.assertEqual(len(fake.requests), 2)          # metadata and text once; the windows come from memory

    def test_window_bounds(self):
        out = usfed.sayfala({}, "x" * 50, offset=999, max_chars=5)
        self.assertEqual((out["offset"], out["text"], out["total_chars"]), (50, "", 50))
        out = usfed.sayfala({}, "abc", max_chars=10 ** 9)
        self.assertEqual(out["text"], "abc")


# --------------------------------------------------------------------------- #
# CFR
# --------------------------------------------------------------------------- #
class Ecfr(unittest.TestCase):
    def test_recorded_search(self):
        fake = Fake(_fx("ecfr_search.json"))
        out = _client(fake).search_cfr("truth in lending", 12, 3)
        top = out["results"][0]
        self.assertEqual(top["citation"], "12 CFR 1026.1")
        self.assertEqual((top["title"], top["part"], top["section"]), (12, "1026", "1026.1"))
        self.assertEqual(top["url"], "https://www.ecfr.gov/current/title-12/section-1026.1")
        self.assertNotIn("<strong>", top["heading"] + top["excerpt"] + top["part_heading"])
        self.assertEqual(set(out["ecfr_notu"]), {"tr", "az", "en"})
        params = fake.params()
        self.assertIn(("hierarchy[title]", "12"), params)
        self.assertTrue(fake.url().startswith("https://www.ecfr.gov/api/search/v1/results?"))

    def test_question_s2_one_row_per_section_current_first(self):
        out = _client(Kayit()).search_cfr(S2, limit=5)
        cites = [r["citation"] for r in out["results"]]
        self.assertEqual(len(cites), len(set(cites)))
        self.assertEqual(cites.index("12 CFR 1026.52") + 1, 2)
        row = out["results"][1]
        self.assertNotIn("historical", row)
        self.assertGreater(row["versions_in_results"], 1)

    def test_dedupe_prefers_the_current_version(self):
        rows = [{"citation": "1 CFR 1.1", "historical": True, "n": 1}, {"citation": "1 CFR 2.1", "n": 2},
                {"citation": "1 CFR 1.1", "n": 3}]
        out = usfed.tekil_bolum(rows)
        self.assertEqual([r["n"] for r in out], [3, 2])

    def test_current_section_text_from_the_ecfr(self):
        fake = Kayit()
        out = _client(fake).get_cfr_section(12, "1026.52")
        self.assertTrue(out["found"])
        self.assertEqual(out["citation"], "12 CFR 1026.52")
        self.assertEqual(out["heading"], "§ 1026.52 Limitations on fees.")
        self.assertTrue(out["text"].startswith("§ 1026.52 Limitations on fees.\n\n(a) Limitations during first"))
        self.assertIn("(b) Limitations on penalty fees.", out["text"])
        self.assertEqual(out["text_date"], "2026-12-07")
        self.assertTrue(out["current"])
        self.assertEqual(out["url"], "https://www.ecfr.gov/current/title-12/section-1026.52")
        self.assertEqual(out["text_source"], "https://www.ecfr.gov/api/versioner/v1/full/2026-12-07/title-12.xml"
                                             "?part=1026&section=1026.52")
        self.assertEqual(out["total_chars"], len(out["text"]))
        full = [r for r in fake.requests if "/full/" in r.full_url][0]
        self.assertEqual(full.headers["Accept-encoding"], "gzip")

    def test_text_on_a_past_date(self):
        out = _client(Kayit()).get_cfr_section(12, "1026.52", date="2022-01-01")
        self.assertEqual(out["text_date"], "2022-01-01")
        self.assertFalse(out["current"])
        self.assertEqual(out["url"], "https://www.ecfr.gov/on/2022-01-01/title-12/section-1026.52")
        self.assertTrue(out["text"].startswith("§ 1026.52"))
        self.assertNotEqual(out["total_chars"], 6780)          # another version of the section

    def test_a_date_after_the_ecfr_is_given_the_current_text(self):
        out = _client(Kayit()).get_cfr_section(12, "1026.52", date="2099-01-01")
        self.assertEqual(out["text_date"], "2026-12-07")
        self.assertIn("2026-12-07", out["date_note"])

    def test_unknown_section_is_not_found(self):
        titles = json.dumps({"titles": [{"number": 12, "up_to_date_as_of": "2026-12-07"}]}).encode()
        fake = Fake(titles, _http(404, {"Content-Type": "application/json"}, b'{"error":"No matching content found."}'))
        out = _client(fake).get_cfr_section(12, "1026.9999")
        self.assertIs(out["found"], False)
        self.assertEqual(len(fake.requests), 2)       # no fall back to govinfo for a section that does not exist

    def test_ecfr_down_falls_back_to_the_annual_edition_with_its_date_and_warning(self):
        konum = "https://www.govinfo.gov/content/pkg/CFR-2026-title12-vol9/xml/CFR-2026-title12-vol9-sec1026-52.xml"
        fake = Fake(_http(503), _http(302, {"Location": konum}), _fx("govinfo_cfr_2026_title12_sec1026_52.xml"))
        out = _client(fake).get_cfr_section(12, "1026.52")
        self.assertTrue(out["found"])
        self.assertFalse(out["current"])
        self.assertEqual(out["edition_date"], "2026-01-01")
        self.assertEqual(out["text_source"], konum)
        self.assertIn("HTTP 503", out["ecfr_error"])
        self.assertTrue(out["text"].startswith("§ 1026.52\n\nLimitations on fees."))
        self.assertEqual(set(out["baski_uyarisi"]), {"tr", "az", "en"})
        self.assertIn("2026-01-01", out["baski_uyarisi"]["tr"])
        self.assertIn("https://www.ecfr.gov/current/title-12/section-1026.52", out["baski_uyarisi"]["en"])
        self.assertEqual(fake.url(1), "https://www.govinfo.gov/link/cfr/12/1026?sectionnum=52&year=mostrecent"
                                      "&link-type=xml")

    def test_a_dated_request_does_not_fall_back(self):
        titles = json.dumps({"titles": [{"number": 12, "up_to_date_as_of": "2026-12-07"}]}).encode()
        fake = Fake(titles, _http(503))
        out = _client(fake).get_cfr_section(12, "1026.52", date="2022-01-01")
        self.assertIsNone(out["text"])
        self.assertTrue(out["unavailable"])
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.ecfr.gov/")
        self.assertEqual(len(fake.requests), 2)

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
        self.assertIn("us_get_cfr_section", out["text_on_a_date"])
        self.assertEqual(fake.url(), "https://www.ecfr.gov/api/versioner/v1/versions/title-12.json?section=1026.1")

    def test_only_the_api_is_asked_never_the_web_pages(self):
        fake = Kayit()
        c = _client(fake)
        c.search_cfr(S2, limit=5)
        c.get_cfr_section(12, "1026.52")
        c.cfr_history(12, "1026.52")
        for url in fake.urls():
            self.assertTrue(url.startswith("https://www.ecfr.gov/api/"), url)

    def test_bad_title_and_section(self):
        fake = Fake()
        c = _client(fake)
        for call in (lambda: c.cfr_history(51, "1"), lambda: c.cfr_history("x", "1"),
                     lambda: c.cfr_history(12, "1026.1/../x"), lambda: c.cfr_history(12),
                     lambda: c.get_cfr_section(12), lambda: c.get_cfr_section(12, "1026"),
                     lambda: c.get_cfr_section(12, "1026.52", date="2026/01/01"),
                     lambda: c.get_cfr_section(12, part="10/26")):
            with self.assertRaises(usfed.UsHatasi):
                call()
        self.assertEqual(fake.requests, [])


# --------------------------------------------------------------------------- #
# United States Code
# --------------------------------------------------------------------------- #
class UsCode(unittest.TestCase):
    def test_section_text_with_edition_and_warning(self):
        out = _client(Kayit()).get_uscode_section(42, "1983")
        self.assertTrue(out["found"])
        self.assertEqual(out["citation"], "42 U.S.C. 1983")
        self.assertEqual(out["heading"], "§1983. Civil action for deprivation of rights")
        self.assertEqual((out["edition"], out["current_through"]), ("2024", "2025-01-06"))
        self.assertIn("Every person who, under color of any statute", out["text"])
        self.assertTrue(out["url"].startswith("https://www.govinfo.gov/content/pkg/USCODE-2024-title42/"))
        self.assertEqual(set(out["baski_uyarisi"]), {"tr", "az", "en"})
        self.assertIn("2024", out["baski_uyarisi"]["tr"])

    def test_missing_section_is_not_found(self):
        out = _client(Kayit()).get_uscode_section(42, "99999")
        self.assertIs(out["found"], False)
        self.assertNotIn("text", out)

    def test_search_without_a_key_warns_and_sends_nothing(self):
        fake = Fake()
        with mock.patch.dict(os.environ, {usfed.GOVINFO_KEY_ENV: ""}):
            out = TOOLS["search_uscode"].handler({"query": S3})
        self.assertTrue(out["unavailable"])
        self.assertEqual(out["error_code"], "NO_KEY")
        self.assertEqual(out["results"], [])
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.govinfo.gov/")
        self.assertIn("us_get_uscode_section", out["note"]["tr"])
        self.assertEqual(fake.requests, [])

    def test_question_s3_with_a_key(self):
        fake = Kayit()
        with mock.patch.dict(os.environ, {usfed.GOVINFO_KEY_ENV: "deneme-anahtari"}):
            out = _client(fake).search_uscode(S3, limit=5)
        cites = [r["citation"] for r in out["results"]]
        self.assertEqual(cites[0], "42 U.S.C. 1983")
        self.assertEqual(len(cites), len(set(cites)))
        self.assertFalse([c for c in cites if "front" in c])
        self.assertEqual(out["results"][0]["text_url"], "https://www.govinfo.gov/content/pkg/USCODE-2024-title42/"
                                                        "html/USCODE-2024-title42-chap21-subchapI-sec1983.htm")
        req = fake.requests[0]
        self.assertEqual(req.full_url, "https://api.govinfo.gov/search")    # the key travels in a header only
        self.assertEqual(req.headers["X-api-key"], "deneme-anahtari")
        body = json.loads(req.data)
        self.assertEqual(body["sorts"], [{"field": "score", "sortOrder": "DESC"}])
        self.assertTrue(body["query"].startswith("collection:USCODE "))
        self.assertNotIn("deneme-anahtari", json.dumps(out))

    def test_refused_key_is_reported_and_does_not_stop_the_host(self):
        fake = Fake(_http(403, {"Content-Type": "application/json"}, b'{"error":{"code":"API_KEY_INVALID"}}'))
        with mock.patch.dict(os.environ, {usfed.GOVINFO_KEY_ENV: "yanlis"}):
            out = _client(fake).search_uscode(S3)
        self.assertEqual(out["error_code"], "NO_KEY")
        self.assertIsNone(usfed._engel(usfed.GOVINFO_API_HOST))

    def test_newest_edition_kept_and_non_sections_dropped(self):
        rows = [{"granuleId": "USCODE-2024-title42-chap21-subchapI-sec1983", "packageId": "USCODE-2024-title42"},
                {"granuleId": "USCODE-2024-title34-subtitleI-chap101-front", "packageId": "USCODE-2024-title34"},
                {"granuleId": "USCODE-2025-title42-chap21-subchapI-sec1983", "packageId": "USCODE-2025-title42"},
                {"granuleId": "USCODE-2024-title42-chap21-subchapI-sec2000e-2", "packageId": "USCODE-2024-title42"},
                {"granuleId": "../../x-sec1", "packageId": "USCODE-2024-title42"}]
        out = usfed.uscode_items(rows)
        self.assertEqual([(r["citation"], r["edition"]) for r in out],
                         [("42 U.S.C. 1983", "2025"), ("42 U.S.C. 2000e-2", "2024")])

    def test_bad_input(self):
        fake = Fake()
        c = _client(fake)
        for call in (lambda: c.get_uscode_section(55, "1"), lambda: c.get_uscode_section(42, "../1"),
                     lambda: c.get_uscode_section(42, ""), lambda: c.search_uscode("  ")):
            with self.assertRaises(usfed.UsHatasi):
                call()
        self.assertEqual(fake.requests, [])


# --------------------------------------------------------------------------- #
# Refusals, redirects, XML, compression
# --------------------------------------------------------------------------- #
class Stops(unittest.TestCase):
    def test_403_stops_the_host_without_a_second_request(self):
        fake = Fake(_http(403), _fx("fr_search.json"))
        c = _client(fake)
        out = server._call(lambda: c.search_federal_register("privacy"))
        self.assertEqual(out["error_code"], "UPSTREAM_BLOCKED")
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.federalregister.gov/")
        again = server._call(lambda: c.search_federal_register("privacy"))
        self.assertEqual(again["error_code"], "UPSTREAM_BLOCKED")
        self.assertEqual(len(fake.requests), 1)

    def test_429_stops_without_a_retry(self):
        fake = Fake(_http(429), _fx("ecfr_search.json"))
        c = _client(fake)
        for _ in range(2):
            with self.assertRaises(usfed.UsHatasi) as ctx:
                c.search_cfr("truth")
            self.assertEqual(ctx.exception.kod, "UPSTREAM_RATE_LIMIT")
        self.assertEqual(len(fake.requests), 1)

    def test_retry_after_is_obeyed(self):
        fake = Fake(_http(429, {"Retry-After": "60"}), _fx("ecfr_search.json"))
        c = _client(fake)
        with self.assertRaises(usfed.UsHatasi):
            c.search_cfr("truth")
        with self.assertRaises(usfed.UsHatasi):
            c.search_cfr("truth")
        self.assertEqual(len(fake.requests), 1)

    def test_challenge_page_stops_the_host(self):
        page = b"<html><head><title>Federal Register :: Request Access</title></head><body>x</body></html>"
        fake = Fake(_fx("fr_document.json"), (page, {"Content-Type": "text/html"}), _fx("fr_document.json"))
        c = _client(fake)
        out = c.get_federal_register_document("2026-23762")
        self.assertIsNone(out["text"])
        self.assertEqual(out["error_code"], "UPSTREAM_BLOCKED")
        self.assertTrue(out["uyari"].endswith("https://www.govinfo.gov/"))
        again = c.get_federal_register_document("2026-23763")   # metadata again, govinfo not asked
        self.assertEqual(again["error_code"], "UPSTREAM_BLOCKED")
        self.assertEqual(len(fake.requests), 3)

    def test_redirect_to_another_host_is_refused(self):
        fake = Fake(_http(302, {"Location": "https://unblock.federalregister.gov/"}), _fx("fr_search.json"))
        c = _client(fake)
        with self.assertRaises(usfed.UsHatasi) as ctx:
            c.search_federal_register("privacy")
        self.assertEqual(ctx.exception.kod, "UPSTREAM_BLOCKED")
        with self.assertRaises(usfed.UsHatasi):
            c.search_federal_register("privacy")
        self.assertEqual(len(fake.requests), 1)

    def test_redirect_within_the_allowed_hosts_goes_through_the_limit(self):
        clock = Clock()
        konum = "https://www.govinfo.gov/content/pkg/USCODE-2024-title42/html/x-sec1983.htm"
        fake = Fake(_http(302, {"Location": konum}), b"<html><body><h3>&sect;1983. X</h3><p>Every person</p></body></html>")
        out = _client(fake, clock).get_uscode_section(42, "1983")
        self.assertEqual(out["heading"], "§1983. X")
        self.assertEqual([r.full_url for r in fake.requests][1], konum)
        self.assertEqual(len(clock.slept), 1)                 # the second hop waited its turn
        self.assertGreaterEqual(clock.slept[0], 2.0)

    def test_key_does_not_follow_a_redirect_to_another_host(self):
        konum = "https://www.govinfo.gov/app/search"
        fake = Fake(_http(302, {"Location": konum}), b'{"results": []}')
        with mock.patch.dict(os.environ, {usfed.GOVINFO_KEY_ENV: "deneme-anahtari"}):
            try:
                _client(fake).search_uscode(S3)
            except usfed.UsHatasi:
                pass
        self.assertEqual(len(fake.requests), 2)
        self.assertEqual(fake.requests[0].headers.get("X-api-key"), "deneme-anahtari")
        ikinci = fake.requests[1]
        self.assertEqual(ikinci.full_url, konum)
        self.assertFalse(ikinci.has_header("X-api-key"))
        self.assertNotIn("deneme-anahtari", json.dumps(dict(ikinci.header_items())))

    def test_key_dropped_once_stays_dropped(self):
        # api host -> www host -> api host: the key left with the first hop and does not come back.
        fake = Fake(_http(302, {"Location": "https://www.govinfo.gov/x"}),
                    _http(302, {"Location": "https://api.govinfo.gov/search"}), b'{"results": []}')
        with mock.patch.dict(os.environ, {usfed.GOVINFO_KEY_ENV: "deneme-anahtari"}):
            try:
                _client(fake).search_uscode(S3)
            except usfed.UsHatasi:
                pass
        self.assertEqual([r.has_header("X-api-key") for r in fake.requests], [True, False, False])

    def test_http_redirect_is_refused(self):
        fake = Fake(_http(302, {"Location": "http://www.govinfo.gov/content/pkg/x.htm"}))
        with self.assertRaises(usfed.UsHatasi):
            _client(fake).get_uscode_section(42, "1983")

    def test_xml_with_entities_is_refused(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><DIV8><P>&a;</P></DIV8>'
        titles = json.dumps({"titles": [{"number": 12, "up_to_date_as_of": "2026-12-07"}]}).encode()
        fake = Fake(titles, bomb, _http(404))
        out = _client(fake).get_cfr_section(12, "1026.52")
        self.assertNotEqual(out.get("found"), True)
        self.assertNotIn("aaaa", json.dumps(out))
        with self.assertRaises(usfed.UsHatasi):
            usfed.xml_metin(b'<!DOCTYPE x SYSTEM "file:///etc/passwd"><x/>'.replace(b"SYSTEM", b"[<!ENTITY e SYSTEM"))

    def test_plain_doctype_is_dropped(self):
        paras, _ = usfed.xml_metin(b'<?xml version="1.0"?><!DOCTYPE CFRGRANULE><X><P>a <I>b</I> c</P></X>')
        self.assertEqual(paras, ["a b c"])

    def test_gzip_answer_is_opened_and_a_bomb_is_refused(self):
        body = gzip.compress(_fx("ecfr_search.json"))
        out = _client(Fake(body)).search_cfr("truth in lending", 12, 3)
        self.assertEqual(out["results"][0]["citation"], "12 CFR 1026.1")
        with mock.patch.object(usfed, "MAX_TEXT_BYTES", 1000):
            with self.assertRaises(usfed.UsHatasi):
                _client(Fake(body)).search_cfr("truth in lending", 12, 3)


# --------------------------------------------------------------------------- #
# Limit
# --------------------------------------------------------------------------- #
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
        fake = Fake(_http(500), _http(500), _http(500), _fx("fr_search.json"))
        c = _client(fake)
        for _ in range(3):
            with self.assertRaises(usfed.UsHatasi):
                c.search_federal_register("privacy")
        with self.assertRaises(usfed.UsHatasi) as ctx:
            c.search_federal_register("privacy")
        self.assertEqual(ctx.exception.kod, "UPSTREAM_RATE_LIMIT")
        self.assertEqual(len(fake.requests), 3)

    def test_failure_answers_with_the_warning_in_three_languages(self):
        usfed.sinir_sifirla()
        usfed._KAYIT[usfed.ECFR_HOST] = usfed.sinir.KaynakSiniri(usfed.ECFR_HOST, gunluk=0)
        server._client = usfed.UsClient(opener=Fake())
        out = TOOLS["search_cfr"].handler({"query": "truth"})
        self.assertEqual(out["error_code"], "UPSTREAM_RATE_LIMIT")
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.ecfr.gov/")
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})

    def test_values_are_not_looser_than_the_rule(self):
        self.assertEqual(set(usfed.SINIRLAR), {"www.federalregister.gov", "www.ecfr.gov", "www.govinfo.gov",
                                               "api.govinfo.gov"})
        for host, v in usfed.SINIRLAR.items():
            self.assertGreaterEqual(v["aralik_s"], 2.0, host)
            self.assertLessEqual(v["gunluk"], 1000, host)

    def test_other_hosts_are_refused(self):
        fake = Fake()
        for url in ("https://uscode.house.gov/search.xhtml", "http://www.govinfo.gov/x", "https://api.data.gov/x"):
            with self.assertRaises(usfed.UsHatasi):
                _client(fake).istek(url)
        self.assertEqual(fake.requests, [])


# --------------------------------------------------------------------------- #
# Texts
# --------------------------------------------------------------------------- #
class Texts(unittest.TestCase):
    DASH = re.compile(r"\s[-–—]\s|—|–")

    def test_control_characters_are_stripped_from_page_text(self):
        raw = b"<html><body><p>Non\x00-Compete\x00 Clause</p><pre>a\x01\tb\nc</pre></body></html>"
        metin = usfed.html_metin(raw)
        self.assertNotIn("\x00", metin)
        self.assertNotIn("\x01", metin)
        self.assertIn("Non-Compete Clause", metin)
        self.assertIn("a\tb\nc", metin)

    def test_tools_and_notes(self):
        self.assertEqual(list(TOOLS), ["search_federal_register", "get_federal_register_document", "search_cfr",
                                       "get_cfr_section", "cfr_section_history", "search_uscode",
                                       "get_uscode_section", "server_status"])
        for name, t in TOOLS.items():
            if name != "server_status":
                self.assertIn("TR: ", t.description)
                self.assertIn("AZ: ", t.description)
        texts = [server.INSTRUCTIONS] + [t.description for t in server.TOOLS]
        for notes in (usfed.ECFR_NOTU, usfed.CFR_BASKI_UYARISI, usfed.USC_BASKI_UYARISI, usfed.USC_ANAHTAR_YOK,
                      usfed.FR_METIN_YOK, usfed.FR_METIN_NOTU, usfed.ICTIHAT_NOTU, usfed.UYARI_DILLER):
            self.assertEqual(set(notes), {"tr", "az", "en"})
            texts += list(notes.values())
        for text in texts:
            self.assertIsNone(self.DASH.search(text), text[:80])
            self.assertNotIn("ArthurLegal", text)
            for word in ("robots", "izin", "permission", "A140"):
                self.assertNotIn(word, text.lower() if word.islower() else text, text[:80])

    def test_search_steers_to_the_source_words_and_a_second_phrasing(self):
        for name in ("search_federal_register", "search_cfr", "search_uscode"):
            d = TOOLS[name].description
            self.assertIn("own words", d, name)
            self.assertIn("second and a third phrasing", d, name)
            self.assertIn("ikinci ve üçüncü", d, name)
            self.assertIn("ikinci və üçüncü", d, name)
            self.assertNotIn("words from the question", d, name)
        self.assertIn("under color of law", server.INSTRUCTIONS)
        self.assertIn("non-compete", server.INSTRUCTIONS)
        self.assertIn("Read the headings of the hits", server.INSTRUCTIONS)
        self.assertIn("case law was not checked", " ".join(server.INSTRUCTIONS.split()))

    def test_every_text_carries_the_case_law_note(self):
        fake = Kayit()
        c = _client(fake)
        for out in (c.get_federal_register_document("2025-24127"), c.get_cfr_section(12, "1026.52"),
                    c.get_uscode_section(42, "1983")):
            kodlar = [n["kod"] for n in out["notes"]]
            self.assertIn("ICTIHAT", kodlar, out.get("citation"))
            self.assertEqual(out["notes"][-1], dict(usfed.ICTIHAT_NOTU, kod="ICTIHAT"))

    def test_get_tools_page_their_text(self):
        for name in ("get_federal_register_document", "get_cfr_section", "get_uscode_section"):
            props = TOOLS[name].input_schema["properties"]
            self.assertEqual(props["max_chars"]["default"], 20000, name)
            self.assertEqual(props["max_chars"]["maximum"], 100000, name)
            self.assertIn("offset", props, name)


if __name__ == "__main__":
    unittest.main()
