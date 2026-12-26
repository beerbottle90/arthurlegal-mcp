#!/usr/bin/env python3
"""at-ris-mcp — Austrian federal law and case law over MCP. No auth, stdlib only.

    python server.py                                 # stdio
    python server.py --transport http --port 8000    # http://127.0.0.1:8000/mcp

No crawl step: RIS searches its own corpus, live. What this server adds: the version
in force today by default, a relaxed retry when every word together finds nothing,
judgments instead of Rechtssätze, and the official text of one provision or judgment.
"""

from __future__ import annotations

from typing import Any, Dict, List

from mcpcore import McpError, Tool, run
from retrieval import embeddings_status, semantic_rerank
from ris import CASELAW_APPS, LEGISLATION_APPS, UYARI_DILLER, WEB, RisClient, RisError

__version__ = "1.1.0"

_client = RisClient()

INSTRUCTIONS = """Austrian law from RIS (Rechtsinformationssystem des Bundes), the
official database of the Federal Chancellery (CC BY 4.0). No key.

Coverage: consolidated federal law (BrKons), the authentic gazette (BgblAuth),
provincial law (LrKons), and the case law of the OGH, VwGH, VfGH, BVwG and LVwG.

WORKFLOW FOR A QUESTION. (1) Find the provision: `search_legislation` with two to
four German words THE STATUTE ITSELF USES (RIS requires every word to match:
"Kündigungsgrund dringend benötigt Vermieter" finds MRG § 30, the lawyer's word
"Eigenbedarf" does not), or `title` with an act title or abbreviation ("MRG",
"ABGB"). (2) Read it: `get_provision` with title and section returns the OFFICIAL
text of the version in force today. (3) Case law: `search_caselaw` with terms
and/or `norm` ("MRG §30"), then `get_decision` with the docket number.

IN FORCE TODAY. Legislation tools return the version in force today (Vienna) unless
`as_of` (YYYY-MM-DD) asks for an earlier date; quote `citation` with its date.

RELAXED SEARCH. When every word together finds nothing, the answer carries
`relaxed`: each attempt left one word out (`dropped_term` on each hit). Say so, or
search again with the statute's own words.

RECHTSSATZ ≠ JUDGMENT. Many OGH records are Rechtssätze, legal propositions
abstracted from a line of decisions. `search_caselaw` returns judgments only by
default (`document_type: "decision"`); ask for `rechtssatz` to see the
propositions, each with the decisions that applied it.

CITATIONS. Copy the `citation` and `ecli` fields verbatim. Never construct an
Austrian docket number (Geschäftszahl) or an ECLI yourself.

FAILURE. If RIS cannot be reached, write "UYARI: veri çekilemedi, teyidiniz
gerekli: https://www.ris.bka.gv.at/" and do not fill the gap."""


def _hata(exc: Exception) -> McpError:
    return McpError("%s %s" % (exc, UYARI_DILLER["tr"]),
                    yonerge={"uyari": UYARI_DILLER["tr"], "source_url": WEB + "/"})


def _apps_doc(mapping: Dict[str, str]) -> str:
    return " · ".join("%s = %s" % (k, v) for k, v in mapping.items())


def _limited(results: List[Dict[str, Any]], args: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The page, cut to `limit` when one is given."""
    limit = args.get("limit")
    return results[:max(1, min(int(limit), 100))] if limit else results


def _t_search_legislation(args: Dict[str, Any]) -> Any:
    query = (args.get("terms") or args.get("title") or "").strip()
    try:
        raw = _client.search_legislation(
            terms=args.get("terms", ""),
            title=args.get("title", ""),
            section=args.get("section", ""),
            application=args.get("application", "BrKons"),
            as_of=args.get("as_of", ""),
            page_size=int(args.get("page_size", 20)),
            page=int(args.get("page", 1)),
        )
    except RisError as exc:
        raise _hata(exc) from exc
    if raw.get("relaxed"):
        # Already ordered: the narrowest successful search first.
        ranking = {"method": "relaxed", "why": "Hits found with more of the words come first, then the narrowest search's."}
        results = _limited(raw["results"], args)
    else:
        # The act title is the same for every paragraph of one act, so ranking on
        # it alone tied them all; the provision and its keywords tell them apart.
        ranked = semantic_rerank(query, raw["results"],
                                 fields=("title", "abbreviation", "section", "keywords", "long_title"))
        ranking = {"method": ranked["method"], "note": ranked.get("note") or ranked.get("warning"),
                   "why": "RIS returns hits alphabetically, not by relevance."}
        results = _limited(ranked["results"], args)
    out = {
        "total_upstream": raw["total"],
        "returned": len(results),
        "in_force_on": raw["as_of"],
        "ranking": ranking,
        "results": results,
        "next_step": "get_provision(title, section) for the official text in force on in_force_on.",
    }
    if raw.get("relaxed"):
        out["relaxed"] = raw["relaxed"]
    return out


def _t_get_provision(args: Dict[str, Any]) -> Any:
    try:
        return _client.get_provision(args.get("title", ""), args.get("section", ""),
                                     as_of=args.get("as_of", ""),
                                     application=args.get("application", "BrKons"),
                                     max_chars=int(args.get("max_chars", 40000)))
    except RisError as exc:
        raise _hata(exc) from exc


def _t_search_caselaw(args: Dict[str, Any]) -> Any:
    try:
        raw = _client.search_caselaw(
            terms=args.get("terms", ""),
            norm=args.get("norm", ""),
            docket=args.get("docket", ""),
            document_type=args.get("document_type", "decision"),
            application=args.get("application", "Justiz"),
            date_from=args.get("date_from", ""),
            date_to=args.get("date_to", ""),
            page_size=int(args.get("page_size", 20)),
            page=int(args.get("page", 1)),
        )
    except RisError as exc:
        raise _hata(exc) from exc
    results = _limited(raw["results"], args)
    out = {
        "total_upstream": raw["total"],
        "returned": len(results),
        "ordering": "newest first (RIS order)",
        "results": results,
        "next_step": "get_decision(docket) for the full text of a judgment.",
    }
    if raw.get("norm_as_text"):
        out["norm_as_text"] = raw["norm_as_text"]
        out["norm_note"] = ("RIS indexes norms on Rechtssätze only; for judgments the norm was searched in the text "
                            "as %s. A judgment citing '§ 30 Abs 2 Z 8 MRG' is not matched by that phrase: "
                            "search the terms alone too." % raw["norm_as_text"])
    if "rechtssaetze_on_page" in raw:
        out["rechtssaetze_on_page"] = raw["rechtssaetze_on_page"]
        out["note"] = ("Judgments only; %d Rechtssatz record(s) on this RIS page were left out "
                       "(document_type='rechtssatz' shows them)." % raw["rechtssaetze_on_page"])
    return out


def _t_get_decision(args: Dict[str, Any]) -> Any:
    try:
        return _client.get_decision(args.get("docket", ""), application=args.get("application", "Justiz"),
                                    max_chars=int(args.get("max_chars", 60000)))
    except RisError as exc:
        raise _hata(exc) from exc


def _t_fetch(args: Dict[str, Any]) -> Any:
    try:
        return _client.fetch(args["url"], max_chars=int(args.get("max_chars", 60000)),
                             raw=bool(args.get("raw", False)))
    except (RisError, KeyError) as exc:
        raise _hata(exc) from exc


def _t_status(args: Dict[str, Any]) -> Any:
    return {
        "server": "at-ris-mcp",
        "version": __version__,
        "source": "RIS OGD API v2.6 (data.bka.gv.at) — public, no auth, CC BY 4.0",
        "mode": "live, no local corpus; every request through sinir.py (2 s, daily cap, Retry-After)",
        "legislation_applications": LEGISLATION_APPS,
        "caselaw_applications": CASELAW_APPS,
        "known_upstream_quirks": [
            "RIS does not rank results; legislation comes back alphabetically, case law newest first.",
            "Suchworte requires every word to match; ODER between words is OR.",
            "Without a Fassung date RIS returns every historical version; this server always sends one.",
            "Dokumenttyp.SucheInRechtssaetzen=false is ignored; judgments are filtered here.",
            "The `Kurztitel` parameter is silently ignored — passing it returns "
            "the whole corpus (441,066 hits) instead of an error. This server "
            "never sends it; use `title` (Titel) instead.",
            "API v2.5 was retired and now 404s; this client uses v2.6.",
            "Page sizes are 10, 20, 50 or 100 only; anything else fails RIS's "
            "schema validation. `limit` cuts the page instead.",
            "RIS reports a rejected request inside an HTTP 200 "
            "(OgdSearchResult.Error); this server raises it rather than "
            "showing zero hits. LrKons lives under the Landesrecht endpoint.",
        ],
        **embeddings_status(),
    }


_TR_AZ_ARA = ("TR: Avusturya mevzuatında arar (RIS, resmî), bugün yürürlükteki sürüm; kanunun kendi kelimeleriyle "
              "arayın, metni get_provision ile okuyun. AZ: Avstriya qanunvericiliyində axtarır (RIS, rəsmi), bu gün "
              "qüvvədə olan versiya; qanunun öz sözləri ilə axtarın, mətni get_provision ilə oxuyun.")
_TR_AZ_MADDE = ("TR: Avusturya kanununun bir maddesinin resmî metni (RIS), bugün yürürlükteki sürüm. AZ: Avstriya "
                "qanununun maddəsinin rəsmi mətni (RIS), bu gün qüvvədə olan versiya.")
_TR_AZ_KARAR_ARA = ("TR: Avusturya yüksek mahkeme kararlarında arama (OGH, VwGH, VfGH, BVwG, LVwG), en yeni önce; "
                    "varsayılan yalnız kararlar (Rechtssatz değil). AZ: Avstriya ali məhkəmə qərarlarında axtarış, "
                    "ən yeni əvvəl; standart olaraq yalnız qərarlar.")
_TR_AZ_KARAR = ("TR: Bir Avusturya kararının esas numarasıyla tam metni (RIS). AZ: Avstriya qərarının iş nömrəsi "
                "ilə tam mətni (RIS).")


_PAGE = {
    "page_size": {
        "type": "integer", "enum": [10, 20, 50, 100], "default": 20,
        "description": "Results per RIS page. RIS accepts only 10, 20, 50 or 100 "
                       "(verified 2026-10-09). For fewer, keep a page size and set `limit`.",
    },
    "page": {"type": "integer", "default": 1, "description": "1-indexed page number."},
    "limit": {
        "type": "integer", "minimum": 1, "maximum": 100,
        "description": "Return only the best N of the reranked page, e.g. 5.",
    },
}

TOOLS = [
    Tool(
        "search_legislation",
        "Search Austrian legislation (RIS, official) in the version in force today, or on `as_of`. RIS "
        "requires EVERY word of `terms` to match: use two to four words the statute itself uses, not a "
        "lawyer's label (\"Kündigungsgrund dringend benötigt Vermieter\" finds MRG § 30). When all words "
        "together find nothing, each is left out once and the answer says so (`relaxed`). `title` narrows "
        "to an act (\"MRG\", \"ABGB\", \"Mietrechtsgesetz\"); `section` to one provision. Each result is one "
        "provision; read its text with get_provision. Applications: "
        + _apps_doc(LEGISLATION_APPS) + " " + _TR_AZ_ARA,
        {
            "type": "object",
            "properties": {
                "terms": {"type": "string", "description": "German words the statute uses; all must match."},
                "title": {"type": "string", "description": "Act title or abbreviation, e.g. 'MRG', 'ABGB'."},
                "section": {"type": "string", "description": "'§ 30', '§ 12a', 'Art. 7', 'Anl. 1'."},
                "application": {
                    "type": "string",
                    "enum": sorted(LEGISLATION_APPS),
                    "default": "BrKons",
                },
                "as_of": {"type": "string", "description": "YYYY-MM-DD; default today. The law as it stood that day."},
                **_PAGE,
            },
        },
        _t_search_legislation,
    ),
    Tool(
        "get_provision",
        "The OFFICIAL text of one Austrian provision from RIS, in the version in force today (or on "
        "`as_of`), with its validity dates and a citation carrying the date. Give the act's title or "
        "abbreviation and the section. " + _TR_AZ_MADDE,
        {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Act abbreviation or title, e.g. 'ABGB', 'MRG', 'B-VG'."},
                "section": {"type": "string", "description": "'§ 1295', '§ 30', 'Art. 7'."},
                "as_of": {"type": "string", "description": "YYYY-MM-DD; default today."},
                "application": {"type": "string", "enum": sorted(LEGISLATION_APPS), "default": "BrKons"},
                "max_chars": {"type": "integer", "default": 40000},
            },
            "required": ["title", "section"],
        },
        _t_get_provision,
    ),
    Tool(
        "search_caselaw",
        "Search Austrian case law (RIS, official), newest first. Judgments only by default; Rechtssätze "
        "(legal propositions abstracted from a line of OGH decisions) with document_type='rechtssatz'. "
        "Search by `terms` (every word must match), by `norm` (\"MRG §30\", \"ABGB §1295\"; for judgments "
        "searched in the text as the phrase \"§ 30 MRG\") or both. Read a "
        "judgment with get_decision. Courts: " + _apps_doc(CASELAW_APPS) + " " + _TR_AZ_KARAR_ARA,
        {
            "type": "object",
            "properties": {
                "terms": {"type": "string", "description": "German legal terms, e.g. 'Eigenbedarf', 'Konkurrenzklausel'."},
                "norm": {"type": "string", "description": "Provision applied, e.g. 'MRG §30'."},
                "docket": {"type": "string", "description": "Docket number (Geschäftszahl)."},
                "document_type": {"type": "string", "enum": ["decision", "rechtssatz", "all"], "default": "decision"},
                "application": {
                    "type": "string",
                    "enum": sorted(CASELAW_APPS),
                    "default": "Justiz",
                },
                "date_from": {"type": "string", "description": "Decision date lower bound, YYYY-MM-DD."},
                "date_to": {"type": "string", "description": "Decision date upper bound, YYYY-MM-DD."},
                **_PAGE,
            },
        },
        _t_search_caselaw,
    ),
    Tool(
        "get_decision",
        "The full text of one Austrian judgment from RIS by its docket number (Geschäftszahl), with court, "
        "date, ECLI and citation. " + _TR_AZ_KARAR,
        {
            "type": "object",
            "properties": {
                "docket": {"type": "string", "description": "e.g. '3Ob171/26g', 'Ra 2026/06/0226', 'G158/2025'."},
                "application": {"type": "string", "enum": sorted(CASELAW_APPS), "default": "Justiz"},
                "max_chars": {"type": "integer", "default": 60000},
            },
            "required": ["docket"],
        },
        _t_get_decision,
    ),
    Tool(
        "fetch_document",
        "Fetch the full text of a RIS document as readable text: extracted from "
        "the HTML or XML file, without page head, CSS, screen-reader duplicates "
        "or page headers. Takes a URL from a search result's `formats` (html, "
        "xml; pdf and rtf are read from the html file), its `url`, or a "
        "Rechtssatz decision's `url` — RIS web pages refuse automated clients, "
        "so those are read from the document file. raw=true returns the file "
        "as served. Only ris.bka.gv.at and ogd.ris.bka.gv.at URLs are accepted.",
        {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "A URL taken from a search result's `formats` or `url` field."},
                "max_chars": {"type": "integer", "default": 60000},
                "raw": {"type": "boolean", "default": False, "description": "Return the file as served (markup) instead of extracted text."},
            },
            "required": ["url"],
        },
        _t_fetch,
    ),
    Tool(
        "server_status",
        "What this server talks to, which court/corpus codes are valid, and the "
        "known upstream quirks worth defending against.",
        {"type": "object", "properties": {}},
        _t_status,
    ),
]


if __name__ == "__main__":
    run(TOOLS, name="at-ris-mcp", version=__version__, instructions=INSTRUCTIONS)
