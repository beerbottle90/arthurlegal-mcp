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
from typing import Any, Dict, Iterable, Optional

from net import ACIK_UA, Http, HttpError, TokenBucket

# The UYARI line of AL's rule: a source that cannot be read is said so, with the address to check by hand.
UYARI = "UYARI: veri çekilemedi, teyidiniz gerekli: %s"

# One request every two seconds per institution; a caller waits up to 30 s for its turn.
ARALIK_SN = 2.0


def istemci(base: str, domains: Iterable[str] = (), accept: str = "text/html,application/json,*/*",
            timeout: float = 45.0) -> Http:
    return Http(base, {"User-Agent": ACIK_UA, "Accept": accept},
                bucket=TokenBucket(capacity=1, refill_s=ARALIK_SN, max_wait=30.0),
                allowed_domains=list(domains), timeout=timeout)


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
           "gun_ay_yil", "sayi", "HttpError"]
