"""TİTCK (Türkiye İlaç ve Tıbbi Cihaz Kurumu): ruhsat iptali, güvensiz kozmetik ürün ve referans fiyat
listeleri (canlı sicil) ve genelgeler (canlı + yerel indeks).

What the Agency publishes on www.titck.gov.tr (read 07.12.2026; robots.txt answers HTTP 500, so the pages are
read at the polite rate with the open client name, A74):

* ``/dinamikmodul/76`` Ruhsat İptal Listesi: a table of Excel files, newest first (30/11/2026); the newest file
  holds one sheet per year (2017 to 2026) with product, active substance, licence holder, licence date and
  number, the date and number of the cancelling approval and the barcode;
* ``/dinamikmodul/113`` Kozmetik Güvensiz Ürünler: one HTML table (349 rows): company, product, lot, origin,
  reason and sanction, date;
* ``/dinamikmodul/100`` Referans Bazlı İlaç Fiyat Listesi: Excel files, newest first (18/02/2026): drug,
  company, real source price (GKF, euro). The retail İlaç Fiyat Listesi (``/dinamikmodul/88``) asks for a login
  and is not read;
* ``/mevzuat/liste/genelge?page=N`` the circulars (three pages), each on its own page with the text or a short
  note and the circular as a PDF under ``/storage/Archive/<yıl>/legislation/``.

The three lists are registries, not decisions: each answer says so and gives the list's own date. Lists are
read once and kept for six hours (one request each, two for the Excel ones). The circulars are searched in the
live list (title, date) and their text (page and PDF) is indexed by ``crawl``.
"""

from __future__ import annotations

import hashlib
import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import xlsx
from textx import html_to_text, paginate, tr_fold
from sources import Source, uc_dil
from sources.kurum_ortak import (HttpError, Onbellek, gecersiz, istemci, kunye, liste_suz, liste_tara, ozet,
                                 pdf_oku, sayi, tr_tarih)

BASE = "https://www.titck.gov.tr"
KURUM = "Türkiye İlaç ve Tıbbi Cihaz Kurumu"
# titck.gov.tr and www.titck.gov.tr share sinir.py's titck.gov.tr row (2 s apart, one request, daily cap).
_http = istemci(BASE, ("www.titck.gov.tr", "titck.gov.tr"), timeout=90.0)
ALTI_SAAT = 6 * 3600.0

LISTELER = {
    "ruhsat_iptal": ("/dinamikmodul/76", "Ruhsat İptal Listesi"),
    "kozmetik_guvensiz": ("/dinamikmodul/113", "Kozmetik Güvensiz Ürünler"),
    "referans_fiyat": ("/dinamikmodul/100", "Referans Bazlı İlaç Fiyat Listesi"),
}
GENELGE = "/mevzuat/liste/genelge"
TURLER = list(LISTELER) + ["genelge"]

UYARILAR: Dict[str, Dict[str, str]] = {
    "T1": {"tr": "Bu bir liste kaydıdır (TİTCK sicili), kurum kararı değildir. Liste sorgu anında TİTCK'nin "
                 "sayfasından okunmuştur; işlemden önce güncelliğini aynı sayfadan teyit ediniz: {0}",
           "az": "Bu siyahı qeydidir (TİTCK reyestri), qurum qərarı deyil. Siyahı sorğu anında TİTCK-nin "
                 "səhifəsindən oxunub; əməliyyatdan əvvəl aktuallığını həmin səhifədən təsdiq edin: {0}",
           "en": "This is a list record (TİTCK registry), not a decision of the Agency. The list was read from "
                 "TİTCK's page at query time; confirm it is current on the same page before relying on it: {0}"},
    "T2": uc_dil.VERI_CEKILEMEDI,
    "T3": {"tr": "Referans bazlı fiyat listesinin TİTCK sayfasındaki en yeni sürümü {0} tarihlidir; perakende "
                 "İlaç Fiyat Listesi giriş istediği için okunmadı.",
           "az": "İstinad əsaslı qiymət siyahısının TİTCK səhifəsindəki ən yeni versiyası {0} tarixlidir; pərakəndə "
                 "dərman qiymət siyahısı giriş tələb etdiyi üçün oxunmadı.",
           "en": "The newest reference based price list on TİTCK's page is dated {0}; the retail drug price list "
                 "requires a login and was not read."},
    "T4": {"tr": "Genelge Resmî Gazete'de yayımlanmaz; metin TİTCK'nin kendi sitesinden okunmuştur. Güncelliğini "
                 "TİTCK sayfasından teyit ediniz: {0}",
           "az": "Genelge Rəsmi Qəzetdə dərc edilmir; mətn TİTCK-nin öz saytından oxunub. Aktuallığını TİTCK "
                 "səhifəsindən təsdiq edin: {0}",
           "en": "A circular is not published in the Official Gazette; the text was read from TİTCK's own website. "
                 "Confirm it is current on the TİTCK page: {0}"},
    "T5": {"tr": "Genelgenin ekli PDF'i taranmış görüntüdür, metin katmanı yoktur; sunucu OCR yapmaz. Yukarıdaki "
                 "metin yalnız sayfadaki kısa açıklamadır. Genelgenin kendisini ekten okuyunuz: {0}",
           "az": "Genelgenin əlavə edilmiş PDF faylı skan edilmiş təsvirdir, mətn qatı yoxdur; server OCR etmir. "
                 "Yuxarıdakı mətn yalnız səhifədəki qısa izahdır. Genelgenin özünü əlavədən oxuyun: {0}",
           "en": "The circular's attached PDF is a scanned image with no text layer; the server does not run OCR. "
                 "The text above is only the short note on the page. Read the circular itself in the attachment: {0}"},
}

_TABLO = re.compile(r'<table id="myTable".*?<tbody>(.*?)</tbody>', re.S)
_SATIR = re.compile(r"<tr>(.*?)</tr>", re.S)
_HUCRE = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_XLSX = re.compile(r'href="(https://(?:www\.)?titck\.gov\.tr/storage/[^"]+\.xlsx)"', re.I)
_GENELGE = re.compile(r'<a href="(https://www\.titck\.gov\.tr/mevzuat/[^"]+)" class="v2-legislation-list-item">'
                      r'(.*?)</a>', re.S)
_H2 = re.compile(r"<h2>(.*?)</h2>", re.S)
_TARIH = re.compile(r"(\d{2}/\d{2}/\d{4})")
_GOVDE = re.compile(r'<div class="v2-single-body">(.*?)<!--', re.S)
_EKLER = re.compile(r'<div class="v2-attachments-card">(.*?)(?:<footer|<!-- FOOTER|$)', re.S)
_EK_PDF = re.compile(r'href="(https://(?:www\.)?titck\.gov\.tr/storage/Archive/\d{4}/legislation/[^"]+\.pdf)"', re.I)
_SAYILI = re.compile(r"(\d{4}/\d+)\s*Say[ıi]l[ıi]", re.I)


def _yazi(parca: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", parca or ""))).strip()


def _url(adres: str) -> str:
    """Absolute, with the spaces and Turkish letters TİTCK leaves in its file names quoted."""
    adres = _html.unescape(adres)
    p = urllib.parse.urlsplit(adres)
    return urllib.parse.urlunsplit((p.scheme, p.netloc, urllib.parse.quote(urllib.parse.unquote(p.path)), p.query, ""))


# --------------------------------------------------------------------------- #
# Parsing                                                                      #
# --------------------------------------------------------------------------- #
def tablo(sayfa: str) -> List[List[str]]:
    m = _TABLO.search(sayfa or "")
    if not m:
        return []
    return [[_yazi(h) for h in _HUCRE.findall(s)] for s in _SATIR.findall(m.group(1))]


def en_yeni_dosya(sayfa: str) -> Tuple[str, str]:
    """``(xlsx address, list date)`` of the first (newest) row of a dynamic module table."""
    m = _TABLO.search(sayfa or "")
    if not m:
        return "", ""
    for satir in _SATIR.findall(m.group(1)):
        x = _XLSX.search(satir)
        if x:
            t = _TARIH.search(_yazi(satir))
            return _url(x.group(1)), tr_tarih(t.group(1)) if t else ""
    return "", ""


_RUHSAT_ALAN = (("urun_adi", ("ilac adi", "urun adi")), ("etkin_madde", ("etkin madde",)),
                ("ruhsat_sahibi", ("ruhsat sahibi",)), ("ruhsat_tarihi", ("ruhsat tarihi",)),
                ("ruhsat_no", ("ruhsat no", "ruhsat numarasi")),
                ("makam_oluru_tarihi", ("makam oluru tarih",)), ("makam_oluru_sayi", ("makam oluru sayi",)),
                ("ithal_imal", ("ithal/imal",)), ("barkod", ("barkod",)))


def _baslik_eslestir(satir: List[str], alanlar) -> Dict[str, int]:
    katlanmis = [tr_fold(h) for h in satir]
    out: Dict[str, int] = {}
    for alan, adlar in alanlar:
        for i, h in enumerate(katlanmis):
            if "/no" in h:
                continue
            if any(h == a or h.startswith(a) for a in adlar) and i not in out.values():
                out[alan] = i
                break
    # The 2017 sheet has "MAKAM OLURU TARİH/NO": the date and the number in one cell, kept as the number.
    if "makam_oluru_sayi" not in out:
        i = next((i for i, h in enumerate(katlanmis) if h.startswith("makam oluru") and "/no" in h), None)
        if i is not None:
            out["makam_oluru_sayi"] = i
    return out


def ruhsat_iptalleri(veri: bytes) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for ad, satirlar in xlsx.sayfalar(veri):
        harita: Dict[str, int] = {}
        for satir in satirlar:
            if not harita:
                h = _baslik_eslestir(satir, _RUHSAT_ALAN)
                if "urun_adi" in h and "ruhsat_no" in h:
                    harita = h
                continue
            k = {alan: (satir[i] if i < len(satir) else "") for alan, i in harita.items()}
            if not k.get("urun_adi"):
                continue
            for alan in ("ruhsat_tarihi", "makam_oluru_tarihi"):
                if k.get(alan):
                    k[alan] = xlsx.tarih(k[alan])
            k["barkod"] = " ".join((k.get("barkod") or "").split())
            k["liste_yili"] = ad
            out.append(k)
    return out


def referans_fiyatlar(veri: bytes) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for _, satirlar in xlsx.sayfalar(veri):
        bas = None
        for satir in satirlar:
            katli = [tr_fold(h) for h in satir]
            if bas is None:
                if any(h.startswith("ilac adi") for h in katli):
                    bas = {"ilac_adi": next(i for i, h in enumerate(katli) if h.startswith("ilac adi")),
                           "firma_adi": next((i for i, h in enumerate(katli) if h.startswith("firma")), 1),
                           "gkf_euro": next((i for i, h in enumerate(katli) if "gkf" in h or "fiyat" in h), 2)}
                continue
            k = {a: (satir[i] if i < len(satir) else "") for a, i in bas.items()}
            if k["ilac_adi"]:
                out.append(k)
    return out


def kozmetikler(sayfa: str) -> List[Dict[str, Any]]:
    out = []
    for h in tablo(sayfa):
        if len(h) < 6 or not h[1]:
            continue
        kimlik = hashlib.sha1("|".join(h).encode("utf-8")).hexdigest()[:10]
        out.append({"id": "kozmetik_guvensiz:%s" % kimlik, "firma": h[0], "urun": h[1], "lot_no": h[2],
                    "mensei": h[3], "gerekce_yaptirim": h[4], "tarih": tr_tarih(h[5])})
    return out


def genelgeler(sayfa: str) -> List[Dict[str, Any]]:
    out = []
    for m in _GENELGE.finditer(sayfa or ""):
        govde = m.group(2)
        h2 = _H2.search(govde)
        baslik = _yazi(h2.group(1)) if h2 else ""
        t = _TARIH.search(_yazi(govde))
        slug = m.group(1).rsplit("/", 1)[-1]
        no = _SAYILI.search(baslik)
        out.append({"id": "genelge:%s" % slug, "baslik": baslik, "tarih": tr_tarih(t.group(1)) if t else "",
                    "sayi": no.group(1) if no else "", "source_url": m.group(1),
                    "citation": kunye(KURUM, baslik, "%s tarihli" % tr_tarih(t.group(1)) if t else "")})
    return out


# --------------------------------------------------------------------------- #
# Cached lists                                                                 #
# --------------------------------------------------------------------------- #
def _xlsx_liste(tur: str, cozucu) -> Dict[str, Any]:
    yol, _ = LISTELER[tur]
    adres, tarih = en_yeni_dosya(_http.get_text(yol))
    if not adres:
        raise ValueError("liste dosyası yok")
    veri, _, _ = _http.get(adres, headers={"Accept": "application/vnd.openxmlformats-officedocument."
                                                          "spreadsheetml.sheet,*/*"})
    kayitlar = cozucu(veri)
    if not kayitlar:
        raise ValueError("liste boş")
    return {"kayitlar": kayitlar, "dosya": adres, "liste_tarihi": tarih}


def _kozmetik() -> Dict[str, Any]:
    kayitlar = kozmetikler(_http.get_text(LISTELER["kozmetik_guvensiz"][0]))
    if not kayitlar:
        raise ValueError("tablo yok")
    return {"kayitlar": kayitlar, "dosya": BASE + LISTELER["kozmetik_guvensiz"][0],
            "liste_tarihi": kayitlar[0]["tarih"]}


def _genelge_listesi() -> Dict[str, Any]:
    kayitlar: List[Dict[str, Any]] = []
    sayfa_no = 1
    while sayfa_no <= 10:
        html = _http.get_text(GENELGE, params={"page": sayfa_no} if sayfa_no > 1 else None)
        yeni = genelgeler(html)
        kayitlar.extend(k for k in yeni if k["id"] not in {x["id"] for x in kayitlar})
        if not yeni or "genelge?page=%d" % (sayfa_no + 1) not in html:
            break
        sayfa_no += 1
    if not kayitlar:
        raise ValueError("genelge listesi boş")
    return {"kayitlar": kayitlar, "dosya": BASE + GENELGE, "liste_tarihi": kayitlar[0]["tarih"]}


_ONBELLEK = {
    "ruhsat_iptal": Onbellek(lambda: _xlsx_liste("ruhsat_iptal", ruhsat_iptalleri), ALTI_SAAT),
    "referans_fiyat": Onbellek(lambda: _xlsx_liste("referans_fiyat", referans_fiyatlar), ALTI_SAAT),
    "kozmetik_guvensiz": Onbellek(_kozmetik, ALTI_SAAT),
    "genelge": Onbellek(_genelge_listesi, ALTI_SAAT),
}


def _sayfa_adresi(tur: str) -> str:
    return BASE + (GENELGE if tur == "genelge" else LISTELER[tur][0])


def _oku(tur: str) -> Any:
    adres = _sayfa_adresi(tur)
    try:
        return _ONBELLEK[tur].al()
    except (HttpError, xlsx.XlsxHatasi, ValueError) as exc:
        kod = "UPSTREAM_RATE_LIMIT" if getattr(exc, "status", 0) == 429 else (
            "UPSTREAM_UNAVAILABLE" if isinstance(exc, HttpError) else "UPSTREAM_FORMAT")
        out = {"error": "TİTCK %s okunamadı: %s" % (tur, str(exc)[:300]), "error_code": kod, "unavailable": True,
               "retry": kod != "UPSTREAM_FORMAT", "source_url": adres}
        return uc_dil.ekle(out, UYARILAR, ["T2"], adres)


# --------------------------------------------------------------------------- #
# Tool handlers                                                                #
# --------------------------------------------------------------------------- #
_ARANAN = {"ruhsat_iptal": ("urun_adi", "etkin_madde", "ruhsat_sahibi", "ruhsat_no", "barkod"),
           "kozmetik_guvensiz": ("firma", "urun", "lot_no", "gerekce_yaptirim", "mensei"),
           "referans_fiyat": ("ilac_adi", "firma_adi"),
           "genelge": ("baslik", "sayi")}


def _ruhsat_kimligi(k: Dict[str, Any]) -> str:
    return "ruhsat_iptal:%s" % (k.get("ruhsat_no") or hashlib.sha1(k["urun_adi"].encode("utf-8")).hexdigest()[:8])


def _kunye_liste(tur: str, k: Dict[str, Any], liste_tarihi: str) -> str:
    _, ad = LISTELER[tur]
    oz = {"ruhsat_iptal": lambda: kunye(k.get("urun_adi"), "ruhsat no %s" % k["ruhsat_no"] if k.get("ruhsat_no") else "",
                                        "makam oluru %s" % kunye(k.get("makam_oluru_tarihi"), k.get("makam_oluru_sayi"))
                                        if k.get("makam_oluru_tarihi") or k.get("makam_oluru_sayi") else ""),
          "kozmetik_guvensiz": lambda: kunye(k.get("urun"), k.get("firma"), k.get("tarih")),
          "referans_fiyat": lambda: kunye(k.get("ilac_adi"), k.get("firma_adi"))}[tur]()
    return "%s, %s (%s)" % (KURUM, ad, kunye(oz, "liste tarihi %s" % liste_tarihi if liste_tarihi else ""))


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    tur = str(args.get("tur") or "genelge").strip().lower()
    if tur not in TURLER:
        return gecersiz("tur şunlardan biri olmalı: %s" % ", ".join(TURLER))
    q = str(args.get("query") or "").strip()
    if tur != "genelge" and not q:
        return gecersiz("%s listesinde arama için query gerekli (ürün, firma, etkin madde, ruhsat no ya da barkod)." % tur)
    liste = _oku(tur)
    if "error_code" in liste:
        return liste
    limit = sayi(args.get("limit") or args.get("page_size"), 20)
    sayfa = sayi(args.get("page"), 1, en_cok=100)
    bulunan = liste_suz(liste["kayitlar"], q, _ARANAN[tur])
    yil = str(args.get("year") or "").strip()
    if yil and tur == "genelge":
        bulunan = [k for k in bulunan if k["tarih"].endswith(yil)]
    elif yil and tur == "ruhsat_iptal":
        bulunan = [k for k in bulunan if k.get("liste_yili") == yil]
    adres = _sayfa_adresi(tur)
    sonuclar = []
    for k in bulunan[(sayfa - 1) * limit: sayfa * limit]:
        r = dict(k)
        if tur == "genelge":
            r["excerpt"] = ozet(k["baslik"], q)
        else:
            if tur == "ruhsat_iptal":
                r["id"] = _ruhsat_kimligi(k)
            elif tur == "referans_fiyat":
                r["id"] = "referans_fiyat:%s" % hashlib.sha1(k["ilac_adi"].encode("utf-8")).hexdigest()[:10]
            r["citation"] = _kunye_liste(tur, k, liste["liste_tarihi"])
        sonuclar.append(r)
    out = {"query": q, "tur": tur, "total": len(bulunan), "page": sayfa, "results": sonuclar,
           "source_url": adres, "liste_dosyasi": liste["dosya"], "liste_tarihi": liste["liste_tarihi"]}
    if tur == "genelge":
        out["note"] = ("Arama genelge listesinde (başlık, sayı). Tam metin kurum_karari_getir(kurum='titck', "
                       "id=...) ile sayfadan ve ekli PDF'ten.")
        return uc_dil.ekle(out, UYARILAR, ["T4"], adres)
    out["note"] = "Canlı liste (TİTCK sicili); liste altı saatte bir yeniden okunur."
    kodlar = ["T1"] + (["T3"] if tur == "referans_fiyat" else [])
    return uc_dil.ekle(out, UYARILAR, kodlar, adres, {"T3": liste["liste_tarihi"] or "?"})


def _genelge_metni(k: Dict[str, Any]) -> Tuple[str, List[str], Optional[Dict[str, Any]], List[str]]:
    """``(text, attachment addresses, error, scanned attachments)`` of one circular: the page's body and its
    legislation PDFs. A scanned PDF (no text layer) is named, never guessed at: the caller warns (T5)."""
    html = _http.get_text(k["source_url"])
    govde = _GOVDE.search(html)
    metin = html_to_text(govde.group(1)) if govde else ""
    ekler_html = _EKLER.search(html)
    ekler = []
    for m in _EK_PDF.finditer(ekler_html.group(1) if ekler_html else html):
        adres = _url(m.group(1))
        if adres not in ekler:
            ekler.append(adres)
    parcalar = [metin.strip()] if metin.strip() else []
    taranmis: List[str] = []
    for adres in ekler[:3]:
        sonuc = pdf_oku(_http, adres, adres, KURUM)
        if isinstance(sonuc, dict):
            if sonuc.get("error_code") in ("UPSTREAM_UNAVAILABLE", "UPSTREAM_RATE_LIMIT"):
                return "", ekler, sonuc, taranmis
            if sonuc.get("error_code") == "SCANNED_PDF":
                taranmis.append(adres)
            continue
        parcalar.append(sonuc[0])
    return "\n\n".join(parcalar), ekler, None, taranmis


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip()
    if kimlik.startswith("titck:"):
        kimlik = kimlik[len("titck:"):]
    tur, _, anahtar = kimlik.partition(":")
    if tur not in TURLER or not anahtar:
        return gecersiz("id, kurum_karari_ara sonucundaki kimliktir (ör. genelge:<adres sonu>, ruhsat_iptal:2014/690).")
    liste = _oku(tur)
    if "error_code" in liste:
        return liste
    adres = _sayfa_adresi(tur)
    if tur == "genelge":
        k = next((x for x in liste["kayitlar"] if x["id"] == kimlik), None)
        if k is None:
            return {"error": "TİTCK genelge listesinde %s yok." % kimlik, "error_code": "NOT_FOUND", "retry": False,
                    "source_url": adres}
        try:
            metin, ekler, hata, taranmis = _genelge_metni(k)
        except HttpError as exc:
            out = {"error": "TİTCK genelge sayfası okunamadı: %s" % str(exc)[:300], "error_code": "UPSTREAM_UNAVAILABLE",
                   "unavailable": True, "retry": True, "source_url": k["source_url"]}
            return uc_dil.ekle(out, UYARILAR, ["T2"], k["source_url"])
        if hata:
            return uc_dil.ekle(hata, UYARILAR, ["T2"], k["source_url"])
        out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
        out.update({"id": kimlik, "title": k["baslik"], "date": k["tarih"], "source_url": k["source_url"],
                    "ekler": ekler, "citation": k["citation"]})
        if taranmis:
            out["taranmis_ekler"] = taranmis
            return uc_dil.ekle(out, UYARILAR, ["T5", "T4"], k["source_url"], {"T5": taranmis[0]})
        return uc_dil.ekle(out, UYARILAR, ["T4"], k["source_url"])
    if tur == "ruhsat_iptal":
        bulunan = [x for x in liste["kayitlar"] if _ruhsat_kimligi(x) == kimlik]
    elif tur == "kozmetik_guvensiz":
        bulunan = [x for x in liste["kayitlar"] if x["id"] == kimlik]
    else:
        bulunan = [x for x in liste["kayitlar"]
                   if "referans_fiyat:%s" % hashlib.sha1(x["ilac_adi"].encode("utf-8")).hexdigest()[:10] == kimlik]
    if not bulunan:
        return {"error": "TİTCK %s listesinde %s yok." % (LISTELER[tur][1], kimlik), "error_code": "NOT_FOUND",
                "retry": False, "source_url": adres}
    out = {"id": kimlik, "liste": LISTELER[tur][1], "kayitlar": bulunan, "liste_tarihi": liste["liste_tarihi"],
           "liste_dosyasi": liste["dosya"], "citation": _kunye_liste(tur, bulunan[0], liste["liste_tarihi"]),
           "source_url": adres}
    kodlar = ["T1"] + (["T3"] if tur == "referans_fiyat" else [])
    return uc_dil.ekle(out, UYARILAR, kodlar, adres, {"T3": liste["liste_tarihi"] or "?"})


def crawl(index, limit: int = 30, log=print, **_: Any) -> Dict[str, Any]:
    """Indexes the circulars (page text and PDF); the three lists are read live and not indexed."""
    liste = _genelge_listesi()

    def kayit(k: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        metin, ekler, hata, taranmis = _genelge_metni(k)
        if hata:
            raise HttpError(0, k["source_url"], hata["error"].encode("utf-8"))
        if len(metin.strip()) < 40 or (taranmis and len(metin.strip()) < 400):
            return None   # only the page's one line note: the circular itself is a scanned attachment
        iso = "%s-%s-%s" % (k["tarih"][6:], k["tarih"][3:5], k["tarih"][:2]) if len(k["tarih"]) == 10 else ""
        return {"ref": k["ref"], "url": k["source_url"], "lang": "tr", "date": iso, "status": "genelge",
                "court": KURUM, "title": "TİTCK genelgesi: %s" % k["baslik"][:200], "body": metin,
                "citation": k["citation"], "meta": {"kurum": "titck", "tur": "genelge", "sayi": k["sayi"],
                                                    "ekler": ekler, "metin": "sayfa+pdf"}}

    adaylar = [dict(k, ref="titck:" + k["id"]) for k in liste["kayitlar"]]
    return liste_tara(index, "titck", adaylar, kayit, limit, log)


SEARCH_SCHEMA = {"type": "object", "properties": {
    "tur": {"type": "string", "enum": TURLER,
            "description": "genelge (varsayılan), ruhsat_iptal, kozmetik_guvensiz, referans_fiyat"},
    "query": {"type": "string", "description": "Genelgede başlık ya da sayı; listelerde ürün, firma, etkin madde, "
                                              "ruhsat no ya da barkod"},
    "year": {"type": "integer", "description": "genelge: yıl; ruhsat_iptal: listenin yıl sayfası"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Arama sonucundaki kimlik (genelge:<adres sonu>, ruhsat_iptal:<ruhsat no>, "
                                            "kozmetik_guvensiz:<kimlik>, referans_fiyat:<kimlik>)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

# A171 (11.12.2026): the circulars are out of the source Arthur serves (most attachments are scanned PDFs with no text
# layer); server.py answers tur="genelge" with the removed answer. search, get and crawl above still read them (their
# tests stay); the source registers the three lists only, live and not indexed.
LISTE_TURLERI = list(LISTELER)
SOURCE_SEARCH_SCHEMA = {"type": "object", "properties": {
    "tur": {"type": "string", "enum": LISTE_TURLERI, "description": "ruhsat_iptal, kozmetik_guvensiz, referans_fiyat"},
    "query": {"type": "string", "description": "Ürün, firma, etkin madde, ruhsat no ya da barkod"},
    "year": {"type": "integer", "description": "ruhsat_iptal: listenin yıl sayfası"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}},
    "required": ["tur"]}
SOURCE_GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Arama sonucundaki kimlik (ruhsat_iptal:<ruhsat no>, "
                                            "kozmetik_guvensiz:<kimlik>, referans_fiyat:<kimlik>)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="titck", label="TİTCK: ruhsat iptal, güvensiz kozmetik ürün ve referans fiyat listeleri",
    kind="kurum",
    notes="Ruhsat iptal listesi, kozmetik güvensiz ürünler ve referans bazlı ilaç fiyat listesi canlı sicil (tur ile "
          "seçilir). Listeler kurum kararı değildir, liste tarihiyle gelir. Genelgeler Arthur'da okunmuyor. "
          "Perakende İlaç Fiyat Listesi giriş istediği için yok.",
    search=search, get=get, search_schema=SOURCE_SEARCH_SCHEMA, get_schema=SOURCE_GET_SCHEMA,
    tur_etiketi="canlı sicil", homepage=BASE + "/",
)
