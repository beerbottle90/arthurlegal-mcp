"""Knesset OData (İsrail Meclisi parlamento bilgisi) istemcisi: yürürlükteki yasaların künyesi, canlı (T088).

Kaynak: https://knesset.gov.il/Odata/ParliamentInfo.svc/ (OData v3, anahtarsız). Knesset sitesi bu ucu uygulama
geliştirenlere açıkça önerir. Varlıklar ``$metadata``'dan, sorgu biçimi 07.12.2026 canlı yanıtlarına göre
sabitlendi (``tests/fixtures``): ``KNS_IsraelLaw?$filter=...&$format=json`` ve ``$expand=KNS_DocumentIsraelLaws,
KNS_LawBindings``. robots.txt (knesset.gov.il, 07.12.2026) /Odata/ yolunu kapatmaz. Koşul (Knesset sitesi kullanım
şartları): yasalar kamu malıdır; ticari olmayan kullanım, kaynak "אתר הכנסת" (Knesset sitesi) gösterilerek. Arthur
ticari değildir. Yasa sayfası (main.knesset.gov.il) robotlara doğrulama ister: araç onu açmaz, yalnız insan için
bağlantı verir. Bu kaynak yasanın metnini taşımaz; künye, yürürlük durumu ve değişiklik bağlarını verir.
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Dict, List

import canli_kaynak as ck

SVC = "https://knesset.gov.il/Odata/ParliamentInfo.svc/"
IZINLI = ("knesset.gov.il",)
SAYFA = "https://main.knesset.gov.il/Activity/Legislation/Laws/Pages/LawPrimary.aspx?lawitemid=%d"
ATIF = "אתר הכנסת (Knesset website)"
_BAG = {"מקורי": "original", "מתקן": "amending"}
_DEGISIKLIK = {"ישיר": "direct", "עקיף": "indirect"}


def _adres(varlik: str, sorgu: Dict[str, str]) -> str:
    return SVC + varlik + "?" + "&".join("%s=%s" % (k, urllib.parse.quote(v, safe=",'()")) for k, v in sorgu.items())


def _deger(url: str) -> List[Dict[str, Any]]:
    veri = ck.json_al("GET", url, izinli=IZINLI)
    if not isinstance(veri, dict) or not isinstance(veri.get("value"), list):
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "Knesset OData yanıtının biçimi beklenen gibi değil (value yok)", url)
    return veri["value"]


def _gun(deger: Any) -> Any:
    return deger[:10] if isinstance(deger, str) else None


def kayit(r: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = r.get("IsraelLawID")
    return {
        "citation": r.get("Name"),
        "israel_law_id": kimlik,
        "name": r.get("Name"),
        "is_basic_law": r.get("IsBasicLaw"),
        "knesset_number": r.get("KnessetNum"),
        "publication_date": _gun(r.get("PublicationDate")),
        "latest_publication_date": _gun(r.get("LatestPublicationDate")),
        "validity": r.get("LawValidityDesc"),
        "validity_start": _gun(r.get("ValidityStartDate")),
        "validity_finish": _gun(r.get("ValidityFinishDate")),
        "source_url": SAYFA % kimlik if isinstance(kimlik, int) else None,
    }


def ara(ad_icerir: str, yalniz_temel: bool, adet: int) -> Dict[str, Any]:
    parca = []
    if ad_icerir:
        parca.append("substringof('%s',Name) eq true" % ad_icerir.replace("'", "''"))
    if yalniz_temel:
        parca.append("IsBasicLaw eq true")
    suzgec = " and ".join(parca)
    url = _adres("KNS_IsraelLaw", {"$filter": suzgec, "$top": str(adet), "$orderby": "IsraelLawID",
                                   "$format": "json"})
    return {"results": [kayit(r) for r in _deger(url)], "odata_url": url}


def getir(kimlik: int) -> Any:
    url = _adres("KNS_IsraelLaw", {"$filter": "IsraelLawID eq %d" % kimlik,
                                   "$expand": "KNS_DocumentIsraelLaws,KNS_LawBindings", "$format": "json"})
    satirlar = _deger(url)
    if not satirlar:
        return None
    r = satirlar[0]
    out = kayit(r)
    baglar = sorted(r.get("KNS_LawBindings") or [], key=lambda b: b.get("LawBindingID") or 0)
    out["bindings_total"] = len(baglar)
    out["bindings"] = [{
        "law_id": b.get("LawID"),
        "role": _BAG.get(b.get("BindingTypeDesc") or "", b.get("BindingTypeDesc")),
        "role_he": b.get("BindingTypeDesc"),
        "amendment": _DEGISIKLIK.get(b.get("AmendmentTypeDesc") or "", b.get("AmendmentTypeDesc")),
        "page": b.get("PageNumber"),
    } for b in (baglar[:1] + baglar[-29:] if len(baglar) > 30 else baglar)]
    out["documents"] = [{"type": d.get("GroupTypeDesc"), "format": d.get("ApplicationDesc"), "url": d.get("FilePath")}
                        for d in (r.get("KNS_DocumentIsraelLaws") or []) if d.get("FilePath")]
    out["odata_url"] = url
    return out
