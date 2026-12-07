#!/usr/bin/env python3
"""it-normattiva-mcp: İtalyan mevzuatı, Normattiva API Open Data'dan canlı (T088). Anahtar yok, yalnız stdlib.

    python server.py                                 # stdio
    python server.py --transport http --port 8000    # http://127.0.0.1:8000/mcp

Yerel indeks yok: her çağrı kaynağa en çok bir istek gönderir, ``canli_kaynak`` üzerinden (sınır katmanı).
"""

from __future__ import annotations

import re
from typing import Any, Dict

import canli_kaynak as ck
import normattiva as nm
from mcpcore import Tool, run

__version__ = "1.0.0"

KAYNAK = nm.PORTAL
ATIF_NOTU = ck.not_({
    "tr": "Kaynak: Normattiva (Istituto Poligrafico e Zecca dello Stato), CC BY 4.0. Madde metni istenen tarihte "
          "yürürlükte olan derlenmiş metindir; yayım künyesi gazette alanındadır.",
    "az": "Mənbə: Normattiva (Istituto Poligrafico e Zecca dello Stato), CC BY 4.0. Maddənin mətni tələb olunan "
          "tarixdə qüvvədə olan konsolidə edilmiş mətndir; dərc rekvizitləri gazette sahəsindədir.",
    "en": "Source: Normattiva (Istituto Poligrafico e Zecca dello Stato), CC BY 4.0. The article text is the "
          "consolidated text in force on the requested date; the publication reference is in the gazette field.",
}, "ATIF")
_TARIH = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_NUMARA = re.compile(r"^[0-9]{1,5}[a-z]{0,10}$")
_MADDE = re.compile(r"^[0-9]{1,4}[a-z]{0,12}$")


def _t_search(args: Dict[str, Any]) -> Any:
    sorgu = " ".join(str(args.get("query") or "").split())
    if len(sorgu) < 2:
        return {"error": "query is required (Italian terms, e.g. 'procedimento amministrativo')",
                "error_code": "BAD_REQUEST"}
    sira = args.get("order") if args.get("order") in ("recente", "vecchio") else "recente"
    tur = args.get("act_type_code") if args.get("act_type_code") in nm.TUR_KODLARI else None
    yil = ck.tam_sayi(args.get("year"), 0, 0, 2100) or None
    try:
        out = nm.ara(sorgu[:300], ck.tam_sayi(args.get("page"), 1, 1, 500), ck.tam_sayi(args.get("limit"), 10, 1, 20),
                     sira, tur, yil)
    except ck.KaynakHatasi as exc:
        return ck.hata_sonucu(exc, KAYNAK)
    out.update(query=sorgu, source="Normattiva API Open Data", licence=nm.LISANS, notes=[ATIF_NOTU])
    return out


def _t_article(args: Dict[str, Any]) -> Any:
    urn = str(args.get("urn") or "").strip().lower()
    madde = str(args.get("article") or "").strip().lower()
    vigenza = str(args.get("in_force_on") or "").strip()
    if madde and not _MADDE.match(madde):
        return {"error": "article must be a number with an optional suffix, e.g. '2' or '13bis'",
                "error_code": "BAD_REQUEST"}
    if vigenza and not _TARIH.match(vigenza):
        return {"error": "in_force_on must be YYYY-MM-DD", "error_code": "BAD_REQUEST"}
    if not urn:
        tur = str(args.get("act_type") or "").strip()
        tarih = str(args.get("date") or "").strip()
        numara = str(args.get("number") or "").strip().lower()
        if tur not in nm.URN_TURLERI.values() or not _TARIH.match(tarih) or not _NUMARA.match(numara):
            return {"error": "give urn, or act_type (%s) with date (YYYY-MM-DD) and number"
                             % ", ".join(sorted(nm.URN_TURLERI.values())), "error_code": "BAD_REQUEST"}
        urn = nm.urn_kur(tur, tarih, numara, madde or None, vigenza or None, bool(args.get("original")))
    elif madde or vigenza or args.get("original"):
        if "~" in urn or "@" in urn or "!" in urn:
            return {"error": "the urn already names an article or a version; leave article, in_force_on and "
                             "original out", "error_code": "BAD_REQUEST"}
        urn = urn + ("~art%s" % madde if madde else "") + (
            "@originale" if args.get("original") else ("!vig=%s" % vigenza if vigenza else ""))
    if not nm.urn_dogru(urn):
        return {"error": "not a Normattiva URN: urn:nir:stato:<type>:<yyyy-mm-dd>;<number>[~art<n>]"
                         "[@originale|!vig=yyyy-mm-dd]", "error_code": "BAD_REQUEST"}
    baglanti = nm.urn_baglantisi(urn)
    try:
        out = nm.madde_getir(urn)
    except ck.KaynakHatasi as exc:
        sonuc = ck.hata_sonucu(exc, baglanti)
        sonuc["hint"] = ("Normattiva answers a URN it cannot resolve with HTTP 500. Take the act's reference from "
                         "it_search_acts (its urn or source_url) instead of composing one.")
        return sonuc
    if not out.get("found"):
        out.update(urn=urn, source_url=baglanti, **ck.uc_dil(ck.BULUNAMADI, baglanti, "NOT_FOUND"))
        return out
    parca = ck.parcala(out.pop("text"), args.get("offset") or 0, args.get("max_chars") or 20000)
    atif = out["title"] + (", art. %s" % madde if madde else "") + (
        " (testo originario)" if "@originale" in urn else (" (vigente al %s)" % vigenza if vigenza else ""))
    out.update(citation=atif, urn=urn, source_url=baglanti, licence=nm.LISANS, notes=[ATIF_NOTU], **parca)
    return out


TOOLS = [
    Tool(
        "search_acts",
        "Search Italian national legislation live in Normattiva (the official database of the Istituto Poligrafico "
        "e Zecca dello Stato), through its documented Open Data API. Free text in Italian; optional filters by "
        "the source's own act type code and year. Normattiva returns matches in date order (newest first, or "
        "oldest first with order='vecchio'), not by relevance, and matches the words anywhere in the text: on "
        "2026-12-07 'procedimento amministrativo' gave 2179 acts and Law 241/1990 was not on the first page. To "
        "reach a known act, give year and act_type_code, or open it directly with it_get_article (act type, date "
        "and number). Each result carries the source's own reference (citation, "
        "Gazzetta Ufficiale number and date, codice redazionale), the permanent Normattiva link and, for laws, "
        "decree laws, legislative decrees and presidential decrees, the URN to pass to it_get_article.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Italian terms, e.g. 'procedimento amministrativo'."},
                "act_type_code": {"type": "string", "enum": sorted(nm.TUR_KODLARI),
                                  "description": "PLE legge, PDL decreto-legge, PLL decreto legislativo, PPR d.P.R., "
                                                 "DCT decreto, PDM decreto ministeriale, PRD regio decreto."},
                "year": {"type": "integer", "description": "Year of the act."},
                "order": {"type": "string", "enum": ["recente", "vecchio"], "default": "recente"},
                "page": {"type": "integer", "default": 1},
                "limit": {"type": "integer", "default": 10, "description": "1 to 20."},
            },
            "required": ["query"],
        },
        _t_search,
    ),
    Tool(
        "get_article",
        "One article of an Italian act, live from Normattiva by URN (urn:nir:stato:legge:1990-08-07;241 with "
        "article '1', or act_type + date + number). Returns the consolidated text in force today, on in_force_on, "
        "or the original text (original=true), with the article's validity dates, the Gazzetta Ufficiale "
        "reference and the permanent Normattiva link. Without an article Normattiva returns the first one.",
        {
            "type": "object",
            "properties": {
                "urn": {"type": "string", "description": "A Normattiva URN, e.g. from it_search_acts."},
                "act_type": {"type": "string", "enum": sorted(nm.URN_TURLERI.values()),
                             "description": "Instead of urn: the act type in URN form."},
                "date": {"type": "string", "description": "Instead of urn: date of the act, YYYY-MM-DD."},
                "number": {"type": "string", "description": "Instead of urn: number of the act, e.g. '241'."},
                "article": {"type": "string", "description": "Article number, e.g. '2' or '13bis'."},
                "in_force_on": {"type": "string", "description": "YYYY-MM-DD: the text in force on that date."},
                "original": {"type": "boolean", "description": "The text as originally published."},
                "offset": {"type": "integer", "default": 0},
                "max_chars": {"type": "integer", "default": 20000},
            },
        },
        _t_article,
    ),
]

INSTRUCTIONS = """İtalya mevzuatı, Normattiva'dan (Istituto Poligrafico e Zecca dello Stato) canlı; belgeli API Open Data,
anahtarsız, lisans CC BY 4.0. Yerel indeks yok.

AKIŞ. `it_search_acts` (İtalyanca serbest metin, isteğe bağlı tür kodu ve yıl) künyeyi verir: `citation`
("LEGGE 7 agosto 1990, n. 241"), Gazzetta Ufficiale sayısı ve tarihi, `codice_redazionale`, `source_url` ve
birincil işlemlerde `urn`. Sonuçlar kaynağın tarih sırasıdır, ilgi sırası değil: bilinen bir işlem için yıl ve
tür kodu verin ya da `it_get_article(act_type=..., date=..., number=...)` ile doğrudan açın. Madde metni için `it_get_article(urn=..., article="2")`; geçmiş bir tarihteki metin
için `in_force_on`, ilk yayımdaki metin için `original=true`. URN'yi kendiniz uydurmayın: aramadan gelen `urn`ü
kullanın; Normattiva çözemediği URN'ye HTTP 500 döner.

ATIF. Cevapta `citation` alanını ve `source_url` bağlantısını aynen yazın; kaynak satırı "Fonte: Normattiva (IPZS),
CC BY 4.0". Madde metni derlenmiş metindir; maddenin yürürlük aralığı `article_in_force_from` ve
`article_in_force_to` alanlarındadır.

VERİ ÇEKİLEMEZSE yanıttaki `uyari` satırını aynen yazın; boşluğu hafızadan doldurmayın."""


if __name__ == "__main__":
    run(TOOLS, name="it-normattiva-mcp", version=__version__, instructions=INSTRUCTIONS)
