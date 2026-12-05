"""AİHM kararlarının Adalet Bakanlığı Türkçe çevirileri (inhak.adalet.gov.tr, İnsan Hakları Dairesi Başkanlığı).

``/Home/TumHaberler/3`` ("AİHM Kararları Arşivi") lists every translated judgment and decision on one page: one
row per case, ``<a href='/Home/SayfaDetay/<slug>'>Yaramuş / Türkiye</a>`` and the decision date (572 rows on
05.12.2026). The case page links the translation PDF under ``/Resimler/SayfaDokuman/``. The PDF opens with the
Ministry's own note on the translation's status (``Bu gayri resmî çeviri ... Mahkeme açısından bağlayıcılığı
bulunmamaktadır``), the Section, the decision type and ``Başvuru No. 41852/23``.

Every result carries ``kaynak``: whose translation it is, that the binding text is the Court's own on HUDOC,
and, once the PDF is read, the translation note in the Ministry's words and the application number from it.
Search filters the list (case name, date); ``get`` reads the PDF; ``crawl`` indexes the PDFs so the reasoning
is searchable and the application number reaches the search results.
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from textx import paginate
from sources import Source
from sources.kurum_ortak import (HttpError, Onbellek, erisilemez, gecersiz, istemci, kunye, liste_suz,
                                 liste_tara, ozet, pdf_oku, sayi, tr_tarih, yapi_degisti)

BASE = "https://inhak.adalet.gov.tr"
LISTE = "/Home/TumHaberler/3"
SAYFA = BASE + LISTE
HUDOC = "https://hudoc.echr.coe.int"
KURUM = "Adalet Bakanlığı İnsan Hakları Dairesi Başkanlığı (AİHM karar çevirileri)"
KAYNAK = ("Adalet Bakanlığı İnsan Hakları Dairesi Başkanlığının Türkçe çevirisi; bağlayıcı metin HUDOC'ta "
          "(Mahkemenin İngilizce ya da Fransızca metni): %s")

_http = istemci(BASE, ("inhak.adalet.gov.tr",), timeout=60.0)

_TABLO = re.compile(r'<table[^>]+id="example".*?</table>', re.S)
_SATIR = re.compile(r"""<a href=['"]/Home/SayfaDetay/([^'"]+)['"]>\s*(.*?)</a>\s*</td>\s*<td>\s*([^<]*?)\s*</td>""",
                    re.S)
_PDF = re.compile(r"""href=['"](/Resimler/SayfaDokuman/[^'"]+?\.pdf)['"]""", re.I)
_BASVURU = re.compile(r"Başvuru\s+(?:No(?:su|ları)?|Numarası|Numaraları)\s*[.:]?\s*"
                      r"((?:\d{1,6}/\d{2}(?:\s*(?:,|ve)\s*)?)+)", re.I)
_BOLUM = re.compile(r"^\s*((?:BİRİNCİ|İKİNCİ|ÜÇÜNCÜ|DÖRDÜNCÜ|BEŞİNCİ)\s+BÖLÜM|BÜYÜK DAİRE)\s*$", re.M)
_NOT = re.compile(r"(Bu (?:gayri ?resmî|gayri ?resmi|resmî|resmi)? ?çeviri.*?bulunmamaktadır\.)", re.S | re.I)
_KIMLIK = re.compile(r"^(?:aihm_ceviri:)?karar:([A-Za-z0-9_-]{3,160})$")


def _yazi(parca: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", parca or ""))).strip()


def _iso(tarih: str) -> str:
    m = re.match(r"^(\d{2})\.(\d{2})\.(\d{4})$", tarih)
    return "%s-%s-%s" % (m.group(3), m.group(2), m.group(1)) if m else ""


def hudoc(basvuru_no: str = "") -> str:
    """HUDOC address; with an application number, HUDOC's own search for it."""
    if not basvuru_no:
        return HUDOC
    no = basvuru_no.split(",")[0].split(" ve ")[0].strip()
    return HUDOC + "/eng#" + urllib.parse.quote('{"appno":["%s"]}' % no, safe=":/")


def kararlar(sayfa: str) -> List[Dict[str, Any]]:
    """The archive rows, newest first as published."""
    t = _TABLO.search(sayfa)
    if not t:
        return []
    out: List[Dict[str, Any]] = []
    gorulen = set()
    for m in _SATIR.finditer(t.group(0)):
        slug, ad, tarih = m.group(1).strip(), _yazi(m.group(2)), tr_tarih(_yazi(m.group(3)))
        if slug in gorulen or not ad:
            continue
        gorulen.add(slug)
        out.append({"id": "karar:%s" % slug, "dava_adi": ad, "karar_tarihi": tarih, "date": _iso(tarih),
                    "sayfa_url": BASE + "/Home/SayfaDetay/" + urllib.parse.quote(slug),
                    "citation": kunye("AİHM", ad, "%s tarihli karar" % tarih if tarih else "",
                                      "Adalet Bakanlığı Türkçe çevirisi"),
                    "kaynak": KAYNAK % HUDOC})
    return out


def pdf_alanlari(metin: str) -> Dict[str, str]:
    """Fields the translation states itself: application number(s), Section, decision type, translation note."""
    alan: Dict[str, str] = {}
    m = _BASVURU.search(metin[:4000])
    if m:
        alan["basvuru_no"] = re.sub(r"\s+", " ", m.group(1)).strip(" ,")
    m = _BOLUM.search(metin[:3000])
    if m:
        alan["bolum"] = m.group(1).strip()
        sonraki = metin[m.end():m.end() + 200].strip().splitlines()
        if sonraki and "KARAR" in sonraki[0].upper():
            alan["karar_turu"] = sonraki[0].strip()
    m = _NOT.search(metin[:1500])
    if m:
        alan["ceviri_notu"] = re.sub(r"\s+", " ", m.group(1)).strip()
    return alan


def kunye_kur(k: Dict[str, Any], alan: Dict[str, str]) -> str:
    """Section and decision type as the translation writes them (upper case kept: Python's case mapping
    breaks the Turkish dotted İ)."""
    no = alan.get("basvuru_no")
    return kunye("AİHM", alan.get("bolum", ""), k["dava_adi"], "Başvuru No. %s" % no if no else "",
                 k.get("karar_tarihi", ""), alan.get("karar_turu", ""), "Adalet Bakanlığı Türkçe çevirisi")


def kaynak_kur(alan: Dict[str, str]) -> str:
    satir = KAYNAK % hudoc(alan.get("basvuru_no", ""))
    if alan.get("ceviri_notu"):
        satir += ". Çevirinin kendi notu: \"%s\"" % alan["ceviri_notu"]
    return satir


def _yukle() -> List[Dict[str, Any]]:
    out = kararlar(_http.get_text(LISTE))
    if not out:
        raise ValueError("arşiv tablosu yok")
    return out


_liste = Onbellek(_yukle)


def _liste_al() -> Any:
    try:
        return _liste.al()
    except HttpError as exc:
        return erisilemez(KURUM, exc, SAYFA)
    except ValueError:
        return yapi_degisti(KURUM, SAYFA)


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    q = (args.get("query") or "").strip()
    limit = sayi(args.get("limit") or args.get("page_size"), 20)
    sayfa = sayi(args.get("page"), 1, en_cok=100)
    kayitlar = _liste_al()
    if isinstance(kayitlar, dict):
        return kayitlar
    yil = str(args.get("year") or "").strip()
    bas, son = str(args.get("date_from") or ""), str(args.get("date_to") or "")
    kayitlar = [k for k in kayitlar if (not yil or k["date"].startswith(yil))
                and (not bas or k["date"] >= bas) and (not son or (k["date"] and k["date"] <= son))]
    bulunan = liste_suz(kayitlar, q, ("dava_adi",))
    sonuclar = []
    for k in bulunan[(sayfa - 1) * limit: sayfa * limit]:
        s = dict(k)
        s["excerpt"] = ozet(s["dava_adi"], q)
        sonuclar.append(s)
    return {"query": q, "total": len(bulunan), "page": sayfa, "results": sonuclar, "source_url": SAYFA,
            "kaynak": KAYNAK % HUDOC,
            "note": "Arama çeviri arşivinde dava adında (ör. 'Yaramuş', 'Türkiye'). Başvuru numarası, Bölüm ve "
                    "çevirinin kendi notu karar metninden: ilk sonuçlarda doldurulur, ötekiler için "
                    "kurum_karari_getir(kurum='aihm_ceviri', id=...). "
                    "Gerekçede arama için semantik_ara(kurum='aihm_ceviri'). Alıntıdan önce bağlayıcı metni "
                    "HUDOC'ta karşılaştırın."}


def _pdf_yolu(k: Dict[str, Any]) -> Any:
    try:
        sayfa = _http.get_text(k["sayfa_url"][len(BASE):])
    except HttpError as exc:
        return erisilemez(KURUM, exc, k["sayfa_url"])
    m = _PDF.search(sayfa)
    if not m:
        return yapi_degisti(KURUM, k["sayfa_url"])
    return urllib.parse.quote(urllib.parse.unquote(_html.unescape(m.group(1))))


# Fields read from a translation's PDF, by result id: the archive is a few hundred decisions, so this stays small.
_alanlar: Dict[str, Dict[str, str]] = {}
ALAN_TAMAMLA = 3


def _alan_oku(k: Dict[str, Any]) -> Any:
    if k["id"] in _alanlar:
        return _alanlar[k["id"]]
    yol = _pdf_yolu(k)
    if isinstance(yol, dict):
        return yol
    sonuc = pdf_oku(_http, yol, BASE + yol, KURUM)
    if isinstance(sonuc, dict):
        return sonuc
    _alanlar[k["id"]] = pdf_alanlari(sonuc[0])
    return _alanlar[k["id"]]


def alanlari_tamamla(out: Dict[str, Any], en_cok: int = ALAN_TAMAMLA) -> None:
    """Application number, Section and the translation's note for the first results the index did not fill.

    The archive list carries only the case name and date; the number is printed in the PDF. The first
    ``en_cok`` results are read live (two polite requests each, then cached); the rest say where it is."""
    okunan = 0
    for r in out.get("results") or []:
        if r.get("basvuru_no"):
            continue
        if okunan >= en_cok:
            r["basvuru_no_notu"] = ("Başvuru numarası ve çevirinin kendi niteleme notu karar metninde: "
                                    "kurum_karari_getir(kurum='aihm_ceviri', id=...).")
            continue
        okunan += 1
        alan = _alan_oku(r)
        if isinstance(alan, dict) and alan.get("error_code"):
            r["basvuru_no_notu"] = "Karar metni şu an okunamadı (%s); numara getir ile." % alan["error_code"]
            if alan["error_code"] in ("UPSTREAM_UNAVAILABLE", "UPSTREAM_RATE_LIMIT"):
                en_cok = okunan
            continue
        r.update(alan)
        r.update({"citation": kunye_kur(r, alan), "kaynak": kaynak_kur(alan), "hudoc": hudoc(alan.get("basvuru_no", ""))})


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip()
    m = _KIMLIK.match(kimlik)
    if not m:
        return gecersiz("id, kurum_karari_ara sonucundaki kimliktir (ör. karar:yaramus-turkiye29092026105034).")
    kayitlar = _liste_al()
    if isinstance(kayitlar, dict):
        return kayitlar
    k = next((x for x in kayitlar if x["id"] == "karar:%s" % m.group(1)), None)
    if k is None:
        return {"error": "Çeviri arşivinde %s yok." % kimlik, "error_code": "NOT_FOUND", "retry": False,
                "source_url": SAYFA}
    yol = _pdf_yolu(k)
    if isinstance(yol, dict):
        yol.update({"citation": k["citation"], "kaynak": k["kaynak"]})
        return yol
    sonuc = pdf_oku(_http, yol, BASE + yol, KURUM)
    if isinstance(sonuc, dict):
        sonuc.update({"citation": k["citation"], "kaynak": k["kaynak"]})
        return sonuc
    metin, sayfa_sayisi = sonuc
    alan = _alanlar[k["id"]] = pdf_alanlari(metin)
    out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": k["id"], "source_url": BASE + yol, "sayfa_url": k["sayfa_url"], "dava_adi": k["dava_adi"],
                "karar_tarihi": k["karar_tarihi"], "citation": kunye_kur(k, alan), "kaynak": kaynak_kur(alan),
                "hudoc": hudoc(alan.get("basvuru_no", "")), "pdf_sayfa": sayfa_sayisi, **alan})
    return out


def crawl(index, limit: int = 100, log=print, **_: Any) -> Dict[str, Any]:
    kayitlar = _yukle()

    def kayit(k: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        yol = _pdf_yolu(k)
        if isinstance(yol, dict):
            if yol.get("error_code") in ("UPSTREAM_UNAVAILABLE", "UPSTREAM_RATE_LIMIT"):
                raise HttpError(0, k["sayfa_url"], yol["error"].encode("utf-8"))
            return None
        sonuc = pdf_oku(_http, yol, BASE + yol, KURUM)
        if isinstance(sonuc, dict):
            if sonuc.get("error_code") in ("UPSTREAM_UNAVAILABLE", "UPSTREAM_RATE_LIMIT"):
                raise HttpError(0, BASE + yol, sonuc["error"].encode("utf-8"))
            return None
        alan = pdf_alanlari(sonuc[0])
        return {"ref": k["ref"], "url": BASE + yol, "lang": "tr", "date": k["date"], "status": "ceviri",
                "court": "AİHM", "title": "AİHM %s (%s) Türkçe çeviri" % (k["dava_adi"], k["karar_tarihi"]),
                "body": sonuc[0], "citation": kunye_kur(k, alan),
                "meta": {"kurum": "aihm_ceviri", "metin": "pdf", "kaynak": kaynak_kur(alan), **alan}}

    adaylar = [dict(k, ref="aihm_ceviri:" + k["id"]) for k in kayitlar]
    return liste_tara(index, "aihm_ceviri", adaylar, kayit, limit, log)


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Dava adı (ör. 'Yaramuş', 'Kavala')"},
    "year": {"type": "integer"},
    "date_from": {"type": "string", "description": "YYYY-MM-DD karar tarihi"},
    "date_to": {"type": "string", "description": "YYYY-MM-DD"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "kurum_karari_ara sonucundaki kimlik (karar:<sayfa adı>)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="aihm_ceviri", label="AİHM kararlarının Adalet Bakanlığı Türkçe çevirileri", kind="kurum",
    notes="Canlı + yerel indeks. Türkiye hakkındaki AİHM karar ve kabul edilebilirlik kararlarının Adalet "
          "Bakanlığı İnsan Hakları Dairesi Başkanlığınca yapılan Türkçe çevirileri. Bağlayıcı metin HUDOC'ta; "
          "çevirinin statüsü her belgenin kendi notunda.",
    search=search, get=get, crawl=crawl, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=SAYFA,
)
