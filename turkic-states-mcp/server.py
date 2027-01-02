#!/usr/bin/env python3
"""turkic-states-mcp: Turk Devletleri hukuk kaynaklari alt araci ve ulke bazli alt moduller (T122).

    python server.py                                 # stdio
    python server.py --transport http --port 8077    # http://127.0.0.1:8077/mcp

Sabit bes MCP araci (turkic_guide, turkic_search_legislation, turkic_get_provision, turkic_search_caselaw,
turkic_get_decision) ulke koduna gore countries/<ulke>/ alt modullerine yonlenir. Ilk etkin ulke Kirgizistan (kg).
Her ag istegi canli_kaynak.py uzerinden arthur-tr-hukuk-mcp/sinir.py sinir katmanindan gecer.
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Callable, Dict

import canli_kaynak as ck
import registry
from mcpcore import Tool, run

__version__ = "1.0.0"

INSTRUCTIONS = """Turkic States law (turkic_), read live from official sources. No key, no local index.
Active country: Kyrgyzstan (country='kg'). Planned: az, kz, uz, tm.

START. Call `guide(country='kg')` for a country's norm hierarchy, official sources, known code aliases and query
language rules before searching an unfamiliar topic.

LEGISLATION (Kyrgyzstan, country='kg').
1. `search_legislation`: primary source `source='cbd'` queries the Ministry of Justice Centralized Bank of Legal
   Information (cbd.minjust.gov.kg, 181K+ active acts in Russian and Kyrgyz). Use official Cyrillic terms in Russian
   or Kyrgyz (e.g. 'Трудовой кодекс', 'расторжение трудового договора', 'эмгек келишими'). Active law is returned by
   default (`status='active'`). Also supports `source='nbkr'` (National Bank of KR regulations in RU, KG and EN),
   `source='erkintoo'` (Official State Newspaper Erkin-Too), or `source='all'`.
2. `get_provision`: fetches the official text of one act or one article (`article='83'`), or table of contents
   (`contents=true`), or a past version (`as_of='YYYY-MM-DD'`). Quote only from fetched text and copy `citation`.
   Respect `kademe` (norm hierarchy under Law of KR No. 241 of 20.07.2009) and never cite a repealed act
   (`in_force: false`) as current law.

CASE LAW (Kyrgyzstan, country='kg').
1. `search_caselaw`: covers the Constitutional Court of KR (`court='constsot'`, constsot.kg, binding), the Court of
   the Eurasian Economic Union (`court='eaeu_court'`, courteurasian.org, supranational case law affecting KR), and
   Supreme Court Plenum / Constitutional Court entries in CBD (`court='cbd_plenum'`).
2. `get_decision`: reads the full text of a decision from its official PDF or CBD record by `decision_id`.

NOT COVERED. General Kyrgyz courts (portal.sot.kg, act.sot.kg, sot.kg) are not searched here. On any point that may
depend on general court practice, state that they were not checked and include the `not_covered` line.

COMPARATIVE NOTE. Foreign sources are not binding in Türkiye; label the jurisdiction clearly. If a source cannot be
reached, copy the `uyari` line verbatim and do not fill the gap from memory."""


_ANA_SAYFA: Dict[str, str] = {
    "cbd.minjust.gov.kg": "https://cbd.minjust.gov.kg/",
    "www.nbkr.kg": "https://www.nbkr.kg/",
    "nbkr.kg": "https://www.nbkr.kg/",
    "erkin-too.kg": "https://erkin-too.kg/",
    "constsot.kg": "https://constsot.kg/",
    "courteurasian.org": "https://courteurasian.org/court_cases/eaeu/",
}


def _s(args: Dict[str, Any], ad: str) -> str:
    return str(args.get(ad) or "").strip()


def _guvenli_hata_adresi(url: str, yedek: str) -> str:
    """Hata sonucundaki source_url ve uyari alanini sabit resmi ana sayfaya kilitler (kullanici girdisi yansimaz)."""
    host = (urllib.parse.urlsplit(url or "").hostname or "").lower()
    return _ANA_SAYFA.get(host, yedek)


def _sar(is_: Callable[[Dict[str, Any]], Any], sayfa: str) -> Callable[[Dict[str, Any]], Any]:
    def cagir(args: Dict[str, Any]) -> Any:
        try:
            return is_(args)
        except ValueError as exc:
            return {"error": str(exc), "error_code": "BAD_REQUEST"}
        except ck.KaynakHatasi as exc:
            if exc.kod == "BAD_REQUEST" and not exc.durum:
                return {"error": exc.mesaj, "error_code": "BAD_REQUEST"}
            adres = _guvenli_hata_adresi(exc.url, sayfa)
            return ck.hata_sonucu(exc, adres)
    return cagir


_ULKELER = list(registry.ulke_kodlari())
_TARIH = {"type": "string", "maxLength": 10, "description": "YYYY-MM-DD"}


def _t_guide(args: Dict[str, Any]) -> Any:
    return registry.rehber(_s(args, "country") or "all")


def _t_search_legislation(args: Dict[str, Any]) -> Any:
    mod = registry.ulke_modulu(_s(args, "country"))
    return mod.mevzuat_ara(
        query=_s(args, "query"),
        source=_s(args, "source") or "cbd",
        search_in=_s(args, "search_in") or "auto",
        lang=_s(args, "lang") or "ru",
        status=_s(args, "status") or "active",
        authority=_s(args, "authority"),
        date_from=_s(args, "date_from"),
        date_to=_s(args, "date_to"),
        limit=ck.tam_sayi(args.get("limit"), 10, 1, 30),
    )


def _t_get_provision(args: Dict[str, Any]) -> Any:
    mod = registry.ulke_modulu(_s(args, "country"))
    return mod.madde_getir(
        document_id=_s(args, "document_id"),
        article=_s(args, "article"),
        contents=bool(args.get("contents")),
        as_of=_s(args, "as_of"),
        lang=_s(args, "lang") or "ru",
        find=_s(args, "find"),
        offset=ck.tam_sayi(args.get("offset"), 0, 0, 10 ** 9),
        max_chars=ck.tam_sayi(args.get("max_chars"), 20000, 500, 60000),
    )


def _t_search_caselaw(args: Dict[str, Any]) -> Any:
    mod = registry.ulke_modulu(_s(args, "country"))
    return mod.ictihat_ara(
        query=_s(args, "query"),
        court=_s(args, "court") or "all",
        kind=_s(args, "kind") or "all",
        lang=_s(args, "lang") or "ru",
        date_from=_s(args, "date_from"),
        date_to=_s(args, "date_to"),
        limit=ck.tam_sayi(args.get("limit"), 10, 1, 30),
    )


def _t_get_decision(args: Dict[str, Any]) -> Any:
    mod = registry.ulke_modulu(_s(args, "country"))
    return mod.karar_getir(
        decision_id=_s(args, "decision_id"),
        document_index=ck.tam_sayi(args.get("document_index"), 0, 0, 20),
        lang=_s(args, "lang") or "ru",
        find=_s(args, "find"),
        offset=ck.tam_sayi(args.get("offset"), 0, 0, 10 ** 9),
        max_chars=ck.tam_sayi(args.get("max_chars"), 20000, 500, 60000),
    )


def _t_status(args: Dict[str, Any]) -> Any:
    return {
        "server": "turkic-states-mcp",
        "version": __version__,
        "mode": "live, no local index; every request through sinir.py",
        "active_countries": list(_ULKELER),
        "countries": {k: m.durum() for k, m in sorted(registry.ETKIN_ULKELER.items())},
        "cache": ck.onbellek_durumu(),
    }


TOOLS = [
    Tool(
        "guide",
        "Guide to the Turkic States legal toolset: lists active and planned countries, and for a country "
        "(e.g. country='kg') returns its official sources, norm hierarchy, known code aliases, query language "
        "rules and coverage limits. TR: Türk Devletleri hukuk aracı rehberi; etkin ülkeleri, Kırgızistan'ın "
        "resmî kaynaklarını, normlar hiyerarşisini ve kapsam sınırlarını verir. AZ: Türk Dövlətləri hüquq "
        "aləti bələdçisi; aktiv ölkələri, rəsmi mənbələri və normalar iyerarxiyasını göstərir.",
        {
            "type": "object",
            "properties": {
                "country": {"type": "string", "enum": ["all"] + _ULKELER, "default": "all",
                            "description": "all for overview, or an active country code (kg)."},
            },
        },
        _sar(_t_guide, "https://cbd.minjust.gov.kg/"),
    ),
    Tool(
        "search_legislation",
        "Search legislation of a Turkic State live from official sources. For Kyrgyzstan (country='kg'): "
        "cbd.minjust.gov.kg (source='cbd', default, 181K+ active acts in Russian and Kyrgyz), National Bank "
        "regulations (source='nbkr', RU/KG/EN), Official State Newspaper Erkin-Too (source='erkintoo'), or all. "
        "Read full text or one article with get_provision. TR: Türk Devletleri mevzuatını resmî kaynaklarda canlı "
        "arar; Kırgızistan için Adalet Bakanlığı CBD, Ulusal Banka (NBKR) ve Resmî Gazete Erkin-Too. AZ: Türk "
        "Dövlətləri qanunvericiliyini rəsmi mənbələrdə canlı axtarır.",
        {
            "type": "object",
            "properties": {
                "country": {"type": "string", "enum": _ULKELER, "description": "Active country code (kg)."},
                "query": {"type": "string", "maxLength": 300,
                          "description": "Terms in the act's language (e.g. 'Трудовой кодекс', 'эмгек келишими')."},
                "source": {"type": "string", "enum": ["cbd", "nbkr", "erkintoo", "all"], "default": "cbd",
                           "description": "Official source to search."},
                "search_in": {"type": "string", "enum": ["auto", "title", "fulltext"], "default": "auto",
                              "description": "CBD search scope: title, fulltext, or auto (title then fulltext)."},
                "lang": {"type": "string", "enum": ["ru", "kg", "en"], "default": "ru",
                         "description": "ru or kg for CBD/Erkin-Too; ru, kg or en for NBKR."},
                "status": {"type": "string", "enum": ["active", "all"], "default": "active",
                           "description": "active returns only acts in force (CBD status 10)."},
                "authority": {"type": "string", "maxLength": 100,
                              "description": "Optional CBD authority code (e.g. '0100.0010' for NBKR Board)."},
                "date_from": _TARIH,
                "date_to": _TARIH,
                "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 30},
            },
            "required": ["country", "query"],
        },
        _sar(_t_search_legislation, "https://cbd.minjust.gov.kg/"),
    ),
    Tool(
        "get_provision",
        "Official full text, single article, or table of contents of a Turkic State legislative act. For "
        "Kyrgyzstan (country='kg'): accepts a document_id from search_legislation ('cbd:3-45', "
        "'nbkr:RUS:102:128165', 'erkintoo:118343') or a code alias ('constitution', 'labor_code', 'civil_code_1', "
        "'tax_code'). Supports historical editions via as_of and bilingual RU/KG text. TR: Resmî kanun metni, "
        "tek madde veya içindekiler tablosu; tarihsel baskı ve Rusça/Kırgızca desteği. AZ: Rəsmi qanun mətni, "
        "tək maddə və ya mündəricat.",
        {
            "type": "object",
            "properties": {
                "country": {"type": "string", "enum": _ULKELER, "description": "Active country code (kg)."},
                "document_id": {"type": "string", "maxLength": 200,
                                "description": "e.g. 'cbd:3-45', 'labor_code', 'nbkr:RUS:102:128165', 'erkintoo:118343'."},
                "article": {"type": "string", "maxLength": 40,
                            "description": "Article number for CBD acts, e.g. '1', '83', '83-1'."},
                "contents": {"type": "boolean", "default": False,
                             "description": "True to list article numbers and headings instead of full text."},
                "as_of": _TARIH,
                "lang": {"type": "string", "enum": ["ru", "kg", "en"], "default": "ru"},
                "find": {"type": "string", "maxLength": 200,
                         "description": "Optional phrase to locate inside a long act."},
                "offset": {"type": "integer", "default": 0, "minimum": 0},
                "max_chars": {"type": "integer", "default": 20000, "minimum": 500, "maximum": 60000},
            },
            "required": ["country", "document_id"],
        },
        _sar(_t_get_provision, "https://cbd.minjust.gov.kg/"),
    ),
    Tool(
        "search_caselaw",
        "Search official court decisions of a Turkic State. For Kyrgyzstan (country='kg'): Constitutional Court "
        "(court='constsot', constsot.kg), Court of the Eurasian Economic Union (court='eaeu_court', "
        "courteurasian.org), and Supreme Court Plenum / Constitutional Court entries in CBD (court='cbd_plenum'). "
        "General Kyrgyz courts (portal.sot.kg, act.sot.kg) are not covered; every response includes the official "
        "link. Read full text with get_decision. TR: Türk Devletleri yüksek mahkeme ve bölgesel mahkeme "
        "kararlarında arar (Kırgızistan Anayasa Mahkemesi, EAEU Mahkemesi, CBD Plenum). AZ: Türk Dövlətləri "
        "ali məhkəmə qərarlarında axtarış.",
        {
            "type": "object",
            "properties": {
                "country": {"type": "string", "enum": _ULKELER, "description": "Active country code (kg)."},
                "query": {"type": "string", "maxLength": 300,
                          "description": "Russian or Kyrgyz search terms, code name or case number."},
                "court": {"type": "string", "enum": ["all", "constsot", "eaeu_court", "cbd_plenum"], "default": "all"},
                "kind": {"type": "string", "enum": ["all", "decisions", "resolutions", "rulings", "conclusions"],
                         "default": "all", "description": "Decision subtype for constsot."},
                "lang": {"type": "string", "enum": ["ru", "kg"], "default": "ru"},
                "date_from": _TARIH,
                "date_to": _TARIH,
                "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 30},
            },
            "required": ["country", "query"],
        },
        _sar(_t_search_caselaw, "https://constsot.kg/"),
    ),
    Tool(
        "get_decision",
        "Full text of one court decision of a Turkic State by decision_id from search_caselaw (e.g. "
        "'constsot:ru:29999', 'eaeu:C-8.24', 'cbd:9795'). Extracts full text from official PDFs or CBD records; "
        "supports find and offset pagination for long rulings. TR: Seçilen mahkeme kararının resmî PDF veya "
        "CBD kaydından tam metnini getirir. AZ: Seçilmiş məhkəmə qərarının rəsmi PDF və ya CBD mətnini gətirir.",
        {
            "type": "object",
            "properties": {
                "country": {"type": "string", "enum": _ULKELER, "description": "Active country code (kg)."},
                "decision_id": {"type": "string", "maxLength": 250,
                                "description": "e.g. 'constsot:ru:29999', 'eaeu:C-8.24', 'cbd:9795'."},
                "document_index": {"type": "integer", "default": 0, "minimum": 0, "maximum": 20,
                                   "description": "Which PDF act to read on multi-document EAEU case cards (0 = final)."},
                "lang": {"type": "string", "enum": ["ru", "kg"], "default": "ru"},
                "find": {"type": "string", "maxLength": 200,
                         "description": "Optional phrase to locate inside the judgment."},
                "offset": {"type": "integer", "default": 0, "minimum": 0},
                "max_chars": {"type": "integer", "default": 20000, "minimum": 500, "maximum": 60000},
            },
            "required": ["country", "decision_id"],
        },
        _sar(_t_get_decision, "https://constsot.kg/"),
    ),
    Tool(
        "server_status",
        "Version, active countries, sources and cache status of turkic-states-mcp.",
        {"type": "object", "properties": {}},
        _t_status,
    ),
]


if __name__ == "__main__":
    run(TOOLS, name="turkic-states-mcp", version=__version__, instructions=INSTRUCTIONS)
