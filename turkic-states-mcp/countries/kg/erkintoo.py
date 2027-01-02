"""Kirgizistan Resmi Devlet Gazetesi Erkin-Too (erkin-too.kg) canli yayim istemcisi.

20.07.2009 tarihli ve 241 sayili Kanun geregince kanunlarin yururluge girmesi icin resmi yayim organidir.
WordPress REST API uzerinden resmi mevzuat ve kararname yayimlarinda arama ve tam metin okuma.

Her ag istegi ``canli_kaynak`` uzerinden ``sinir.py`` sinir katmanindan gecer.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from typing import Any, Dict, List

import canli_kaynak as ck
import pdf_oku

BASE = "https://erkin-too.kg"
API = BASE + "/wp-json/wp/v2/posts"
IZINLI = ("erkin-too.kg",)

# 02.01.2027 canli /wp-json/wp/v2/categories teyidi:
# Yalniz kanun ve kararname kategorileri: 112 Мыйзамдар (Kanunlar), 140 Жарлык (Kararnameler),
# 3464 Керектүү мыйзам (Temel kanunlar). Genel haber kategorileri (101, 4945, 3035) arama gurultusu icin disarida.
RESMI_KATEGORILER = "112,140,3464"

_TARIH_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ID_RE = re.compile(r"^(?:erkintoo:)?(\d{1,9})$", re.I)

ATIF_NOTU = ck.not_({
    "tr": "Kaynak: Erkin-Too (erkin-too.kg), Kırgız Cumhuriyeti resmî devlet gazetesi. Konsolide güncel metin için "
          "cbd.minjust.gov.kg (source='cbd') ile birlikte teyit ediniz.",
    "az": "Mənbə: Erkin-Too (erkin-too.kg), Qırğız Respublikasının rəsmi dövlət qəzeti. Konsolidə mətn üçün "
          "cbd.minjust.gov.kg ilə təsdiqləyin.",
    "en": "Source: Erkin-Too (erkin-too.kg), official state newspaper of the Kyrgyz Republic. Verify consolidated "
          "current wording on cbd.minjust.gov.kg (source='cbd').",
}, "ATIF")


def ara(query: str, date_from: str = "", date_to: str = "", limit: int = 10) -> Dict[str, Any]:
    """erkin-too.kg resmi yayim kategorilerinde canli arama yapar."""
    q = " ".join((query or "").split())
    if not q:
        raise ck.KaynakHatasi("BAD_REQUEST", "query is required for Erkin-Too search", BASE + "/")
    limit = ck.tam_sayi(limit, 10, 1, 30)
    params: Dict[str, Any] = {
        "categories": RESMI_KATEGORILER,
        "search": q,
        "per_page": limit,
    }
    if date_from:
        if not _TARIH_RE.match(date_from):
            raise ck.KaynakHatasi("BAD_REQUEST", "date_from must be YYYY-MM-DD", BASE + "/")
        params["after"] = date_from + "T00:00:00"
    if date_to:
        if not _TARIH_RE.match(date_to):
            raise ck.KaynakHatasi("BAD_REQUEST", "date_to must be YYYY-MM-DD", BASE + "/")
        params["before"] = date_to + "T23:59:59"

    url = "%s?%s" % (API, urllib.parse.urlencode(params))
    _, basliklar, veri = ck.istek("GET", url, izinli=IZINLI, kabul="application/json", zaman_asimi=25.0)
    try:
        kayitlar = json.loads(veri.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "erkin-too.kg JSON cozulmedi (%s)" % type(exc).__name__, BASE + "/") from None
    if not isinstance(kayitlar, list):
        kayitlar = []

    toplam = ck.tam_sayi(basliklar.get("x-wp-total"), len(kayitlar), 0, 10 ** 6)
    sonuclar: List[Dict[str, Any]] = []
    for p in kayitlar[:limit]:
        pid = p.get("id")
        baslik = " ".join(ck.html_metne(str((p.get("title") or {}).get("rendered") or "")).split())
        ozet = " ".join(ck.html_metne(str((p.get("excerpt") or {}).get("rendered") or "")).split())[:300]
        tarih = str(p.get("date") or "")[:10]
        ham_link = str(p.get("link") or "")
        link = ham_link if ham_link.startswith(BASE + "/") else "%s/?p=%s" % (BASE, pid)
        sonuclar.append({
            "document_id": "erkintoo:%s" % pid,
            "source": "erkintoo",
            "title": baslik,
            "excerpt": ozet,
            "date_publication": tarih,
            "source_url": link,
            "citation": 'Газета «Эркин-Тоо», %s (%s)' % (baslik[:140], tarih),
        })

    return {
        "source": "erkintoo",
        "query": q,
        "total": toplam,
        "returned": len(sonuclar),
        "results": sonuclar,
        "source_url": BASE + "/",
        "notes": [ATIF_NOTU],
    }


def getir(document_id: str, find: str = "", offset: int = 0, max_chars: int = 20000) -> Dict[str, Any]:
    """Tek bir Erkin-Too resmi gazete yayiminin tam metnini getirir."""
    m = _ID_RE.match((document_id or "").strip())
    if not m:
        raise ck.KaynakHatasi(
            "BAD_REQUEST",
            "invalid Erkin-Too document_id. Expected format: 'erkintoo:118343'.",
            BASE + "/",
        )
    pid = m.group(1)
    url = "%s/%s" % (API, pid)
    post = ck.json_al("GET", url, izinli=IZINLI, zaman_asimi=25.0)
    if not isinstance(post, dict) or not post.get("id"):
        sayfa = "%s/?p=%s" % (BASE, pid)
        return {"found": False, "document_id": document_id, "source_url": sayfa,
                **ck.uc_dil(ck.BULUNAMADI, sayfa, "NOT_FOUND")}

    baslik = " ".join(ck.html_metne(str((post.get("title") or {}).get("rendered") or "")).split())
    tarih = str(post.get("date") or "")[:10]
    ham_link = str(post.get("link") or "")
    link = ham_link if ham_link.startswith(BASE + "/") else "%s/?p=%s" % (BASE, pid)
    metin = ck.html_metne(str((post.get("content") or {}).get("rendered") or ""))

    out: Dict[str, Any] = {
        "found": True,
        "source": "erkintoo",
        "document_id": "erkintoo:%s" % pid,
        "title": baslik,
        "date_publication": tarih,
        "source_url": link,
        "citation": 'Газета «Эркин-Тоо», %s (%s)' % (baslik[:140], tarih),
        "notes": [ATIF_NOTU],
    }
    if not metin:
        out["text_available"] = False
        out.update(ck.uc_dil(ck.UYARI, link, "METIN_YOK"))
        return out
    if find:
        out["matches"] = pdf_oku.icinde_bul(metin, find)
    out["text_available"] = True
    out.update(ck.parcala(metin, offset, max_chars))
    return out
