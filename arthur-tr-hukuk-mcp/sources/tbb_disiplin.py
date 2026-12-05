"""TBB Disiplin Kurulu: Türkiye Barolar Birliği Disiplin Kurulu kararları (barobirlik.org.tr).

``/disiplin-kararlari?yil=<yıl|0>&arama=<ifade>&page=<n>`` is a server rendered list, ten decisions a
page; ``arama`` searches subject, decision number and docket number (the site's own words), ``yil=0``
means every year. Each row's "Kararı görüntüle" link carries the decision's fields in its accessible
label: ``Karar tarihi: 12 Eylül 2026. Esas numarası: 2026/549. Karar numarası: 2026/773. Konu: … .
Kanuni dayanak: (Avukatlık Kanunu 154/2 maddesi)``. The decision is ``/disiplin-kararlari/<id>``, its
text inside ``<article class="dk-doc">``.

Citation from the record: ``TBB Disiplin Kurulu, 12 Eylül 2026 tarihli, E. 2026/549, K. 2026/773 sayılı
karar``.
"""

from __future__ import annotations

import html as _html
import re
from typing import Any, Dict, List, Optional

from textx import html_to_text, paginate
from sources import Source
from sources.kurum_ortak import HttpError, erisilemez, gecersiz, istemci, kunye, sayi, yapi_degisti

BASE = "https://www.barobirlik.org.tr"
LISTE = "/disiplin-kararlari"
_http = istemci(BASE)

_SATIR = re.compile(r'<a\s+class="dk-btn"\s+aria-label="([^"]*)"\s+href="/disiplin-kararlari/(\d+)"', re.S)
_ALAN = re.compile(r"Karar tarihi:\s*(?P<tarih>.*?)\.\s*Esas numarası:\s*(?P<esas>[^\s.]+(?:\.[^\s.]+)*)\.\s*"
                   r"Karar numarası:\s*(?P<karar>[^\s.]+)\.\s*Konu:\s*(?P<konu>.*?)"
                   r"(?:\.+\s*Kanuni dayanak:\s*(?P<dayanak>.*?))?\.*\s*$", re.S)
_TOPLAM_SAYFA = re.compile(r"[?&]page=(\d+)(?:&amp;|&)yil=")
_MAKALE = re.compile(r'<article[^>]*class="[^"]*\bdk-doc\b[^"]*"[^>]*>(.*?)</article>', re.S)
_KIMLIK = re.compile(r"^\d{1,7}$")


def _kunye(tarih: str, esas: str, karar: str) -> str:
    return kunye("TBB Disiplin Kurulu", tarih and "%s tarihli" % tarih, esas and "E. %s" % esas,
                 karar and "K. %s sayılı karar" % karar)


def _satir(etiket: str, kimlik: str) -> Optional[Dict[str, Any]]:
    m = _ALAN.search(_html.unescape(etiket))
    if not m:
        return None
    alan = {k: (v or "").strip().rstrip(".").strip() for k, v in m.groupdict().items()}
    return {"id": kimlik, "karar_tarihi": alan["tarih"], "esas_no": alan["esas"], "karar_no": alan["karar"],
            "konu": alan["konu"], "kanuni_dayanak": alan["dayanak"].strip("() "),
            "source_url": "%s%s/%s" % (BASE, LISTE, kimlik),
            "citation": _kunye(alan["tarih"], alan["esas"], alan["karar"])}


def _liste(html: str) -> List[Dict[str, Any]]:
    out, gorulen = [], set()
    for etiket, kimlik in _SATIR.findall(html):
        if kimlik in gorulen:
            continue
        gorulen.add(kimlik)
        k = _satir(etiket, kimlik)
        if k:
            out.append(k)
    return out


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    q = (args.get("query") or args.get("decision_no") or "").strip()
    sayfa = sayi(args.get("page"), 1, en_cok=2000)
    yil = str(args.get("year") or "0")
    if not yil.isdigit():
        return gecersiz("year bir yıl olmalı (ör. 2025); tüm yıllar için boş bırakın.")
    params = [("yil", yil)]
    if q:
        params.append(("arama", q))
    if sayfa > 1:
        params.append(("page", str(sayfa)))
    url = "%s%s" % (BASE, LISTE)
    try:
        html = _http.get_text(LISTE, params=params)
    except HttpError as exc:
        return erisilemez("TBB Disiplin Kurulu", exc, url)
    sonuclar = _liste(html)
    if not sonuclar and "dk-filtre" not in html:
        return yapi_degisti("TBB Disiplin Kurulu", url)
    sayfalar = [int(n) for n in _TOPLAM_SAYFA.findall(html)]
    return {"query": q, "page": sayfa, "total_pages": max(sayfalar + [sayfa]) if sonuclar else 0,
            "results": sonuclar, "source_url": url,
            "note": "Sayfa başına 10 karar. Arama konu, karar no ve esas no alanlarında (kurumun kendi "
                    "süzgeci). Tam metin: kurum_karari_getir(kurum='tbb_disiplin', id=id)."}


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip().rstrip("/")
    if kimlik.startswith(BASE + LISTE + "/"):
        kimlik = kimlik.rsplit("/", 1)[1]
    if not _KIMLIK.match(kimlik):
        return gecersiz("id, kurum_karari_ara sonucundaki karar kimliğidir (ör. 2115).")
    url = "%s%s/%s" % (BASE, LISTE, kimlik)
    try:
        html = _http.get_text("%s/%s" % (LISTE, kimlik))
    except HttpError as exc:
        if exc.status == 404:
            return {"error": "TBB Disiplin Kurulu'nda %s kimlikli karar yok." % kimlik, "error_code": "NOT_FOUND",
                    "retry": False, "source_url": url}
        return erisilemez("TBB Disiplin Kurulu", exc, url)
    m = _MAKALE.search(html)
    if not m:
        return yapi_degisti("TBB Disiplin Kurulu", url)
    metin = html_to_text(m.group(1)).strip()
    alan: Dict[str, Any] = {}
    etiket = re.search(r'aria-label="(Karar tarihi:[^"]*)"', m.group(1)) or re.search(
        r"(Karar tarihi:.*?)\n", metin)
    if etiket:
        alan = _satir(etiket.group(1), kimlik) or {}
    if not alan:
        t = re.search(r"Tarih:\s*(.+?)\s+Esas No:\s*(\S+)\s+Karar No:\s*(\S+)", metin)
        if t:
            alan = {"karar_tarihi": t.group(1), "esas_no": t.group(2), "karar_no": t.group(3),
                    "citation": _kunye(t.group(1), t.group(2), t.group(3))}
    out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": kimlik, "source_url": url})
    for k in ("karar_tarihi", "esas_no", "karar_no", "konu", "kanuni_dayanak", "citation"):
        if alan.get(k):
            out[k] = alan[k]
    return out


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Konu, karar no ya da esas no"},
    "year": {"type": "integer", "description": "Karar yılı; boşsa tüm yıllar"},
    "page": {"type": "integer", "default": 1}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Karar kimliği (kurum_karari_ara sonucundan) ya da tam adresi"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="tbb_disiplin", label="TBB Disiplin Kurulu: Türkiye Barolar Birliği Disiplin Kurulu kararları",
    kind="kurum",
    notes="Canlı. Baro disiplin kurulu kararlarına itirazda TBB Disiplin Kurulu'nun kararları: avukatlık "
          "disiplini, reklam yasağı, meslek kuralları. Arama konu, karar no ve esas noda; sayfa başına 10.",
    search=search, get=get, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=BASE + LISTE,
)
