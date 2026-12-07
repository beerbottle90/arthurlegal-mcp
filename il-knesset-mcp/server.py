#!/usr/bin/env python3
"""il-knesset-mcp: İsrail yasalarının künyesi, Knesset OData'dan canlı (T088). Anahtar yok, yalnız stdlib.

    python server.py                                 # stdio
    python server.py --transport http --port 8000    # http://127.0.0.1:8000/mcp

Her çağrı kaynağa en çok bir istek gönderir, ``canli_kaynak`` üzerinden (sınır katmanı).
"""

from __future__ import annotations

from typing import Any, Dict

import canli_kaynak as ck
import knesset
from mcpcore import Tool, run

__version__ = "1.0.0"

ATIF_NOTU = ck.not_({
    "tr": "Kaynak: אתר הכנסת (Knesset sitesi), parlamento bilgisi açık verisi; ticari olmayan kullanım. Bu kaynak "
          "yasanın metnini değil künyesini, yürürlük durumunu ve değişiklik bağlarını verir; metin için source_url.",
    "az": "Mənbə: אתר הכנסת (Knesset saytı), parlament məlumatı açıq məlumatı; qeyri kommersiya istifadəsi. Bu mənbə "
          "qanunun mətnini deyil, rekvizitlərini, qüvvədə olma vəziyyətini və dəyişiklik əlaqələrini verir; mətn "
          "üçün source_url.",
    "en": "Source: אתר הכנסת (Knesset website), parliamentary information open data; non commercial use. This source "
          "gives the law's reference, validity and amendment links, not its text; for the text see source_url.",
}, "ATIF")


def _t_search(args: Dict[str, Any]) -> Any:
    ad = " ".join(str(args.get("name_contains") or "").split())
    temel = bool(args.get("basic_law_only"))
    if (len(ad) < 2 and not (temel and not ad)) or len(ad) > 100:
        return {"error": "name_contains is 2 to 100 characters of the Hebrew name, e.g. 'חוק החוזים'; it may be left "
                         "out only with basic_law_only", "error_code": "BAD_REQUEST"}
    try:
        out = knesset.ara(ad, temel, ck.tam_sayi(args.get("limit"), 10, 1, 50))
    except ck.KaynakHatasi as exc:
        return ck.hata_sonucu(exc, knesset.SVC)
    out.update(query=ad, source="Knesset OData (ParliamentInfo)", notes=[ATIF_NOTU])
    return out


def _t_get(args: Dict[str, Any]) -> Any:
    kimlik = ck.tam_sayi(args.get("israel_law_id"), 0, 0, 10 ** 9)
    if kimlik < 1:
        return {"error": "israel_law_id is the number from il_search_laws, e.g. 2000292", "error_code": "BAD_REQUEST"}
    sayfa = knesset.SAYFA % kimlik
    try:
        out = knesset.getir(kimlik)
    except ck.KaynakHatasi as exc:
        return ck.hata_sonucu(exc, sayfa)
    if out is None:
        return {"found": False, "israel_law_id": kimlik, "source_url": sayfa,
                **ck.uc_dil(ck.BULUNAMADI, sayfa, "NOT_FOUND")}
    out.update(found=True, notes=[ATIF_NOTU])
    return out


TOOLS = [
    Tool(
        "search_laws",
        "Search Israeli laws in force or repealed, live from the Knesset's official OData service, by part of the "
        "law's Hebrew name ('חוק החוזים'), optionally Basic Laws only. Each result carries the official Hebrew name "
        "with its Hebrew and civil year, publication dates, validity as the Knesset records it, the israel_law_id "
        "for il_get_law and the permanent Knesset page. The service holds names in Hebrew only; Basic Laws are "
        "named 'חוק-יסוד: ...', so list them with basic_law_only rather than by name.",
        {
            "type": "object",
            "properties": {
                "name_contains": {"type": "string", "description": "Part of the Hebrew name, e.g. 'חוק החוזים'. "
                                                                   "May be left out with basic_law_only."},
                "basic_law_only": {"type": "boolean", "description": "Only Basic Laws."},
                "limit": {"type": "integer", "default": 10, "description": "1 to 50."},
            },
        },
        _t_search,
    ),
    Tool(
        "get_law",
        "One Israeli law by its israel_law_id from il_search_laws, live from the Knesset OData service: official "
        "name, Basic Law flag, publication and latest publication dates, validity, the original and amending laws "
        "bound to it with their Reshumot page numbers, any official documents (PDF links) and the permanent "
        "Knesset page. The service does not hold the law's text.",
        {
            "type": "object",
            "properties": {"israel_law_id": {"type": "integer", "description": "e.g. 2000292."}},
            "required": ["israel_law_id"],
        },
        _t_get,
    ),
]

INSTRUCTIONS = """İsrail yasaları, Knesset'in resmî OData hizmetinden (ParliamentInfo) canlı; anahtarsız, ticari olmayan
kullanım, kaynak "אתר הכנסת".

AKIŞ. `il_search_laws(name_contains="חוק החוזים")` İbranice adın bir parçasıyla arar (hizmette adlar yalnız
İbranice); `il_get_law(israel_law_id=...)` künyeyi, yürürlük durumunu (`validity`), asıl ve değiştiren yasaları
(`bindings`) ve varsa resmî belge bağlantılarını verir.

METİN YOK. Bu hizmet yasanın metnini taşımaz; madde metnini uydurmayın ve hafızadan yazmayın. Metin için
`source_url` (Knesset yasa sayfası) kullanıcıya verilir.

ATIF. `citation` (resmî İbranice ad, İbrani ve miladi yıl) ve `source_url` aynen yazılır.

VERİ ÇEKİLEMEZSE yanıttaki `uyari` satırını aynen yazın; boşluğu hafızadan doldurmayın."""


if __name__ == "__main__":
    run(TOOLS, name="il-knesset-mcp", version=__version__, instructions=INSTRUCTIONS)
