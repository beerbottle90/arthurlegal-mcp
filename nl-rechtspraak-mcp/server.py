#!/usr/bin/env python3
"""nl-rechtspraak-mcp — Dutch legislation and case law over MCP. No auth, stdlib only.

    python server.py                                 # stdio
    python server.py --transport http --port 8000    # http://127.0.0.1:8000/mcp

T115 (2026-12-13), 2nd round: every tool is live and searches with the question. No crawl, no local index
(crawl.py and retrieval.py stay for the old summary index, which the server no longer loads).

- search_legislation: wetten.overheid.nl text search over consolidated law valid today, exact phrase first.
- get_provision: one article's official text from the Basiswettenbestand XML (KOOP), the version valid today.
- search_caselaw: uitspraken.rechtspraak.nl full-text search, ranked by relevance, court and date filters.
- get_decision: a decision's full text by ECLI (data.rechtspraak.nl Open Data).
Every request goes through arthur-tr-hukuk-mcp/sinir.py (2 s, 3 s for wetten.overheid.nl; daily cap; Retry-After).
"""

from __future__ import annotations

from typing import Any, Dict

from mcpcore import McpError, Tool, run
from rechtspraak import (COURTS, KINDS, SINIRLAR, SORTS, UITSPRAKEN, WETTEN, CaseSearchClient, NlError,
                         RechtspraakClient, WettenClient, uyari)

__version__ = "2.0.0"

_cases = RechtspraakClient()
_search = CaseSearchClient()
_laws = WettenClient()

INSTRUCTIONS = """Dutch law, read live from the official sources. No key.

LEGISLATION. (1) `search_legislation` with the words THE STATUTE ITSELF USES, in
Dutch ("dringend eigen gebruik", "onrechtmatige daad"): wetten.overheid.nl
searches the text of consolidated law valid today. The exact phrase is tried
first (`match: "phrase"`), then all words, then one word left out at a time
(`relaxed`). The site does not rank: results come by kind (Wetten, AMvB,
ministeriële regelingen), then title, so a phrase hit is the strongest signal.
(2) `get_provision` with the result's `bwb_id` and `article` (or `path`) returns
the OFFICIAL text of the version valid today (or on `as_of`), with the date the
article took effect and a citation carrying the date. A known act can be named
directly: `act` "Burgerlijk Wetboek Boek 6", article "162".

CASE LAW. `search_caselaw` searches the full text of the decisions published on
rechtspraak.nl, ranked by relevance (Rechtspraak's own search). Default:
judgments only; `kind: "opinions"` gives the Advocate-General's conclusions.
Filter by `court` (hr, rvs, crvb, cbb, gerechtshof, rechtbank) and dates. Then
`get_decision` with the ECLI. A Hoge Raad judgment summarised "Art. 81 lid 1
RO" gives no reasons: read the conclusion it refers to (`related`).

CITATIONS. Copy `citation` and `ecli` verbatim. Never construct an ECLI or a
BWBR id. Quote a statute with its date ("geldend op").

FAILURE. If a source cannot be reached, write "UYARI: veri çekilemedi, teyidiniz
gerekli: https://wetten.overheid.nl/" (legislation) or
"https://uitspraken.rechtspraak.nl/" (case law) and do not fill the gap."""


def _hata(exc: Exception, url: str) -> McpError:
    return McpError("%s %s" % (exc, uyari(url)["tr"]), yonerge={"uyari": uyari(url)["tr"], "source_url": url})


def _t_search_legislation(args: Dict[str, Any]) -> Any:
    try:
        return _laws.search_text(args.get("query") or args.get("terms") or "", as_of=args.get("as_of", ""),
                                 limit=int(args.get("limit", 10)))
    except NlError as exc:
        raise _hata(exc, WETTEN + "/") from exc


def _t_get_provision(args: Dict[str, Any]) -> Any:
    try:
        return _laws.get_provision(args.get("act") or args.get("bwb_id") or "", article=args.get("article", ""),
                                   path=args.get("path", ""), as_of=args.get("as_of", ""))
    except NlError as exc:
        raise _hata(exc, WETTEN + "/") from exc


def _t_search_caselaw(args: Dict[str, Any]) -> Any:
    try:
        return _search.search(args.get("query", ""), court=(args.get("court") or "").lower(),
                              kind=args.get("kind") or "judgments", sort=args.get("sort") or "relevance",
                              date_from=args.get("date_from", ""), date_to=args.get("date_to", ""),
                              limit=int(args.get("limit", 10)), start=int(args.get("start", 0)))
    except NlError as exc:
        raise _hata(exc, UITSPRAKEN + "/") from exc


def _t_get_decision(args: Dict[str, Any]) -> Any:
    try:
        return _cases.get_decision(args.get("ecli", ""), max_chars=int(args.get("max_chars", 60000)))
    except NlError as exc:
        raise _hata(exc, UITSPRAKEN + "/") from exc


def _t_status(args: Dict[str, Any]) -> Any:
    return {
        "server": "nl-rechtspraak-mcp",
        "version": __version__,
        "mode": "live, no local index; every request through sinir.py",
        "sources": {
            "legislation search": "wetten.overheid.nl text search (consolidated law, valid on a date)",
            "provision text": "Basiswettenbestand XML (repository.officiele-overheidspublicaties.nl), version "
                              "found through KOOP SRU (zoekservice.overheid.nl)",
            "case law search": "uitspraken.rechtspraak.nl /api/zoek (the courts' own search, relevance)",
            "decision text": "data.rechtspraak.nl Open Data, by ECLI",
        },
        "limits": {h: {"interval_s": v["aralik_s"], "daily": v["gunluk"]} for h, v in SINIRLAR.items()},
        "known_upstream_quirks": [
            "wetten.overheid.nl does not rank text search results: kind, then title.",
            "data.rechtspraak.nl has no free-text search and silently ignores unknown parameters; "
            "search goes to uitspraken.rechtspraak.nl instead.",
            "Without a validity date BWB returns every historical version; this server always sends one.",
        ],
    }


_TR_AZ_ARA = ("TR: Hollanda mevzuatının metninde arar (wetten.overheid.nl, resmî), bugün yürürlükteki sürüm; "
              "kanunun kendi Felemenkçe kelimeleriyle arayın, maddeyi get_provision ile okuyun. AZ: Niderland "
              "qanunvericiliyinin mətnində axtarır (wetten.overheid.nl, rəsmi), bu gün qüvvədə olan versiya; "
              "qanunun öz sözləri ilə axtarın, maddəni get_provision ilə oxuyun.")
_TR_AZ_MADDE = ("TR: Hollanda kanununun bir maddesinin resmî metni (Basiswettenbestand), bugün yürürlükteki sürüm. "
                "AZ: Niderland qanununun maddəsinin rəsmi mətni (Basiswettenbestand), bu gün qüvvədə olan versiya.")
_TR_AZ_KARAR_ARA = ("TR: Hollanda mahkeme kararlarının tam metninde arama (rechtspraak.nl), ilgiye göre sıralı; "
                    "Hoge Raad, Raad van State ve öteki mahkemeler. AZ: Niderland məhkəmə qərarlarının tam "
                    "mətnində axtarış (rechtspraak.nl), uyğunluğa görə sıralı.")
_TR_AZ_KARAR = ("TR: Bir Hollanda kararının ECLI ile tam metni (rechtspraak.nl). AZ: Niderland qərarının ECLI ilə "
                "tam mətni (rechtspraak.nl).")

TOOLS = [
    Tool(
        "search_legislation",
        "Search the TEXT of Dutch consolidated law (wetten.overheid.nl, official) valid today, or on `as_of`. "
        "Use Dutch words the statute itself uses (\"dringend eigen gebruik\" finds Burgerlijk Wetboek Boek 7 "
        "art. 274). The exact phrase is tried first, then all words, then one word left out at a time "
        "(`match`, `relaxed`). Each result is one article with `bwb_id`, `article` and `path`; the site does not "
        "rank (kind, then title). Read the text with get_provision. " + _TR_AZ_ARA,
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Dutch words or phrase from the statute, e.g. "
                                                            "'dringend eigen gebruik'."},
                "as_of": {"type": "string", "description": "YYYY-MM-DD; default today (Amsterdam)."},
                "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 50},
            },
            "required": ["query"],
        },
        _t_search_legislation,
    ),
    Tool(
        "get_provision",
        "The OFFICIAL text of one Dutch article from the Basiswettenbestand (the consolidated law behind "
        "wetten.overheid.nl), in the version valid today or on `as_of`, with the date the article took effect, "
        "the amending act and a dated citation. `act`: a BWBR id from search_legislation, a title "
        "('Burgerlijk Wetboek Boek 6') or an abbreviation ('Awb'); `article`: '162', '7:274', '3:40'; or `path` "
        "from a search result. A repealed article is flagged (`status: vervallen`). " + _TR_AZ_MADDE,
        {
            "type": "object",
            "properties": {
                "act": {"type": "string", "description": "BWBR id, title or abbreviation."},
                "article": {"type": "string", "description": "Article number, e.g. '274', '6:162', '3:40'."},
                "path": {"type": "string", "description": "A search result's `path` (exact article)."},
                "as_of": {"type": "string", "description": "YYYY-MM-DD; default today."},
            },
            "required": ["act"],
        },
        _t_get_provision,
    ),
    Tool(
        "search_caselaw",
        "Full-text search over Dutch decisions published on rechtspraak.nl, ranked by relevance (the courts' "
        "own search). Default judgments only; `kind` 'opinions' gives Advocate-General conclusions, 'all' both. "
        "`court`: " + ", ".join("%s = %s" % (k, v[1]) for k, v in COURTS.items()) + ". `sort`: relevance "
        "(default), newest, oldest. Each hit has ecli, court, date, docket, the official summary and related "
        "decisions; read the text with get_decision. " + _TR_AZ_KARAR_ARA,
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Dutch words, e.g. 'dringend eigen gebruik bedrijfsruimte'."},
                "court": {"type": "string", "enum": sorted(COURTS)},
                "kind": {"type": "string", "enum": list(KINDS), "default": "judgments"},
                "sort": {"type": "string", "enum": sorted(SORTS), "default": "relevance"},
                "date_from": {"type": "string", "description": "YYYY-MM-DD, decision date."},
                "date_to": {"type": "string", "description": "YYYY-MM-DD, decision date."},
                "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 50},
                "start": {"type": "integer", "default": 0, "description": "0-indexed offset."},
            },
            "required": ["query"],
        },
        _t_search_caselaw,
    ),
    Tool(
        "get_decision",
        "Full text and metadata of one Dutch decision by ECLI (data.rechtspraak.nl). A `conclusie` is an "
        "Advocate-General's opinion, not a judgment: `document_kind` says which. Copy the ECLI from a search "
        "result; malformed ones are rejected. " + _TR_AZ_KARAR,
        {
            "type": "object",
            "properties": {
                "ecli": {"type": "string", "description": "e.g. ECLI:NL:HR:2022:494"},
                "max_chars": {"type": "integer", "default": 60000},
            },
            "required": ["ecli"],
        },
        _t_get_decision,
    ),
    Tool(
        "server_status",
        "Sources, request limits and known upstream quirks of this server.",
        {"type": "object", "properties": {}},
        _t_status,
    ),
]


if __name__ == "__main__":
    run(TOOLS, name="nl-rechtspraak-mcp", version=__version__, instructions=INSTRUCTIONS)
