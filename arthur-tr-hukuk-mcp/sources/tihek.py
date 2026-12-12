"""TİHEK: Türkiye İnsan Hakları ve Eşitlik Kurumu kararları (tihek.gov.tr).

The decisions page (``/kategori/pages/kararlar``) fills its table from
``/dinamik/ajax_kararlar.php?lang=0``: a DataTables POST answering JSON with, per decision, the heading
(``2026/1128 Sayılı Kurul Kararı``), year, number, outcome (``konu``: İhlal Yapıldığına, Kabul
Edilmezlik …), a summary and the PDF file name. ``kelime`` searches the heading and the summary,
``yil1``/``yil2`` bound the year, ``konu`` takes one outcome. The decision itself is the PDF under
``/public/images/kararlar/<file>``; its first page carries the deciding body (``1. DAİRE KARARI``), the
meeting date and number and the decision number.

The list heading calls every decision "Kurul Kararı", Daire decisions included, so a search result's citation
carries only the number (``TİHEK, 2026/1128 sayılı karar``). The deciding body comes from the PDF's own head
lines with ``get`` (``TİHEK, 1. Daire Kararı, 2026/1128 sayılı karar, toplantı 08.10.2026/74``).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from textx import HAS_PYPDF, excerpt, paginate, pdf_to_text
from sources import Source
from sources.kurum_ortak import (HttpError, erisilemez, gecersiz, istemci, kunye, sayi, tr_tarih,
                                 yapi_degisti)

BASE = "https://www.tihek.gov.tr"
LISTE = "/dinamik/ajax_kararlar.php"
SAYFA = BASE + "/kategori/pages/kararlar"
PDF_YOLU = "/public/images/kararlar/"
_http = istemci(BASE)

KONULAR = ["İhlal Yapıldığına", "İhlal Yapılmadığı", "Kabul Edilmezlik", "Karar Verilmesine Yer Olmadığına",
           "Uzlaşma", "İncelenemezlik"]
_DOSYA = re.compile(r"^[A-Za-z0-9_-]{1,64}\.pdf$")
_DAIRE = re.compile(r"^\s*(\d+\.\s*DA[İI]RE KARARI|KURUL KARARI)\s*$", re.M)
_TOPLANTI = re.compile(r"Toplantı Tarihi\s*/\s*Sayısı\s*:\s*(\d{2}\.\d{2}\.\d{4})\s*/\s*(\d+)")
_KARAR_NO = re.compile(r"Karar Numarası\s*:\s*(\d{4}/\d+)")
_BASVURU_NO = re.compile(r"Başvuru Numarası\s*:\s*(\d{4}/\d+)")


def _kayit(r: Dict[str, Any]) -> Dict[str, Any]:
    baslik = (r.get("baslik") or "").strip()
    dosya = (r.get("karar") or "").strip()
    no = "%s/%s" % (r.get("yil"), r.get("sayi")) if r.get("yil") and r.get("sayi") else ""
    if not no:
        m = re.search(r"\b(\d{4}/\d+)\b", baslik)
        no = m.group(1) if m else ""
    kayit = {"id": dosya, "baslik": baslik, "karar_no": no, "sonuc": (r.get("konu") or "").strip(),
             "ozet": (r.get("aciklama") or "").strip(),
             "source_url": BASE + PDF_YOLU + dosya if dosya else SAYFA,
             # Not the heading: it says "Kurul Kararı" for Daire decisions too. The body comes with get.
             "citation": kunye("TİHEK", no and "%s sayılı karar" % no)}
    if not dosya:
        # The newest decisions are listed before their PDF is put up (12.12.2026: 2026/1254 had none).
        kayit["pdf_yok"] = True
        kayit["uyari"] = ("Kurum bu kararın PDF'ini henüz yayımlamadı: tam metin getirilemez, yalnız listedeki "
                          "özet var. Teyit: %s" % SAYFA)
    return kayit


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    q = (args.get("query") or "").strip()
    limit = sayi(args.get("limit") or args.get("page_size"), 20)
    sayfa = sayi(args.get("page"), 1, en_cok=500)
    konu = (args.get("sonuc") or args.get("konu") or "").strip()
    if konu and konu not in KONULAR:
        return gecersiz("sonuc şunlardan biri olmalı: %s" % ", ".join(KONULAR))
    yil = str(args.get("year") or "")
    yil1 = str(args.get("year_from") or yil or (args.get("date_from") or "")[:4])
    yil2 = str(args.get("year_to") or yil or (args.get("date_to") or "")[:4])
    form = [("draw", "1"), ("start", str((sayfa - 1) * limit)), ("length", str(limit)), ("kelime", q),
            ("yil1", yil1), ("yil2", yil2), ("konu", konu)]
    try:
        metin, _, _ = _http.post_form(LISTE, form, params={"lang": "0"},
                                      headers={"X-Requested-With": "XMLHttpRequest", "Referer": SAYFA})
    except HttpError as exc:
        return erisilemez("TİHEK", exc, SAYFA)
    try:
        import json
        veri = json.loads(metin)
    except ValueError:
        return yapi_degisti("TİHEK", SAYFA)
    if not isinstance(veri, dict) or not isinstance(veri.get("data"), list):
        return yapi_degisti("TİHEK", SAYFA)
    sonuclar: List[Dict[str, Any]] = []
    for r in veri["data"]:
        k = _kayit(r)
        k["excerpt"] = excerpt(k.pop("ozet"), q.split()[0] if q else "", 220)
        sonuclar.append(k)
    return {"query": q, "total": int(veri.get("recordsFiltered") or 0), "page": sayfa, "results": sonuclar,
            "source_url": SAYFA,
            "note": "Arama başlık ve özette yapılır (kurumun kendi süzgeci). Listede kararı veren kurul ya da "
                    "daire yok (başlık her karara 'Kurul Kararı' der): künyenin tamamı ve tam metin "
                    "kurum_karari_getir(kurum='tihek', id=<PDF dosya adı>) ile gelir."}


def _bas(metin: str) -> Dict[str, str]:
    bas = metin[:3000]
    daire, top, no, bno = _DAIRE.search(bas), _TOPLANTI.search(bas), _KARAR_NO.search(bas), _BASVURU_NO.search(bas)
    veren = ""
    if daire:
        n = re.match(r"(\d+)\.", daire.group(1))
        veren = "%s. Daire Kararı" % n.group(1) if n else "Kurul Kararı"
    return {"karar_veren": veren,
            "toplanti_tarihi": top.group(1) if top else "", "toplanti_sayisi": top.group(2) if top else "",
            "karar_no": no.group(1) if no else "", "basvuru_no": bno.group(1) if bno else ""}


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip()
    if kimlik.startswith(BASE + PDF_YOLU):
        kimlik = kimlik[len(BASE + PDF_YOLU):]
    if not kimlik:
        return gecersiz("id boş: bu kararın PDF'i kurumda henüz yayımlanmamış (aramada pdf_yok), tam metin "
                        "getirilemez.")
    if not _DOSYA.match(kimlik):
        return gecersiz("id, kurum_karari_ara sonucundaki PDF dosya adıdır (ör. j3lyua.pdf).")
    url = BASE + PDF_YOLU + kimlik
    if not HAS_PYPDF:
        return {"error": "Bu sunucuda PDF okuyucu (pypdf) yok.", "error_code": "PDF_READER_MISSING",
                "unavailable": True, "source_url": url}
    try:
        govde, _, _ = _http.get(PDF_YOLU + kimlik, headers={"Accept": "application/pdf"})
    except HttpError as exc:
        return erisilemez("TİHEK", exc, url)
    if not govde.startswith(b"%PDF"):
        return yapi_degisti("TİHEK", url)
    metin, sayfa_sayisi = pdf_to_text(govde)
    if len(metin.strip()) < 200:
        return {"error": "TİHEK kararının PDF'inde metin katmanı yok (taranmış belge); sunucu OCR yapmaz.",
                "error_code": "SCANNED_PDF", "unavailable": True, "source_url": url,
                "uyari": "UYARI: veri çekilemedi, teyidiniz gerekli: %s" % url}
    bas = _bas(metin)
    out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
    toplanti = "toplantı %s/%s" % (bas["toplanti_tarihi"], bas["toplanti_sayisi"]) if bas["toplanti_tarihi"] else ""
    out.update({"id": kimlik, "source_url": url, "pdf_sayfa": sayfa_sayisi, **bas,
                "citation": kunye("TİHEK", bas["karar_veren"], bas["karar_no"] and "%s sayılı karar" % bas["karar_no"],
                                  toplanti)})
    return out


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Başlık ve özette aranır"},
    "year": {"type": "integer"}, "year_from": {"type": "integer"}, "year_to": {"type": "integer"},
    "sonuc": {"type": "string", "enum": KONULAR, "description": "Karar sonucu"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "PDF dosya adı (kurum_karari_ara sonucundan) ya da tam adresi"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="tihek", label="TİHEK: Türkiye İnsan Hakları ve Eşitlik Kurumu kararları", kind="kurum",
    notes="Canlı. Ayrımcılık ve insan hakları ihlali başvurularına verilen Kurul ve Daire kararları (~5.000). "
          "Arama başlık ve özette; tam metin PDF'ten. Kararlar anonimleştirilmiş yayımlanır (…).",
    search=search, get=get, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=SAYFA,
)
