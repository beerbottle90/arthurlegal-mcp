"""Yüksek Seçim Kurulu kararları (ysk.gov.tr): karar listesi ve ilke kararları.

The site is an Angular page that reads two static JSON lists and links each entry to its file:

* ``/doc/karar/kararlar.txt``: every published decision (983 on 05.12.2026, 2007 to 2026) with its date
  (``karar_TARIHI``, epoch milliseconds, Turkish time), number (``karar_NO``), subject (``konu``) and PDF
  (``/doc/karar/dosya/<cmdocid>/<file>``, the file named ``2026-461.pdf``);
* ``/doc/ilkeKarar/ilkeKararlar.txt``: the principle decisions (787) with number, date, summary (``ozet``) and
  concepts (``kavram``), the text as HTML under ``/doc/ilkeKarar/dosya/<cmdocid>/<file>``.

The site's full text search (``/yskPortal/rest/kararArama``) sits behind a CAPTCHA and is not used. Search
here filters the two lists (subject, number, summary, concepts); the decision texts are read from the PDF
with ``get`` and, for the full text search of ``semantik_ara``, indexed by ``crawl``.

Citation from the list fields: ``Yüksek Seçim Kurulu, 22.10.2026 tarihli ve 2026/461 sayılı karar`` (the year
and number as the file name gives them; without such a file name, the number as listed).
"""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from textx import html_to_text, paginate
from sources import Source
from sources.kurum_ortak import (HttpError, Onbellek, erisilemez, gecersiz, istemci, kunye, liste_suz,
                                 liste_tara, ozet, pdf_oku, sayi, yapi_degisti)

BASE = "https://www.ysk.gov.tr"
KARARLAR = "/doc/karar/kararlar.txt"
ILKELER = "/doc/ilkeKarar/ilkeKararlar.txt"
SAYFA = BASE + "/tr/karar/listesi"
ILKE_SAYFA = BASE + "/tr/ysk-kararlari/1524"
_http = istemci(BASE, ("www.ysk.gov.tr", "ysk.gov.tr"), timeout=60.0)
_TSI = timezone(timedelta(hours=3))
_DOSYA_NO = re.compile(r"^(\d{4})-(\d+)\.pdf$", re.I)
_KONU_NO = re.compile(r"\b(\d{4}/\d+)\s+Sayılı", re.I)
_KIMLIK = re.compile(r"^(?:ysk:)?(karar|ilke):(\d{1,12})$")
TURLER = ("karar", "ilke")


def _tarih(ms: Any) -> str:
    """Epoch milliseconds of the list → ``YYYY-MM-DD`` in Turkish time; empty when missing."""
    try:
        return datetime.fromtimestamp(int(ms) / 1000.0, _TSI).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _gag(iso: str) -> str:
    return "%s.%s.%s" % (iso[8:10], iso[5:7], iso[:4]) if len(iso) == 10 else ""


def _json(metin: str) -> List[Dict[str, Any]]:
    veri = json.loads(metin.lstrip("﻿"))
    if not isinstance(veri, list):
        raise ValueError("liste değil")
    return [k for k in veri if isinstance(k, dict)]


def _karar(r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    dosya = (r.get("karar_DOSYA") or {}).get("filename") or ""
    cid = r.get("cmdocid")
    if not dosya or not cid:
        return None
    tarih = _tarih(r.get("karar_TARIHI"))
    konu = re.sub(r"\s+", " ", str(r.get("konu") or "")).strip()
    m = _DOSYA_NO.match(dosya)
    no = "%s/%s" % (m.group(1), int(m.group(2))) if m else ""
    if not no:
        k = _KONU_NO.search(konu)
        no = k.group(1) if k else str(r.get("karar_NO") or "").strip()
    return {"id": "karar:%s" % cid, "tur": "karar", "karar_no": no, "date": tarih, "konu": konu,
            "source_url": "%s/doc/karar/dosya/%s/%s" % (BASE, cid, urllib.parse.quote(dosya)),
            "citation": _kunye(tarih, no, "karar")}


def _ilke(r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    dosya = (r.get("karar_DOSYA") or {}).get("filename") or ""
    cid = r.get("cmdocid")
    if not dosya or not cid:
        return None
    tarih = _tarih(r.get("karar_TARIHI"))
    no = str(r.get("karar_NO") or "").strip()
    return {"id": "ilke:%s" % cid, "tur": "ilke", "karar_no": no, "date": tarih,
            "konu": re.sub(r"\s+", " ", str(r.get("kavram") or "")).strip(),
            "ozet": re.sub(r"\s+", " ", str(r.get("ozet") or "")).strip(),
            "sira_sayisi": str(r.get("sira_SAYISI") or "").strip(),
            "source_url": "%s/doc/ilkeKarar/dosya/%s/%s" % (BASE, cid, urllib.parse.quote(dosya)),
            "citation": _kunye(tarih, no, "ilke kararı")}


def _kunye(tarih: str, no: str, ad: str) -> str:
    g = _gag(tarih)
    if g and no:
        return kunye("Yüksek Seçim Kurulu", "%s tarihli ve %s sayılı %s" % (g, no, ad))
    return kunye("Yüksek Seçim Kurulu", g and "%s tarihli %s" % (g, ad), no and "%s sayılı %s" % (no, ad))


def _yukle_kararlar() -> List[Dict[str, Any]]:
    return [k for k in (_karar(r) for r in _json(_http.get_text(KARARLAR))) if k]


def _yukle_ilkeler() -> List[Dict[str, Any]]:
    return [k for k in (_ilke(r) for r in _json(_http.get_text(ILKELER))) if k]


_kararlar = Onbellek(_yukle_kararlar)
_ilkeler = Onbellek(_yukle_ilkeler)


def _liste(tur: str) -> Any:
    """The list of one kind, or the error dict (unreachable, or not the JSON the site serves)."""
    on, url = (_kararlar, SAYFA) if tur == "karar" else (_ilkeler, ILKE_SAYFA)
    try:
        return on.al()
    except HttpError as exc:
        return erisilemez("Yüksek Seçim Kurulu", exc, url)
    except ValueError:
        return yapi_degisti("Yüksek Seçim Kurulu", url)


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    q = (args.get("query") or "").strip()
    tur = (args.get("tur") or "").strip().lower()
    if tur and tur not in TURLER:
        return gecersiz("tur 'karar' ya da 'ilke' olmalı.")
    limit = sayi(args.get("limit") or args.get("page_size"), 20)
    sayfa = sayi(args.get("page"), 1, en_cok=500)
    kayitlar: List[Dict[str, Any]] = []
    for t in ([tur] if tur else list(TURLER)):
        liste = _liste(t)
        if isinstance(liste, dict):
            return liste
        kayitlar.extend(liste)
    yil = str(args.get("year") or "").strip()
    d0 = (args.get("date_from") or (yil and yil + "-01-01") or "").strip()
    d1 = (args.get("date_to") or (yil and yil + "-12-31") or "").strip()
    no = str(args.get("karar_no") or "").strip()
    if d0 or d1 or no:
        kayitlar = [k for k in kayitlar if (not d0 or k["date"] >= d0) and (not d1 or k["date"] <= d1)
                    and (not no or k["karar_no"] == no or k["karar_no"].endswith("/" + no))]
    if not q:
        kayitlar = sorted(kayitlar, key=lambda k: k["date"], reverse=True)
    bulunan = liste_suz(kayitlar, q, ("konu", "ozet", "karar_no"))
    secilen = bulunan[(sayfa - 1) * limit: sayfa * limit]
    sonuclar = []
    for k in secilen:
        s = dict(k)
        if s.get("ozet"):
            s["excerpt"] = ozet(s.pop("ozet"), q)
        sonuclar.append(s)
    return {"query": q, "total": len(bulunan), "page": sayfa, "results": sonuclar, "source_url": SAYFA,
            "note": "Arama kurulun yayımladığı listelerde yapılır: kararlarda konu ve numara, ilke kararlarında "
                    "özet ve kavramlar. Sitenin tam metin araması CAPTCHA'lı olduğu için kullanılmaz; karar metni "
                    "kurum_karari_getir(kurum='ysk', id=...) ile PDF'ten gelir, taranmış kararların tam metni "
                    "semantik_ara(kurum='ysk') ile aranır."}


def _bul(tur: str, cid: str) -> Any:
    liste = _liste(tur)
    if isinstance(liste, dict):
        return liste
    return next((k for k in liste if k["id"] == "%s:%s" % (tur, cid)), None)


def _metin(k: Dict[str, Any]) -> Any:
    """Decision text: ``(text, pages)`` or the error dict."""
    yol = k["source_url"][len(BASE):]
    if k["tur"] == "karar":
        return pdf_oku(_http, yol, k["source_url"], "Yüksek Seçim Kurulu")
    try:
        return html_to_text(_http.get_text(yol)), 1
    except HttpError as exc:
        return erisilemez("Yüksek Seçim Kurulu", exc, k["source_url"])


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip()
    m = _KIMLIK.match(kimlik)
    if not m:
        return gecersiz("id, kurum_karari_ara sonucundaki kimliktir (ör. karar:58015870 ya da ilke:3149).")
    k = _bul(m.group(1), m.group(2))
    if isinstance(k, dict) and "error" in k:
        return k
    if k is None:
        return {"error": "YSK listelerinde %s yok." % kimlik, "error_code": "NOT_FOUND", "retry": False,
                "source_url": SAYFA}
    sonuc = _metin(k)
    if isinstance(sonuc, dict):
        return sonuc
    metin, sayfa_sayisi = sonuc
    if not metin.strip():
        return yapi_degisti("Yüksek Seçim Kurulu", k["source_url"])
    out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": k["id"], "source_url": k["source_url"], "citation": k["citation"], "date": k["date"],
                "karar_no": k["karar_no"], "konu": k["konu"], "pdf_sayfa": sayfa_sayisi})
    return out


def crawl(index, limit: int = 80, log=print, **_: Any) -> Dict[str, Any]:
    """Principle decisions from the list itself (summary and concepts, no download); decision PDFs the index
    does not hold yet, newest first, ``limit`` per run."""
    ilkeler = _yukle_ilkeler()
    kararlar = _yukle_kararlar()
    if not kararlar:
        raise RuntimeError("YSK karar listesi boş (dosya yapısı değişmiş olabilir)")
    ilke_yeni = 0
    for k in ilkeler:
        ref = "ysk:" + k["id"]
        if getattr(index, "exists", lambda r: False)(ref):
            continue
        index.upsert({"ref": ref, "url": k["source_url"], "lang": "tr", "date": k["date"],
                      "status": "ilke kararı (liste özeti)", "court": "Yüksek Seçim Kurulu",
                      "title": "YSK ilke kararı %s: %s" % (k["karar_no"], k["konu"][:200]),
                      "body": "%s\n\nKavramlar: %s\n\nTam metin: kurum_karari_getir(kurum='ysk', id='%s')"
                              % (k["ozet"], k["konu"], k["id"]),
                      "citation": k["citation"], "meta": {"kurum": "ysk", "tur": "ilke", "metin": "ozet"}})
        ilke_yeni += 1

    def kayit(k: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        sonuc = _metin(k)
        if isinstance(sonuc, dict):
            if sonuc.get("error_code") in ("UPSTREAM_UNAVAILABLE", "UPSTREAM_RATE_LIMIT"):
                raise HttpError(0, k["source_url"], sonuc["error"].encode("utf-8"))
            return None
        return {"ref": k["ref"], "url": k["source_url"], "lang": "tr", "date": k["date"], "status": "karar",
                "court": "Yüksek Seçim Kurulu", "title": "YSK %s sayılı karar: %s" % (k["karar_no"], k["konu"][:200]),
                "body": sonuc[0], "citation": k["citation"], "meta": {"kurum": "ysk", "tur": "karar", "metin": "pdf"}}

    adaylar = [dict(k, ref="ysk:" + k["id"]) for k in kararlar]
    out = liste_tara(index, "ysk", adaylar, kayit, limit, log)
    out["ilke_yeni"] = ilke_yeni
    out["indexed"] += ilke_yeni
    return out


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Kararlarda konu ve numara, ilke kararlarında özet ve kavramlar"},
    "tur": {"type": "string", "enum": list(TURLER), "description": "karar ya da ilke (boş: ikisi)"},
    "karar_no": {"type": "string", "description": "Karar sayısı (461 ya da 2026/461)"},
    "year": {"type": "integer"}, "date_from": {"type": "string", "description": "YYYY-MM-DD"},
    "date_to": {"type": "string"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "kurum_karari_ara sonucundaki kimlik (karar:58015870, ilke:3149)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="ysk", label="Yüksek Seçim Kurulu kararları ve ilke kararları", kind="kurum",
    notes="Canlı + yerel indeks. Seçim ve siyasi parti hukuku: kurulun yayımladığı karar listesi (2007'den bu "
          "yana) ve ilke kararları. Arama listede (konu, numara, özet, kavram); sitenin CAPTCHA'lı tam metin "
          "araması kullanılmaz. Tam metin PDF'ten; taranan kararlar semantik_ara(kurum='ysk') ile aranır.",
    search=search, get=get, crawl=crawl, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=SAYFA,
)
