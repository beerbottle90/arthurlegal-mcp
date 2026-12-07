#!/usr/bin/env python3
"""ch-fedlex-mcp: Swiss federal legislation metadata from Fedlex over MCP. No auth, stdlib only.

    python server.py                                 # stdio
    python server.py --transport http --port 8072    # http://127.0.0.1:8072/mcp

Live, no index: each call is one SPARQL query to the Federal Chancellery's endpoint, through the shared
source limit. The text itself is not read (robots.txt closes the file store); the answer gives the
official link. See fedlex.py and README.md.
"""
from __future__ import annotations

from typing import Any, Dict

from fedlex import SPARQL_URL, STATUS, UYARI_DILLER, FedlexClient, FedlexHatasi, __version__
from mcpcore import McpError, Tool, run

_client = FedlexClient()

INSTRUCTIONS = """Swiss federal legislation from Fedlex, the publication platform of the Federal
Chancellery: the Classified Compilation (SR in German, RS in French and Italian), live from the official
SPARQL endpoint. No key.

SCOPE: METADATA AND LINKS, NOT TEXT. You get the SR number, the official title and abbreviation in
German, French, Italian, Romansh and English, the in force status, entry into force, the basic act, every
consolidated version by date (past and announced future ones) and the official link. The article text is
not served: Fedlex closes its text files to automated reading (robots.txt). Do not quote a Swiss article
from memory; send the lawyer to the `url` (or the version `url`) and say the text was not read here.

FUTURE VERSIONS. `upcoming_versions` lists consolidations dated after today: the text changes on that date.
When it is not empty, say so; the version in force today is `current_version`.

NO CASE LAW. Federal Supreme Court decisions are not here: www.bger.ch answered automated requests with a
security wall on 2026-12-07, which Arthur does not pass. Say that case law was not checked.

LANGUAGE. German, French and Italian are official and equally authentic; English titles are informational
translations. Titles are searched in the chosen `language`; an SR number (220, 235.1, 0.101) works in any.

CITATION. `citation` is built only from Fedlex fields (SR number, title, abbreviation, ELI); quote it as
returned. If a source cannot be reached the answer carries `uyari` (Turkish) and `uyari_diller` (TR, AZ,
EN): write that line and do not fill the gap."""

_TR_AZ_ARA = ("TR: İsviçre federal mevzuatında başlık ya da SR numarasıyla arar; künye ve resmî bağlantı verir, "
              "metin vermez. AZ: İsveçrə federal qanunvericiliyində başlıq və ya SR nömrəsi ilə axtarır; "
              "rekvizitlər və rəsmi keçid verir, mətn vermir.")
_TR_AZ_GETIR = ("TR: Bir İsviçre federal metninin künyesi, yürürlüğü, tarihli sürümleri (ileri tarihliler dahil) "
                "ve resmî bağlantısı; madde metni yok. AZ: İsveçrə federal aktının rekvizitləri, qüvvəsi, tarixli "
                "versiyaları (gələcək tarixlilər daxil) və rəsmi keçidi; maddə mətni yoxdur.")

TOOLS = [
    Tool(
        "search_laws",
        "Search the Swiss Classified Compilation (SR) on Fedlex by words of the title, the abbreviation "
        "(OR, ZGB, DSG) or the SR number (220, 235.1, 0.101). Returns SR number, official title, "
        "abbreviation, in force status, entry into force, ELI and the official Fedlex link, best match "
        "first. Metadata only: the article text is not served. " + _TR_AZ_ARA,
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
        "with its official Fedlex link, and a citation built from Fedlex fields. The article text is not "
        "served (Fedlex closes its files to automated reading); read it at `url`. " + _TR_AZ_GETIR,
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
        "server_status",
        "Version and upstream of the Fedlex backend.",
        {"type": "object", "properties": {}},
        lambda a: {"server": "ch-fedlex-mcp", "version": __version__, "upstream": SPARQL_URL, "auth": "none",
                   "index": "none: Fedlex is queried live", "status_labels": STATUS},
    ),
]


def _call(fn) -> Any:
    try:
        return fn()
    except FedlexHatasi as exc:
        if exc.kod == "BAD_REQUEST":
            raise McpError(str(exc)) from exc
        return hata(exc)


def hata(exc: FedlexHatasi) -> Dict[str, Any]:
    return {"error": str(exc), "error_code": exc.kod, "unavailable": True,
            "uyari": UYARI_DILLER["tr"], "uyari_diller": dict(UYARI_DILLER),
            "source_url": "https://www.fedlex.admin.ch/"}


if __name__ == "__main__":
    run(TOOLS, name="ch-fedlex-mcp", version=__version__, instructions=INSTRUCTIONS)
