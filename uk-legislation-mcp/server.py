#!/usr/bin/env python3
"""uk-legislation-mcp: UK statutes and case law over MCP, read live from official sources. No key, no index (T112).

    python server.py                                 # stdio
    python server.py --transport http --port 8076    # http://127.0.0.1:8076/mcp

- search_legislation, get_contents, get_provision: legislation.gov.uk (The National Archives, OGL v3.0), uklaw.py.
- search_caselaw, get_decision: UK Supreme Court (supremecourt.uk) and tribunals (GOV.UK), both OGL, ukcases.py.
  Court of Appeal and High Court judgments (Find Case Law) are not read: see ukcases.py.

Every request goes through canli_kaynak.py and arthur-tr-hukuk-mcp/sinir.py (2 s apart, one in flight, daily cap).
"""

from __future__ import annotations

from typing import Any, Callable, Dict

import canli_kaynak as ck
import ukcases
import uklaw
from mcpcore import Tool, run

__version__ = "2.0.0"

INSTRUCTIONS = """UK law, read live from the official sources. No key. English queries only.

LEGISLATION (legislation.gov.uk). (1) `search_legislation` with the words THE
STATUTE ITSELF USES ("unfairly dismissed", "satisfactory quality"), not a whole
question. Quote separate phrases to require each ("\\"statutory interest\\" \\"late
payment\\""). If you know the Act, name it in `act`: the search then runs inside
it and is far more exact. Results are sections. (2) `get_provision` returns the
OFFICIAL text of one section, regulation, article or schedule. Quote only from
it, never from a search row or from memory; copy `citation`.

AMENDMENTS. The published text can lag behind the law. `amendments_not_in_text`
lists changes to that provision which are in force but not in the text, or dated
in the future. Report them with the text, with the `uyari` line as returned.
`as_of` gives the text on a past date. `in_force: null` means the site holds only
the first version: the item may be repealed; say so.

EXTENT. `extent` says where the provision is law: E England, W Wales, S Scotland,
N.I. Northern Ireland. There is no single "UK law" on many private law points.

CASE LAW. `search_caselaw` covers the UK Supreme Court (from 2009; searched by
case name, citation and issues, so use a party name for a known case) and, in
full text, the Employment Appeal Tribunal and the Upper Tribunal (AAC, TCC);
first instance tribunals only when named in `court`. Then `get_decision` with
`case_id` or a neutral citation; `find` locates a phrase inside a long judgment.

NOT COVERED. Court of Appeal, High Court, House of Lords, and the courts of
Scotland and Northern Ireland. English law is common law: on any point these
courts may have settled, say they were not checked and give the `not_covered`
line with its link. Never cite a judgment you have not read here as if you had.

FAILURE. If a source cannot be reached, write "UYARI: veri çekilemedi, teyidiniz
gerekli: https://www.legislation.gov.uk/" (legislation) or the `source_url` of
the result (case law) and do not fill the gap."""


def _sar(is_: Callable[[Dict[str, Any]], Any], sayfa: str) -> Callable[[Dict[str, Any]], Any]:
    def cagir(args: Dict[str, Any]) -> Any:
        try:
            return is_(args)
        except ck.KaynakHatasi as exc:
            if exc.kod == "BAD_REQUEST" and not exc.durum:
                return {"error": exc.mesaj, "error_code": "BAD_REQUEST"}
            # the reader gets a page, not a data address or a script
            adres = exc.url if exc.url and not any(x in exc.url for x in ("data.xml", "data.feed", "/api/", "/_next/")) \
                else sayfa
            return ck.hata_sonucu(exc, adres)
    return cagir


def _s(args: Dict[str, Any], ad: str) -> str:
    return str(args.get(ad) or "").strip()


_LEG, _UKSC = uklaw.BASE + "/", ukcases.UKSC + "/cases"
_TARIH = {"type": "string", "maxLength": 10, "description": "YYYY-MM-DD"}

TOOLS = [
    Tool(
        "search_legislation",
        "Search the TEXT of UK legislation live on legislation.gov.uk (official) and get the matching SECTIONS. Use "
        "the statute's own words (\"unfairly dismissed\"), not a question; name the Act in `act` when known to search "
        "inside it. Primary legislation by default; `type` for instruments or one series. Read the text with "
        "get_provision. TR: Birleşik Krallık mevzuatının metninde arar (legislation.gov.uk, resmî), sonuç madde "
        "düzeyinde; kanunun kendi İngilizce kelimeleriyle arayın. AZ: Birləşmiş Krallıq qanunvericiliyinin mətnində "
        "axtarır (legislation.gov.uk, rəsmi), nəticə maddə səviyyəsində; qanunun öz ingiliscə sözləri ilə axtarın.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "maxLength": 300, "description": "Words of the statute, e.g. 'satisfactory quality'."},
                "act": {"type": "string", "maxLength": 200, "description": "Short title with year, 'UK GDPR', or a legislation_id "
                                                          "(ukpga/1996/18): search only inside it."},
                "type": {"type": "string", "enum": sorted(uklaw.TYPES), "default": "primary"},
                "year": {"type": "string", "maxLength": 4, "description": "One year, e.g. 1996."},
                "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 50},
            },
            "required": ["query"],
        },
        _sar(lambda a: uklaw.ara(_s(a, "query"), _s(a, "act"), _s(a, "type") or "primary", _s(a, "year"),
                                 ck.tam_sayi(a.get("limit"), 10, 1, 50)), _LEG),
    ),
    Tool(
        "get_provision",
        "Official text of one provision of UK legislation (legislation.gov.uk): section, regulation, article, schedule "
        "or schedule paragraph, as it stands today or on `as_of`, with a ready citation, extent, and the amendments to "
        "it that the published text does not show yet. TR: Bir hükmün resmî metni, bugünkü ya da verilen tarihteki "
        "hali, metne henüz işlenmemiş değişikliklerle. AZ: Müddəanın rəsmi mətni, bu günkü və ya verilən tarixdəki "
        "halı, mətnə hələ işlənməmiş dəyişikliklərlə.",
        {
            "type": "object",
            "properties": {
                "act": {"type": "string", "maxLength": 200, "description": "'Employment Rights Act 1996', 'UK GDPR' or 'ukpga/1996/18'."},
                "provision": {"type": "string", "maxLength": 80, "description": "'s 98', 'reg 4', 'art 6', 'Sch 1', 'Sch 1 para 3', or the "
                                                                "provision field of a search result."},
                "as_of": {"type": "string", "maxLength": 10, "description": "YYYY-MM-DD; default today."},
                "offset": {"type": "integer", "default": 0},
                "max_chars": {"type": "integer", "default": 20000},
            },
            "required": ["act", "provision"],
        },
        _sar(lambda a: uklaw.hukum(_s(a, "act"), _s(a, "provision"), _s(a, "as_of"), a.get("offset") or 0,
                                   a.get("max_chars") or 20000), _LEG),
    ),
    Tool(
        "get_contents",
        "Table of contents of one UK Act or instrument: provision numbers and headings, or with `query` only the "
        "provisions whose text has the words. TR: Kanunun içindekiler listesi; `query` ile yalnız o kelimelerin geçtiği "
        "maddeler. AZ: Qanunun mündəricatı; `query` ilə yalnız o sözlərin keçdiyi maddələr.",
        {
            "type": "object",
            "properties": {
                "act": {"type": "string", "maxLength": 200, "description": "Short title with year, or a legislation_id."},
                "query": {"type": "string", "maxLength": 300, "description": "Optional words that must stand in the provision."},
                "limit": {"type": "integer", "default": 200, "minimum": 1, "maximum": 1000},
            },
            "required": ["act"],
        },
        _sar(lambda a: uklaw.icindekiler(_s(a, "act"), _s(a, "query"), ck.tam_sayi(a.get("limit"), 200, 1, 1000)), _LEG),
    ),
    Tool(
        "search_caselaw",
        "Search UK judgments live in official sources: UK Supreme Court (supremecourt.uk; by case name, citation and "
        "issues) and, in full text, the Employment Appeal Tribunal and Upper Tribunal (GOV.UK). First instance employment "
        "and property tribunals with `court`. The Court of Appeal and the High Court are NOT covered; `not_covered` gives "
        "the official search link. TR: Birleşik Krallık Yüksek Mahkemesi ve üst mahkeme niteliğindeki kurulların "
        "kararlarında arar; Court of Appeal ve High Court kapsam dışıdır. AZ: Birləşmiş Krallıq Ali Məhkəməsinin və "
        "apellyasiya tribunallarının qərarlarında axtarır; Court of Appeal və High Court əhatə olunmur.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "maxLength": 300, "description": "English legal terms, a party name or a citation."},
                "court": {"type": "string", "enum": ["all", "uksc"] + list(ukcases.MAHKEMELER), "default": "all",
                          "description": "all: uksc, eat, utaac, uttcc. et and property are first instance."},
                "date_from": _TARIH, "date_to": _TARIH,
                "sort": {"type": "string", "enum": list(ukcases.SIRALAR), "default": "relevance"},
                "start": {"type": "integer", "default": 0, "description": "Offset, tribunals only."},
                "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 30},
            },
            "required": ["query"],
        },
        _sar(lambda a: ukcases.ara(_s(a, "query"), _s(a, "court"), _s(a, "date_from"), _s(a, "date_to"),
                                   _s(a, "sort") or "relevance", a.get("limit"), a.get("start")), _UKSC),
    ),
    Tool(
        "get_decision",
        "Full text of a UK Supreme Court judgment or a GOV.UK tribunal decision, by `case_id` from search_caselaw or by "
        "neutral citation ('[2015] UKSC 67', '[2024] EAT 19'). Long judgments come in parts (`next_offset`); `find` lists "
        "where a phrase stands. TR: Kararın tam metni, case_id ya da tarafsız atıf ile; `find` bir ifadenin geçtiği "
        "yerleri verir. AZ: Qərarın tam mətni, case_id və ya neytral istinad ilə; `find` ifadənin keçdiyi yerləri verir.",
        {
            "type": "object",
            "properties": {
                "case": {"type": "string", "maxLength": 300, "description": "'UKSC/2013/0280', '[2015] UKSC 67' or a GOV.UK decision path."},
                "find": {"type": "string", "maxLength": 200, "description": "Optional phrase to locate in the judgment."},
                "offset": {"type": "integer", "default": 0},
                "max_chars": {"type": "integer", "default": 20000},
            },
            "required": ["case"],
        },
        _sar(lambda a: ukcases.karar(_s(a, "case"), _s(a, "find"), a.get("offset") or 0, a.get("max_chars") or 20000),
             _UKSC),
    ),
    Tool("server_status", "Version, sources and limits of this server.", {"type": "object", "properties": {}},
         lambda a: {"server": "uk-legislation-mcp", "version": __version__, "mode": "live, no local index",
                    "sources": {"legislation": uklaw.BASE, "supreme court": ukcases.UKSC, "tribunals": ukcases.GOVUK},
                    "not_covered": "Court of Appeal, High Court, House of Lords, courts of Scotland and Northern Ireland",
                    "licence": "Open Government Licence v3.0", "cache": ck.onbellek_durumu()}),
]


if __name__ == "__main__":
    run(TOOLS, name="uk-legislation-mcp", version=__version__, instructions=INSTRUCTIONS)
