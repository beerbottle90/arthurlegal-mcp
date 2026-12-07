"""Warnings in three languages for the third wave adapters (T070).

Every warning a user sees is written in Turkish, Azerbaijani and English (AL's rule). A source keeps its own
table ``{code: {"tr", "az", "en"}}``; ``alanlar`` turns the codes that apply into the same three fields BDDK
answers with (T085): ``uyarilar`` (one entry per warning with its code), ``uyari`` (the Turkish lines joined)
and ``uyari_diller`` (the same per language). ``{0}`` in a text is the address the warning points at.

Not a source module: it is not listed in ``sources.MODULES``.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

# The UYARI line of AL's rule in the three languages; the words come from sources/normlar.py's UYARI.
VERI_CEKILEMEDI = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: {0}",
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: {0}",
    "en": "WARNING: data could not be retrieved, please verify: {0}",
}
DILLER = ("tr", "az", "en")


def alanlar(tablo: Dict[str, Dict[str, str]], kodlar: Iterable[str], adres: str = "",
            adresler: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """The three warning fields for ``kodlar`` (in the table's order), or nothing when no code applies."""
    istenen = set(kodlar)
    secilen = [k for k in tablo if k in istenen]
    if not secilen:
        return {}
    adresler = adresler or {}
    liste = [dict({d: tablo[k][d].format(adresler.get(k, adres)) for d in DILLER}, kod=k) for k in secilen]
    return {"uyarilar": liste, "uyari": " ".join(u["tr"] for u in liste),
            "uyari_diller": {d: " ".join(u[d] for u in liste) for d in DILLER}}


def ekle(out: Dict[str, Any], tablo: Dict[str, Dict[str, str]], kodlar: Iterable[str], adres: str = "",
         adresler: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Adds the warnings to an answer that may already carry some (an error's UYARI line stays first)."""
    return birlestir(out, alanlar(tablo, kodlar, adres, adresler))


def birlestir(out: Dict[str, Any], yeni: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Merges ready warning fields (``alanlar``'s result, a Source's ``uyari``) into an answer."""
    if not yeni or not yeni.get("uyarilar"):
        return out
    onceki = list(out.get("uyarilar") or [])
    gorulen = {u.get("kod") for u in onceki}
    liste = onceki + [u for u in yeni["uyarilar"] if u["kod"] not in gorulen]
    # A plain Turkish "uyari" with no "uyarilar" is an error's UYARI line (kurum_ortak.erisilemez): kept first.
    duz = out.get("uyari") if out.get("uyari") and not onceki else ""
    out["uyarilar"] = liste
    out["uyari"] = " ".join(x for x in [duz] + [u["tr"] for u in liste] if x)
    out["uyari_diller"] = {d: " ".join(u[d] for u in liste) for d in DILLER}
    return out


__all__ = ["VERI_CEKILEMEDI", "DILLER", "alanlar", "ekle", "birlestir"]
