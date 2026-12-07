"""KGK (Kamu Gözetimi, Muhasebe ve Denetim Standartları Kurumu): Kurul kararları, canlı.

What the Authority publishes on www.kgk.gov.tr (read 07.12.2026; robots.txt is not served, the address answers
with the site's own 404 page):

* ``/DynamicContentDetail/5115/Kurul-Kararları`` lists four groups: Standartlar, Eğitim ve Yetkilendirme,
  Gözetim, Diğer;
* each group page lists cards (``<a class='dynamic-content-link' data-href=...>``) that lead to a PDF on the
  Authority's site, to a Resmî Gazete PDF (``www.resmigazete.gov.tr/eskiler/YYYY/MM/YYYYMMDD-N.pdf``) or to a
  further page of the same kind (ilke kararları, ücret kararları, a single decision written on the page).

The tree (the entry page, the group pages and one level of further pages, about 15 pages) is read once and
kept for twelve hours; every request goes through the same per host limiter as the other institutions. One
search reads the tree for at most ``SURE_BUTCESI_S`` seconds (T087 G1: the site once accepted the connection and
sent nothing, and the caller's own timeout ran out before the K2 line): a page's timeout fits the time left, a
retry is sent only when two attempts fit, and the next search goes on from the first page not yet read, so a
page is never requested twice in one twelve hour round. Until the tree is whole the answer says so (K4 and the
UYARI line) and never reports "no decision" from a partial list. A search
filters the card titles; the full text comes from ``get``: a KGK PDF is read here, a Resmî Gazete decision is
pointed at ``resmi_gazete_getir`` (the official text is read there, not copied twice), a further page gives
its own cards and text. No local index: the list is small and its titles carry the subject (T070 report).
"""

from __future__ import annotations

import html as _html
import re
import threading
import time
import urllib.parse
from typing import Any, Dict, List, Optional

from net import decode
from textx import html_to_text, paginate
from sources import Source, uc_dil
from sources.kurum_ortak import HttpError, gecersiz, istemci, kunye, liste_suz, ozet, pdf_oku, sayi, tr_tarih

BASE = "https://www.kgk.gov.tr"
KURUM = "Kamu Gözetimi, Muhasebe ve Denetim Standartları Kurumu"
GIRIS = "/DynamicContentDetail/5115/Kurul-Kararlar%C4%B1"
# kgk.gov.tr and www.kgk.gov.tr share sinir.py's kgk.gov.tr row (2 s apart, one request, daily cap).
_http = istemci(BASE, ("kgk.gov.tr",), timeout=90.0)
ON_IKI_SAAT = 12 * 3600.0
EN_COK_ALT_SAYFA = 15
# T087 G1: time budget of one call. The client cuts a call at about 100 s (bedesten_mevzuat, mevzuat_guncellik);
# a page's timeout is cut to the time left, so even a full 30 s wait in the per host limiter's queue (sinir.py,
# behind another KGK request) ends the call before about 90 s.
SURE_BUTCESI_S = 60.0
ISTEK_EN_COK_S = 30.0   # timeout of one page inside the budget (the pages are small server rendered HTML)
PAY_S = 5.0             # kept back for the answer itself
ASGARI_ISTEK_S = 10.0   # no page is asked for with less time than this left: a request cut short is a lost request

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
    "K4": {"tr": "KGK'nin Kurul Kararları sayfalarının bir kısmı okunamadı (süre sınırı ya da sitenin hatası); liste "
                 "eksiktir, burada bulunmayan karar yok sayılamaz. Birkaç dakika sonra yineleyiniz (okunan sayfalar "
                 "yeniden istenmez). Teyit: {0}",
           "az": "KGK-nin Şura Qərarları səhifələrinin bir hissəsi oxunmadı (vaxt həddi və ya saytın xətası); siyahı "
                 "natamamdır, burada tapılmayan qərarın olmadığı qəbul edilə bilməz. Bir neçə dəqiqədən sonra "
                 "təkrarlayın (oxunmuş səhifələr yenidən istənilmir). Təsdiq: {0}",
           "en": "Part of KGK's Board Decisions pages could not be read (time limit or an error on the site); the "
                 "list is incomplete and a decision not found here may still exist. Try again in a few minutes "
                 "(pages already read are not requested again). Verify at: {0}"},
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
class _SureDoldu(Exception):
    """The call's time budget ran out before a page could be asked for (G1)."""


def _kova_bekleme() -> float:
    """Expected wait for the client's next token (read only; 0 when unknown)."""
    b = getattr(_http, "bucket", None)
    try:
        now = time.monotonic()
        nb = float(getattr(b, "_not_before", 0.0) or 0.0)
        if now < nb:
            return nb - now
        tokens = min(b.capacity, b._tokens + (now - b._last) * b.refill_per_s)
        return 0.0 if tokens >= 1.0 else (1.0 - tokens) / b.refill_per_s
    except Exception:  # noqa: BLE001 - no bucket (tests) or its fields changed: no estimate
        return 0.0


def _oku(yol: str, bitis: float) -> str:
    """One KGK page before ``bitis`` (time.monotonic): the timeout fits the time left, a retry only if two fit."""
    kalan = bitis - time.monotonic() - _kova_bekleme() - PAY_S
    zaman_asimi = min(ISTEK_EN_COK_S, kalan)
    if zaman_asimi < ASGARI_ISTEK_S:
        raise _SureDoldu("süre sınırı doldu (zaman aşımı), %s istenmedi" % yol)
    tekrar = 1 if kalan >= 2 * zaman_asimi + 1.5 else 0      # net.Http waits 1.5 s before its one retry
    _, rh, govde, _ = _http.request("GET", yol, timeout=zaman_asimi, retries=tekrar)
    return decode(govde, rh)


def _bos_agac() -> Dict[str, Any]:
    return {"grup_kartlari": None, "gruplar": [], "grup_sira": 0, "alt": [], "alt_sira": 0, "okunamayan_alt": [],
            "deneme": {}, "kayitlar": [], "sayfalar": {}, "atlanan_alt_sayfa": 0, "son_hata": ""}


def _ilerlet(a: Dict[str, Any], bitis: float) -> None:
    """Reads the pages of ``a`` not read yet, in the order of the whole tree: the entry page, every group page,
    then at most EN_COK_ALT_SAYFA further pages. Stops at the budget (_SureDoldu) or at a page that cannot be
    read (HttpError); what was read stays and the next call goes on from there."""
    if a["grup_kartlari"] is None:
        giris = sayfa_coz(_oku(GIRIS, bitis))
        gruplar = [k for k in giris["kartlar"] if k["bicim"] == "sayfa"]
        if not gruplar:
            raise ValueError("Kurul Kararları sayfasında grup yok")
        a["grup_kartlari"], a["gruplar"] = gruplar, [g["baslik"] for g in gruplar]
    while a["grup_sira"] < len(a["grup_kartlari"]):
        g = a["grup_kartlari"][a["grup_sira"]]
        s = sayfa_coz(_oku(g["url"], bitis))
        a["sayfalar"][g["url"]] = s
        sirada = {k["url"] for k, _ in a["alt"]}
        for kart in s["kartlar"]:
            a["kayitlar"].append(kayit(kart, g["baslik"]))
            # A further page linked from two groups (or a group linked from a group) is asked for once.
            if kart["bicim"] == "sayfa" and kart["url"] not in sirada and kart["url"] not in a["sayfalar"]:
                a["alt"].append((kart, g["baslik"]))
                sirada.add(kart["url"])
        a["grup_sira"] += 1
        a["atlanan_alt_sayfa"] = max(len(a["alt"]) - EN_COK_ALT_SAYFA, 0)
    while a["alt_sira"] < min(len(a["alt"]), EN_COK_ALT_SAYFA):
        kart, grup = a["alt"][a["alt_sira"]]
        try:
            s = sayfa_coz(_oku(kart["url"], bitis))
        except HttpError:
            # At most two attempts in a twelve hour round, as net.Http's one retry gave before T087: the first
            # failure ends this call (the next call asks once more), the second passes the page over, counted.
            a["deneme"][kart["url"]] = a["deneme"].get(kart["url"], 0) + 1
            if a["deneme"][kart["url"]] < 2:
                raise
            a["okunamayan_alt"].append(kart["url"])
            a["alt_sira"] += 1
            continue
        a["sayfalar"][kart["url"]] = s
        gorulen = {x["id"] for x in a["kayitlar"]}
        for k in s["kartlar"]:
            if k["url"] not in gorulen:
                a["kayitlar"].append(kayit(k, grup, ust=kart["baslik"]))
        a["alt_sira"] += 1


def okunmayan(a: Dict[str, Any]) -> int:
    """Pages of the tree not read (yet): groups left, further pages left within the cap, further pages that failed.
    While groups are left their further pages are not known, so this is then a lower bound."""
    if a["grup_kartlari"] is None:
        return 1
    return ((len(a["grup_kartlari"]) - a["grup_sira"]) + (min(len(a["alt"]), EN_COK_ALT_SAYFA) - a["alt_sira"])
            + len(a["okunamayan_alt"]))


class _AgacOnbellegi:
    """The tree for twelve hours, read within each call's time budget and completed by the next call (G1)."""

    def __init__(self, sure: float) -> None:
        self._sure = sure
        self._kilit = threading.Lock()
        self._agac: Optional[Dict[str, Any]] = None
        self._zaman = 0.0

    def _taze(self) -> bool:
        return self._agac is not None and time.monotonic() - self._zaman <= self._sure

    def al(self, bitis: float) -> Dict[str, Any]:
        """The tree, advanced until whole or until ``bitis``. Raises while not even the entry page is read."""
        # A second call waits for the first only within its own budget; it never reads the same pages again.
        if not self._kilit.acquire(timeout=max(0.0, bitis - time.monotonic() - PAY_S)):
            raise _SureDoldu("Kurul Kararları listesini başka bir arama okuyor")
        try:
            if not self._taze():
                self._agac, self._zaman = _bos_agac(), time.monotonic()
            a = self._agac
            try:
                _ilerlet(a, bitis)
                a["son_hata"] = ""
            except (_SureDoldu, HttpError) as exc:
                if a["grup_kartlari"] is None:
                    raise
                a["son_hata"] = str(exc)[:300]
            return a
        finally:
            self._kilit.release()

    def varsa(self) -> Optional[Dict[str, Any]]:
        """The tree if held and fresh, whole or not; never sends a request and never waits for a running read."""
        a = self._agac
        return a if a is not None and self._taze() else None

    def temizle(self) -> None:
        with self._kilit:
            self._agac = None


_ONBELLEK = _AgacOnbellegi(ON_IKI_SAAT)


def _hata(exc: Exception, url: str) -> Dict[str, Any]:
    if isinstance(exc, _SureDoldu):
        out = {"error": "KGK sayfası süre sınırı içinde okunamadı (zaman aşımı): %s" % exc,
               "error_code": "BUDGET_EXHAUSTED", "unavailable": True, "retry": True, "retry_after_s": 30,
               "source_url": url}
        return uc_dil.ekle(out, UYARILAR, ["K2"], url)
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
        agac = _ONBELLEK.al(time.monotonic() + SURE_BUTCESI_S)
    except (HttpError, ValueError, _SureDoldu) as exc:
        return _hata(exc, giris)
    q = str(args.get("query") or "").strip()
    bulunan = liste_suz(agac["kayitlar"], q, ("baslik", "grup", "ust_sayfa"))
    yil = str(args.get("year") or "").strip()
    if yil:
        bulunan = [k for k in bulunan if k["tarih"].endswith(yil) or k.get("resmi_gazete_tarihi", "").endswith(yil)]
    eksik = okunmayan(agac)
    if eksik and not bulunan:
        # A partial list never answers "no decision": nothing found in the pages read so far is an error.
        out = _hata(_SureDoldu(agac["son_hata"] or "liste eksik"), giris)
        out.update({"error": "KGK Kurul Kararları listesi eksik okundu (%d sayfa okunmadı); okunan sayfalarda "
                             "eşleşme yok, bu 'karar yok' demek değildir. %s" % (eksik, agac["son_hata"]),
                    "okunmayan_sayfa": eksik, "query": q})
        return uc_dil.ekle(out, UYARILAR, ["K4"], giris)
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
    if eksik:
        out.update({"eksik": True, "okunmayan_sayfa": eksik, "retry": True, "retry_after_s": 30})
        return uc_dil.ekle(out, UYARILAR, ["K1", "K2", "K4"], giris)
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
            s = sayfa_coz(_oku(url, time.monotonic() + SURE_BUTCESI_S))
    except (HttpError, _SureDoldu) as exc:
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
