"""Normattiva (İtalya) API Open Data istemcisi: canlı, anahtarsız, tek istek (T088).

Kaynak: Istituto Poligrafico e Zecca dello Stato (IPZS), "Specifiche API Open Data" (rev. 09/01/2025) ve aynı
portalın yayımladığı ``openapi-bff-opendata.json`` (OpenAPI 3.0.1). Uçlar o belgelerden alındı; yanıt alanları
07.12.2026 canlı yanıtlarıyla teyit edildi (``tests/fixtures``). Lisans: portal, 1 Ocak 2026'dan beri CC BY 4.0.

Kullanılan uçlar (hepsi POST, JSON):
  ricerca/semplice           serbest metin araması (sayfalı)
  atto/dettaglio-atto-urn    URN ile tek madde (URN dilbilgisi kılavuzdaki gibi; madde verilmezse ilk madde)

``atto/dettaglio-atto`` (kodla getirme) 07.12.2026'da kılavuzdaki örnek gövdeyle de "Errore generico" (500) verdi;
kullanılmıyor. Kodla bulunan bir atto için portal bağlantısı (``source_url``) her zaman verilir.

Kanunnamelerde (Medeni Kanun, Ceza, Hukuk Usulü ...) maddeler kanunun ekindedir; URN ek numarasını taşır:
``urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043`` (T101; eksiz URN T099'da 404 verdi). Anayasa'nın URN'sinde
numara yoktur: ``urn:nir:stato:costituzione:1947-12-27~art3``.

Durma (T101, A140): 403, 409 (Poligrafico koruma sayfası, 09.12.2026'da bir GET ucunda görüldü), 429 ya da herhangi
bir yanıtta koruma sayfası gelirse kanca ``DURMA_S`` boyunca kaynağa istek göndermez; çağrılar UYARI ile döner,
yeniden deneme yoktur.
"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Any, Dict, List, Optional

import canli_kaynak as ck

API = "https://api.normattiva.it/t/normattiva.api/bff-opendata/v1/api/v1/"
IZINLI = ("api.normattiva.it",)
PORTAL = "https://www.normattiva.it/"
LISANS = "CC BY 4.0 (Normattiva, Istituto Poligrafico e Zecca dello Stato)"

# Arama süzgeci: kaynağın kendi tür kodları (facetMap.codice_tipo_provvedimento, 07.12.2026).
TUR_KODLARI = {
    "PLE": "LEGGE", "PLL": "DECRETO LEGISLATIVO", "PPR": "DECRETO DEL PRESIDENTE DELLA REPUBBLICA",
    "PDL": "DECRETO-LEGGE", "DCT": "DECRETO", "PRD": "REGIO DECRETO", "PDM": "DECRETO MINISTERIALE",
}

# URN'deki <denominazioneAtto>: yalnız devletin (``stato``) birincil işlemleri. Kılavuz ve Normattiva'nın kendi
# metinlerindeki bağlantılar bu biçimi kullanır (ör. urn:nir:stato:decreto.legge:2008-11-10;180). Öteki türlerde
# URN üretilmez; kaynağın künyesi ve portal bağlantısı verilir.
URN_TURLERI = {
    "LEGGE": "legge", "DECRETO-LEGGE": "decreto.legge", "DECRETO LEGISLATIVO": "decreto.legislativo",
    "DECRETO DEL PRESIDENTE DELLA REPUBBLICA": "decreto.del.presidente.della.repubblica",
}
_URN = re.compile(r"^urn:nir:[a-z.]+:[a-z.]+:[0-9]{4}(-[0-9]{2}-[0-9]{2})?(;[0-9a-z]+)?(:[0-9]{1,3})?"
                  r"(~art[0-9]+[a-z]*)?(@originale|!vig=[0-9]{4}-[0-9]{2}-[0-9]{2})?$")
# Parçalar: işlem (ek dahil), madde, sürüm. 'urn:...;262:2~art2043!vig=2020-01-01' -> ('urn:...;262:2', '2043', ...)
_URN_PARCA = re.compile(r"^(?P<atto>urn:nir:[a-z.]+:[a-z.]+:[0-9]{4}(?:-[0-9]{2}-[0-9]{2})?(?:;[0-9a-z]+)?)"
                        r"(?::(?P<ek>[0-9]{1,3}))?(?:~art(?P<madde>[0-9]+[a-z]*))?(?P<surum>@originale|!vig=[0-9-]{10})?$")
_KORUMA = re.compile(rb"(?i)sistemi\s+di\s+protezione|bloccat[ao]\s+dai\s+sistemi")
_HTML = re.compile(rb"(?i)^\s*(<!doctype\s+html|<html|<head|<body)")
_VERI_BASI = re.compile(rb"^(\xef\xbb\xbf)?\s*[\[{]")


# T102 G2: a short JSON error object that says the request was blocked ({"message": "... bloccata dai sistemi di
# protezione"}). Data (a list of results, an article answer, far longer than KISA_JSON bytes) never counts.
_KORUMA_KESIN = re.compile(rb'(?i)^(\xef\xbb\xbf)?\s*\{.*"(?:message|messaggio|error|errore|detail)"\s*:\s*"[^"]*'
                           rb'bloccat[ao]\s+dai\s+sistemi', re.S)
KISA_JSON = 2048


def koruma_sayfasi_mi(veri: bytes, html_yeter: bool = True) -> bool:
    """A protection page is a page, not data (T101 QA F1). A body that starts like JSON or a zip archive is the
    source's answer even when a statute in it says "sistemi di protezione civile" (Codice della protezione civile
    art. 11, 17, 18). Only a body that is neither, and is HTML or carries the block phrase, counts as one. Refusals
    by status (403, 409, 429) are handled by the caller whatever the body. ``html_yeter=False`` for an error status
    (500, 503): an HTML error page alone is an outage, not a refusal, and needs the block phrase."""
    bas = (veri or b"")[:4096]
    if not bas or bas.startswith(b"PK\x03\x04"):
        return False
    if _VERI_BASI.match(bas):
        return len(veri) <= KISA_JSON and bool(_KORUMA_KESIN.match(bas))
    return bool((html_yeter and _HTML.match(bas)) or _KORUMA.search(bas))


DURMA_S = 1800.0
_DURMA_KILIT = threading.Lock()
_durma = {"kadar": 0.0, "neden": ""}
_KOD = re.compile(r"\s*\(\s*[0-9]{2}[A-Z][0-9]{5}\s*\)\s*$")


def portal_baglantisi(data_gu: str, codice: str) -> str:
    return "%satto/caricaDettaglioAtto?atto.dataPubblicazioneGazzetta=%s&atto.codiceRedazionale=%s" % (
        PORTAL, data_gu, codice)


def urn_baglantisi(urn: str) -> str:
    return PORTAL + "uri-res/N2Ls?" + urn


def urn_dogru(urn: str) -> bool:
    return bool(_URN.match(urn or ""))


def urn_parca(urn: str) -> Optional[Dict[str, str]]:
    m = _URN_PARCA.match(urn or "")
    return {k: (v or "") for k, v in m.groupdict().items()} if m else None


def urn_kur(tur: str, tarih: str, numara: str, madde: Optional[str] = None,
            vigenza: Optional[str] = None, originale: bool = False, allegato: Optional[str] = None) -> str:
    urn = "urn:nir:stato:%s:%s;%s" % (tur, tarih, str(numara).strip().lower())
    if allegato:
        urn += ":%s" % str(allegato).strip()
    if madde:
        urn += "~art%s" % str(madde).strip().lower()
    if originale:
        urn += "@originale"
    elif vigenza:
        urn += "!vig=%s" % vigenza
    return urn


def _baslik(ham: str) -> str:
    t = " ".join((ham or "").split()).strip()
    if t.startswith("[") and t.endswith("]"):
        t = t[1:-1].strip()
    return _KOD.sub("", t).strip()


def _gun(deger: Any) -> Optional[str]:
    d = str(deger or "")
    if len(d) == 8 and d.isdigit() and d != "99999999":
        return "%s-%s-%s" % (d[:4], d[4:6], d[6:])
    return None


def ara(sorgu: str, sayfa: int = 1, adet: int = 10, sira: str = "recente",
        tur_kodu: Optional[str] = None, yil: Optional[int] = None) -> Dict[str, Any]:
    govde: Dict[str, Any] = {"testoRicerca": sorgu, "orderType": sira,
                             "paginazione": {"paginaCorrente": sayfa, "numeroElementiPerPagina": adet}}
    suzgec = {}
    if tur_kodu:
        suzgec["codice_tipo_provvedimento"] = tur_kodu
    if yil:
        suzgec["anno_provvedimento"] = str(yil)
    if suzgec:
        govde["filtriMap"] = suzgec
    veri = _json("ricerca/semplice", govde)
    if not isinstance(veri, dict) or not isinstance(veri.get("listaAtti", []), list):
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "Normattiva yanıtının biçimi beklenen gibi değil", API)
    sonuclar = [kayit(a) for a in (veri.get("listaAtti") or [])]
    return {"results": sonuclar, "total": veri.get("numeroAttiTrovati"), "page": veri.get("paginaCorrente") or sayfa,
            "pages": veri.get("numeroPagine")}


def durma_durumu() -> Dict[str, Any]:
    with _DURMA_KILIT:
        kalan = _durma["kadar"] - time.monotonic()
        return {"durdu": kalan > 0, "kalan_s": max(0, int(kalan)), "neden": _durma["neden"] if kalan > 0 else ""}


def durmayi_kaldir() -> None:
    """Testler için."""
    with _DURMA_KILIT:
        _durma.update(kadar=0.0, neden="")


def _dur(neden: str) -> None:
    with _DURMA_KILIT:
        _durma.update(kadar=time.monotonic() + DURMA_S, neden=neden[:200])


_YEREL_SINIR = re.compile(r"^UPSTREAM_RATE_LIMIT: .*? \((?P<neden>[^)]*)\); (?P<bekle>[0-9]+) sn")


def yerel_sinir(exc: Any) -> Optional[Any]:
    """T101 QA G1: the shared limiter (sinir.py) holds a request itself after three server errors in a row (5xx or
    no connection), at the daily cap, or while a Retry-After runs. canli_kaynak hands that over as HTTP 429 with the
    limiter's own message; the source sent nothing. It is not a refusal and does not pause the hook: a held request
    after 5xx is an outage, the daily cap is our own limit. None for anything else (a real 429 says 'HTTP 429')."""
    m = _YEREL_SINIR.match(exc.mesaj or "") if exc.durum == 429 else None
    if m is None:
        return None
    neden, bekle = m.group("neden"), int(m.group("bekle"))
    if "hata" in neden:
        return ck.KaynakHatasi("UPSTREAM_ERROR", "Normattiva is not answering: after repeated server errors (HTTP 5xx "
                               "or no connection) the local limiter holds every call to it for %d s; an outage of the "
                               "source, not a refusal; no request sent" % bekle, exc.url, 0)
    if "günlük" in neden:
        return ck.KaynakHatasi("UPSTREAM_RATE_LIMIT", "the local daily request cap for Normattiva is reached (%s); not "
                               "a refusal by the source; no request sent" % neden, exc.url, 0)
    if "Retry-After" in neden:
        return ck.KaynakHatasi("UPSTREAM_RATE_LIMIT", "Normattiva asked to wait (Retry-After); the local limiter holds "
                               "calls for %d s; no request sent" % bekle, exc.url, 0)
    # T102 G5: the two pacing holds are ours (one call at a time, a gap between calls), not the source's
    return ck.KaynakHatasi("UPSTREAM_RATE_LIMIT", "the local limiter paces calls to Normattiva (%s); retry in %d s; "
                           "not a refusal by the source; no request sent" % (_NEDEN_EN.get(_neden_turu(neden), neden),
                                                                           bekle), exc.url, 0)


_NEDEN_EN = {"sira": "a previous call to the source is still running",
             "aralik": "a minimum gap between calls"}


def _neden_turu(neden: str) -> str:
    return "sira" if "önceki istek" in neden else "aralik" if "istekler arası" in neden else ""


def _json(yol: str, govde: Dict[str, Any]) -> Any:
    """Kaynağa tek POST. Koruma (403, 409, 429, koruma sayfası) kancayı DURMA_S boyunca durdurur; durmuşken istek
    hiç gitmez. Yeniden deneme yok."""
    d = durma_durumu()
    if d["durdu"]:
        raise ck.KaynakHatasi("UPSTREAM_REFUSED", "Normattiva hook paused for %d s after the source refused (%s); "
                              "no request sent" % (d["kalan_s"], d["neden"]), API + yol, 0)
    try:
        _, _, veri = ck.istek("POST", API + yol, izinli=IZINLI, govde=govde)
    except ck.KaynakHatasi as exc:
        yerel = yerel_sinir(exc)
        if yerel is not None:
            raise yerel from None
        govde_ = (exc.mesaj or "").encode("utf-8", "replace")
        if exc.durum in (403, 409, 429) or koruma_sayfasi_mi(govde_, html_yeter=False):
            _dur("HTTP %d" % exc.durum)
            raise ck.KaynakHatasi("UPSTREAM_REFUSED" if exc.durum != 429 else "UPSTREAM_RATE_LIMIT",
                                  "Normattiva refused (HTTP %d); the hook stops, no retry" % exc.durum, exc.url,
                                  exc.durum) from None
        raise
    if koruma_sayfasi_mi(veri):
        _dur("protection page")
        raise ck.KaynakHatasi("UPSTREAM_REFUSED", "Normattiva answered with a protection page; the hook stops, no "
                              "retry", API + yol, 200)
    try:
        return json.loads(veri.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "kaynak JSON yerine başka bir şey döndürdü (%s)" % exc,
                              API + yol) from None


def kayit(a: Dict[str, Any]) -> Dict[str, Any]:
    """Arama satırı: künye kaynağın kendi alanlarından."""
    tur = (a.get("denominazioneAtto") or "").strip()
    numara = str(a.get("numeroProvvedimento") or a.get("numeroAtto") or "").strip()
    try:
        tarih = "%04d-%02d-%02d" % (int(a["annoProvvedimento"]), int(a["meseProvvedimento"]),
                                    int(a["giornoProvvedimento"]))
    except (KeyError, TypeError, ValueError):
        tarih = None
    gun = str(int(a["giornoProvvedimento"])) if str(a.get("giornoProvvedimento") or "").isdigit() else ""
    atif = "%s %s %s %s, n. %s" % (tur, gun, a.get("meseProvvedimentoIta") or "", a.get("annoProvvedimento") or "",
                                   numara)
    out = {
        "citation": " ".join(atif.split()),
        "title": _baslik(a.get("titoloAtto") or ""),
        "act_type": tur,
        "number": numara,
        "date": tarih,
        "gazette": {"number": a.get("numeroGU"), "date": a.get("dataGU")},
        "codice_redazionale": a.get("codiceRedazionale"),
        "last_modified": a.get("dataUltimaModifica"),
        "source_url": portal_baglantisi(a.get("dataGU") or "", a.get("codiceRedazionale") or ""),
    }
    if tur in URN_TURLERI and tarih and numara:
        out["urn"] = urn_kur(URN_TURLERI[tur], tarih, numara)
    return out


def madde_getir(urn: str) -> Dict[str, Any]:
    veri = _json("atto/dettaglio-atto-urn", {"urn": urn})
    if not isinstance(veri, dict) or not isinstance(veri.get("data") or {}, dict):
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "Normattiva yanıtının biçimi beklenen gibi değil", API)
    data = veri.get("data") or {}
    atto = data.get("atto")
    adaylar: List[Dict[str, Any]] = [_atto_ozet(x) for x in (data.get("lista") or []) if isinstance(x, dict)]
    if not atto:
        return {"found": False, "candidates": adaylar}
    metin = ck.html_metne(atto.get("articoloHtml") or "")
    return {
        "found": True,
        "title": " ".join((atto.get("titolo") or "").split()),
        "subtitle": " ".join((atto.get("sottoTitolo") or "").split()),
        "act_type": atto.get("tipoProvvedimentoDescrizione"),
        "number": atto.get("numeroProvvedimento"),
        "gazette": _gazzetta(atto),
        "article_in_force_from": _gun(atto.get("articoloDataInizioVigenza")),
        "article_in_force_to": _gun(atto.get("articoloDataFineVigenza")),
        "text": metin,
        "candidates": adaylar,
    }


def _gazzetta(a: Dict[str, Any]) -> Dict[str, Any]:
    try:
        tarih = "%04d-%02d-%02d" % (int(a["annoGU"]), int(a["meseGU"]), int(a["giornoGU"]))
    except (KeyError, TypeError, ValueError):
        tarih = None
    return {"number": a.get("numeroGU"), "date": tarih}


def _atto_ozet(a: Dict[str, Any]) -> Dict[str, Any]:
    return {"title": " ".join((a.get("titolo") or "").split()), "act_type": a.get("tipoProvvedimentoDescrizione"),
            "number": a.get("numeroProvvedimento"), "gazette": _gazzetta(a)}
