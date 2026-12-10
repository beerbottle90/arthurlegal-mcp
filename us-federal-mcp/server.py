#!/usr/bin/env python3
"""us-federal-mcp: United States federal law (Federal Register, CFR, United States Code) over MCP. Stdlib only.

    python server.py                                 # stdio
    python server.py --transport http --port 8073    # http://127.0.0.1:8073/mcp

Live, no index: a search returns the relevant documents or sections, a get reads one full text from an official
source (Federal Register API, eCFR, govinfo), each request through the shared source limit. See usfed.py.
"""
from __future__ import annotations

import os
from typing import Any, Dict

from mcpcore import McpError, Tool, run
from usfed import (ECFR_API, EN_COK_KARAKTER, FR_API, FR_TYPES, GOVINFO, GOVINFO_KEY_ENV, GOVINFO_SEARCH,
                   VARSAYILAN_KARAKTER, UsClient, UsHatasi, __version__, uyari)

_client = UsClient()

INSTRUCTIONS = """United States federal law from official sources: the Federal Register and the eCFR (Office of
the Federal Register) and govinfo (Government Publishing Office).

HOW TO ANSWER A QUESTION. These searches match the words of the texts and their headings, not the meaning of
the question: search in the source's own words, three to six of them. Use the vocabulary of the statute or rule:
its section heading words, terms of art ("under color of law", "deprivation of rights", "safe harbor", "late
payment fee") and the agency's own spelling ("non-compete", with the hyphen), not the question's paraphrase. Run
the search that fits: rules and notices (`search_federal_register`), regulations (`search_cfr`), statutes
(`search_uscode`). Read the headings of the hits before choosing. If no heading answers the question, search again
with a second and a third phrasing (another term of art, a spelling variant, the agency's name, the citation if you
know one) before you say nothing was found. Then read the full text of the two or three most relevant results with
the matching get tool (`get_federal_register_document`, `get_cfr_section`, `get_uscode_section`) and answer only
from those texts. Quote the citation and the date of the text as the tool gives them. Long texts come in windows:
continue with `offset` = `next_offset`.

FEDERAL REGISTER: the daily journal of rules, proposed rules, notices and presidential documents. The get tool
returns the document's citation (e.g. 91 FR 75462), dates, agencies, abstract and its full text (govinfo HTML
edition). A proposed rule is not law, and a later rule may have removed an earlier one: say so when you cite.

CFR: `search_cfr` returns one row per section, the current version first. `get_cfr_section` returns the section
text from the eCFR (the CFR compiled with its amendments) with `text_date`; give `date` for the text in force on a
past date (dates of each version: `cfr_section_history`). If the eCFR does not answer, the same call returns the
annual CFR edition from govinfo with `edition_date` and `baski_uyarisi` (TR, AZ, EN): write that warning.

UNITED STATES CODE: `search_uscode` searches the Code on govinfo; if it answers `NO_KEY`, fetch the section you
know by citation with `get_uscode_section`. The text is the latest annual edition (`edition`, `current_through`);
write `baski_uyarisi`, because later laws may have changed it.

COURTS: a court may have vacated or stayed a rule, or held a statute invalid, while the Federal Register, CFR,
eCFR or Code text stays unchanged. This backend does not check case law: say in the answer that case law was not
checked by this tool (the get tools carry this as the `ICTIHAT` note in TR, AZ, EN).

NOT HERE: bills (Congress.gov) and case law. Say that these were not checked.

If a source cannot be reached, or stops on a refusal, the answer carries `uyari` (Turkish) and `uyari_diller`
(TR, AZ, EN): write that line and do not fill the gap."""

# T105 (A150, 10.12.2026): the Arthur gateway lists no CFR tool; it uses this text instead of INSTRUCTIONS.
INSTRUCTIONS_NO_CFR = (
    INSTRUCTIONS
    .replace("the Federal Register and the eCFR (Office of\nthe Federal Register)",
             "the Federal Register (Office of the Federal\nRegister)")
    .replace("rules and notices (`search_federal_register`), regulations (`search_cfr`), statutes\n(`search_uscode`)",
             "rules and notices (`search_federal_register`), statutes (`search_uscode`)")
    .replace("(`get_federal_register_document`, `get_cfr_section`, `get_uscode_section`)",
             "(`get_federal_register_document`, `get_uscode_section`)")
    .replace(INSTRUCTIONS[INSTRUCTIONS.index("CFR: `search_cfr`"):INSTRUCTIONS.index("UNITED STATES CODE:")],
             "NOT LISTED HERE: the Code of Federal Regulations (CFR). Say that regulations were not checked and give "
             "https://www.ecfr.gov/ for the lawyer to verify.\n\n")
)
assert "search_cfr" not in INSTRUCTIONS_NO_CFR and "get_cfr_section" not in INSTRUCTIONS_NO_CFR

_FR_ARA = ("TR: ABD Federal Register'da (kural, kural taslağı, duyuru) kurumun kendi terimleriyle arar; künye, "
           "özet ve resmî bağlantı, en ilgili önce. Hiçbir başlık cevap vermezse ikinci ve üçüncü ifadeyle yeniden "
           "arayın. AZ: ABŞ Federal Register-də (qayda, qayda layihəsi, bildiriş) qurumun öz terminləri ilə "
           "axtarır; rekvizitlər, xülasə və rəsmi keçid, ən uyğun əvvəl. Heç bir başlıq cavab vermirsə ikinci və "
           "üçüncü ifadə ilə yenidən axtarın.")
_FR_GETIR = ("TR: Bir Federal Register belgesinin künyesi, tarihleri, özeti ve tam metni (govinfo). "
             "AZ: Federal Register sənədinin rekvizitləri, tarixləri, xülasəsi və tam mətni (govinfo).")
_CFR_ARA = ("TR: ABD federal düzenlemelerinde (eCFR) düzenlemenin kendi terimleriyle arar; bölüm başına tek "
            "satır, güncel sürüm, kısa alıntı. Hiçbir başlık cevap vermezse ikinci ve üçüncü ifadeyle yeniden arayın. "
            "AZ: ABŞ federal tənzimləmələrində (eCFR) tənzimləmənin öz terminləri ilə axtarır; hər bölmə üçün bir "
            "sətir, cari versiya, qısa çıxarış. Heç bir başlıq cavab vermirsə ikinci və üçüncü ifadə ilə yenidən "
            "axtarın.")
_CFR_GETIR = ("TR: Bir CFR bölümünün tam metni, eCFR'den metin tarihiyle; geçmiş tarih verilebilir; eCFR cevap "
              "vermezse yıllık baskı ve uyarı. AZ: CFR bölməsinin tam mətni, eCFR-dən mətn tarixi ilə; keçmiş tarix "
              "verilə bilər; eCFR cavab verməsə illik nəşr və xəbərdarlıq.")
_CFR_TARIH = ("TR: Bir CFR bölümünün ya da kısmının tarihli sürümleri; o tarihteki metin için us_get_cfr_section. "
              "AZ: CFR bölməsinin və ya hissəsinin tarixli versiyaları; həmin tarixdəki mətn üçün us_get_cfr_section.")
_USC_ARA = ("TR: United States Code'da (ABD federal kanunları) kanunun kendi terimleriyle arar (bölüm başlığı "
            "sözcükleri, yerleşik terimler); bölüm atfı, başlık, baskı yılı. Hiçbir başlık cevap vermezse ikinci ve "
            "üçüncü ifadeyle yeniden arayın. AZ: United States Code-da (ABŞ federal qanunları) qanunun öz terminləri "
            "ilə axtarır (bölmə başlığının sözləri, sabit terminlər); bölmə istinadı, başlıq, nəşr ili. Heç bir "
            "başlıq cavab vermirsə ikinci və üçüncü ifadə ilə yenidən axtarın.")
_USC_GETIR = ("TR: Bir United States Code bölümünün tam metni, baskı yılı ve uyarısıyla. "
              "AZ: United States Code bölməsinin tam mətni, nəşr ili və xəbərdarlığı ilə.")

_SAYFA = {
    "offset": {"type": "integer", "minimum": 0, "default": 0,
               "description": "Character offset of the text window; use next_offset."},
    "max_chars": {"type": "integer", "minimum": 1000, "maximum": EN_COK_KARAKTER, "default": VARSAYILAN_KARAKTER,
                  "description": "Characters of text in this answer."},
}

TOOLS = [
    Tool(
        "search_federal_register",
        "Search the United States Federal Register (rules, proposed rules, notices, presidential documents) "
        "through its official API. Search in the agency's own words (three to six: the rule's name and terms of "
        "art, e.g. non-compete clause rule), not the question's paraphrase; read the titles of the hits and, if "
        "none answers, search again with a second and a third phrasing. Returns document number, Federal Register "
        "citation, title, type, publication and effective dates, agencies, abstract, the CFR parts touched and the "
        "official links, most relevant first. Read the full text of the best two or three with "
        "get_federal_register_document. " + _FR_ARA,
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Three to six words in the agency's own vocabulary, e.g. "
                                                    "non-compete clause rule."},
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
        "One Federal Register document by its document number (e.g. 2026-23762) with its full text: citation, "
        "title, type, action, dates, comment deadline, agencies, docket and RIN, abstract, CFR parts touched, the "
        "official links and `text` (govinfo HTML edition, in windows: `total_chars`, `next_offset`). " + _FR_GETIR,
        {
            "type": "object",
            "properties": dict({"document_number": {"type": "string", "description": "e.g. 2026-23762"}}, **_SAYFA),
            "required": ["document_number"],
        },
        lambda a: _call(lambda: _client.get_federal_register_document(
            a.get("document_number", ""), a.get("offset", 0), a.get("max_chars"))),
    ),
    Tool(
        "search_cfr",
        "Search the Code of Federal Regulations as amended (eCFR) through its official API. Search in the "
        "regulation's own words (three to six: heading words and terms of art, e.g. late payment fee safe harbor), "
        "not the question's paraphrase; read the headings of the hits and, if none answers, search again with a "
        "second and a third phrasing. One row per section (the current version), with the citation (e.g. 12 CFR 1026.52), title, "
        "part and section numbers, headings, the issuing agency, a short excerpt and the official link. Read the "
        "full text of the best two or three with get_cfr_section. " + _CFR_ARA,
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Three to six words in the regulation's own vocabulary, "
                                                    "e.g. late payment fee safe harbor."},
                "title": {"type": "integer", "minimum": 1, "maximum": 50,
                          "description": "Only this CFR title (e.g. 12 Banks and Banking)."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10},
            },
            "required": ["query"],
        },
        lambda a: _call(lambda: _client.search_cfr(a.get("query", ""), a.get("title"), a.get("limit", 10))),
    ),
    Tool(
        "get_cfr_section",
        "The full text of one CFR section (or a whole part) from the eCFR, with the date of the text "
        "(`text_date`) and the official link. Give `date` (YYYY-MM-DD) for the text in force on that day. If the "
        "eCFR does not answer, a request for the current text falls back to the annual CFR edition on govinfo "
        "with its `edition_date` and a warning. In windows: `total_chars`, `next_offset`. " + _CFR_GETIR,
        {
            "type": "object",
            "properties": dict({
                "title": {"type": "integer", "minimum": 1, "maximum": 50, "description": "CFR title, e.g. 12."},
                "section": {"type": "string", "description": "Section, e.g. 1026.52."},
                "part": {"type": "string", "description": "Or a whole part, e.g. 1026 (long; prefer a section)."},
                "date": {"type": "string", "description": "Text in force on this date, YYYY-MM-DD; empty: current."},
            }, **_SAYFA),
            "required": ["title"],
        },
        lambda a: _call(lambda: _client.get_cfr_section(
            a.get("title"), a.get("section", ""), a.get("part", ""), a.get("date", ""), a.get("offset", 0),
            a.get("max_chars"))),
    ),
    Tool(
        "cfr_section_history",
        "Every dated version of one CFR section or part in the eCFR (date, amendment and issue dates, whether "
        "the change was substantive or a removal), each with its official link. Use it to find the rule in force "
        "on a past date, then read that text with get_cfr_section(date=...). " + _CFR_TARIH,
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
        "search_uscode",
        "Search the United States Code (federal statutes) on govinfo. Search in the statute's own words (three "
        "to six: section heading words and terms of art, e.g. civil action deprivation of rights under color of "
        "law), not the question's paraphrase; read the headings of the hits and, if none answers, search again "
        "with a second and a third phrasing. One row per section, most relevant first: citation (e.g. 42 U.S.C. 1983), title and section numbers, heading, "
        "edition year. Read the full text of the best two or three with get_uscode_section. If the answer is "
        "NO_KEY, the search is off on this server: fetch a known section by citation. " + _USC_ARA,
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Three to six words in the statute's own vocabulary, e.g. "
                                                    "deprivation of rights under color of law."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10},
            },
            "required": ["query"],
        },
        lambda a: _call(lambda: _client.search_uscode(a.get("query", ""), a.get("limit", 10))),
    ),
    Tool(
        "get_uscode_section",
        "The full text of one United States Code section by title and section (e.g. 42 and 1983) from govinfo, "
        "with its edition year, the date the edition runs to (`current_through`), the official link and a "
        "warning that later laws may have changed it. In windows: `total_chars`, `next_offset`. " + _USC_GETIR,
        {
            "type": "object",
            "properties": dict({
                "title": {"type": "integer", "minimum": 1, "maximum": 54, "description": "Code title, e.g. 42."},
                "section": {"type": "string", "description": "Section, e.g. 1983 or 2000e-2."},
            }, **_SAYFA),
            "required": ["title", "section"],
        },
        lambda a: _call(lambda: _client.get_uscode_section(
            a.get("title"), a.get("section", ""), a.get("offset", 0), a.get("max_chars"))),
    ),
    Tool(
        "server_status",
        "Version and upstreams of the United States federal law backend.",
        {"type": "object", "properties": {}},
        lambda a: {"server": "us-federal-mcp", "version": __version__,
                   "upstream": [FR_API, ECFR_API, GOVINFO, GOVINFO_SEARCH],
                   "uscode_search": "on" if os.environ.get(GOVINFO_KEY_ENV, "").strip() else "off (no key)",
                   "index": "none: every source is queried live"},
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
