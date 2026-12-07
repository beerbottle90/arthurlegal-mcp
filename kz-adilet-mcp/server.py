#!/usr/bin/env python3
"""kz-adilet-mcp: Kazakistan normatif hukuki işlemleri, Adilet'ten canlı, yalnız numarayla (T088). Anahtar yok.

    python server.py                                 # stdio
    python server.py --transport http --port 8000    # http://127.0.0.1:8000/mcp

Arama yok (robots.txt arama sonuçlarını kapatır). Her çağrı kaynağa en çok bir istek gönderir, ``canli_kaynak``
üzerinden (sınır katmanı).
"""

from __future__ import annotations

from typing import Any, Dict

import adilet
import canli_kaynak as ck
from mcpcore import Tool, run

__version__ = "1.0.0"

ATIF_NOTU = ck.not_({
    "tr": "Kaynak: НЦПС «Әділет» (adilet.zan.kz), Kazakistan Cumhuriyeti normatif hukuki işlemler veri tabanı. Metin "
          "Rusça derlenmiş metindir; Kazakça ve İngilizce sürümün bağlantısı other_language_urls alanındadır.",
    "az": "Mənbə: НЦПС «Әділет» (adilet.zan.kz), Qazaxıstan Respublikasının normativ hüquqi aktlar bazası. Mətn rus "
          "dilində konsolidə edilmiş mətndir; qazax və ingilis versiyalarının keçidi other_language_urls sahəsindədir.",
    "en": "Source: НЦПС «Әділет» (adilet.zan.kz), the Republic of Kazakhstan database of normative legal acts. The "
          "text is the consolidated Russian text; links to the Kazakh and English versions are in other_language_urls.",
}, "ATIF")


def _t_get(args: Dict[str, Any]) -> Any:
    ngr = str(args.get("registration_number") or "").strip()
    madde = str(args.get("article") or "").strip()
    if not adilet.ngr_dogru(ngr):
        return {"error": "registration_number is the Adilet state registration number from the act's address, "
                         "e.g. 'K940001000_' in adilet.zan.kz/rus/docs/K940001000_", "error_code": "BAD_REQUEST"}
    if madde and not adilet.madde_dogru(madde):
        return {"error": "article is a number, e.g. '7' or '7-1'", "error_code": "BAD_REQUEST"}
    sayfa = adilet.sayfa_baglantisi(ngr)
    try:
        belge = adilet.belge_getir(ngr)
    except ck.KaynakHatasi as exc:
        return ck.hata_sonucu(exc, sayfa)
    if belge is None:
        return {"found": False, "registration_number": ngr, "source_url": sayfa,
                **ck.uc_dil(ck.BULUNAMADI, sayfa, "NOT_FOUND")}
    out = dict(adilet.kunye(belge, ngr), found=True, notes=[ATIF_NOTU])
    html = belge.get("text_content") or ""
    if madde:
        parca = adilet.madde_html(html, madde)
        if parca is None:
            return dict(out, found=False, article=madde, **ck.uc_dil(ck.BULUNAMADI, sayfa, "MADDE_YOK"))
        out["citation"] = "%s, статья %s" % (out["citation"], madde)
        out["article"] = madde
        html = parca
    metin = ck.html_metne(html)
    if not metin:
        return dict(out, text_available=False, **ck.uc_dil(ck.UYARI, sayfa, "METIN_YOK"))
    out.update(text_available=True, **ck.parcala(metin, args.get("offset"), args.get("max_chars")))
    return out


TOOLS = [
    Tool(
        "get_document",
        "A Kazakh normative legal act live from Adilet, the official database of the Republic of Kazakhstan, by "
        "its state registration number (the code in the act's address, e.g. 'K940001000_' for the Civil Code, "
        "General Part), the whole consolidated Russian text or one article ('7', '7-1'). Returns the official name, "
        "act type, publication reference, Adilet's own 'is_actual' flag and the permanent Adilet links in Russian, "
        "Kazakh and English. Adilet closes its search to robots, so this tool has no search: get the number from "
        "the act's Adilet address.",
        {
            "type": "object",
            "properties": {
                "registration_number": {"type": "string", "description": "e.g. 'K940001000_'."},
                "article": {"type": "string", "description": "Article number, e.g. '7' or '7-1'."},
                "offset": {"type": "integer", "default": 0},
                "max_chars": {"type": "integer", "default": 20000},
            },
            "required": ["registration_number"],
        },
        _t_get,
    ),
]

INSTRUCTIONS = """Kazakistan normatif hukuki işlemleri, Adilet'ten (НЦПС «Әділет», adilet.zan.kz) canlı; anahtarsız.

YALNIZ NUMARAYLA. Adilet arama sonuçlarını robotlara kapatır; araç arama yapmaz. `kz_get_document
(registration_number="K940001000_")` işlemin Adilet adresindeki kodla (adilet.zan.kz/rus/docs/<kod>) tek işlemi
getirir; `article="7"` ile tek madde. Kodu bilmiyorsanız tahmin etmeyin: kullanıcıdan Adilet bağlantısını isteyin.

ATIF. `citation` (Rusça resmî ad), `source_url` aynen yazılır; kaynak "НЦПС «Әділет»". Metin Rusça derlenmiş
metindir; Kazakça ve İngilizce sürüm bağlantıları `other_language_urls` alanındadır. `is_actual` Adilet'in kendi
işaretidir.

VERİ ÇEKİLEMEZSE yanıttaki `uyari` satırını aynen yazın; boşluğu hafızadan doldurmayın."""


if __name__ == "__main__":
    run(TOOLS, name="kz-adilet-mcp", version=__version__, instructions=INSTRUCTIONS)
