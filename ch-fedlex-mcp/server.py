#!/usr/bin/env python3
"""ch-fedlex-mcp: Swiss federal statutes (Fedlex, official text) and court decisions (OpenCaseLaw) over MCP. No auth, stdlib only.

    python server.py                                 # stdio
    python server.py --transport http --port 8072    # http://127.0.0.1:8072/mcp

Live, no index: each call is one or two requests (Fedlex SPARQL and file store, or the OpenCaseLaw REST API),
through the shared source limit. See fedlex.py, opencaselaw.py and README.md.
"""
from __future__ import annotations

from typing import Any, Dict

from fedlex import SPARQL_URL, STATUS, UYARI_DILLER, FedlexClient, FedlexHatasi, __version__
from opencaselaw import API as OCL_API
from opencaselaw import UYARI_DILLER as OCL_UYARI
from opencaselaw import OpenCaseLawClient
from mcpcore import McpError, Tool, run

_client = FedlexClient()
_ocl = OpenCaseLawClient()

INSTRUCTIONS = """Swiss federal law: statutes from Fedlex, the publication platform of the Federal Chancellery
(official), and court decisions from OpenCaseLaw (open data copy, not official). No key.

WORKFLOW FOR A QUESTION. (1) Find the provision: `search_articles` with two or three German (or French, Italian)
legal terms searches the text of every federal article; `search_laws` finds an act by title, abbreviation or SR
number. (2) Read it: `get_article` with the SR number and article number returns the OFFICIAL text from Fedlex.
(3) Find case law: `search_decisions` (Federal Supreme Court `court="bger"`, Federal Administrative Court
`bvger`, cantonal courts), then `get_decision` for the full text.

VERSION IN FORCE. `get_article` reads the consolidated version in force today: the latest whose date of
application is not after today (or after `as_of`). Fedlex also lists announced future versions; they are NOT
the law yet. When `upcoming_versions` is present, say that the text changes on that date. Quote `citation`
with its `Fassung vom` date.

CASE LAW SOURCE. Decisions come from OpenCaseLaw (CC0 open data), not from the court: www.bger.ch answers
automated requests with a security wall, which Arthur does not pass. Every decision carries `source_url` (the
court's own page) and `kaynak_notu`; tell the lawyer to check the court page before citing. Quote
`citation_string_de` (or _fr, _it) verbatim; never build a docket number yourself.

LANGUAGE. German, French and Italian are official and equally authentic; English titles are informational
translations. An SR number (220, 235.1, 0.101) works in any language.

FAILURE. If a source cannot be reached the answer carries `uyari` (Turkish) and `uyari_diller` (TR, AZ, EN):
write that line and do not fill the gap."""

_TR_AZ_ARA = ("TR: İsviçre federal mevzuatında başlık ya da SR numarasıyla arar; künye ve resmî bağlantı verir, "
              "metin vermez. AZ: İsveçrə federal qanunvericiliyində başlıq və ya SR nömrəsi ilə axtarır; "
              "rekvizitlər və rəsmi keçid verir, mətn vermir.")
_TR_AZ_GETIR = ("TR: Bir İsviçre federal metninin künyesi, yürürlüğü, tarihli sürümleri (ileri tarihliler dahil) "
                "ve resmî bağlantısı; madde metni yok. AZ: İsveçrə federal aktının rekvizitləri, qüvvəsi, tarixli "
                "versiyaları (gələcək tarixlilər daxil) və rəsmi keçidi; maddə mətni yoxdur.")

_TR_AZ_MADDE = ("TR: İsviçre federal kanununun bir maddesinin resmî metni (Fedlex), bugün yürürlükteki sürüm; ileri "
                "tarihli sürüm kullanılmaz, ayrıca listelenir. AZ: İsveçrə federal qanununun bir maddəsinin rəsmi "
                "mətni (Fedlex), bu gün qüvvədə olan versiya; gələcək tarixli versiya istifadə edilmir.")
_TR_AZ_MADDE_ARA = ("TR: İsviçre federal kanun maddelerinin metninde arar; metni ch_get_article ile okuyun. AZ: "
                    "İsveçrə federal qanun maddələrinin mətnində axtarır; mətni ch_get_article ilə oxuyun.")
_TR_AZ_KARAR_ARA = ("TR: İsviçre mahkeme kararlarında tam metin arama (Federal Mahkeme, kanton mahkemeleri); kaynak "
                    "OpenCaseLaw açık verisi, resmî yayın değil. AZ: İsveçrə məhkəmə qərarlarında tam mətn axtarışı; "
                    "mənbə OpenCaseLaw açıq məlumatı, rəsmi nəşr deyil.")
_TR_AZ_KARAR = ("TR: Bir İsviçre mahkeme kararının tam metni ve mahkemenin kendi bağlantısı; kaynak OpenCaseLaw. "
                "AZ: Bir İsveçrə məhkəmə qərarının tam mətni və məhkəmənin öz keçidi; mənbə OpenCaseLaw.")

TOOLS = [
    Tool(
        "search_laws",
        "Search the Swiss Classified Compilation (SR) on Fedlex by words of the title, the abbreviation "
        "(OR, ZGB, DSG) or the SR number (220, 235.1, 0.101). Returns SR number, official title, "
        "abbreviation, in force status, entry into force, ELI and the official Fedlex link, best match "
        "first. Titles only; to search the text of the articles use ch_search_articles, to read one use "
        "ch_get_article. " + _TR_AZ_ARA,
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Title words, abbreviation or SR number."},
                "language": {"type": "string", "enum": ["de", "fr", "it", "rm", "en"], "default": "de",
                             "description": "Language of the titles searched and returned."},
                "in_force_only": {"type": "boolean", "default": True,
                                  "description": "Only acts Fedlex marks as in force."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10},
            },
            "required": ["query"],
        },
        lambda a: _call(lambda: _client.search_laws(a.get("query", ""), a.get("language", "de"),
                                                    a.get("in_force_only", True), a.get("limit", 10))),
    ),
    Tool(
        "get_law",
        "One Swiss federal act by SR number or ELI: titles in all languages, abbreviation, in force status, "
        "dates, basic act, the version in force today, earlier versions and announced future versions, each "
        "with its official Fedlex link, and a citation built from Fedlex fields. For the text of an article "
        "use ch_get_article. " + _TR_AZ_GETIR,
        {
            "type": "object",
            "properties": {
                "sr_number": {"type": "string", "description": "SR number, e.g. 220 (Code of Obligations)."},
                "eli": {"type": "string",
                        "description": "Or the ELI, e.g. https://fedlex.data.admin.ch/eli/cc/27/317_321_377"},
                "language": {"type": "string", "enum": ["de", "fr", "it", "rm", "en"], "default": "de"},
            },
        },
        lambda a: _call(lambda: _client.get_law(a.get("sr_number", ""), a.get("eli", ""), a.get("language", "de"))),
    ),
    Tool(
        "get_article",
        "The OFFICIAL text of one article of a Swiss federal act from Fedlex, in the consolidated version in "
        "force today (or on `as_of`): announced future versions are not used, and are listed in "
        "`upcoming_versions`. Give the SR number (220 = Code of Obligations OR, 210 = Civil Code ZGB, "
        "311.0 = Criminal Code StGB) and the article (41, 201, 6a). Returns text, version date, official link "
        "and a citation with the version date. " + _TR_AZ_MADDE,
        {
            "type": "object",
            "properties": {
                "sr_number": {"type": "string", "description": "SR number, e.g. 220."},
                "article": {"type": "string", "description": "Article number, e.g. 41, 201, 6a."},
                "language": {"type": "string", "enum": ["de", "fr", "it", "rm"], "default": "de"},
                "as_of": {"type": "string", "description": "Optional YYYY-MM-DD: the version in force on that day."},
            },
            "required": ["sr_number", "article"],
        },
        lambda a: _call(lambda: _client.get_article(a.get("sr_number", ""), a.get("article", ""),
                                                    a.get("language", "de"), a.get("as_of", ""))),
    ),
    Tool(
        "search_articles",
        "Search the TEXT of Swiss federal statute articles (all federal acts) with two or three legal terms in "
        "German, French or Italian, e.g. 'Mängelrüge Kauf', 'résiliation bail'. Returns SR number, abbreviation, "
        "article number and a snippet; read the official text with ch_get_article. Search by OpenCaseLaw "
        "(open data). " + _TR_AZ_MADDE_ARA,
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Two or three legal terms; quotes for a phrase."},
                "language": {"type": "string", "enum": ["de", "fr", "it"],
                             "description": "Optional: search one official language only."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10},
            },
            "required": ["query"],
        },
        lambda a: _ocl_call(lambda: _ocl.search_articles(a.get("query", ""), a.get("language", ""),
                                                          a.get("limit", 10))),
    ),
    Tool(
        "search_decisions",
        "Full-text search of Swiss court decisions: Federal Supreme Court (court='bger'), Federal Administrative "
        "Court ('bvger'), Federal Criminal Court ('bstger') and cantonal courts, best match first. Keywords, "
        "\"phrases\", AND/OR/NOT. Returns docket, date, court, regeste, cited statutes, a ready citation and the "
        "court's own link. Source OpenCaseLaw (open data, not the official publication). " + _TR_AZ_KARAR_ARA,
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Legal terms in German, French or Italian."},
                "court": {"type": "string", "description": "Optional court code: bger, bvger, bstger, zh_obergericht ..."},
                "language": {"type": "string", "enum": ["de", "fr", "it"]},
                "date_from": {"type": "string", "description": "YYYY-MM-DD"},
                "date_to": {"type": "string", "description": "YYYY-MM-DD"},
                "leading_only": {"type": "boolean", "default": False,
                                 "description": "Only Federal Supreme Court rulings marked for the official BGE collection."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10},
            },
            "required": ["query"],
        },
        lambda a: _ocl_call(lambda: _ocl.search_decisions(
            a.get("query", ""), a.get("court", ""), a.get("language", ""), a.get("date_from", ""),
            a.get("date_to", ""), bool(a.get("leading_only", False)), a.get("limit", 10))),
    ),
    Tool(
        "get_decision",
        "Full text of one Swiss court decision by decision_id from ch_search_decisions (bger_4A_399_2018) or "
        "docket number (4A_399/2018), with citation strings, cited statutes and the court's own link. Source "
        "OpenCaseLaw (open data, not the official publication). " + _TR_AZ_KARAR,
        {
            "type": "object",
            "properties": {
                "decision_id": {"type": "string"},
                "max_chars": {"type": "integer", "minimum": 2000, "maximum": 200000, "default": 60000},
            },
            "required": ["decision_id"],
        },
        lambda a: _ocl_call(lambda: _ocl.get_decision(a.get("decision_id", ""), a.get("max_chars", 60000))),
    ),
    Tool(
        "server_status",
        "Version and upstream of the Fedlex backend.",
        {"type": "object", "properties": {}},
        lambda a: {"server": "ch-fedlex-mcp", "version": __version__, "upstream": SPARQL_URL, "auth": "none",
                   "index": "none: Fedlex and OpenCaseLaw are queried live",
                   "case_law_upstream": OCL_API, "status_labels": STATUS},
    ),
]


def _call(fn) -> Any:
    try:
        return fn()
    except FedlexHatasi as exc:
        if exc.kod == "BAD_REQUEST":
            raise McpError(str(exc)) from exc
        return hata(exc)


def _ocl_call(fn) -> Any:
    try:
        return fn()
    except FedlexHatasi as exc:
        if exc.kod == "BAD_REQUEST":
            raise McpError(str(exc)) from exc
        return {"error": str(exc), "error_code": exc.kod, "unavailable": exc.kod != "NOT_FOUND",
                "uyari": OCL_UYARI["tr"], "uyari_diller": dict(OCL_UYARI), "source_url": "https://www.bger.ch/"}


def hata(exc: FedlexHatasi) -> Dict[str, Any]:
    return {"error": str(exc), "error_code": exc.kod, "unavailable": True,
            "uyari": UYARI_DILLER["tr"], "uyari_diller": dict(UYARI_DILLER),
            "source_url": "https://www.fedlex.admin.ch/"}


if __name__ == "__main__":
    run(TOOLS, name="ch-fedlex-mcp", version=__version__, instructions=INSTRUCTIONS)
