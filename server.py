#!/usr/bin/env python3
"""arthurlegal-mcp — every Arthur jurisdiction server behind one endpoint.

    python server.py                                 # stdio
    python server.py --transport http --port 8900    # http://127.0.0.1:8900/mcp

One connector instead of ten. The point is not tidiness: quick-tunnel URLs change
on every restart, so ten connectors meant ten addresses to re-enter by hand each
time. One endpoint means one.

How it is put together, and why
-------------------------------
The standard-library servers are **loaded in-process**, not proxied. Their
tool handlers are called directly, so aggregation costs nothing measurable — and
the whole thing ships as a single container with no network between the parts.
de-eli runs on FastMCP and is async, so it is proxied over HTTP when reachable
(measured at ~15 ms against a ~1,400 ms search: about 1%).

**Every tool is prefixed with its jurisdiction.** This is not cosmetic. Across
the underlying servers `get_act` means six different things, `search_legislation`
four, `search_acts` three. Merging them unprefixed would route a Spanish query
to a Finnish server and answer confidently with the wrong country's law — the
one failure mode this whole package exists to prevent.

**The per-server `server_status` tools collapse into one.** A tool per backend that
each answers "am I healthy" is that many ways to ask the same question; `status`
answers it once for everything, and reports which backends failed to load rather
than quietly serving fewer tools.

Each backend keeps its own SQLite index — `INDEX_PATH` is set per backend during
load — so consolidating changes nothing about what each jurisdiction knows.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcpcore import Dispatcher, McpError, Resource, Tool, run  # noqa: E402
import mcpcore  # noqa: E402

# Session ids (2026-12-17): Bedesten's per IP window is shared among sessions (arthur-tr-hukuk-mcp
# sources/bedesten_ictihat.py, OTURUM_ISTEK), so every client gets a random id on initialize. The id is a label
# kept in memory only for that 10 minute window: never logged, never counted per id (PRIVACY.md). A client that
# sends none is treated as a lone caller.
mcpcore.SESSION_IDS = True

# The desk tools' schemas come from arayuz/ (a copy of arthurlegal-app4all), which sets no maxLength on its free-text
# fields. mcpcore bounds every unbounded string at 4,000 characters; these carry a whole answer, file or question and
# get room for it. The request body cap (4 MB) still applies on top.
mcpcore.GENIS_ALANLAR.update({
    ("al_masaya_yaz", "cevap"): 500_000,
    ("al_masaya_yaz", "soru"): 20_000,
    ("al_masaya_yaz", "adimlar[].metin"): 20_000,
    ("al_masaya_yaz", "dosyalar[].icerik"): 1_000_000,
    ("al_masada_basla", "soru"): 20_000,
    ("al_dosya", "icerik"): 1_000_000,
})
from tool_titles import annotate  # noqa: E402

__version__ = "1.16.2"

# The Claude connector directory listing points here, not at /mcp. Same server,
# narrower profile: the land-registry and fee calculator tools and the Official Gazette
# annex page reader stay on /mcp only, and the instructions describe the tools instead of
# directing Claude. Every other tool is the same object on both paths.
DIRECTORY_PATH = "/directory/mcp"
DIRECTORY_EXCLUDED_PREFIXES: Tuple[str, ...] = ("tkgm", "hesap")
# Single tools kept off the directory. tr_resmi_gazete_ek_sayfa answers with a page image.
DIRECTORY_EXCLUDED_TOOLS = frozenset(("tr_resmi_gazete_ek_sayfa",))
# Result keys that name a tool the directory does not list; its copy of the tool drops them.
DIRECTORY_DROPPED_KEYS: Dict[str, Tuple[str, ...]] = {"tr_resmi_gazete_getir": ("ek_okuma",)}

# The OpenAI (ChatGPT) plugin directory listing points here. Same server and tools as /mcp,
# except what OpenAI's submission rules do not allow: no tool input may ask for a precise
# location (coordinates, a street address, a geometry file), so the land-registry tools that
# take one stay on /mcp and parcels are found by province, district, neighbourhood, block and
# parcel number. Views follow ChatGPT, which opens every view-bearing call as a new card:
# only the desk and the answer hand-over carry the desk view, every other tool answers in text.
OPENAI_PATH = "/openai/mcp"
OPENAI_DOMAIN = "https://arthurlegal-mcp.fly.dev"   # the views' own origin (MCP Apps ui.domain)
OPENAI_EXCLUDED_TOOLS = frozenset((
    "tkgm_konumdan_parsel", "tkgm_yer_bul", "tkgm_koordinat_donustur", "tkgm_koridor_kesisim", "tkgm_parsel_oku",
    "tr_resmi_gazete_ek_sayfa",
))
# Inputs dropped from tools that otherwise stay: free text that may carry a coordinate or an
# address. The schema loses them and the handler ignores them if a client sends them anyway.
OPENAI_STRIPPED_INPUTS: Dict[str, Tuple[str, ...]] = {
    "tkgm_parsel_sorgula": ("metin",), "tkgm_parsel_raporu": ("metin",), "tkgm_baglanti": ("enlem", "boylam"),
}

HERE = os.path.dirname(os.path.abspath(__file__))
# Deployed bundle: every backend sits next to this file.
ROOT = HERE
AL = HERE

# prefix, directory, module name, human label. The prefix is the jurisdiction the
# tool answers for, so a reader of a tool name always knows which law they are in.
STDLIB_BACKENDS = [
    # Türkiye loads FIRST on purpose: every backend does `import retrieval` by bare
    # name and Python caches the first copy. arthur-tr-hukuk-mcp's retrieval.py is the
    # canonical copy (with dotless-ı query expansion); the other backends here carry it
    # byte for byte (tests/test_retrieval.py), so edit it there first and copy it over.
    ("tr", os.path.join(AL, "arthur-tr-hukuk-mcp"), "srv_tr",
     "🇹🇷 Türkiye: içtihat + mevzuat + kurum ve kurul kararları + Resmî Gazete"),
    # T105 (A151, 10.12.2026): nl-rechtspraak-mcp left this table (no search with the question); back with T115, below.
    # A171 (11.12.2026): ie-statutebook-mcp is out of this table: only Acts from 2015 on, as first enacted, with no
    # amendment applied. Folder stays; see REMOVED_BACKENDS.
    # French law (fr-piste-mcp): codes and Conseil constitutionnel from the DILA open data index built at
    # boot from fr-piste-mcp/ek (T092, A115), or live from Légifrance when the PISTE credentials (Fly
    # secrets) exist; judicial courts live from Judilibre with the same credentials, else the UYARI line.
    ("fr", os.path.join(ROOT, "fr-piste-mcp"), "srv_fr",
     "🇫🇷 Fransa: kanunnameler ve Anayasa Konseyi (DILA açık veri dizini ya da Légifrance)"),
    # A171: gleif-mcp (LEI) is out of this table: not in Arthur's source claim. Folder stays; tr_sirket_ara keeps its
    # own GLEIF lookup.
    # Not a jurisdiction and not a corpus. It fetches single parcels from TKGM Parsel
    # Sorgu through one rate-limited gate (tkgm_canli: one request in flight per machine,
    # at most 30 a minute for all users and machines together, backs off on 429/503,
    # stops on 403; see tkgm-mcp/docs/MANIFESTO.md). Under the HTTP transport it refuses
    # file paths.
    ("tkgm", os.path.join(ROOT, "tkgm-mcp"), "srv_tkgm",
     "🇹🇷 Tapu-kadastro — canlı parsel (TKGM Parsel Sorgu, dakikada en çok 30 istek), rapor, kroki"),
    # Fee calculator cards: no files. The code does the arithmetic; amounts and rates come from hesap-mcp/veri, each
    # row quoting the official text it was taken from (interest rates: the central bank communiques in the Official
    # Gazette; severance ceiling: the labour ministry table, which the Gazette does not publish). Its only network access is the freshness check
    # (hesap-mcp/tazelik.py): about once a day it reads the Official Gazette's daily index pages; a new
    # tariff publication, or an index it could not read, is reported on the result instead of a firm total.
    ("hesap", os.path.join(ROOT, "hesap-mcp"), "srv_hesap",
     "🇹🇷 Hesap kartları: avukatlık asgari ücreti, yargı harcı, gider avansı, faiz, kıdem, ihbar, icra kapak ve e-SMM (hesabı kod yapar)"),
    # T105 (A150, 10.12.2026): at-ris-mcp (back with T115, below), fi-finlex-mcp, es-boe-mcp, uk-legislation-mcp (back with T112, below), eu-cellar-mcp, jp-egov-mcp,
    # de-gii-mcp and eqanun-api (az) are out of these tables: the text came back, but in the 10.12 live probe their
    # search did not bring the lawyer's question to the relevant act (title-only search, a narrow index, repealed
    # or amending acts first). Folders stay; see REMOVED_BACKENDS.
    # T099 (A137): ch-fedlex-mcp, pl-sejm-mcp and il-knesset-mcp are out of this table: they gave no text (09.12.2026
    # live probe). Their folders stay (shared client copies and test samples); see REMOVED_BACKENDS.
    ("us", os.path.join(ROOT, "us-federal-mcp"), "srv_us", "🇺🇸 ABD: Federal Register ve United States Code (tam metin)"),
    # T088: official sources read live, no index and no key. Every request goes through
    # canli_kaynak.py (a byte copy in each directory, tests/test_canli_kaynak_kopyalari.py),
    # which passes it to arthur-tr-hukuk-mcp/sinir.py (2 s between requests, one in flight,
    # daily cap, Retry-After, stop after 3 errors). Undocumented endpoints are pinned from
    # observed responses; see arthur-tr-hukuk-mcp/docs/SOURCES.md.
    ("it", os.path.join(ROOT, "it-normattiva-mcp"), "srv_it", "🇮🇹 İtalya: kanunname maddeleri (dizin) ve mevzuat (canlı, Normattiva)"),
    ("echr", os.path.join(ROOT, "echr-hudoc-mcp"), "srv_echr", "⚖️ AİHM: kararlar (canlı, HUDOC)"),
    # T115 (13.12.2026): Switzerland back. Statutes: the official article text from Fedlex, the consolidated
    # version in force today (announced future versions are listed, not used); article search over the text.
    # Case law: OpenCaseLaw (CC0 open data; www.bger.ch walls automated requests), each decision with the
    # court's own link and a three-language source note. Both live, through sinir.py.
    ("ch", os.path.join(ROOT, "ch-fedlex-mcp"), "srv_ch",
     "🇨🇭 İsviçre: federal mevzuat (Fedlex, resmî metin, bugün yürürlükteki sürüm) ve içtihat (OpenCaseLaw)"),
    # T115 (13.12.2026), 2nd round: Austria back. RIS (Federal Chancellery, CC BY 4.0) for both: provisions in the
    # version in force today (Fassung date always sent), a search that finds nothing retried once per word left out
    # (RIS ANDs every word), the official text of one provision (at_get_provision); judgments instead of
    # Rechtssätze by default, a judgment's full text by docket (at_get_decision). Live, through sinir.py.
    ("at", os.path.join(ROOT, "at-ris-mcp"), "srv_at",
     "🇦🇹 Avusturya: federal mevzuat (RIS, resmî metin, bugün yürürlükteki sürüm) ve içtihat (OGH, VwGH, VfGH; RIS)"),
    # T115 (13.12.2026), 2nd round: the Netherlands back, every tool live and searching with the question. Statutes:
    # wetten.overheid.nl text search over the law valid today (exact phrase first, then all words, then one word
    # left out), the article's official text from the Basiswettenbestand XML (nl_get_provision). Case law: the courts'
    # own full-text search on uitspraken.rechtspraak.nl (relevance, court and date filters), the text by ECLI.
    # No local index any more. Live, through sinir.py.
    ("nl", os.path.join(ROOT, "nl-rechtspraak-mcp"), "srv_nl",
     "🇳🇱 Hollanda: mevzuat (wetten.overheid.nl, resmî metin, bugün yürürlükteki sürüm) ve içtihat (rechtspraak.nl)"),
    # T112 (24.12.2026): the United Kingdom back, live, no index. Statutes: legislation.gov.uk full text feed to find
    # the Acts, then each Act's own contents page marks the sections with the words (uk_search_legislation), the
    # official text of one provision with the amendments not yet applied to it (uk_get_provision). Case law: UK Supreme
    # Court (supremecourt.uk) and tribunals (GOV.UK), full text (uk_get_decision). The Court of Appeal and the High Court
    # are not read; the search result says so and gives the official search link. Through sinir.py.
    ("uk", os.path.join(ROOT, "uk-legislation-mcp"), "srv_uk",
     "🇬🇧 Birleşik Krallık: mevzuat (legislation.gov.uk, resmî metin) ve içtihat (Supreme Court, EAT, Upper Tribunal)"),
    # T122 (02.01.2027): Turkic States umbrella backend (turkic_) with per-country sub-modules (first active:
    # Kyrgyzstan, country='kg'). Five fixed tools route by country code so adding future Turkic states (az, kz, uz,
    # tm) keeps context size flat. Live official sources through sinir.py: cbd.minjust.gov.kg, nbkr.kg, erkin-too.kg,
    # constsot.kg, courteurasian.org; general Kyrgyz courts (portal.sot.kg, act.sot.kg) are not covered and noted.
    ("turkic", os.path.join(ROOT, "turkic-states-mcp"), "srv_turkic",
     "🇰🇬 Türk Devletleri (Kırgızistan): mevzuat (CBD, NBKR, Erkin-Too) ve içtihat (Anayasa Mahkemesi, EAEU Mahkemesi)"),
    # T103 (10.12.2026): cz-esbirka-mcp is out of this table: e-Sbírka stopped serving the text of the current Civil
    # Code version and the court tool has no text search. Folder stays, see REMOVED_BACKENDS.
    # T105 (A151): kz-adilet-mcp is out of this table: no search, an act only by its registration number.
]

# T099 (A137, 09.12.2026): tools that gave no text in the live probe are kept out of the gateway. The code stays in
# its backend (tests, shared client copies); a tool comes back when it searches the official source, brings the
# full text and passes a measured item in the live accuracy test (docs/SOURCES.md, "Kaldırılanlar 2026-12").
REMOVED_BACKENDS = ("pl", "il", "cz", "fi", "es", "eu", "jp", "az", "kz", "ie", "gleif", "scholar", "contracts")  # whole backends, out of the tables
# de-gii-mcp (de_gesetz_ara, de_norm_getir) is out too (T105); its prefix stays, the de-eli tools carry it.
# A171 (11.12.2026): ie, gleif, scholar and contracts are not in Arthur's source claim; folders stay.
REMOVED_TOOLS = frozenset({
    # nl_search_legislation and nl_search_caselaw were here (links only; a three-week summary index). T115 reuses the
    # names for the live text searches.
    # T105 (A150): the text comes back, but the search does not find the question's act.
    "us_search_cfr",           # first hit a section that ended in 2018
    "us_get_cfr_section",
    "us_cfr_section_history",
    "de_rii_case_search",      # no keyword search (court and docket filters only); de_case_search covers the courts
    "de_rii_get_case_text",
    # A171 (11.12.2026): German statute tools are not in Arthur's source claim (NeuRIS lacks the core codes). The
    # instructions send a German statutory provision to gesetze-im-internet.de, else dejure.org. Case law stays.
    "de_search",
    "de_get_act",
    "de_get_text",
    "de_list_publishers",
    "de_recent_changes",
    "de_coverage",
    # 15.12.2026 (office decision): the Bundestag documents (DIP) are legislative history, not statute or case law text, and
    # are not in Arthur's source claim; closed.
    "de_dip_search",
    "de_dip_get_document",
})
# Listed only when the backend says it can serve them: Judilibre needs the PISTE credentials (Fly secrets).
# The condition sits here, not in fr-piste-mcp, whose tests call the tools without credentials.
CONDITIONAL_TOOLS: Dict[str, Callable[[Any], bool]] = {
    "fr_search_case_law": lambda module: bool(getattr(getattr(module, "_api", None), "configured", False)),
    "fr_get_case_decision": lambda module: bool(getattr(getattr(module, "_api", None), "configured", False)),
}


def _listed(name: str, module: Any) -> bool:
    if name in REMOVED_TOOLS:
        return False
    rule = CONDITIONAL_TOOLS.get(name)
    return rule(module) if rule else True


# The older servers expose TOOLS as dicts with a "handler" key rather than
# mcpcore.Tool objects, and live one package deep.
# A171 (11.12.2026): lex-scholar-api (scholar_) and resourcecontracts-api (contracts_) are out of this table: not in
# Arthur's source claim. Folders stay; see REMOVED_BACKENDS. The loader stays for a backend that comes back.
LEGACY_BACKENDS: List[Tuple[str, str, str, str]] = []

# de-eli is async/FastMCP; proxied rather than imported. Its tools already carry a
# de_ prefix upstream, so they are passed through unrenamed.
DE_ELI_URL = os.environ.get("DE_ELI_URL", "http://127.0.0.1:8790/mcp")

_loaded: List[Dict[str, Any]] = []
_failed: List[Dict[str, str]] = []
_tools: List[Tool] = []
_instructions: List[str] = []
# The same sections with their prefix, so a profile can leave one out.
_instruction_parts: List[Tuple[str, str]] = []


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
def _prefixed(prefix: str, name: str) -> str:
    return "%s_%s" % (prefix, name)


def _load_stdlib(prefix: str, directory: str, modname: str, label: str) -> None:
    """Import a v1.6.0 server and adopt its tools under a prefix.

    Each of these imports ``mcpcore``, ``retrieval`` and its own client by bare
    name, so the directory has to be on ``sys.path`` during exec. INDEX_PATH is
    set per backend, which is what keeps each jurisdiction pointed at its own
    SQLite index instead of sharing one.
    """
    sys.path.insert(0, directory)
    previous_index = os.environ.get("INDEX_PATH")
    os.environ["INDEX_PATH"] = os.path.join(directory, "data", "index.db")
    try:
        spec = importlib.util.spec_from_file_location(
            modname, os.path.join(directory, "server.py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[modname] = module
        spec.loader.exec_module(module)

        count = 0
        for tool in module.TOOLS:
            if tool.name in ("server_status", "status"):
                continue          # replaced by the aggregate `status` tool
            if not _listed(_prefixed(prefix, tool.name), module):
                continue          # T099: removed or not configured
            _tools.append(Tool(
                _prefixed(prefix, tool.name),
                "[%s] %s" % (label, tool.description),
                tool.input_schema,
                tool.handler,
                json_metin=getattr(tool, "json_metin", False),
            ))
            count += 1
        text = getattr(module, "INSTRUCTIONS", "")
        if prefix == "us" and "us_search_cfr" in REMOVED_TOOLS:
            text = getattr(module, "INSTRUCTIONS_NO_CFR", text)   # T105: no CFR tool in the gateway
        if text:
            _instructions.append("### %s  (araç öneki: `%s_`)\n%s" % (label, prefix, text))
            _instruction_parts.append((prefix, _instructions[-1]))
        _loaded.append({"prefix": prefix, "label": label, "tools": count,
                        "mode": "in-process", "module": modname})
    except Exception as exc:  # noqa: BLE001 - one bad backend must not sink the rest
        _failed.append({"prefix": prefix, "label": label,
                        "error": "%s: %s" % (type(exc).__name__, exc)})
    finally:
        if directory in sys.path:
            sys.path.remove(directory)
        if previous_index is None:
            os.environ.pop("INDEX_PATH", None)
        else:
            os.environ["INDEX_PATH"] = previous_index


def _load_legacy(prefix: str, directory: str, dotted: str, label: str) -> None:
    """Import one of the older dict-shaped servers and adopt its tools."""
    sys.path.insert(0, directory)
    try:
        module = importlib.import_module(dotted)
        count = 0
        for entry in module.TOOLS:
            if entry["name"] in ("server_status", "status"):
                continue
            _tools.append(Tool(
                _prefixed(prefix, entry["name"]),
                "[%s] %s" % (label, entry["description"]),
                entry["inputSchema"],
                entry["handler"],
            ))
            count += 1
        _loaded.append({"prefix": prefix, "label": label, "tools": count,
                        "mode": "in-process", "module": dotted})
    except Exception as exc:  # noqa: BLE001
        _failed.append({"prefix": prefix, "label": label,
                        "error": "%s: %s" % (type(exc).__name__, exc)})
    finally:
        if directory in sys.path:
            sys.path.remove(directory)


# --------------------------------------------------------------------------- #
# Favicon and logo
# --------------------------------------------------------------------------- #
# The Claude connector directory, and Claude itself, show the favicon of the
# server's URL next to its name. GET /favicon.ico answered 405 here, so the listing
# fell back to a generic icon. mcpcore serves whatever is in STATIC_FILES; the
# files sit in varlik/, which the Dockerfile copies with everything else. A missing
# file leaves only its own path unanswered: no tool depends on it.
_VARLIK = os.path.join(HERE, "varlik")
_STATIC = {
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
    "/logo.png": ("logo.png", "image/png"),
}


def _register_static() -> None:
    import mcpcore  # the module `run` came from; the backends import the same one
    for path, (filename, ctype) in _STATIC.items():
        try:
            with open(os.path.join(_VARLIK, filename), "rb") as fh:
                mcpcore.STATIC_FILES[path] = (ctype, fh.read())
        except OSError as exc:
            sys.stderr.write("arthurlegal-mcp: %s not served (%s)\n" % (path, exc))


_register_static()


# --------------------------------------------------------------------------- #
# de-eli proxy
# --------------------------------------------------------------------------- #
class _DeEliProxy:
    """Minimal MCP client for the one backend that cannot be imported.

    FastMCP hands out a session id on initialize that later calls must echo, and
    answers in SSE frames. Both are handled here so the rest of the aggregator
    does not have to know de-eli is different.

    A session does not outlive the de-eli process. The MCP Streamable HTTP spec
    answers a request carrying an unknown session id with HTTP 404, after which
    the client must initialize again. Before this was handled, one de-eli restart
    left all fifteen de-eli tools failing with "Not Found" until the aggregator itself
    restarted (observed live on 2026-10-09).
    """

    def __init__(self, url: str) -> None:
        self.url = url
        self.session: Optional[str] = None
        self.tools: List[Dict[str, Any]] = []
        self.renewals = 0
        self._lock = threading.Lock()

    def _post(self, payload: dict, timeout: float = 90.0):
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.url, data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json, text/event-stream")
        if self.session:
            req.add_header("Mcp-Session-Id", self.session)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", "replace"), dict(resp.headers)

    @staticmethod
    def _unwrap(raw: str) -> dict:
        import re
        m = re.search(r"^data:\s*(\{.*)$", raw, re.M)
        return json.loads(m.group(1) if m else raw)

    def connect(self, timeout: float = 20.0) -> None:
        raw, headers = self._post({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "arthurlegal-mcp", "version": __version__}},
        }, timeout)
        self.session = next((v for k, v in headers.items()
                             if k.lower() == "mcp-session-id"), None)
        self._unwrap(raw)
        if self.session:
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, timeout)
        raw, _ = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, timeout)
        self.tools = self._unwrap(raw).get("result", {}).get("tools", []) or []

    def _renewing(self, attempt: Callable[[], Any]) -> Any:
        """Run ``attempt``; on an unknown session (404) open a new one and retry once.

        The lock makes concurrent callers that all hit the 404 share one new
        session instead of each opening their own. Anything other than a 404 --
        a refused connection, a timeout, a 5xx -- is not a session problem and is
        raised unchanged.
        """
        stale = self.session
        try:
            return attempt()
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
        with self._lock:
            if self.session == stale:
                self.session = None
                self.connect()
                self.renewals += 1
        return attempt()

    def ping(self, timeout: float = 10.0) -> int:
        """A tools/list round trip through the current session; returns the tool count."""
        def attempt() -> int:
            raw, _ = self._post({"jsonrpc": "2.0", "id": 4, "method": "tools/list"}, timeout)
            return len(self._unwrap(raw).get("result", {}).get("tools", []) or [])
        return self._renewing(attempt)

    def call(self, name: str, arguments: dict) -> Any:
        return self._renewing(lambda: self._call_once(name, arguments))

    def _call_once(self, name: str, arguments: dict) -> Any:
        raw, _ = self._post({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                             "params": {"name": name, "arguments": arguments}})
        result = self._unwrap(raw).get("result", {})
        data = result.get("structuredContent")
        if data is not None:
            return data
        content = result.get("content") or [{}]
        text = content[0].get("text", "")
        try:
            return json.loads(text)
        except ValueError:
            return text


# --------------------------------------------------------------------------- #
# de-eli result shaping
# --------------------------------------------------------------------------- #
# Search tools whose candidates are reordered by meaning, with the fields that
# describe a candidate. NeuRIS returns matches in its own order, not by
# relevance, so the pool is widened first: reranking only the first page would
# put the best of the wrong five on top.
_DE_RERANK = {
    "de_search": ("name", "abbreviation", "alternateName"),
    "de_case_search": ("headline", "titleLine", "courtName", "otherLongText"),
    "de_oldp_case_search": ("_snippets", "court_name", "decision_type"),
}
_DE_POOL = 50
# Same note as the Turkish semantic search tools (ofis#29, item 1): names are not masked before reranking.
_SORGU_NOTU = "Sorguyu müvekkil adı ve dosya bilgisi olmadan, hukuki sorunun genel hâliyle yazmanız yeterli."
_DE_DATED = re.compile(r"\d{2}\.\d{2}\.\d{4}")
_RII_STALE = (
    "unlike NeuRIS's `/v1/rechtsprechung`, which is a small beta slice",
    "unlike NeuRIS's `/v1/case-law`, which is a small beta slice",
)
_RII_CURRENT = (
    "like NeuRIS's `/v1/rechtsprechung` (de_case_search), which since 2026 carries the same "
    "courts from 2010 with full-text search (84,474 decisions on 2026-10-09)")
# de-eli 0.5.4 also calls OLDP "the only one with full-text search"; for the federal courts that
# sent full-text questions to the community source instead of NeuRIS.
_OLDP_STALE = "and the only one with full-text search."
_OLDP_CURRENT = ("and its only full-text search for them; for the federal courts NeuRIS's "
                 "de_case_search searches full text too.")


def _de_call(proxy: _DeEliProxy, name: str, args: Dict[str, Any]) -> Any:
    """Call a de-eli tool and correct what de-eli 0.5.4 gets wrong or leaves raw."""
    if name == "de_recent_changes":
        return _de_recent_changes(proxy, args)
    if name in _DE_RERANK:
        return _de_reranked(proxy, name, args)
    out = proxy.call(name, args)
    if name in ("de_get_decision", "de_get_decision_text"):
        return _de_decision_citation(proxy, name, args, out)
    return out


def _de_reranked(proxy: _DeEliProxy, name: str, args: Dict[str, Any]) -> Any:
    args = json.loads(json.dumps(args or {}))
    query = args.get("query") or {}
    text = (query.get("searchTerm") or query.get("text") or "").strip()
    want = None
    if text and name != "de_oldp_case_search":   # OLDP pages are fixed at ten
        want = int(query.get("size") or 20)
        query["size"] = max(want, _DE_POOL)
        args["query"] = query
    out = proxy.call(name, args)
    if not isinstance(out, dict) or not text:
        return out
    items = out.get("items") or []
    if name == "de_oldp_case_search":
        for item in items:
            item["_snippets"] = re.sub(r"<[^>]+>", "", " ".join(item.get("snippets") or []))
    try:
        import retrieval  # the copy the bundled backends share; holds the embeddings client
        ranked = retrieval.semantic_rerank(text, items, fields=_DE_RERANK[name], limit=want or 0)
        out["items"] = ranked["results"]
        out["ranking"] = {k: v for k, v in ranked.items() if k != "results"}
    except Exception as exc:  # noqa: BLE001 - ranking is a bonus; the hits are not
        out["items"] = items[:want] if want else items
        out["ranking"] = {"method": "none", "warning": "reranking failed (%s: %s); upstream order kept."
                          % (type(exc).__name__, exc)}
    for item in out["items"]:
        item.pop("_snippets", None)
    if want and len(items) > want:
        out["ranking"]["pool"] = len(items)
    if name == "de_search":
        _de_missing_act_hint(text, out)
    return out


def _de_missing_act_hint(term: str, out: Dict[str, Any]) -> None:
    """Say so when an abbreviation is not in NeuRIS, instead of letting unrelated acts stand in.

    NeuRIS's test-phase dataset (about 5,500 acts) lacks the core codes: BGB,
    HGB, StGB, ZPO, StPO, AO, UrhG, GWB and InsO all return 0 for
    /v1/legislation?abbreviation= (checked 2026-10-09).
    """
    # Only abbreviation-shaped terms (BGB, StGB, InsO, GmbHG): a title word such as
    # "Aktiengesetz" is no claim that an act by that abbreviation exists.
    if " " in term or len(term) > 12 or sum(ch.isupper() for ch in term) < 2:
        return
    for item in out.get("items") or []:
        names = (item.get("abbreviation"), item.get("name"), item.get("alternateName"))
        if any((n or "").casefold() == term.casefold() for n in names):
            return
    out["not_in_neuris"] = (
        "No act abbreviated %r in these NeuRIS results. NeuRIS is in its test phase and lacks core "
        "codes (BGB, HGB, StGB, ZPO, StPO, AO, UrhG, GWB, InsO); this server has no other source for "
        "German statute text. Do not quote it from memory; point the lawyer to "
        "https://www.gesetze-im-internet.de/%s/" % (term, term.casefold()))


def _de_recent_changes(proxy: _DeEliProxy, args: Dict[str, Any]) -> Any:
    """Newest first, as the tool promises.

    de-eli asks NeuRIS for sort=date, which is ascending, and cuts to `limit`, so
    it returned the OLDEST acts since the date. Fetch the 300 NeuRIS allows, order
    by publication date, then cut.
    """
    want = max(1, min(int((args or {}).get("limit") or 50), 300))
    out = proxy.call("de_recent_changes", dict(args or {}, limit=300))
    items = out.get("result") if isinstance(out, dict) else out
    if not isinstance(items, list):
        return out
    items.sort(key=lambda item: ((item.get("exampleOfWork") or {}).get("datePublished") or ""),
               reverse=True)
    shaped: Dict[str, Any] = {"result": items[:want], "order": "newest first, by datePublished"}
    if len(items) >= 300:
        shaped["warning"] = ("300 acts since since_iso, which is NeuRIS's cap: newer acts beyond "
                             "them may be missing. Use a later since_iso.")
    return shaped


def _de_decision_citation(proxy: _DeEliProxy, name: str, args: Dict[str, Any], out: Any) -> Any:
    """Rebuild the citation that NeuRIS's renamed fields broke.

    /v1/rechtsprechung/{nr} answers a single decision with German keys
    (gericht, dokumenttyp, datum, aktenzeichen). de-eli 0.5.4 reads the English
    ones, finds them empty and cites a Federal Court of Justice judgment as just
    "BGH" (observed 2026-10-09 on JURE110015859).
    """
    if not isinstance(out, dict) or _DE_DATED.search(out.get("human_readable_citation") or ""):
        return out
    meta = out
    if name == "de_get_decision_text":
        try:
            meta = proxy.call("de_get_decision", {"document_number": (args or {}).get("document_number")})
        except Exception:  # noqa: BLE001 - keep the text, without a better citation
            return out
        if not isinstance(meta, dict):
            return out
    court = meta.get("courtName") or meta.get("gericht") or ""
    kind = meta.get("documentType") or meta.get("dokumenttyp") or "Entscheidung"
    day = meta.get("decisionDate") or meta.get("datum") or ""
    files = (meta.get("fileNumbers") or meta.get("aktenzeichenListe")
             or ([meta["aktenzeichen"]] if meta.get("aktenzeichen") else []))
    if not (court and day):
        return out
    if re.match(r"\d{4}-\d{2}-\d{2}$", day):
        day = "%s.%s.%s" % (day[8:10], day[5:7], day[:4])
    citation = "%s, %s vom %s" % (court, kind, day)
    if files:
        citation += " - " + ", ".join(files)
    out["human_readable_citation"] = citation
    for key, value in (("documentNumber", meta.get("dokumentNummer")), ("decisionDate", meta.get("datum")),
                       ("fileNumbers", files), ("documentType", meta.get("dokumenttyp"))):
        if not out.get(key) and value:
            out[key] = value
    out["citation_note"] = ("Citation rebuilt from NeuRIS's German fields (gericht, dokumenttyp, datum, "
                            "aktenzeichen); de-eli 0.5.4 reads English ones that single decisions no "
                            "longer fill.")
    return out


_de_proxy: Optional[_DeEliProxy] = None


def _load_de_eli(url: str) -> None:
    global _de_proxy
    label = "🇩🇪 Almanya: içtihat"
    proxy = _DeEliProxy(url)
    try:
        proxy.connect()
    except Exception as exc:  # noqa: BLE001
        _failed.append({"prefix": "de", "label": label,
                        "error": "proxy unreachable at %s (%s)" % (url, exc),
                        "hint": "de-eli is a separate process; start it or set DE_ELI_URL."})
        return
    _de_proxy = proxy

    count = 0
    for spec in proxy.tools:
        name = spec.get("name", "")
        if name in ("de_ranking_status",) or name in REMOVED_TOOLS:
            continue
        # de-eli already namespaces its tools with de_; renaming would break the
        # identifiers its own instructions and this package's guides refer to.
        def make(tool_name: str) -> Callable[[Dict[str, Any]], Any]:
            def handler(args: Dict[str, Any]) -> Any:
                try:
                    return _de_call(proxy, tool_name, args)
                except urllib.error.URLError as exc:
                    raise McpError(
                        "de-eli backend unreachable (%s). The other jurisdictions "
                        "are unaffected." % exc.reason) from exc
            return handler
        description = spec.get("description", "")
        for stale in _RII_STALE:
            description = description.replace(stale, _RII_CURRENT)
        description = description.replace(_OLDP_STALE, _OLDP_CURRENT)
        if name in _DE_RERANK:  # the query text goes to the embeddings service for reranking
            description = description.rstrip() + " " + _SORGU_NOTU
        _tools.append(Tool(name, "[%s] %s" % (label, description),
                           spec.get("inputSchema", {"type": "object", "properties": {}}),
                           make(name),
                           # Sonucun en üst düzeyini de-eli süreci kurar: veri zarfı oradan yönerge almaz.
                           dis_ust_duzey=True))
        count += 1
    _loaded.append({"prefix": "de", "label": label, "tools": count,
                    "mode": "proxy → %s" % url})


# --------------------------------------------------------------------------- #
def _warm_resident() -> Optional[threading.Thread]:
    """Build the resident vector copies in the background after boot.

    The first semantic query on each index used to build its copy itself: 10-22 s
    for the first callers after the 2026-10-10 deploy, while the files were still
    cold. Warming is an optimisation; a failure only means a query builds it later.
    """
    import retrieval  # the copy every bundled backend shares
    if retrieval._np is None or retrieval._resident_budget() <= 0:
        return None
    model = retrieval.embeddings_model()
    scan_max = int(os.environ.get("SEMANTIC_SCAN_MAX", "50000"))

    def warm() -> None:
        for entry in list(_loaded):
            mod = sys.modules.get(entry.get("module", ""))
            idx = getattr(mod, "_index", None) if mod is not None else None
            if idx is None and mod is not None and callable(getattr(mod, "index", None)):
                try:
                    idx = mod.index()
                except Exception:  # noqa: BLE001
                    idx = None
            if not isinstance(idx, retrieval.Index):
                continue
            try:
                row = idx.db.execute("SELECT dim FROM vecs WHERE model = ? LIMIT 1", (model,)).fetchone()
                if row:
                    idx._resident_for(model, int(row[0]), scan_max)
            except Exception as exc:  # noqa: BLE001
                sys.stderr.write("resident warm-up %s: %s\n" % (entry.get("prefix"), exc))

    thread = threading.Thread(target=warm, name="resident-warmup", daemon=True)
    thread.start()
    return thread


def _warm_epdk() -> Optional[threading.Thread]:
    """Warm the EPDK decision lists once, slowly, in the background (F-067).

    The first EPDK search on a cold cache fetched ~126 category lists back to back (~40 s). The
    pacing, the on/off switch (EPDK_ISITMA; default on only under MCP_TRANSPORT=http) and the
    refresh of stale lists live in arthur-tr-hukuk-mcp/sources/epdk.py.
    """
    mod = sys.modules.get("sources.epdk")
    if mod is None or not callable(getattr(mod, "acilista_isit", None)):
        return None
    return mod.acilista_isit()


def _runtime() -> Dict[str, Any]:
    """Which build answered and how much memory it holds.

    Three deploys in a row reported version 1.1.0 (2026-10-09), so a measurement
    could not tell which one it had measured; the image tag can. Memory is read
    from /proc, where there is one (the hosted machines run Linux).
    """
    out: Dict[str, Any] = {}
    if os.environ.get("FLY_IMAGE_REF"):
        out["build"] = {"image": os.environ["FLY_IMAGE_REF"],
                        "machine": os.environ.get("FLY_MACHINE_ID", ""),
                        "region": os.environ.get("FLY_REGION", "")}
    memory: Dict[str, int] = {}
    for path, key, name in (("/proc/self/status", "VmRSS:", "process_rss_mb"),
                            ("/proc/meminfo", "MemTotal:", "machine_total_mb"),
                            ("/proc/meminfo", "MemAvailable:", "machine_available_mb")):
        try:
            with open(path) as fh:
                for line in fh:
                    if line.startswith(key):
                        memory[name] = int(line.split()[1]) // 1024
                        break
        except (OSError, ValueError, IndexError):
            pass
    if memory:
        out["memory"] = memory
    return out


# On the hosted endpoint `status` is answered to anyone. It keeps what a caller needs to judge a
# result (which jurisdictions loaded, how much each indexed, whether semantic search is on, which
# build) and leaves out what only describes the machine or other people's use of it: machine id,
# memory, internal addresses and file paths, today's request counters, cache occupancy, exception
# text. STATUS_DETAIL=1 brings the full answer back for an operator; local installs always get it.
_PUBLIC_STATUS_DROP = frozenset(("machine", "memory", "module", "path", "route", "used_today_here",
                                 "entries", "megabytes", "cikti_klasoru"))


def _public_status() -> bool:
    return bool(os.environ.get("FLY_APP_NAME")) and os.environ.get("STATUS_DETAIL") != "1"


def _scrub_status(value: Any) -> Any:
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key in _PUBLIC_STATUS_DROP:
                continue
            if key == "error" and isinstance(item, str):
                item = item.split(":", 1)[0]          # the exception's type, not its message
            elif key == "image" and isinstance(item, str):
                item = item.rsplit(":", 1)[-1]        # the build tag, not the registry path
            elif key == "mode" and isinstance(item, str) and item.startswith("proxy"):
                item = "proxy"
            out[key] = _scrub_status(item)
        return out
    if isinstance(value, list):
        return [_scrub_status(item) for item in value]
    return value


def _status(exclude: Tuple[str, ...] = (), exposed: Optional[int] = None) -> Any:
    """One health answer for the whole package, or for a profile that leaves
    the ``exclude`` prefixes out."""
    loaded = [e for e in _loaded if e["prefix"] not in exclude]
    failed = [f for f in _failed if f["prefix"] not in exclude]
    prefixes = list(dict.fromkeys(e["prefix"] for e in loaded))
    out: Dict[str, Any] = {
        "server": "arthurlegal-mcp",
        "version": __version__,
        **_runtime(),
        "backends_loaded": loaded,
        "tools_exposed": len(_tools) if exposed is None else exposed,
        "note": "Every research tool is prefixed with its jurisdiction or source (%s); `status` "
                "and the `al_` desk tools belong to the endpoint itself. Across the underlying "
                "servers `get_act` means six different things, so the prefix is "
                "what keeps a Spanish question from being answered with Finnish law."
                % ", ".join("%s_" % p for p in prefixes),
    }
    if failed:
        out["backends_failed"] = failed
        out["warning"] = (
            "%d backend did not load. Its jurisdiction is UNAVAILABLE — not empty. "
            "Do not read a missing result as 'no such law'." % len(failed)
        )
    # Ask each in-process backend what it knows about itself.
    detail = {}
    for entry in loaded:
        mod = sys.modules.get(entry.get("module", ""))
        if mod is None:
            continue
        fn = getattr(mod, "_t_status", None) or getattr(mod, "_t_server_status", None)
        if callable(fn):
            try:
                detail[entry["prefix"]] = fn({})
            except Exception as exc:  # noqa: BLE001
                detail[entry["prefix"]] = {"error": str(exc)}
    if detail:
        out["backend_status"] = detail
    # de-eli is a separate process, so "loaded at boot" says nothing about now.
    # Probe it live: a dead or wedged German backend must show up here instead of
    # as de-eli tools that each fail on their own.
    if _de_proxy is not None:
        try:
            out["de_live"] = {"reachable": True, "tools": _de_proxy.ping(),
                              "session_renewals": _de_proxy.renewals}
        except Exception as exc:  # noqa: BLE001
            out["de_live"] = {"reachable": False, "error": "%s: %s" % (type(exc).__name__, exc)}
            out["warning"] = (out.get("warning", "") + " The German backend is loaded but "
                              "not answering: its de_ tools (de-eli) will fail until it is back.").strip()
    return _scrub_status(out) if _public_status() else out


def _t_status(args: Dict[str, Any]) -> Any:
    return _status()


def build() -> None:
    for prefix, directory, modname, label in STDLIB_BACKENDS:
        _load_stdlib(prefix, directory, modname, label)
    for prefix, directory, dotted, label in LEGACY_BACKENDS:
        _load_legacy(prefix, directory, dotted, label)
    if DE_ELI_URL and DE_ELI_URL.lower() != "off":
        _load_de_eli(DE_ELI_URL)

    _tools.append(Tool(
        "status",
        "Health of every jurisdiction behind this endpoint: which backends "
        "loaded, how many documents each has indexed, what date range was "
        "crawled, and whether semantic search is live. Call it when results look "
        "thin — it distinguishes an unavailable jurisdiction from a genuinely "
        "empty result set.",
        {"type": "object", "properties": {}},
        _t_status,
    ))
    _attach_views()
    _kurum_sayilarini_yaz()
    for tool in _tools:
        annotate(tool)


# Institution counts in the three headers (/mcp, /directory/mcp, /openai/mcp) are not written by hand: build()
# reads them from the Turkish backend's own list, the one tr_kurum_listesi returns (KURUM; a source either
# returns decisions or is an official link only). The headers carry <TR_...> markers until then.
def _tr_kurum_sayilari() -> Optional[Tuple[int, int, int]]:
    """(decision giving, link only, total) from the loaded Turkish backend; None when it did not load."""
    kurum = getattr(sys.modules.get("srv_tr"), "KURUM", None)
    if not kurum:
        return None
    karar = sum(1 for s in kurum if s.karar_verir())
    return karar, len(kurum) - karar, len(kurum)


def _kurum_metinleri() -> Dict[str, str]:
    sayi = _tr_kurum_sayilari()
    if sayi is None:
        return {
            "<TR_KURUM_EN>": "decisions of regulators and public bodies (Assembly bills and reports, ECtHR Turkish "
                             "translations)",
            "<TR_LISTE_EN>": "lists the regulators and public bodies, whether each is live, a local index or an "
                             "official link only",
            "<TR_LISTE_TR>": "kurumların filtreleri, canlı mı yerel indeks mi, yalnız bağlantı olanlar da",
        }
    karar, baglanti, toplam = sayi
    return {
        "<TR_KURUM_EN>": "decisions of %d regulators and public bodies (Assembly bills and reports, ECtHR Turkish "
                         "translations)%s" % (karar, " and official links to %d more" % baglanti if baglanti else ""),
        # T099: with no link only source left the line says so plainly instead of "link only 0".
        "<TR_LISTE_EN>": ("lists all %d regulators and public bodies, whether each is live, a local index or an "
                          "official link only" % toplam if baglanti else
                          "lists all %d regulators and public bodies, each returning decisions, live or from a "
                          "local index" % toplam),
        "<TR_LISTE_TR>": ("%d kurum: karar veren %d, yalnız bağlantı %d; filtreleri, canlı mı yerel indeks mi"
                          % (toplam, karar, baglanti) if baglanti else
                          "%d kurum, hepsi karar getirir; filtreleri, canlı mı yerel indeks mi" % toplam),
    }


def _kurum_sayilarini_yaz() -> None:
    """Fill the <TR_...> markers of the three headers; called by build() once the backends are loaded."""
    global INSTRUCTIONS_HEADER, DIRECTORY_INSTRUCTIONS_HEADER, OPENAI_INSTRUCTIONS_HEADER
    for isaret, metin in _kurum_metinleri().items():
        INSTRUCTIONS_HEADER = INSTRUCTIONS_HEADER.replace(isaret, metin)
        DIRECTORY_INSTRUCTIONS_HEADER = DIRECTORY_INSTRUCTIONS_HEADER.replace(isaret, metin)
        OPENAI_INSTRUCTIONS_HEADER = OPENAI_INSTRUCTIONS_HEADER.replace(isaret, metin)


# --------------------------------------------------------------------------- #
# MCP Apps: Arthur Masası and the in-chat cards
# --------------------------------------------------------------------------- #
# The views live in arayuz/ (a copy; their home is the private arthurlegal-app4all
# repository, synced with its sunucu/esitle.py). A host that renders MCP Apps
# (Claude on the web, desktop and mobile) draws the card beside the call; every
# other client keeps reading the same JSON text, so no tool contract changes.
# Without arayuz/ the server runs as before, text only.
sys.path.insert(0, os.path.join(HERE, "arayuz"))
try:
    import al_arayuz  # noqa: E402
except ImportError:
    al_arayuz = None

# The tools the desk calls directly. Modules that run on the lawyer's computer
# (memory, masking, UYAP) are marked "masaustu" here: this endpoint serves the web
# and phone, where they do not exist by design. Land registry goes through Claude
# (the tkgm_ tools below are on this endpoint).
MASA_TOOLS = ("tr_mevzuat_madde_getir", "tr_mevzuat_ara", "tr_mevzuat_icindekiler", "tr_ictihat_ara", "tr_ictihat_getir",
              "tr_kurum_karari_ara", "tr_kurum_karari_getir", "tr_semantik_ara", "tr_belge_getir",
              "tr_spk_bulten_icinde_ara", "status", "hesap_kalemleri", "hesap_vekalet_ucreti", "hesap_yargi_harci",
              "hesap_faiz", "hesap_iscilik_alacagi", "hesap_icra_kapak", "hesap_esmm", "tr_resmi_gazete_fihrist")
REMOTE_MODULES = {
    "tapu": {"durum": "claude"}, "beyin": {"durum": "masaustu"}, "mask": {"durum": "masaustu"},
    "uyap": {"durum": "masaustu"}, "donna": {"durum": "hazir"},
}
# The directory profile has no tkgm_ tools, so the desk shows land registry as
# available in the Arthur install instead of handing Claude a parcel request.
DIRECTORY_MODULES = dict(REMOTE_MODULES, tapu={"durum": "masaustu"})

_resources: List[Resource] = []


def _attach_views() -> None:
    """Point every tool at the desk, add the desk tools and register the views.

    Claude's full-screen pane shows the newest view, so a tool with a card of its own
    would replace the desk: every tool opens masa.html, which draws the call as a live
    step (or as the old card when no desk is open). A tool whose backend failed to load
    is simply absent; the desk then reports that source as unavailable.
    """
    if al_arayuz is None:
        return
    for tool in _tools:
        meta = al_arayuz.arac_meta(tool.name)
        if meta:
            tool.meta = meta
    # "uzak": in Claude Desktop the same chat may also have the lawyer's local install (arthurlegal-yerel), whose
    # desk runs memory, masking and UYAP and is the only one that keeps the query history: Claude gives a desk
    # view a fresh browser store in every conversation and this endpoint stores no query. Which desk opens is not
    # left to the model's choice: with arthurlegal-yerel in the required connector list the desk is not opened
    # and the result sends Claude to the local al_masasi. "Connected" does not mean that tool is callable (Claude
    # Desktop lets a user switch a server's tools off one by one, and they stay off; the classic interface has no
    # local desk): the note then tells Claude to open this desk with uzakta_kal=true and say why, and the desk
    # itself never hands over twice in one conversation.
    tanim = al_arayuz.masa_araci("uzak")
    able = [t.name for t in _tools if t.name in MASA_TOOLS]
    # The chat transcript sits behind the full-screen desk and the desk cannot read it: Claude hands
    # the answer over with al_masaya_yaz and the host reopens the desk with it. Main endpoint only.
    teslim = getattr(al_arayuz, "teslim_araci", None)
    basla = getattr(al_arayuz, "baslangic_araci", None) if teslim else None
    if teslim:
        able.append("al_masaya_yaz")
    if basla:
        able.append("al_masada_basla")
    # Files on the desk (3.5.0): Claude writes a requested file's content into al_masaya_yaz and the desk offers
    # Download. This endpoint stores nothing: the desk sends the content back with al_dosya (islem=uret) and the
    # built file goes straight to the desk, never to the model (the tool is visible to the app only).
    dosya = getattr(al_arayuz, "dosya_araci", None) if teslim else None
    if dosya:
        able.append("al_dosya")
    _tools.append(Tool(
        tanim["name"], tanim["description"], tanim["inputSchema"],
        # Claude reports its own model name (the desk cannot see it, and no server can change it): the desk shows
        # whether the chat runs on the model Arthur's measurements recommend; on a model that fell short the
        # note asks Claude to tell the user once. Older interface copies have no such parameter.
        lambda args: al_arayuz.masa_cevabi("uzak", able, REMOTE_MODULES, args.get("bolum"), args.get("baglayicilar"),
                                           yerele_devret=args.get("uzakta_kal") is not True,
                                           **({"model": args.get("model")}
                                              if hasattr(al_arayuz, "model_degerlendir") else {}),
                                           # The desk is trilingual (tr, az, en): Claude reports the user's language.
                                           **({"dil": args.get("dil")}
                                              if hasattr(al_arayuz, "dil_gecerli") else {})),
        meta=al_arayuz.arac_meta("al_masasi")))
    if teslim:
        def hand_over(args: Dict[str, Any]) -> Dict[str, Any]:
            try:
                return al_arayuz.teslim_cevabi(args, al_arayuz.masa_cevabi("uzak", able, REMOTE_MODULES))
            except al_arayuz.TeslimHatasi as exc:
                raise McpError(str(exc)) from None
        tanim = teslim("uzak")
        _tools.append(Tool(tanim["name"], tanim["description"], tanim["inputSchema"], hand_over,
                           meta=al_arayuz.arac_meta("al_masaya_yaz")))
    if dosya:
        def build_file(args: Dict[str, Any]) -> Dict[str, Any]:
            if args.get("islem") != "uret":
                raise McpError("This endpoint stores no files: only islem=uret (build from the content) works here.")
            try:
                return al_arayuz.dosya_uret(args)
            except ValueError as exc:   # DosyaHatasi: unknown format, too long, empty content
                raise McpError(str(exc)) from None
        tanim = dosya("uzak")
        _tools.append(Tool(tanim["name"], tanim["description"], tanim["inputSchema"], build_file,
                           meta=tanim["_meta"]))
    if basla:
        # The question goes on the desk before the research starts; each tool's step then joins it.
        def start(args: Dict[str, Any]) -> Dict[str, Any]:
            try:
                return al_arayuz.baslangic_cevabi(args, al_arayuz.masa_cevabi("uzak", able, REMOTE_MODULES))
            except al_arayuz.TeslimHatasi as exc:
                raise McpError(str(exc)) from None
        tanim = basla("uzak")
        _tools.append(Tool(tanim["name"], tanim["description"], tanim["inputSchema"], start,
                           meta=al_arayuz.arac_meta("al_masada_basla")))
    for k in al_arayuz.kaynaklar():
        _resources.append(Resource(k["uri"], k["name"], k["text"], mime_type=k["mimeType"],
                                   description=k["description"], meta=k["_meta"]))


INSTRUCTIONS_HEADER = """MADDE ATFI KURALI: Bir kanun maddesini (not, sözleşme, protokol, dilekçe veya karar gövdesi dâhil) yazmadan önce tr_mevzuat_madde_getir(number="6769", madde_no="120") ile metnini ve başlığını çekin; yanıttaki citation alanını birebir kullanın ve maddeye yüklediğiniz içeriğin (hakkın sahibi, şart, süre, sonuç) başlık ve metinle örtüştüğünü kontrol edin. Çekilemeyen maddeyi ezberden yazmayın; açıkça "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.mevzuat.gov.tr/" yazın.

CANLI VERİ: Araç veri getiremezse (hata, `error_code`, `unavailable`, `upstream_blocked`, onay yok) hafızadan doldurmayın; aynı UYARI satırını aracın `source_url`'si ya da kaynağın resmî giriş sayfasıyla yazın; bağlantı uydurulmaz, "[doğrulayın]" etiketi kullanılmaz.

Arthur: 10 yargı çevresi, AİHM ve 2 ek kaynak (tapu kadastro, hesap kartları) tek uçta.

ARAÇ ÖNEKLERİ. Her araştırma aracı ait olduğu yargı çevresinin ya da kaynağın önekini taşır:
`tr_` Türkiye (içtihat, mevzuat, EPDK/Rekabet/SPK/BDDK/KVKK/BTK/GİB/Sigorta Tahkim/RTÜK, TİHEK, TBB Disiplin Kurulu,
Sayıştay Temyiz Kurulu, Reklam Kurulu, YSK, Kamu Görevlileri Etik Kurulu, HSK, AİHM kararlarının Türkçe çevirileri,
Bilgi Edinme Değerlendirme Kurulu, TİTCK ilaç ve kozmetik listeleri, ÇSGB toplu sözleşme görüşleri,
TBMM teklif ve komisyon raporları, Resmî Gazete (içtihadı birleştirme kararları dahil: `tr_resmi_gazete_tara(tur="ibk")`),
semantik arşiv; KİK, TÜRKPATENT, İSTAÇ ve Kamu Denetçiliği YOK, resmî uçları buradan cevap vermiyor; KGK kararları
ve TİTCK genelgeleri de YOK) ·
`fr_` Fransa · `de_` Almanya (yalnız içtihat; kanun metni aracı yok: Alman kanun maddesi
resmî metinden, https://www.gesetze-im-internet.de/, bağlanmazsa https://dejure.org/; ezberden yazılmaz) ·
`us_` ABD (Federal Register ve United States Code: kaynağın kendi terimleriyle arama, en ilgili iki üç sonucun tam metni, metin tarihiyle; içtihat denetlenmez) ·
`it_` İtalya ·
`ch_` İsviçre (Fedlex resmî madde metni, OpenCaseLaw içtihadı) ·
`at_` Avusturya (RIS: bugün yürürlükteki resmî madde metni, OGH, VwGH, VfGH kararları) ·
`nl_` Hollanda (wetten.overheid.nl: kanunun kendi Felemenkçe kelimeleriyle metin araması, bugün yürürlükteki resmî madde metni; rechtspraak.nl kararları, ilgiye göre) ·
`uk_` Birleşik Krallık (legislation.gov.uk: kanunun kendi İngilizce kelimeleriyle metin araması, resmî madde metni ve metne henüz işlenmemiş değişiklikler; içtihat: Supreme Court, Employment Appeal Tribunal, Upper Tribunal; Court of Appeal ve High Court YOK) ·
`turkic_` Türk Devletleri (etkin: Kırgızistan `kg`, CBD, NBKR, Erkin-Too mevzuatı; Anayasa Mahkemesi, EAEU Mahkemesi ve CBD Plenum içtihadı; Kırgızistan genel mahkemeleri YOK) ·
`echr_` AİHM kararları (HUDOC; Türkçe çevirileri `tr_kurum_karari_ara(kurum="aihm_ceviri")`) ·
`tkgm_` tapu-kadastro: parseli TKGM Parsel Sorgu'dan canlı getirir (il/ilçe/mahalle + ada/parsel,
koordinat ya da yer adı; dosya İSTEMEYİN), rapor, ölçü, kroki; ilk canlı çağrıda onay kartı döner,
önce `tkgm_baslangic`. `hesap_` hesap kartları: avukatlık asgari ücreti, yargı harcı, gider avansı, faiz dökümü
(kanuni, ticari temerrüt), kıdem ve ihbar tazminatı (brüt), icra kapak hesabı ve Serbest Meslek Makbuzu (e-SMM);
hesabı kod yapar, tutarı ve oranı kendiniz hesaplamayın; cevapta aracın tazelik satırını aynen yazın.
`status` ve `al_` Arthur Masası araçları bu uca aittir, bir yargı çevresine değil.

TÜRKİYE İÇİN GİRİŞ NOKTASI: karmaşık Türk hukuku sorusunda önce `tr_hukuk_arastirma_rehberi`
(hangi soru için hangi araç), sonra `tr_kurum_listesi` (<TR_LISTE_TR>).

Bu kozmetik değil: `get_act` alttaki sunucularda altı ayrı şeydir; önek, İspanyol
sorusunun Fin mevzuatıyla cevaplanmasını engeller.

DURUM. Sonuçlar ince görünürse **önce `status`** (yüklenen yargı çevreleri, indeks, taranan
aralık, semantik arama): yüklenememiş bir yargı çevresi ile gerçekten boş bir sonuç kümesi
farklı şeylerdir.

Aşağıda her yargı çevresinin kendi kuralları var. Bunlar tavsiye değil, o
hukukun doğru alıntılanması için gereken disiplinlerdir.
"""


# The desk cannot read the chat, so the hand-over rule is an instruction of this endpoint. It goes
# right after the two data rules: a host may show only the beginning of long instructions.
if al_arayuz is not None and getattr(al_arayuz, "TESLIM_KURALI", None):
    _head, _sep, _rest = INSTRUCTIONS_HEADER.partition("\n\nArthur: ")
    # The model rule follows it, still inside the part every host shows: the server cannot switch the model or
    # the effort, so a chat running on a model that fell short in the measurements says so once.
    _model = ("\n\n" + al_arayuz.model_kurali()) if hasattr(al_arayuz, "model_kurali") else ""
    # T007 r3: the remote wording names only tools this endpoint has (no arthurlegal_talimat, no memory tools).
    _kural = getattr(al_arayuz, "TESLIM_KURALI_UZAK", None) or al_arayuz.TESLIM_KURALI
    INSTRUCTIONS_HEADER = _head + "\n\n" + _kural + _model + _sep + _rest


# Directory profile header: describes what the tools return, in English, without the
# citation rule that opens INSTRUCTIONS_HEADER. The backend sections that follow it
# (build_directory) are the same as on /mcp, in their own language and with their own
# usage rules; only the Turkish one loses its opening citation rule. The facts are the
# same as in INSTRUCTIONS_HEADER.
DIRECTORY_INSTRUCTIONS_HEADER = """Arthur MCP: read-only legal research across ten jurisdictions (Türkiye, France, Germany, the United States, Italy, Switzerland, Austria, the Netherlands, the United Kingdom, Turkic States starting with Kyrgyzstan) and the European Court of Human Rights, behind one endpoint.

TOOL PREFIXES. Each tool name starts with the jurisdiction or source it answers for:
`tr_` Türkiye (case law, legislation, Constitutional Court, Official Gazette, <TR_KURUM_EN>, a local semantic archive) · `fr_` France · `de_` Germany (case law only; no statute text tool: quote a German statutory provision from the official text at https://www.gesetze-im-internet.de/, or https://dejure.org/ when that site cannot be reached; never from memory) · `us_` United States (Federal Register and United States Code: search in the source's own words, then the full text of the best two or three hits, with the date of the text; case law not checked) · `it_` Italy · `ch_` Switzerland (Fedlex official article text, OpenCaseLaw case law) · `at_` Austria (RIS: official provision text in force today; OGH, VwGH, VfGH judgments) · `nl_` Netherlands (wetten.overheid.nl text search in the statute's own Dutch words, official article text in force today; rechtspraak.nl decisions by relevance) · `uk_` United Kingdom (legislation.gov.uk text search in the statute's own words, official section text with the amendments not yet in it; case law: Supreme Court, Employment Appeal Tribunal, Upper Tribunal; NOT the Court of Appeal or High Court) · `turkic_` Turkic States (active: Kyrgyzstan `kg`, CBD, NBKR, Erkin-Too legislation; Constitutional Court, EAEU Court and CBD Plenum case law; general Kyrgyz courts NOT covered) · `echr_` European Court of Human Rights (HUDOC).
The prefix is part of the meaning: `get_act` is a different operation in different jurisdictions.

CITATIONS. Results carry a `citation` field built from the official record, and a `source_url` where the source provides one; both are meant to be quoted as returned. For a Turkish statutory article, `tr_mevzuat_madde_getir` returns the article text, its heading and a ready citation in one call.

UNAVAILABLE SOURCES. When an official source cannot be reached, a tool returns an error (`error`, `error_code`) or a result marked `unavailable` / `upstream_blocked`, together with the official source page. That means the answer is missing, not that no such law or decision exists. `status` shows which jurisdictions are loaded and how much each has indexed.

INTERACTIVE VIEWS. In clients that render MCP Apps, `tr_mevzuat_madde_getir` shows its result as an article card, `tr_ictihat_ara` as a list of decisions, and `al_masasi` opens the Arthur desk (Turkish interface: legislation, case law and regulator decisions in one panel). Other clients receive the same data as text.

ENTRY POINTS. `tr_hukuk_arastirma_rehberi` maps Turkish research questions to the right tools; `tr_kurum_listesi` <TR_LISTE_EN>, and their filters.

Each section below describes one jurisdiction's sources and citation conventions."""


def _directory_excluded(name: str) -> bool:
    return name in DIRECTORY_EXCLUDED_TOOLS or any(name.startswith(p + "_") for p in DIRECTORY_EXCLUDED_PREFIXES)


def _directory_handler(name: str, handler: Callable[[Dict[str, Any]], Any]) -> Callable[[Dict[str, Any]], Any]:
    """The handler as the directory serves it: without result keys that point at /mcp-only tools."""
    drop = DIRECTORY_DROPPED_KEYS.get(name)
    if not drop:
        return handler

    def without(args: Dict[str, Any]) -> Any:
        out = handler(args)
        return {k: v for k, v in out.items() if k not in drop} if isinstance(out, dict) else out
    return without


def _directory_section(prefix: str, text: str) -> str:
    # The Turkish section opens with the citation rule as an order to Claude;
    # the directory header states the same fact as a description instead.
    if prefix == "tr":
        text = re.sub(r"(?s)^(### [^\n]*\n)MADDE ATFI KURALI:.*?\n\n", r"\1", text, count=1)
    return text


def build_directory() -> Tuple[List[Tool], str, List[Resource]]:
    """Tools, instructions and views for DIRECTORY_PATH. Call after build()."""
    # al_masaya_yaz and al_masada_basla stay off the directory: they tell Claude where to write, and
    # the directory takes no instructions. There the desk keeps the answer in the chat and the tools
    # keep their own cards (article, decision list); copies, because Tool has __slots__. al_dosya builds
    # a file handed over with al_masaya_yaz, so it has nothing to do here either.
    kart = getattr(al_arayuz, "kart_meta", None) if al_arayuz is not None else None
    tools = [Tool(t.name, t.description, t.input_schema, _directory_handler(t.name, t.handler),
                  meta=kart(t.name) if kart else t.meta, title=t.title, annotations=t.annotations,
                  dis_ust_duzey=t.dis_ust_duzey, json_metin=t.json_metin)
             for t in _tools
             if t.name not in ("status", "al_masasi", "al_masaya_yaz", "al_masada_basla", "al_dosya")
             and not _directory_excluded(t.name)]
    main_status = next(t for t in _tools if t.name == "status")
    status = Tool(
        "status", main_status.description, main_status.input_schema,
        lambda args: _status(DIRECTORY_EXCLUDED_PREFIXES, exposed=len(tools)),
    )
    annotate(status)
    tools.append(status)
    desk = next((t for t in _tools if t.name == "al_masasi"), None)
    if desk is not None:
        able = [t.name for t in tools if t.name in MASA_TOOLS]
        # Own description and schema: no pointer to another server, no hand-over sentence (those tools are not
        # here), no uzakta_kal and no required list; the directory desk never redirects to another server.
        dizin = al_arayuz.masa_araci("dizin")
        directory_desk = Tool(
            desk.name, dizin["description"], dizin["inputSchema"],
            lambda args: al_arayuz.masa_cevabi("uzak", able, DIRECTORY_MODULES, args.get("bolum"),
                                               args.get("baglayicilar")),
            meta=desk.meta)
        annotate(directory_desk)
        tools.append(directory_desk)
    sections = [_directory_section(prefix, text) for prefix, text in _instruction_parts
                if prefix not in DIRECTORY_EXCLUDED_PREFIXES]
    return tools, DIRECTORY_INSTRUCTIONS_HEADER + "\n\n" + "\n\n".join(sections), list(_resources)


# OpenAI profile header. ChatGPT reads the first 512 characters most closely, so they carry
# the desk trigger and the citation rule on their own; the rest describes the tools. Host
# neutral: no client name, no model advice (ChatGPT models are not measured yet).
OPENAI_INSTRUCTIONS_HEADER = """Arthur: legal research for lawyers in Türkiye, ten jurisdictions and the ECtHR behind one endpoint. If the user says "Arthur Masası'nı aç", "masayı aç" or names a desk module, call al_masasi. Before writing any Turkish statutory article, fetch it with tr_mevzuat_madde_getir and quote its `citation` verbatim; never cite from memory. If a source cannot be reached, write "UYARI: veri çekilemedi, teyidiniz gerekli: <official source URL>" and do not fill the gap.

DESK. <ILK_ARAC> Then research and deliver the full answer with al_masaya_yaz; then write a two or three sentence summary in the chat and say the full answer is on the desk (if al_masaya_yaz fails, write the full answer in the chat). The desk checks the article citations of the answer against the official text itself. If the user asks for a file (Word, Excel, CSV), put its content in the dosyalar field of al_masaya_yaz: the desk offers it for download; do not also build it with code execution.

TOOL PREFIXES. Each tool name starts with the jurisdiction or source it answers for:
`tr_` Türkiye (case law, legislation, Constitutional Court, Official Gazette, <TR_KURUM_EN>, a local semantic archive) · `fr_` France · `de_` Germany (case law only; no statute text tool: quote a German statutory provision from the official text at https://www.gesetze-im-internet.de/, or https://dejure.org/ when that site cannot be reached; never from memory) · `us_` United States (Federal Register and United States Code: search in the source's own words, then the full text of the best two or three hits, with the date of the text; case law not checked) · `tkgm_` Turkish land registry (parcel by province, district, neighbourhood, block and parcel; the first live call returns a consent card) · `hesap_` Turkish fee, interest, execution payoff and e-SMM receipt calculators (the code computes; quote the freshness line as returned) · `it_` Italy · `ch_` Switzerland (Fedlex official article text, OpenCaseLaw case law) · `at_` Austria (RIS: official provision text in force today; OGH, VwGH, VfGH judgments) · `nl_` Netherlands (wetten.overheid.nl text search in the statute's own Dutch words, official article text in force today; rechtspraak.nl decisions by relevance) · `uk_` United Kingdom (legislation.gov.uk text search in the statute's own words, official section text with the amendments not yet in it; case law: Supreme Court, Employment Appeal Tribunal, Upper Tribunal; NOT the Court of Appeal or High Court) · `turkic_` Turkic States (active: Kyrgyzstan `kg`, CBD, NBKR, Erkin-Too legislation; Constitutional Court, EAEU Court and CBD Plenum case law; general Kyrgyz courts NOT covered) · `echr_` European Court of Human Rights (HUDOC).
The prefix is part of the meaning: `get_act` is a different operation in different jurisdictions.

UNAVAILABLE SOURCES. An error (`error`, `error_code`) or a result marked `unavailable` / `upstream_blocked` means the answer is missing, not that no such law or decision exists. `status` shows which jurisdictions are loaded.

ENTRY POINTS. `tr_hukuk_arastirma_rehberi` maps Turkish research questions to the right tools; `tr_kurum_listesi` <TR_LISTE_EN>, and their filters.

Each section below describes one jurisdiction's sources and citation conventions."""
# T007 (25.11.2026): the first call rule is one sentence everywhere; its English form lives in arayuz/al_arayuz.py
# (copied from arthurlegal-app4all, tested there). Without arayuz/ the profile keeps a plain fallback.
OPENAI_INSTRUCTIONS_HEADER = OPENAI_INSTRUCTIONS_HEADER.replace("<ILK_ARAC>", getattr(
    al_arayuz, "ILK_ARAC_KURALI_EN", None) or ("Once al_masasi has opened the desk in this chat, al_masada_basla is "
                                               "your first tool call on every user message."))

OPENAI_MODULES = dict(REMOTE_MODULES)


def _openai_schema(name: str, schema: Dict[str, Any]) -> Dict[str, Any]:
    drop = OPENAI_STRIPPED_INPUTS.get(name)
    if not drop:
        return schema
    out = json.loads(json.dumps(schema))
    for key in drop:
        (out.get("properties") or {}).pop(key, None)
    if isinstance(out.get("required"), list):
        out["required"] = [r for r in out["required"] if r not in drop]
    return out


def _openai_handler(name: str, handler: Callable[[Dict[str, Any]], Any]) -> Callable[[Dict[str, Any]], Any]:
    handler = _directory_handler(name, handler)   # the gazette reader drops its pointer to the annex tool
    drop = OPENAI_STRIPPED_INPUTS.get(name)
    if not drop:
        return handler

    def without(args: Dict[str, Any]) -> Any:
        return handler({k: v for k, v in (args or {}).items() if k not in drop})
    return without


def build_openai() -> Tuple[List[Tool], str, List[Resource]]:
    """Tools, instructions and views for OPENAI_PATH. Call after build()."""
    # The copies carry no view: in ChatGPT only the desk and the hand-over open it. al_dosya keeps its own meta,
    # which hides it from the model and leaves it to the desk (ChatGPT reads _meta.ui.visibility).
    tools = [Tool(t.name, t.description, _openai_schema(t.name, t.input_schema), _openai_handler(t.name, t.handler),
                  meta=t.meta if t.name == "al_dosya" else None, title=t.title, annotations=t.annotations,
                  dis_ust_duzey=t.dis_ust_duzey, json_metin=t.json_metin)
             for t in _tools
             if t.name not in ("status", "al_masasi", "al_masaya_yaz", "al_masada_basla")
             and t.name not in OPENAI_EXCLUDED_TOOLS]
    main_status = next(t for t in _tools if t.name == "status")
    status = Tool("status", main_status.description, main_status.input_schema,
                  lambda args: _status((), exposed=len(tools)))
    annotate(status)
    tools.append(status)
    views: List[Resource] = []
    web = getattr(al_arayuz, "CHATGPT_WEB", None) if al_arayuz is not None else None
    if web is not None and any(t.name == "al_masasi" for t in _tools):
        able = ([t.name for t in tools if t.name in MASA_TOOLS] + ["al_masaya_yaz", "al_masada_basla"]
                + [t.name for t in tools if t.name == "al_dosya"])

        def desk_state(args: Dict[str, Any]) -> Dict[str, Any]:
            return al_arayuz.masa_cevabi("uzak", able, OPENAI_MODULES, args.get("bolum"), args.get("baglayicilar"),
                                         dil=args.get("dil"), ev=web)
        tanim = al_arayuz.masa_araci("openai")
        tools.append(Tool(tanim["name"], tanim["description"], tanim["inputSchema"], desk_state,
                          meta=al_arayuz.arac_meta("al_masasi", web)))

        def hand_over(args: Dict[str, Any]) -> Dict[str, Any]:
            try:
                return al_arayuz.teslim_cevabi(args, desk_state({}))
            except al_arayuz.TeslimHatasi as exc:
                raise McpError(str(exc)) from None
        # 24.11.2026 kullanıcı kararı ("Şimdi ChatGPT'ye de ekle"): Claude'daki uzak uç gibi ChatGPT'de de bu iki araç
        # bilgisayardaki Arthur'un (arthurlegal-yerel) aynı adlı aracını önce kullandırır.
        tanim = al_arayuz.teslim_araci("uzak")
        tools.append(Tool(tanim["name"], tanim["description"], tanim["inputSchema"], hand_over,
                          meta=al_arayuz.arac_meta("al_masaya_yaz", web)))

        def start(args: Dict[str, Any]) -> Dict[str, Any]:
            try:
                return al_arayuz.baslangic_cevabi(args, desk_state({}))
            except al_arayuz.TeslimHatasi as exc:
                raise McpError(str(exc)) from None
        tanim = al_arayuz.baslangic_araci("uzak")
        tanim["inputSchema"]["properties"].pop("model", None)   # ChatGPT models are not measured (K7)
        tools.append(Tool(tanim["name"], tanim["description"], tanim["inputSchema"], start,
                          meta=al_arayuz.arac_meta("al_masada_basla", web)))
        for t in tools[-3:]:
            annotate(t)
        for k in al_arayuz.kaynaklar(OPENAI_DOMAIN):
            views.append(Resource(k["uri"], k["name"], k["text"], mime_type=k["mimeType"],
                                  description=k["description"], meta=k["_meta"]))
    sections = [_directory_section(prefix, text) for prefix, text in _instruction_parts]
    return tools, OPENAI_INSTRUCTIONS_HEADER + "\n\n" + "\n\n".join(sections), views


if __name__ == "__main__":
    build()
    _warm_resident()
    _warm_epdk()
    text = INSTRUCTIONS_HEADER + "\n\n" + "\n\n".join(_instructions)
    directory_tools, directory_text, directory_views = build_directory()
    sys.stderr.write("arthurlegal-mcp: %d backend, %d araç (%s: %d)"
                     % (len(_loaded), len(_tools), DIRECTORY_PATH, len(directory_tools)))
    if _failed:
        sys.stderr.write(" (%d backend yüklenemedi: %s)"
                         % (len(_failed), ", ".join(f["prefix"] for f in _failed)))
    sys.stderr.write("\n")
    # T107 (A165): kimliksiz kullanım sayacı (sayac.py). Yalnız canlı uygulamada, SAYAC_URL ve SAYAC_ANAHTARI
    # ile açılır; kapalıyken üç uç düz Dispatcher'dır ve run'a ek argüman gitmez: davranış bugünküyle aynı.
    import sayac
    sayim = sayac.ortamdan()
    directory = (sayim.dispatcher("dizin") if sayim else Dispatcher)(
        directory_tools, name="arthurlegal-mcp", version=__version__,
        instructions=directory_text, resources=directory_views)
    openai_tools, openai_text, openai_views = build_openai()
    sys.stderr.write("arthurlegal-mcp: %s: %d araç\n" % (OPENAI_PATH, len(openai_tools)))
    openai = (sayim.dispatcher("openai") if sayim else Dispatcher)(
        openai_tools, name="arthurlegal-mcp", version=__version__,
        instructions=openai_text, resources=openai_views)
    routes = {DIRECTORY_PATH: directory, OPENAI_PATH: openai}
    # Denetim logu yalnız ayrı test uygulamasında açılır (README: "Denetim logu"). AUDIT_LOG=1
    # değilken bu blok hiç çalışmaz: araçlar sarılmaz, yanıtlar aynı
    # kalır. Canlı uygulamada AUDIT_LOG=1 yok sayılır. Açıkken dizin yolu sunulmaz: oradaki
    # araçlar sarılmaz, çağrıları kayda girmezdi.
    if os.environ.get("AUDIT_LOG") == "1":
        import denetim
        if denetim.canli_uygulamada():
            sys.stderr.write("arthurlegal-mcp: AUDIT_LOG=1 canlı uygulamada yok sayıldı "
                             "(FLY_APP_NAME=%s); denetim logu KAPALI\n" % denetim.CANLI_UYGULAMA)
        else:
            _tools[:] = denetim.etkinlestir(_tools, denetim.arka_uc_surumleri(_loaded), __version__)
            routes = {}
            sys.stderr.write("arthurlegal-mcp: denetim logu AÇIK (AUDIT_LOG=1)\n")
            sys.stderr.write("arthurlegal-mcp: %s sunulmuyor (denetim logu açıkken yalnız /mcp)\n"
                             % DIRECTORY_PATH)
    sayim_ek = {}
    if sayim is not None:
        sayim.baslat()
        sayim_ek = {"dispatcher_sinifi": sayim.dispatcher("mcp")}
        sys.stderr.write("arthurlegal-mcp: kullanım sayacı açık (günlük toplamlar, %d dk'da bir %s)\n"
                         % (sayac.ARALIK_SN // 60, sayim.url))
    run(_tools, name="arthurlegal-mcp", version=__version__, instructions=text,
        resources=_resources, routes=routes, **sayim_ek)
