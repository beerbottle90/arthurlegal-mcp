"""RTÜK Üst Kurul kararları (rtuk.gov.tr).

``/ust-kurul-kararlari`` lists the Supreme Council's decisions, thirty a page, newest first
(``?page=<n>``). The same address takes the site's own search form as a POST: ``KararMetin`` (full
text), ``KararKonu`` (subject), ``ToplantiNo`` (``2025/46``), ``KararNo``, ``KararTip`` (1 decision,
0 dissent) and ``ToplantiBaslangic``/``ToplantiBitis`` (``YYYY-MM-DD``); it answers the first thirty
matches. Each row: meeting number, meeting date, decision number and a link
``/UstKurulKarar/Detay/<id>`` whose text sits in ``<article id="content">``.

Citation from the record: ``RTÜK Üst Kurulu, 27.11.2025 tarihli 2025/46 sayılı toplantı, 9 sayılı
karar``.
"""

from __future__ import annotations

import html as _html
import re
from typing import Any, Dict, List

from textx import excerpt, html_to_text, paginate
from sources import Source
from sources.kurum_ortak import (HttpError, erisilemez, gecersiz, istemci, kunye, sayi, tr_tarih,
                                 yapi_degisti)

BASE = "https://www.rtuk.gov.tr"
LISTE = "/ust-kurul-kararlari"
DETAY = "/UstKurulKarar/Detay/"
_http = istemci(BASE)

_SATIR = re.compile(
    r"Toplantı No\s*:\s*</b>\s*([^<]+?)\s*</div>.*?Toplantı Tarihi\s*:\s*</b>\s*([^<]+?)\s*</div>.*?"
    r"Karar No\s*:\s*</b>\s*([^<]+?)\s*</div>.*?href=\"/UstKurulKarar/Detay/(\d+)\"\s*>(.*?)</a>", re.S)
_MAKALE = re.compile(r'<article[^>]*id="content"[^>]*>(.*?)</article>', re.S)
_ALAN = {"toplanti_no": re.compile(r"Toplantı No:\s*(\S+)"),
         "toplanti_tarihi": re.compile(r"Toplantı Tarihi:\s*(\S+)"),
         "karar_no": re.compile(r"Karar No:\s*(\S+)"),
         "konu": re.compile(r"Karar Konusu:\s*(.+)")}
_TARIH = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TOPLANTI = re.compile(r"^\d{4}/\d{1,3}$")


def _kunye(tarih: str, toplanti: str, karar: str) -> str:
    return kunye("RTÜK Üst Kurulu", tarih and toplanti and "%s tarihli %s sayılı toplantı" % (tarih, toplanti),
                 karar and "%s sayılı karar" % karar)


def _liste(html: str) -> List[Dict[str, Any]]:
    out = []
    for toplanti, tarih, karar, kimlik, konu in _SATIR.findall(html):
        tarih = tr_tarih(_html.unescape(tarih))
        toplanti, karar = _html.unescape(toplanti).strip(), _html.unescape(karar).strip()
        out.append({"id": kimlik, "toplanti_no": toplanti, "toplanti_tarihi": tarih, "karar_no": karar,
                    "konu": re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", "", konu))).strip(),
                    "source_url": BASE + DETAY + kimlik, "citation": _kunye(tarih, toplanti, karar)})
    return out


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    q = (args.get("query") or "").strip()
    konu = (args.get("konu") or "").strip()
    toplanti = str(args.get("toplanti_no") or "").strip()
    karar = str(args.get("decision_no") or args.get("karar_no") or "").strip()
    d0, d1 = (args.get("date_from") or "").strip(), (args.get("date_to") or "").strip()
    if toplanti and not _TOPLANTI.match(toplanti):
        return gecersiz("toplanti_no YYYY/N biçiminde olmalı (ör. 2025/46).")
    if karar and not karar.isdigit():
        return gecersiz("decision_no toplantı içindeki karar sırasıdır (ör. 9).")
    for d in (d0, d1):
        if d and not _TARIH.match(d):
            return gecersiz("date_from/date_to YYYY-MM-DD biçiminde olmalı.")
    url = BASE + LISTE
    form_var = any((q, konu, toplanti, karar, d0, d1))
    try:
        if form_var:
            html, _, _ = _http.post_form(LISTE, [
                ("ToplantiNo", toplanti), ("KararNo", karar), ("KararTip", "0" if args.get("serh") else "1"),
                ("KararKonu", konu), ("KararMetin", q), ("ToplantiBaslangic", d0), ("ToplantiBitis", d1)],
                headers={"Referer": url})
            sayfa = 1
        else:
            sayfa = sayi(args.get("page"), 1, en_cok=600)
            html = _http.get_text(LISTE, params={"page": sayfa} if sayfa > 1 else None)
    except HttpError as exc:
        return erisilemez("RTÜK", exc, url)
    sonuclar = _liste(html)
    if not sonuclar and "KararMetin" not in html:
        return yapi_degisti("RTÜK", url)
    limit = sayi(args.get("limit"), 30, en_cok=30)
    for s in sonuclar:
        s["excerpt"] = excerpt(s["konu"], q.split()[0] if q else "", 200)
    not_ = ("Arama formu ilk 30 eşleşmeyi verir; daraltmak için tarih, toplantı no ya da konu ekleyin. "
            if form_var else "Liste en yeniden eskiye, sayfa başına 30 karar. ")
    return {"query": q, "page": sayfa, "total": len(sonuclar), "results": sonuclar[:limit], "source_url": url,
            "note": not_ + "query karar metninde aranır (kurumun kendi süzgeci). Tam metin: "
                           "kurum_karari_getir(kurum='rtuk', id=id)."}


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip().rstrip("/")
    if kimlik.startswith(BASE + DETAY):
        kimlik = kimlik[len(BASE + DETAY):]
    if not kimlik.isdigit() or len(kimlik) > 8:
        return gecersiz("id, kurum_karari_ara sonucundaki karar kimliğidir (ör. 20634).")
    url = BASE + DETAY + kimlik
    try:
        html = _http.get_text(DETAY + kimlik)
    except HttpError as exc:
        return erisilemez("RTÜK", exc, url)
    m = _MAKALE.search(html)
    metin = html_to_text(m.group(1)).strip() if m else ""
    if not metin or "Toplantı No" not in metin:
        return yapi_degisti("RTÜK", url)
    alan = {k: (r.search(metin).group(1).strip() if r.search(metin) else "") for k, r in _ALAN.items()}
    alan["toplanti_tarihi"] = tr_tarih(alan["toplanti_tarihi"])
    out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": kimlik, "source_url": url, **alan,
                "citation": _kunye(alan["toplanti_tarihi"], alan["toplanti_no"], alan["karar_no"])})
    return out


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Karar metninde aranır"},
    "konu": {"type": "string", "description": "Karar konusunda aranır"},
    "toplanti_no": {"type": "string", "description": "YYYY/N, ör. 2025/46"},
    "decision_no": {"type": "string", "description": "Toplantı içindeki karar sırası"},
    "date_from": {"type": "string", "description": "Toplantı tarihi, YYYY-MM-DD"},
    "date_to": {"type": "string"},
    "serh": {"type": "boolean", "description": "true: karşı oy (şerh) metinleri"},
    "page": {"type": "integer", "description": "Yalnız süzgeçsiz listede"},
    "limit": {"type": "integer", "default": 30, "maximum": 30}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Karar kimliği (kurum_karari_ara sonucundan) ya da tam adresi"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="rtuk", label="RTÜK: Radyo ve Televizyon Üst Kurulu kararları", kind="kurum",
    notes="Canlı. Üst Kurul kararları (yayın ihlali yaptırımları, lisans, izin; ~15.000). query karar metninde "
          "aranır, form ilk 30 eşleşmeyi verir; konu, toplantı no ve tarih ile daraltılır.",
    search=search, get=get, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=BASE + LISTE,
)
