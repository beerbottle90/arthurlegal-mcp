"""Fedlex (Swiss Federal Chancellery) over its public SPARQL endpoint: search and metadata of the
Classified Compilation (SR / RS), versions by date, official links. No key, no account.

What is read and what is not (T090, observed 2026-12-07):

* ``POST https://fedlex.data.admin.ch/sparqlendpoint`` answers JSON without a key; one query per tool call
  (``get_law`` resolves the SR number inside the same query).
* The text files live under ``https://fedlex.data.admin.ch/filestore/``. ``robots.txt`` disallows that
  path; under the A140 rule (09.12.2026) a limited live hook that reads one file per question records the
  Disallow and does not treat it as a block. ``get_article`` (T115) reads the HTML file of ONE consolidated
  version, the latest whose ``dateApplicability`` is not after today (or after ``as_of``): Fedlex lists
  announced future versions too, and the newest one is not the law in force.

Every request goes through the shared source limit (``arthur-tr-hukuk-mcp/sinir.py``): at least 2 s between
requests, one at a time, a daily cap, Retry-After on 429 and 503, a 5 minute pause after 3 failures in a row.
The values below are the whole server's; with several machines each takes its share (``makine_sayisi``).
"""

from __future__ import annotations

import html as htmllib
import importlib.util
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

__version__ = "0.2.0"

HERE = os.path.dirname(os.path.abspath(__file__))
SPARQL_URL = "https://fedlex.data.admin.ch/sparqlendpoint"
DATA_HOST = "fedlex.data.admin.ch"
WEB = "https://www.fedlex.admin.ch"
UA = "Arthur/1.0 (arthurlegal-mcp ch-fedlex; +https://github.com/beerbottle90/arthurlegal-mcp)"
MAX_BYTES = 2_000_000
MAX_HTML_BYTES = 12_000_000   # OR (SR 220) is about 2.7 MB in one file
TIMEOUT_S = 30.0

LANG_URI = "http://publications.europa.eu/resource/authority/language/"
LANGS = {"de": "DEU", "fr": "FRA", "it": "ITA", "rm": "ROH", "en": "ENG"}
STATUS_URI = "https://fedlex.data.admin.ch/vocabulary/enforcement-status/"
# English prefLabels of the enforcement-status vocabulary, read from the endpoint on 2026-12-07.
STATUS = {"0": "in force", "1": "no longer published in the SR", "2": "not applicable",
          "3": "no longer in force", "4": "not yet in force", "5": "suspended"}

# host -> limit for the whole server (see sinir.py); a source's own stricter limit would win.
SINIRLAR: Dict[str, Dict[str, Any]] = {
    DATA_HOST: {"aralik_s": 2.0, "gunluk": 500,
                "gerekce": "Fedlex SPARQL and file store: at most two requests per tool call, low volume; "
                           "no published limit"},
    "mcp.opencaselaw.ch": {"aralik_s": 2.0, "gunluk": 800,
                           "gerekce": "OpenCaseLaw REST API (CC0 data): one request per tool call; no published "
                                      "limit, kept at the institution hook pace"},
}

PREFIX = ("PREFIX jolux: <http://data.legilux.public.lu/resource/ontology/jolux#>\n"
          "PREFIX skos: <http://www.w3.org/2004/02/skos/core#>\n")
# The SR number is the notation of the act's entry in the legal taxonomy; older acts also carry
# historicalLegalId (observed 2026-12-07: DSG 235.1 has only the notation, OR 220 has both).
_SR_OF = "{ ?ca jolux:classifiedByTaxonomyEntry/skos:notation ?x } UNION { ?ca jolux:historicalLegalId ?x }"
_SR = re.compile(r"^(0\.)?[0-9]{1,4}(\.[0-9]{1,4}){0,5}$")
_ELI = re.compile(r"^(?:https?://(?:fedlex\.data\.admin\.ch|www\.fedlex\.admin\.ch)/)?(eli/cc/[0-9a-z_./]+?)"
                  r"(?:/[0-9]{8})?(?:/(?:de|fr|it|rm|en))?/?$")
_WORD = re.compile(r"\w+", re.UNICODE)

HTML_FORMAT = "https://fedlex.data.admin.ch/vocabulary/user-format/html"
_ART = re.compile(r"^[0-9]{1,4}[a-z]{0,10}$")

UYARI_DILLER = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: %s/" % WEB,
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: %s/" % WEB,
    "en": "WARNING: data could not be retrieved, please verify: %s/" % WEB,
}
METIN_NOTU = {
    "tr": "Bu araç künye verir; bir maddenin resmî metni için ch_get_article kullanın (bugün yürürlükteki sürüm).",
    "az": "Bu alət rekvizitləri verir; maddənin rəsmi mətni üçün ch_get_article istifadə edin (bu gün qüvvədə olan versiya).",
    "en": "This tool gives the act's details; for the official text of an article use ch_get_article (the version in force today).",
}
GELECEK_NOTU = {
    "tr": "Bu metnin ileri tarihli sürümü var (%s): metin o tarihte değişir.",
    "az": "Bu mətnin gələcək tarixli versiyası var (%s): mətn həmin tarixdə dəyişir.",
    "en": "A future version of this text exists (%s): the text changes on that date.",
}
EN_NOTU = ("English is not an official language of the Swiss Confederation; the English title is an "
           "informational translation. Cite the German, French or Italian text.")


class FedlexHatasi(Exception):
    def __init__(self, mesaj: str, kod: str = "UPSTREAM_UNAVAILABLE", status: int = 0):
        super().__init__(mesaj)
        self.kod, self.status = kod, status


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
_KILIT = threading.Lock()


def sinir_al(host: str, **kw: Any):
    """The one limit object of ``host`` in this process (machine share applied)."""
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


def _bugun() -> str:
    return datetime.now(timezone(timedelta(hours=1))).strftime("%Y-%m-%d")


# --------------------------------------------------------------------------- #
# Client
# --------------------------------------------------------------------------- #
class FedlexClient:
    def __init__(self, opener: Optional[Callable[..., Any]] = None, today: Optional[Callable[[], str]] = None):
        self._ac = opener or urllib.request.urlopen
        self._today = today or _bugun

    # -- transport --------------------------------------------------------- #
    def sparql(self, query: str) -> List[Dict[str, str]]:
        gate = sinir_al(DATA_HOST)
        try:
            gate.gir()
        except sinir.SinirDoldu as exc:
            raise FedlexHatasi(sinir.mesaj(DATA_HOST, exc.neden, exc.bekle_s), "UPSTREAM_RATE_LIMIT") from None
        status, retry_after = 0, None
        try:
            body = urllib.parse.urlencode({"query": PREFIX + query}).encode("utf-8")
            req = urllib.request.Request(SPARQL_URL, data=body, method="POST", headers={
                "User-Agent": UA, "Accept": "application/sparql-results+json",
                "Content-Type": "application/x-www-form-urlencoded"})
            with self._ac(req, timeout=TIMEOUT_S) as resp:
                status = resp.status
                raw = resp.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise FedlexHatasi("Fedlex answer larger than %d bytes refused" % MAX_BYTES)
            data = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            status = exc.code
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            raise FedlexHatasi("Fedlex SPARQL answered HTTP %d" % exc.code, status=exc.code) from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise FedlexHatasi("Fedlex SPARQL unreachable: %s" % type(exc).__name__) from None
        finally:
            gate.cik(status, retry_after)
        out = []
        for b in (data.get("results") or {}).get("bindings") or []:
            out.append({k: (v or {}).get("value", "") for k, v in b.items()})
        return out

    # -- search ------------------------------------------------------------ #
    def search_laws(self, query: str, language: str = "de", in_force_only: bool = True,
                    limit: int = 10) -> Dict[str, Any]:
        q = " ".join((query or "").split())[:120]
        if not q:
            raise FedlexHatasi("query is empty", "BAD_REQUEST")
        lang = (language or "de").lower()
        if lang not in LANGS:
            raise FedlexHatasi("language must be one of de, fr, it, rm, en", "BAD_REQUEST")
        limit = max(1, min(int(limit or 10), 25))
        lang_uri = LANG_URI + LANGS[lang]
        if _SR.match(q):
            filt = '%s FILTER(STR(?x) = "%s")' % (_SR_OF, q)
        else:
            words = [w.lower() for w in _WORD.findall(q)][:6]
            if not words:
                raise FedlexHatasi("query has no searchable word", "BAD_REQUEST")
            in_title = " && ".join('CONTAINS(LCASE(STR(?t)), "%s")' % w for w in words)
            filt = 'FILTER((%s) || LCASE(STR(?s0)) = "%s")' % (in_title, " ".join(words))
        status_filt = ("FILTER(?status = <%s0>)" % STATUS_URI) if in_force_only else ""
        rows = self.sparql("""SELECT DISTINCT ?ca (COALESCE(STR(?n0), STR(?h0), "") AS ?sr) (STR(?t) AS ?title) (STR(?s0) AS ?short)
       ?status ?entry
WHERE {
  ?ca a jolux:ConsolidationAbstract ; jolux:isRealizedBy ?e .
  OPTIONAL { ?ca jolux:classifiedByTaxonomyEntry/skos:notation ?n0 }
  OPTIONAL { ?ca jolux:historicalLegalId ?h0 }
  ?e jolux:language <%s> ; jolux:title ?t .
  OPTIONAL { ?e jolux:titleShort ?s0 }
  OPTIONAL { ?ca jolux:inForceStatus ?status }
  OPTIONAL { ?ca jolux:dateEntryInForce ?entry }
  %s
  %s
} LIMIT 60""" % (lang_uri, filt, status_filt))
        seen: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            if r.get("ca") and r["ca"] not in seen:
                seen[r["ca"]] = self._item(r, lang)
        ql = q.lower()

        def rank(it: Dict[str, Any]) -> Any:
            # Exact SR number or abbreviation first; then, within the same match, the shorter SR number: the
            # SR places an act's ordinances below it (235.1 DSG, 235.11 DSV, 235.13 VDSZ).
            short = (it.get("short_title") or "").lower()
            title = (it.get("title") or "").lower()
            sr = it.get("sr_number") or ""
            return (0 if sr == q or short == ql else 1 if ql in short.split() else 2 if ql in title else 3,
                    len(sr) if sr else 99, sr, len(title))

        items = sorted(seen.values(), key=rank)[:limit]
        out: Dict[str, Any] = {"query": q, "language": lang, "in_force_only": bool(in_force_only),
                               "returned": len(items), "results": items,
                               "source": "Fedlex SPARQL (%s)" % SPARQL_URL}
        if not items:
            out["note"] = ("No SR entry matched in Fedlex titles. Titles are searched in the chosen language; "
                           "try the German, French or Italian term, the abbreviation (OR, ZGB, DSG) or the SR number.")
        if lang == "en":
            out["language_note"] = EN_NOTU
        return out

    def _item(self, r: Dict[str, str], lang: str) -> Dict[str, Any]:
        code = (r.get("status") or "").rsplit("/", 1)[-1]
        eli = r["ca"]
        return {
            "sr_number": r.get("sr", ""),
            "title": r.get("title", ""),
            "short_title": r.get("short") or None,
            "status": {"code": code, "label": STATUS.get(code, "unknown")} if code else None,
            "in_force_since": r.get("entry") or None,
            "eli": eli,
            "url": web_url(eli, lang),
            "citation": citation(r.get("sr", ""), r.get("title", ""), r.get("short") or "", eli),
        }

    # -- one act ----------------------------------------------------------- #
    def get_law(self, sr_number: str = "", eli: str = "", language: str = "de") -> Dict[str, Any]:
        lang = (language or "de").lower()
        if lang not in LANGS:
            raise FedlexHatasi("language must be one of de, fr, it, rm, en", "BAD_REQUEST")
        sr_number, eli = (sr_number or "").strip(), (eli or "").strip()
        if eli:
            m = _ELI.match(eli)
            if not m:
                raise FedlexHatasi("eli must look like https://fedlex.data.admin.ch/eli/cc/27/317_321_377",
                                   "BAD_REQUEST")
            anchor = ("VALUES ?ca { <https://fedlex.data.admin.ch/%s> } ?ca a jolux:ConsolidationAbstract ."
                      % m.group(1).rstrip("/"))
        elif sr_number:
            if not _SR.match(sr_number):
                raise FedlexHatasi("sr_number must look like 220, 235.1 or 0.101", "BAD_REQUEST")
            anchor = ('{ SELECT DISTINCT ?ca WHERE { ?ca a jolux:ConsolidationAbstract . %s '
                      'FILTER(STR(?x) = "%s") } }' % (_SR_OF, sr_number))
        else:
            raise FedlexHatasi("give sr_number or eli", "BAD_REQUEST")
        rows = self.sparql("""SELECT DISTINCT ?ca ?kind ?a ?b ?c WHERE {
  %s
  { BIND("meta" AS ?kind) ?ca ?a ?b0 . BIND(STR(?b0) AS ?b)
    FILTER(?a IN (jolux:historicalLegalId, jolux:inForceStatus, jolux:dateEntryInForce, jolux:dateDocument,
                  jolux:basicAct, jolux:dateNoLongerInForce)) }
  UNION { BIND("expr" AS ?kind) ?ca jolux:isRealizedBy ?e . ?e jolux:language ?a ; jolux:title ?b0 .
          BIND(STR(?b0) AS ?b) OPTIONAL { ?e jolux:titleShort ?c0 } BIND(COALESCE(STR(?c0), "") AS ?c) }
  UNION { BIND("sr" AS ?kind) ?ca jolux:classifiedByTaxonomyEntry/skos:notation ?b0 . BIND(STR(?b0) AS ?b) }
  UNION { BIND("cons" AS ?kind) ?a jolux:isMemberOf ?ca ; jolux:dateApplicability ?b0 . BIND(STR(?b0) AS ?b) }
} LIMIT 2000""" % anchor)
        return self._law(rows, lang, sr_number or eli)

    def _law(self, rows: List[Dict[str, str]], lang: str, asked: str) -> Dict[str, Any]:
        by_ca: Dict[str, List[Dict[str, str]]] = {}
        for r in rows:
            by_ca.setdefault(r.get("ca", ""), []).append(r)
        by_ca.pop("", None)
        if not by_ca:
            return {"found": False, "asked": asked,
                    "note": "Fedlex has no SR entry for this number or ELI. Check it, or use ch_search_laws.",
                    "source": "Fedlex SPARQL (%s)" % SPARQL_URL}
        laws = [self._one(ca, rs, lang) for ca, rs in by_ca.items()]
        laws.sort(key=lambda x: (0 if (x.get("status") or {}).get("code") == "0" else 1, x["eli"]))
        law = laws[0]
        law["found"] = True
        if len(laws) > 1:
            law["other_entries"] = [{"eli": x["eli"], "title": x["title"], "status": x.get("status")}
                                    for x in laws[1:]]
        return law

    def _one(self, ca: str, rs: List[Dict[str, str]], lang: str) -> Dict[str, Any]:
        meta: Dict[str, str] = {}
        titles: Dict[str, Dict[str, Any]] = {}
        dates: List[str] = []
        iso = {v: k for k, v in LANGS.items()}
        for r in rs:
            kind, a, b = r.get("kind"), r.get("a", ""), r.get("b", "")
            if kind == "meta":
                meta.setdefault(a.rsplit("#", 1)[-1], b)
            elif kind == "expr":
                code = iso.get(a.rsplit("/", 1)[-1])
                if code:
                    titles[code] = {"title": b, "short_title": r.get("c") or None}
            elif kind == "sr":
                meta.setdefault("notation", b)
            elif kind == "cons" and re.match(r"^\d{4}-\d{2}-\d{2}$", b):
                dates.append(b)
        dates = sorted(set(dates))
        today = self._today()
        past = [d for d in dates if d <= today]
        future = [d for d in dates if d > today]
        shown = titles.get(lang) or titles.get("de") or next(iter(titles.values()), {"title": "", "short_title": None})
        code = meta.get("inForceStatus", "").rsplit("/", 1)[-1]
        sr = meta.get("notation") or meta.get("historicalLegalId", "")
        out: Dict[str, Any] = {
            "sr_number": sr,
            "eli": ca,
            "title": shown["title"],
            "short_title": shown["short_title"],
            "titles": titles,
            "status": {"code": code, "label": STATUS.get(code, "unknown")} if code else None,
            "date_document": meta.get("dateDocument") or None,
            "in_force_since": meta.get("dateEntryInForce") or None,
            "no_longer_in_force_since": meta.get("dateNoLongerInForce") or None,
            "url": web_url(ca, lang),
            "citation": citation(sr, shown["title"], shown["short_title"] or "", ca),
            "version_count": len(dates),
            "current_version": _version(ca, past[-1], lang) if past else None,
            "recent_versions": [_version(ca, d, lang) for d in reversed(past[-6:-1])],
            "upcoming_versions": [_version(ca, d, lang) for d in future],
            "text": None,
            "metin_notu": dict(METIN_NOTU),
            "source": "Fedlex SPARQL (%s)" % SPARQL_URL,
        }
        if meta.get("basicAct"):
            out["basic_act"] = {"eli": meta["basicAct"], "url": web_url(meta["basicAct"], lang)}
        if future:
            out["gelecek_notu"] = {k: v % future[0] for k, v in GELECEK_NOTU.items()}
        if lang == "en":
            out["language_note"] = EN_NOTU
        return out


    # -- one article, official text (T115) ---------------------------------- #
    def get_article(self, sr_number: str, article: str, language: str = "de", as_of: str = "") -> Dict[str, Any]:
        sr_number = (sr_number or "").strip()
        art = re.sub(r"\s+", "", (article or "").strip().lower()).replace("art.", "")
        lang = (language or "de").lower()
        if not _SR.match(sr_number):
            raise FedlexHatasi("sr_number must look like 220, 235.1 or 0.101", "BAD_REQUEST")
        if not _ART.match(art):
            raise FedlexHatasi("article must look like 41, 201 or 41a", "BAD_REQUEST")
        if lang not in ("de", "fr", "it", "rm"):
            raise FedlexHatasi("language must be one of de, fr, it, rm (official texts)", "BAD_REQUEST")
        today = self._today()
        on = (as_of or "").strip() or today
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", on):
            raise FedlexHatasi("as_of must be YYYY-MM-DD", "BAD_REQUEST")
        rows = self.sparql("""SELECT DISTINCT ?ca ?d ?url ?t ?s WHERE {
  { SELECT DISTINCT ?ca WHERE { ?ca a jolux:ConsolidationAbstract . %s FILTER(STR(?x) = "%s") } }
  ?ca jolux:isRealizedBy ?ae . ?ae jolux:language <%s> ; jolux:title ?t0 . BIND(STR(?t0) AS ?t)
  OPTIONAL { ?ae jolux:titleShort ?s0 } BIND(COALESCE(STR(?s0), "") AS ?s)
  ?cons jolux:isMemberOf ?ca ; jolux:dateApplicability ?d0 ; jolux:isRealizedBy ?e . BIND(STR(?d0) AS ?d)
  ?e jolux:language <%s> ; jolux:isEmbodiedBy ?m .
  ?m jolux:userFormat <%s> ; jolux:isExemplifiedBy ?url .
} LIMIT 3000""" % (_SR_OF, sr_number, LANG_URI + LANGS[lang], LANG_URI + LANGS[lang], HTML_FORMAT))
        pick = choose_version(rows, on)
        if not pick:
            return {"found": False, "sr_number": sr_number, "article": art, "as_of": on,
                    "note": "Fedlex lists no consolidated HTML version of this SR number in force on %s. "
                            "Check the number with ch_search_laws." % on,
                    "source": "Fedlex SPARQL (%s)" % SPARQL_URL}
        html = self._html(pick["url"])
        text, heading = article_text(html, art)
        ca, date = pick["ca"], pick["d"]
        future = sorted({r["d"] for r in rows if r.get("ca") == ca and r.get("d", "") > today})
        short = pick.get("s") or ""
        out: Dict[str, Any] = {
            "found": bool(text),
            "sr_number": sr_number,
            "article": art,
            "title": pick.get("t", ""),
            "short_title": short or None,
            "version_date": date,
            "as_of": on,
            "eli": "%s/%s" % (ca, date.replace("-", "")),
            "url": web_url(ca, lang, date.replace("-", "")) + "#art_" + art,
            "file_url": pick["url"],
            "heading": heading,
            "text": text,
            "citation": "Art. %s %s (SR %s), Fassung vom %s" % (art, short or pick.get("t", ""), sr_number, date)
                        if lang == "de" else "art. %s %s (RS %s), version du %s" % (art, short or pick.get("t", ""),
                                                                                    sr_number, date),
            "source": "Fedlex, Classified Compilation, official %s text" % lang.upper(),
        }
        if not text:
            out["note"] = ("Article %s is not in the version of %s. It may be numbered differently (41a, 6bis) "
                           "or repealed; check the official link." % (art, date))
        if future:
            out["upcoming_versions"] = [_version(ca, d, lang) for d in future]
            out["gelecek_notu"] = {k: v % future[0] for k, v in GELECEK_NOTU.items()}
        return out

    def _html(self, url: str) -> str:
        if not url.startswith("https://%s/filestore/" % DATA_HOST):
            raise FedlexHatasi("unexpected file host", "UPSTREAM_FORMAT")
        with _KILIT:
            hit = _HTML_CACHE.get(url)
        if hit is not None:
            return hit
        gate = sinir_al(DATA_HOST)
        try:
            gate.gir()
        except sinir.SinirDoldu as exc:
            raise FedlexHatasi(sinir.mesaj(DATA_HOST, exc.neden, exc.bekle_s), "UPSTREAM_RATE_LIMIT") from None
        status, retry_after = 0, None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
            with self._ac(req, timeout=TIMEOUT_S * 2) as resp:
                status = resp.status
                raw = resp.read(MAX_HTML_BYTES + 1)
            if len(raw) > MAX_HTML_BYTES:
                raise FedlexHatasi("Fedlex file larger than %d bytes refused" % MAX_HTML_BYTES)
        except urllib.error.HTTPError as exc:
            status = exc.code
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            raise FedlexHatasi("Fedlex file store answered HTTP %d" % exc.code, status=exc.code) from None
        except (urllib.error.URLError, OSError) as exc:
            raise FedlexHatasi("Fedlex file store unreachable: %s" % type(exc).__name__) from None
        finally:
            gate.cik(status, retry_after)
        html = raw.decode("utf-8", "replace")
        with _KILIT:
            _HTML_CACHE[url] = html
            while len(_HTML_CACHE) > 4:
                _HTML_CACHE.pop(next(iter(_HTML_CACHE)))
        return html


_HTML_CACHE: Dict[str, str] = {}


def choose_version(rows: List[Dict[str, str]], on: str) -> Optional[Dict[str, str]]:
    """The consolidation in force on ``on``: the latest dateApplicability not after it.

    Fedlex also lists announced future consolidations (2027-07-01 for the OR on 2026-12-13); taking the newest
    one would quote a text that is not yet law (Turkish rule: in force means published and applicable).
    """
    ok = [r for r in rows if re.match(r"^\d{4}-\d{2}-\d{2}$", r.get("d", "")) and r["d"] <= on and r.get("url")]
    if not ok:
        return None
    ok.sort(key=lambda r: (r["d"], r["url"]))
    return ok[-1]


_TAG = re.compile(r"<[^>]+>")


def article_text(html: str, art: str):
    """Text and heading of ``<article id="art_N">`` in a Fedlex HTML file; footnotes left out."""
    ids = ["art_%s" % art]
    m = re.match(r"^(\d+)([a-z]+)$", art)
    if m:
        ids.append("art_%s_%s" % m.groups())
    start = -1
    for i in ids:
        start = html.find('<article id="%s"' % i)
        if start >= 0:
            break
    if start < 0:
        return "", None
    end = html.find("<article id=", start + 10)
    chunk = html[start:end if end > 0 else start + 200000]
    chunk = re.sub(r'(?s)<div class="footnotes">.*?</div>', " ", chunk)
    chunk = re.sub(r"(?s)<sup><a [^>]*>.*?</a></sup>", "", chunk)
    hm = re.search(r"(?s)<h6[^>]*>(.*?)</h6>", chunk)
    heading = None
    if hm:
        heading = " ".join(htmllib.unescape(_TAG.sub(" ", hm.group(1))).split()) or None
        chunk = chunk[:hm.start()] + chunk[hm.end():]
    chunk = re.sub(r"(?i)<sup>(.*?)</sup>", r"\n\1 ", chunk)
    chunk = re.sub(r"(?i)</p>|<br\s*/?>", "\n", chunk)
    text = htmllib.unescape(_TAG.sub(" ", chunk)).replace("\xa0", " ")
    lines = [" ".join(x.split()) for x in text.split("\n")]
    return "\n".join(x for x in lines if x).strip(), heading


def web_url(eli: str, lang: str = "de", date: str = "") -> str:
    """The public page of an ELI on www.fedlex.admin.ch (the data host redirects there for browsers)."""
    path = eli.split("fedlex.data.admin.ch/", 1)[-1].strip("/")
    return "%s/%s%s/%s" % (WEB, path, ("/" + date) if date else "", lang)


def _version(ca: str, date: str, lang: str) -> Dict[str, str]:
    compact = date.replace("-", "")
    return {"date": date, "eli": "%s/%s" % (ca, compact), "url": web_url(ca, lang, compact)}


def citation(sr: str, title: str, short: str, eli: str) -> str:
    """Built only from Fedlex's own fields: SR number, title, abbreviation, ELI."""
    parts = []
    if sr:
        parts.append("SR %s" % sr)
    if title:
        parts.append(title + (" (%s)" % short if short and ("(%s)" % short) not in title
                              and (", %s)" % short) not in title else ""))
    parts.append(eli)
    return ", ".join(parts)
