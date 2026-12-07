#!/usr/bin/env python3
"""echr-hudoc-mcp: Avrupa İnsan Hakları Mahkemesi kararları, HUDOC'tan canlı (T088). Anahtar yok, yalnız stdlib.

    python server.py                                 # stdio
    python server.py --transport http --port 8000    # http://127.0.0.1:8000/mcp

HUDOC'un uçları belgelenmemiştir; istemci gözlenen yanıtlara göre sabitlendi (hudoc.py). Her çağrı kaynağa en çok
iki istek gönderir (künye ve gövde), ``canli_kaynak`` üzerinden (sınır katmanı).
"""

from __future__ import annotations

import re
from typing import Any, Dict

import canli_kaynak as ck
import hudoc
from mcpcore import Tool, run

__version__ = "1.0.0"

KAYNAK = hudoc.HUDOC
ATIF_NOTU = ck.not_({
    "tr": "Kaynak: HUDOC, Avrupa İnsan Hakları Mahkemesi (© ECHR-CEDH). Bilgilendirme amaçlı alıntı; ticari kullanım "
          "Mahkemenin yazılı iznine bağlıdır.",
    "az": "Mənbə: HUDOC, Avropa İnsan Hüquqları Məhkəməsi (© ECHR-CEDH). Məlumat məqsədli sitat; kommersiya "
          "istifadəsi Məhkəmənin yazılı icazəsinə bağlıdır.",
    "en": "Source: HUDOC, European Court of Human Rights (© ECHR-CEDH). Quoted for information; commercial use "
          "requires the Court's written permission.",
}, "ATIF")
CEVIRI_NOTU = ck.not_({
    "tr": "Adalet Bakanlığının Türkçe çevirileri için tr_kurum_karari_ara(kurum=\"aihm_ceviri\"); bağlayıcı metin "
          "Mahkemenin İngilizce ya da Fransızca metnidir.",
    "az": "Ədliyyə Nazirliyinin türkcə tərcümələri üçün tr_kurum_karari_ara(kurum=\"aihm_ceviri\"); məcburi mətn "
          "Məhkəmənin ingilis və ya fransız dilindəki mətnidir.",
    "en": "For the Turkish Ministry of Justice translations use tr_kurum_karari_ara(kurum=\"aihm_ceviri\"); the "
          "authentic text is the Court's English or French version.",
}, "CEVIRI")
_TARIH = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _t_search(args: Dict[str, Any]) -> Any:
    metin = str(args.get("query") or "").strip()
    appno = str(args.get("application_number") or "").strip()
    davali = str(args.get("respondent") or "").strip().upper()
    dil = str(args.get("language") or "").strip().upper()
    koleksiyon = str(args.get("collection") or "").strip().upper()
    bas, son = str(args.get("date_from") or "").strip(), str(args.get("date_to") or "").strip()
    if not (metin or appno or davali):
        return {"error": "give query, application_number or respondent", "error_code": "BAD_REQUEST"}
    if appno and not hudoc.appno_dogru(appno):
        return {"error": "application_number looks like '14305/17'", "error_code": "BAD_REQUEST"}
    for ad, deger in (("respondent", davali), ("language", dil)):
        if deger and not hudoc.kod3_dogru(deger):
            return {"error": "%s is a three letter code as HUDOC writes it, e.g. TUR, ENG, FRE" % ad,
                    "error_code": "BAD_REQUEST"}
    if koleksiyon and koleksiyon not in hudoc.KOLEKSIYONLAR:
        return {"error": "collection is one of %s" % ", ".join(hudoc.KOLEKSIYONLAR), "error_code": "BAD_REQUEST"}
    if (bas and not _TARIH.match(bas)) or (son and not _TARIH.match(son)):
        return {"error": "date_from and date_to are YYYY-MM-DD", "error_code": "BAD_REQUEST"}
    sorgu = hudoc.sorgu_kur(metin or None, bool(args.get("exact_phrase")), appno or None, davali or None,
                            dil or None, koleksiyon or None, None, bas or None, son or None)
    try:
        out = hudoc.ara(sorgu, ck.tam_sayi(args.get("start"), 0, 0, 10000), ck.tam_sayi(args.get("limit"), 10, 1, 50),
                        bool(args.get("newest_first")))
    except ck.KaynakHatasi as exc:
        return ck.hata_sonucu(exc, KAYNAK)
    out.update(hudoc_query=sorgu, source="HUDOC (European Court of Human Rights)", notes=[ATIF_NOTU, CEVIRI_NOTU])
    return out


def _t_get(args: Dict[str, Any]) -> Any:
    itemid = str(args.get("item_id") or "").strip()
    if not hudoc.itemid_dogru(itemid):
        return {"error": "item_id looks like '001-207173' (from echr_search)", "error_code": "BAD_REQUEST"}
    baglanti = hudoc.kalici_baglanti(itemid)
    try:
        kunye = hudoc.kunye_getir(itemid)
        if kunye is None:
            return {"found": False, "item_id": itemid, "source_url": baglanti,
                    **ck.uc_dil(ck.BULUNAMADI, baglanti, "NOT_FOUND")}
        metin = hudoc.govde_getir(itemid)
    except ck.KaynakHatasi as exc:
        return ck.hata_sonucu(exc, baglanti)
    if not metin:
        out = dict(kunye, found=True)
        out.update(ck.uc_dil(ck.UYARI, baglanti, "VERI_CEKILEMEDI"))
        return out
    out = dict(kunye, found=True, notes=[ATIF_NOTU, CEVIRI_NOTU])
    out.update(ck.parcala(metin, args.get("offset") or 0, args.get("max_chars") or 20000))
    return out


TOOLS = [
    Tool(
        "search",
        "Search European Court of Human Rights case law live in HUDOC, the Court's official database: free text, "
        "application number ('14305/17'), respondent State (TUR), language (ENG, FRE, TUR ...), collection "
        "(JUDGMENTS, DECISIONS, GRANDCHAMBER) and date range. Each result carries HUDOC's own reference (case "
        "name, application numbers, date, ECLI, importance level, conclusion) and the permanent HUDOC link. "
        "HUDOC also holds translations; the Turkish Ministry of Justice translations are searched with "
        "tr_kurum_karari_ara(kurum=\"aihm_ceviri\").",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Free text, English or French, e.g. 'pre-trial detention'."},
                "exact_phrase": {"type": "boolean", "description": "Search query as one phrase."},
                "application_number": {"type": "string", "description": "e.g. '14305/17'."},
                "respondent": {"type": "string", "description": "Respondent State, three letters, e.g. 'TUR'."},
                "language": {"type": "string", "description": "Document language, e.g. 'ENG', 'FRE', 'TUR'."},
                "collection": {"type": "string", "enum": list(hudoc.KOLEKSIYONLAR)},
                "date_from": {"type": "string", "description": "YYYY-MM-DD"},
                "date_to": {"type": "string", "description": "YYYY-MM-DD"},
                "newest_first": {"type": "boolean", "description": "Sort by date instead of relevance."},
                "start": {"type": "integer", "default": 0},
                "limit": {"type": "integer", "default": 10, "description": "1 to 50."},
            },
        },
        _t_search,
    ),
    Tool(
        "get_document",
        "Full text of one HUDOC document (judgment, decision, translation) by its item id from echr_search, with "
        "its HUDOC reference (case name, application numbers, date, ECLI) and permanent link. Long texts come in "
        "slices: pass next_offset as offset. For the Turkish Ministry of Justice translation of a judgment use "
        "tr_kurum_karari_ara(kurum=\"aihm_ceviri\") and tr_kurum_karari_getir.",
        {
            "type": "object",
            "properties": {
                "item_id": {"type": "string", "description": "HUDOC item id, e.g. '001-207173'."},
                "offset": {"type": "integer", "default": 0},
                "max_chars": {"type": "integer", "default": 20000},
            },
            "required": ["item_id"],
        },
        _t_get,
    ),
]

INSTRUCTIONS = """Avrupa İnsan Hakları Mahkemesi kararları, HUDOC'tan canlı (Mahkemenin resmî veri tabanı). Anahtarsız.
HUDOC'un uçları belgelenmemiştir; yanıt biçimi değişirse araç UYARI döner, boş sonuç göstermez.

AKIŞ. `echr_search` (serbest metin İngilizce ya da Fransızca, başvuru numarası "14305/17", davalı devlet "TUR",
dil, koleksiyon JUDGMENTS / DECISIONS / GRANDCHAMBER, tarih aralığı) künyeyi verir: `citation`, `item_id`,
başvuru numaraları, tarih, ECLI, önem düzeyi, sonuç. Tam metin için `echr_get_document(item_id=...)`; uzun metin
dilimlerle gelir (`next_offset`).

TÜRKÇE ÇEVİRİ. Adalet Bakanlığının Türkçe çevirileri `tr_kurum_karari_ara(kurum="aihm_ceviri")` ve
`tr_kurum_karari_getir` ile okunur; çeviri kendi nitelemesini taşır. Bağlayıcı metin Mahkemenin İngilizce ya da
Fransızca metnidir: Türkçe çeviriden alıntı yaparken HUDOC künyesini (`citation`, ECLI) de verin.

ATIF. `citation` ve `source_url` aynen yazılır; kaynak "© ECHR-CEDH, HUDOC".

VERİ ÇEKİLEMEZSE yanıttaki `uyari` satırını aynen yazın; boşluğu hafızadan doldurmayın."""


if __name__ == "__main__":
    run(TOOLS, name="echr-hudoc-mcp", version=__version__, instructions=INSTRUCTIONS)
