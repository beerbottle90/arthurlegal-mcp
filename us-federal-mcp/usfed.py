"""United States federal law from official sources: the Federal Register and the eCFR (Office of the Federal
Register), and the Government Publishing Office's govinfo (Federal Register text, the annual CFR edition, the
United States Code).

A legal question is answered in two steps: a search returns the most relevant documents or sections, then a get
reads the full text of the best two or three. What is read:

* Federal Register: ``www.federalregister.gov/api/v1/documents.json`` (search) and ``/api/v1/documents/<n>.json``
  (the document's fields); the text is the govinfo HTML edition of the same document,
  ``www.govinfo.gov/content/pkg/FR-<date>/html/<n>.htm``.
* CFR: ``www.ecfr.gov/api/search/v1/results`` (search, one row per section, the current version first) and
  ``/api/versioner/v1/full/<date>/title-<n>.xml`` (the section text on a date; the server asks for a compressed
  answer); the date of today's text is the title's ``up_to_date_as_of`` in ``/api/versioner/v1/titles.json``.
  When the eCFR does not answer, the annual edition on govinfo (``www.govinfo.gov/link/cfr/...``) with its date.
* United States Code: ``api.govinfo.gov/search`` (``collection:USCODE``, needs an api.data.gov key in the
  ``GOVINFO_API_KEY`` environment variable; without it the search answers a warning and the section is fetched by
  citation) and ``www.govinfo.gov/link/uscode/<title>/<section>`` (the section text, with its edition year).

Every request goes through the shared source limit (``arthur-tr-hukuk-mcp/sinir.py``): at least 2 s between
requests, one at a time, a daily cap, Retry-After on 429 and 503, a 5 minute pause after 3 failures in a row. The
client sends its own fixed User-Agent and nothing else; it follows a redirect only to a host in ``SINIRLAR``; on 403,
429 or a challenge page it stops for that host and answers the warning line, without a second attempt.
"""

from __future__ import annotations

import html
import importlib.util
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from collections import OrderedDict
from html.parser import HTMLParser
from typing import Any, Callable, Dict, List, Optional, Tuple

__version__ = "0.2.0"

HERE = os.path.dirname(os.path.abspath(__file__))
FR_HOST = "www.federalregister.gov"
ECFR_HOST = "www.ecfr.gov"
GOVINFO_HOST = "www.govinfo.gov"
GOVINFO_API_HOST = "api.govinfo.gov"
FR_API = "https://%s/api/v1" % FR_HOST
ECFR_API = "https://%s/api" % ECFR_HOST
GOVINFO = "https://%s" % GOVINFO_HOST
GOVINFO_SEARCH = "https://%s/search" % GOVINFO_API_HOST
GOVINFO_KEY_ENV = "GOVINFO_API_KEY"
UA = "Arthur/1.0 (arthurlegal-mcp us-federal; +https://github.com/beerbottle90/arthurlegal-mcp)"
MAX_BYTES = 3_000_000           # what the server sends (compressed or not)
MAX_TEXT_BYTES = 12_000_000     # after decompression
TIMEOUT_S = 30.0
MAX_HOPS = 3
ENGEL_S = 3600.0                # 403 or a challenge page: no request to that host for an hour
ENGEL_429_S = 600.0             # 429 without a longer Retry-After
VARSAYILAN_KARAKTER = 20_000
EN_COK_KARAKTER = 100_000
ONBELLEK_S = 3600.0
ONBELLEK_ADET = 32

SINIRLAR: Dict[str, Dict[str, Any]] = {
    FR_HOST: {"aralik_s": 2.0, "gunluk": 500,
              "gerekce": "Federal Register API: one request per tool call, low volume; no published limit"},
    ECFR_HOST: {"aralik_s": 2.0, "gunluk": 500,
                "gerekce": "eCFR API: one or two requests per tool call, low volume; no published limit"},
    GOVINFO_HOST: {"aralik_s": 2.0, "gunluk": 500,
                   "gerekce": "govinfo content and link service: one text per tool call plus one redirect"},
    GOVINFO_API_HOST: {"aralik_s": 2.0, "gunluk": 500,
                       "gerekce": "govinfo search API (api.data.gov key, 1,000 requests an hour per key)"},
}

FR_TYPES = {"rule": "RULE", "proposed_rule": "PRORULE", "notice": "NOTICE", "presidential_document": "PRESDOCU"}
FR_FIELDS = ("title", "document_number", "citation", "type", "publication_date", "effective_on", "agencies",
             "abstract", "html_url", "pdf_url", "cfr_references")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DOCNO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{3,30}$")
_SECTION = re.compile(r"^[0-9A-Za-z]{1,10}(\.[0-9A-Za-z-]{1,20})?$")
_CFR_SECTION = re.compile(r"^([0-9A-Za-z]{1,10})\.([0-9A-Za-z-]{1,20})$")
_PART = re.compile(r"^[0-9A-Za-z]{1,10}$")
_USC_SECTION = re.compile(r"^[0-9]{1,6}[A-Za-z0-9-]{0,10}$")
_GRANULE = re.compile(r"^USCODE-(\d{4})-title(\d+)(?:-.*)?-sec([0-9A-Za-z-]+)$")
_EDITION = re.compile(r"/USCODE-(\d{4})-title")
_CURRENT_THROUGH = re.compile(rb"currentthrough:(\d{4})(\d{2})(\d{2})")
_TAG = re.compile(r"<[^>]+>")
_TITLE = re.compile(rb"<title[^>]*>(.*?)</title>", re.I | re.S)
_CHALLENGE = re.compile(rb"request access|access denied|just a moment|attention required|captcha|are you a robot|"
                        rb"unblock\.federalregister\.gov", re.I)

UYARI_DILLER = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: %s",
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: %s",
    "en": "WARNING: data could not be retrieved, please verify: %s",
}
ECFR_NOTU = {
    "tr": "eCFR, CFR'nin değişikliklerle güncel derlemesidir. Bölümün metnini us_get_cfr_section getirir; atıftan "
          "önce metnin tarihine ve o tarihten sonraki Federal Register değişikliklerine bakın.",
    "az": "eCFR CFR'in dəyişikliklərlə yenilənmiş toplusudur. Bölmənin mətnini us_get_cfr_section gətirir; istinad "
          "etməzdən əvvəl mətnin tarixinə və o tarixdən sonrakı Federal Register dəyişikliklərinə baxın.",
    "en": "The eCFR is the CFR compiled with its amendments. us_get_cfr_section returns the section text; before "
          "citing, check the date of the text and Federal Register amendments after that date.",
}
CFR_BASKI_UYARISI = {
    "tr": "eCFR o an cevap vermedi; bu metin CFR'nin %s tarihli yıllık baskısıdır ve bu tarihten sonra değişmiş "
          "olabilir. Güncel metni eCFR'de teyit edin: %s",
    "az": "eCFR həmin an cavab vermədi; bu mətn CFR-in %s tarixli illik nəşridir və bu tarixdən sonra dəyişmiş ola "
          "bilər. Cari mətni eCFR-də təsdiq edin: %s",
    "en": "The eCFR did not answer; this text is the annual CFR edition of %s and may have changed since that date. "
          "Verify the current text on the eCFR: %s",
}
USC_BASKI_UYARISI = {
    "tr": "Bu metin United States Code'un %s baskısıdır (%s tarihine kadarki kanunlar işlenmiş); sonradan "
          "değişmiş olabilir. Atıftan önce teyit edin: %s",
    "az": "Bu mətn United States Code-un %s nəşridir (%s tarixinədək qanunlar daxil edilib); sonradan dəyişmiş ola "
          "bilər. İstinad etməzdən əvvəl təsdiq edin: %s",
    "en": "This text is the %s edition of the United States Code (laws through %s); it may have changed since. "
          "Verify before citing: %s",
}
USC_ANAHTAR_YOK = {
    "tr": "United States Code araması bu kurulumda kapalı (govinfo arama anahtarı yok). Bölümü biliyorsanız "
          "us_get_uscode_section ile başlık ve bölüm numarasıyla getirin.",
    "az": "United States Code axtarışı bu quraşdırmada bağlıdır (govinfo axtarış açarı yoxdur). Bölməni bilirsinizsə "
          "us_get_uscode_section ilə başlıq və bölmə nömrəsi ilə gətirin.",
    "en": "United States Code search is off in this installation (no govinfo search key). If you know the section, "
          "fetch it with us_get_uscode_section by title and section number.",
}
FR_METIN_NOTU = {
    "tr": "Metin: belgenin govinfo HTML baskısı, Federal Register'da yayımlandığı haliyle (%s). Kural taslağı "
          "bağlayıcı değildir; sonraki bir kural bu belgeyi değiştirmiş ya da kaldırmış olabilir.",
    "az": "Mətn: sənədin govinfo HTML nəşri, Federal Register-də dərc olunduğu kimi (%s). Qayda layihəsi məcburi "
          "deyil; sonrakı qayda bu sənədi dəyişmiş və ya ləğv etmiş ola bilər.",
    "en": "Text: the govinfo HTML edition of the document as published in the Federal Register (%s). A proposed "
          "rule does not bind; a later rule may have amended or removed this document.",
}
ICTIHAT_NOTU = {
    "tr": "Bir mahkeme bu kuralı iptal etmiş ya da durdurmuş, bu hükmü geçersiz saymış olabilir; böyle bir kararda "
          "metin değişmeden kalır. Bu kaynak içtihadı denetlemez: cevapta içtihadın bu araçla denetlenmediğini yazın.",
    "az": "Məhkəmə bu qaydanı ləğv etmiş və ya dayandırmış, bu müddəanı etibarsız saymış ola bilər; belə qərarda "
          "mətn dəyişməz qalır. Bu mənbə məhkəmə təcrübəsini yoxlamır: cavabda məhkəmə təcrübəsinin bu alətlə "
          "yoxlanmadığını yazın.",
    "en": "A court may have vacated or stayed this rule, or held this provision invalid, while the text stays "
          "unchanged. This source does not check case law: say in the answer that case law was not checked by "
          "this tool.",
}
FR_METIN_YOK = {
    "tr": "Bu belgenin govinfo metni okunamadı; metni resmî belge sayfasından ya da PDF'ten teyit edin.",
    "az": "Bu sənədin govinfo mətni oxunmadı; mətni rəsmi sənəd səhifəsindən və ya PDF-dən təsdiq edin.",
    "en": "The govinfo text of this document could not be read; verify the text on the official page or the PDF.",
}


class UsHatasi(Exception):
    def __init__(self, mesaj: str, kod: str = "UPSTREAM_UNAVAILABLE", status: int = 0, host: str = ""):
        super().__init__(mesaj)
        self.kod, self.status, self.host = kod, status, host


def not_(sablon: Dict[str, str], kod: str, *degerler: Any) -> Dict[str, str]:
    """A note for the user in three languages with its code (the ``notes`` shape of the other backends)."""
    out = {d: (sablon[d] % degerler if degerler else sablon[d]) for d in ("tr", "az", "en")}
    out["kod"] = kod
    return out


def uyari(host: str) -> Dict[str, Any]:
    url = "https://%s/" % host
    return {"uyari": UYARI_DILLER["tr"] % url, "uyari_diller": {k: v % url for k, v in UYARI_DILLER.items()},
            "source_url": url}


# --------------------------------------------------------------------------- #
# Source limit: the shared class from arthur-tr-hukuk-mcp/sinir.py, our own host values
# --------------------------------------------------------------------------- #
def _sinir_modulu():
    mod = sys.modules.get("sinir")
    if mod is not None and hasattr(mod, "KaynakSiniri"):
        return mod
    yol = os.path.join(os.path.dirname(HERE), "arthur-tr-hukuk-mcp", "sinir.py")
    spec = importlib.util.spec_from_file_location("sinir", yol)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sinir"] = mod
    spec.loader.exec_module(mod)
    return mod


sinir = _sinir_modulu()
_KAYIT: Dict[str, Any] = {}
_ENGEL: Dict[str, Tuple[float, str, str]] = {}  # host -> (until, reason, code): 403, 429 or a challenge page
_KILIT = threading.Lock()


def sinir_al(host: str, **kw: Any):
    with _KILIT:
        s = _KAYIT.get(host)
        if s is None:
            v = SINIRLAR[host]
            m = sinir.makine_sayisi()
            s = _KAYIT[host] = sinir.KaynakSiniri(host, aralik_s=v["aralik_s"] * m,
                                                  gunluk=max(1, int(v["gunluk"]) // m), **kw)
        return s


def sinir_sifirla() -> None:
    with _KILIT:
        _KAYIT.clear()
        _ENGEL.clear()


def _engelle(host: str, sure_s: float, neden: str, kod: str = "UPSTREAM_BLOCKED") -> None:
    with _KILIT:
        _ENGEL[host] = (time.monotonic() + sure_s, neden, kod)


def _engel(host: str) -> Optional[Tuple[str, str]]:
    """(reason, code) while ``host`` is stopped, else None."""
    with _KILIT:
        e = _ENGEL.get(host)
        if e and e[0] > time.monotonic():
            return e[1], e[2]
        _ENGEL.pop(host, None)
        return None


def _text(value: Any) -> str:
    return " ".join(html.unescape(_TAG.sub("", str(value or ""))).split())


def _ac(raw: bytes) -> bytes:
    """Decompress a gzip answer with a ceiling on the result."""
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = d.decompress(raw, MAX_TEXT_BYTES + 1)
    if len(out) > MAX_TEXT_BYTES or d.unconsumed_tail:
        raise ValueError("decompressed answer larger than %d bytes" % MAX_TEXT_BYTES)
    return out


def _sinama(body: bytes, ctype: str) -> bool:
    """A challenge or access page instead of the asked content (HTML, judged by its title)."""
    if "html" not in (ctype or "").lower() and not body[:200].lstrip().lower().startswith((b"<!doctype html", b"<html")):
        return False
    m = _TITLE.search(body[:4096])
    return bool(m and _CHALLENGE.search(m.group(1)))


# --------------------------------------------------------------------------- #
# Text from XML and HTML
# --------------------------------------------------------------------------- #
_XML_SATIR = {"HEAD", "HD", "P", "FP", "SECTNO", "SUBJECT", "CITA", "AUTH", "SOURCE", "RESERVED", "PSPACE",
              "TTITLE", "TDESC", "EDNOTE", "SIG", "FTNT", "NOTE", "HED"}
_XML_ATLA = {"FDSYS", "GPH", "GID", "PRTPAGE"}


def xml_metin(raw: bytes) -> Tuple[List[str], ET.Element]:
    """Paragraphs of an eCFR or CFR XML answer. Entity declarations are refused; a plain DOCTYPE is dropped."""
    bas = raw[:4096]
    if b"<!ENTITY" in raw or re.search(rb"<!DOCTYPE[^>]*\[", bas):
        raise UsHatasi("XML with entity declarations refused", "UPSTREAM_UNAVAILABLE")
    raw = re.sub(rb"<!DOCTYPE[^>\[]*>", b"", raw, count=1)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise UsHatasi("XML could not be read: %s" % exc, "UPSTREAM_UNAVAILABLE") from None
    paras: List[str] = []

    def yuru(el: ET.Element) -> None:
        tag = el.tag if isinstance(el.tag, str) else ""
        if tag in _XML_ATLA:
            return
        if tag == "ROW":
            hucre = [" ".join("".join(c.itertext()).split()) for c in el]
            satir = " | ".join(h for h in hucre if h)
            if satir:
                paras.append(satir)
            return
        if tag in _XML_SATIR:
            metin = " ".join("".join(el.itertext()).split())
            if metin:
                paras.append(metin)
            return
        if el.text and el.text.strip():
            paras.append(" ".join(el.text.split()))
        for c in el:
            yuru(c)
            if c.tail and c.tail.strip():
                paras.append(" ".join(c.tail.split()))

    yuru(root)
    return paras, root


# Request headers that carry a credential; dropped on a redirect to another host.
GIZLI_BASLIKLAR = {"x-api-key", "authorization", "cookie", "proxy-authorization"}
# C0 control characters other than tab, newline and carriage return (govinfo pages carry stray NULs).
_KONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class _HtmlMetin(HTMLParser):
    BLOK = {"p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "li", "pre", "table", "hr"}
    ATLA = {"head", "script", "style", "title"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parca: List[str] = []
        self.atla = 0
        self.pre = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.ATLA:
            self.atla += 1
        elif tag == "pre":
            self.pre += 1
            self.parca.append("\n")
        elif tag in self.BLOK:
            self.parca.append("\n")
        elif tag in ("td", "th"):
            self.parca.append(" | ")

    def handle_startendtag(self, tag, attrs):
        if tag in ("br", "hr"):
            self.parca.append("\n")

    def handle_endtag(self, tag):
        if tag in self.ATLA:
            self.atla = max(0, self.atla - 1)
        elif tag == "pre":
            self.pre = max(0, self.pre - 1)
            self.parca.append("\n")
        elif tag in self.BLOK:
            self.parca.append("\n")

    def handle_data(self, data):
        if self.atla:
            return
        data = _KONTROL.sub("", data)
        if self.pre:
            self.parca.append(data)
        else:
            self.parca.append(re.sub(r"\s+", " ", data))


def html_metin(raw: bytes) -> str:
    p = _HtmlMetin()
    p.feed(raw.decode("utf-8", "replace"))
    p.close()
    satirlar = [s.rstrip() for s in "".join(p.parca).split("\n")]
    out: List[str] = []
    for s in satirlar:
        if s.strip():
            out.append(s if p.pre else s.strip())
        elif out and out[-1] != "":
            out.append("")
    return "\n".join(out).strip()


def _int(value: Any, ad: str, varsayilan: int, en_az: int, en_cok: int) -> int:
    if value in (None, ""):
        return varsayilan
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise UsHatasi("%s is a whole number" % ad, "BAD_REQUEST") from None
    return max(en_az, min(n, en_cok))


def sayfala(out: Dict[str, Any], metin: str, offset: Any = 0, max_chars: Any = None) -> Dict[str, Any]:
    """The window of ``metin`` that starts at ``offset``; ``next_offset`` where the next one starts."""
    toplam = len(metin)
    bas = _int(offset, "offset", 0, 0, toplam)
    boy = _int(max_chars, "max_chars", VARSAYILAN_KARAKTER, 1000, EN_COK_KARAKTER)
    pencere = metin[bas:bas + boy]
    son = bas + len(pencere)
    out.update(text=pencere, total_chars=toplam, offset=bas)
    if son < toplam:
        out["next_offset"] = son
        out["truncated"] = "Characters %d to %d of %d. Continue with offset=%d." % (bas, son, toplam, son)
    return out


# --------------------------------------------------------------------------- #
# Client
# --------------------------------------------------------------------------- #
class _Yonlendirmesiz(urllib.request.HTTPRedirectHandler):
    """Redirects come back as HTTPError 3xx: the client follows them itself, host by host, through the limit."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_Yonlendirmesiz())


class UsClient:
    def __init__(self, opener: Optional[Callable[..., Any]] = None):
        self._ac = opener or _OPENER.open
        self._onbellek: "OrderedDict[str, Tuple[float, Tuple[int, bytes, str]]]" = OrderedDict()
        self._titles: Tuple[float, Dict[int, Dict[str, Any]]] = (0.0, {})

    # -- transport ---------------------------------------------------------- #
    def istek(self, url: str, data: Optional[bytes] = None, headers: Optional[Dict[str, str]] = None,
              onbellek: bool = False) -> Tuple[int, bytes, str]:
        """One answer for ``url``: (status, body, final url). 404 and 400 come back as answers; redirects are
        followed only to hosts in ``SINIRLAR``, each hop through the limit."""
        if onbellek and data is None:
            hit = self._onbellek.get(url)
            if hit and hit[0] > time.monotonic():
                self._onbellek.move_to_end(url)
                return hit[1]
        cevap = url
        for _ in range(MAX_HOPS + 1):
            status, body, konum = self._tek(cevap, data, headers)
            if konum is None:
                out = (status, body, cevap)
                if onbellek and data is None and status == 200:
                    self._onbellek[url] = (time.monotonic() + ONBELLEK_S, out)
                    while len(self._onbellek) > ONBELLEK_ADET:
                        self._onbellek.popitem(last=False)
                return out
            hedef = urllib.parse.urljoin(cevap, konum)
            parca = urllib.parse.urlsplit(hedef)
            eski = urllib.parse.urlsplit(cevap).hostname or ""
            if parca.scheme != "https" or (parca.hostname or "") not in SINIRLAR:
                # A redirect off the source (the Federal Register's access page does this) is a challenge.
                _engelle(eski, ENGEL_S, "redirect to %s" % (parca.hostname or "?"))
                raise UsHatasi("%s redirected to another host (%s); stopped" % (eski, parca.hostname or "?"),
                               "UPSTREAM_BLOCKED", host=eski)
            if (parca.hostname or "").lower() != eski.lower():
                # Credentials belong to the host they were issued for: a hop to another host never carries them.
                headers = {k: v for k, v in (headers or {}).items() if k.lower() not in GIZLI_BASLIKLAR}
            cevap, data = hedef, None
        raise UsHatasi("too many redirects", host=urllib.parse.urlsplit(url).hostname or "")

    def _tek(self, url: str, data: Optional[bytes], headers: Optional[Dict[str, str]]
             ) -> Tuple[int, bytes, Optional[str]]:
        host = urllib.parse.urlsplit(url).hostname or ""
        if host not in SINIRLAR or not url.startswith("https://"):
            raise UsHatasi("host outside this backend refused", host=host)
        engel = _engel(host)
        if engel:
            raise UsHatasi("%s stopped earlier (%s); no new request" % (host, engel[0]), engel[1], host=host)
        gate = sinir_al(host)
        try:
            gate.gir()
        except sinir.SinirDoldu as exc:
            raise UsHatasi(sinir.mesaj(host, exc.neden, exc.bekle_s), "UPSTREAM_RATE_LIMIT", host=host) from None
        status, retry_after = 0, None
        try:
            h = {"User-Agent": UA, "Accept-Encoding": "gzip"}
            h.update(headers or {})
            req = urllib.request.Request(url, data=data, headers=h, method="POST" if data is not None else "GET")
            try:
                with self._ac(req, timeout=TIMEOUT_S) as resp:
                    status = getattr(resp, "status", 200) or 200
                    hdrs = getattr(resp, "headers", None)
                    raw = resp.read(MAX_BYTES + 1)
            except urllib.error.HTTPError as exc:
                status = exc.code
                hdrs = exc.headers
                retry_after = hdrs.get("Retry-After") if hdrs else None
                if 300 <= exc.code < 400 and hdrs and hdrs.get("Location"):
                    return exc.code, b"", hdrs.get("Location")
                try:
                    raw = exc.read(65536) or b""
                except Exception:
                    raw = b""
                if raw[:2] == b"\x1f\x8b":
                    raw = _ac(raw)
                if exc.code in (400, 404):
                    return exc.code, raw, None
                if exc.code == 403 and host == GOVINFO_API_HOST and b"API_KEY" in raw:
                    raise UsHatasi("the govinfo search key was refused", "NO_KEY", status=403, host=host) from None
                if exc.code == 403:
                    _engelle(host, ENGEL_S, "HTTP 403")
                    raise UsHatasi("%s answered HTTP 403; stopped" % host, "UPSTREAM_BLOCKED", 403, host) from None
                if exc.code == 429:
                    ra = sinir._retry_after_s(retry_after) if retry_after else 0.0
                    _engelle(host, max(ENGEL_429_S, ra or 0.0), "HTTP 429", "UPSTREAM_RATE_LIMIT")
                    raise UsHatasi("%s answered HTTP 429; stopped" % host, "UPSTREAM_RATE_LIMIT", 429, host) from None
                raise UsHatasi("%s answered HTTP %d" % (host, exc.code), status=exc.code, host=host) from None
            if len(raw) > MAX_BYTES:
                raise UsHatasi("answer larger than %d bytes refused" % MAX_BYTES, host=host)
            if raw[:2] == b"\x1f\x8b":
                raw = _ac(raw)
            ctype = (hdrs.get("Content-Type") if hdrs else "") or ""
            if _sinama(raw, ctype):
                _engelle(host, ENGEL_S, "challenge page")
                raise UsHatasi("%s answered a challenge page; stopped" % host, "UPSTREAM_BLOCKED", status, host)
            return status, raw, None
        except (urllib.error.URLError, OSError, ValueError, zlib.error) as exc:
            if isinstance(exc, UsHatasi):
                raise
            status = 0
            raise UsHatasi("%s unreachable: %s" % (host, type(exc).__name__), host=host) from None
        finally:
            # 404 and 400 are answers, not failures of the source: they do not count towards the 3 in a row.
            gate.cik(200 if status in (400, 404) or 300 <= status < 400 else status, retry_after)

    def get_json(self, url: str) -> Tuple[int, Any]:
        status, raw, _ = self.istek(url, headers={"Accept": "application/json"})
        if status in (400, 404):
            return 404, None
        try:
            return status, json.loads(raw.decode("utf-8"))
        except ValueError:
            raise UsHatasi("%s answered something other than JSON" % urllib.parse.urlsplit(url).hostname,
                           host=urllib.parse.urlsplit(url).hostname or "") from None

    # -- Federal Register -------------------------------------------------- #
    def search_federal_register(self, query: str, document_type: str = "", date_from: str = "",
                                date_to: str = "", limit: int = 10) -> Dict[str, Any]:
        q = " ".join((query or "").split())[:200]
        if not q:
            raise UsHatasi("query is empty", "BAD_REQUEST")
        limit = _int(limit, "limit", 10, 1, 20)
        params: List[Tuple[str, str]] = [("per_page", str(limit)), ("order", "relevance"), ("conditions[term]", q)]
        if document_type:
            if document_type not in FR_TYPES:
                raise UsHatasi("document_type must be one of %s" % ", ".join(FR_TYPES), "BAD_REQUEST")
            params.append(("conditions[type][]", FR_TYPES[document_type]))
        for key, value in (("gte", date_from), ("lte", date_to)):
            if value:
                if not _DATE.match(value):
                    raise UsHatasi("dates are YYYY-MM-DD", "BAD_REQUEST")
                params.append(("conditions[publication_date][%s]" % key, value))
        params += [("fields[]", f) for f in FR_FIELDS]
        _, data = self.get_json("%s/documents.json?%s" % (FR_API, urllib.parse.urlencode(params)))
        data = data or {}
        items = [fr_item(d) for d in data.get("results") or []]
        out = {"query": q, "total": data.get("count", 0), "returned": len(items), "results": items,
               "next_step": "Read the full text of the two or three most relevant documents with "
                            "us_get_federal_register_document(document_number).",
               "source": "Federal Register API (%s)" % FR_API}
        if not items:
            out["note"] = "No Federal Register document matched. Try other words or drop the filters."
        return out

    def get_federal_register_document(self, document_number: str, offset: Any = 0,
                                      max_chars: Any = None) -> Dict[str, Any]:
        dn = (document_number or "").strip()
        if not _DOCNO.match(dn):
            raise UsHatasi("document_number looks like 2026-23762", "BAD_REQUEST")
        _int(offset, "offset", 0, 0, 10 ** 9)
        _int(max_chars, "max_chars", VARSAYILAN_KARAKTER, 1000, EN_COK_KARAKTER)
        status, raw, _ = self.istek("%s/documents/%s.json" % (FR_API, urllib.parse.quote(dn)),
                                    headers={"Accept": "application/json"}, onbellek=True)
        d = None
        if status not in (400, 404):
            try:
                d = json.loads(raw.decode("utf-8"))
            except ValueError:
                raise UsHatasi("%s answered something other than JSON" % FR_HOST, host=FR_HOST) from None
        if not d:
            return {"found": False, "document_number": dn,
                    "note": "The Federal Register has no document with this number.",
                    "source": "Federal Register API (%s)" % FR_API}
        out = fr_item(d, full=True)
        out["found"] = True
        out["source"] = "Federal Register API (%s); text: govinfo (%s)" % (FR_API, GOVINFO)
        pub = str(d.get("publication_date") or "")
        if not _DATE.match(pub):
            out.update(text=None, metin_notu=dict(FR_METIN_YOK))
            out.update(uyari(GOVINFO_HOST))
            return out
        url = "%s/content/pkg/FR-%s/html/%s.htm" % (GOVINFO, pub, urllib.parse.quote(dn))
        out["text_source"] = url
        try:
            st, body, _ = self.istek(url, headers={"Accept": "text/html"}, onbellek=True)
        except UsHatasi as exc:
            out.update(text=None, metin_notu=dict(FR_METIN_YOK), text_error=str(exc), error_code=exc.kod)
            out.update(uyari(exc.host or GOVINFO_HOST))
            return out
        if st != 200:
            out.update(text=None, metin_notu=dict(FR_METIN_YOK), text_error="govinfo answered HTTP %d" % st)
            out.update(uyari(GOVINFO_HOST))
            return out
        out["text_date"] = pub
        out["notes"] = [not_(FR_METIN_NOTU, "METIN", pub), not_(ICTIHAT_NOTU, "ICTIHAT")]
        return sayfala(out, html_metin(body), offset, max_chars)

    # -- eCFR -------------------------------------------------------------- #
    def search_cfr(self, query: str, title: Any = None, limit: int = 10) -> Dict[str, Any]:
        q = " ".join((query or "").split())[:200]
        if not q:
            raise UsHatasi("query is empty", "BAD_REQUEST")
        limit = _int(limit, "limit", 10, 1, 20)
        # The eCFR returns one row per version of a section: ask for more rows, keep one per section.
        params = [("query", q), ("per_page", str(min(max(limit * 5, 25), 100))), ("page", "1")]
        if title not in (None, ""):
            t = _title(title)
            params.append(("hierarchy[title]", str(t)))
        _, data = self.get_json("%s/search/v1/results?%s" % (ECFR_API, urllib.parse.urlencode(params)))
        data = data or {}
        rows = [cfr_item(r) for r in data.get("results") or []]
        items = tekil_bolum(rows)[:limit]
        out = {"query": q, "total": (data.get("meta") or {}).get("total_count"), "returned": len(items),
               "results": items, "ecfr_notu": dict(ECFR_NOTU),
               "next_step": "Read the full text of the two or three most relevant sections with "
                            "us_get_cfr_section(title, section).",
               "source": "eCFR API (%s)" % ECFR_API}
        if not items:
            out["note"] = "No CFR section matched. Try other words, or drop the title filter."
        return out

    def ecfr_titles(self) -> Dict[int, Dict[str, Any]]:
        """``titles.json``, kept for six hours: the date of each title's current text."""
        until, titles = self._titles
        if titles and until > time.monotonic():
            return titles
        _, data = self.get_json("%s/versioner/v1/titles.json" % ECFR_API)
        titles = {}
        for t in (data or {}).get("titles") or []:
            try:
                titles[int(t.get("number"))] = t
            except (TypeError, ValueError):
                continue
        if titles:
            self._titles = (time.monotonic() + 6 * 3600, titles)
        return titles

    def get_cfr_section(self, title: Any, section: str = "", part: str = "", date: str = "",
                        offset: Any = 0, max_chars: Any = None) -> Dict[str, Any]:
        t = _title(title)
        section, part, date = (section or "").strip(), (part or "").strip(), (date or "").strip()
        if section:
            m = _CFR_SECTION.match(section)
            if not m:
                raise UsHatasi("section looks like 1026.52", "BAD_REQUEST")
            part = m.group(1)
            cite, yol = "%d CFR %s" % (t, section), "section-%s" % section
        elif part:
            if not _PART.match(part):
                raise UsHatasi("part looks like 1026", "BAD_REQUEST")
            cite, yol = "%d CFR Part %s" % (t, part), "part-%s" % part
        else:
            raise UsHatasi("give section (e.g. 1026.52) or part", "BAD_REQUEST")
        if date and not _DATE.match(date):
            raise UsHatasi("date is YYYY-MM-DD", "BAD_REQUEST")
        _int(offset, "offset", 0, 0, 10 ** 9)
        _int(max_chars, "max_chars", VARSAYILAN_KARAKTER, 1000, EN_COK_KARAKTER)
        try:
            return self._ecfr_metin(t, section, part, date, cite, yol, offset, max_chars)
        except UsHatasi as exc:
            if exc.kod == "BAD_REQUEST":
                raise
            if date or not section:
                out = {"found": None, "citation": cite, "text": None, "error": str(exc), "error_code": exc.kod,
                       "unavailable": True, "source": "eCFR API (%s)" % ECFR_API}
                out.update(uyari(exc.host or ECFR_HOST))
                return out
            return self._cfr_yillik(t, section, cite, yol, exc, offset, max_chars)

    def _ecfr_metin(self, t: int, section: str, part: str, date: str, cite: str, yol: str,
                    offset: Any, max_chars: Any) -> Dict[str, Any]:
        info = self.ecfr_titles().get(t)
        if not info:
            raise UsHatasi("the eCFR did not list title %d" % t, host=ECFR_HOST)
        if info.get("reserved"):
            return {"found": False, "citation": cite, "note": "CFR title %d is reserved." % t,
                    "source": "eCFR API (%s)" % ECFR_API}
        guncel = str(info.get("up_to_date_as_of") or "")
        if not _DATE.match(guncel):
            raise UsHatasi("the eCFR gave no current date for title %d" % t, host=ECFR_HOST)
        gun, tarih_notu = (date or guncel), None
        if gun > guncel:
            gun, tarih_notu = guncel, "The eCFR is up to date as of %s; the text of that date is given." % guncel
        params = [("part", part)] + ([("section", section)] if section else [])
        url = "%s/versioner/v1/full/%s/title-%d.xml?%s" % (ECFR_API, gun, t, urllib.parse.urlencode(params))
        st, raw, _ = self.istek(url, headers={"Accept": "application/xml"}, onbellek=True)
        if st in (400, 404):
            return {"found": False, "citation": cite, "date": gun,
                    "note": "The eCFR has no %s on %s. Check the number, or the dates in us_cfr_section_history."
                            % (cite, gun), "source": "eCFR API (%s)" % ECFR_API}
        paras, _root = xml_metin(raw)
        if not paras:
            raise UsHatasi("the eCFR answer had no text", host=ECFR_HOST)
        web = ("https://%s/current/title-%d/%s" % (ECFR_HOST, t, yol) if not date
               else "https://%s/on/%s/title-%d/%s" % (ECFR_HOST, gun, t, yol))
        out: Dict[str, Any] = {
            "found": True, "citation": cite, "heading": paras[0][:300],
            "text_date": gun, "text_kind": "eCFR (CFR compiled with its amendments) as of %s" % gun,
            "current": not date or gun == guncel, "up_to_date_as_of": guncel,
            "url": web, "text_source": url, "ecfr_notu": dict(ECFR_NOTU),
            "notes": [not_(ECFR_NOTU, "METIN"), not_(ICTIHAT_NOTU, "ICTIHAT")], "source": "eCFR API (%s)" % ECFR_API,
        }
        if tarih_notu:
            out["date_note"] = tarih_notu
        return sayfala(out, "\n\n".join(paras), offset, max_chars)

    def _cfr_yillik(self, t: int, section: str, cite: str, yol: str, ecfr_hatasi: UsHatasi,
                    offset: Any, max_chars: Any) -> Dict[str, Any]:
        part, num = section.split(".", 1)
        link = "%s/link/cfr/%d/%s?%s" % (GOVINFO, t, urllib.parse.quote(part),
                                         urllib.parse.urlencode([("sectionnum", num), ("year", "mostrecent"),
                                                                 ("link-type", "xml")]))
        web = "https://%s/current/title-%d/%s" % (ECFR_HOST, t, yol)
        try:
            st, raw, son = self.istek(link, headers={"Accept": "application/xml"}, onbellek=True)
        except UsHatasi as exc:
            out = {"found": None, "citation": cite, "text": None, "error": "%s; %s" % (ecfr_hatasi, exc),
                   "error_code": exc.kod, "unavailable": True, "source": "eCFR API and govinfo"}
            out.update(uyari(ECFR_HOST))
            return out
        if st != 200:
            return {"found": False, "citation": cite, "ecfr_error": str(ecfr_hatasi),
                    "note": "The eCFR did not answer and the annual CFR edition on govinfo has no %s." % cite,
                    "source": "govinfo (%s)" % GOVINFO}
        paras, root = xml_metin(raw)
        baski = (root.findtext("FDSYS/DATE") or root.findtext(".//DATE") or "").strip()
        out: Dict[str, Any] = {
            "found": True, "citation": cite, "heading": " ".join(paras[:2])[:300],
            "text_date": baski or None, "text_kind": "annual CFR edition (govinfo)", "current": False,
            "edition_date": baski or None, "url": web, "text_source": son, "ecfr_error": str(ecfr_hatasi),
            "baski_uyarisi": {k: v % (baski or "?", web) for k, v in CFR_BASKI_UYARISI.items()},
            "notes": [not_(CFR_BASKI_UYARISI, "BASKI", baski or "?", web), not_(ICTIHAT_NOTU, "ICTIHAT")],
            "source": "govinfo annual CFR edition (%s)" % GOVINFO,
        }
        return sayfala(out, "\n\n".join(paras), offset, max_chars)

    def cfr_history(self, title: Any, section: str = "", part: str = "") -> Dict[str, Any]:
        t = _title(title)
        section, part = (section or "").strip(), (part or "").strip()
        if section:
            if not _SECTION.match(section):
                raise UsHatasi("section looks like 1026.1", "BAD_REQUEST")
            key, value, kind = "section", section, "section"
        elif part:
            if not _PART.match(part):
                raise UsHatasi("part looks like 1026", "BAD_REQUEST")
            key, value, kind = "part", part, "part"
        else:
            raise UsHatasi("give section or part", "BAD_REQUEST")
        status, data = self.get_json("%s/versioner/v1/versions/title-%d.json?%s"
                                     % (ECFR_API, t, urllib.parse.urlencode({key: value})))
        versions = (data or {}).get("content_versions") or []
        cite = "%d CFR %s" % (t, value if kind == "section" else "Part %s" % value)
        if status == 404 or not versions:
            return {"found": False, "citation": cite, "note": "The eCFR has no version history for this %s." % kind,
                    "source": "eCFR API (%s)" % ECFR_API}
        meta = (data or {}).get("meta") or {}
        rows = []
        for v in versions:
            if kind == "section" and v.get("identifier") not in (None, value):
                continue
            rows.append({"date": v.get("date"), "amendment_date": v.get("amendment_date"),
                         "issue_date": v.get("issue_date"), "substantive": v.get("substantive"),
                         "removed": v.get("removed"),
                         "url": "https://%s/on/%s/title-%d/%s-%s" % (ECFR_HOST, v.get("date"), t, kind,
                                                                    v.get("identifier") or value)})
        rows.sort(key=lambda r: r["date"] or "", reverse=True)
        heading = next((_text(v.get("name")) for v in reversed(versions) if v.get("name")), "")
        return {"found": True, "citation": cite, "heading": heading,
                "latest_amendment_date": meta.get("latest_amendment_date"),
                "removed": bool(rows and rows[0]["removed"]),
                "version_count": len(rows), "versions": rows[:25],
                "url": "https://%s/current/title-%d/%s-%s" % (ECFR_HOST, t, kind, value),
                "text_on_a_date": "us_get_cfr_section(title=%d, %s=%r, date=<versions[].date>)" % (t, key, value),
                "ecfr_notu": dict(ECFR_NOTU), "source": "eCFR API (%s)" % ECFR_API}

    # -- United States Code ------------------------------------------------ #
    def search_uscode(self, query: str, limit: int = 10) -> Dict[str, Any]:
        q = " ".join((query or "").split())[:200]
        if not q:
            raise UsHatasi("query is empty", "BAD_REQUEST")
        limit = _int(limit, "limit", 10, 1, 20)
        anahtar = os.environ.get(GOVINFO_KEY_ENV, "").strip()
        if not anahtar:
            out = {"query": q, "results": [], "unavailable": True, "error_code": "NO_KEY",
                   "error": "United States Code search is off: no govinfo search key on this server",
                   "note": dict(USC_ANAHTAR_YOK)}
            out.update(uyari(GOVINFO_HOST))
            return out
        govde = {"query": "collection:USCODE %s" % q, "pageSize": min(limit * 2, 40), "offsetMark": "*",
                 "sorts": [{"field": "score", "sortOrder": "DESC"}]}
        try:
            _, raw, _ = self.istek(GOVINFO_SEARCH, data=json.dumps(govde).encode("utf-8"),
                                   headers={"Content-Type": "application/json", "Accept": "application/json",
                                            "X-Api-Key": anahtar})
        except UsHatasi as exc:
            if exc.kod != "NO_KEY":
                raise
            out = {"query": q, "results": [], "unavailable": True, "error_code": "NO_KEY", "error": str(exc),
                   "note": dict(USC_ANAHTAR_YOK)}
            out.update(uyari(GOVINFO_HOST))
            return out
        try:
            data = json.loads(raw.decode("utf-8")) or {}
        except ValueError:
            raise UsHatasi("govinfo search answered something other than JSON", host=GOVINFO_API_HOST) from None
        items = uscode_items(data.get("results") or [])[:limit]
        out = {"query": q, "total": data.get("count"), "returned": len(items), "results": items,
               "next_step": "Read the full text of the two or three most relevant sections with "
                            "us_get_uscode_section(title, section).",
               "source": "govinfo search API (%s), collection USCODE" % GOVINFO_SEARCH}
        if not items:
            out["note"] = "No United States Code section matched. Try other words."
        return out

    def get_uscode_section(self, title: Any, section: str, offset: Any = 0, max_chars: Any = None
                           ) -> Dict[str, Any]:
        try:
            t = int(str(title).strip())
        except (TypeError, ValueError):
            raise UsHatasi("title is a United States Code title number from 1 to 54", "BAD_REQUEST") from None
        if not 1 <= t <= 54:
            raise UsHatasi("title is a United States Code title number from 1 to 54", "BAD_REQUEST")
        section = (section or "").strip()
        if not _USC_SECTION.match(section):
            raise UsHatasi("section looks like 1983 or 2000e-2", "BAD_REQUEST")
        _int(offset, "offset", 0, 0, 10 ** 9)
        _int(max_chars, "max_chars", VARSAYILAN_KARAKTER, 1000, EN_COK_KARAKTER)
        cite = "%d U.S.C. %s" % (t, section)
        link = "%s/link/uscode/%d/%s?link-type=html" % (GOVINFO, t, urllib.parse.quote(section))
        st, raw, son = self.istek(link, headers={"Accept": "text/html"}, onbellek=True)
        if st != 200 or "/content/pkg/USCODE-" not in son:
            return {"found": False, "citation": cite,
                    "note": "govinfo has no United States Code section %s." % cite,
                    "source": "govinfo (%s)" % GOVINFO}
        metin = html_metin(raw)
        m = _EDITION.search(son)
        yil = m.group(1) if m else None
        c = _CURRENT_THROUGH.search(raw)
        kadar = "%s-%s-%s" % (c.group(1).decode(), c.group(2).decode(), c.group(3).decode()) if c else None
        baslik = next((s for s in metin.split("\n") if s.strip().startswith("§")), "")
        out: Dict[str, Any] = {
            "found": True, "citation": cite, "heading": baslik[:300], "edition": yil,
            "current_through": kadar, "text_date": kadar or yil, "text_kind": "United States Code, %s edition" % yil,
            "url": son, "text_source": son,
            "baski_uyarisi": {k: v % (yil or "?", kadar or "?", son) for k, v in USC_BASKI_UYARISI.items()},
            "notes": [not_(USC_BASKI_UYARISI, "BASKI", yil or "?", kadar or "?", son),
                      not_(ICTIHAT_NOTU, "ICTIHAT")],
            "source": "govinfo (%s)" % GOVINFO,
        }
        return sayfala(out, metin, offset, max_chars)


def _title(value: Any) -> int:
    try:
        t = int(str(value).strip())
    except (TypeError, ValueError):
        raise UsHatasi("title is a CFR title number from 1 to 50", "BAD_REQUEST") from None
    if not 1 <= t <= 50:
        raise UsHatasi("title is a CFR title number from 1 to 50", "BAD_REQUEST")
    return t


def fr_item(d: Dict[str, Any], full: bool = False) -> Dict[str, Any]:
    refs = []
    for r in d.get("cfr_references") or []:
        if r.get("title") and r.get("part"):
            refs.append("%s CFR Part %s" % (r["title"], r["part"]))
    abstract = _text(d.get("abstract"))
    item: Dict[str, Any] = {
        "document_number": d.get("document_number"),
        "citation": d.get("citation"),
        "title": _text(d.get("title")),
        "type": d.get("type"),
        "publication_date": d.get("publication_date"),
        "effective_on": d.get("effective_on"),
        "agencies": [a.get("name") or a.get("raw_name") for a in d.get("agencies") or [] if a],
        "abstract": abstract if full else abstract[:600],
        "cfr_references": refs,
        "url": d.get("html_url"),
        "pdf_url": d.get("pdf_url"),
    }
    if d.get("citation") and d.get("publication_date"):
        item["full_citation"] = "%s, %s (%s), document %s" % (item["title"], d["citation"], d["publication_date"],
                                                              d.get("document_number"))
    if full:
        for k in ("action", "dates", "comments_close_on", "docket_ids", "regulation_id_numbers", "start_page",
                  "end_page", "volume", "topics", "correction_of"):
            if d.get(k) not in (None, [], ""):
                item[k] = d.get(k)
    return item


def cfr_item(r: Dict[str, Any]) -> Dict[str, Any]:
    h = r.get("hierarchy") or {}
    heads = r.get("headings") or {}
    t, part, section = h.get("title"), h.get("part"), h.get("section")
    if section:
        cite, path = "%s CFR %s" % (t, section), "title-%s/section-%s" % (t, section)
    elif part:
        cite, path = "%s CFR Part %s" % (t, part), "title-%s/part-%s" % (t, part)
    else:
        cite, path = "%s CFR" % t, "title-%s" % t
    item = {
        "citation": cite,
        "title": int(t) if str(t).isdigit() else t,
        "part": part,
        "section": section,
        "heading": _text(heads.get("section") or heads.get("appendix") or heads.get("part")),
        "part_heading": _text(heads.get("part")),
        "agency": _text(heads.get("chapter")),
        "excerpt": _text(r.get("full_text_excerpt"))[:500],
        "starts_on": r.get("starts_on"),
        "ends_on": r.get("ends_on"),
        "removed": bool(r.get("removed")),
        "url": "https://%s/current/%s" % (ECFR_HOST, path),
    }
    if r.get("ends_on"):
        item["historical"] = True
        item["url"] = "https://%s/on/%s/%s" % (ECFR_HOST, r.get("starts_on"), path)
    return item


def tekil_bolum(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One row per citation, in the order of first appearance; the current version replaces an older one."""
    sira: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
    for r in rows:
        eski = sira.get(r["citation"])
        if eski is None:
            sira[r["citation"]] = r
        elif eski.get("historical") and not r.get("historical"):
            sira[r["citation"]] = r
    out = list(sira.values())
    for r in out:
        r["versions_in_results"] = sum(1 for x in rows if x["citation"] == r["citation"])
    return out


def uscode_items(results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """govinfo USCODE granules to sections: front matter and chapters dropped, one row per section, the newest
    edition kept in the place of the first appearance."""
    sira: "OrderedDict[Tuple[int, str], Dict[str, Any]]" = OrderedDict()
    for r in results:
        gid, pkg = str(r.get("granuleId") or ""), str(r.get("packageId") or "")
        m = _GRANULE.match(gid)
        if not m or not re.match(r"^USCODE-\d{4}-title\d+$", pkg):
            continue
        yil, t, sec = m.group(1), int(m.group(2)), m.group(3)
        item = {"citation": "%d U.S.C. %s" % (t, sec), "title": t, "section": sec,
                "heading": _text(r.get("title")), "edition": yil, "date_issued": r.get("dateIssued"),
                "text_url": "%s/content/pkg/%s/html/%s.htm" % (GOVINFO, pkg, gid)}
        eski = sira.get((t, sec))
        if eski is None or (eski["edition"] or "") < yil:
            sira[(t, sec)] = item
    return list(sira.values())
