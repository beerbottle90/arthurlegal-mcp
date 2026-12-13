"""OpenCaseLaw (https://opencaselaw.ch) REST API: Swiss court decisions and statute article search (T115).

Why this source: the Federal Supreme Court's own site (www.bger.ch, search.bger.ch) answers automated requests
with a security wall (Incapsula; observed 2026-12-07 and again from the Fly server on 2026-12-13), which Arthur
does not pass. OpenCaseLaw publishes the decisions of the federal and cantonal courts as open data (CC0, code
MIT) with a keyless REST API. It is NOT the official publication: every result keeps the court's own link
(``source_url``) and says so in three languages (``kaynak_notu``). Statute article search here finds the article;
its official text is read from Fedlex with ``ch_get_article``.

Endpoints pinned from https://mcp.opencaselaw.ch/api/openapi.json (read 2026-12-13): ``GET /decisions``,
``GET /decisions/{id}``, ``GET /laws/search``. One request per tool call, through the shared source limit.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Optional

from fedlex import TIMEOUT_S, UA, FedlexHatasi, sinir, sinir_al

HOST = "mcp.opencaselaw.ch"
API = "https://%s/api" % HOST
MAX_BYTES = 4_000_000
_ID = re.compile(r"^[A-Za-z0-9_.\-/]{3,80}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

KAYNAK_NOTU = {
    "tr": "Kaynak OpenCaseLaw (açık veri, CC0): mahkemenin resmî yayını değil, kararların açık kopyası. "
          "Atıftan önce `source_url` ile mahkemenin kendi sayfasına bakın.",
    "az": "Mənbə OpenCaseLaw (açıq məlumat, CC0): məhkəmənin rəsmi nəşri deyil, qərarların açıq surətidir. "
          "İstinaddan əvvəl `source_url` ilə məhkəmənin öz səhifəsinə baxın.",
    "en": "Source: OpenCaseLaw (open data, CC0), not the court's official publication but an open copy of its "
          "decisions. Check the court's own page at `source_url` before citing.",
}
UYARI_DILLER = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.bger.ch/",
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: https://www.bger.ch/",
    "en": "WARNING: data could not be retrieved, please verify: https://www.bger.ch/",
}

_DECISION_FIELDS = ("decision_id", "court", "court_name", "canton", "chamber", "docket_number", "decision_date",
                    "language", "title", "regeste", "legal_area", "statutes", "citation_string_de",
                    "citation_string_fr", "citation_string_it", "source_url", "canonical_url")


class OpenCaseLawClient:
    def __init__(self, opener: Optional[Callable[..., Any]] = None):
        self._ac = opener or urllib.request.urlopen

    def _get(self, path: str, params: Dict[str, Any]) -> Any:
        q = {k: v for k, v in params.items() if v not in (None, "")}
        url = API + path + (("?" + urllib.parse.urlencode(q)) if q else "")
        gate = sinir_al(HOST)
        try:
            gate.gir()
        except sinir.SinirDoldu as exc:
            raise FedlexHatasi(sinir.mesaj(HOST, exc.neden, exc.bekle_s), "UPSTREAM_RATE_LIMIT") from None
        status, retry_after = 0, None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with self._ac(req, timeout=TIMEOUT_S) as resp:
                status = resp.status
                raw = resp.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise FedlexHatasi("OpenCaseLaw answer larger than %d bytes refused" % MAX_BYTES)
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            status = exc.code
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            kod = "NOT_FOUND" if exc.code == 404 else "UPSTREAM_UNAVAILABLE"
            raise FedlexHatasi("OpenCaseLaw answered HTTP %d" % exc.code, kod, exc.code) from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise FedlexHatasi("OpenCaseLaw unreachable: %s" % type(exc).__name__) from None
        finally:
            gate.cik(status, retry_after)

    # -- statutes ------------------------------------------------------------ #
    def search_articles(self, query: str, language: str = "", limit: int = 10) -> Dict[str, Any]:
        q = " ".join((query or "").split())[:300]
        if not q:
            raise FedlexHatasi("query is empty", "BAD_REQUEST")
        lang = (language or "").lower()
        if lang and lang not in ("de", "fr", "it"):
            raise FedlexHatasi("language must be de, fr or it", "BAD_REQUEST")
        limit = max(1, min(int(limit or 10), 25))
        data = self._get("/laws/search", {"q": q, "jurisdiction": "federal", "language": lang, "limit": limit})
        items = []
        for r in (data or {}).get("results") or []:
            items.append({
                "sr_number": r.get("sr_number"),
                "abbreviation": r.get("abbreviation"),
                "title": r.get("title"),
                "article": r.get("article_num"),
                "heading": r.get("heading"),
                "snippet": (r.get("snippet") or "").replace(">>>", "").replace("<<<", ""),
                "next_step": {"tool": "ch_get_article",
                              "arguments": {"sr_number": r.get("sr_number"), "article": r.get("article_num")}},
            })
        out: Dict[str, Any] = {"query": q, "returned": len(items), "results": items,
                               "source": "OpenCaseLaw statute search (%s/laws/search)" % API,
                               "text_note": "Snippets only. Read the official article with ch_get_article "
                                            "(Fedlex, version in force today) before quoting it."}
        if not items:
            out["note"] = "No article matched. Use two or three German (or French, Italian) legal terms."
        return out

    # -- case law ------------------------------------------------------------ #
    def search_decisions(self, query: str, court: str = "", language: str = "", date_from: str = "",
                         date_to: str = "", leading_only: bool = False, limit: int = 10) -> Dict[str, Any]:
        q = " ".join((query or "").split())[:500]
        if not q:
            raise FedlexHatasi("query is empty", "BAD_REQUEST")
        for d in (date_from, date_to):
            if d and not _DATE.match(d):
                raise FedlexHatasi("dates must be YYYY-MM-DD", "BAD_REQUEST")
        if court and not re.match(r"^[a-z0-9_]{2,40}$", court):
            raise FedlexHatasi("court must be a code such as bger, bvger, zh_obergericht", "BAD_REQUEST")
        limit = max(1, min(int(limit or 10), 25))
        data = self._get("/decisions", {
            "q": q, "court": court, "language": (language or "").lower(), "date_from": date_from,
            "date_to": date_to, "marked_for_publication": "true" if leading_only else "",
            "limit": limit, "fields": "full", "include_pinpoint": "false"})
        items = []
        for r in (data or {}).get("results") or []:
            it = {k: r.get(k) for k in _DECISION_FIELDS if r.get(k) not in (None, "", "None")}
            it["snippet"] = (r.get("snippet") or "")[:400] or None
            items.append(it)
        return {"query": q, "total": (data or {}).get("total"), "returned": len(items), "results": items,
                "source": "OpenCaseLaw (%s/decisions)" % API, "kaynak_notu": dict(KAYNAK_NOTU)}

    def get_decision(self, decision_id: str, max_chars: int = 60000) -> Dict[str, Any]:
        did = (decision_id or "").strip()
        if not _ID.match(did) or ".." in did:
            raise FedlexHatasi("decision_id must look like bger_4A_399_2018 or 4A_399/2018", "BAD_REQUEST")
        max_chars = max(2000, min(int(max_chars or 60000), 200000))
        r = self._get("/decisions/" + urllib.parse.quote(did, safe=""), {"full_text": "true"})
        text = r.get("full_text") or ""
        out = {k: r.get(k) for k in _DECISION_FIELDS if r.get(k) not in (None, "", "None")}
        out.update({"found": bool(text), "text": text[:max_chars], "text_chars": len(text),
                    "truncated": len(text) > max_chars,
                    "ecli": r.get("canonical_key") if str(r.get("canonical_key", "")).startswith("ECLI:") else None,
                    "source": "OpenCaseLaw (%s/decisions/{id})" % API, "kaynak_notu": dict(KAYNAK_NOTU)})
        return out
