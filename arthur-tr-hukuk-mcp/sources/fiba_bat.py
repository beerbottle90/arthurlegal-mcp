"""FIBA BAT: awards of the FIBA Basketball Arbitral Tribunal, read live, only the award the user asks for.

FIBA's own page ``about.fiba.basketball/en/services/basketball-arbitral-tribunal/bat-awards`` shows the newest awards
(10 in the served HTML on 07.12.2026; "Load More" is a script): for each one the number ("2401/25"), a date, the
parties, a summary and the PDF on ``assets.fiba.basketball/image/upload/...``. Older awards are reached only by
their PDF address, which the user gives.

Live and without an index (A72): a search reads the page once; a get reads one PDF. Nothing is kept on the server.
robots.txt on both hosts (07.12.2026) disallows only sign in routes. The two hosts share one limit (``sinir.py``,
``fiba.basketball``). The address the user gives is read only on assets.fiba.basketball under ``/image/upload/``.

Citation from the record: ``BAT 2401/25, Zanbaka vs. Maristes Sports Club``. The page's date is shown as the page
gives it and kept out of the citation: the page does not say whether it is the award or the publication date.
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from sources import Source
from sources import spor_ortak as so
from sources.kurum_ortak import HttpError, erisilemez, gecersiz, istemci, kunye, liste_suz, pdf_oku, sayi, yapi_degisti
from textx import paginate

LISTE_BASE = "https://about.fiba.basketball"
LISTE_YOLU = "/en/services/basketball-arbitral-tribunal/bat-awards"
LISTE = LISTE_BASE + LISTE_YOLU
PDF_BASE = "https://assets.fiba.basketball"
PDF_HOST = "assets.fiba.basketball"
PDF_YOLLARI = ("/image/upload/",)
KURUM = "FIBA BAT"
_http_liste = istemci(LISTE_BASE, ["about.fiba.basketball"])
_http_pdf = istemci(PDF_BASE, [PDF_HOST], accept="application/pdf,*/*")

NITELIK = "devlet kaynağı değil, Uluslararası Basketbol Federasyonu'nun (FIBA) tahkim mahkemesi"
KURUM_ADLARI = {"kurum_tr": "FIBA Basketbol Tahkim Mahkemesi (BAT)", "kurum_az": "FIBA Basketbol Arbitraj Tribunalı (BAT)",
                "kurum_en": "the FIBA Basketball Arbitral Tribunal (BAT)"}

_AYLAR = {a: i for i, a in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
                                       "Dec"), 1)}
# One award: number, date, parties, summary, then the PDF link. Class names are generated, so only the order is used.
_KAYIT = re.compile(r'<div class="[^"]*">\s*(\d{3,5}/\d{2})\s*</div>\s*<div[^>]*>\s*([A-Z][a-z]{2} \d{1,2}, \d{4})\s*</div>'
                    r'\s*</div>\s*<div[^>]*>(.*?)</div>\s*<div[^>]*>(.*?)</div>.*?'
                    r'href="(https?://assets\.fiba\.basketball/image/upload/[^"]+?\.pdf)"', re.S)
_NO_SORGU = re.compile(r"^\s*(?:BAT\s+)?(\d{3,5}/\d{2})\s*$", re.I)


def _temiz(parca: str) -> str:
    return " ".join(_html.unescape(re.sub(r"<[^>]+>", " ", parca or "")).split())


def _tarih(deger: str) -> str:
    m = re.match(r"([A-Z][a-z]{2}) (\d{1,2}), (\d{4})", deger or "")
    if not m or m.group(1) not in _AYLAR:
        return ""
    return "%02d.%02d.%s" % (int(m.group(2)), _AYLAR[m.group(1)], m.group(3))


def _pdf_adresi(href: str) -> str:
    p = urllib.parse.urlsplit(_html.unescape(href))
    return PDF_BASE + p.path      # the page links over http; the same file is read over https


def liste_cozumle(sayfa: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    gorulen = set()
    for no, tarih, taraflar, ozet, href in _KAYIT.findall(sayfa):
        if no in gorulen:
            continue
        gorulen.add(no)
        taraflar, ozet = _temiz(taraflar), _temiz(ozet)
        url = _pdf_adresi(href)
        out.append({"id": url, "karar_no": "BAT " + no, "taraflar": taraflar, "tarih_sayfada": _tarih(tarih),
                    "ozet": ozet, "source_url": url, "citation": kunye("BAT " + no, taraflar), "nitelik": NITELIK})
    return out


def _uyarilar(adres: str, liste_sayisi: Optional[int] = None) -> Dict[str, Any]:
    liste = [so.uyari("S4", adres=adres, **KURUM_ADLARI), so.dil_uyarisi()]
    if liste_sayisi is not None:
        liste.append(so.uyari("S9", adet=liste_sayisi, adres=LISTE))
    return so.uyari_alanlari(liste)


def _liste_oku() -> Any:
    try:
        sayfa = _http_liste.get_text(LISTE_YOLU)
    except HttpError as exc:
        return so.okunamadi(erisilemez(KURUM, exc, LISTE), LISTE)
    satirlar = liste_cozumle(sayfa)
    if not satirlar:
        return so.okunamadi(yapi_degisti(KURUM, LISTE), LISTE)
    return satirlar


def _ara(args: Dict[str, Any]) -> Dict[str, Any]:
    q = str(args.get("query") or "").strip()
    satirlar = _liste_oku()
    if isinstance(satirlar, dict):
        return satirlar
    secilen = liste_suz(satirlar, q, ("karar_no", "taraflar", "ozet")) if q else satirlar
    out: Dict[str, Any] = {"query": q, "kurum_adi": "FIBA Basketball Arbitral Tribunal (BAT)", "nitelik": NITELIK,
                           "source_url": LISTE, "listede": len(satirlar), "total": len(secilen),
                           "results": secilen[:sayi(args.get("limit"), 10, 1, 20)],
                           "note": ("FIBA'nın sayfası yalnız en yeni kararları gösterir; daha eski karar PDF adresiyle "
                                    "kurum_karari_getir(kurum='fiba_bat', id=<PDF adresi>) ile okunur.")}
    if q and not secilen:
        out["not_bulunamadi"] = ("Sorgu FIBA'nın sayfasındaki en yeni %d kararda geçmiyor; bu, kararın olmadığını "
                                 "göstermez." % len(satirlar))
    out.update(_uyarilar(LISTE, len(satirlar)))
    return out


def _getir(args: Dict[str, Any]) -> Dict[str, Any]:
    deger = str(args.get("id") or "").strip()
    kayit: Dict[str, Any] = {}
    m = _NO_SORGU.match(deger)
    if m:
        satirlar = _liste_oku()
        if isinstance(satirlar, dict):
            return satirlar
        bulunan = [s for s in satirlar if s["karar_no"] == "BAT " + m.group(1)]
        if not bulunan:
            return {"error": "BAT %s FIBA'nın sayfasındaki en yeni kararlar arasında yok; kararın PDF adresini verin."
                             % m.group(1), "error_code": "NOT_FOUND", "retry": False, "source_url": LISTE}
        kayit = bulunan[0]
        url = kayit["id"]
    else:
        aday = re.sub(r"^http://", "https://", deger, flags=re.I)
        if not (so.izinli(aday, PDF_HOST, PDF_YOLLARI) and urllib.parse.urlsplit(aday).path.lower().endswith(".pdf")):
            return gecersiz("id, kurum_karari_ara sonucundaki PDF adresidir (assets.fiba.basketball/image/upload/...) "
                            "ya da karar numarası (ör. 2401/25). Başka adres okunmaz.")
        url = PDF_BASE + urllib.parse.quote(urllib.parse.unquote(urllib.parse.urlsplit(aday).path), safe="/")
    sonuc = pdf_oku(_http_pdf, url[len(PDF_BASE):], url, KURUM)
    if isinstance(sonuc, dict):
        return so.okunamadi(sonuc, url) if sonuc.get("unavailable") else sonuc
    metin, sayfa_sayisi = sonuc
    no = re.search(r"\bBAT\s+(\d{3,5}/\d{2})\b", metin[:3000])
    karar_no = kayit.get("karar_no") or ("BAT " + no.group(1) if no else "")
    boy = so.sayfa_boyu(args.get("page_chars"))
    q = str(args.get("query") or "").strip()
    if q:
        eslesmeler = so.belge_icinde_ara(metin, q, boy)
        out: Dict[str, Any] = {"query": q, "eslesmeler": eslesmeler}
        if not eslesmeler:
            out["not_eslesme"] = "Sorgu kararın metninde geçmiyor."
    else:
        out = paginate(metin, args.get("page") or 1, boy)
    out.update({"id": url, "source_url": url, "pdf_sayfa": sayfa_sayisi, "nitelik": NITELIK, "karar_no": karar_no,
                "citation": kayit.get("citation") or karar_no})
    if not out["citation"]:
        out["not_kunye"] = "Karar numarası belgenin ilk sayfasından okunamadı; atıfta FIBA'nın sayfasını gösterin."
    out.update(_uyarilar(url))
    return out


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Karar numarası (ör. 2401/25), taraf ya da özette geçen ifade"},
    "limit": {"type": "integer", "default": 10}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "PDF adresi (assets.fiba.basketball) ya da listedeki karar numarası"},
    "query": {"type": "string", "description": "Kararın metninde arama"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="fiba_bat",
    label="FIBA BAT: Basketbol Tahkim Mahkemesi (FIBA Basketball Arbitral Tribunal) kararları",
    kind="kurum",
    notes=("Basketbolda kulüp, oyuncu ve menajer alacak uyuşmazlıkları. Canlı, dizinsiz: arama FIBA'nın sayfasındaki en "
           "yeni kararları okur (numara, taraflar, özet), getir yalnız sorulan kararın PDF'ini okur; eski kararlar PDF "
           "adresiyle. Devlet kaynağı değil; metin özgün dilde."),
    search=_ara, get=_getir, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=LISTE, nitelik=NITELIK,
)
