"""Shared pieces of the institution adapters added in T055.

Kamu Denetçiliği, TİHEK, TBB Disiplin, RTÜK, Reklam Kurulu and Sayıştay share three rules:

* one client per institution, at most one request every two seconds (``istemci``), the open client name
  ``net.ACIK_UA`` and requests only to the institution's own domains;
* an upstream that cannot be read is reported with ``error_code`` and ``unavailable``, never as an empty
  result list, together with the UYARI line and the address to check by hand (``erisilemez``);
* a citation is built only from the fields the institution publishes; a missing field stays out of the
  citation instead of being filled in (``kunye``).

Not a source module: it is not listed in ``sources.MODULES``.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from net import ACIK_UA, Http, HttpError, TokenBucket
from textx import HAS_PYPDF, excerpt, pdf_to_text, tr_fold

# The UYARI line of AL's rule: a source that cannot be read is said so, with the address to check by hand.
UYARI = "UYARI: veri çekilemedi, teyidiniz gerekli: %s"

# One request every two seconds per institution; a caller waits up to 30 s for its turn.
ARALIK_SN = 2.0


def istemci(base: str, domains: Iterable[str] = (), accept: str = "text/html,application/json,*/*",
            timeout: float = 45.0, intermediates: str = "") -> Http:
    return Http(base, {"User-Agent": ACIK_UA, "Accept": accept},
                bucket=TokenBucket(capacity=1, refill_s=ARALIK_SN, max_wait=30.0),
                allowed_domains=list(domains), timeout=timeout, intermediates=intermediates)


class Onbellek:
    """A whole published list (one page or one JSON file) kept for ``sure`` seconds.

    The second wave's sources (T062) publish their full list in one response; a search reads that list
    once and filters it here instead of sending one request per search."""

    def __init__(self, yukle: Callable[[], Any], sure: float = 3600.0) -> None:
        self._yukle = yukle
        self._sure = sure
        self._deger: Any = None
        self._zaman = 0.0
        self._kilit = threading.Lock()

    def al(self) -> Any:
        with self._kilit:
            if self._deger is None or time.monotonic() - self._zaman > self._sure:
                self._deger = self._yukle()
                self._zaman = time.monotonic()
            return self._deger

    def temizle(self) -> None:
        with self._kilit:
            self._deger = None

    def varsa(self) -> Any:
        """The list if it is already held and fresh, else None; never sends a request (T070)."""
        with self._kilit:
            if self._deger is None or time.monotonic() - self._zaman > self._sure:
                return None
            return self._deger


def liste_suz(kayitlar: Sequence[Dict[str, Any]], q: str, alanlar: Sequence[str]) -> List[Dict[str, Any]]:
    """Records whose given fields hold every word of ``q`` (Turkish letters folded), most hits first.

    No query: the list as published (newest first is the caller's order)."""
    kelimeler = [tr_fold(k) for k in q.split() if k.strip()]
    if not kelimeler:
        return list(kayitlar)
    puanli: List[Tuple[int, int, Dict[str, Any]]] = []
    for sira, k in enumerate(kayitlar):
        metin = tr_fold(" ".join(str(k.get(a) or "") for a in alanlar))
        if all(w in metin for w in kelimeler):
            puanli.append((-sum(metin.count(w) for w in kelimeler), sira, k))
    puanli.sort(key=lambda x: (x[0], x[1]))
    return [k for _, _, k in puanli]


def ozet(metin: str, q: str, genislik: int = 220) -> str:
    kelime = q.split()[0] if q.split() else ""
    return excerpt(metin or "", kelime, genislik)


def pdf_oku(http: Http, yol: str, url: str, kurum: str) -> Any:
    """``(text, page count)`` of a PDF on the institution's own site, or the error dict to return."""
    if not HAS_PYPDF:
        return {"error": "Bu sunucuda PDF okuyucu (pypdf) yok.", "error_code": "PDF_READER_MISSING",
                "unavailable": True, "source_url": url}
    try:
        govde, _, _ = http.get(yol, headers={"Accept": "application/pdf,*/*"})
    except HttpError as exc:
        return erisilemez(kurum, exc, url)
    if not govde.startswith(b"%PDF"):
        return yapi_degisti(kurum, url)
    metin, sayfa = pdf_to_text(govde)
    if len(metin.strip()) < 200:
        return {"error": "%s belgesinin PDF'inde metin katmanı yok (taranmış belge); sunucu OCR yapmaz." % kurum,
                "error_code": "SCANNED_PDF", "unavailable": True, "source_url": url, "uyari": UYARI % url}
    return metin, sayfa


def liste_tara(index, kurum: str, adaylar: Sequence[Dict[str, Any]], kayit_yap: Callable[[Dict[str, Any]], Any],
               limit: int, log: Callable[[str], None]) -> Dict[str, Any]:
    """Shared crawl loop of the list sources: candidates the index does not hold yet, in list order (newest
    first), at most ``limit`` downloads per run. ``kayit_yap(aday)`` returns the record to upsert, or None
    when the document cannot be read (logged, retried next run)."""
    yeni = okunamayan = 0
    for aday in adaylar:
        if getattr(index, "exists", lambda r: False)(aday["ref"]):
            continue
        if limit and yeni + okunamayan >= limit:
            break
        try:
            kayit = kayit_yap(aday)
        except HttpError as exc:
            log("%s: %s failed: %s" % (kurum, aday["ref"], exc))
            okunamayan += 1
            continue
        if not kayit:
            okunamayan += 1
            log("%s: %s metin çıkmadı" % (kurum, aday["ref"]))
            continue
        index.upsert(kayit)
        yeni += 1
    return {"indexed": yeni, "okunamayan": okunamayan, "listede": len(adaylar)}


def erisilemez(kurum: str, exc: Exception, url: str) -> Dict[str, Any]:
    """The institution could not be read: never an empty result list, always the UYARI line and the address."""
    durum = getattr(exc, "status", 0)
    kod = "UPSTREAM_RATE_LIMIT" if durum == 429 else "UPSTREAM_UNAVAILABLE"
    return {"error": "%s kaynağına erişilemedi: %s" % (kurum, str(exc)[:300]), "error_code": kod,
            "unavailable": True, "retry": True, "retry_after_s": 60, "source_url": url, "uyari": UYARI % url}


def gecersiz(mesaj: str) -> Dict[str, Any]:
    return {"error": mesaj, "error_code": "INVALID_ARGUMENT", "retry": False}


def yapi_degisti(kurum: str, url: str) -> Dict[str, Any]:
    """The page answered but held nothing the adapter recognises: reported, not passed off as 'no decision'."""
    return {"error": "%s sayfası beklenen biçimde değil (sayfa yapısı değişmiş olabilir)." % kurum,
            "error_code": "UPSTREAM_FORMAT", "unavailable": True, "retry": False, "source_url": url,
            "uyari": UYARI % url}


def kunye(*parcalar: Optional[str]) -> str:
    """Joins the citation parts that exist; an empty part is left out, never guessed."""
    return ", ".join(p.strip() for p in parcalar if p and p.strip())


_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_TR = re.compile(r"^(\d{1,2})[./](\d{1,2})[./](\d{4})")


def tr_tarih(deger: str) -> str:
    """``2026-11-26T16:16:42`` or ``27.8.2026`` → ``26.11.2026`` / ``27.08.2026``; anything else unchanged."""
    deger = (deger or "").strip()
    m = _ISO.match(deger)
    if m:
        return "%s.%s.%s" % (m.group(3), m.group(2), m.group(1))
    m = _TR.match(deger)
    if m:
        return "%02d.%02d.%s" % (int(m.group(1)), int(m.group(2)), m.group(3))
    return deger


def gun_ay_yil(iso: str) -> str:
    """``2026-01-31`` → ``31/01/2026`` (the form date fields of several institutions)."""
    m = _ISO.match((iso or "").strip())
    return "%s/%s/%s" % (m.group(3), m.group(2), m.group(1)) if m else ""


def sayi(deger: Any, varsayilan: int, en_az: int = 1, en_cok: int = 50) -> int:
    try:
        n = int(deger)
    except (TypeError, ValueError):
        n = varsayilan
    return max(en_az, min(n, en_cok))


__all__ = ["UYARI", "ARALIK_SN", "istemci", "erisilemez", "gecersiz", "yapi_degisti", "kunye", "tr_tarih",
           "gun_ay_yil", "sayi", "HttpError", "Onbellek", "liste_suz", "ozet", "pdf_oku", "liste_tara"]
