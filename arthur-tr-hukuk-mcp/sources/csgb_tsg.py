"""ÇSGB Çalışma Genel Müdürlüğü: toplu sözleşme görüşleri (canlı liste + yerel indeks).

The Ministry of Labour and Social Security publishes, on
``www.csgb.gov.tr/cgm/yayinlar/toplu-sozlesme-gorusleri/`` (read 07.12.2026; robots.txt answers 404), the
opinions of its Directorate General of Labour on applying public servants' collective agreements and Kamu
Görevlileri Hakem Kurulu decisions. The page is one list: each entry has a short subject (``<p class="mb-1">``)
and a PDF (``/Media/<kimlik>/<ad>.pdf``); there is no date, number or paging on the list (18 entries).

The live search reads that list (one request, kept for six hours) and filters the subjects; the date, the
number and the subject line come only from the PDF itself, so they appear once ``get`` has read it or the crawl
has indexed it, and are never guessed. The crawl indexes each PDF once (``csgb_tsg:<kimlik>``).
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from textx import paginate
from sources import Source, uc_dil
from sources.kurum_ortak import (HttpError, Onbellek, gecersiz, istemci, kunye, liste_suz, liste_tara, ozet,
                                 pdf_oku, sayi, tr_tarih)

BASE = "https://www.csgb.gov.tr"
LISTE = "/cgm/yayinlar/toplu-sozlesme-gorusleri/"
BIRIM = "Çalışma ve Sosyal Güvenlik Bakanlığı Çalışma Genel Müdürlüğü"
# csgb.gov.tr and www.csgb.gov.tr share sinir.py's csgb.gov.tr row (2 s apart, one request, daily cap).
_http = istemci(BASE, ("csgb.gov.tr",), timeout=90.0)
ALTI_SAAT = 6 * 3600.0

UYARILAR: Dict[str, Dict[str, str]] = {
    "C1": {"tr": "Bu, Çalışma Genel Müdürlüğünün toplu sözleşme hükümlerinin uygulanmasına ilişkin idari görüş "
                 "yazısıdır; yargı kararı ya da düzenleyici işlem değildir. Bakanlığın listesi yalnız sayfada "
                 "yayımlananları gösterir. Teyit: {0}",
           "az": "Bu, Əmək Baş İdarəsinin kollektiv müqavilə müddəalarının tətbiqinə dair inzibati rəy məktubudur; "
                 "məhkəmə qərarı və ya normativ akt deyil. Nazirliyin siyahısı yalnız səhifədə dərc edilənləri "
                 "göstərir. Təsdiq: {0}",
           "en": "This is an administrative opinion letter of the Directorate General of Labour on applying "
                 "collective agreement provisions; it is not a court decision or a regulatory act. The Ministry's "
                 "list shows only what is published on the page. Verify at: {0}"},
    "C2": uc_dil.VERI_CEKILEMEDI,
    "C3": {"tr": "Bakanlığın yayımladığı metinde yazının tarihi ve sayısı yer almıyor; künye konu satırıyla "
                 "verilmiştir, tarih ve sayı tahmin edilmez. Kaynak: {0}",
           "az": "Nazirliyin dərc etdiyi mətndə məktubun tarixi və nömrəsi yoxdur; istinad mövzu sətri ilə "
                 "verilib, tarix və nömrə təxmin edilmir. Mənbə: {0}",
           "en": "The text the Ministry published does not carry the letter's date or number; the citation uses "
                 "the subject line, and no date or number is guessed. Source: {0}"},
}

_OGE = re.compile(r'<li class="list-group-item list-group-item-action[^"]*">(.*?)</li>', re.S)
_KONU_P = re.compile(r'<p class="mb-1[^"]*">(.*?)</p>', re.S)
_PDF = re.compile(r'<a href="(/Media/([A-Za-z0-9]+)/[^"]+?\.pdf)"', re.I)
_SAYI = re.compile(r"Say[ıi]\s*:\s*([A-ZÇĞİÖŞÜ]?-?[0-9][0-9A-Za-z.\-/]*)")
_KONU = re.compile(r"Konu\s*:\s*(.+?)(?:\n\s*\n|\n[A-ZÇĞİÖŞÜ .]{6,}\n|$)", re.S)
_TARIH = re.compile(r"\b(\d{2})[./](\d{2})[./](\d{4})\b")


def _yazi(parca: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", parca or ""))).strip()


def _url(yol: str) -> str:
    yol = _html.unescape(yol)
    return BASE + urllib.parse.quote(urllib.parse.unquote(yol), safe="/")


# --------------------------------------------------------------------------- #
# Parsing                                                                      #
# --------------------------------------------------------------------------- #
def liste_coz(sayfa: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    gorulen = set()
    for oge in _OGE.findall(sayfa or ""):
        pdf = _PDF.search(oge)
        konu = _KONU_P.search(oge)
        if not pdf or not konu:
            continue
        kimlik = pdf.group(2)
        if kimlik in gorulen:
            continue
        gorulen.add(kimlik)
        ozet_metin = _yazi(konu.group(1))
        out.append({"id": kimlik, "konu": ozet_metin, "source_url": _url(pdf.group(1)),
                    "citation": kunye(BIRIM, "toplu sözleşme görüşü", ozet_metin)})
    return out


def belge_alanlari(metin: str) -> Dict[str, str]:
    """Number, subject line and date as the letter itself prints them; a field that is not found stays empty.

    The date is taken only from the letter's head (from the number line to the subject line), where the
    Ministry's electronic letters print it; a date further down (İlgi, references) is not the letter's date."""
    out = {"sayi": "", "konu_satiri": "", "tarih": ""}
    s = _SAYI.search(metin or "")
    if not s:
        return out
    out["sayi"] = s.group(1).rstrip(".-/")
    k = _KONU.search(metin, s.end())
    if k:
        out["konu_satiri"] = re.sub(r"\s+", " ", k.group(1)).strip()[:300]
    bas = max(0, s.start() - 160)
    son = k.start() if k else s.end() + 200
    t = _TARIH.search(metin, bas, son)
    if t:
        out["tarih"] = tr_tarih("%s.%s.%s" % t.groups())
    return out


def belge_kunyesi(alanlar: Dict[str, str], ozet_metin: str) -> str:
    """``<birim>, <tarih> tarihli ve <sayı> sayılı görüş yazısı (Konu: …)``, with only the fields the letter has."""
    tarih_sayi = ""
    if alanlar.get("tarih") and alanlar.get("sayi"):
        tarih_sayi = "%s tarihli ve %s sayılı görüş yazısı" % (alanlar["tarih"], alanlar["sayi"])
    elif alanlar.get("tarih"):
        tarih_sayi = "%s tarihli görüş yazısı" % alanlar["tarih"]
    elif alanlar.get("sayi"):
        tarih_sayi = "%s sayılı görüş yazısı" % alanlar["sayi"]
    else:
        tarih_sayi = "toplu sözleşme görüşü"
    konu = alanlar.get("konu_satiri") or ozet_metin
    return kunye(BIRIM, tarih_sayi, "Konu: %s" % konu if konu else "")


# --------------------------------------------------------------------------- #
# Tool handlers                                                                #
# --------------------------------------------------------------------------- #
def _liste() -> List[Dict[str, Any]]:
    kayitlar = liste_coz(_http.get_text(LISTE))
    if not kayitlar:
        raise ValueError("görüş listesi boş")
    return kayitlar


_ONBELLEK = Onbellek(_liste, ALTI_SAAT)


def _oku() -> Any:
    adres = BASE + LISTE
    try:
        return _ONBELLEK.al()
    except (HttpError, ValueError) as exc:
        kod = "UPSTREAM_RATE_LIMIT" if getattr(exc, "status", 0) == 429 else (
            "UPSTREAM_UNAVAILABLE" if isinstance(exc, HttpError) else "UPSTREAM_FORMAT")
        out = {"error": "ÇSGB toplu sözleşme görüşleri okunamadı: %s" % str(exc)[:300], "error_code": kod,
               "unavailable": True, "retry": kod != "UPSTREAM_FORMAT", "source_url": adres}
        return uc_dil.ekle(out, UYARILAR, ["C2"], adres)


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    liste = _oku()
    if isinstance(liste, dict):
        return liste
    q = str(args.get("query") or "").strip()
    bulunan = liste_suz(liste, q, ("konu",))
    limit = sayi(args.get("limit") or args.get("page_size"), 20)
    sayfa = sayi(args.get("page"), 1, en_cok=100)
    sonuclar = []
    for k in bulunan[(sayfa - 1) * limit: sayfa * limit]:
        r = dict(k)
        r["excerpt"] = ozet(k["konu"], q)
        sonuclar.append(r)
    adres = BASE + LISTE
    out = {"query": q, "total": len(bulunan), "page": sayfa, "results": sonuclar, "source_url": adres,
           "note": "Canlı liste (konu özetleri); tarih, sayı ve tam metin görüş yazısının PDF'inden "
                   "kurum_karari_getir(kurum='csgb_tsg', id=...) ile."}
    return uc_dil.ekle(out, UYARILAR, ["C1"], adres)


def _belge(k: Dict[str, Any]) -> Any:
    sonuc = pdf_oku(_http, k["source_url"], k["source_url"], BIRIM)
    if isinstance(sonuc, dict):
        return sonuc
    metin, sayfa_sayisi = sonuc
    alanlar = belge_alanlari(metin)
    return {"metin": metin, "sayfa": sayfa_sayisi, "alanlar": alanlar,
            "citation": belge_kunyesi(alanlar, k["konu"])}


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip()
    if kimlik.startswith("csgb_tsg:"):
        kimlik = kimlik[len("csgb_tsg:"):]
    if not re.fullmatch(r"[A-Za-z0-9]{4,20}", kimlik):
        return gecersiz("id, kurum_karari_ara sonucundaki kimliktir (ör. njndczc2).")
    liste = _oku()
    if isinstance(liste, dict):
        return liste
    k = next((x for x in liste if x["id"] == kimlik), None)
    if k is None:
        return {"error": "ÇSGB toplu sözleşme görüşleri listesinde %s yok (sayfadan kaldırılmış olabilir)." % kimlik,
                "error_code": "NOT_FOUND", "retry": False, "source_url": BASE + LISTE}
    b = _belge(k)
    if "error_code" in b:
        return uc_dil.ekle(b, UYARILAR, ["C2"], k["source_url"]) if b.get("unavailable") else b
    out = paginate(b["metin"], args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": kimlik, "konu": k["konu"], "date": b["alanlar"]["tarih"], "sayi": b["alanlar"]["sayi"],
                "pdf_pages": b["sayfa"], "source_url": k["source_url"], "citation": b["citation"]})
    # Most published letters are the Ministry's cleaned copies without the head (number, date): say so.
    eksik = [] if (b["alanlar"]["tarih"] or b["alanlar"]["sayi"]) else ["C3"]
    return uc_dil.ekle(out, UYARILAR, ["C1"] + eksik, k["source_url"])


def crawl(index, limit: int = 30, log=print, **_: Any) -> Dict[str, Any]:
    """Indexes each opinion's PDF once; the list itself is read live."""
    liste = _liste()

    def kayit(k: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        b = _belge(k)
        if "error_code" in b:
            if b["error_code"] in ("UPSTREAM_UNAVAILABLE", "UPSTREAM_RATE_LIMIT"):
                raise HttpError(0, k["source_url"], b["error"].encode("utf-8"))
            return None
        t = b["alanlar"]["tarih"]
        iso = "%s-%s-%s" % (t[6:], t[3:5], t[:2]) if len(t) == 10 else ""
        return {"ref": k["ref"], "url": k["source_url"], "lang": "tr", "date": iso, "status": "gorus",
                "court": BIRIM, "title": "ÇSGB toplu sözleşme görüşü: %s" % k["konu"][:200], "body": b["metin"],
                "citation": b["citation"],
                "meta": {"kurum": "csgb_tsg", "tur": "toplu_sozlesme_gorusu", "sayi": b["alanlar"]["sayi"],
                         "konu": k["konu"], "metin": "pdf"}}

    adaylar = [dict(k, ref="csgb_tsg:" + k["id"]) for k in liste]
    return liste_tara(index, "csgb_tsg", adaylar, kayit, limit, log)


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Görüşün konusunda aranacak sözcükler (ör. ek ödeme, toplu taşıma "
                                              "kartı, koruma ve güvenlik, özel hizmet tazminatı). Boş: bütün liste."},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Arama sonucundaki kimlik (ör. njndczc2)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="csgb_tsg", label="ÇSGB Çalışma Genel Müdürlüğü: toplu sözleşme görüşleri", kind="kurum",
    notes="Kamu görevlileri toplu sözleşmesi ve Kamu Görevlileri Hakem Kurulu kararlarının uygulanmasına ilişkin "
          "idari görüş yazıları. Canlı liste (konu) + yerel indeks (PDF tam metni); tarih ve sayı PDF'ten.",
    search=search, get=get, crawl=crawl, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA,
    homepage=BASE + LISTE,
)
