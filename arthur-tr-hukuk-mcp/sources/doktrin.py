"""Turkish legal doctrine: ``doktrin_ara`` and ``doktrin_getir`` (office decision A210, shared layer).

Two open, keyless sources, read live for each question; no index, no stored copy of any work (the text of the last
few works stays in memory for ten minutes, so that reading on does not download the PDF again):

* **TR Dizin** (TÜBİTAK ULAKBİM, ``search.trdizin.gov.tr``): refereed articles with authors, journal, issue, pages,
  DOI, access type and, for open access works, the PDF;
* **OpenAIRE Graph** (``api.openaire.eu``): theses and books collected from university repositories.

Rules this module keeps:

* a citation is built only from the fields of the record; a missing field stays out;
* the licence label always says where it was read (repository page, DOAJ journal entry, record) and is "belirsiz"
  when nothing says it: open access is not a licence;
* ``getir`` returns passages of whole sentences with their PDF page, or up to six consecutive pages (``sayfa``); a
  work under a no-derivatives licence gives passages only (A210), a closed work its abstract and address only;
* a source that cannot be read is reported (``eksik`` or ``unavailable``), never shown as "no work found".

Only the hosts in ``ACIK_ALANLAR`` are opened. Every request goes through ``net.Http`` and ``sinir.py``.
Not a source module: it is not listed in ``sources.MODULES``.
"""

from __future__ import annotations

import html as _html
import re
import threading
import time
import unicodedata
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterable, List, Optional, Tuple

from net import decode
from sources import uc_dil
from sources.kurum_ortak import HttpError, erisilemez, gecersiz, istemci, kunye, sayi, yapi_degisti
from textx import HAS_PYPDF, clean_ws, pdf_pages, strip_tags, tr_fold

TRDIZIN = "https://search.trdizin.gov.tr"
OPENAIRE = "https://api.openaire.eu"
OPENAIRE_SAYFA = "https://explore.openaire.eu/search/result?id="
TRDIZIN_ARA = "/api/defaultSearch/publication/"
OPENAIRE_ARA = "/graph/v2/researchProducts"

# YÖK Açık Bilim has no DNS record any more (25.12.2026); OpenAIRE still gives its addresses for many theses.
_OLU = "acikbilim.yok.gov.tr"

# Where an open work may be read from: DOI and handle resolvers, DergiPark, Turkish university repositories.
ACIK_ALANLAR = ("doi.org", "handle.net", "dergipark.org.tr", "edu.tr")

_trdizin = istemci(TRDIZIN, domains=["trdizin.gov.tr"], accept="application/json,application/pdf,*/*")
_openaire = istemci(OPENAIRE, domains=["api.openaire.eu"], accept="application/json")
_doaj = istemci("https://doaj.org", domains=["doaj.org"], accept="application/json", timeout=20.0)
_acik = istemci("https://hdl.handle.net", domains=ACIK_ALANLAR, accept="text/html,application/pdf,*/*")

TUR_ADI = {"makale": "makale", "Master thesis": "yüksek lisans tezi", "Doctoral thesis": "doktora tezi",
           "Thesis": "tez", "Book": "kitap", "Part of book or chapter of book": "kitap bölümü"}
_OA_TURLER = "Master thesis,Doctoral thesis,Thesis,Book,Part of book or chapter of book"

EN_COK_IFADE = 3
ADAY = 20                  # records read per phrase and source
PASAJ_BOY = 900
EN_COK_PASAJ = 5
CUMLE_PAY = 450            # how far a passage may grow on each side to reach a sentence end
SAYFA_ADEDI = 4            # consecutive pages by default
EN_COK_SAYFA = 6
SAYFA_BOY = 20000          # characters of consecutive pages in one answer
PDF_SURE_S = 25.0          # time spent on extracting text from one PDF
_pdf_kilit = threading.Semaphore(1)

METIN_SURE_S, METIN_ADET = 600.0, 4
_metinler: Dict[str, Tuple[float, List[str], int, Dict[str, str]]] = {}      # id → (time, pages, page count, licence)
_metin_kilit = threading.Lock()

METIN: Dict[str, Dict[str, str]] = {
    "veri": uc_dil.VERI_CEKILEMEDI,
    "nitelik": {
        "tr": "Doktrin bağlayıcı değildir ve yayımlandığı yılın mevzuatını anlatır: madde metnini tr_mevzuat_madde_getir, "
              "yargı uygulamasını tr_ictihat_ara ile teyit edin.",
        "az": "Doktrina məcburi deyil və nəşr olunduğu ilin qanunvericiliyini izah edir: maddənin mətnini "
              "tr_mevzuat_madde_getir, məhkəmə təcrübəsini tr_ictihat_ara ilə təsdiqləyin.",
        "en": "Doctrine is not binding and describes the law of its publication year: confirm the article text with "
              "tr_mevzuat_madde_getir and court practice with tr_ictihat_ara."},
    "bulunamadi": {
        "tr": "Bu ifadelerle kayıt bulunamadı. Bu, eser olmadığını göstermez: iki ya da üç kelimelik hukuk terimiyle "
              "yeniden arayın, soru cümlesi yazmayın.",
        "az": "Bu ifadələrlə qeyd tapılmadı. Bu, əsərin olmadığını göstərmir: iki və ya üç sözlük hüquq termini ilə "
              "yenidən axtarın, sual cümləsi yazmayın.",
        "en": "No record matched these phrases. This does not show that no work exists: search again with a legal term "
              "of two or three words, not a full question."},
    "eksik": {
        "tr": "Kaynakların bir kısmı okunamadı, liste eksiktir. UYARI: veri çekilemedi, teyidiniz gerekli: {0}",
        "az": "Mənbələrin bir hissəsi oxunmadı, siyahı natamamdır. XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz "
              "tələb olunur: {0}",
        "en": "Some of the sources could not be read, the list is incomplete. WARNING: data could not be retrieved, "
              "please verify: {0}"},
    "kapali": {
        "tr": "Eser açık erişimli değil: yalnız künye ve özet verilir, tam metni okunmuş gibi alıntılamayın: {0}",
        "az": "Əsər açıq girişli deyil: yalnız biblioqrafik məlumat və xülasə verilir, tam mətni oxunmuş kimi sitat "
              "gətirməyin: {0}",
        "en": "The work is not open access: only the citation and the abstract are given, do not quote it as if the "
              "full text had been read: {0}"},
    "taranmis": {
        "tr": "PDF taranmış görüntü, metin katmanı yok; metin okunamadı, eseri kaynağından açın: {0}",
        "az": "PDF skan edilmiş təsvirdir, mətn qatı yoxdur; mətn oxunmadı, əsəri mənbəyindən açın: {0}",
        "en": "The PDF is a scanned image without a text layer; the text could not be read, open the work at its "
              "source: {0}"},
    "pasaj_yok": {
        "tr": "Aranan kelimeler eserin okunan sayfalarında bulunamadı; find alanını değiştirin ya da başka esere bakın.",
        "az": "Axtarılan sözlər əsərin oxunan səhifələrində tapılmadı; find sahəsini dəyişin və ya başqa əsərə baxın.",
        "en": "The words were not found in the pages read; change find or look at another work."},
    "devami": {
        "tr": "Yazara görüş yüklemeden önce pasajın sayfasını ve devamını okuyun: aynı id ile sayfa=pdf_sayfa.",
        "az": "Müəllifə fikir aid etməzdən əvvəl parçanın səhifəsini və davamını oxuyun: eyni id ilə sayfa=pdf_sayfa.",
        "en": "Before attributing a view to the author, read the page of the passage and what follows: same id with "
              "sayfa=pdf_sayfa."},
    "nd": {
        "tr": "Eserin lisansı değiştirmeye kapalı (ND): art arda sayfa verilmez, yalnız kısa pasaj. Tamamını "
              "kaynağından okuyun: {0}",
        "az": "Əsərin lisenziyası dəyişdirməyə qapalıdır (ND): ardıcıl səhifə verilmir, yalnız qısa parça. Tamamını "
              "mənbəyindən oxuyun: {0}",
        "en": "The licence of the work allows no derivatives (ND): consecutive pages are not given, only short "
              "passages. Read the whole at its source: {0}"},
    "sayfa_yok": {
        "tr": "İstenen sayfa okunan sayfalar arasında yok (okunan_sayfa ve toplam_sayfa alanlarına bakın).",
        "az": "İstənilən səhifə oxunan səhifələr arasında yoxdur (okunan_sayfa və toplam_sayfa sahələrinə baxın).",
        "en": "The page asked for is not among the pages read (see okunan_sayfa and toplam_sayfa)."},
    "kismi": {
        "tr": "Eserin yalnız ilk sayfaları okundu (okunan_sayfa alanı); kalan sayfalar aranmadı.",
        "az": "Əsərin yalnız ilk səhifələri oxundu (okunan_sayfa sahəsi); qalan səhifələr axtarılmadı.",
        "en": "Only the first pages of the work were read (okunan_sayfa); the rest was not searched."},
    "alinti": {
        "tr": "Kısa alıntı yapın, künyeyi ve bağlantıyı yazın. pdf_sayfa dosyadaki sıradır, basılı sayfa numarası "
              "değildir. Lisans etiketi üst veriden okunur, izin yerine geçmez.",
        "az": "Qısa sitat gətirin, biblioqrafik məlumatı və keçidi yazın. pdf_sayfa fayldakı sıradır, çap səhifəsinin "
              "nömrəsi deyil. Lisenziya etiketi metaməlumatdan oxunur, icazəni əvəz etmir.",
        "en": "Quote briefly and give the citation and the link. pdf_sayfa is the position in the file, not the printed "
              "page number. The licence label is read from metadata and does not replace permission."},
}

_BOS = frozenset("ve veya ya da ile icin bir bu su o mi mu ne nasil neden gibi gore kadar her cok daha en olan olarak "
                 "eder edilir olur midir nedir hangi ise de ki".split())
_HUKUK = re.compile(r"\b(hukuk|hukuki|kanun|dava|sozlesme|borclar kanunu|medeni kanun|yargitay|law|legal)")
_UUID = r"[0-9a-fA-F-]{36}"
_DOGRULAMA = re.compile(r"/dogrulama/|captcha|/challenge", re.I)
_CC = re.compile(r"creativecommons\.org/(?:licenses/([a-z\-]+)|publicdomain/(zero|mark))", re.I)


def _temiz(s: Any) -> str:
    # NFC: some repositories send ş and ğ as a letter plus a combining mark.
    return unicodedata.normalize("NFC", " ".join(_html.unescape(strip_tags(str(s or ""))).split()))


def _anahtar(baslik: str) -> str:
    return re.sub(r"[^a-z0-9]", "", tr_fold(baslik))[:70]


def kokler(q: str) -> List[str]:
    """Search words reduced to folded prefixes (Turkish suffixes come at the end): ``nafakası`` → ``nafaka``."""
    out: List[str] = []
    for w in re.findall(r"[a-z0-9]+", tr_fold(q)):
        if w in _BOS or len(w) < 3:
            continue
        k = w[:6] if len(w) > 6 else (w[:4] if len(w) > 4 else w)
        if k not in out:
            out.append(k)
    return out


def _kapsama(metin: str, kk: List[str]) -> int:
    f = " " + re.sub(r"[^a-z0-9]+", " ", tr_fold(metin))
    return sum(1 for k in kk if " " + k in f)


# --------------------------------------------------------------------------- #
# Licence                                                                      #
# --------------------------------------------------------------------------- #
def lisans_adi(ham: str) -> str:
    """``CC BY NC``, ``by-nc-nd``, a creativecommons.org address → ``CC BY-NC-ND``; anything else → empty."""
    ham = (ham or "").strip()
    m = _CC.search(ham)
    if m:
        ham = "cc0" if m.group(2) == "zero" else ("" if m.group(2) else "cc " + m.group(1))
    f = re.sub(r"[^a-z0-9]+", " ", ham.lower()).strip()
    if f.startswith(("cc0", "cc zero")):
        return "CC0"
    ek = f.split()
    if "by" not in ek or "cc" not in ek:
        return ""
    return "CC BY" + "".join("-" + p.upper() for p in ("nc", "nd", "sa") if p in ek)


def _lisans(etiket: str = "", dayanak: str = "") -> Dict[str, str]:
    return {"etiket": etiket or "belirsiz", "dayanak": dayanak if etiket else "kaynak kayıtlarında lisans yazmıyor"}


def _uygun(adres: str) -> bool:
    return _acik.allowed(re.sub(r"^http://", "https://", adres))


def _okunur(k: Dict[str, Any]) -> str:
    """What ``getir`` can try: the text, or only the abstract (closed, or no address this module opens)."""
    adresler = list(k.get("_adresler") or []) + ([k["_pdf"]] if str(k.get("_pdf") or "").startswith("http") else [])
    var = bool(re.fullmatch(_UUID, str(k.get("_pdf") or "")) or k.get("doi") or any(_uygun(a) for a in adresler))
    return "metin denenebilir" if var and k["erisim"] not in ("kapalı", "ambargolu") else "yalnız künye ve özet"


# --------------------------------------------------------------------------- #
# Records                                                                      #
# --------------------------------------------------------------------------- #
def _trdizin_kaydi(s: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    ozler = [a for a in s.get("abstracts") or [] if isinstance(a, dict)]
    ozler.sort(key=lambda a: a.get("language") != "TUR")
    baslik = next((_temiz(a.get("title")) for a in ozler if _temiz(a.get("title"))), _temiz(s.get("orderTitle")))
    if not baslik or not s.get("id"):
        return None
    yazarlar = [_temiz(a.get("name") or a.get("inPublicationName")) for a in s.get("authors") or []
                if isinstance(a, dict) and a.get("duty", "AUTHOR") == "AUTHOR"]
    dergi, sayi_ = s.get("journal") or {}, s.get("issue") or {}
    yil = str(s.get("publicationYear") or sayi_.get("year") or "")
    bas, son = str(s.get("startPage") or "").strip(), str(s.get("endPage") or "").strip()
    sayfa = "s. %s-%s" % (bas, son) if bas and son and bas != son else ("s. " + bas if bas else "")
    return {
        "id": "trdizin:%s" % s["id"], "tur": "makale", "baslik": baslik, "yazarlar": [y for y in yazarlar if y],
        "yil": yil,
        "kunye": kunye(" / ".join(y for y in yazarlar if y), "“%s”" % baslik, _temiz(dergi.get("name")),
                       "C. %s" % sayi_["volume"] if sayi_.get("volume") else "",
                       "S. %s" % sayi_["number"] if sayi_.get("number") else "", yil, sayfa),
        "erisim": {"OPEN": "açık", "CLOSED": "kapalı"}.get(str(s.get("accessType")), "belirsiz"),
        "lisans": _lisans(), "doi": s.get("doi") or "",
        "source_url": "%s/tr/yayin/detay/%s" % (TRDIZIN, s["id"]),
        "ozet": next((_temiz(a.get("abstract")) for a in ozler if _temiz(a.get("abstract"))), ""),
        "_hukuk": any("Hukuk" in str(k.get("name")) for k in s.get("subjects") or [] if isinstance(k, dict)),
        "_issn": [i for i in (dergi.get("eissn"), dergi.get("issn")) if i], "_pdf": s.get("pdf") or "",
    }


def _openaire_kaydi(r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    baslik = _temiz(r.get("mainTitle"))
    if not baslik or not r.get("id"):
        return None
    ornekler = [i for i in r.get("instances") or [] if isinstance(i, dict)]
    turler = [i.get("type") for i in ornekler if i.get("type") in TUR_ADI]
    tur = TUR_ADI[turler[0]] if turler else "eser"
    yazarlar = [_temiz("%s %s" % (a["name"], a["surname"]) if a.get("name") and a.get("surname") else a.get("fullName"))
                for a in r.get("authors") or [] if isinstance(a, dict)]
    yil = str(r.get("publicationDate") or "")[:4]
    lis = next((x for x in (lisans_adi(i.get("license") or "") for i in ornekler) if x), "")
    adresler: List[str] = []
    for i in ornekler:
        for u in i.get("urls") or []:
            u = re.sub(r"^http://", "https://", str(u))
            if u not in adresler:
                adresler.append(u)
    ozler = [_temiz(d) for d in r.get("descriptions") or []]
    konular = " ".join(str(((k or {}).get("subject") or {}).get("value") or "") for k in r.get("subjects") or [])
    dil = str((r.get("language") or {}).get("code") or "").lower()
    acik = (r.get("bestAccessRight") or {}).get("label") or ""
    adresler.sort(key=lambda u: _OLU in u)
    return {
        "id": "openaire:%s" % r["id"], "tur": tur, "baslik": baslik, "yazarlar": [y for y in yazarlar if y],
        "yil": yil,
        "kunye": kunye(" / ".join(y for y in yazarlar if y), baslik,
                       {"yüksek lisans tezi": "Yüksek Lisans Tezi", "doktora tezi": "Doktora Tezi"}.get(tur, ""),
                       _temiz(r.get("publisher")), yil),
        "erisim": {"OPEN": "açık", "OPEN SOURCE": "açık", "CLOSED": "kapalı", "RESTRICTED": "kapalı",
                   "EMBARGO": "ambargolu"}.get(acik.upper(), "belirsiz"),
        "lisans": _lisans(lis, "OpenAIRE kaydı"), "doi": "",
        "source_url": adresler[0] if adresler and _OLU not in adresler[0] else OPENAIRE_SAYFA + urllib.parse.quote(r["id"], safe=""),
        "ozet": next((o for o in ozler if o), ""),
        # Turkish law works only: the law must be in the title or the subjects, or more than once in the abstract.
        "_hukuk": (dil in ("", "tur", "eng", "und", "mul")
                   and bool(_HUKUK.search(tr_fold(konular + " " + baslik))
                            or len(_HUKUK.findall(tr_fold(ozler[0] if ozler else ""))) > 1)),
        "_adresler": adresler,
    }


# --------------------------------------------------------------------------- #
# Search                                                                       #
# --------------------------------------------------------------------------- #
def _trdizin_ara(q: str) -> Tuple[List[Dict[str, Any]], int]:
    veri = _trdizin.get_json(TRDIZIN_ARA, params={"q": q, "order": "relevance-DESC", "limit": ADAY, "page": 1})
    h = veri.get("hits") if isinstance(veri, dict) else None
    if not isinstance(h, dict) or not isinstance(h.get("hits"), list):
        raise ValueError("hits")
    kayitlar = [_trdizin_kaydi(x.get("_source") or {}) for x in h["hits"] if isinstance(x, dict)]
    return [k for k in kayitlar if k], int((h.get("total") or {}).get("value") or 0)


def _openaire_ara(q: str) -> Tuple[List[Dict[str, Any]], int]:
    veri = _openaire.get_json(OPENAIRE_ARA, params={"search": q, "pageSize": ADAY, "instanceType": _OA_TURLER})
    if not isinstance(veri, dict) or not isinstance(veri.get("results"), list):
        raise ValueError("results")
    kayitlar = [_openaire_kaydi(x) for x in veri["results"] if isinstance(x, dict)]
    return [k for k in kayitlar if k], int((veri.get("header") or {}).get("numFound") or 0)


KAYNAKLAR = {"makale": ("TR Dizin", _trdizin_ara, TRDIZIN + "/"),
             "tez": ("OpenAIRE", _openaire_ara, "https://explore.openaire.eu/")}

ARA_SCHEMA = {
    "type": "object",
    "properties": {
        "ifadeler": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": EN_COK_IFADE,
                     "description": "1 ile 3 kısa hukuk terimi, her biri 2 ile 4 kelime (ör. [\"aşırı ifa güçlüğü\", "
                                    "\"sözleşmenin uyarlanması\"]). Soru cümlesi ve müvekkil adı yazmayın."},
        "tur": {"type": "string", "enum": ["hepsi", "makale", "tez"],
                "description": "makale: TR Dizin; tez: OpenAIRE tez ve kitapları; varsayılan hepsi"},
        "yil_en_az": {"type": "integer", "description": "En erken yayın yılı"},
        "yalniz_acik": {"type": "boolean", "description": "Yalnız açık erişimli eserler"},
        "limit": {"type": "integer", "minimum": 1, "maximum": 20, "description": "En çok sonuç (varsayılan 10)"},
    },
    "required": ["ifadeler"],
}


def _kaynak_tara(tur: str, ifadeler: List[str]) -> Tuple[List[Tuple[int, List[Dict[str, Any]]]], List[Dict[str, Any]],
                                                         Optional[Exception]]:
    listeler, sayim, hata = [], [], None
    ad, fn, _ = KAYNAKLAR[tur]
    for i, q in enumerate(ifadeler):
        try:
            kayitlar, toplam = fn(q)
        except (HttpError, ValueError) as exc:
            hata = exc
            sayim.append({"kaynak": ad, "ifade": q, "okunamadi": True})
            if getattr(exc, "status", 0) == 429:
                break
            continue
        listeler.append((i, kayitlar))
        sayim.append({"kaynak": ad, "ifade": q, "toplam": toplam})
    return listeler, sayim, hata


def _hata(tur: str, exc: Exception) -> Dict[str, Any]:
    ad, _, adres = KAYNAKLAR[tur]
    out = erisilemez(ad, exc, adres) if isinstance(exc, HttpError) else yapi_degisti(ad, adres)
    out.pop("uyari", None)
    return uc_dil.ekle(out, METIN, ["veri"], adres)


def ara(args: Dict[str, Any]) -> Dict[str, Any]:
    ham = args.get("ifadeler") or args.get("query") or []
    ham = [ham] if isinstance(ham, str) else ham
    if not isinstance(ham, list):
        return gecersiz("ifadeler bir liste olmalı.")
    ifadeler: List[str] = []
    for x in ham:
        x = " ".join(str(x or "").split())[:120]
        if len(x) >= 3 and x not in ifadeler:
            ifadeler.append(x)
    if not ifadeler:
        return gecersiz("ifadeler: en az bir hukuk terimi yazın (en az 3 harf).")
    ifadeler = ifadeler[:EN_COK_IFADE]
    tur = str(args.get("tur") or "hepsi")
    if tur not in ("hepsi", "makale", "tez"):
        return gecersiz("tur: hepsi, makale ya da tez.")
    limit = sayi(args.get("limit"), 10, en_cok=20)
    yil = sayi(args.get("yil_en_az"), 0, en_az=0, en_cok=2100)
    turler = ["makale", "tez"] if tur == "hepsi" else [tur]

    with ThreadPoolExecutor(len(turler)) as havuz:
        cevaplar = dict(zip(turler, havuz.map(lambda t: _kaynak_tara(t, ifadeler), turler)))
    hatalar = {t: c[2] for t, c in cevaplar.items() if c[2] is not None}
    if not any(c[0] for c in cevaplar.values()):
        t = turler[0]
        return _hata(t, hatalar[t])

    # Reciprocal rank fusion over phrases and sources; words of the phrase in the title break the near ties.
    puan: Dict[str, float] = {}
    eser: Dict[str, Dict[str, Any]] = {}
    elenen = 0
    for t in turler:
        for i, kayitlar in cevaplar[t][0]:
            kk, sira = kokler(ifadeler[i]), 0
            for k in kayitlar:
                if not k["_hukuk"]:
                    elenen += 1
                    continue
                sira += 1
                if yil and not (k["yil"].isdigit() and int(k["yil"]) >= yil):
                    continue
                if args.get("yalniz_acik") and k["erisim"] != "açık":
                    continue
                a = _anahtar(k["baslik"])
                if a not in eser or (_okunur(eser[a]).startswith("yalnız") and _okunur(k).startswith("metin")):
                    eser[a] = k
                puan[a] = puan.get(a, 0.0) + 1.0 / (20 + sira) + 0.02 * _kapsama(k["baslik"], kk) / max(1, len(kk))
    secilen = sorted(eser, key=lambda a: -puan[a])[:limit]
    sonuclar = []
    for a in secilen:
        k = {x: y for x, y in eser[a].items() if not x.startswith("_") and y not in ("", [])}
        k["okuma"] = _okunur(eser[a])
        if len(k.get("ozet", "")) > 420:
            k["ozet"] = k["ozet"][:420].rsplit(" ", 1)[0] + "…"
        sonuclar.append(k)
    out: Dict[str, Any] = {"ifadeler": ifadeler, "taranan": [s for t in turler for s in cevaplar[t][1]],
                           "hukuk_disi_elenen": elenen, "sonuclar": sonuclar}
    kodlar = []
    if hatalar:
        out["eksik"] = [KAYNAKLAR[t][0] for t in hatalar]
        kodlar.append("eksik")
    kodlar.append("nitelik" if sonuclar else "bulunamadi")
    return uc_dil.ekle(out, METIN, kodlar, KAYNAKLAR[next(iter(hatalar), turler[0])][2])


# --------------------------------------------------------------------------- #
# Reading                                                                      #
# --------------------------------------------------------------------------- #
GETIR_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "description": "doktrin_ara sonucundaki id (trdizin:… ya da openaire:…)"},
        "find": {"type": "string", "description": "Eserde aranacak kelimeler (ör. \"öngörülemezlik döviz uyarlama\"); "
                                                  "sayfa verilmezse zorunlu"},
        "pasaj": {"type": "integer", "minimum": 1, "maximum": EN_COK_PASAJ,
                  "description": "En çok pasaj (varsayılan 3)"},
        "sayfa": {"type": "integer", "minimum": 1,
                  "description": "Bu PDF sayfasından başlayarak art arda sayfa okur (pasajın pdf_sayfa değeri ya da "
                                 "sonraki_sayfa); verilirse pasaj aranmaz"},
        "sayfa_adedi": {"type": "integer", "minimum": 1, "maximum": EN_COK_SAYFA,
                        "description": "sayfa ile: kaç sayfa (varsayılan %d)" % SAYFA_ADEDI},
    },
    "required": ["id"],
}

# Turkish PDFs set in old Windows fonts come out with the Latin-1 letters of the same code points.
_ESKI = str.maketrans("ýþðÝÞÐ", "ışğİŞĞ")
# Another old font: these three letters are never Turkish.
_ESKI2 = str.maketrans("ĢĠġ", "şİŞ")


def _onar(sayfalar: List[str]) -> List[str]:
    sayfalar = [unicodedata.normalize("NFC", s) for s in sayfalar]
    hepsi = "".join(sayfalar)
    if sum(hepsi.count(c) for c in "ýþðÝÞÐ") > 20 and sum(hepsi.count(c) for c in "ışğ") < 20:
        sayfalar = [s.translate(_ESKI) for s in sayfalar]
    return [clean_ws(re.sub(r"(\w)[-\u00ad]\s*\n\s*(\w)", r"\1\2", s.translate(_ESKI2))) for s in sayfalar]


# A sentence ends at . ! ? (a footnote number may follow) before a capital, a digit is not a word: "m. 138" and
# "3. Bası" do not end one, nor do the abbreviations of a legal text.
_SON = re.compile(r"([^\W\d_]*)\d{0,3}[.!?…][\"”’')\]]*\d{0,3}\s+(?=[\"“‘'(\[]?[A-ZÇĞİÖŞÜÂÎÛ])")
_KISALTMA = frozenset("bkz krş karş vd vdd yay yayın çev haz prof doç dr av arş gör cit dn sf md mad fık abs vb vs bs der ed "
                      "örn yarg hgk ibk age agm agt no nr par prg cilt sayı sy op art aufl hrsg ltd şti aş ist ank kn".split())


def _cumleler(tek: str) -> List[int]:
    """Positions where a sentence starts in ``tek`` (after the end of the one before)."""
    return [m.end() for m in _SON.finditer(tek)
            if len(m.group(1)) > 2 and m.group(1).replace("İ", "i").replace("I", "ı").lower() not in _KISALTMA]


def _tam_cumle(tek: str, bas: int, son: int) -> str:
    """``tek[bas:son]`` grown to whole sentences; "…" marks a side where no sentence end is near."""
    sinirlar = _cumleler(tek)
    b = max([0] * (bas <= CUMLE_PAY) + [s for s in sinirlar if bas - CUMLE_PAY <= s <= bas], default=None)
    e = min([s for s in sinirlar if son <= s <= son + CUMLE_PAY] + [len(tek)] * (len(tek) - son <= CUMLE_PAY), default=None)
    # The first and last line of a page may still run on to the next one.
    basta = b is None or (b == 0 and not re.match(r"[\W\d]*[A-ZÇĞİÖŞÜ]", tek))
    sonda = e is None or (e == len(tek) and not re.search(r"[.!?][\"”’')\]]*\d{0,3}\s*$", tek))
    return ("…" if basta else "") + tek[bas if b is None else b:son if e is None else e].strip() + ("…" if sonda else "")


def ardisik(sayfalar: List[str], ilk: int, adet: int) -> Tuple[List[Dict[str, Any]], int]:
    """Consecutive pages from ``ilk`` (1 based) within ``SAYFA_BOY`` → ``(pages, next page or 0)``."""
    cik: List[Dict[str, Any]] = []
    kalan, no = SAYFA_BOY, ilk
    while no <= len(sayfalar) and len(cik) < adet:
        tek = " ".join(sayfalar[no - 1].split())
        if cik and len(tek) > kalan:
            break
        cik.append({"pdf_sayfa": no, "metin": tek if len(tek) <= SAYFA_BOY else tek[:SAYFA_BOY] + "…"})
        kalan -= len(tek)
        no += 1
    return cik, no if cik and no <= len(sayfalar) else 0


def pasajlar(sayfalar: List[str], find: str, adet: int) -> List[Dict[str, Any]]:
    """The places that hold the most of the searched words, in whole sentences, best first, at most two from one page."""
    kk = kokler(find)
    adaylar: List[Tuple[int, int, int, int, str]] = []
    for no, metin in enumerate(sayfalar, 1):
        tek = " ".join(metin.split())
        if tek.count("....") > 5 or tek.count(". . .") > 5:      # table of contents
            continue
        for bas in range(0, max(1, len(tek)), PASAJ_BOY // 2):
            parca = tek[bas:bas + PASAJ_BOY]
            if bas and len(parca) < PASAJ_BOY // 2:
                break
            f = " " + re.sub(r"[^a-z0-9]+", " ", tr_fold(parca))
            sayac = [f.count(" " + k) for k in kk]
            cesit = sum(1 for s in sayac if s)
            if cesit:
                adaylar.append((cesit, sum(min(s, 3) for s in sayac), no, bas, parca))
    adaylar.sort(key=lambda a: (-a[0], -a[1], a[2], a[3]))
    secilen: List[Tuple[int, int, int, int, str]] = []
    for a in adaylar:
        ayni = [s for s in secilen if s[2] == a[2]]
        if len(ayni) >= 2 or any(abs(s[3] - a[3]) < PASAJ_BOY + CUMLE_PAY for s in ayni):
            continue
        secilen.append(a)
        if len(secilen) >= adet:
            break
    return [{"pdf_sayfa": no, "bulunan_kelime": "%d/%d" % (cesit, len(kk)),
             "metin": _tam_cumle(" ".join(sayfalar[no - 1].split()), bas, bas + len(parca))}
            for cesit, _, no, bas, parca in secilen]


def _doaj_lisansi(issn: Iterable[str]) -> str:
    for i in issn:
        try:
            veri = _doaj.get_json("/api/search/journals/issn%3A" + urllib.parse.quote(str(i)))
            for r in (veri or {}).get("results") or []:
                for l in (r.get("bibjson") or {}).get("license") or []:
                    ad = lisans_adi(l.get("type") or "")
                    if ad:
                        return ad
        except (HttpError, ValueError, AttributeError):
            return ""                                   # the label stays "belirsiz"; the work itself is still read
    return ""


def _sayfadan(adres: str) -> Tuple[bytes, str, str]:
    """An open address → ``(PDF bytes or empty, final address, licence)``; one landing page is followed."""
    govde, basliklar, son = _acik.get(adres)
    if govde.startswith(b"%PDF"):
        return govde, son, ""
    if _DOGRULAMA.search(urllib.parse.urlsplit(son).path):
        # The repository asks for a human check: it is not answered here, the reader opens the page.
        raise ValueError("arşiv sayfası insan doğrulaması istiyor: %s" % urllib.parse.urlsplit(son).hostname)
    metin = _html.unescape(decode(govde, basliklar))
    m = _CC.search(metin)
    lis = lisans_adi(m.group(0)) if m else ""
    m = (re.search(r'citation_pdf_url"\s+content="([^"]+)', metin)
         or re.search(r'content="([^"]+)"\s+name="citation_pdf_url"', metin)
         or re.search(r'["\'](/bitstreams?/[^"\'\s<>\\]+/download)', metin)
         or re.search(r'href="([^"]*/bitstream/[^"]+\.pdf[^"]*)"', metin, re.I))
    if not m:
        return b"", son, lis
    govde, _, son2 = _acik.get(re.sub(r"^http://", "https://", urllib.parse.urljoin(son, m.group(1))))
    return (govde if govde.startswith(b"%PDF") else b""), son2, lis


def _baska_kopya(baslik: str) -> List[str]:
    """Readable addresses of the same thesis under another OpenAIRE record (same title, university repository)."""
    try:
        kayitlar, _ = _openaire_ara(baslik)
    except (HttpError, ValueError):
        return []
    return [u for x in kayitlar if _anahtar(x["baslik"]) == _anahtar(baslik) for u in x["_adresler"] if _uygun(u)]


def _neden(exc: Optional[Exception]) -> str:
    if exc is None:
        return "kayıtta açılabilen bir PDF adresi yok"
    if isinstance(exc, HttpError):
        yer = urllib.parse.urlsplit(str(exc.url)).hostname or "kaynak"
        if exc.status == 429:
            return "%s istek sınırında, birkaç dakika sonra yineleyin" % yer
        return "%s cevap vermiyor%s" % (yer, " (HTTP %d)" % exc.status if exc.status else "")
    return str(exc)[:200]


def _tam_metin(k: Dict[str, Any]) -> Tuple[bytes, Optional[Exception]]:
    """PDF bytes of an open work, trying its own index first; updates the licence label of ``k``."""
    hata: Optional[Exception] = None
    adresler = list(k.get("_adresler") or [])
    pdf = str(k.get("_pdf") or "")
    if re.fullmatch(_UUID, pdf):
        try:
            hedef = _trdizin.get_json("/api/getFile/" + pdf, params={"showViewer": "false"})
            if isinstance(hedef, str) and _trdizin.allowed(hedef):
                govde, _, _ = _trdizin.get(hedef)
                if govde.startswith(b"%PDF"):
                    return govde, None
        except (HttpError, ValueError) as exc:
            hata = exc
    elif pdf.startswith("http"):
        adresler.insert(0, pdf)
    if k.get("doi"):
        adresler.append("https://doi.org/" + urllib.parse.quote(str(k["doi"]), safe="/.()-_;:"))
    if not any(_uygun(a) for a in adresler) and k["id"].startswith("openaire:"):
        adresler = _baska_kopya(k["baslik"])
    for adres in [a for a in adresler if _uygun(a)][:3]:
        try:
            govde, _, lis = _sayfadan(re.sub(r"^http://", "https://", adres))
        except (HttpError, ValueError) as exc:
            hata = exc
            continue
        if lis:
            k["lisans"] = _lisans(lis, "eserin arşiv sayfası")
        if govde:
            return govde, None
    return b"", hata


def _kayit(kimlik: str) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    m = re.fullmatch(r"trdizin:(\d{1,10})", kimlik)
    tur = "makale" if m else "tez"
    try:
        if m:
            veri = _trdizin.get_json("/api/publicationById/" + m.group(1))
            hits = ((veri or {}).get("hits") or {}).get("hits")
            if not isinstance(hits, list):
                raise ValueError("hits")
            k = _trdizin_kaydi(hits[0].get("_source") or {}) if hits else None
        elif re.fullmatch(r"openaire:[A-Za-z0-9_.\-]+::[A-Za-z0-9]+", kimlik):
            veri = _openaire.get_json(OPENAIRE_ARA + "/" + kimlik.split(":", 1)[1])
            if not isinstance(veri, dict):
                raise ValueError("record")
            k = _openaire_kaydi(veri)
        else:
            return None, gecersiz("id, doktrin_ara sonucundaki trdizin:… ya da openaire:… kimliği olmalı.")
    except HttpError as exc:
        if exc.status == 404:
            return None, {"error": "Bu kimlikle kayıt yok: %s" % kimlik, "error_code": "NOT_FOUND", "retry": False}
        return None, _hata(tur, exc)
    except (ValueError, AttributeError, TypeError) as exc:
        return None, _hata(tur, ValueError(str(exc)))
    if k is None:
        return None, {"error": "Bu kimlikle kayıt yok: %s" % kimlik, "error_code": "NOT_FOUND", "retry": False}
    return k, None


def _bellekten(kimlik: str) -> Optional[Tuple[float, List[str], int, Dict[str, str]]]:
    with _metin_kilit:
        simdi = time.monotonic()
        for x in [x for x, v in _metinler.items() if simdi - v[0] > METIN_SURE_S]:
            del _metinler[x]
        return _metinler.get(kimlik)


def _bellege(kimlik: str, sayfalar: List[str], toplam: int, lisans: Dict[str, str]) -> None:
    with _metin_kilit:
        _metinler.pop(kimlik, None)
        while len(_metinler) >= METIN_ADET:
            del _metinler[min(_metinler, key=lambda x: _metinler[x][0])]
        _metinler[kimlik] = (time.monotonic(), sayfalar, toplam, lisans)


def getir(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik, find = str(args.get("id") or "").strip(), " ".join(str(args.get("find") or "").split())[:200]
    ilk = sayi(args.get("sayfa"), 0, en_cok=100000) if args.get("sayfa") is not None else 0
    if not ilk and not kokler(find):
        return gecersiz("find: eserde aranacak en az bir kelime yazın ya da sayfa verin.")
    adet = sayi(args.get("pasaj"), 3, en_cok=EN_COK_PASAJ)
    k, hata = _kayit(kimlik)
    if hata:
        return hata

    kodlar: List[str] = ["nitelik"]
    ek: Dict[str, Any] = {"tam_metin": False}
    if k["erisim"] in ("kapalı", "ambargolu"):
        kodlar.insert(0, "kapali")
    else:
        eldeki, govde, exc = _bellekten(kimlik), b"", None
        if eldeki:
            _, sayfalar, toplam, k["lisans"] = eldeki
        else:
            govde, exc = _tam_metin(k)
            if k["lisans"]["etiket"] == "belirsiz" and k.get("_issn"):
                ad = _doaj_lisansi(k["_issn"])
                if ad:
                    k["lisans"] = _lisans(ad, "derginin DOAJ kaydı (dergi düzeyi)")
        if not eldeki and (not govde or not HAS_PYPDF):
            ek.update({"error_code": "UPSTREAM_RATE_LIMIT" if getattr(exc, "status", 0) == 429 else "FULL_TEXT_UNAVAILABLE",
                       "unavailable": True, "error": "Tam metin açılamadı: %s." % _neden(exc)})
            kodlar.insert(0, "veri")
        else:
            if not eldeki:
                with _pdf_kilit:
                    sayfalar, toplam = pdf_pages(govde, PDF_SURE_S)
                sayfalar = _onar(sayfalar)
            if sum(len(s) for s in sayfalar) < max(400, 60 * len(sayfalar)):
                ek.update({"error_code": "SCANNED_PDF", "unavailable": True, "error": "PDF'te metin katmanı yok."})
                kodlar.insert(0, "taranmis")
            else:
                if not eldeki:
                    _bellege(kimlik, sayfalar, toplam, k["lisans"])
                nd = k["lisans"]["etiket"].endswith("ND")
                ek.update({"tam_metin": True, "toplam_sayfa": toplam, "okunan_sayfa": len(sayfalar)})
                kodlar.append("alinti")
                if len(sayfalar) < toplam:
                    kodlar.insert(0, "kismi")
                if ilk and not nd:
                    ek["sayfalar"], sonraki = ardisik(sayfalar, ilk, sayi(args.get("sayfa_adedi"), SAYFA_ADEDI,
                                                                         en_cok=EN_COK_SAYFA))
                    if sonraki:
                        ek["sonraki_sayfa"] = sonraki
                    if not ek["sayfalar"]:
                        kodlar.insert(0, "sayfa_yok")
                else:
                    ek["pasajlar"] = pasajlar(sayfalar, find, adet) if kokler(find) else []
                    if ek["pasajlar"] and not nd:
                        kodlar.append("devami")
                    elif not ek["pasajlar"] and kokler(find):
                        kodlar.insert(0, "pasaj_yok")
                    if ilk:
                        kodlar.insert(0, "nd")
    out = {x: y for x, y in k.items() if not x.startswith("_") and y not in ("", [])}
    if ek.get("sayfalar"):
        out.pop("ozet", None)                           # already given with the passages
    if len(out.get("ozet", "")) > 1500:
        out["ozet"] = out["ozet"][:1500].rsplit(" ", 1)[0] + "…"
    out.update(ek)
    return uc_dil.ekle(out, METIN, kodlar, k["source_url"])


__all__ = ["ara", "getir", "ARA_SCHEMA", "GETIR_SCHEMA", "METIN", "ACIK_ALANLAR", "kokler", "lisans_adi", "pasajlar",
           "ardisik"]
