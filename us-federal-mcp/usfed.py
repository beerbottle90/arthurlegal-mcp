"""United States federal regulation from two official APIs of the Office of the Federal Register: the Federal
Register (rules, proposed rules, notices, presidential documents) and the eCFR (the Code of Federal Regulations
as amended). No key, no account.

What is read and what is not (T090, observed 2026-12-07):

* ``www.federalregister.gov/api/v1/documents.json`` and ``/api/v1/documents/<number>.json`` answer JSON without a
  key. The full text pages (``/documents/full_text/...``) answered automated requests with a "Request Access" page;
  they are not read. The answer links the official document page and the govinfo PDF.
* ``www.ecfr.gov/api/search/v1/results`` and ``/api/versioner/v1/versions/title-N.json`` answer JSON without a key.
  ``robots.txt`` closes ``/api/versioner/v1/full/`` and ``/api/renderer/v1/content/`` (the text); they are not read.
* govinfo and Congress.gov ask for an api.data.gov key: not used (no key is entered for Arthur).

Every request goes through the shared source limit (``arthur-tr-hukuk-mcp/sinir.py``): at least 2 s between
requests, one at a time, a daily cap, Retry-After on 429 and 503, a 5 minute pause after 3 failures in a row.
"""

from __future__ import annotations

import html
import importlib.util
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

__version__ = "0.1.0"

HERE = os.path.dirname(os.path.abspath(__file__))
FR_HOST = "www.federalregister.gov"
ECFR_HOST = "www.ecfr.gov"
FR_API = "https://%s/api/v1" % FR_HOST
ECFR_API = "https://%s/api" % ECFR_HOST
UA = "Arthur/1.0 (arthurlegal-mcp us-federal; +https://github.com/beerbottle90/arthurlegal-mcp)"
MAX_BYTES = 3_000_000
TIMEOUT_S = 30.0

SINIRLAR: Dict[str, Dict[str, Any]] = {
    FR_HOST: {"aralik_s": 2.0, "gunluk": 500,
              "gerekce": "Federal Register API: one request per tool call, low volume; no published limit"},
    ECFR_HOST: {"aralik_s": 2.0, "gunluk": 500,
                "gerekce": "eCFR API: one request per tool call, low volume; no published limit"},
}

FR_TYPES = {"rule": "RULE", "proposed_rule": "PRORULE", "notice": "NOTICE", "presidential_document": "PRESDOCU"}
FR_FIELDS = ("title", "document_number", "citation", "type", "publication_date", "effective_on", "agencies",
             "abstract", "html_url", "pdf_url", "cfr_references")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DOCNO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{3,30}$")
_SECTION = re.compile(r"^[0-9A-Za-z]{1,10}(\.[0-9A-Za-z-]{1,20})?$")
_PART = re.compile(r"^[0-9A-Za-z]{1,10}$")
_TAG = re.compile(r"<[^>]+>")

UYARI_DILLER = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: %s",
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: %s",
    "en": "WARNING: data could not be retrieved, please verify: %s",
}
FR_METIN_NOTU = {
    "tr": "Tam metin bu araçta yok: Federal Register'ın tam metin sayfaları otomatik isteklere erişim talebi "
          "sayfası döndürüyor. Metni resmî belge sayfasından ya da govinfo PDF'inden okuyun.",
    "az": "Tam mətn bu alətdə yoxdur: Federal Register tam mətn səhifələri avtomatik sorğulara giriş tələbi "
          "səhifəsi qaytarır. Mətni rəsmi sənəd səhifəsindən və ya govinfo PDF faylından oxuyun.",
    "en": "The full text is not served here: Federal Register full text pages answer automated requests with an "
          "access request page. Read the text on the official document page or in the govinfo PDF.",
}
ECFR_NOTU = {
    "tr": "eCFR, CFR'nin değişikliklerle güncel derlemesidir. Metin bu araçta yok (robots.txt): bağlantıdan okuyun; "
          "atıftan önce sürüm tarihine ve sonraki Federal Register değişikliklerine bakın.",
    "az": "eCFR CFR'in dəyişikliklərlə yenilənmiş toplusudur. Mətn bu alətdə yoxdur (robots.txt): keçiddən oxuyun; "
          "istinad etməzdən əvvəl versiya tarixinə və sonrakı Federal Register dəyişikliklərinə baxın.",
    "en": "The eCFR is the CFR compiled with its amendments. The text is not served here (robots.txt): read it at "
          "the link; before citing, check the version date and later Federal Register amendments.",
}


class UsHatasi(Exception):
    def __init__(self, mesaj: str, kod: str = "UPSTREAM_UNAVAILABLE", status: int = 0, host: str = ""):
        super().__init__(mesaj)
        self.kod, self.status, self.host = kod, status, host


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


def _text(value: Any) -> str:
    return " ".join(html.unescape(_TAG.sub("", str(value or ""))).split())


# --------------------------------------------------------------------------- #
# Client
# --------------------------------------------------------------------------- #
class UsClient:
    def __init__(self, opener: Optional[Callable[..., Any]] = None):
        self._ac = opener or urllib.request.urlopen

    def get_json(self, url: str) -> Tuple[int, Any]:
        host = urllib.parse.urlsplit(url).hostname or ""
        if host not in SINIRLAR:
            raise UsHatasi("host outside this backend refused", host=host)
        gate = sinir_al(host)
        try:
            gate.gir()
        except sinir.SinirDoldu as exc:
            raise UsHatasi(sinir.mesaj(host, exc.neden, exc.bekle_s), "UPSTREAM_RATE_LIMIT", host=host) from None
        status, retry_after = 0, None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with self._ac(req, timeout=TIMEOUT_S) as resp:
                status = resp.status
                raw = resp.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise UsHatasi("answer larger than %d bytes refused" % MAX_BYTES, host=host)
            return status, json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            status = exc.code
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            if exc.code == 404:
                return 404, None
            raise UsHatasi("%s answered HTTP %d" % (host, exc.code), status=exc.code, host=host) from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise UsHatasi("%s unreachable: %s" % (host, type(exc).__name__), host=host) from None
        finally:
            # 404 is an answer, not a failure of the source: it does not count towards the 3 in a row.
            gate.cik(200 if status == 404 else status, retry_after)

    # -- Federal Register -------------------------------------------------- #
    def search_federal_register(self, query: str, document_type: str = "", date_from: str = "",
                                date_to: str = "", limit: int = 10) -> Dict[str, Any]:
        q = " ".join((query or "").split())[:200]
        if not q:
            raise UsHatasi("query is empty", "BAD_REQUEST")
        limit = max(1, min(int(limit or 10), 20))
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
               "source": "Federal Register API (%s)" % FR_API}
        if not items:
            out["note"] = "No Federal Register document matched. Try other words or drop the filters."
        return out

    def get_federal_register_document(self, document_number: str) -> Dict[str, Any]:
        dn = (document_number or "").strip()
        if not _DOCNO.match(dn):
            raise UsHatasi("document_number looks like 2026-23762", "BAD_REQUEST")
        status, d = self.get_json("%s/documents/%s.json" % (FR_API, urllib.parse.quote(dn)))
        if status == 404 or not d:
            return {"found": False, "document_number": dn,
                    "note": "The Federal Register has no document with this number.",
                    "source": "Federal Register API (%s)" % FR_API}
        out = fr_item(d, full=True)
        out["found"] = True
        out["text"] = None
        out["metin_notu"] = dict(FR_METIN_NOTU)
        out["source"] = "Federal Register API (%s)" % FR_API
        return out

    # -- eCFR -------------------------------------------------------------- #
    def search_cfr(self, query: str, title: Any = None, limit: int = 10) -> Dict[str, Any]:
        q = " ".join((query or "").split())[:200]
        if not q:
            raise UsHatasi("query is empty", "BAD_REQUEST")
        limit = max(1, min(int(limit or 10), 20))
        params = [("query", q), ("per_page", str(limit)), ("page", "1")]
        if title not in (None, ""):
            t = _title(title)
            params.append(("hierarchy[title]", str(t)))
        _, data = self.get_json("%s/search/v1/results?%s" % (ECFR_API, urllib.parse.urlencode(params)))
        data = data or {}
        items = [cfr_item(r) for r in data.get("results") or []]
        out = {"query": q, "total": (data.get("meta") or {}).get("total_count"), "returned": len(items),
               "results": items, "ecfr_notu": dict(ECFR_NOTU), "source": "eCFR API (%s)" % ECFR_API}
        if not items:
            out["note"] = "No CFR section matched. Try other words, or drop the title filter."
        return out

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
                "text": None, "ecfr_notu": dict(ECFR_NOTU), "source": "eCFR API (%s)" % ECFR_API}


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
