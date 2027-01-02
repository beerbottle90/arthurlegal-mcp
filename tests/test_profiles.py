"""The two endpoints: /mcp (everything) and /directory/mcp (the directory listing).

    python -m unittest tests.test_profiles      # from the repository root

Run it in a scratch copy of the repository, not in the deploy clone: loading the
backends may create ``<backend>/data/`` folders, and start.sh treats an existing
``data/index.db`` as already seeded and would not copy the baked index over it.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DE_ELI_URL"] = "off"   # de-eli is a separate process; not needed here

import mcpcore  # noqa: E402
import server  # noqa: E402
import tool_titles  # noqa: E402

if not server._tools:   # one gateway per process: build() appends, a second call doubles tools and views
    server.build()
DIRECTORY_TOOLS, DIRECTORY_TEXT, DIRECTORY_VIEWS = server.build_directory()
MAIN_TEXT = server.INSTRUCTIONS_HEADER + "\n\n" + "\n\n".join(server._instructions)
OPENAI_TOOLS, OPENAI_TEXT, OPENAI_VIEWS = server.build_openai()


class Annotations(unittest.TestCase):
    def test_every_tool_has_title_and_hint(self):
        for tool in server._tools + DIRECTORY_TOOLS:
            public = tool.public()
            self.assertTrue(public.get("title"), tool.name)
            hints = public.get("annotations", {})
            self.assertEqual(hints.get("title"), public["title"], tool.name)
            self.assertTrue(hints.get("readOnlyHint") is True
                            or "destructiveHint" in hints, tool.name)
            self.assertLessEqual(len(tool.name), 64, tool.name)

    def test_titles_come_from_the_table(self):
        missing = [t.name for t in server._tools if t.name not in tool_titles.TITLES]
        self.assertEqual(missing, [], "add these to tool_titles.TITLES")

    def test_only_local_land_registry_writers_are_not_read_only(self):
        writers = [t.name for t in server._tools if not t.annotations.get("readOnlyHint")]
        self.assertTrue(set(writers) <= tool_titles.NOT_READ_ONLY, writers)
        self.assertTrue(all(t.annotations.get("readOnlyHint") is True for t in DIRECTORY_TOOLS))


class ItalyArticleSearch(unittest.TestCase):
    def test_on_all_three_ends(self):
        """T101: the Italy article index search sits next to the live tools on /mcp, /directory and /openai."""
        italy = {"it_search_articles", "it_search_acts", "it_get_article"}
        for tools in (server._tools, DIRECTORY_TOOLS, OPENAI_TOOLS):
            self.assertEqual({t.name for t in tools if t.name.startswith("it_")}, italy)


class DirectoryProfile(unittest.TestCase):
    def test_land_registry_tools_stay_on_main_only(self):
        names = {t.name for t in DIRECTORY_TOOLS}
        self.assertFalse([n for n in names if n.startswith(("tkgm_", "hesap_"))])
        self.assertIn("status", names)
        self.assertIn("tr_mevzuat_madde_getir", names)
        main = {t.name for t in server._tools}
        # al_masaya_yaz and al_masada_basla tell Claude where to write; the directory takes no instructions.
        # al_dosya builds a file handed over with al_masaya_yaz: nothing to build here (3.5.0).
        # tr_resmi_gazete_ek_sayfa answers with a page image and stays on /mcp.
        self.assertIn("tr_resmi_gazete_ek_sayfa", main)
        self.assertEqual(names, {n for n in main if not n.startswith(("tkgm_", "hesap_"))
                                 and n not in ("al_masaya_yaz", "al_masada_basla", "al_dosya",
                                               "tr_resmi_gazete_ek_sayfa")})

    def test_fee_cards_on_main_and_on_its_desk(self):
        main = {t.name: t for t in server._tools}
        for name in ("hesap_kalemleri", "hesap_vekalet_ucreti", "hesap_yargi_harci", "hesap_faiz",
                     "hesap_iscilik_alacagi", "hesap_icra_kapak", "hesap_esmm"):
            self.assertIn(name, main)
            self.assertTrue(main[name].annotations.get("readOnlyHint"), name)
        if server.al_arayuz is None:
            self.skipTest("arayuz/ missing")
        desk = next(t for t in server._tools if t.name == "al_masasi")
        self.assertIn("hesap_vekalet_ucreti", desk.handler({})["yetenekler"])
        self.assertIn("hesap_icra_kapak", desk.handler({})["yetenekler"])
        self.assertIn("hesap_esmm", desk.handler({})["yetenekler"])
        directory_desk = next(t for t in DIRECTORY_TOOLS if t.name == "al_masasi")
        self.assertFalse([n for n in directory_desk.handler({})["yetenekler"] if n.startswith("hesap_")])

    def test_directory_tools_keep_their_cards(self):
        if server.al_arayuz is None:
            self.skipTest("arayuz/ missing")
        main = {t.name: t for t in server._tools}
        directory = {t.name: t for t in DIRECTORY_TOOLS}
        # Main endpoint: every tool opens the desk. Directory: the article card, the decision list, no view.
        self.assertEqual(main["tr_mevzuat_ara"].meta["ui"]["resourceUri"], "ui://arthurlegal/masa.html")
        self.assertEqual(directory["tr_mevzuat_madde_getir"].meta["ui"]["resourceUri"],
                         "ui://arthurlegal/madde-karti.html")
        self.assertEqual(directory["tr_ictihat_ara"].meta["ui"]["resourceUri"], "ui://arthurlegal/ictihat-karti.html")
        self.assertIsNone(directory["tr_mevzuat_ara"].meta)
        self.assertEqual(directory["tr_mevzuat_ara"].annotations, main["tr_mevzuat_ara"].annotations)
        self.assertEqual(directory["tr_mevzuat_ara"].title, main["tr_mevzuat_ara"].title)

    def test_hand_over_rule_near_the_top_of_main_only(self):
        if server.al_arayuz is None:
            self.skipTest("arayuz/ missing")
        kural = getattr(server.al_arayuz, "TESLIM_KURALI_UZAK", None) or server.al_arayuz.TESLIM_KURALI
        # A host may show only the beginning of long instructions.
        self.assertLess(MAIN_TEXT.index(kural) + len(kural), 2048)
        self.assertNotIn("al_masada_basla", DIRECTORY_TEXT)

    def test_model_rule_near_the_top_of_main_only(self):
        if server.al_arayuz is None or not hasattr(server.al_arayuz, "model_kurali"):
            self.skipTest("arayuz/ missing or older")
        kural = server.al_arayuz.model_kurali()
        # The server cannot switch the model: a chat on a model that fell short in the measurements says so once.
        self.assertLess(MAIN_TEXT.index(kural) + len(kural), 2048)
        self.assertNotIn("MODEL.", DIRECTORY_TEXT)
        # Claude reports its model name to the desk on the main endpoint; the directory desk keeps its schema.
        main_desk = next(t for t in server._tools if t.name == "al_masasi")
        directory_desk = next(t for t in DIRECTORY_TOOLS if t.name == "al_masasi")
        self.assertIn("model", main_desk.input_schema["properties"])
        self.assertNotIn("model", directory_desk.input_schema["properties"])
        # The desk opens here only with uzakta_kal (otherwise the local install is tried first and its desk warns).
        low = main_desk.handler({"baglayicilar": [], "model": "Claude Haiku 5.5", "uzakta_kal": True})
        self.assertEqual(low["model"]["duzey"], "dusuk")
        self.assertIn("MODEL:", low["not"])
        self.assertNotIn("MODEL:", main_desk.handler({"baglayicilar": [], "model": "Claude Opus 5.5",
                                                      "uzakta_kal": True})["not"])

    def test_directory_status_leaves_land_registry_out(self):
        status = next(t for t in DIRECTORY_TOOLS if t.name == "status")
        text = json.dumps(status.handler({}), ensure_ascii=False)
        self.assertNotIn("tkgm", text)
        self.assertEqual(status.handler({})["tools_exposed"], len(DIRECTORY_TOOLS))

    def test_hosted_status_leaves_machine_details_out(self):
        from unittest import mock
        hosted = {"FLY_APP_NAME": "arthurlegal-mcp", "FLY_MACHINE_ID": "makine-kimligi-123",
                  "FLY_IMAGE_REF": "registry.fly.io/arthurlegal-mcp:deneme-20261103", "FLY_REGION": "ams"}
        with mock.patch.dict(os.environ, hosted):
            os.environ.pop("STATUS_DETAIL", None)
            out = server._t_status({})
            text = json.dumps(out, ensure_ascii=False)
            self.assertEqual(out["build"], {"image": "deneme-20261103", "region": "ams"})
            for hidden in ("makine-kimligi-123", "registry.fly.io", '"memory"', '"module"', '"path"',
                           '"used_today_here"', '"entries"'):
                self.assertNotIn(hidden, text)
            self.assertTrue(out["backends_loaded"])
            with mock.patch.dict(os.environ, {"STATUS_DETAIL": "1"}):
                self.assertIn("makine-kimligi-123", json.dumps(server._t_status({})))
        self.assertNotIn("build", server._t_status({}))   # local: nothing hosted to describe

    def test_directory_instructions_describe_rather_than_direct(self):
        self.assertTrue(DIRECTORY_TEXT.startswith("Arthur MCP: read-only"))
        self.assertNotIn("MADDE ATFI KURALI", DIRECTORY_TEXT)
        self.assertNotIn("tkgm", DIRECTORY_TEXT.lower())
        self.assertNotIn("hesap_", DIRECTORY_TEXT)

    def test_main_endpoint_keeps_its_rules(self):
        self.assertTrue(MAIN_TEXT.startswith("MADDE ATFI KURALI"))
        self.assertIn("MADDE ATFI KURALI", "\n".join(server._instructions))

    def test_directory_desk_shows_land_registry_as_desktop_only(self):
        if server.al_arayuz is None:
            self.skipTest("arayuz/ missing")
        main = next(t for t in server._tools if t.name == "al_masasi")
        directory = next(t for t in DIRECTORY_TOOLS if t.name == "al_masasi")
        self.assertEqual(main.handler({})["moduller"]["tapu"]["durum"], "claude")
        self.assertEqual(directory.handler({})["moduller"]["tapu"]["durum"], "masaustu")
        self.assertEqual(directory.meta, main.meta)
        self.assertFalse([n for n in directory.handler({})["yetenekler"] if n.startswith("tkgm_")])
        # The directory desk keeps the answer in the chat: no hand-over rule, no hand-over tool.
        self.assertIn("al_masaya_yaz", main.handler({})["not"])
        self.assertNotIn("al_masaya_yaz", directory.handler({})["not"])
        self.assertNotIn("al_masaya_yaz", directory.handler({})["yetenekler"])
        self.assertEqual(directory.handler({"baglayicilar": ["Gmail"]})["baglayicilar"], [{"ad": "Gmail", "durum": "bagli"}])
        # The main desk hands over to the lawyer's install when it is connected; the directory desk never sends
        # Claude to another server and keeps its plain schema.
        yerel = {"baglayicilar": [{"ad": "arthurlegal-yerel"}]}
        self.assertIn("yonlendir", main.handler(yerel))
        self.assertNotIn("yonlendir", directory.handler(yerel))
        self.assertNotIn("arthurlegal-yerel", directory.handler(yerel)["not"])
        self.assertNotIn("required", directory.input_schema)
        self.assertNotIn("uzakta_kal", directory.input_schema["properties"])
        self.assertEqual(main.input_schema["required"], ["baglayicilar"])
        # Only the main endpoint points Claude at the lawyer's local install; the directory names no other server
        # and no hand-over tool it does not have.
        self.assertIn("arthurlegal-yerel", main.description)
        self.assertNotIn("arthurlegal-yerel", directory.description)
        self.assertNotIn("al_masada_basla", directory.description)

    def test_directory_serves_the_same_views(self):
        if server.al_arayuz is None:
            self.skipTest("arayuz/ missing")
        self.assertEqual([r.uri for r in DIRECTORY_VIEWS], [r.uri for r in server._resources])
        uris = {r.uri for r in DIRECTORY_VIEWS}
        for tool in DIRECTORY_TOOLS:
            if tool.meta:
                self.assertIn(tool.meta["ui"]["resourceUri"], uris, tool.name)


class HttpRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        main = mcpcore.Dispatcher(server._tools, "arthurlegal-mcp", server.__version__, MAIN_TEXT,
                                  resources=server._resources)
        directory = mcpcore.Dispatcher(DIRECTORY_TOOLS, "arthurlegal-mcp", server.__version__,
                                       DIRECTORY_TEXT, resources=DIRECTORY_VIEWS)
        handler = mcpcore._make_handler(main, {server.DIRECTORY_PATH: directory})
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = "http://127.0.0.1:%d" % cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def rpc(self, path, method, params=None):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                           "params": params or {}}).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def post(self, path, method, params=None):
        return self.rpc(path, method, params)["result"]

    def test_each_path_serves_its_own_tools_and_instructions(self):
        main = self.post("/mcp", "tools/list")["tools"]
        directory = self.post(server.DIRECTORY_PATH, "tools/list")["tools"]
        self.assertEqual(len(main), len(server._tools))
        self.assertEqual(len(directory), len(DIRECTORY_TOOLS))
        self.assertTrue(all("annotations" in t for t in directory))
        init = self.post(server.DIRECTORY_PATH + "/", "initialize",
                         {"protocolVersion": "2025-06-18"})
        self.assertTrue(init["instructions"].startswith("Arthur MCP: read-only"))

    def test_directory_reads_the_desk_view(self):
        if not DIRECTORY_VIEWS:
            self.skipTest("arayuz/ missing")
        uri = "ui://arthurlegal/masa.html"
        out = self.post(server.DIRECTORY_PATH, "resources/read", {"uri": uri})
        self.assertEqual(out["contents"][0]["uri"], uri)
        self.assertIn("<html", out["contents"][0]["text"].lower())

    def test_directory_refuses_land_registry_calls(self):
        out = self.rpc(server.DIRECTORY_PATH, "tools/call",
                       {"name": "tkgm_baslangic", "arguments": {}})
        self.assertEqual(out.get("error", {}).get("code"), -32602, out)

    def test_unknown_path_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post("/elsewhere", "tools/list")
        self.assertEqual(caught.exception.code, 404)



HINTS = ("readOnlyHint", "destructiveHint", "openWorldHint")


class ExplicitHints(unittest.TestCase):
    """OpenAI's directory review rejects a tool whose three hints are not explicit booleans."""

    def test_every_tool_on_every_path_has_three_booleans(self):
        for tool in server._tools + DIRECTORY_TOOLS + OPENAI_TOOLS:
            hints = tool.public().get("annotations", {})
            for key in HINTS:
                self.assertIsInstance(hints.get(key), bool, (tool.name, key))

    def test_research_reaches_the_open_world_and_the_desk_does_not(self):
        hints = {t.name: t.annotations for t in server._tools}
        self.assertTrue(hints["tr_mevzuat_madde_getir"]["openWorldHint"])
        self.assertFalse(hints["status"]["openWorldHint"])
        if "al_masasi" in hints:
            self.assertFalse(hints["al_masasi"]["openWorldHint"])
            self.assertTrue(hints["al_masaya_yaz"]["readOnlyHint"])


class OpenAIProfile(unittest.TestCase):
    def test_no_tool_asks_for_a_precise_location(self):
        names = {t.name for t in OPENAI_TOOLS}
        self.assertFalse(names & server.OPENAI_EXCLUDED_TOOLS)
        for tool in OPENAI_TOOLS:
            props = (tool.input_schema or {}).get("properties") or {}
            for key in server.OPENAI_STRIPPED_INPUTS.get(tool.name, ()):
                self.assertNotIn(key, props, (tool.name, key))
                self.assertNotIn(key, (tool.input_schema or {}).get("required") or [], (tool.name, key))
            for key in ("enlem", "boylam", "noktalar", "hat"):
                self.assertNotIn(key, props, (tool.name, key))
        main = {t.name for t in server._tools}
        for name in server.OPENAI_EXCLUDED_TOOLS | set(server.OPENAI_STRIPPED_INPUTS):
            self.assertIn(name, main, "the profile names a tool /mcp does not have: " + name)

    def test_parcels_and_calculators_stay(self):
        names = {t.name for t in OPENAI_TOOLS}
        for name in ("tkgm_parsel_sorgula", "tkgm_parsel_raporu", "hesap_yargi_harci",
                     "hesap_icra_kapak", "hesap_esmm", "tr_mevzuat_madde_getir", "status"):
            self.assertIn(name, names)

    def test_stripped_input_is_ignored_when_sent(self):
        seen = []
        tool = next(t for t in OPENAI_TOOLS if t.name == "tkgm_parsel_sorgula")
        original = next(t for t in server._tools if t.name == "tkgm_parsel_sorgula").handler
        wrapped = server._openai_handler("tkgm_parsel_sorgula", lambda args: seen.append(args) or {})
        wrapped({"metin": "41.0, 29.0", "il": "İstanbul"})
        self.assertEqual(seen, [{"il": "İstanbul"}])
        self.assertIsNot(tool.handler, original)

    def test_first_512_characters_carry_the_trigger_and_the_rule(self):
        head = OPENAI_TEXT[:512]
        self.assertIn("al_masasi", head)
        self.assertIn("Arthur Masası'nı aç", head)
        self.assertIn("tr_mevzuat_madde_getir", head)
        self.assertIn("UYARI: veri çekilemedi", head)

    def test_desk_first_call_rule_on_every_profile_with_the_desk(self):
        # T007: the first call rule is one sentence; English on the OpenAI header, Turkish everywhere else.
        if server.al_arayuz is None or not hasattr(server.al_arayuz, "ILK_ARAC_KURALI"):
            self.skipTest("arayuz/ missing or older")
        a = server.al_arayuz
        self.assertIn(a.ILK_ARAC_KURALI_EN, OPENAI_TEXT)
        self.assertNotIn("<ILK_ARAC>", OPENAI_TEXT)
        self.assertNotIn("answer every later question this way", OPENAI_TEXT)
        # T007 r3: the remote end carries the remote wording (no local only tool names), not the local one.
        self.assertIn(a.ILK_ARAC_KURALI_UZAK, MAIN_TEXT)
        self.assertNotIn(a.ILK_ARAC_KURALI, MAIN_TEXT)
        start = {t.name: t for t in OPENAI_TOOLS}["al_masada_basla"]
        self.assertIn(a.ILK_ARAC_KURALI_UZAK, start.public()["description"])
        self.assertNotIn(a.ILK_ARAC_KURALI_UZAK, DIRECTORY_TEXT)

    def test_remote_texts_name_only_remote_tools(self):
        # T007 r3 (code QA r1): every al_, hafiza_ or arthurlegal_ name in what a model reads on /mcp and /openai/mcp
        # (instructions, tool descriptions and schemas, desk result notes) is a tool of that endpoint.
        if server.al_arayuz is None or not hasattr(server.al_arayuz, "ILK_ARAC_KURALI_UZAK"):
            self.skipTest("arayuz/ missing or older")
        import re
        pattern = re.compile(r"\b(?:al|hafiza|arthurlegal)_[a-z_]+")
        for profile, tools, text in (("/mcp", server._tools, MAIN_TEXT), ("/openai/mcp", OPENAI_TOOLS, OPENAI_TEXT)):
            names = {t.name for t in tools}
            by_name = {t.name: t for t in tools}
            texts = {"instructions": text}
            texts.update({t.name: json.dumps(t.public(), ensure_ascii=False) for t in tools if t.name.startswith("al_")})
            if "al_masada_basla" in by_name:
                question = {"soru": "s", "sorular": [{"soru": "Hangi proje?", "secenekler": ["A", "B"]}]}
                texts["start note"] = json.dumps(by_name["al_masada_basla"].handler({"soru": "s"}), ensure_ascii=False)
                texts["start note with questions"] = json.dumps(by_name["al_masada_basla"].handler(question),
                                                                ensure_ascii=False)
            if "al_masasi" in by_name:
                texts["desk note"] = json.dumps(by_name["al_masasi"].handler({"uzakta_kal": True, "baglayicilar": []}),
                                                ensure_ascii=False)
            for where, body in texts.items():
                for name in set(pattern.findall(body)):
                    self.assertIn(name, names, f"{profile} {where}: {name}")

    def test_host_neutral_text(self):
        self.assertNotIn("Claude", OPENAI_TEXT)
        self.assertNotIn("MODEL.", OPENAI_TEXT)
        for tool in OPENAI_TOOLS:
            self.assertNotIn("Claude", json.dumps(tool.public(), ensure_ascii=False), tool.name)

    def test_desk_tools_prefer_the_local_install(self):
        # 24.11.2026 (kullanıcı: "Şimdi ChatGPT'ye de ekle"): Claude'daki uzak uç gibi ChatGPT'de de.
        if server.al_arayuz is None:
            self.skipTest("arayuz/ missing")
        for name in ("al_masada_basla", "al_masaya_yaz"):
            tool = next(t for t in OPENAI_TOOLS if t.name == name)
            self.assertIn("arthurlegal-yerel", tool.description, name)

    def test_only_the_desk_and_the_hand_over_carry_the_view(self):
        if server.al_arayuz is None:
            self.skipTest("arayuz/ missing")
        with_view = sorted(t.name for t in OPENAI_TOOLS if (t.meta or {}).get("ui", {}).get("resourceUri"))
        self.assertEqual(with_view, ["al_masasi", "al_masaya_yaz"])
        names = {t.name for t in OPENAI_TOOLS}
        self.assertIn("al_masada_basla", names)
        desk = next(t for t in OPENAI_TOOLS if t.name == "al_masasi")
        self.assertNotIn("model", desk.input_schema["properties"])
        self.assertNotIn("uzakta_kal", desk.input_schema["properties"])
        state = desk.handler({})
        self.assertEqual(state["ev"], "chatgpt")
        # Files on the desk (3.5.0): the helper is for the desk only, as on /mcp, and builds without storing.
        if "al_dosya" in {t.name for t in server._tools}:
            dosya = next(t for t in OPENAI_TOOLS if t.name == "al_dosya")
            self.assertEqual(dosya.meta, {"ui": {"visibility": ["app"]}})
            self.assertEqual(dosya.input_schema["properties"]["islem"]["enum"], ["uret"])
            self.assertIn("al_dosya", state["yetenekler"])
        self.assertNotIn("yonlendir", state)
        for view in OPENAI_VIEWS:
            self.assertEqual(view.meta["ui"]["domain"], server.OPENAI_DOMAIN)
        self.assertNotIn("domain", server._resources[0].meta["ui"], "/mcp views keep no domain")


class OpenAIRoute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        main = mcpcore.Dispatcher(server._tools, "arthurlegal-mcp", server.__version__, MAIN_TEXT,
                                  resources=server._resources)
        openai = mcpcore.Dispatcher(OPENAI_TOOLS, "arthurlegal-mcp", server.__version__, OPENAI_TEXT,
                                    resources=OPENAI_VIEWS)
        handler = mcpcore._make_handler(main, {server.OPENAI_PATH: openai})
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = "http://127.0.0.1:%d" % cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def post(self, path, method, params=None):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_openai_path_serves_its_profile(self):
        tools = self.post(server.OPENAI_PATH, "tools/list")["result"]["tools"]
        self.assertEqual(len(tools), len(OPENAI_TOOLS))
        init = self.post(server.OPENAI_PATH, "initialize", {"protocolVersion": "2025-06-18"})["result"]
        self.assertTrue(init["instructions"].startswith("Arthur: legal research"))
        out = self.post(server.OPENAI_PATH, "tools/call", {"name": "tkgm_konumdan_parsel", "arguments": {}})
        self.assertEqual(out.get("error", {}).get("code"), -32602, out)



class OpenAIKurumlar(unittest.TestCase):
    """T055: ChatGPT ucu (/openai/mcp) dalga 1 kurumlarını /mcp ile aynı listeler ve talimatında adlandırır."""

    def test_openai_kurum_listesi_yeni_kurumlari_tasir(self):
        arac = {t.name: t for t in OPENAI_TOOLS}
        self.assertIn("tr_kurum_karari_ara", arac)
        self.assertIn("tr_kurum_karari_getir", arac)
        out = arac["tr_kurum_listesi"].handler({})
        if isinstance(out, dict) and "content" in out:
            out = json.loads(out["content"][0]["text"])
        tur = {k["key"]: k["tur"] for k in out["kurumlar"]}
        for anahtar in ("tihek", "tbb_disiplin", "rtuk", "sayistay"):
            self.assertEqual(tur.get(anahtar), "canlı", anahtar)
        self.assertEqual(tur.get("reklam_kurulu"), "yerel indeks")
        for ad in ("TİHEK", "RTÜK", "Sayıştay", "Reklam Kurulu", "TBB"):
            self.assertIn(ad, OPENAI_TEXT, ad)

    def test_openai_dalga3_ayni_kurumlar(self):
        """T070: dalga 3 kurumları (BEDK, TİTCK, ÇSGB) /openai/mcp'de /mcp ile aynı türde; EPDK sicili T099 ile
        kalktı; A171: KGK kalktı, TİTCK yalnız üç listesiyle (canlı sicil)."""
        beklenen = {"bedk": "yerel indeks", "titck": "canlı sicil", "csgb_tsg": "canlı + yerel indeks"}
        for araclar in (OPENAI_TOOLS, server._tools):
            arac = {t.name: t for t in araclar}
            out = arac["tr_kurum_listesi"].handler({})
            if isinstance(out, dict) and "content" in out:
                out = json.loads(out["content"][0]["text"])
            tur = {k["key"]: k["tur"] for k in out["kurumlar"]}
            for anahtar, t in beklenen.items():
                self.assertEqual(tur.get(anahtar), t, anahtar)
            enum = arac["tr_kurum_karari_ara"].input_schema["properties"]["kurum"].get("enum") or []
            for anahtar in beklenen:
                self.assertIn(anahtar, enum)
            self.assertNotIn("epdk_sicil", enum)
            self.assertNotIn("epdk_sicil", tur)
            self.assertNotIn("kgk", enum)
            self.assertNotIn("kgk", tur)
        for ad in ("Bilgi Edinme Değerlendirme Kurulu", "TİTCK", "ÇSGB"):
            self.assertIn(ad, OPENAI_TEXT, ad)

    def test_openai_dalga2_ayni_kurumlar(self):
        """T062: dalga 2 kurumları (YSK, Etik Kurulu, HSK, AİHM çevirileri, TBMM) /openai/mcp'de de aynı; İBK dizini T099
        ile kalktı, İBK kararları Resmî Gazete taramasından."""
        arac = {t.name: t for t in OPENAI_TOOLS}
        out = arac["tr_kurum_listesi"].handler({})
        if isinstance(out, dict) and "content" in out:
            out = json.loads(out["content"][0]["text"])
        tur = {k["key"]: k["tur"] for k in out["kurumlar"]}
        for anahtar in ("ysk", "etik_kurulu", "hsk", "aihm_ceviri"):
            self.assertEqual(tur.get(anahtar), "canlı + yerel indeks", anahtar)
        self.assertEqual(tur.get("tbmm"), "canlı")
        self.assertNotIn("ibk", tur)
        self.assertEqual(len(tur), 26)   # T099 (A137): 40 eksi EPDK sicili, İBK, KİK ve 10 yalnız bağlantı spor kurumu; A171: KGK
        self.assertIn("kanun_no", arac["tr_mevzuat_gerekce"].input_schema["properties"])
        for ad in ("YSK", "Etik Kurulu", "HSK", "AİHM", "TBMM", 'resmi_gazete_tara(tur="ibk")'):
            self.assertIn(ad, OPENAI_TEXT, ad)

    def test_openai_spor_kaynaklari_ayni(self):
        """T071: spor kaynakları /openai/mcp'de /mcp ile aynı tür ve nitelikle. T099: yalnız bağlantı kurumları kalktı;
        eski masanın gönderdiği anahtar orada da veri değil üç dilde "Arthur bu kaynağı okumuyor" cevabı alır."""
        arac = {t.name: t for t in OPENAI_TOOLS}

        def cagir(ad, args):
            out = arac[ad].handler(args)
            if isinstance(out, dict) and "content" in out:
                out = json.loads(out["content"][0]["text"])
            return out

        liste = {k["key"]: k for k in cagir("tr_kurum_listesi", {})["kurumlar"]}
        for anahtar in ("tff_tahkim", "tff_pfdk", "tff_afdk", "cas", "fiba_bat"):
            self.assertEqual(liste[anahtar]["tur"], "canlı", anahtar)
            self.assertIn("devlet kaynağı değil", liste[anahtar]["nitelik"], anahtar)
        for anahtar in ("fifa", "uefa", "isvicre_federal", "tff_uck", "tff_etik", "tff_kulup_lisans", "tff_doping",
                        "gsb_tahkim", "wada", "tdmk"):
            self.assertNotIn(anahtar, liste)
            out = cagir("tr_kurum_karari_ara", {"kurum": anahtar})
            self.assertNotIn("results", out)
            self.assertEqual(out["error_code"], "SOURCE_REMOVED", anahtar)
            self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"}, anahtar)
            self.assertTrue(out["source_url"].startswith("https://"), anahtar)
        for ad in ("tff_tahkim", "cas", "fiba_bat", "5894"):
            self.assertIn(ad, OPENAI_TEXT, ad)

    def test_openai_kik_yalniz_baglanti_ayni(self):
        """T093, T099: KİK kalktı; /openai/mcp ve /mcp aynı cevabı verir: sonuç listesi yok, üç dilde uyarı, RG yolu."""
        arac = {t.name: t for t in OPENAI_TOOLS}

        def cagir(ad, args):
            out = arac[ad].handler(args)
            if isinstance(out, dict) and "content" in out:
                out = json.loads(out["content"][0]["text"])
            return out

        liste = {k["key"]: k for k in cagir("tr_kurum_listesi", {})["kurumlar"]}
        self.assertNotIn("kik", liste)
        ana = {t.name: t for t in server._tools}
        for ad in ("tr_kurum_karari_ara", "tr_kurum_karari_getir"):
            args = {"kurum": "kik", "query": "itirazen şikâyet", "id": "x"}
            out = cagir(ad, args)
            self.assertNotIn("results", out, ad)
            self.assertEqual(out["error_code"], "SOURCE_REMOVED", ad)
            self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"}, ad)
            self.assertTrue(out["uyari_diller"]["en"].startswith("Arthur does not read this source"), ad)
            self.assertIn("Kamu İhale Kurulu", out["canli_yol"], ad)
            ana_out = ana[ad].handler(dict(args))
            if isinstance(ana_out, dict) and "content" in ana_out:
                ana_out = json.loads(ana_out["content"][0]["text"])
            self.assertEqual(ana_out, out, ad)
        self.assertIn("Kamu İhale Kurulu", OPENAI_TEXT)
        self.assertNotIn("KİK, TÜRKPATENT", OPENAI_TEXT)



class T099Kaldirma(unittest.TestCase):
    """T099 (A137): metin vermeyen araçlar üç uçta da yok; kalan önekler yerinde; Judilibre anahtar varken döner."""

    KALDIRILAN = ("pl_search_by_title", "pl_search_indexed", "pl_get_act", "pl_get_act_text", "pl_list_year",
                  "il_search_laws", "il_get_law",
                  "cz_get_act", "cz_court_decisions_by_date", "cz_get_court_decision",   # cz_: T103
                  # T105 (A150): metin geliyor, arama soruyu bulmuyor.
                  "us_search_cfr", "us_get_cfr_section", "us_cfr_section_history",
                  "de_gesetz_ara", "de_norm_getir", "de_rii_case_search", "de_rii_get_case_text",
                  "az_search_acts", "az_get_act_fulltext", "fi_search_acts",                 # at_: T115 ile döndü
                  "es_search_legislation", "uk_get_legislation", "uk_get_section", "uk_get_effects", "eu_search_eu_law", "jp_search_laws",
                  # T105 (A151): soruyla arama yok.
                  "nl_browse_caselaw", "nl_list_vocabulary", "kz_get_document",   # nl_: T115 ile döndü (canlı arama)
                  # A171 (11.12.2026): Arthur'un kaynak iddiasında yok.
                  "ie_search_acts", "ie_get_section", "ie_get_act", "ie_list_year",
                  "de_search", "de_get_act", "de_get_text", "de_list_publishers", "de_recent_changes", "de_coverage",
                  "gleif_search_entities", "gleif_autocomplete", "gleif_get_entity", "gleif_get_group_structure",
                  "scholar_search_legal_scholarship", "scholar_compare_jurisdictions",
                  "scholar_get_scholarship_article", "scholar_get_scholarship_fulltext", "scholar_resolve_doi",
                  "scholar_list_sources", "contracts_search_contracts", "contracts_count_contracts",
                  "contracts_get_contract_metadata", "contracts_get_contract_text",
                  "contracts_get_contract_annotations", "contracts_list_countries", "contracts_list_resources",
                  "contracts_list_years", "contracts_list_annotation_categories")
    KALDIRILAN_ONEK = ("pl_", "il_", "cz_", "fi_", "es_", "eu_", "jp_", "az_", "kz_",
                       "ie_", "gleif_", "scholar_", "contracts_")

    def test_kaldirilan_araclar_hicbir_ucta_yok(self):
        for ad, araclar in (("/mcp", server._tools), ("/directory/mcp", DIRECTORY_TOOLS), ("/openai/mcp", OPENAI_TOOLS)):
            adlar = {t.name for t in araclar}
            with self.subTest(uc=ad):
                self.assertFalse(adlar & set(self.KALDIRILAN))
                self.assertFalse([n for n in adlar if n.startswith(self.KALDIRILAN_ONEK)])
                # Kalan araçlar yalnız arka ucu yüklendiyse sayılır (CI'da nl dizini yoksa nl yüklenmez).
                for kalan in ("fr_search_codes",
                              "fr_get_article", "fr_search_constit", "fr_get_constit_decision", "us_get_uscode_section"):
                    onek = kalan.split("_")[0] + "_"
                    if any(t.name.startswith(onek) for t in server._tools):
                        self.assertIn(kalan, adlar)

    def test_judilibre_anahtar_yokken_listede_yok(self):
        fr = sys.modules.get("srv_fr")
        if fr is None or fr._api.configured:
            self.skipTest("PISTE anahtarı tanımlı ya da fr yüklenmedi")
        adlar = {t.name for t in server._tools}
        self.assertNotIn("fr_search_case_law", adlar)
        self.assertNotIn("fr_get_case_decision", adlar)
        for metin in (MAIN_TEXT, OPENAI_TEXT, DIRECTORY_TEXT):
            self.assertNotIn("search_case_law", metin)
            self.assertIn("https://www.courdecassation.fr/recherche-judilibre", metin)

    def test_judilibre_kosulu_anahtarla_acilir(self):
        class Api:
            configured = True

        class Modul:
            _api = Api()
        self.assertTrue(server._listed("fr_search_case_law", Modul()))
        self.assertTrue(server._listed("fr_get_case_decision", Modul()))
        Api.configured = False
        self.assertFalse(server._listed("fr_search_case_law", Modul()))
        # T115: nl_search_caselaw is back (live rechtspraak.nl search); the removed list still wins over a key.
        self.assertTrue(server._listed("nl_search_caselaw", Modul()))
        self.assertFalse(server._listed("us_search_cfr", Modul()))
        self.assertTrue(server._listed("nl_get_decision", Modul()))

    def test_talimatlarda_kaldirilan_yok(self):
        for metin in (MAIN_TEXT, OPENAI_TEXT, DIRECTORY_TEXT):
            for kelime in self.KALDIRILAN + ("`pl_`", "`il_`", "`cz_`", "`kz_`",   # `nl_` T115 ile döndü
                                              "Czechia", "Çekya", "epdk_sicil", "isvicre_federal", "tff_uck",
                                             "gsb_tahkim", "kurum=\"ibk\"", "nineteen", "19 yargı",
                                             # A171
                                             "`ie_`", "`gleif_`", "`scholar_`", "`contracts_`", "sixteen", "16 yargı",
                                             "kurum=\"kgk\"", "titck: genelge"):
                self.assertNotIn(kelime, metin)

    def test_a171_almanya_icin_resmi_kaynak_ve_kalan_araclar(self):
        """A171: Alman kanun maddesi için araç yok; talimat gesetze-im-internet.de, bağlanmazsa dejure.org gösterir.
        Almanya içtihadı araçları kalır (de-eli canlıdaysa); Bundestag DIP araçları 15.12.2026'da kapandı."""
        for metin in (MAIN_TEXT, OPENAI_TEXT, DIRECTORY_TEXT):
            self.assertIn("https://www.gesetze-im-internet.de/", metin)
            self.assertIn("https://dejure.org/", metin)
        self.assertTrue({"de_search", "de_get_act", "de_get_text", "de_list_publishers", "de_recent_changes",
                         "de_coverage", "de_dip_search", "de_dip_get_document"} <= server.REMOVED_TOOLS)
        for kalan in ("de_case_search", "de_get_decision", "de_get_decision_text", "de_oldp_case_search",
                      "de_oldp_get_case"):
            self.assertNotIn(kalan, server.REMOVED_TOOLS)
        for onek in ("ie", "gleif", "scholar", "contracts"):
            self.assertIn(onek, server.REMOVED_BACKENDS)
            self.assertNotIn(onek, [p for p, _, _, _ in server.STDLIB_BACKENDS + server.LEGACY_BACKENDS])


if __name__ == "__main__":
    unittest.main()
