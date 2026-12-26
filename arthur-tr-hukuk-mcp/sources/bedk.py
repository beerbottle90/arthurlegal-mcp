"""Bilgi Edinme Değerlendirme Kurulu (BEDK) emsal kararları: the Board's book, in the local index.

The Board does not publish a decision list. Its "Kararlar" page (bedk.adalet.gov.tr) says the leading decisions
are published inside its book "BEDK Kararları Işığında Bilgi Edinme Hakkı Kanunu" and links the PDF (4th
edition, June 2026: 3.3 MB, 676 pages, text layer). The book walks through Law 4982 article by article; each
article's chapter holds the article, the Board's explanation and numbered examples::

    Bilgi Verme Yükümlülüğü (Madde 5)                  running header of every page
    476                                                 printed page number
    ÖRNEK-8 (12/12/2024 tarihli ve 2024/2174 sayılı     example heading, date and number when given
    karar)
    I. İTİRAZ VE KONUSU ...

About 199 examples; the older ones are headed only "ÖRNEK-1" without date or number, and the citation then
says so instead of guessing them. Annex 1 holds the Board's principle decisions in force (2012/3 to 2025/1).
The examples are anonymised in the book (``…``) and stay so.

No live search: ``crawl`` reads the Kararlar page (one request), downloads the book only when its address
changed (the address carries the upload stamp), splits it and indexes every example, every article's
explanation and every principle decision. The search runs in the local index (server ``_yerel_kurum_ara``).
Every answer says the book is the Board's selection, not its archive.
"""

from __future__ import annotations

import hashlib
import html as _html
import io
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from textx import HAS_PYPDF, clean_ws, tr_fold
from sources import Source, uc_dil
from sources.kurum_ortak import istemci, kunye

BASE = "https://bedk.adalet.gov.tr"
KARARLAR = "/SayfaDetay/kararlar13072021121109"
SAYFA = BASE + KARARLAR
KURUL = "Bilgi Edinme Değerlendirme Kurulu"
KITAP_ADI = "Bilgi Edinme Değerlendirme Kurulu Kararları Işığında Bilgi Edinme Hakkı Kanunu"

# bedk.adalet.gov.tr has its own sinir.py row (2 s apart, a low daily cap); it does not share Bedesten's limit.
_http = istemci(BASE, ("bedk.adalet.gov.tr",), timeout=180.0)

UYARILAR: Dict[str, Dict[str, str]] = {
    "B1": {"tr": "Bu kayıt Bilgi Edinme Değerlendirme Kurulunun kitabındandır: kurulun seçtiği örnek kararlardır, "
                 "tam arşiv değildir. Kurulun kararlar sayfası: {0}",
           "az": "Bu qeyd Bilgi Edinme Değerlendirme Kurulunun (BEDK) kitabındandır: şuranın seçdiyi nümunə "
                 "qərarlardır, tam arxiv deyil. Şuranın qərarlar səhifəsi: {0}",
           "en": "This record comes from the book of the Bilgi Edinme Değerlendirme Kurulu (BEDK, the Turkish "
                 "information access review board): a selection of example decisions, not the Board's full "
                 "archive. The Board's decisions page: {0}"},
    "B3": uc_dil.VERI_CEKILEMEDI,
}
KAPSAM = uc_dil.alanlar(UYARILAR, ["B1"], SAYFA)

_PDF_HREF = re.compile(r'href="([^"]+\.pdf)"', re.I)
_SAYFA_NO = re.compile(r"^\d{1,4}$")
_MADDE = re.compile(r"\(\s*Madde\s*(\d+)\s*\)")
_MADDE_SATIR = re.compile(r"^MADDE\s+(\d+)\s*[.\-–]")
_ORNEK = re.compile(r"^Ö\s*RNEK\s*[-–]?\s*(\d+)\s*[-–]?\s*(.*)$")
_TARIH = re.compile(r"(\d{1,2})\s*[/.]\s*(\d{1,2})\s*[/.]\s*(\d{4})")
_SAYI = re.compile(r"(\d{4})\s*/\s*(\d[\d ]{0,6}?)\s*say[ıi]l[ıi]", re.I)
_ILKE = re.compile(r"(\d{1,2}/\d{1,2}/\d{4})\s*TAR[İI]H\w*\s+VE\s+(\d{4}/\d+)\s+SAYILI\s+[İI]LKE", re.I)
_BASKI = re.compile(r"(\d+)\s*\.\s*BASKI")
_AY = {"OCAK": "Ocak", "ŞUBAT": "Şubat", "MART": "Mart", "NİSAN": "Nisan", "MAYIS": "Mayıs", "HAZİRAN": "Haziran",
       "TEMMUZ": "Temmuz", "AĞUSTOS": "Ağustos", "EYLÜL": "Eylül", "EKİM": "Ekim", "KASIM": "Kasım",
       "ARALIK": "Aralık"}
_AY_YIL = re.compile(r"(%s)\s+(\d{4})" % "|".join(_AY))


# --------------------------------------------------------------------------- #
# The book's address                                                           #
# --------------------------------------------------------------------------- #
def kitap_adresi(sayfa: str) -> str:
    """The book's PDF linked on the Kararlar page (absolute), or "" when the page holds no such link."""
    for m in _PDF_HREF.finditer(sayfa or ""):
        adres = urllib.parse.urljoin(BASE + "/", _html.unescape(m.group(1)))
        ad = tr_fold(urllib.parse.unquote(adres))
        if urllib.parse.urlsplit(adres).hostname == "bedk.adalet.gov.tr" and "isiginda" in ad and "bilgi edinme" in ad:
            return adres
    return ""


def damga(adres: str) -> str:
    """The upload stamp in the book's address (``20260703201216909``); a new edition gets a new one."""
    m = re.search(r"/SayfaDokuman/(\d{8,})", adres or "")
    return m.group(1) if m else hashlib.sha1((adres or "").encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------- #
# Splitting the book                                                           #
# --------------------------------------------------------------------------- #
def _sayfa_coz(metin: str) -> Tuple[str, Optional[int], List[str]]:
    """``(running header, printed page number, body lines)`` of one PDF page."""
    dolu = [s.strip() for s in (metin or "").split("\n") if s.strip()]
    for j, s in enumerate(dolu[:4]):
        if _SAYFA_NO.match(s):
            return " ".join(dolu[:j]), int(s), dolu[j + 1:]
    return "", None, dolu


def baski(sayfalar: List[str]) -> str:
    """``4. baskı, Haziran 2026`` from the title pages; a part that is not found is left out."""
    on = " ".join(sayfalar[:3])
    b, a = _BASKI.search(on), _AY_YIL.search(on)
    return kunye("%s. baskı" % b.group(1) if b else "", "%s %s" % (_AY[a.group(1)], a.group(2)) if a else "")


def _iso(tarih: str) -> str:
    m = _TARIH.search(tarih or "")
    return "%s-%02d-%02d" % (m.group(3), int(m.group(2)), int(m.group(1))) if m else ""


def _tr(iso: str) -> str:
    return "%s.%s.%s" % (iso[8:10], iso[5:7], iso[:4]) if iso else ""


def _ozet_kimlik(metin: str) -> str:
    return hashlib.sha1(re.sub(r"\s+", " ", metin[:400]).encode("utf-8")).hexdigest()[:8]


def kitap_bol(sayfalar: List[str], adres: str) -> List[Dict[str, Any]]:
    """Every record of the book: examples, each article's explanation, principle decisions, and last the
    contents record whose ref carries the edition stamp (the crawl's "this edition is indexed" mark)."""
    kitap_baskisi = baski(sayfalar)
    bas_damga = damga(adres)
    basliklar: Dict[int, str] = {}
    on_metin: List[str] = []
    bolumler: List[Dict[str, Any]] = []
    ek: List[Tuple[int, int, str]] = []
    durum = "on"
    for pdf_no, metin in enumerate(sayfalar, start=1):
        baslik, no, govde = _sayfa_coz(metin)
        m = _MADDE.search(baslik)
        if m:
            basliklar.setdefault(int(m.group(1)), re.sub(r"\s+", " ", baslik).strip())
        for j, satir in enumerate(govde):
            if durum != "ek" and bolumler and re.match(r"^EK\s*[-–]?\s*1\b", satir):
                durum = "ek"
            if durum == "ek":
                ek.append((no or 0, pdf_no, satir))
                continue
            yeni, tasinan = None, []
            if m and (not bolumler or bolumler[-1]["madde"] != int(m.group(1))):
                # Articles 1 to 28 each open on a new page whose running header names the article.
                yeni = int(m.group(1))
            elif not m and bolumler:
                # Articles 29 to 33 share pages without a running header: "CEZA HÜKÜMLERİ" / "MADDE 29. ...".
                a = _MADDE_SATIR.match(satir)
                onceki = bolumler[-1]["satirlar"]
                if a and int(a.group(1)) > bolumler[-1]["madde"] and onceki and _buyuk(onceki[-1][2]):
                    yeni = int(a.group(1))
                    tasinan = [onceki.pop()]
                    basliklar.setdefault(yeni, "%s (Madde %d)" % (re.sub(r"\d+$", "", tasinan[0][2]).strip(), yeni))
            if yeni is not None:
                bolumler.append({"madde": yeni, "satirlar": tasinan})
                durum = "bolum"
            if durum == "on":
                on_metin.append(satir)
            else:
                bolumler[-1]["satirlar"].append((no or 0, pdf_no, satir))

    kayitlar: List[Dict[str, Any]] = []
    gorulen: Dict[str, int] = {}
    for bolum in bolumler:
        kayitlar.extend(_bolum_kayitlari(bolum, basliklar, adres, kitap_baskisi, bas_damga, gorulen))
    kayitlar.extend(_ilke_kayitlari(ek, adres, kitap_baskisi, bas_damga))
    kayitlar.append({
        "ref": "bedk:kitap:%s" % bas_damga, "url": adres, "lang": "tr", "date": "", "status": "içindekiler",
        "court": KURUL, "title": "BEDK kitabı (%s): içindekiler" % kitap_baskisi if kitap_baskisi else "BEDK kitabı: içindekiler",
        "body": clean_ws("\n".join(on_metin)), "citation": kunye(KITAP_ADI, kitap_baskisi),
        "meta": {"kurum": "bedk", "baski": kitap_baskisi, "kitap": bas_damga, "metin": "pdf"}})
    return kayitlar


def _bolum_kayitlari(bolum: Dict[str, Any], basliklar: Dict[int, str], adres: str, kitap_baskisi: str,
                     bas_damga: str, gorulen: Dict[str, int]) -> List[Dict[str, Any]]:
    madde = bolum["madde"]
    baslik = basliklar.get(madde) or "Madde %d" % madde
    satirlar = bolum["satirlar"]
    basa = [i for i, (_, _, s) in enumerate(satirlar) if _ORNEK.match(s)]
    out: List[Dict[str, Any]] = []
    giris = satirlar[:basa[0]] if basa else satirlar
    giris_metni = clean_ws("\n".join(s for _, _, s in giris))
    if len(giris_metni) >= 200:
        no, pdf_no = giris[0][0], giris[0][1]
        out.append({
            "ref": "bedk:madde:%d" % madde, "url": "%s#page=%d" % (adres, pdf_no), "lang": "tr", "date": "",
            "status": "açıklama", "court": KURUL, "title": "BEDK kitabı · %s: madde ve açıklama" % baslik,
            "body": giris_metni,
            "citation": kunye(KITAP_ADI, kitap_baskisi, "Madde %d açıklaması" % madde, "s. %d" % no if no else ""),
            "meta": {"kurum": "bedk", "madde": madde, "sayfa": no, "pdf_sayfa": pdf_no, "baski": kitap_baskisi,
                     "kitap": bas_damga, "metin": "pdf"}})
    for k, i in enumerate(basa):
        son = basa[k + 1] if k + 1 < len(basa) else len(satirlar)
        no, pdf_no, satir = satirlar[i]
        m = _ORNEK.match(satir)
        ornek_no, kalan = int(m.group(1)), m.group(2)
        govde_bas = i + 1
        if "(" in kalan and ")" not in kalan and i + 1 < son:
            kalan = "%s %s" % (kalan, satirlar[i + 1][2])
            govde_bas = i + 2
        govde = clean_ws("\n".join(s for _, _, s in satirlar[govde_bas:son]))
        t, s = _TARIH.search(kalan), _SAYI.search(kalan)
        iso = _iso(kalan) if t and s else ""
        karar_no = "%s/%s" % (s.group(1), s.group(2).replace(" ", "")) if t and s else ""
        if karar_no:
            ref = "bedk:%s" % karar_no
            if ref in gorulen:
                ref = "%s:m%d" % (ref, madde)
            atif = "%s (%s)" % (kunye(KURUL, "%s tarihli ve %s sayılı karar" % (_tr(iso), karar_no)),
                                kunye(KITAP_ADI, kitap_baskisi, "s. %d" % no if no else ""))
            ad = "BEDK %s tarihli ve %s sayılı karar · %s" % (_tr(iso), karar_no, baslik)
        else:
            ref = "bedk:m%d:%s" % (madde, _ozet_kimlik(govde))
            atif = "%s kararı (kitapta tarih ve sayı verilmemiş; %s)" % (
                KURUL, kunye(KITAP_ADI, kitap_baskisi, "Madde %d" % madde, "Örnek %d" % ornek_no,
                             "s. %d" % no if no else ""))
            ad = "BEDK örnek karar (Madde %d, Örnek %d) · %s" % (madde, ornek_no, baslik)
        gorulen[ref] = 1
        out.append({
            "ref": ref, "url": "%s#page=%d" % (adres, pdf_no), "lang": "tr", "date": iso, "status": "örnek karar",
            "court": KURUL, "title": ad, "body": govde, "citation": atif,
            "meta": {"kurum": "bedk", "madde": madde, "ornek": ornek_no, "karar_no": karar_no, "sayfa": no,
                     "pdf_sayfa": pdf_no, "baski": kitap_baskisi, "kitap": bas_damga, "metin": "pdf",
                     "tarih_sayi": bool(karar_no)}})
    return out


def _buyuk(satir: str) -> bool:
    harf = re.sub(r"[^A-Za-zÇĞİÖŞÜçğıöşü]", "", satir)
    return len(harf) >= 3 and harf == harf.upper()


def _ilke_kayitlari(ek: List[Tuple[int, int, str]], adres: str, kitap_baskisi: str,
                    bas_damga: str) -> List[Dict[str, Any]]:
    """Annex 1: each principle decision runs from its upper case heading to the next one (or Annex 2)."""
    bitis = next((i for i, (_, _, s) in enumerate(ek) if re.match(r"^EK\s*[-–]?\s*2\b", s)), len(ek))
    ek = ek[:bitis]
    basliklar: List[Tuple[int, int, re.Match]] = []
    for i, (_, _, s) in enumerate(ek):
        # The heading is upper case and the date starts on this line ("01/06/2022 TARİH VE 2022/1 SAYILI İLKE"
        # / "KARARI"); a lower case "2021/1 sayılı ilke kararının yürürlükten kaldırılmasına" is a reference.
        iki = s + " " + (ek[i + 1][2] if i + 1 < len(ek) else "")
        m = _ILKE.search(iki)
        if not m or m.start(1) >= len(s) or not _buyuk(s):
            continue
        bas = i
        while (bas > 0 and _buyuk(ek[bas - 1][2]) and not re.match(r"^EK\s*[-–]?\s*1\b", ek[bas - 1][2])
               and not ek[bas - 1][2].upper().startswith("YÜRÜRLÜKTEKİ")
               and (not basliklar or bas - 1 > basliklar[-1][1])):
            bas -= 1
        basliklar.append((bas, i, m))
    out: List[Dict[str, Any]] = []
    for k, (bas, _, m) in enumerate(basliklar):
        son = basliklar[k + 1][0] if k + 1 < len(basliklar) else len(ek)
        no, pdf_no = ek[bas][0], ek[bas][1]
        iso, karar_no = _iso(m.group(1)), m.group(2)
        out.append({
            "ref": "bedk:ilke:%s" % karar_no, "url": "%s#page=%d" % (adres, pdf_no), "lang": "tr", "date": iso,
            "status": "ilke kararı", "court": KURUL,
            "title": "BEDK %s tarihli ve %s sayılı ilke kararı" % (_tr(iso), karar_no),
            "body": clean_ws("\n".join(s for _, _, s in ek[bas:son])),
            "citation": "%s (%s)" % (kunye(KURUL, "%s tarihli ve %s sayılı ilke kararı" % (_tr(iso), karar_no)),
                                     kunye(KITAP_ADI, kitap_baskisi, "Ek 1", "s. %d" % no if no else "")),
            "meta": {"kurum": "bedk", "karar_no": karar_no, "sayfa": no, "pdf_sayfa": pdf_no, "baski": kitap_baskisi,
                     "kitap": bas_damga, "metin": "pdf"}})
    return out


def pdf_sayfalari(veri: bytes) -> List[str]:
    """One text per PDF page (the printed page number and running header stay in it for ``_sayfa_coz``)."""
    if not HAS_PYPDF:
        raise RuntimeError("Bu makinede PDF okuyucu (pypdf) yok.")
    from pypdf import PdfReader
    okuyucu = PdfReader(io.BytesIO(veri))
    sayfalar = []
    for sayfa in okuyucu.pages:
        try:
            sayfalar.append(sayfa.extract_text() or "")
        except Exception:  # noqa: BLE001 - one unreadable page must not lose the book
            sayfalar.append("")
    return sayfalar


# --------------------------------------------------------------------------- #
# Tool handlers                                                                #
# --------------------------------------------------------------------------- #
def get(args: Dict[str, Any]) -> Dict[str, Any]:
    """Reached only when the local index does not hold the record (the server reads the index first)."""
    kimlik = str(args.get("id") or "").strip()
    out = {"error": "%s kaydı (%s) bu sunucunun yerel indeksinde yok; kurulun kitabı zamanlanmış taramayla "
                    "indekslenir." % (KURUL, kimlik or "kimlik yok"),
           "error_code": "NOT_FOUND", "unavailable": True, "retry": False, "source_url": SAYFA}
    # The UYARI line first, then the book's scope (the table's own order would put the scope first).
    return uc_dil.birlestir(uc_dil.ekle(out, UYARILAR, ["B3"], SAYFA), KAPSAM)


def crawl(index, log=print, **_: Any) -> Dict[str, Any]:
    sayfa = _http.get_text(KARARLAR)
    adres = kitap_adresi(sayfa)
    if not adres:
        raise ValueError("BEDK kararlar sayfasında kitap bağlantısı yok (sayfa yapısı değişmiş olabilir): %s" % SAYFA)
    bas_damga = damga(adres)
    if getattr(index, "exists", lambda r: False)("bedk:kitap:%s" % bas_damga):
        log("bedk: kitap değişmedi (%s)" % bas_damga)
        return {"indexed": 0, "kitap": bas_damga, "degismedi": True}
    yol = adres[len(BASE):]
    govde, _, _ = _http.get(yol, headers={"Accept": "application/pdf,*/*"})
    if not govde.startswith(b"%PDF"):
        raise ValueError("BEDK kitabı PDF değil: %s" % adres)
    kayitlar = kitap_bol(pdf_sayfalari(govde), adres)
    ornek = [k for k in kayitlar if k["status"] == "örnek karar"]
    if len(ornek) < 20:
        raise ValueError("BEDK kitabında örnek karar bulunamadı (%d); kitap yapısı değişmiş olabilir" % len(ornek))
    for k in kayitlar:
        index.upsert(k)
    log("bedk: %d kayıt (%d örnek, %d tarihli ve sayılı, %d ilke)" % (
        len(kayitlar), len(ornek), sum(1 for k in ornek if k["meta"]["tarih_sayi"]),
        sum(1 for k in kayitlar if k["status"] == "ilke kararı")))
    return {"indexed": len(kayitlar), "kitap": bas_damga, "ornek": len(ornek)}


GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Yerel indeks araması sonucundaki ref (bedk:2024/2174, bedk:ilke:2016/1)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="bedk", label="Bilgi Edinme Değerlendirme Kurulu (BEDK): emsal kararlar ve ilke kararları", kind="kurum",
    notes="Yerel indeks. Kurulun 'BEDK Kararları Işığında Bilgi Edinme Hakkı Kanunu' kitabındaki örnek kararlar "
          "(4982 madde madde), madde açıklamaları ve yürürlükteki ilke kararları. Kurulun seçkisidir, tam arşiv "
          "değil; eski örneklerde tarih ve sayı yok, atıf kitabın sayfasıyla. Kararlar kitapta anonimleştirilmiş.",
    search=None, get=get, crawl=crawl, live=False, get_schema=GET_SCHEMA, homepage=SAYFA, uyari=KAPSAM,
)
