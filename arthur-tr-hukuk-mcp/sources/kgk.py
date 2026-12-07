"""KGK (Kamu Gözetimi, Muhasebe ve Denetim Standartları Kurumu): Kurul kararları, canlı.

What the Authority publishes on www.kgk.gov.tr (read 07.12.2026; robots.txt is not served, the address answers
with the site's own 404 page):

* ``/DynamicContentDetail/5115/Kurul-Kararları`` lists four groups: Standartlar, Eğitim ve Yetkilendirme,
  Gözetim, Diğer;
* each group page lists cards (``<a class='dynamic-content-link' data-href=...>``) that lead to a PDF on the
  Authority's site, to a Resmî Gazete PDF (``www.resmigazete.gov.tr/eskiler/YYYY/MM/YYYYMMDD-N.pdf``) or to a
  further page of the same kind (ilke kararları, ücret kararları, a single decision written on the page).

The tree (the entry page, the group pages and one level of further pages, about 15 pages) is read once and
kept for twelve hours; every request goes through the same per host limiter as the other institutions. A search
filters the card titles; the full text comes from ``get``: a KGK PDF is read here, a Resmî Gazete decision is
pointed at ``resmi_gazete_getir`` (the official text is read there, not copied twice), a further page gives
its own cards and text. No local index: the list is small and its titles carry the subject (T070 report).
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from textx import html_to_text, paginate
from sources import Source, uc_dil
from sources.kurum_ortak import HttpError, Onbellek, gecersiz, istemci, kunye, liste_suz, ozet, pdf_oku, sayi, tr_tarih

BASE = "https://www.kgk.gov.tr"
KURUM = "Kamu Gözetimi, Muhasebe ve Denetim Standartları Kurumu"
GIRIS = "/DynamicContentDetail/5115/Kurul-Kararlar%C4%B1"
# kgk.gov.tr and www.kgk.gov.tr share sinir.py's kgk.gov.tr row (2 s apart, one request, daily cap).
_http = istemci(BASE, ("kgk.gov.tr",), timeout=90.0)
ON_IKI_SAAT = 12 * 3600.0
EN_COK_ALT_SAYFA = 15

UYARILAR: Dict[str, Dict[str, str]] = {
    "K1": {"tr": "Arama KGK'nin Kurul Kararları sayfasında ve onun bir alt düzeyindeki sayfalarda yayımlanan "
                 "kararların başlıklarındadır; yayımlanmamış karar bulunmaz. Tam metin kurum_karari_getir ile. "
                 "Teyit: {0}",
           "az": "Axtarış KGK-nin Şura Qərarları səhifəsində və onun bir alt səviyyəsindəki səhifələrdə dərc "
                 "edilmiş qərarların başlıqlarındadır; dərc edilməmiş qərar tapılmır. Tam mətn kurum_karari_getir "
                 "ilə. Təsdiq: {0}",
           "en": "The search covers the titles of decisions published on KGK's Board Decisions page and the pages "
                 "one level below it; unpublished decisions are not found. Full text through kurum_karari_getir. "
                 "Verify at: {0}"},
    "K2": uc_dil.VERI_CEKILEMEDI,
    "K3": {"tr": "Bu karar Resmî Gazete'de yayımlanmıştır; resmî metni resmi_gazete_getir aracıyla şu adresten "
                 "okuyunuz: {0}",
           "az": "Bu qərar Türkiyə Rəsmi Qəzetində dərc edilib; rəsmi mətni resmi_gazete_getir aləti ilə bu "
                 "ünvandan oxuyun: {0}",
           "en": "This decision was published in the Official Gazette; read the official text with "
                 "resmi_gazete_getir at: {0}"},
}

_KART = re.compile(r"<a class=(['\"])dynamic-content-link[^>]*?data-href=(['\"])(.*?)\2[^>]*>(.*?)</a>", re.S)
_ICERIK = re.compile(r'<div class="v2-page-content">(.*?)<div data-role="footer"', re.S)
_BASLIK = re.compile(r'<div class="v2-page-title">(.*?)</div>', re.S)
_TARIH = re.compile(r"\((\d{1,2})[./](\d{1,2})[./](\d{4})\)")
_RG = re.compile(r"resmigazete\.gov\.tr/eskiler/(\d{4})/(\d{2})/(\d{4})(\d{2})(\d{2})(?:-\d+)?\.pdf", re.I)
_SAYFA_YOLU = re.compile(r"^/DynamicContentDetail/(\d+)(?:/|$)")


def _yazi(parca: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", parca or ""))).strip()


def adres(href: str) -> str:
    """A card's address made absolute and quoted the same way every time (KGK mixes both forms)."""
    href = _html.unescape((href or "").strip())
    if href.startswith("/"):
        href = BASE + href
    p = urllib.parse.urlsplit(href)
    netloc = p.netloc.lower()
    if netloc == "kgk.gov.tr":
        netloc = "www.kgk.gov.tr"
    yol = urllib.parse.quote(urllib.parse.unquote(p.path), safe="/()")
    return urllib.parse.urlunsplit(("https", netloc, yol, p.query, ""))


def bicim(url: str) -> str:
    """``resmi_gazete``, ``pdf`` (on KGK's site), ``sayfa`` (a further KGK page) or ``""`` (anything else)."""
    p = urllib.parse.urlsplit(url)
    if p.netloc.endswith("resmigazete.gov.tr"):
        return "resmi_gazete"
    if not p.netloc.endswith("kgk.gov.tr"):
        return ""
    if p.path.lower().endswith(".pdf"):
        return "pdf"
    return "sayfa" if _SAYFA_YOLU.match(p.path) else ""


def rg_tarihi(url: str) -> str:
    m = _RG.search(url or "")
    return "%s.%s.%s" % (m.group(5), m.group(4), m.group(3)) if m else ""


# --------------------------------------------------------------------------- #
# Parsing                                                                      #
# --------------------------------------------------------------------------- #
def sayfa_coz(html: str) -> Dict[str, Any]:
    """``{"baslik", "kartlar": [{baslik, url, bicim}], "metin"}`` of one KGK content page."""
    icerik = _ICERIK.search(html or "")
    govde = icerik.group(1) if icerik else ""
    baslik = _BASLIK.search(html or "")
    kartlar: List[Dict[str, str]] = []
    gorulen = set()
    for m in _KART.finditer(govde):
        url = adres(m.group(3))
        ad = _yazi(m.group(4))
        b = bicim(url)
        if not ad or not b or url in gorulen:
            continue
        gorulen.add(url)
        kartlar.append({"baslik": ad, "url": url, "bicim": b})
    metin = html_to_text(_KART.sub(" ", govde)) if govde else ""
    metin = re.sub(r"Sayfa: \d+ / \d+", " ", metin).strip()
    return {"baslik": _yazi(baslik.group(1)) if baslik else "", "kartlar": kartlar, "metin": metin}


def kayit(kart: Dict[str, str], grup: str, ust: str = "") -> Dict[str, Any]:
    """One card as a search result: title, date written in the title, Resmî Gazete date from the address."""
    t = _TARIH.search(kart["baslik"])
    tarih = tr_tarih("%s.%s.%s" % t.groups()) if t else ""
    rg = rg_tarihi(kart["url"]) if kart["bicim"] == "resmi_gazete" else ""
    k = {"id": kart["url"], "baslik": kart["baslik"], "grup": grup, "bicim": kart["bicim"], "tarih": tarih,
         "source_url": kart["url"]}
    if ust:
        k["ust_sayfa"] = ust
    if rg:
        k["resmi_gazete_tarihi"] = rg
    # The date is part of the title as KGK writes it; it is not repeated.
    k["citation"] = kunye(KURUM, kart["baslik"], "Resmî Gazete %s" % rg if rg else "")
    return k


# --------------------------------------------------------------------------- #
# The tree                                                                     #
# --------------------------------------------------------------------------- #
def _agac() -> Dict[str, Any]:
    giris = sayfa_coz(_http.get_text(GIRIS))
    gruplar = [k for k in giris["kartlar"] if k["bicim"] == "sayfa"]
    if not gruplar:
        raise ValueError("Kurul Kararları sayfasında grup yok")
    kayitlar: List[Dict[str, Any]] = []
    sayfalar: Dict[str, Dict[str, Any]] = {}
    alt: List[Tuple[Dict[str, str], str]] = []
    for g in gruplar:
        s = sayfa_coz(_http.get_text(g["url"]))
        sayfalar[g["url"]] = s
        for kart in s["kartlar"]:
            kayitlar.append(kayit(kart, g["baslik"]))
            if kart["bicim"] == "sayfa":
                alt.append((kart, g["baslik"]))
    for kart, grup in alt[:EN_COK_ALT_SAYFA]:
        try:
            s = sayfa_coz(_http.get_text(kart["url"]))
        except HttpError:
            continue
        sayfalar[kart["url"]] = s
        for k in s["kartlar"]:
            if k["url"] not in {x["id"] for x in kayitlar}:
                kayitlar.append(kayit(k, grup, ust=kart["baslik"]))
    return {"kayitlar": kayitlar, "sayfalar": sayfalar, "gruplar": [g["baslik"] for g in gruplar],
            "atlanan_alt_sayfa": max(len(alt) - EN_COK_ALT_SAYFA, 0)}


_ONBELLEK = Onbellek(_agac, ON_IKI_SAAT)


def _hata(exc: Exception, url: str) -> Dict[str, Any]:
    kod = "UPSTREAM_RATE_LIMIT" if getattr(exc, "status", 0) == 429 else (
        "UPSTREAM_UNAVAILABLE" if isinstance(exc, HttpError) else "UPSTREAM_FORMAT")
    out = {"error": "KGK sayfası okunamadı: %s" % str(exc)[:300], "error_code": kod, "unavailable": True,
           "retry": kod != "UPSTREAM_FORMAT", "source_url": url}
    return uc_dil.ekle(out, UYARILAR, ["K2"], url)


# --------------------------------------------------------------------------- #
# Tool handlers                                                                #
# --------------------------------------------------------------------------- #
def search(args: Dict[str, Any]) -> Dict[str, Any]:
    giris = BASE + GIRIS
    try:
        agac = _ONBELLEK.al()
    except (HttpError, ValueError) as exc:
        return _hata(exc, giris)
    q = str(args.get("query") or "").strip()
    bulunan = liste_suz(agac["kayitlar"], q, ("baslik", "grup", "ust_sayfa"))
    yil = str(args.get("year") or "").strip()
    if yil:
        bulunan = [k for k in bulunan if k["tarih"].endswith(yil) or k.get("resmi_gazete_tarihi", "").endswith(yil)]
    limit = sayi(args.get("limit") or args.get("page_size"), 20)
    sayfa = sayi(args.get("page"), 1, en_cok=100)
    sonuclar = []
    for k in bulunan[(sayfa - 1) * limit: sayfa * limit]:
        r = dict(k)
        r["excerpt"] = ozet(k["baslik"], q)
        sonuclar.append(r)
    out = {"query": q, "total": len(bulunan), "page": sayfa, "results": sonuclar, "source_url": giris,
           "gruplar": agac["gruplar"],
           "note": "Canlı: KGK'nin Kurul Kararları sayfası ve bir alt düzeyi, on iki saatte bir yeniden okunur. "
                   "Tam metin kurum_karari_getir(kurum='kgk', id=<sonuçtaki id>) ile."}
    return uc_dil.ekle(out, UYARILAR, ["K1"], giris)


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip()
    if kimlik.startswith("kgk:"):
        kimlik = kimlik[len("kgk:"):]
    url = adres(kimlik) if kimlik.startswith(("http", "/")) else ""
    tur = bicim(url) if url else ""
    if not tur:
        return gecersiz("id, kurum_karari_ara sonucundaki adrestir (www.kgk.gov.tr ya da www.resmigazete.gov.tr).")
    if tur == "resmi_gazete":
        bilinen = _bilinen(url)
        rg = rg_tarihi(url)
        out = {"id": url, "bicim": tur, "source_url": url, "resmi_gazete_tarihi": rg,
               "title": bilinen.get("baslik", ""), "date": bilinen.get("tarih", ""),
               "citation": bilinen.get("citation") or kunye(KURUM, "Kurul kararı", "Resmî Gazete %s" % rg if rg else ""),
               "sonraki_adim": {"arac": "resmi_gazete_getir", "url": url},
               "note": "Karar Resmî Gazete'de yayımlanmış; metin resmî PDF'ten resmi_gazete_getir ile okunur."}
        return uc_dil.ekle(out, UYARILAR, ["K3"], url)
    if tur == "pdf":
        sonuc = pdf_oku(_http, url, url, KURUM)
        if isinstance(sonuc, dict):
            return uc_dil.ekle(sonuc, UYARILAR, ["K2"], url) if sonuc.get("unavailable") else sonuc
        metin, sayfa_sayisi = sonuc
        out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
        bilinen = _bilinen(url)
        out.update({"id": url, "bicim": tur, "pdf_pages": sayfa_sayisi, "source_url": url,
                    "title": bilinen.get("baslik", ""), "date": bilinen.get("tarih", ""),
                    "citation": bilinen.get("citation") or kunye(KURUM, "KGK internet sitesi")})
        return out
    agac = _ONBELLEK.varsa()
    s = agac["sayfalar"].get(url) if agac else None
    try:
        if s is None:
            s = sayfa_coz(_http.get_text(url))
    except HttpError as exc:
        return _hata(exc, url)
    bilinen = _bilinen(url)
    baslik = s["baslik"] or bilinen.get("baslik", "")
    out = paginate(s["metin"], args.get("page") or 1, int(args.get("page_chars") or 8000)) if s["metin"] else {}
    out.update({"id": url, "bicim": tur, "title": baslik, "source_url": url,
                "results": [kayit(k, bilinen.get("grup", ""), ust=baslik) for k in s["kartlar"]],
                "citation": kunye(KURUM, baslik, "KGK internet sitesi")})
    if not s["kartlar"] and not s["metin"]:
        return _hata(ValueError("sayfada metin ya da karar bağlantısı yok"), url)
    return out


def _bilinen(url: str) -> Dict[str, Any]:
    """The search's record for ``url`` if the tree is already held; a get never walks the tree (no extra requests)."""
    agac = _ONBELLEK.varsa()
    return next((k for k in agac["kayitlar"] if k["id"] == url), {}) if agac else {}


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Karar başlığında aranacak sözcükler (ör. konkordato, rotasyon, "
                                              "KAYİK, ücret). Boş: bütün liste."},
    "year": {"type": "integer", "description": "Başlıktaki tarihin ya da Resmî Gazete tarihinin yılı"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Arama sonucundaki id (KGK PDF'i, KGK sayfası ya da Resmî Gazete adresi)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="kgk", label="KGK (Kamu Gözetimi, Muhasebe ve Denetim Standartları Kurumu): Kurul kararları",
    kind="kurum",
    notes="Canlı: Kurul Kararları sayfası (Standartlar, Eğitim ve Yetkilendirme, Gözetim, Diğer) ve bir alt "
          "düzeyi. KGK PDF'i burada okunur; Resmî Gazete'de yayımlanan karar resmi_gazete_getir'e yönlendirilir.",
    search=search, get=get, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=BASE + GIRIS,
)
