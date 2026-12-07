"""CAS: awards of the Court of Arbitration for Sport (Lausanne), read live, only the award the user asks for.

The body's own page ``/en/jurisprudence/recent-decisions`` lists its recent published awards in one HTML page
(about 530 links, English, French and Spanish awards together; ``<base href="/">``). A row is an anchor whose
``href`` is a PDF under ``generated\\assets\\lists\\<list id>\\`` (backslashes, as published) with the case title in
``<div class="quick-link-text"><span>``: ``CAS 2024/A/10474 FC Fotbal Club FCSB SA v. Galatasaray AS``.

Live and without an index (A72): a search reads that page once and filters it; a get reads one PDF. Nothing is kept
on the server, no list is walked PDF by PDF, and the CAS case law application (jurisprudence.tas-cas.org) is not
called: its interface is not documented. The address the user gives is read only on www.tas-cas.org under
``/generated/assets/lists/`` (``spor_ortak.izinli``). The site served no robots.txt on 07.12.2026 (the path answers
with the home page).

Citation from the record: the case title as CAS publishes it.
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from sources import Source
from sources import spor_ortak as so
from sources.kurum_ortak import HttpError, erisilemez, gecersiz, istemci, liste_suz, pdf_oku, sayi, yapi_degisti
from textx import paginate

BASE = "https://www.tas-cas.org"
HOST = "www.tas-cas.org"
LISTE_YOLU = "/en/jurisprudence/recent-decisions"
LISTE = BASE + LISTE_YOLU
PDF_YOLLARI = ("/generated/assets/lists/",)
KURUM = "CAS"
_http = istemci(BASE, [HOST])

NITELIK = "devlet kaynağı değil, uluslararası spor tahkim kurumu (Court of Arbitration for Sport, Lozan)"
KURUM_ADLARI = {"kurum_tr": "Spor Tahkim Mahkemesi (CAS, Lozan)", "kurum_az": "İdman Arbitraj Məhkəməsi (CAS, Lozanna)",
                "kurum_en": "the Court of Arbitration for Sport (CAS, Lausanne)"}

# The title is read only inside the same anchor, so a link without a title cannot borrow the next row's title.
_SATIR = re.compile(r'<a href="(\\?generated[\\/]assets[\\/]lists[\\/][^"]+?\.pdf)"[^>]*>(?:(?!</a>).)*?'
                    r'<div class="quick-link-text"[^>]*>\s*<span[^>]*>(.*?)</span>', re.S | re.I)
# "CAS 2024/A/10474", "TAS 2025/A/12062", "2024/ADD/92", "CAS AG 26/01", "CAS A1/2020": the forms on the page.
_NO = re.compile(r"(?:\b(?:CAS|TAS)\s+)?(?:\d{4}/[A-Z]{1,5}/\d{1,6}|AG\s+\d{1,3}/\d{2,4}|A\d{1,2}/\d{4})")
_NO_SORGU = re.compile(r"^\s*(?:(?:CAS|TAS)\s+)?(\d{4}/[A-Z]{1,5}/\d{1,6})\s*$", re.I)


def _pdf_adresi(href: str) -> str:
    yol = "/" + _html.unescape(href).replace("\\", "/").lstrip("/")
    return BASE + urllib.parse.quote(yol, safe="/()")


def liste_cozumle(sayfa: str) -> List[Dict[str, Any]]:
    """Award rows of the list page, in the page's order. A row counts only when its title holds a case number, so
    the media releases and bulletins on the same page stay out."""
    out: List[Dict[str, Any]] = []
    gorulen = set()
    for href, baslik in _SATIR.findall(sayfa):
        baslik = " ".join(_html.unescape(re.sub(r"<[^>]+>", " ", baslik)).split())
        nolar = [" ".join(n.split()) for n in _NO.findall(baslik)]
        if not nolar:
            continue
        url = _pdf_adresi(href)
        if url in gorulen:
            continue
        gorulen.add(url)
        out.append({"id": url, "karar_no": nolar[0], "karar_nolari": nolar, "baslik": baslik,
                    "source_url": url, "citation": baslik, "nitelik": NITELIK})
    return out


def _uyarilar(adres: str, liste_sayisi: Optional[int] = None) -> Dict[str, Any]:
    liste = [so.uyari("S4", adres=adres, **KURUM_ADLARI), so.dil_uyarisi()]
    if liste_sayisi is not None:
        liste.append(so.uyari("S9", adet=liste_sayisi, adres=LISTE))
    return so.uyari_alanlari(liste)


def _liste_oku() -> Any:
    """The list rows, or the error answer to return."""
    try:
        sayfa = _http.get_text(LISTE_YOLU)
    except HttpError as exc:
        return so.okunamadi(erisilemez(KURUM, exc, LISTE), LISTE)
    satirlar = liste_cozumle(sayfa)
    if not satirlar:
        return so.okunamadi(yapi_degisti(KURUM, LISTE), LISTE)
    return satirlar


_ILGILI = ("CAS kararına karşı iptal başvurusu İsviçre Federal Mahkemesi'ne yapılır; o kararlar için "
           "kurum_karari_ara(kurum='isvicre_federal') önerilen bağlayıcıları gösterir.")


def _ara(args: Dict[str, Any]) -> Dict[str, Any]:
    q = str(args.get("query") or "").strip()
    satirlar = _liste_oku()
    if isinstance(satirlar, dict):
        return satirlar
    secilen = liste_suz(satirlar, q, ("baslik", "karar_no")) if q else satirlar
    out: Dict[str, Any] = {"query": q, "kurum_adi": "Court of Arbitration for Sport (CAS)", "nitelik": NITELIK,
                           "source_url": LISTE, "listede": len(satirlar), "total": len(secilen),
                           "results": secilen[:sayi(args.get("limit"), 20, 1, 50)],
                           "note": ("Liste yalnız CAS'ın 'Recent decisions' sayfasındaki yayımlanmış kararlardır; metin "
                                    "için kurum_karari_getir(kurum='cas', id=<id>, query=<ifade>). Listedeki kararları "
                                    "tek tek açmayın, yalnız sorulanı açın. " + _ILGILI)}
    if q and not secilen:
        out["not_bulunamadi"] = ("Sorgu CAS'ın liste sayfasındaki %d kararın başlığında geçmiyor; bu, kararın olmadığını "
                                 "göstermez. Kararın PDF adresi biliniyorsa kurum_karari_getir ile okunur." % len(satirlar))
    out.update(_uyarilar(LISTE, len(satirlar)))
    return out


def _getir(args: Dict[str, Any]) -> Dict[str, Any]:
    deger = str(args.get("id") or "").strip()
    baslik = ""
    m = _NO_SORGU.match(deger)
    if m:
        satirlar = _liste_oku()
        if isinstance(satirlar, dict):
            return satirlar
        bulunan = [s for s in satirlar if any(m.group(1).upper() in n.upper() for n in s["karar_nolari"])]
        if not bulunan:
            return {"error": "%s CAS'ın liste sayfasında yok; kararın PDF adresini verin ya da CAS'ın sayfasına bakın."
                             % deger, "error_code": "NOT_FOUND", "retry": False, "source_url": LISTE}
        url, baslik = bulunan[0]["id"], bulunan[0]["baslik"]
    elif so.izinli(deger, HOST, PDF_YOLLARI) and urllib.parse.urlsplit(deger).path.lower().endswith(".pdf"):
        yol = urllib.parse.unquote(urllib.parse.urlsplit(deger).path)
        url = BASE + urllib.parse.quote(yol, safe="/()")
    else:
        return gecersiz("id, kurum_karari_ara sonucundaki PDF adresidir (www.tas-cas.org/generated/assets/lists/...) "
                        "ya da karar numarası (ör. CAS 2024/A/10474). Başka adres okunmaz.")
    sonuc = pdf_oku(_http, url[len(BASE):], url, KURUM)
    if isinstance(sonuc, dict):
        return so.okunamadi(sonuc, url) if sonuc.get("unavailable") else sonuc
    metin, sayfa_sayisi = sonuc
    nolar = [" ".join(n.split()) for n in _NO.findall(metin[:3000])]
    boy = so.sayfa_boyu(args.get("page_chars"))
    q = str(args.get("query") or "").strip()
    if q:
        eslesmeler = so.belge_icinde_ara(metin, q, boy)
        out: Dict[str, Any] = {"query": q, "eslesmeler": eslesmeler}
        if not eslesmeler:
            out["not_eslesme"] = "Sorgu kararın metninde geçmiyor."
    else:
        out = paginate(metin, args.get("page") or 1, boy)
    out.update({"id": url, "source_url": url, "pdf_sayfa": sayfa_sayisi, "nitelik": NITELIK,
                "karar_no": nolar[0] if nolar else "",
                "citation": baslik or (nolar[0] if nolar else ""), "ilgili": _ILGILI})
    if not out["citation"]:
        out["not_kunye"] = "Karar numarası belgenin ilk sayfasından okunamadı; atıfta CAS'ın sayfasını gösterin."
    out.update(_uyarilar(url))
    return out


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Karar numarası (ör. 2024/A/10474) ya da taraf adı; başlıkta aranır"},
    "limit": {"type": "integer", "default": 20}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "kurum_karari_ara sonucundaki PDF adresi ya da karar numarası"},
    "query": {"type": "string", "description": "Kararın metninde arama (ör. bir kavram ya da paragraf)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="cas",
    label="CAS: Spor Tahkim Mahkemesi (Court of Arbitration for Sport, Lozan) kararları",
    kind="kurum",
    notes=("CAS'ın kendi 'Recent decisions' sayfasındaki yayımlanmış kararlar; canlı, dizinsiz: arama sayfayı bir kez "
           "okur ve başlıkta süzer, getir yalnız sorulan kararın PDF'ini okur. Devlet kaynağı değil; metin özgün "
           "dilde (İngilizce, Fransızca, İspanyolca), çeviri resmî metin yerine geçmez. Kararın tamamı ve iptal "
           "başvuruları için CAS'ın ve İsviçre Federal Mahkemesi'nin sayfaları."),
    search=_ara, get=_getir, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=LISTE, nitelik=NITELIK,
)
