"""T090: Switzerland (ch_) and the United States (us_) behind every profile, with the same answer on /mcp and
/openai/mcp. No network: the backends' clients are given a fake opener that answers from their recorded fixtures.

    python -m unittest tests.test_ch_us
"""
from __future__ import annotations

import json
import os
import sys
import unittest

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
US = ["us_search_federal_register", "us_get_federal_register_document", "us_search_cfr", "us_cfr_section_history"]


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


def _plain(out):
    if isinstance(out, dict) and "content" in out and isinstance(out["content"], list):
        return json.loads(out["content"][0]["text"])
    return out


class Profiles(unittest.TestCase):
    def test_loaded(self):
        loaded = {e["prefix"]: e for e in server._loaded}
        self.assertEqual(loaded["ch"]["tools"], 2, server._failed)
        self.assertEqual(loaded["us"]["tools"], 4, server._failed)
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
            ("srv_ch", "ch-fedlex-mcp", "search_datenschutz.json", "ch_search_laws", {"query": "Datenschutz"}),
            ("srv_ch", "ch-fedlex-mcp", "get_220.json", "ch_get_law", {"sr_number": "220"}),
            ("srv_us", "us-federal-mcp", "fr_search.json", "us_search_federal_register", {"query": "privacy"}),
            ("srv_us", "us-federal-mcp", "fr_document.json", "us_get_federal_register_document",
             {"document_number": "2026-23762"}),
            ("srv_us", "us-federal-mcp", "ecfr_search.json", "us_search_cfr", {"query": "truth in lending"}),
            ("srv_us", "us-federal-mcp", "ecfr_versions.json", "us_cfr_section_history",
             {"title": 12, "section": "1026.1"}),
        ]
        for mod_name, folder, fixture, tool, args in cases:
            client_mod = sys.modules["fedlex" if mod_name == "srv_ch" else "usfed"]
            answers = []
            for profile in (MCP, OPENAI):
                client_mod.sinir_sifirla()
                for host in client_mod.SINIRLAR:
                    client_mod.sinir_al(host, uyku=lambda s: None)
                opener = _opener(_fx(folder, fixture))
                # The fake client goes into the namespace the handler reads, not into sys.modules[mod_name]:
                # if another test file in the same process builds the gateway again, sys.modules holds a newer
                # copy of the backend module than the one these tools were taken from.
                namespace = profile[tool].handler.__globals__
                self.assertEqual(namespace["__name__"], mod_name, tool)
                namespace["_client"] = type(namespace["_client"])(opener=opener)
                answers.append(_plain(profile[tool].handler(dict(args))))
                self.assertEqual(len(opener.asked), 1, tool)
            a, b = answers
            if "current_version" in a:            # the date of "today" is the only moving part
                self.assertEqual(a["current_version"], b["current_version"])
            self.assertEqual(json.dumps(a, sort_keys=True, ensure_ascii=False),
                             json.dumps(b, sort_keys=True, ensure_ascii=False), tool)


if __name__ == "__main__":
    unittest.main()
