#!/usr/bin/env python3
"""us-federal-mcp: United States federal regulation (Federal Register, eCFR) over MCP. No auth, stdlib only.

    python server.py                                 # stdio
    python server.py --transport http --port 8073    # http://127.0.0.1:8073/mcp

Live, no index: each call is one request to an official API of the Office of the Federal Register, through
the shared source limit. Full texts are not read (access page, robots.txt); the answer gives the official
links. See usfed.py and README.md.
"""
from __future__ import annotations

from typing import Any, Dict

from mcpcore import McpError, Tool, run
from usfed import ECFR_API, FR_API, FR_TYPES, UsClient, UsHatasi, __version__, uyari

_client = UsClient()

INSTRUCTIONS = """United States federal regulation from two official APIs of the Office of the Federal
Register (National Archives) and the Government Publishing Office. No key.

FEDERAL REGISTER (`search_federal_register`, `get_federal_register_document`): the daily journal of rules,
proposed rules, notices and presidential documents. Each document carries its own `citation` (e.g.
91 FR 75462), `document_number`, publication and effective dates, agencies, abstract, the CFR parts it
touches, the official document page and the govinfo PDF. The full text is not served: read it at `url` or
`pdf_url`. A proposed rule is not law; say so when you cite one.

eCFR (`search_cfr`, `cfr_section_history`): the Code of Federal Regulations compiled with its amendments. You
get the section citation (12 CFR 1026.1), headings, a short excerpt, the dates of every version and the
official link; not the section text (robots.txt). Before citing, check the version date and later Federal
Register amendments. For a past transaction use the version dated before it (`cfr_section_history`,
`versions[].url`).

NOT HERE: statutes (United States Code), bills (Congress.gov) and case law. govinfo and Congress.gov require
an api.data.gov key, which Arthur does not hold; CourtListener is a third party service with its own account.
Say that these were not checked.

If a source cannot be reached the answer carries `uyari` (Turkish) and `uyari_diller` (TR, AZ, EN): write that
line and do not fill the gap."""

_FR_ARA = ("TR: ABD Federal Register'da (kural, kural taslağı, duyuru) arar; künye, özet ve resmî bağlantı. "
           "AZ: ABŞ Federal Register-də (qayda, qayda layihəsi, bildiriş) axtarır; rekvizitlər, xülasə və rəsmi keçid.")
_FR_GETIR = ("TR: Bir Federal Register belgesinin künyesi, tarihleri, özeti ve resmî bağlantıları; tam metin yok. "
             "AZ: Federal Register sənədinin rekvizitləri, tarixləri, xülasəsi və rəsmi keçidləri; tam mətn yoxdur.")
_CFR_ARA = ("TR: ABD federal düzenlemelerinde (eCFR) arar; bölüm atfı, başlık, kısa alıntı ve resmî bağlantı. "
            "AZ: ABŞ federal tənzimləmələrində (eCFR) axtarır; bölmə istinadı, başlıq, qısa çıxarış və rəsmi keçid.")
_CFR_TARIH = ("TR: Bir CFR bölümünün ya da kısmının tarihli sürümleri ve her tarihin resmî bağlantısı. "
              "AZ: CFR bölməsinin və ya hissəsinin tarixli versiyaları və hər tarixin rəsmi keçidi.")

TOOLS = [
    Tool(
        "search_federal_register",
        "Search the United States Federal Register (rules, proposed rules, notices, presidential documents) "
        "through its official API. Returns document number, Federal Register citation, title, type, "
        "publication and effective dates, agencies, abstract, the CFR parts touched, the official document page "
        "and the govinfo PDF, most relevant first. " + _FR_ARA,
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Words to search in Federal Register documents."},
                "document_type": {"type": "string", "enum": sorted(FR_TYPES),
                                  "description": "Only this type of document."},
                "date_from": {"type": "string", "description": "Published on or after, YYYY-MM-DD."},
                "date_to": {"type": "string", "description": "Published on or before, YYYY-MM-DD."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10},
            },
            "required": ["query"],
        },
        lambda a: _call(lambda: _client.search_federal_register(
            a.get("query", ""), a.get("document_type", ""), a.get("date_from", ""), a.get("date_to", ""),
            a.get("limit", 10))),
    ),
    Tool(
        "get_federal_register_document",
        "One Federal Register document by its document number (e.g. 2026-23762): citation, title, type, action, "
        "dates, comment deadline, agencies, docket and RIN, full abstract, CFR parts touched, the official "
        "document page and the govinfo PDF. The full text is not served; read it at `url` or `pdf_url`. "
        + _FR_GETIR,
        {
            "type": "object",
            "properties": {"document_number": {"type": "string", "description": "e.g. 2026-23762"}},
            "required": ["document_number"],
        },
        lambda a: _call(lambda: _client.get_federal_register_document(a.get("document_number", ""))),
    ),
    Tool(
        "search_cfr",
        "Search the Code of Federal Regulations as amended (eCFR) through its official API. "
        "Returns the citation (e.g. 12 CFR 1026.1), section and part headings, the issuing agency, a short "
        "excerpt, the dates of the version and the official eCFR link. Not the section text. " + _CFR_ARA,
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Words to search in the CFR."},
                "title": {"type": "integer", "minimum": 1, "maximum": 50,
                          "description": "Only this CFR title (e.g. 12 Banks and Banking)."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10},
            },
            "required": ["query"],
        },
        lambda a: _call(lambda: _client.search_cfr(a.get("query", ""), a.get("title"), a.get("limit", 10))),
    ),
    Tool(
        "cfr_section_history",
        "Every dated version of one CFR section or part in the eCFR (date, amendment and issue dates, whether "
        "the change was substantive or a removal), each with its official link to the text on that date, and "
        "the link to the current text. Use it to find the rule in force on a past date. " + _CFR_TARIH,
        {
            "type": "object",
            "properties": {
                "title": {"type": "integer", "minimum": 1, "maximum": 50, "description": "CFR title, e.g. 12."},
                "section": {"type": "string", "description": "Section, e.g. 1026.1."},
                "part": {"type": "string", "description": "Or a whole part, e.g. 1026."},
            },
            "required": ["title"],
        },
        lambda a: _call(lambda: _client.cfr_history(a.get("title"), a.get("section", ""), a.get("part", ""))),
    ),
    Tool(
        "server_status",
        "Version and upstreams of the United States federal regulation backend.",
        {"type": "object", "properties": {}},
        lambda a: {"server": "us-federal-mcp", "version": __version__, "upstream": [FR_API, ECFR_API],
                   "auth": "none", "index": "none: both APIs are queried live"},
    ),
]


def _call(fn) -> Any:
    try:
        return fn()
    except UsHatasi as exc:
        if exc.kod == "BAD_REQUEST":
            raise McpError(str(exc)) from exc
        return hata(exc)


def hata(exc: UsHatasi) -> Dict[str, Any]:
    out = {"error": str(exc), "error_code": exc.kod, "unavailable": True}
    out.update(uyari(exc.host or "www.federalregister.gov"))
    return out


if __name__ == "__main__":
    run(TOOLS, name="us-federal-mcp", version=__version__, instructions=INSTRUCTIONS)
