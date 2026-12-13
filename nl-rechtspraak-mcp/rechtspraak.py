"""Clients for the two Dutch legal sources — standard library only.

T115 (2026-12-13): search with the question now goes to ``CaseSearchClient`` (the courts' own full-text search on
uitspraken.rechtspraak.nl) and ``WettenClient`` (text search on wetten.overheid.nl, article text from the BWB
XML), both at the end of this file. What follows describes the two original clients, which stay: decisions by
ECLI, and the BWB title lookup that finds the version valid on a day.

``RechtspraakClient`` — case law (data.rechtspraak.nl Open Data)
---------------------------------------------------------------
3,751,381 published decisions, free, no auth, every one carrying an ECLI. And
**no free-text search whatsoever**.

That is not an oversight in this client; it is the API. Worse, it *silently
ignores* parameters it does not know, so a query looks like it worked:

    ?max=1                              -> 3,751,381   (baseline)
    ?keyword=energie                    -> 3,751,381   (ignored)
    ?q=energie                          -> 3,751,381   (ignored)
    ?text=energie                       -> 3,751,381   (ignored)
    ?subject=...#bestuursrecht          -> 1,562,145   (a real filter)

A caller who passed ``q=`` and got a full page of results would reasonably think
they had searched. They had not. This client therefore accepts only parameters
verified to filter, and search is served from the local index built by
``crawl.py``.

``KoopClient`` — legislation (KOOP SRU: BWB + publications repository)
-----------------------------------------------------------------------
The opposite situation: real upstream search, no local index needed. KOOP runs
two SRU services and they answer different questions:

- **BWB** (zoekservice.overheid.nl, ``x-connection=BWB``) is the consolidated
  law behind wetten.overheid.nl: one record per *version* of a regulation,
  searched by title or abbreviation. This is the default. Without a validity
  date it returns every historical version (Burgerlijk Wetboek Boek 6 has 66),
  so the client always asks for the version valid on one day.
- **The publications repository** (repository.overheid.nl, SRU 2.0) holds the
  official gazettes and parliamentary papers, with real CQL full-text search
  (``energiewet`` -> 1,961 records). It is the wrong default for "find the
  law": ``Burgerlijk Wetboek Boek 6`` there returns 228 records led by three
  Staatscourant notices on "Consignatie van gelden" (verified 2026-10-09).
"""

from __future__ import annotations

import datetime as _dt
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
import xml.etree.ElementTree as ET
from collections import OrderedDict
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

__version__ = "2.0.0"

HERE = os.path.dirname(os.path.abspath(__file__))
RECHTSPRAAK = "https://data.rechtspraak.nl"
UITSPRAKEN = "https://uitspraken.rechtspraak.nl"
KOOP_SRU = "https://repository.overheid.nl/sru"
KOOP_BWB_SRU = "https://zoekservice.overheid.nl/sru/Search"
WETTEN = "https://wetten.overheid.nl"
UA = ("Arthur/1.0 (arthurlegal-mcp nl-rechtspraak %s; "
      "+https://github.com/beerbottle90/arthurlegal-mcp)" % __version__)

# T115 (2026-12-13): every request goes through the shared source limit (arthur-tr-hukuk-mcp/sinir.py): at least
# 2 s between requests per host, a daily cap, Retry-After honoured, a stop after repeated errors. None of these
# hosts publishes a limit. wetten.overheid.nl gets 3 s: its robots.txt calls the search result pages heavy and
# asks Bingbot for 10 s between pages (robots.txt itself is recorded, not obeyed as a rule: A140, 13.12.2026).
SINIRLAR: Dict[str, Dict[str, Any]] = {
    "uitspraken.rechtspraak.nl": {"aralik_s": 2.0, "gunluk": 800,
                                  "gerekce": "Rechtspraak search (the site's own /api/zoek): one request per search"},
    "data.rechtspraak.nl": {"aralik_s": 2.0, "gunluk": 800,
                            "gerekce": "Rechtspraak Open Data: one decision per request"},
    "wetten.overheid.nl": {"aralik_s": 3.0, "gunluk": 400,
                           "gerekce": "wetten.overheid.nl text search: one to five result pages per tool call"},
    "zoekservice.overheid.nl": {"aralik_s": 2.0, "gunluk": 800,
                                "gerekce": "KOOP SRU (BWB): one request per title lookup"},
    "repository.officiele-overheidspublicaties.nl": {"aralik_s": 2.0, "gunluk": 300,
                                                     "gerekce": "BWB XML of one regulation version, cached"},
    "repository.overheid.nl": {"aralik_s": 2.0, "gunluk": 400,
                               "gerekce": "KOOP SRU 2.0, official publications"},
}
RELAX_MAX = 4          # a text search with no hit is retried with one word left out, at most this many times

UYARI_DILLER = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: %s",
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: %s",
    "en": "WARNING: data could not be retrieved, please verify: %s",
}


def uyari(url: str) -> Dict[str, str]:
    return {k: v % url for k, v in UYARI_DILLER.items()}

ATOM = "{http://www.w3.org/2005/Atom}"
DCTERMS = "{http://purl.org/dc/terms/}"
PSI = "{http://psi.rechtspraak.nl/}"
SRU = "{http://docs.oasis-open.org/ns/search-ws/sruResponse}"
SRW = "{http://www.loc.gov/zing/srw/}"        # SRU 1.2, which BWB still speaks
GZD = "{http://standaarden.overheid.nl/sru}"
OWMS = "{http://standaarden.overheid.nl/owms/terms/}"
BWB = "{http://standaarden.overheid.nl/bwb/terms/}"
SRU_DIAGNOSTICS = ("{http://docs.oasis-open.org/ns/search-ws/diagnostic}",
                   "{http://www.loc.gov/zing/srw/diagnostic/}")

ECLI_RE = re.compile(r"^ECLI:NL:[A-Z]+:\d{4}:[A-Z0-9.]+$", re.IGNORECASE)
BWB_ID_RE = re.compile(r"^BWBR\d{7}$", re.IGNORECASE)
# Atom titles read "ECLI:NL:HR:2026:919, Hoge Raad, 12-06-2026, 24/04627"; the
# content record writes the same as "ECLI:NL:HR:2026:919 Hoge Raad , 12-06-2026 / ...".
TITLE_COURT_RE = re.compile(r"^ECLI:\S+?[,\s]\s*(.+?)\s*,\s*\d{2}-\d{2}-\d{4}")

# Parameters data.rechtspraak.nl actually honours. Anything else is dropped with
# a warning rather than passed through to be silently ignored upstream.
HONOURED = {"max", "from", "type", "date", "subject", "creator", "return", "replaces", "modified"}


class NlError(Exception):
    """An upstream failure worth explaining to the caller."""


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


def bugun() -> str:
    """Today in Amsterdam (CET; the hour of summer time does not move the date for this use)."""
    return _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=1))).strftime("%Y-%m-%d")


def _gecit(host: str, fn: Callable[[], Any]) -> Any:
    """Run one request through the host's limit; the status and Retry-After go back to it."""
    gate = sinir_al(host)
    try:
        gate.gir()
    except sinir.SinirDoldu as exc:
        raise NlError(sinir.mesaj(host, exc.neden, exc.bekle_s)) from None
    status, retry_after = 0, None
    try:
        out = fn()
        status = 200
        return out
    except urllib.error.HTTPError as exc:
        status = exc.code
        retry_after = exc.headers.get("Retry-After") if exc.headers else None
        raise
    finally:
        gate.cik(status, retry_after)


def _open(req: urllib.request.Request, url: str, timeout: int) -> bytes:
    host = urllib.parse.urlsplit(url).hostname or ""

    def _ac() -> bytes:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    try:
        if host in SINIRLAR:
            return _gecit(host, _ac)
        return _ac()
    except urllib.error.HTTPError as exc:
        raise NlError("HTTP %s from %s" % (exc.code, url)) from exc
    except urllib.error.URLError as exc:
        raise NlError("Could not reach %s: %s" % (url, exc.reason)) from exc


def _fetch(url: str, timeout: int = 90) -> str:
    req = urllib.request.Request(url, method="GET")
    req.add_header("User-Agent", UA)
    return _open(req, url, timeout).decode("utf-8", "replace")


def _post_json(url: str, body: Dict[str, Any], timeout: int = 60) -> Dict[str, Any]:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST")
    req.add_header("User-Agent", UA)
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    raw = _open(req, url, timeout)
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise NlError("Rechtspraak search returned unparseable JSON: %s" % exc) from exc


def _plain(xml_text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", xml_text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def court_from_title(title: str) -> str:
    """The court named in a Rechtspraak title, or "" when the title has another shape.

    Search entries carry no separate court field, but every title names it. The
    summary crawl used to store nothing, so this is also how rows indexed
    before that fix get their court back without a re-crawl.
    """
    m = TITLE_COURT_RE.match((title or "").strip())
    return m.group(1).strip() if m else ""


class RechtspraakClient:
    """Dutch case law. Structured filters only — see the module docstring."""

    def search(self, max_results: int = 100, offset: int = 0, date: str = "",
               date_to: str = "", subject: str = "", creator: str = "",
               doc_type: str = "", modified_since: str = "") -> Dict[str, Any]:
        params: List[tuple] = [("max", max(1, min(int(max_results), 1000)))]
        if offset:
            params.append(("from", int(offset)))
        # A range is expressed as the `date` parameter given twice.
        if date:
            params.append(("date", date))
        if date_to:
            params.append(("date", date_to))
        if subject:
            params.append(("subject", subject))
        if creator:
            params.append(("creator", creator))
        if doc_type:
            params.append(("type", doc_type))
        if modified_since:
            params.append(("modified", modified_since))
        url = "%s/uitspraken/zoeken?%s" % (RECHTSPRAAK, urllib.parse.urlencode(params))
        raw = _fetch(url)
        try:
            root = ET.fromstring(raw.encode("utf-8"))
        except ET.ParseError as exc:
            raise NlError("Rechtspraak returned unparseable Atom: %s" % exc) from exc
        subtitle = root.findtext(ATOM + "subtitle") or ""
        m = re.search(r"(\d+)", subtitle)
        total = int(m.group(1)) if m else 0
        results = []
        for entry in root.findall(ATOM + "entry"):
            ecli = (entry.findtext(ATOM + "id") or "").strip()
            title = (entry.findtext(ATOM + "title") or "").strip()
            results.append({
                "ecli": ecli,
                "title": title,
                "court": court_from_title(title),
                "summary": (entry.findtext(ATOM + "summary") or "").strip(),
                "updated": (entry.findtext(ATOM + "updated") or "").strip(),
                "url": "https://uitspraken.rechtspraak.nl/details?id=%s" % ecli,
                "citation": ecli,
            })
        return {"total_matching_filters": total, "returned": len(results),
                "request_url": url, "results": results}

    def get_decision(self, ecli: str, max_chars: int = 60000) -> Dict[str, Any]:
        ecli = (ecli or "").strip()
        if not ECLI_RE.match(ecli):
            raise NlError(
                "Malformed ECLI %r — expected e.g. ECLI:NL:HR:2024:1. Never "
                "construct an ECLI; copy it from a search result." % ecli
            )
        raw = _fetch("%s/uitspraken/content?id=%s" % (RECHTSPRAAK, urllib.parse.quote(ecli)))
        try:
            root = ET.fromstring(raw.encode("utf-8"))
        except ET.ParseError as exc:
            raise NlError("Rechtspraak returned unparseable XML for %s: %s" % (ecli, exc)) from exc

        def dc(tag: str) -> str:
            el = root.find(".//" + DCTERMS + tag)
            return "".join(el.itertext()).strip() if el is not None else ""

        # The judgment body is <uitspraak>; an AG opinion is <conclusie>.
        body_el = root.find(".//{*}uitspraak")
        kind = "uitspraak"
        if body_el is None:
            body_el = root.find(".//{*}conclusie")
            kind = "conclusie" if body_el is not None else "unknown"
        body = _plain(ET.tostring(body_el, encoding="unicode")) if body_el is not None else ""
        # dcterms:abstract is only a pointer ("../../rs:inhoudsindicatie"); the
        # official summary itself is the <inhoudsindicatie> element.
        summary_el = root.find(".//{*}inhoudsindicatie")
        summary = (_plain(ET.tostring(summary_el, encoding="unicode"))
                   if summary_el is not None else "")

        docket = root.findtext(".//" + PSI + "zaaknummer") or ""
        out: Dict[str, Any] = {
            "ecli": ecli,
            "citation": ecli,
            "court": dc("creator"),
            "date": dc("date"),
            "issued": dc("issued"),
            "docket": docket.strip(),
            "type": dc("type"),
            "procedure": (root.findtext(".//" + PSI + "procedure") or "").strip(),
            "subject": dc("subject"),
            "language": dc("language") or "nl",
            "abstract": summary or dc("abstract"),
            "document_kind": kind,
            "url": "https://uitspraken.rechtspraak.nl/details?id=%s" % ecli,
            "length_chars": len(body),
            "text": body[:max_chars],
        }
        if len(body) > max_chars:
            out["truncated"] = "Truncated at %d of %d characters." % (max_chars, len(body))
        if not body:
            out["warning"] = (
                "No judgment body published for this ECLI — Rechtspraak publishes "
                "metadata for many more decisions than it publishes texts."
            )
        return out

    def vocabulary(self, which: str = "Rechtsgebieden") -> List[Dict[str, str]]:
        """Controlled values for the `subject` / `creator` filters."""
        if which not in ("Rechtsgebieden", "Instanties", "Proceduresoorten"):
            raise NlError("which must be Rechtsgebieden, Instanties or Proceduresoorten")
        raw = _fetch("%s/Waardelijst/%s" % (RECHTSPRAAK, which))
        try:
            root = ET.fromstring(raw.encode("utf-8"))
        except ET.ParseError as exc:
            raise NlError("Unparseable value list: %s" % exc) from exc
        out = []
        for node in list(root):
            ident = node.findtext("Identifier") or node.findtext("{*}Identifier") or ""
            name = node.findtext("Naam") or node.findtext("{*}Naam") or ""
            if ident or name:
                out.append({"identifier": ident.strip(), "name": name.strip()})
        return out

    def iter_days(self, date_from: str, date_to: str) -> Iterator[str]:
        start = _dt.date.fromisoformat(date_from)
        end = _dt.date.fromisoformat(date_to)
        while start <= end:
            yield start.isoformat()
            start += _dt.timedelta(days=1)


def _sru_root(url: str) -> ET.Element:
    """Fetch an SRU response; a diagnostic is an error, never an empty result."""
    raw = _fetch(url)
    try:
        root = ET.fromstring(raw.encode("utf-8"))
    except ET.ParseError as exc:
        raise NlError("KOOP returned unparseable SRU XML: %s" % exc) from exc
    for ns in SRU_DIAGNOSTICS:
        diag = root.find(".//" + ns + "message")
        if diag is not None:
            details = (root.findtext(".//" + ns + "details") or "").strip()
            raise NlError("KOOP SRU diagnostic: %s%s" % (
                "".join(diag.itertext()), " (%s)" % details if details else ""))
    return root


def _text(node: ET.Element, path: str) -> str:
    el = node.find(path)
    return "".join(el.itertext()).strip() if el is not None else ""


class KoopClient:
    """Dutch legislation via KOOP SRU — see the module docstring for the two sources."""

    SOURCES = ("consolidated", "official_publications")

    def search(self, query: str, start: int = 1, limit: int = 20,
               source: str = "consolidated", as_of: str = "") -> Dict[str, Any]:
        if not query.strip():
            raise NlError("query is required")
        if source == "consolidated":
            return self._search_bwb(query, start, limit, as_of)
        if source == "official_publications":
            return self._search_publications(query, start, limit)
        raise NlError("source must be one of: %s" % ", ".join(self.SOURCES))

    def _search_bwb(self, query: str, start: int, limit: int, as_of: str) -> Dict[str, Any]:
        day = (as_of or _dt.date.today().isoformat()).strip()
        try:
            _dt.date.fromisoformat(day)
        except ValueError:
            raise NlError("as_of must be a date as YYYY-MM-DD, got %r" % as_of) from None
        # Inside a quoted CQL term only the quote and the escape character matter.
        terms = " ".join(re.sub(r'["\\]', " ", query).split())
        if BWB_ID_RE.match(terms):
            clause = 'dcterms.identifier = "%s"' % terms.upper()
        else:
            # All title words, or the official abbreviation ("Awb", "Sr").
            clause = ('(overheidbwb.titel all "%s" or overheidbwb.afkorting = "%s")'
                      % (terms, terms))
        # One version per regulation: the one valid on `day`. Without this BWB
        # returns every historical version as a separate record.
        cql = '%s and overheidbwb.geldigheidsdatum = "%s"' % (clause, day)
        params = {
            "x-connection": "BWB", "operation": "searchRetrieve", "version": "1.2",
            "query": cql, "startRecord": max(1, int(start)),
            "maximumRecords": max(1, min(int(limit), 100)),
        }
        url = "%s?%s" % (KOOP_BWB_SRU, urllib.parse.urlencode(params))
        root = _sru_root(url)
        total = int(root.findtext(SRW + "numberOfRecords") or 0)
        results: List[Dict[str, Any]] = []
        seen = set()
        for rec in root.iter(SRW + "record"):
            ident = _text(rec, ".//" + DCTERMS + "identifier").upper()
            if not ident or ident in seen:
                continue
            seen.add(ident)
            title = _text(rec, ".//" + DCTERMS + "title")
            valid_from = _text(rec, ".//" + BWB + "geldigheidsperiode_startdatum")
            valid_to = _text(rec, ".//" + BWB + "geldigheidsperiode_einddatum")
            results.append({
                "identifier": ident,
                "title": title,
                "type": _text(rec, ".//" + DCTERMS + "type"),
                "authority": _text(rec, ".//" + OWMS + "authority"),
                "date": valid_from,
                # Validity of the returned version, not of the regulation.
                "valid_from": valid_from,
                "valid_to": "" if valid_to.startswith("9999") else valid_to,
                "legal_areas": ["".join(el.itertext()).strip()
                                for el in rec.iter(BWB + "rechtsgebied")],
                # Permanent address: always resolves to the version in force.
                "url": "%s/%s" % (WETTEN, ident),
                "version_url": "%s/%s/%s" % (WETTEN, ident, valid_from) if valid_from else "",
                "xml_url": _text(rec, ".//" + BWB + "locatie_toestand"),
                "citation": "%s (%s)" % (title, ident),
            })
        # BWB already tends to rank the exact title first; make sure of it.
        wanted = terms.lower()
        results.sort(key=lambda r: r["title"].lower() != wanted)
        return {"source": "consolidated", "total": total, "returned": len(results),
                "as_of": day, "request_url": url, "results": results}

    def _search_publications(self, query: str, start: int, limit: int) -> Dict[str, Any]:
        # CQL: quote the phrase so spaces do not become separate clauses.
        cql = 'cql.textAndIndexes="%s"' % query.replace('"', "")
        params = {
            "operation": "searchRetrieve", "version": "2.0", "query": cql,
            "startRecord": max(1, int(start)),
            "maximumRecords": max(1, min(int(limit), 100)),
        }
        url = "%s?%s" % (KOOP_SRU, urllib.parse.urlencode(params))
        root = _sru_root(url)
        total = int(root.findtext(SRU + "numberOfRecords") or 0)
        results = []
        for rec in root.findall(".//" + SRU + "record"):
            def dcv(tag: str) -> str:
                return _text(rec, ".//" + DCTERMS + tag)
            ident = dcv("identifier")
            # The publication's own page (officielebekendmakingen.nl). These
            # are not consolidated law and have no wetten.overheid.nl address.
            url_el = rec.find(".//" + GZD + "preferredUrl")
            if url_el is None:
                url_el = rec.find(".//" + GZD + "itemUrl")
            results.append({
                "identifier": ident,
                "title": dcv("title"),
                "type": dcv("type"),
                "date": dcv("modified") or dcv("issued") or dcv("date"),
                "authority": dcv("creator") or dcv("publisher"),
                "url": "".join(url_el.itertext()).strip() if url_el is not None else "",
                "citation": "%s (%s)" % (dcv("title"), ident) if ident else dcv("title"),
            })
        return {"source": "official_publications", "total": total,
                "returned": len(results), "request_url": url, "results": results}


# --------------------------------------------------------------------------- #
# T115 (2026-12-13), 2nd round: search with the lawyer's question
# --------------------------------------------------------------------------- #
# Case law. uitspraken.rechtspraak.nl, the courts' own search site, answers a POST to /api/zoek with JSON: free text
# over every field, ranked by relevance, with court, date and judgment/opinion filters (robots.txt disallows only
# /api/pdfdownload). The request shape is the site's own (frontend main.js, 0.157.0, read 2026-12-13): court types
# are "Spirit.Npi.Ecli.Domain.Type*" nodes at level 1; judgment vs. Advocate-General opinion is a Contentsoort node
# (NodeType 7, "uitspraak" / "conclusie"); a date range goes in Advanced.UitspraakdatumRange as DD-MM-YYYY.
COURTS = {
    "hr": ("Spirit.Npi.Ecli.Domain.TypeHr", "Hoge Raad (and its Procureur-Generaal's opinions)"),
    "rvs": ("Spirit.Npi.Ecli.Domain.TypeRvS", "Raad van State"),
    "crvb": ("Spirit.Npi.Ecli.Domain.TypeCRvB", "Centrale Raad van Beroep"),
    "cbb": ("Spirit.Npi.Ecli.Domain.TypeCBb", "College van Beroep voor het bedrijfsleven"),
    "gerechtshof": ("Spirit.Npi.Ecli.Domain.Gerechtshof", "courts of appeal (Gerechtshoven)"),
    "rechtbank": ("Spirit.Npi.Ecli.Domain.Rechtbank", "district courts (Rechtbanken)"),
}
SORTS = {"relevance": "Relevance", "newest": "UitspraakDatumDesc", "oldest": "UitspraakDatumAsc"}
KINDS = ("judgments", "opinions", "all")


def _nl_date(value: str, name: str) -> str:
    value = (value or "").strip()
    try:
        return _dt.date.fromisoformat(value).strftime("%d-%m-%Y")
    except ValueError:
        raise NlError("%s must be a date as YYYY-MM-DD, got %r" % (name, value)) from None


def _iso(value: str) -> str:
    m = re.match(r"^(\d{2})-(\d{2})-(\d{4})$", (value or "").strip())
    return "%s-%s-%s" % (m.group(3), m.group(2), m.group(1)) if m else (value or "")


class CaseSearchClient:
    """Free-text search over Dutch case law, live, ranked by the court site's own relevance."""

    def search(self, query: str, court: str = "", kind: str = "judgments", sort: str = "relevance",
               date_from: str = "", date_to: str = "", limit: int = 10, start: int = 0) -> Dict[str, Any]:
        query = " ".join((query or "").split())
        if not query:
            raise NlError("query is required")
        if court and court not in COURTS:
            raise NlError("court must be one of: %s" % ", ".join(sorted(COURTS)))
        if kind not in KINDS:
            raise NlError("kind must be one of: %s" % ", ".join(KINDS))
        if sort not in SORTS:
            raise NlError("sort must be one of: %s" % ", ".join(SORTS))
        limit = max(1, min(int(limit), 50))
        advanced: Dict[str, Any] = {"PublicatieStatus": "AlleenGepubliceerd"}
        if date_from or date_to:
            advanced["UitspraakdatumRange"] = {
                "From": _nl_date(date_from or "1900-01-01", "date_from"),
                "To": _nl_date(date_to or bugun(), "date_to")}
        body = {
            "StartRow": max(0, int(start)), "PageSize": limit,
            "ShouldReturnHighlights": False, "ShouldCountFacets": False,
            "SortOrder": SORTS[sort],
            "SearchTerms": [{"Term": query, "Field": "AlleVelden"}],
            "Contentsoorten": ([] if kind == "all" else
                               [{"NodeType": 7, "Identifier": "uitspraak" if kind == "judgments" else "conclusie",
                                 "level": 1}]),
            "Rechtsgebieden": [],
            "Instanties": [{"NodeType": 1, "Identifier": COURTS[court][0], "level": 1}] if court else [],
            "DatumPublicatie": [], "DatumUitspraak": [], "Proceduresoorten": [],
            "Advanced": advanced, "CorrelationId": "arthur",
        }
        data = _post_json(UITSPRAKEN + "/api/zoek", body)
        results: List[Dict[str, Any]] = []
        for r in data.get("Results") or []:
            ecli = (r.get("TitelEmphasis") or "").strip()
            if not ECLI_RE.match(ecli) or r.get("IsInactief"):
                continue
            title = (r.get("Titel") or "").strip()
            kind_r = (r.get("GerechtelijkProductType") or "").strip()
            results.append({
                "ecli": ecli,
                "citation": ecli,
                "court": title.split(",")[0].strip(),
                "date": _iso(r.get("Uitspraakdatum") or ""),
                "docket": title.split(",")[-1].strip() if title.count(",") >= 2 else "",
                "document_kind": kind_r,
                "summary": " ".join((r.get("Tekstfragment") or "").split()),
                "legal_areas": list(r.get("Rechtsgebieden") or []),
                "procedure": list(r.get("Proceduresoorten") or []),
                "related": [{"relation": (x.get("RelatieOmschrijving") or "").strip(" :"),
                             "ecli": (x.get("LinkTekst") or "").strip(),
                             "note": (x.get("Postfix") or "").strip(" ,")}
                            for x in (r.get("RelatieVerwijzingen") or []) if x.get("LinkTekst")],
                "url": "%s/details?id=%s" % (UITSPRAKEN, ecli),
            })
        return {"total": int(data.get("ResultCount") or 0), "returned": len(results), "sort": sort,
                "court": COURTS[court][1] if court else "all courts", "kind": kind, "results": results,
                "source_url": "%s/" % UITSPRAKEN}


# Legislation. wetten.overheid.nl searches the text of consolidated law ("tekst"): every regulation valid on a date
# with the articles where the words occur. It does not rank: results come by kind (Wetten, AMvB, ministeriële
# regelingen) and then by title. So the exact phrase is asked first (tekstf=1, the statute's own words find the
# provision: "dringend eigen gebruik" -> BW Boek 7 art. 274 among eight regulations), then all words (tekstf=0,
# 187 regulations for the same words), then one word left out at a time. Only Wetten, AMvB and ministeriële
# regelingen (rs 2,3,4), the form's default.
_HIT_RE = re.compile(r'<li><input type="hidden" class="data-id" value="(BWBR\d{7})/([0-9-]+)/(\d+)">.*?'
                     r'class="result--title">(.*?)</a>(.*?)</li>\s*(?=<li><input type="hidden" class="data-id"|</ul>)',
                     re.S)
_PART_RE = re.compile(r'<input type="checkbox" value="(BWBR\d{7}/[0-9-]+/\d+(/[^"]*)?)" name="regelingOnderdeel">'
                      r'\s*([^<(]*)', re.S)
_COUNT_RE = re.compile(r"([0-9.]+)\s+resultaten gevonden")
_H2_RE = re.compile(r"<h2>([^<]+)</h2>")


def _parse_hits(page: str) -> Tuple[int, List[Dict[str, Any]]]:
    m = _COUNT_RE.search(page)
    total = int(m.group(1).replace(".", "")) if m else 0
    kinds = [(h.start(), html.unescape(h.group(1)).strip()) for h in _H2_RE.finditer(page)]
    out: List[Dict[str, Any]] = []
    for hit in _HIT_RE.finditer(page):
        kind = ""
        for pos, name in kinds:
            if pos < hit.start():
                kind = name
        bwb, version, sub, title, rest = hit.groups()
        title = " ".join(html.unescape(re.sub(r"<[^>]+>", "", title)).split())
        parts = []
        for p in _PART_RE.finditer(rest):
            path = (p.group(2) or "").strip("/")
            label = " ".join(html.unescape(p.group(3)).split())
            if path:
                parts.append({"label": label, "path": path})
        out.append({"bwb_id": bwb, "version": version, "title": title, "kind": kind, "parts": parts})
    return total, out


def _article_no(label: str) -> str:
    m = re.match(r"^(?:Artikel|Art\.?)\s+(\S+)", label or "", re.I)
    return m.group(1) if m else ""


class WettenClient:
    """Consolidated Dutch law: text search on wetten.overheid.nl, provision text from the official BWB XML."""

    CACHE = 4            # BWB XML files kept in memory (BW Boek 7 is 5.8 MB)

    def __init__(self) -> None:
        self._xml: "OrderedDict[str, ET.Element]" = OrderedDict()
        self._lock = threading.Lock()

    # ---- search -------------------------------------------------------------
    def _search_once(self, words: str, phrase: bool, day: str, count: int) -> Tuple[int, List[Dict[str, Any]], str]:
        d = _dt.date.fromisoformat(day).strftime("%d-%m-%Y")
        url = ("%s/zoeken/zoekresultaat/rs/2,3,4/titelf/1/tekst/%s/tekstf/%d/d/%s/dx/0/page/1/count/%d/s/2"
               % (WETTEN, urllib.parse.quote(words, safe=""), 1 if phrase else 0, d, count))
        total, hits = _parse_hits(_fetch(url))
        return total, hits, url

    def search_text(self, query: str, as_of: str = "", limit: int = 10) -> Dict[str, Any]:
        words = [w for w in re.sub(r'["\\/]', " ", query or "").split() if w]
        if not words:
            raise NlError("query is required")
        day = (as_of or bugun()).strip()
        try:
            _dt.date.fromisoformat(day)
        except ValueError:
            raise NlError("as_of must be a date as YYYY-MM-DD, got %r" % as_of) from None
        limit = max(1, min(int(limit), 50))
        tried: List[Dict[str, Any]] = []
        total, hits, url, match, dropped = 0, [], "", "", []
        plan: List[Tuple[List[str], bool, str]] = []
        if len(words) > 1:
            plan.append((words, True, "phrase"))
        plan.append((words, False, "all_words"))
        for _ in range(RELAX_MAX):
            plan.append(([], False, "relaxed"))
        current = list(words)
        for ws, phrase, how in plan:
            if how == "relaxed":
                if len(current) < 2:
                    break
                # Leave out the longest remaining word first: the narrowest one, as in the Austrian client.
                drop = max(current, key=len)
                current = [w for w in current if w != drop]
                dropped.append(drop)
                ws = current
            total, hits, url = self._search_once(" ".join(ws), phrase, day, 50)
            tried.append({"words": " ".join(ws), "phrase": phrase, "regulations": total})
            if hits:
                match = how
                break
        results: List[Dict[str, Any]] = []
        for h in hits:
            for p in h["parts"] or [{"label": "", "path": ""}]:
                anchor = p["path"].replace("/", "_")
                results.append({
                    "title": h["title"], "bwb_id": h["bwb_id"], "kind": h["kind"],
                    "label": p["label"], "article": _article_no(p["label"]), "path": p["path"],
                    "version": h["version"],
                    "url": "%s/%s/%s/0%s" % (WETTEN, h["bwb_id"], h["version"], "#" + anchor if anchor else ""),
                    "citation": ("%s, %s (%s)" % (h["title"], p["label"].lower() if p["label"] else "", h["bwb_id"])
                                 ).replace(",  (", " (").replace(", (", " ("),
                })
                if len(results) >= limit:
                    break
            if len(results) >= limit:
                break
        out: Dict[str, Any] = {
            "in_force_on": day, "match": match or "none", "regulations": total, "returned": len(results),
            "results": results, "tried": tried, "search_url": url, "source_url": WETTEN + "/",
            "order": ("wetten.overheid.nl does not rank: by kind (Wetten, AMvB, ministeriële regelingen), then title. "
                      "An exact phrase match is the strongest signal; read the provision with get_provision."),
        }
        if dropped:
            out["relaxed"] = {"dropped": dropped,
                              "note": "No regulation contained every word; these words were left out."}
        return out

    # ---- provision text -----------------------------------------------------
    def _version(self, act: str, day: str) -> Dict[str, Any]:
        found = KoopClient()._search_bwb(act, 1, 10, day)
        if not found["results"]:
            raise NlError("No regulation valid on %s matches %r (BWB title, abbreviation or BWBR id)." % (day, act))
        return found["results"][0] | {"candidates": [r["title"] + " (" + r["identifier"] + ")"
                                                     for r in found["results"][1:5]]}

    def _root(self, xml_url: str) -> ET.Element:
        with self._lock:
            if xml_url in self._xml:
                self._xml.move_to_end(xml_url)
                return self._xml[xml_url]
        raw = _fetch(xml_url, timeout=120)
        try:
            root = ET.fromstring(raw.encode("utf-8"))
        except ET.ParseError as exc:
            raise NlError("BWB XML could not be parsed (%s): %s" % (xml_url, exc)) from exc
        with self._lock:
            self._xml[xml_url] = root
            while len(self._xml) > self.CACHE:
                self._xml.popitem(last=False)
        return root

    def get_provision(self, act: str, article: str = "", path: str = "", as_of: str = "") -> Dict[str, Any]:
        act = (act or "").strip()
        article = " ".join((article or "").replace("Artikel", "").replace("artikel", "").replace("art.", "").split())
        path = (path or "").strip().strip("/")
        if path and re.match(r"^BWBR\d{7}/", path):          # a search result's path carries its BWBR id
            act = act or path.split("/")[0]
            path = "/".join(path.split("/")[3:]) if re.match(r"^BWBR\d{7}/[0-9-]+/\d+", path) else path
        if not act:
            raise NlError("act is required: a BWBR id (from search_legislation), a title or an abbreviation")
        if not article and not path:
            raise NlError("article (e.g. '274', '3:40') or path (from search_legislation) is required")
        day = (as_of or bugun()).strip()
        try:
            _dt.date.fromisoformat(day)
        except ValueError:
            raise NlError("as_of must be a date as YYYY-MM-DD, got %r" % as_of) from None
        reg = self._version(act, day)
        xml_url = reg.get("xml_url") or ""
        if not xml_url:
            raise NlError("BWB gave no XML address for %s on %s." % (reg["identifier"], day))
        root = self._root(xml_url)
        wanted = {article.lower()}
        if ":" in article:                         # "7:274" for a BW book: the book file numbers it 274
            wanted.add(article.split(":", 1)[1].lower())
        matches = []
        for el in root.iter("artikel"):
            vpath = (el.get("bwb-ng-variabel-deel") or "").strip("/")
            nr = (el.findtext("kop/nr") or "").strip().lower()
            if (path and vpath == path) or (not path and nr in wanted):
                matches.append(el)
        if not matches:
            raise NlError("%s (%s, version %s) has no article %r. Search with search_legislation and pass the "
                          "result's path." % (reg["title"], reg["identifier"], reg["valid_from"], article or path))
        # A number can repeat (a Bijlage, a repealed old article): the article in force first.
        matches.sort(key=lambda e: e.get("status") == "vervallen")
        el = matches[0]
        vpath = (el.get("bwb-ng-variabel-deel") or "").strip("/")
        label = " ".join((el.get("label") or "Artikel " + (el.findtext("kop/nr") or "")).split())
        status = el.get("status") or ""
        text = _article_text(el)
        version = reg["valid_from"]
        url = "%s/%s/%s/0#%s" % (WETTEN, reg["identifier"], version, vpath.replace("/", "_"))
        out = {
            "title": reg["title"], "bwb_id": reg["identifier"], "label": label,
            "article": (el.findtext("kop/nr") or "").strip(), "path": vpath,
            "in_force_on": day, "version": version, "version_valid_to": reg.get("valid_to") or "",
            "article_in_force_since": el.get("inwerking") or "", "amended_by": el.get("bron") or "",
            "status": status, "text": text,
            "citation": "%s, %s (%s), geldend op %s" % (reg["title"], label.lower(), reg["identifier"], day),
            "url": url, "source_url": url, "xml_url": xml_url,
            "source": "Basiswettenbestand (KOOP), the official consolidated text behind wetten.overheid.nl",
        }
        # The article found, as a one-row list (the shape the accuracy test and the other jurisdictions use).
        out["matches"] = [{k: out[k] for k in ("title", "bwb_id", "article", "label", "path", "status")}]
        if status == "vervallen":
            out["warning"] = ("This article is repealed (vervallen) in the version valid on %s: do not present it "
                              "as law in force." % day)
        if reg.get("candidates"):
            out["other_regulations"] = reg["candidates"]
        return out


_BLOCK = {"lid", "al", "li", "kop", "tussenkop", "row", "table"}
_SKIP = {"meta-data", "redactie", "noot", "aanhef"}


def _article_text(el: ET.Element) -> str:
    """Readable text of one BWB <artikel>: a line per heading, paragraph (lid), sentence block and list item."""
    lines: List[str] = []
    buf: List[str] = []

    def flush() -> None:
        s = " ".join(" ".join(buf).split())
        if s:
            lines.append(s)
        buf.clear()

    def walk(e: ET.Element) -> None:
        if e.tag in _SKIP:
            if e.tail:
                buf.append(e.tail)
            return
        block = e.tag in _BLOCK
        if block:
            flush()
        if e.text:
            buf.append(e.text)
        for c in e:
            walk(c)
        if block:
            flush()
        if e.tail:
            buf.append(e.tail)

    for c in el:
        walk(c)
    flush()
    # "1" alone on its line is the paragraph number (lidnr); join it to its first sentence.
    merged: List[str] = []
    for line in lines:
        if merged and re.fullmatch(r"\d+[a-z]?\.?|[a-z]\.", merged[-1]):
            merged[-1] = merged[-1] + " " + line
        else:
            merged.append(line)
    return "\n".join(merged)
