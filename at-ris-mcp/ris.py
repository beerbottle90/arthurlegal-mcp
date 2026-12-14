"""Client for Austria's RIS Open Government Data API — standard library only.

Three things this wrapper exists to handle, all found by testing the live API:

1. **RIS searches but does not rank.** ``Suchworte=Aktiengesetz`` returns 1,423
   genuine hits *in alphabetical order*, so the Aktiengesetz itself is not on the
   first page — the top three are "2. Wohnrechtsänderungsgesetz" and two EU
   association agreements. Every search here is reranked locally by BM25.

2. **``Kurztitel`` is silently ignored.** Passing it returns 441,066 hits — the
   entire corpus — rather than an error. A caller who trusted it would think they
   had filtered when they had not. This client never sends it.

3. **The version tuple moved.** ``v2.5`` now 404s; ``v2.6`` is current.

4. **Documents are files, not pages.** A result's ``url`` (``Dokument.wxe`` or
   ``eli/``) is the RIS web page, which answers 503 to automated clients; the
   same document is served as html/xml/rtf/pdf files under ``/Dokumente/``.
   The HTML file opens with ~4,000 characters of head and CSS, so a fetch
   returns extracted text unless the raw file is asked for (2026-10-09).

5. **Every word must match** (T115, 2026-12-13, live). ``Suchworte`` ANDs its
   words: "Eigenbedarf Kündigung" finds nothing in federal law, while the words
   the statute itself uses ("Kündigungsgrund dringend benötigt Vermieter") find
   exactly MRG § 30 and § 31. A search that finds nothing is retried once per
   word left out (at most ``RELAX_MAX`` requests) and says which word went.
   ``ODER`` between words is RIS's OR; its hits are still alphabetical.

6. **In force today by default.** Without ``Fassung.FassungVom`` RIS returns
   every historical version of a provision; this client always sends a date
   (today in Vienna unless ``as_of`` is given), so a repealed version is never
   presented as the law.

7. **Rechtssätze come first.** In the OGH corpus a keyword search returns
   *Rechtssätze* (propositions abstracted from a line of cases), not judgments.
   ``Dokumenttyp.SucheInEntscheidungstexten=true`` alone returns the judgments
   (``Dokumenttyp: Text``) only; adding ``SucheInRechtssaetzen=false`` returns
   BOTH kinds, so it is never sent, and the decision filter is applied here as
   well. Judikatur hits come newest first.

8. **Judgments carry no norm index.** ``Norm=MRG §30`` finds 594 records, but
   among judgments only two from 1983 and 1984: RIS fills ``Normen`` on
   Rechtssätze. For judgments the norm is searched in the text as the phrase
   Austrian courts write ("§ 30 MRG").

Every request goes through the shared source limit
(``arthur-tr-hukuk-mcp/sinir.py``): at least 2 s between requests per host,
a daily cap, Retry-After honoured, a stop after repeated errors.
"""

from __future__ import annotations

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
from html.parser import HTMLParser
from typing import Any, Callable, Dict, List, Optional, Tuple

__version__ = "1.1.0"

HERE = os.path.dirname(os.path.abspath(__file__))
API = "https://data.bka.gv.at/ris/api/v2.6"
OGD = "https://ogd.ris.bka.gv.at"
API_HOST = "data.bka.gv.at"
OGD_HOST = "ogd.ris.bka.gv.at"
WEB = "https://www.ris.bka.gv.at"
UA = "Arthur/1.0 (arthurlegal-mcp at-ris; +https://github.com/beerbottle90/arthurlegal-mcp)"

# host -> limit for the whole server (see sinir.py). RIS publishes no limit; kept at the institution hook pace.
SINIRLAR: Dict[str, Dict[str, Any]] = {
    API_HOST: {"aralik_s": 2.0, "gunluk": 800,
               "gerekce": "RIS OGD search API (CC BY 4.0): one to five requests per tool call; no published limit"},
    OGD_HOST: {"aralik_s": 2.0, "gunluk": 800,
               "gerekce": "RIS document files: one file per tool call; no published limit"},
}
# A search with no hit is retried with one word left out, at most this many times.
RELAX_MAX = 4

UYARI_DILLER = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: %s/" % WEB,
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: %s/" % WEB,
    "en": "WARNING: data could not be retrieved, please verify: %s/" % WEB,
}

# RIS pages in fixed sizes. Checked 2026-10-09: its PageSize enumeration is
# exactly these four; "Five", "Fifteen", "TwentyFive" and numerals all fail
# schema validation. Fewer results are a local cut (`limit` in server.py).
PAGE_SIZES = {10: "Ten", 20: "Twenty", 50: "Fifty", 100: "OneHundred"}

# Applikation -> what it actually covers. Used to validate input and to explain
# the choice to the model.
LEGISLATION_APPS = {
    "BrKons": "Bundesrecht konsolidiert — consolidated federal law (default)",
    "BgblAuth": "Bundesgesetzblatt authentisch — the authentic gazette since 2004",
    "LrKons": "Landesrecht konsolidiert — consolidated provincial law",
}
CASELAW_APPS = {
    "Justiz": "OGH (Supreme Court) and the ordinary civil/criminal courts",
    "Vwgh": "Verwaltungsgerichtshof — Supreme Administrative Court",
    "Vfgh": "Verfassungsgerichtshof — Constitutional Court",
    "Bvwg": "Bundesverwaltungsgericht — Federal Administrative Court",
    "Lvwg": "Landesverwaltungsgerichte — provincial administrative courts",
}

# A Rechtssatz lists every decision that applied it, each with a note: one OGH
# proposition found under "Schadenersatz" lists 275, and ten such hits made a
# 256,833-character answer (2026-10-09). Search results keep the first few
# decisions (where the line starts) and the latest few (that it still holds),
# with the total; the Rechtssatz document itself has the full list.
DECISIONS_FIRST = 3
DECISIONS_LATEST = 2
DOCKETS_SHOWN = 3
NOTE_CHARS = 200


def _keywords(value: Any) -> str:
    """RIS Schlagworte as one comma list; RIS often repeats the whole list twice."""
    seen: List[str] = []
    for word in re.split(r"[,\r\n]+", str(value or "")):
        word = word.strip()
        if word and word not in seen:
            seen.append(word)
    return ", ".join(seen)


def _clip(text: str, limit: int) -> str:
    # RIS notes carry inline <br/> between Beisätze.
    text = " ".join(re.sub(r"<[^>]+>", " ", str(text or "")).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


class RisError(Exception):
    """An upstream failure worth explaining to the caller."""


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


def bugun() -> str:
    """Today in Vienna (CET; the hour of summer time does not move the date for this use)."""
    return datetime.now(timezone(timedelta(hours=1))).strftime("%Y-%m-%d")


def _gecit(host: str, fn: Callable[[], Any]) -> Any:
    """Run one request through the host's limit; the status and Retry-After go back to it."""
    gate = sinir_al(host)
    try:
        gate.gir()
    except sinir.SinirDoldu as exc:
        raise RisError(sinir.mesaj(host, exc.neden, exc.bekle_s)) from None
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


def _get(url: str, timeout: int = 60) -> Dict[str, Any]:
    req = urllib.request.Request(url, method="GET")
    req.add_header("User-Agent", UA)
    req.add_header("Accept", "application/json")

    def _ac() -> bytes:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    try:
        return json.loads(_gecit(API_HOST, _ac).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise RisError(
                "RIS returned 404 for %s. Note that API v2.5 was retired — this "
                "client uses v2.6." % url
            ) from exc
        raise RisError("HTTP %s from RIS: %s" % (exc.code, url)) from exc
    except urllib.error.URLError as exc:
        raise RisError("Could not reach RIS: %s" % exc.reason) from exc
    except ValueError as exc:
        raise RisError("RIS returned unparseable JSON: %s" % exc) from exc


def _listify(value: Any) -> List[Any]:
    """RIS collapses single-element arrays into a bare object. Undo that."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _items(value: Any) -> List[str]:
    """RIS wraps repeated values as ``{"item": x}`` or ``{"item": [x, y]}``."""
    if value is None:
        return []
    if isinstance(value, dict):
        value = value.get("item")
    return [str(v) for v in _listify(value) if v not in (None, "")]


class _Text(HTMLParser):
    """Readable text from a RIS document file, HTML or XML rendition.

    Drops what is never document text: the HTML head with its script and CSS;
    the screen-reader copies RIS puts beside every § and Roman numeral
    ("Paragraph 5," next to "§ 5.", "römisch zwei c" next to "IIc"); and the
    XML rendition's running page headers and footers ("Seite 1 von 2").
    Block elements become line breaks.
    """

    SKIP = {"head", "script", "style", "kzinhalt", "fzinhalt"}
    BLOCK = {"p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr",
             "table", "ol", "ul", "absatz", "ueberschrift", "abstand"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._skip_tag = ""
        self._depth = 0
        self._spans: List[bool] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if self._depth:
            if tag == self._skip_tag:
                self._depth += 1
            return
        classes = (dict(attrs).get("class") or "").split()
        if tag in self.SKIP or "sr-only" in classes:
            self._skip_tag, self._depth = tag, 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag in ("td", "th", "tab"):
            self.parts.append(" ")
        elif tag == "span":
            # Paragraph numbers ("(1)") sit flush against their text; CSS spaces them.
            self._spans.append("Absatzzahl" in classes)

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if not self._depth:
            if tag in self.BLOCK:
                self.parts.append("\n")
            elif tag == "tab":
                self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self._depth:
            if tag == self._skip_tag:
                self._depth -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag == "span" and self._spans and self._spans.pop():
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._depth:
            self.parts.append(data)

    def text(self) -> str:
        lines = (" ".join(line.split()) for line in "".join(self.parts).splitlines())
        return "\n".join(line for line in lines if line)


def _to_text(markup: str) -> str:
    parser = _Text()
    parser.feed(markup)
    parser.close()
    return parser.text()


def _document_file(url: str, raw: bool) -> Tuple[str, str]:
    """The /Dokumente/ file behind a RIS URL, with a note when it differs.

    ``Dokument.wxe?Abfrage=X&Dokumentnummer=Y`` is served as
    ``/Dokumente/X/Y/Y.html`` (checked for Justiz, Vwgh, Vfgh, Bvwg, Lvwg and
    the decisions listed in a Rechtssatz); an ``eli/`` URL ending in a federal
    norm number (NOR...) as ``/Dokumente/Bundesnormen/NOR.../NOR....html``.
    PDF and RTF are read from the HTML rendition unless the raw file is wanted.
    """
    parts = urllib.parse.urlsplit(url)
    if parts.path.endswith("/Dokument.wxe"):
        query = urllib.parse.parse_qs(parts.query)
        app = (query.get("Abfrage") or [""])[0]
        number = (query.get("Dokumentnummer") or [""])[0]
        if re.fullmatch(r"\w+", app) and re.fullmatch(r"\w+", number):
            return ("%s/Dokumente/%s/%s/%s.html" % (OGD, app, number, number),
                    "Read from the document's HTML file; the RIS web page "
                    "refuses automated clients.")
    norm = re.search(r"/eli/.+/(NOR\d+)/?$", parts.path)
    if norm:
        number = norm.group(1)
        return ("%s/Dokumente/Bundesnormen/%s/%s.html" % (OGD, number, number),
                "Read from the norm's HTML file; the RIS web page refuses "
                "automated clients.")
    if not raw and re.search(r"\.(pdf|rtf)$", parts.path, re.IGNORECASE):
        return (re.sub(r"\.(pdf|rtf)$", ".html", url, flags=re.IGNORECASE),
                "Read from the HTML rendition of the same document; PDF and "
                "RTF are not text.")
    return url, ""


def _content_urls(data: Dict[str, Any]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    ref = (data.get("Dokumentliste") or {}).get("ContentReference") or {}
    for r in _listify(ref):
        for url in _listify((r.get("Urls") or {}).get("ContentUrl")):
            if isinstance(url, dict) and url.get("DataType"):
                out[str(url["DataType"]).lower()] = url.get("Url", "")
    return out


_SECTION = re.compile(r"^\s*(§|Art\.?|Artikel|Anl\.?|Anlage)\s*([0-9]+[a-z]?)\s*$", re.IGNORECASE)


def _section_params(section: str) -> Dict[str, str]:
    """'§ 30' -> Paragraph 30; 'Art. 7' -> Artikel 7; 'Anl. 1' -> Anlage 1 (RIS Abschnitt filter)."""
    m = _SECTION.match(section or "")
    if not m:
        return {}
    kind = m.group(1).lower()
    typ = "Paragraph" if kind == "§" else ("Artikel" if kind.startswith("art") else "Anlage")
    return {"Abschnitt.Von": m.group(2), "Abschnitt.Bis": m.group(2), "Abschnitt.Typ": typ}


_NORM = re.compile(r"^\s*(?:(?P<act1>[A-Za-zÄÖÜäöüß][\w\-]*)\s*§\s*(?P<n1>\d+[a-z]?)"
                   r"|§\s*(?P<n2>\d+[a-z]?)\s+(?P<act2>[A-Za-zÄÖÜäöüß][\w\-]*))\s*$")


def _norm_phrase(norm: str) -> str:
    """'MRG §30' or '§ 30 MRG' -> '"§ 30 MRG"', the way Austrian judgments cite; '' if not that shape."""
    m = _NORM.match(norm or "")
    if not m:
        return ""
    act = m.group("act1") or m.group("act2")
    number = m.group("n1") or m.group("n2")
    return '"§ %s %s"' % (number, act)


class RisClient:
    def _search(self, app_group: str, application: str, params: Dict[str, Any],
                page_size: int, page: int) -> Dict[str, Any]:
        size = PAGE_SIZES.get(int(page_size))
        if size is None:
            raise RisError(
                "page_size must be one of %s — the only page sizes RIS accepts. "
                "For fewer results, keep a page size and set `limit`." % sorted(PAGE_SIZES))
        query = {"Applikation": application, "DokumenteProSeite": size,
                 "Seitennummer": max(1, int(page))}
        query.update({k: v for k, v in params.items() if v})
        url = "%s/%s?%s" % (API, app_group, urllib.parse.urlencode(query))
        payload = _get(url)
        envelope = payload.get("OgdSearchResult") or {}
        if envelope.get("Error"):
            # RIS reports a rejected request inside an HTTP 200; read as a
            # result it looked like zero hits.
            error = envelope["Error"]
            message = error.get("Message") if isinstance(error, dict) else error
            raise RisError("RIS rejected the request: %s (%s)" % (message, url))
        results = envelope.get("OgdDocumentResults") or {}
        hits = results.get("Hits") or {}
        try:
            total = int(hits.get("#text", 0))
        except (TypeError, ValueError):
            total = 0
        return {"total": total, "refs": _listify(results.get("OgdDocumentReference")),
                "request_url": url}

    # -- legislation ------------------------------------------------------ #
    def search_legislation(self, terms: str = "", title: str = "",
                           application: str = "BrKons", as_of: str = "",
                           page_size: int = 20, page: int = 1,
                           section: str = "") -> Dict[str, Any]:
        """Provisions in the version in force on ``as_of`` (default: today in Vienna).

        RIS ANDs the words of ``terms``. When that finds nothing, each word is left
        out once in turn (at most ``RELAX_MAX`` requests); a hit found in more of
        those searches comes first, then the narrowest search's.
        """
        if application not in LEGISLATION_APPS:
            raise RisError("application must be one of %s" % sorted(LEGISLATION_APPS))
        terms, title = (terms or "").strip(), (title or "").strip()
        if not terms and not title:
            raise RisError("Provide `terms` (full text) or `title`.")
        as_of = (as_of or "").strip() or bugun()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", as_of):
            raise RisError("as_of must be YYYY-MM-DD.")
        base: Dict[str, Any] = {"Titel": title, "Fassung.FassungVom": as_of}
        base.update(_section_params(section))
        # Provincial law has its own endpoint; Bundesrecht rejects LrKons.
        group = "Landesrecht" if application == "LrKons" else "Bundesrecht"
        raw = self._search(group, application, dict(base, Suchworte=terms), page_size, page)
        out = {**raw, "as_of": as_of, "results": [self._norm_law(r) for r in raw["refs"]]}
        words = terms.split()
        if raw["total"] or len(words) < 2 or re.search(r"\b(ODER|UND|NICHT)\b|\"", terms):
            return out
        attempts: List[Dict[str, Any]] = []
        hits: Dict[str, Dict[str, Any]] = {}
        for i, dropped in enumerate(words[:RELAX_MAX]):
            rest = " ".join(w for j, w in enumerate(words) if j != i)
            try_raw = self._search(group, application, dict(base, Suchworte=rest), page_size, 1)
            attempts.append({"terms": rest, "dropped": dropped, "total": try_raw["total"]})
            for ref in try_raw["refs"]:
                hit = self._norm_law(ref)
                seen = hits.get(hit["id"])
                if seen is None:
                    hit["dropped_term"], hit["_found"], hit["_narrowest"] = dropped, 1, try_raw["total"]
                    hits[hit["id"]] = hit
                else:
                    seen["_found"] += 1
                    if try_raw["total"] < seen["_narrowest"]:
                        seen["_narrowest"], seen["dropped_term"] = try_raw["total"], dropped
        # A provision found with several words left out in turn holds more of the question;
        # among equals the narrowest search (fewest hits) is the most specific.
        ordered = sorted(hits.values(), key=lambda h: (-h["_found"], h["_narrowest"]))
        for h in ordered:
            h["matched_in_attempts"] = h.pop("_found")
            h.pop("_narrowest")
        out["results"] = ordered
        out["total"] = sum(a["total"] for a in attempts)
        out["relaxed"] = {
            "why": "RIS requires every word to match and found nothing for all of them together; "
                   "each search below leaves one word out.",
            "attempts": attempts,
        }
        return out

    def get_provision(self, title: str, section: str, as_of: str = "",
                      application: str = "BrKons", max_chars: int = 40000) -> Dict[str, Any]:
        """The official text of one provision in the version in force on ``as_of`` (default today)."""
        title, section = (title or "").strip(), (section or "").strip()
        if not title or not section:
            raise RisError("Provide `title` (act title or abbreviation, e.g. 'ABGB', 'MRG') and `section` "
                           "(e.g. '§ 1295', '§ 30', 'Art. 7').")
        if not _section_params(section):
            raise RisError("section must look like '§ 30', '§ 12a', 'Art. 7' or 'Anl. 1'.")
        found = self.search_legislation(title=title, section=section, application=application,
                                        as_of=as_of, page_size=10)
        hits = [h for h in found["results"] if h["section"]]
        if not hits:
            raise RisError("RIS has no %s %s in force on %s (Titel search). Check the act's title or "
                           "abbreviation with search_legislation." % (title, section, found["as_of"]))
        want = title.casefold()
        exact = [h for h in hits if want in (h["abbreviation"].casefold(), h["title"].casefold())]
        best = (exact or hits)[0]
        url = best["formats"].get("html") or best["url"]
        doc = self.fetch(url, max_chars=max_chars)
        out: Dict[str, Any] = {
            "title": best["title"],
            "abbreviation": best["abbreviation"],
            "section": best["section"],
            "as_of": found["as_of"],
            "valid_from": best["valid_from"],
            "valid_to": best["valid_to"],
            "text": doc["text"],
            "citation": "%s %s, idF gültig am %s (RIS %s)" % (
                best["abbreviation"] or best["title"], best["section"], found["as_of"], best["id"]),
            "id": best["id"],
            "url": best["url"],
            "source": "RIS (Bundeskanzleramt), %s" % (doc.get("fetched_url") or url),
        }
        if doc.get("truncated"):
            out["truncated"] = doc["truncated"]
        # Every candidate RIS returned, the one read first.
        out["matches"] = [{k: h[k] for k in ("id", "title", "abbreviation", "section", "valid_from", "valid_to")}
                          for h in [best] + [h for h in hits if h is not best]]
        others = [h for h in hits if h is not best]
        if others:
            out["other_matches"] = [{"title": h["title"], "section": h["section"], "id": h["id"]}
                                    for h in others[:5]]
        return out

    def _norm_law(self, ref: Dict[str, Any]) -> Dict[str, Any]:
        data = ref.get("Data") or {}
        meta = data.get("Metadaten") or {}
        tech = meta.get("Technisch") or {}
        gen = meta.get("Allgemein") or {}
        law = meta.get("Bundesrecht") or meta.get("Landesrecht") or {}
        sub = law.get("BrKons") or law.get("LrKons") or law.get("BgblAuth") or {}
        eli = law.get("Eli") or gen.get("DokumentUrl") or ""
        short = law.get("Kurztitel") or ""
        # Each consolidated hit is ONE provision in ONE version: "§ 1295",
        # "Art. 8", "Anl. 1". Dokumenttyp "Norm" is the act-level entry RIS
        # numbers "§ 0" — the act itself, not a paragraph to cite.
        doc_type = sub.get("Dokumenttyp", "")
        section = "" if doc_type == "Norm" else (sub.get("ArtikelParagraphAnlage") or "").strip()
        # A gazette issue (BgblAuth) is identified by its BGBl number instead.
        gazette = (sub.get("Kundmachungsorgan") or sub.get("Bgblnummer") or "").strip()
        return {
            "id": tech.get("ID", ""),
            "title": short,
            "abbreviation": (sub.get("Abkuerzung") or "").strip(),
            "section": section,
            "doc_type": doc_type,
            # Validity of this version; empty valid_to means still in force.
            "valid_from": sub.get("Inkrafttretensdatum", ""),
            "valid_to": sub.get("Ausserkrafttretensdatum", ""),
            "keywords": _keywords(sub.get("Schlagworte")),
            # RIS embeds <br/> and the enacting history in the long title.
            "long_title": (law.get("Titel") or "").replace("<br/>", " · "),
            "eli": eli,
            "url": gen.get("DokumentUrl") or eli,
            "gazette": gazette,
            "type": sub.get("Typ", ""),
            "changed": gen.get("Geaendert", ""),
            "formats": _content_urls(data),
            # Built from fields RIS returned, never invented.
            "citation": "%s%s%s (RIS %s)" % (
                short or "(untitled)",
                " " + section if section else "",
                ", " + gazette if gazette else "",
                tech.get("ID", ""),
            ),
        }

    # -- case law --------------------------------------------------------- #
    def search_caselaw(self, terms: str = "", application: str = "Justiz",
                       date_from: str = "", date_to: str = "",
                       page_size: int = 20, page: int = 1, norm: str = "", docket: str = "",
                       document_type: str = "decision") -> Dict[str, Any]:
        """Decisions newest first. ``document_type``: decision (judgments only, the default),
        rechtssatz (legal propositions only) or all."""
        if application not in CASELAW_APPS:
            raise RisError("application must be one of %s" % sorted(CASELAW_APPS))
        if document_type not in ("decision", "rechtssatz", "all"):
            raise RisError("document_type must be decision, rechtssatz or all.")
        terms, norm, docket = (terms or "").strip(), (norm or "").strip(), (docket or "").strip()
        if not (terms or norm or docket):
            raise RisError("Provide `terms`, `norm` (e.g. 'MRG §30') or `docket`.")
        params: Dict[str, Any] = {"Suchworte": terms, "Norm": norm, "Geschaeftszahl": docket}
        phrase = _norm_phrase(norm) if norm and document_type != "rechtssatz" else ""
        if phrase:
            # Judgments have no norm index (see 8 above): search the court's own phrase in the text.
            params["Norm"] = ""
            params["Suchworte"] = (terms + " " + phrase).strip()
        if document_type != "rechtssatz":
            # Without this RIS searches the Rechtssätze only.
            params["Dokumenttyp.SucheInEntscheidungstexten"] = "true"
        if date_from:
            params["Entscheidungsdatum.Von"] = date_from
        if date_to:
            params["Entscheidungsdatum.Bis"] = date_to
        raw = self._search("Judikatur", application, params, page_size, page)
        results = [self._norm_case(r, application) for r in raw["refs"]]
        out: Dict[str, Any] = {**raw}
        if phrase:
            out["norm_as_text"] = phrase
        if document_type == "decision":
            kept = [r for r in results if r["doc_type"] != "Rechtssatz"]
            out["rechtssaetze_on_page"] = len(results) - len(kept)
            results = kept
        elif document_type == "rechtssatz":
            results = [r for r in results if r["doc_type"] == "Rechtssatz"]
        out["results"] = results
        return out

    def get_decision(self, docket: str, application: str = "Justiz",
                     max_chars: int = 60000) -> Dict[str, Any]:
        """The full text of one judgment by its docket number (Geschäftszahl)."""
        docket = (docket or "").strip()
        if not docket:
            raise RisError("Provide `docket`, e.g. '3Ob171/26g' or 'Ra 2026/06/0226'.")
        found = self.search_caselaw(docket=docket, application=application, page_size=10)
        want = re.sub(r"\s+", "", docket).casefold()
        hits = [h for h in found["results"]
                if want in [re.sub(r"\s+", "", d).casefold() for d in h["docket"].split(";")]]
        if not hits:
            raise RisError("RIS has no judgment %s in %s. Search with search_caselaw first; Rechtssätze "
                           "are not judgments." % (docket, application))
        best = hits[0]
        url = best["formats"].get("html") or best["url"]
        doc = self.fetch(url, max_chars=max_chars)
        out = {**{k: best[k] for k in ("court", "docket", "date", "ecli", "norms", "citation", "url", "id")},
               "text": doc["text"],
               "source": "RIS (Bundeskanzleramt), %s" % (doc.get("fetched_url") or url)}
        if doc.get("truncated"):
            out["truncated"] = doc["truncated"]
        return out

    def _norm_case(self, ref: Dict[str, Any], application: str) -> Dict[str, Any]:
        data = ref.get("Data") or {}
        meta = data.get("Metadaten") or {}
        tech = meta.get("Technisch") or {}
        gen = meta.get("Allgemein") or {}
        jud = meta.get("Judikatur") or {}
        # Court-specific fields live in a sub-object named after the application;
        # the identifying fields sit directly on Judikatur.
        sub = jud.get(application) or {}
        if not sub:
            for key in ("Justiz", "Vwgh", "Vfgh", "Bvwg", "Lvwg"):
                if jud.get(key):
                    sub = jud[key]
                    break

        doc_type = jud.get("Dokumenttyp", "")
        court = sub.get("Gericht") or tech.get("Organ") or application
        docket = _items(jud.get("Geschaeftszahl"))
        norms = _items(jud.get("Normen"))
        decided = jud.get("Entscheidungsdatum", "")
        ecli = jud.get("EuropeanCaseLawIdentifier", "")

        out: Dict[str, Any] = {
            "id": tech.get("ID", ""),
            "court": court,
            "doc_type": doc_type,
            "docket": "; ".join(docket),
            "date": decided,
            "ecli": ecli,
            "norms": norms,
            "legal_areas": _items(sub.get("Rechtsgebiete")),
            "url": gen.get("DokumentUrl", ""),
            "formats": _content_urls(data),
        }

        if doc_type == "Rechtssatz":
            # A Rechtssatz is a legal proposition distilled from a line of cases,
            # not a judgment. Saying so matters: citing it as "the decision" would
            # misdescribe what it is, and it lists every case that applied it.
            out["rechtssatz_numbers"] = _items(sub.get("Rechtssatznummern"))
            # RIS packs every docket of the line into one string.
            all_dockets = [x.strip() for x in "; ".join(docket).split(";") if x.strip()]
            if len(all_dockets) > DOCKETS_SHOWN:
                out["docket"] = "%s … (+%d)" % ("; ".join(all_dockets[:DOCKETS_SHOWN]),
                                               len(all_dockets) - DOCKETS_SHOWN)
            decisions = []
            for d in _listify((sub.get("Entscheidungstexte") or {}).get("item")):
                if isinstance(d, dict):
                    decisions.append(
                        {
                            "docket": d.get("Geschaeftszahl", ""),
                            "court": d.get("Gericht", ""),
                            "date": d.get("Entscheidungsdatum", ""),
                            "url": d.get("DokumentUrl", ""),
                            "note": _clip(d.get("Anmerkung", ""), NOTE_CHARS),
                        }
                    )
            total = len(decisions)
            if total > DECISIONS_FIRST + DECISIONS_LATEST:
                # RIS appends each new decision, so the tail is the latest.
                decisions = decisions[:DECISIONS_FIRST] + decisions[-DECISIONS_LATEST:]
                out["decisions_omitted"] = total - len(decisions)
            out["decisions"] = decisions
            out["decisions_total"] = total
            out["note"] = (
                "Rechtssatz — a legal proposition abstracted from %d decision(s), "
                "not a single judgment. Cite the underlying decision from "
                "`decisions` when you need a judgment." % total
            )
            if total > len(decisions):
                out["note"] += (
                    " Shown: the first %d and the latest %d; the full list is in "
                    "the Rechtssatz document (fetch_document with formats.html)."
                    % (DECISIONS_FIRST, DECISIONS_LATEST))
            rs_no = out["rechtssatz_numbers"]
            out["citation"] = " ".join(
                x for x in (court, rs_no[0] if rs_no else "", ecli) if x
            ) or "%s (RIS %s)" % (court, tech.get("ID", ""))
        else:
            out["citation"] = " ".join(
                x for x in (court, "; ".join(docket), decided, ecli) if x
            ) or "%s (RIS %s)" % (court, tech.get("ID", ""))
        return out

    # -- full text -------------------------------------------------------- #
    def fetch(self, url: str, max_chars: int = 60000, raw: bool = False) -> Dict[str, Any]:
        """Fetch a RIS document: readable text by default, the file as served if ``raw``."""
        if not url.startswith(("https://ogd.ris.bka.gv.at/", "https://www.ris.bka.gv.at/")):
            # Refuse to be a generic fetcher: this server speaks for RIS only.
            raise RisError("Refusing to fetch a non-RIS URL: %s" % url)
        target, note = _document_file(url, raw)
        req = urllib.request.Request(target, method="GET")
        req.add_header("User-Agent", UA)

        def _ac() -> Tuple[str, str]:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return (resp.read().decode("utf-8", "replace"),
                        (resp.headers.get("Content-Type") or "").lower())
        host = urllib.parse.urlsplit(target).hostname or ""
        try:
            body, ctype = _gecit(OGD_HOST if host == OGD_HOST else API_HOST, _ac)
        except urllib.error.HTTPError as exc:
            if exc.code == 503 and "/Dokumente/" not in target:
                raise RisError(
                    "RIS answered 503 for %s: its web pages refuse automated "
                    "clients. Fetch one of the result's `formats` URLs (html or "
                    "xml) instead." % url) from exc
            raise RisError("HTTP %s fetching %s" % (exc.code, target)) from exc
        except urllib.error.URLError as exc:
            raise RisError("Could not reach RIS: %s" % exc.reason) from exc
        path = urllib.parse.urlsplit(target).path.lower()
        if raw:
            fmt, text = "raw", body
        elif "xml" in ctype or path.endswith(".xml"):
            fmt, text = "xml", _to_text(body)
        elif "html" in ctype or path.endswith((".html", ".htm")):
            fmt, text = "html", _to_text(body)
        else:
            fmt, text = "raw", body
        out: Dict[str, Any] = {"url": url, "format": fmt, "length_chars": len(text),
                               "text": text[:max_chars]}
        if target != url:
            out["fetched_url"] = target
        if note:
            out["note"] = note
        if len(text) > max_chars:
            out["truncated"] = "Truncated at %d of %d characters." % (max_chars, len(text))
        return out
