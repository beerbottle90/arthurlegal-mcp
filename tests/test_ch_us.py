"""T090: Switzerland (ch_) and the United States (us_) behind every profile, with the same answer on /mcp and
/openai/mcp. No network: the backends' clients are given a fake opener that answers from their recorded fixtures.

    python -m unittest tests.test_ch_us
"""
from __future__ import annotations

import io
import json
import os
import sys
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DE_ELI_URL"] = "off"
os.environ.pop("FLY_APP_NAME", None)
os.environ["KAYNAK_MAKINE_SAYISI"] = "1"

import server  # noqa: E402

if not server._tools:   # one gateway per process: build() appends, a second call doubles tools and views
    server.build()
MCP = {t.name: t for t in server._tools}
DIRECTORY = {t.name: t for t in server.build_directory()[0]}
OPENAI_TOOLS, OPENAI_TEXT, _ = server.build_openai()
OPENAI = {t.name: t for t in OPENAI_TOOLS}

CH = ["ch_search_laws", "ch_get_law"]
US = ["us_search_federal_register", "us_get_federal_register_document", "us_search_cfr", "us_get_cfr_section",
      "us_cfr_section_history", "us_search_uscode", "us_get_uscode_section"]


def _fx(folder: str, name: str) -> bytes:
    with open(os.path.join(ROOT, folder, "tests", "fixtures", name), "rb") as fh:
        return fh.read()


class _Resp:
    def __init__(self, body: bytes):
        self.body, self.status = body, 200

    def read(self, n=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *e):
        return False


def _opener(body: bytes):
    asked = []

    def ac(req, timeout=None):
        asked.append(req.full_url)
        return _Resp(body)
    ac.asked = asked
    return ac


class _Kayit:
    """T100: answers recorded by us-federal-mcp/duman.py --kaydet on 2026-12-09, by request."""

    DIR = os.path.join(ROOT, "us-federal-mcp", "tests", "fixtures", "canli_2026_12_09")

    def __init__(self):
        with open(os.path.join(self.DIR, "index.json"), encoding="utf-8") as fh:
            self.index = json.load(fh)
        self.asked = []

    def __call__(self, req, timeout=None):
        self.asked.append(req.full_url)
        key = "%s %s" % (req.get_method(), req.full_url) + ((" " + req.data.decode("utf-8")) if req.data else "")
        e = self.index[key]
        with open(os.path.join(self.DIR, e["file"]), "rb") as fh:
            body = fh.read()
        if e["status"] != 200:
            hdrs = {"Location": e["location"]} if e["location"] else {}
            raise urllib.error.HTTPError(req.full_url, e["status"], "x", hdrs, io.BytesIO(body))
        resp = _Resp(body)
        resp.headers = {"Content-Type": e["content_type"] or ""}
        return resp


def _plain(out):
    if isinstance(out, dict) and "content" in out and isinstance(out["content"], list):
        return json.loads(out["content"][0]["text"])
    return out


class Profiles(unittest.TestCase):
    def test_loaded(self):
        loaded = {e["prefix"]: e for e in server._loaded}
        self.assertEqual(loaded["ch"]["tools"], 2, server._failed)
        self.assertEqual(loaded["us"]["tools"], 7, server._failed)
        self.assertFalse([f for f in server._failed if f["prefix"] in ("ch", "us")])

    def test_every_profile_has_the_same_tools_and_texts(self):
        for name in CH + US:
            for profile in (DIRECTORY, OPENAI):
                self.assertIn(name, profile)
                self.assertEqual(profile[name].description, MCP[name].description, name)
            self.assertEqual(OPENAI[name].input_schema, MCP[name].input_schema, name)
            self.assertTrue(MCP[name].annotations.get("readOnlyHint"), name)
            self.assertTrue(MCP[name].annotations.get("openWorldHint"), name)

    def test_instructions_list_the_prefixes(self):
        main = server.INSTRUCTIONS_HEADER + "\n\n" + "\n\n".join(server._instructions)
        for text in (main, server.build_directory()[1], OPENAI_TEXT):
            self.assertIn("`ch_`", text)
            self.assertIn("`us_`", text)

    def test_every_source_has_a_measured_accuracy_item(self):
        # T090: the live accuracy test (arthur-tr-hukuk-mcp/arama_kalemleri.json) holds at least one measured item
        # per source, and each names a tool the gateway really serves under its backend's prefix.
        with open(os.path.join(ROOT, "arthur-tr-hukuk-mcp", "arama_kalemleri.json"), encoding="utf-8") as fh:
            items = [k for k in json.load(fh)["kalemler"] if k.get("arka_uc") in ("ch", "us")]
        for k in items:
            self.assertIn("%s_%s" % (k["arka_uc"], k["arac"]), MCP, k["id"])
            self.assertIn("%s_%s" % (k["arka_uc"], k["arac"]), OPENAI, k["id"])
            self.assertTrue(k.get("olcum") and k.get("kaynak"), k["id"])
        tools = {"%s_%s" % (k["arka_uc"], k["arac"]) for k in items}
        for source_tool in ("ch_search_laws", "us_search_federal_register", "us_search_cfr"):
            self.assertIn(source_tool, tools)

    def test_same_answer_on_mcp_and_openai(self):
        cases = [
            ("srv_ch", "ch-fedlex-mcp", "search_datenschutz.json", "ch_search_laws", {"query": "Datenschutz"}, 1),
            ("srv_ch", "ch-fedlex-mcp", "get_220.json", "ch_get_law", {"sr_number": "220"}, 1),
            # T100: the three real questions (S1 to S3) and the full texts, from today's recorded answers.
            ("srv_us", None, None, "us_search_federal_register", {"query": "non-compete clause rule", "limit": 5}, 1),
            ("srv_us", None, None, "us_get_federal_register_document", {"document_number": "2025-24127"}, 2),
            ("srv_us", None, None, "us_search_cfr", {"query": "credit card late payment fee safe harbor",
                                                      "limit": 5}, 1),
            ("srv_us", None, None, "us_get_cfr_section", {"title": 12, "section": "1026.52"}, 2),
            ("srv_us", None, None, "us_cfr_section_history", {"title": 12, "section": "1026.52"}, 1),
            ("srv_us", None, None, "us_search_uscode", {"query": "civil action deprivation of rights under color "
                                                                  "of state law", "limit": 5}, 1),
            ("srv_us", None, None, "us_get_uscode_section", {"title": 42, "section": "1983"}, 2),
        ]
        for mod_name, folder, fixture, tool, args, requests in cases:
            client_mod = sys.modules["fedlex" if mod_name == "srv_ch" else "usfed"]
            answers = []
            for profile in (MCP, OPENAI):
                client_mod.sinir_sifirla()
                for host in client_mod.SINIRLAR:
                    client_mod.sinir_al(host, uyku=lambda s: None)
                opener = _opener(_fx(folder, fixture)) if fixture else _Kayit()
                # The fake client goes into the namespace the handler reads, not into sys.modules[mod_name]:
                # if another test file in the same process builds the gateway again, sys.modules holds a newer
                # copy of the backend module than the one these tools were taken from.
                namespace = profile[tool].handler.__globals__
                self.assertEqual(namespace["__name__"], mod_name, tool)
                namespace["_client"] = type(namespace["_client"])(opener=opener)
                with mock.patch.dict(os.environ, {"GOVINFO_API_KEY": "deneme"}):
                    answers.append(_plain(profile[tool].handler(dict(args))))
                self.assertEqual(len(opener.asked), requests, tool)
            a, b = answers
            if "current_version" in a:            # the date of "today" is the only moving part
                self.assertEqual(a["current_version"], b["current_version"])
            self.assertEqual(json.dumps(a, sort_keys=True, ensure_ascii=False),
                             json.dumps(b, sort_keys=True, ensure_ascii=False), tool)
            if tool.startswith("us_"):
                self.assertFalse(a.get("unavailable"), (tool, a.get("error")))
                # T100: an answer fits a ChatGPT tool result (default window 20,000 characters of text).
                self.assertLess(len(json.dumps(b, ensure_ascii=False)), 40000, tool)
                if tool.startswith("us_get_"):
                    self.assertTrue(b.get("text"), tool)


if __name__ == "__main__":
    unittest.main()
