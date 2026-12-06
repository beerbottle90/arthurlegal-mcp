"""TBMM yasama belgeleri (tbmm.gov.tr): kanun teklifleri, komisyon raporları (sıra sayıları) ve kabul edilen kanunlar.

The Assembly's own search pages fill their tables from three JSON endpoints that answer a plain GET (no session):

* ``/Yasama/Kanun-Teklifleri-Sonuc-Sayfa``: bills of the current term (``MetinArama`` searches title and
  summary); each row gives term and year, Esas No (``2/4087``), date received, signer, title, summary, status,
  the bill text PDF on ``cdn.tbmm.gov.tr`` (it holds the GEREKÇE) and the bill page ``/Yasama/KanunTeklifi/<id>``;
* ``/Yasama/KomisyonRaporlari-Sonuc-Sayfa``: committee reports by term (``Kelime``); each row gives the sıra
  sayısı and its PDF, the distribution date, the title, the outcome and, once enacted, the law number and page;
* ``/Yasama/Kanun-Sorgu-Sonuc-Sayfa``: enacted laws by number or title, with the date the Assembly passed them.

Resmî Gazete is the only measure of entry into force: a bill and a report are never in force, and a law the
Assembly passed is in force only once published in the Gazette, on the date its own text sets. So every result
says where it stands: the law page's ``Resmi Gazete Tarihi`` and ``Numarası`` when published, otherwise
``Resmî Gazete'de yayımlanmadı, yürürlükte değil``. The law search marks publication with a second query on the
same filters restricted to laws with a Gazette date (the Assembly's own filter), so no date is guessed.

``gerekce_yolu(kanun_no)`` serves ``mevzuat_gerekce`` when mevzuat.gov.tr publishes no gerekçe: law page, its
bill page, then the sıra sayısı PDF (report, bill and gerekçe) or the bill text.
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from net import decode
from textx import html_to_text, paginate, tr_fold
from sources import Source
from sources.kurum_ortak import (HttpError, Onbellek, erisilemez, gecersiz, istemci, kunye, ozet, pdf_oku,
                                 sayi, tr_tarih, yapi_degisti)

BASE = "https://www.tbmm.gov.tr"
CDN = "https://cdn.tbmm.gov.tr"
TEKLIF_AJAX = "/Yasama/Kanun-Teklifleri-Sonuc-Sayfa"
RAPOR_AJAX = "/Yasama/KomisyonRaporlari-Sonuc-Sayfa"
KANUN_AJAX = "/Yasama/Kanun-Sorgu-Sonuc-Sayfa"
RAPOR_SAYFA = "/yasama/komisyon-raporlari"
SAYFA = BASE + "/yasama/kanun-teklifleri"
KURUM = "Türkiye Büyük Millet Meclisi"
SIFIR = "00000000-0000-0000-0000-000000000000"

TEKLIF_DURUMU = ("Kanun teklifidir: Resmî Gazete'de yayımlanmadı, yürürlükte değil. Kanunlaşırsa Resmî Gazete'de "
                 "yayımlanınca, yayım tarihinde ya da metninde belirtilen tarihte yürürlüğe girer; teklif tarihi "
                 "yürürlük tarihi değildir.")
RAPOR_DURUMU = ("Komisyon raporudur: Resmî Gazete'de yayımlanmadı, yürürlükte değil. Teklif kanunlaşırsa yürürlük "
                "Resmî Gazete yayımıyla başlar.")
KANUNLASTI = ("Teklif TBMM'de kabul edildi; yürürlük kanunun Resmî Gazete yayımına bağlıdır. Künye için "
              "kurum_karari_getir(kurum='tbmm', id='%s').")
# How many search rows get their law's Gazette citation read live (one or two polite requests each, cached).
RG_TAMAMLA = 3
YAYIMLANMADI = ("Resmî Gazete'de yayımlanmadı, yürürlükte değil. TBMM'nin kabul tarihi yürürlük tarihi değildir; "
                "yürürlük Resmî Gazete yayımıyla başlar.")

_http = istemci(BASE, ("www.tbmm.gov.tr", "cdn.tbmm.gov.tr"), accept="application/json,text/html,*/*",
                timeout=60.0)

_GUID = r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}"
_KIMLIK = re.compile(r"^(?:tbmm:)?(?:(teklif|kanun):(%s)|rapor:(D\d{2}/Y\d{1,2}/(?:T\d{1,2}/)?[A-Za-z]+/%s\.pdf))$"
                     % (_GUID, _GUID))
_ALAN = re.compile(r"<td[^>]*>\s*<b>(.*?)</b>\s*</td>\s*<td[^>]*>(.*?)</td>", re.S)
_CDN = re.compile(r"""href=["'](https://cdn\.tbmm\.gov\.tr/KKBSPublicFile/([^"']+?))["'][^>]*>\s*([^<]*)<""")
_KANUN_LINK = re.compile(r"""href=["']/Yasama/Kanun/(%s)["'][^>]*>\s*(?:Kanun No\s*:\s*)?(\d*)""" % _GUID, re.I)
_TEKLIF_LINK = re.compile(r"""href=["']/Yasama/KanunTeklifi/(%s)["']""" % _GUID, re.I)
_SATIR_AYIR = re.compile(r'<span class="line"></span>')
_DONEM = re.compile(r"""<option value=["'](%s)["'][^>]*>\s*(\d+)\s*</option>""" % _GUID)


def _yazi(parca: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", parca or ""))).strip()


def _tarih(deger: str) -> str:
    """``24/11/2026`` → ``24.11.2026``."""
    return tr_tarih((deger or "").strip().replace("/", "."))


def rg_durumu(rg_tarih: str, rg_sayi: str) -> Tuple[str, str]:
    """(Resmî Gazete künyesi, yürürlük satırı) from the law page's own two fields."""
    if rg_tarih:
        kunyesi = "%s tarihli%s Resmî Gazete" % (rg_tarih, " ve %s sayılı" % rg_sayi if rg_sayi else "")
        return kunyesi, ("Resmî Gazete'de yayımlandı (%s). Yürürlük tarihi kanunun yürürlük maddesinden okunur: "
                         "yayım tarihi ya da metinde belirtilen tarih." % kunyesi)
    return "", YAYIMLANMADI


# ----------------------------------------------------------------------------- search rows
def teklif_satiri(r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    oz = r.get("onergeninOzeti") or ""
    parcalar = [_yazi(p) for p in _SATIR_AYIR.split(oz)]
    detay = _TEKLIF_LINK.search(oz)
    if not detay:
        return None
    metin = next((m for m in _CDN.finditer(oz) if "WebOnergeMetni" in m.group(2)), None)
    durum = re.search(r"Son Durumu\s*:\s*([^<]+)<", oz)
    esas = (r.get("esasNo") or "").strip()
    donem = (r.get("donemiVeYasamaYili") or "").strip()
    baslik = parcalar[1] if len(parcalar) > 1 else ""
    gelis = _tarih(r.get("baskanligaGelisTarihi") or "")
    return {"id": "teklif:%s" % detay.group(1).lower(), "tur": "teklif", "baslik": baslik,
            "imza": parcalar[0] if parcalar else "", "ozet": parcalar[2] if len(parcalar) > 2 else "",
            "esas_no": esas, "donem_yasama_yili": donem, "baskanliga_gelis": gelis,
            "son_durum": _yazi(durum.group(1)) if durum else "",
            "metin_url": metin.group(1) if metin else "",
            "source_url": BASE + "/Yasama/KanunTeklifi/" + detay.group(1).lower(),
            "citation": kunye(baslik, "TBMM %s. Dönem" % donem.split("/")[0] if donem else "",
                              "Esas No %s" % esas if esas else "",
                              "Başkanlığa geliş %s" % gelis if gelis else ""),
            "resmi_gazete": "", "yururluk": TEKLIF_DURUMU}


def rapor_satiri(r: Dict[str, Any], donem: str = "") -> Optional[Dict[str, Any]]:
    ss = _CDN.search(r.get("siraSayisi") or "")
    if not ss:
        return None
    baslik_html = r.get("baslik") or ""
    baslik = _yazi(_SATIR_AYIR.split(baslik_html)[0])
    sonuc = re.search(r"Sonucu\s*:\s*([^<]+)<", baslik_html)
    kanun = _KANUN_LINK.search(baslik_html)
    no = ss.group(3).strip()
    ek = (r.get("siraSayiEki") or "").strip()
    out = {"id": "rapor:%s" % ss.group(2), "tur": "rapor", "baslik": baslik, "sira_sayisi": no + (" " + ek if ek else ""),
           "dagitim_tarihi": _tarih(r.get("dagitimTarihi") or ""), "sonuc": _yazi(sonuc.group(1)) if sonuc else "",
           "source_url": ss.group(1),
           "citation": kunye("TBMM %s. Dönem" % donem if donem else "TBMM", "S. Sayısı %s" % no if no else "",
                             baslik),
           "resmi_gazete": "", "yururluk": RAPOR_DURUMU}
    if kanun:
        out.update({"kanun_id": "kanun:%s" % kanun.group(1).lower(), "kanun_no": kanun.group(2),
                    "kanun_notu": "Kanunun Resmî Gazete durumu: kurum_karari_getir(kurum='tbmm', id='kanun:%s')"
                                  % kanun.group(1).lower()})
    return out


def kanun_satiri(r: Dict[str, Any], yayimlanan: Optional[set]) -> Optional[Dict[str, Any]]:
    link = _KANUN_LINK.search(r.get("kanunlarNoLink") or "")
    if not link:
        return None
    guid, no = link.group(1).lower(), link.group(2)
    baslik = _yazi(r.get("basligi") or "")
    kabul = _tarih(r.get("kabulTarihi") or "")
    out = {"id": "kanun:%s" % guid, "tur": "kanun", "kanun_no": no, "baslik": baslik, "kabul_tarihi": kabul,
           "source_url": BASE + "/Yasama/Kanun/" + guid,
           "citation": kunye("%s sayılı %s" % (no, baslik) if no else baslik,
                             "TBMM kabul tarihi %s" % kabul if kabul else ""),
           "resmi_gazete": ""}
    if yayimlanan is None:
        out["yururluk"] = ("Resmî Gazete durumu okunamadı; kurum_karari_getir(kurum='tbmm', id='kanun:%s') "
                           "künyeyi kanun sayfasından verir." % guid)
    elif no in yayimlanan:
        out["yururluk"] = ("Resmî Gazete'de yayımlandı. Tarih ve sayı ile yürürlük için "
                           "kurum_karari_getir(kurum='tbmm', id='kanun:%s')." % guid)
    else:
        out["yururluk"] = YAYIMLANMADI
    return out


# ----------------------------------------------------------------------------- upstream calls
def _donemler() -> List[Tuple[str, str]]:
    sayfa = _http.get_text(RAPOR_SAYFA, headers={"Accept": "text/html"})
    i = sayfa.find('name="OrtakDonemId"')
    secenek = _DONEM.findall(sayfa[i:i + 4000]) if i >= 0 else []
    if not secenek:
        raise ValueError("dönem listesi yok")
    return [(guid, no) for guid, no in secenek]


_donem_listesi = Onbellek(_donemler, sure=86400.0)


def _ajax(yol: str, params: List[Tuple[str, Any]], bas: int, adet: int) -> Dict[str, Any]:
    params = list(params) + [("draw", 1), ("start", bas), ("length", adet)]
    veri = _http.get_json(yol, params=params, headers={"X-Requested-With": "XMLHttpRequest"})
    if not isinstance(veri, dict) or "data" not in veri:
        raise ValueError("beklenmeyen cevap")
    return veri


def _kanun_params(args: Dict[str, Any], q: str) -> List[Tuple[str, Any]]:
    no = str(args.get("kanun_no") or "").strip()
    gecmis = str(args.get("gecmis_donem") or "").lower() in ("1", "true", "evet")
    return [("KanunBasligi", "" if no else q), ("KanunNumarasi", no),
            ("GecmisDonemdeArama", "true" if gecmis else "false")]


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    q = (args.get("query") or "").strip()
    tur = (args.get("tur") or "teklif").strip().lower()
    if tur not in ("teklif", "rapor", "kanun"):
        return gecersiz("tur 'teklif', 'rapor' ya da 'kanun' olmalı.")
    limit = sayi(args.get("limit") or args.get("page_size"), 10, en_cok=50)
    sayfa = sayi(args.get("page"), 1, en_cok=100)
    bas = (sayfa - 1) * limit
    try:
        if tur == "teklif":
            veri = _ajax(TEKLIF_AJAX, [("DonemYasamaYili", SIFIR), ("TaksimNo", 0), ("TeklifSicil", SIFIR),
                                       ("SonDurumu", SIFIR), ("MetinArama", q), ("IlkImzaSahibi", "false")],
                         bas, limit)
            sonuclar = [s for s in (teklif_satiri(r) for r in veri["data"]) if s]
            kaynak = SAYFA
        elif tur == "rapor":
            donemler = _donem_listesi.al()
            istenen = str(args.get("donem") or "").strip()
            guid, donem = next(((g, n) for g, n in donemler if n == istenen), donemler[0])
            veri = _ajax(RAPOR_AJAX, [("Donem", 0), ("OrtakDonemId", guid), ("Kelime", q)], bas, limit)
            sonuclar = [s for s in (rapor_satiri(r, donem) for r in veri["data"]) if s]
            kaynak = BASE + RAPOR_SAYFA
        else:
            params = _kanun_params(args, q)
            veri = _ajax(KANUN_AJAX, params, bas, limit)
            yayimlanan: Optional[set] = None
            if veri["data"]:
                try:
                    rg = _ajax(KANUN_AJAX, params + [("ResmiGazetedeYayimiBaslangicTarihi", "01/01/1920"),
                                                     ("ResmiGazetedeYayimiBitisTarihi", "31/12/2099")],
                               0, bas + limit)
                    yayimlanan = {m.group(2) for m in (_KANUN_LINK.search(r.get("kanunlarNoLink") or "")
                                                       for r in rg["data"]) if m}
                except (HttpError, ValueError):
                    yayimlanan = None
            sonuclar = [s for s in (kanun_satiri(r, yayimlanan) for r in veri["data"]) if s]
            kaynak = BASE + "/Yasama/Kanunlar"
    except HttpError as exc:
        return erisilemez(KURUM, exc, SAYFA)
    except (ValueError, KeyError, IndexError):
        return yapi_degisti(KURUM, SAYFA)
    for s in sonuclar:
        s["excerpt"] = ozet(" ".join(x for x in (s.get("baslik"), s.get("ozet")) if x), q)
    rg_tamamla(sonuclar)
    return {"query": q, "tur": tur, "total": int(veri.get("recordsTotal") or 0), "page": sayfa,
            "results": sonuclar, "source_url": kaynak,
            "note": "TBMM'nin kendi arama sayfalarının verisi. Yürürlük yalnız Resmî Gazete'den okunur: teklif ve "
                    "rapor yürürlükte değildir; kabul edilen kanunun Resmî Gazete künyesi kurum_karari_getir"
                    "(kurum='tbmm', id='kanun:...') ile. Teklif metni ve sıra sayısı gerekçeyi taşır."}


def _alanlar(sayfa: str) -> Dict[str, str]:
    return {_yazi(m.group(1)): _yazi(m.group(2)) for m in _ALAN.finditer(sayfa)}


def _metin_oku(url: str) -> Any:
    """Text of a cdn.tbmm.gov.tr document: PDF through pdf_oku, the law's HTML text decoded and stripped."""
    if url.lower().endswith(".pdf"):
        return pdf_oku(_http, url, url, KURUM)
    try:
        govde, basliklar, _ = _http.get(url, headers={"Accept": "text/html,*/*"})
    except HttpError as exc:
        return erisilemez(KURUM, exc, url)
    metin = html_to_text(decode(govde, basliklar))
    if len(metin.strip()) < 100:
        return yapi_degisti(KURUM, url)
    return metin, 0


def _kanun_sayfasi(guid: str) -> Dict[str, Any]:
    url = BASE + "/Yasama/Kanun/" + guid
    sayfa = _http.get_text("/Yasama/Kanun/" + guid, headers={"Accept": "text/html"})
    alan = _alanlar(sayfa)
    if not alan.get("Kanun Numarası"):
        raise ValueError("kanun sayfası beklenen biçimde değil")
    metin = next((m.group(1) for m in _CDN.finditer(sayfa) if "KanunMetni" in m.group(2)), "")
    teklif = _TEKLIF_LINK.search(sayfa)
    rg_tarih = _tarih(alan.get("Resmi Gazete Tarihi", ""))
    rg_sayi = alan.get("Resmi Gazete Numarası", "").strip()
    kunyesi, yururluk = rg_durumu(rg_tarih, rg_sayi)
    no, baslik, kabul = alan["Kanun Numarası"], alan.get("Başlığı", ""), _tarih(alan.get("Kabul Tarihi", ""))
    return {"id": "kanun:%s" % guid, "tur": "kanun", "kanun_no": no, "baslik": baslik, "kabul_tarihi": kabul,
            "kabul_edildigi_birlesim": alan.get("Kabul Edildiği Birleşim", ""),
            "cumhurbaskanligina_gidis": _tarih(alan.get("Cumhurbaşkanlığına Gidiş Tarihi", "")),
            "cumhurbaskaninca_islem": alan.get("Cumhurbaşkanınca Yapılan İşlem", ""),
            "resmi_gazete_tarihi": rg_tarih, "resmi_gazete_sayisi": rg_sayi, "resmi_gazete": kunyesi,
            "yururluk": yururluk, "source_url": url, "metin_url": metin,
            "teklif_id": "teklif:%s" % teklif.group(1).lower() if teklif else "",
            "citation": kunye("%s sayılı %s" % (no, baslik), "TBMM kabul tarihi %s" % kabul if kabul else "",
                              kunyesi)}


_kanunlar: Dict[str, Dict[str, Any]] = {}


def _kanun_bilgi(guid: str) -> Dict[str, Any]:
    """The law page, cached: an unpublished law is read again (it may be published since)."""
    bilgi = _kanunlar.get(guid)
    if bilgi is None or not bilgi["resmi_gazete"]:
        bilgi = _kanunlar[guid] = _kanun_sayfasi(guid)
    return bilgi


def _kanunlasti_mi(s: Dict[str, Any]) -> bool:
    return "kanunlas" in tr_fold(s.get("son_durum") or "")


def rg_tamamla(sonuclar: List[Dict[str, Any]], en_cok: int = RG_TAMAMLA) -> None:
    """Ties the first rows to the Gazette: a law's own RG citation, a report's or bill's law when it was enacted.

    Only what the law page prints is written (RG date and number); the Assembly's adoption date is never given
    as the entry into force. Rows past ``en_cok`` keep the static line and point to kurum_karari_getir."""
    okunan = 0
    for s in sonuclar:
        tur = s.get("tur")
        if tur == "kanun":
            hedef = s["id"] if s.get("yururluk") != YAYIMLANMADI else ""
        elif tur == "rapor":
            hedef = s.get("kanun_id", "")
        else:
            hedef = "teklif" if _kanunlasti_mi(s) else ""
            if hedef:
                s["yururluk"] = KANUNLASTI % s["id"]
        if not hedef or okunan >= en_cok:
            continue
        okunan += 1
        try:
            if hedef == "teklif":
                hedef = _teklif_sayfasi(s["id"].split(":", 1)[1])["kanun_id"]
                if not hedef:
                    continue
            kanun = _kanun_bilgi(hedef.split(":", 1)[1])
        except (HttpError, ValueError):
            continue
        if tur == "kanun":
            s.update({k: kanun[k] for k in ("resmi_gazete", "resmi_gazete_tarihi", "resmi_gazete_sayisi",
                                            "yururluk", "citation")})
        else:
            s.update({"kanun_id": hedef, "kanun_no": kanun["kanun_no"], "kanun_resmi_gazete": kanun["resmi_gazete"],
                      "yururluk": "%s %s sayılı Kanun olarak kabul edildi. %s" % (
                          "Rapor konusu teklif" if tur == "rapor" else "Teklif", kanun["kanun_no"],
                          kanun["yururluk"])})


def _teklif_sayfasi(guid: str) -> Dict[str, Any]:
    sayfa = _http.get_text("/Yasama/KanunTeklifi/" + guid, headers={"Accept": "text/html"})
    alan = _alanlar(sayfa)
    if not alan.get("Esas Numarası"):
        raise ValueError("teklif sayfası beklenen biçimde değil")
    linkler = list(_CDN.finditer(sayfa))
    metin = next((m.group(1) for m in linkler if "WebOnergeMetni" in m.group(2)), "")
    ss = next((m for m in linkler if "DosyaKomisyonRaporunuVerdi" in m.group(2)), None)
    kanun = _KANUN_LINK.search(sayfa)
    esas = re.sub(r"\s*/\s*", "/", alan["Esas Numarası"])
    donem = re.sub(r"\s*/\s*", "/", alan.get("Dönemi ve Yasama Yılı", ""))
    gelis = _tarih(alan.get("Başkanlığa Geliş Tarihi", ""))
    baslik = alan.get("Teklifin Başlığı", "")
    return {"id": "teklif:%s" % guid, "tur": "teklif", "baslik": baslik, "ozet": alan.get("Teklifin Özeti", ""),
            "esas_no": esas, "donem_yasama_yili": donem, "baskanliga_gelis": gelis,
            "son_durum": alan.get("Son Durumu", ""), "sonuc": alan.get("Teklifin Sonucu", ""),
            "metin_url": metin, "sira_sayisi_url": ss.group(1) if ss else "",
            "sira_sayisi": ss.group(3).strip() if ss else "",
            "kanun_id": "kanun:%s" % kanun.group(1).lower() if kanun else "",
            "source_url": BASE + "/Yasama/KanunTeklifi/" + guid,
            "citation": kunye(baslik, "TBMM %s. Dönem" % donem.split("/")[0] if donem else "",
                              "Esas No %s" % esas, "Başkanlığa geliş %s" % gelis if gelis else "")}


# The sıra sayısı cover prints "YASAMA DÖNEMİ YASAMA YILI / 28 5 / SIRA SAYISI: 296"; older ones "Dönem: 28 ... S. Sayısı: 296".
_RAPOR_DONEM = re.compile(r"DÖNEMİ\s+YASAMA\s+YILI\s+(\d{1,2})\s+(\d{1,2})\b|Dönem\s*:\s*(\d+)")
_RAPOR_SS = re.compile(r"(?:SIRA\s+SAYISI|S\.\s*Sayısı)\s*:?\s*(\d+)")


def rapor_kunyesi(metin: str) -> str:
    """Citation of a sıra sayısı from its own cover: term, legislative year when printed, number."""
    bas = metin[:3000]
    d, s = _RAPOR_DONEM.search(bas), _RAPOR_SS.search(bas)
    donem = (d.group(1) or d.group(3)) if d else ""
    yil = d.group(2) if d and d.group(2) else ""
    return kunye("TBMM %s. Dönem" % donem if donem else "TBMM", "%s. Yasama Yılı" % yil if yil else "",
                 "S. Sayısı %s" % s.group(1) if s else "", "komisyon raporu")


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip()
    m = _KIMLIK.match(kimlik)
    if not m:
        return gecersiz("id, kurum_karari_ara(kurum='tbmm') sonucundaki kimliktir (teklif:<guid>, kanun:<guid>, "
                        "rapor:<yol>.pdf).")
    tur, guid, yol = m.group(1) or "rapor", (m.group(2) or "").lower(), m.group(3)
    try:
        if tur == "kanun":
            bilgi = _kanun_sayfasi(guid)
            belge = bilgi["metin_url"]
        elif tur == "teklif":
            bilgi = _teklif_sayfasi(guid)
            bilgi.update({"resmi_gazete": "", "yururluk": TEKLIF_DURUMU})
            if bilgi["kanun_id"]:
                kanun = _kanun_sayfasi(bilgi["kanun_id"].split(":", 1)[1])
                bilgi.update({"kanun_no": kanun["kanun_no"], "resmi_gazete": kanun["resmi_gazete"],
                              "yururluk": "Teklif %s sayılı Kanun olarak kabul edildi. %s"
                                          % (kanun["kanun_no"], kanun["yururluk"])})
            belge = bilgi["metin_url"]
        else:
            url = CDN + "/KKBSPublicFile/" + yol
            bilgi = {"id": "rapor:%s" % yol, "tur": "rapor", "source_url": url, "resmi_gazete": "",
                     "yururluk": RAPOR_DURUMU}
            belge = url
    except HttpError as exc:
        return erisilemez(KURUM, exc, SAYFA)
    except ValueError:
        return yapi_degisti(KURUM, SAYFA)
    if not belge:
        bilgi["note"] = "TBMM sayfasında metin bağlantısı yok; alanlar sayfadan."
        return bilgi
    sonuc = _metin_oku(belge)
    if isinstance(sonuc, dict):
        sonuc.update({k: bilgi[k] for k in ("id", "citation", "resmi_gazete", "yururluk") if k in bilgi})
        return sonuc
    metin, sayfa_sayisi = sonuc
    if tur == "rapor":
        bilgi["citation"] = rapor_kunyesi(metin)
    out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update(bilgi)
    out["belge_url"] = belge
    if sayfa_sayisi:
        out["pdf_sayfa"] = sayfa_sayisi
    return out


def gerekce_yolu(kanun_no: str, page: Any = 1, page_chars: Any = 8000) -> Dict[str, Any]:
    """Gerekçe of an enacted law from the Assembly: law page, its bill page, the sıra sayısı (or bill text)."""
    no = str(kanun_no or "").strip()
    if not no.isdigit():
        return gecersiz("kanun_no sayı olmalı (ör. 7429).")
    try:
        veri = _ajax(KANUN_AJAX, [("KanunBasligi", ""), ("KanunNumarasi", no), ("GecmisDonemdeArama", "false")], 0, 3)
        if not veri["data"]:
            veri = _ajax(KANUN_AJAX, [("KanunBasligi", ""), ("KanunNumarasi", no), ("GecmisDonemdeArama", "true")],
                         0, 3)
        satir = next((kanun_satiri(r, set()) for r in veri["data"]), None)
        if not satir or satir["kanun_no"] != no:
            return {"error": "TBMM kanun aramasında %s sayılı kanun yok." % no, "error_code": "NOT_FOUND",
                    "retry": False, "source_url": BASE + "/Yasama/Kanunlar"}
        kanun = _kanun_sayfasi(satir["id"].split(":", 1)[1])
        teklif = _teklif_sayfasi(kanun["teklif_id"].split(":", 1)[1]) if kanun["teklif_id"] else None
    except HttpError as exc:
        return erisilemez(KURUM, exc, BASE + "/Yasama/Kanunlar")
    except (ValueError, KeyError):
        return yapi_degisti(KURUM, BASE + "/Yasama/Kanunlar")
    bilgi = {"kaynak": "TBMM", "kanun": {k: kanun[k] for k in ("id", "kanun_no", "baslik", "kabul_tarihi",
                                                                 "resmi_gazete", "yururluk", "source_url")},
             "resmi_gazete": kanun["resmi_gazete"], "yururluk": kanun["yururluk"]}
    if not teklif:
        bilgi.update({"error": "TBMM kanun sayfasında teklif bağlantısı yok; gerekçe için sayfaya bakın.",
                      "error_code": "NOT_FOUND", "retry": False, "source_url": kanun["source_url"]})
        return bilgi
    belge = teklif["sira_sayisi_url"] or teklif["metin_url"]
    bilgi.update({"teklif": {k: teklif[k] for k in ("id", "baslik", "esas_no", "sira_sayisi", "source_url")},
                  "belge": "sıra sayısı (komisyon raporu, teklif ve gerekçesi)" if teklif["sira_sayisi_url"]
                  else "kanun teklifinin metni (gerekçesiyle)",
                  "belge_url": belge,
                  "citation": kunye(kanun["citation"], "gerekçe: %s" % teklif["citation"])})
    if not belge:
        bilgi.update({"error": "Teklif sayfasında metin bağlantısı yok.", "error_code": "NOT_FOUND", "retry": False,
                      "source_url": teklif["source_url"]})
        return bilgi
    sonuc = _metin_oku(belge)
    if isinstance(sonuc, dict):
        sonuc.update(bilgi)
        return sonuc
    out = paginate(sonuc[0], page or 1, int(page_chars or 8000))
    out.update(bilgi)
    return out


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Başlık ya da özette geçen kelimeler"},
    "tur": {"type": "string", "enum": ["teklif", "rapor", "kanun"],
            "description": "teklif (varsayılan, yasama döneminin teklifleri), rapor (komisyon raporu, sıra sayısı), "
                           "kanun (kabul edilen kanun; Resmî Gazete durumuyla)"},
    "donem": {"type": "integer", "description": "rapor için yasama dönemi (21 ile 28; boş: güncel dönem)"},
    "kanun_no": {"type": "integer", "description": "kanun için kanun numarası"},
    "gecmis_donem": {"type": "boolean", "description": "kanun için eski dönemlerde de ara"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 10, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "kurum_karari_ara sonucundaki kimlik (teklif:<guid>, kanun:<guid>, "
                                            "rapor:<yol>.pdf)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="tbmm", label="TBMM: kanun teklifleri, komisyon raporları ve kabul edilen kanunlar", kind="kurum",
    notes="Canlı. Kanun teklifi (esas no, özet, son durum, gerekçeli metin), komisyon raporu (sıra sayısı) ve "
          "kabul edilen kanun (kabul tarihi, Resmî Gazete künyesi). Yürürlük yalnız Resmî Gazete'den: teklif ve "
          "rapor yürürlükte değildir, Resmî Gazete'de yayımlanmamış kanun yürürlükte değildir. mevzuat_gerekce "
          "gerekçe bulamazsa bu kaynağın sıra sayısına gider.",
    search=search, get=get, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=SAYFA,
)
