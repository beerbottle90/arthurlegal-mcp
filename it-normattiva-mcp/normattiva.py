"""Normattiva (İtalya) API Open Data istemcisi: canlı, anahtarsız, tek istek (T088).

Kaynak: Istituto Poligrafico e Zecca dello Stato (IPZS), "Specifiche API Open Data" (rev. 09/01/2025) ve aynı
portalın yayımladığı ``openapi-bff-opendata.json`` (OpenAPI 3.0.1). Uçlar o belgelerden alındı; yanıt alanları
07.12.2026 canlı yanıtlarıyla teyit edildi (``tests/fixtures``). Lisans: portal, 1 Ocak 2026'dan beri CC BY 4.0.

Kullanılan uçlar (hepsi POST, JSON):
  ricerca/semplice           serbest metin araması (sayfalı)
  atto/dettaglio-atto-urn    URN ile tek madde (URN dilbilgisi kılavuzdaki gibi; madde verilmezse ilk madde)

``atto/dettaglio-atto`` (kodla getirme) 07.12.2026'da kılavuzdaki örnek gövdeyle de "Errore generico" (500) verdi;
kullanılmıyor. Kodla bulunan bir atto için portal bağlantısı (``source_url``) her zaman verilir.
"""

from __future__ import annotations

import re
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
_URN = re.compile(r"^urn:nir:[a-z.]+:[a-z.]+:[0-9]{4}(-[0-9]{2}-[0-9]{2})?;[0-9a-z]+"
                  r"(~art[0-9]+[a-z]*|:[0-9]+~art[0-9]+[a-z]*)?(@originale|!vig=[0-9]{4}-[0-9]{2}-[0-9]{2})?$")
_KOD = re.compile(r"\s*\(\s*[0-9]{2}[A-Z][0-9]{5}\s*\)\s*$")


def portal_baglantisi(data_gu: str, codice: str) -> str:
    return "%satto/caricaDettaglioAtto?atto.dataPubblicazioneGazzetta=%s&atto.codiceRedazionale=%s" % (
        PORTAL, data_gu, codice)


def urn_baglantisi(urn: str) -> str:
    return PORTAL + "uri-res/N2Ls?" + urn


def urn_dogru(urn: str) -> bool:
    return bool(_URN.match(urn or ""))


def urn_kur(tur: str, tarih: str, numara: str, madde: Optional[str] = None,
            vigenza: Optional[str] = None, originale: bool = False) -> str:
    urn = "urn:nir:stato:%s:%s;%s" % (tur, tarih, str(numara).strip().lower())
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
    veri = ck.json_al("POST", API + "ricerca/semplice", izinli=IZINLI, govde=govde)
    if not isinstance(veri, dict) or not isinstance(veri.get("listaAtti", []), list):
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "Normattiva yanıtının biçimi beklenen gibi değil", API)
    sonuclar = [kayit(a) for a in (veri.get("listaAtti") or [])]
    return {"results": sonuclar, "total": veri.get("numeroAttiTrovati"), "page": veri.get("paginaCorrente") or sayfa,
            "pages": veri.get("numeroPagine")}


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
    veri = ck.json_al("POST", API + "atto/dettaglio-atto-urn", izinli=IZINLI, govde={"urn": urn})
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
