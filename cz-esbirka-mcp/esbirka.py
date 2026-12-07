"""e-Sbírka (Çekya resmî mevzuat derlemesi) istemcisi: SPARQL ucundan canlı, anahtarsız (T088).

Kaynak: İçişleri Bakanlığı açık verisi. ``https://opendata.eselpoint.gov.cz/llms.txt`` kaydı (07.12.2026): kayıt
gerekmez; SPARQL ucu https://opendata.eselpoint.gov.cz/sparql; bağlı veri adresleri tek tek taranmaz; günlük dökümler
05.00'ten sonra günde en çok bir kez indirilir (bu araç döküm indirmez, yalnız istenen yasayı sorgular). Kullanım
koşulu ulusal katalogdaki dağıtım kaydında (https://data.gov.cz/zdroj/datové-sady/00007064/1296131372): CC0 karşılığı,
telif konusu eser yok, özel veri tabanı hakkı yok, kişisel veri yok. Atıf isteği: "e-Sbírka, Ministerstvo vnitra ČR"
ve özgün metne bağlantı; derlenmiş sürümler bilgilendirme amaçlıdır (informativní znění).

Veri modeli (07.12.2026 canlı sorgularla teyit; ``tests/fixtures``):
  <act>  citace-právního-aktu, rok-předpisu, číslo-předpisu, má-znění*, má-poslední-znění, má-vyhlášené-znění
  <ver>  účinnost-znění-od, má-typ-znění-právního-aktu, má-fragment-znění*
  <frag> pořadí-fragmentu-znění-právního-aktu (onaltılık sıra), obsahuje-fragment -> text-fragmentu (HTML parçası)
Sürüm metni açık veride her sürüm için dolu değildir (07.12.2026 yoklamasında bazı sürümlerin parça metni yoktu).
Metin yoksa araç bunu UYARI ile söyler, eski bir sürüme kaymaz. Sıralı sorgu en çok 10000 satır verir.
Parça kimlikleri 15 Ocak 2027'ye kadar değişebilir (llms.txt); kararlı anahtar ELI adresidir.
"""

from __future__ import annotations

import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import canli_kaynak as ck

SPARQL = "https://opendata.eselpoint.gov.cz/sparql"
IZINLI = ("opendata.eselpoint.gov.cz",)
ELI = "https://opendata.eselpoint.gov.cz/esel-esb/eli/cz/sb/"
PORTAL = "https://e-sbirka.gov.cz/"
V = "https://slovník.gov.cz/datový/sbírka/pojem/"
ATIF = "e-Sbírka, Ministerstvo vnitra ČR"


def akt_iri(yil: int, numara: int) -> str:
    return "%s%d/%d" % (ELI, yil, numara)


# Sürüm IRI'si kaynaktan gelir ve ikinci sorguya <...> içinde girer: yalnız yasanın kendi ELI'si, ardından tarih
# (0000-00-00 vyhlášené znění). Başka her biçim atlanır (güvenlik incelemesi I4, 07.12.2026).
_SURUM_SONU = re.compile(r"^/[0-9]{4}-[0-9]{2}-[0-9]{2}/?$")


def surum_iri_dogru(iri: str, akt: Optional[str] = None) -> bool:
    if not isinstance(iri, str) or not iri.startswith(ELI):
        return False
    if akt is not None:
        return iri.startswith(akt) and bool(_SURUM_SONU.match(iri[len(akt):]))
    return bool(re.match(r"^[0-9]{4}/[0-9]{1,6}/[0-9]{4}-[0-9]{2}-[0-9]{2}/?$", iri[len(ELI):]))


def portal_baglantisi(yil: int, numara: int, surum: Optional[str] = None) -> str:
    return "%ssb/%d/%d%s" % (PORTAL, yil, numara, ("/" + surum) if surum else "")


def bugun() -> str:
    return datetime.now(timezone(timedelta(hours=1))).date().isoformat()


def _sorgu(q: str) -> List[Dict[str, str]]:
    url = SPARQL + "?query=" + urllib.parse.quote(q)
    veri = ck.json_al("GET", url, izinli=IZINLI, kabul="application/sparql-results+json")
    try:
        return [{k: v.get("value") for k, v in b.items()} for b in veri["results"]["bindings"]]
    except (KeyError, TypeError, AttributeError):
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "SPARQL yanıtının biçimi beklenen gibi değil", url) from None


def kunye(yil: int, numara: int) -> Optional[Dict[str, Any]]:
    """Yasanın künyesi ve bütün sürümleri (tek sorgu). Yoksa None."""
    a = akt_iri(yil, numara)
    q = ("SELECT ?cit ?last ?prom ?v ?od ?typ WHERE { <%s> <%scitace-právního-aktu> ?cit . "
         "OPTIONAL { <%s> <%smá-poslední-znění> ?last } OPTIONAL { <%s> <%smá-vyhlášené-znění> ?prom } "
         "OPTIONAL { <%s> <%smá-znění> ?v . OPTIONAL { ?v <%súčinnost-znění-od> ?od } "
         "OPTIONAL { ?v <%smá-typ-znění-právního-aktu> ?typ } } }") % (a, V, a, V, a, V, a, V, V, V)
    satirlar = _sorgu(q)
    if not satirlar:
        return None
    surumler: Dict[str, Dict[str, Any]] = {}
    for s in satirlar:
        v = s.get("v")
        if v and surum_iri_dogru(v, a):
            tarih = v.rstrip("/").rsplit("/", 1)[-1]
            surumler[tarih] = {"version": tarih, "in_force_from": s.get("od"),
                               "type": (s.get("typ") or "").rstrip("/").rsplit("/", 1)[-1] or None, "eli": v}
    ilk = satirlar[0]
    return {"citation": ilk.get("cit"), "act_iri": a,
            "latest_version": (ilk.get("last") or "").rsplit("/", 1)[-1] or None,
            "promulgated_version": (ilk.get("prom") or "").rsplit("/", 1)[-1] or None,
            "versions": sorted(surumler.values(), key=lambda x: x["version"])}


def yururlukteki(surumler: List[Dict[str, Any]], tarih: str) -> Optional[Dict[str, Any]]:
    """Verilen günde yürürlükte olan sürüm: yürürlük başlangıcı o günden önce ya da o gün olan en son sürüm."""
    adaylar = [s for s in surumler if s.get("in_force_from") and s["in_force_from"] <= tarih]
    return max(adaylar, key=lambda s: s["in_force_from"]) if adaylar else None


EN_COK_PARCA = 10000  # Virtuoso sıralı sorguda en çok 10000 satır verir (07.12.2026: 30000 isteği HTTP 500 SR353)


def parcalar(surum_iri: str, paragraf: Optional[str] = None) -> List[Dict[str, str]]:
    """Sürümün metin parçaları sırasıyla, en çok ``EN_COK_PARCA``. ``paragraf`` verilirse yalnız başlık (prefix) ve
    o paragraf."""
    if not surum_iri_dogru(surum_iri):
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "kaynağın sürüm adresi beklenen ELI biçiminde değil; sorgulanmadı",
                              SPARQL)
    if paragraf and not re.match(r"^[0-9]{1,4}[a-z]{0,2}$", paragraf):
        raise ck.KaynakHatasi("BAD_REQUEST", "paragraf biçimi geçersiz", SPARQL)
    suzgec = ""
    if paragraf:
        suzgec = ('FILTER(CONTAINS(STR(?frag), "/dokument/prefix/") || CONTAINS(STR(?frag), "/par_%s/") '
                  '|| STRENDS(STR(?frag), "/par_%s")) ' % (paragraf, paragraf))
    q = ("SELECT ?frag ?order ?text WHERE { <%s> <%smá-fragment-znění> ?frag . %s"
         "?frag <%sobsahuje-fragment> ?in . ?frag <%spořadí-fragmentu-znění-právního-aktu> ?order . "
         "?in <%stext-fragmentu> ?text } ORDER BY ?order LIMIT %d") % (surum_iri, V, suzgec, V, V, V, EN_COK_PARCA)
    return _sorgu(q)


def metin_kur(satirlar: List[Dict[str, str]]) -> Dict[str, str]:
    """Başlık (prefix parçaları) ve gövde metni."""
    baslik: List[str] = []
    govde: List[str] = []
    for s in satirlar:
        t = ck.html_metne(s.get("text") or "")
        if not t:
            continue
        (baslik if "/dokument/prefix/" in (s.get("frag") or "") else govde).append(t)
    if baslik and baslik[0].strip().isdigit():
        baslik = baslik[1:]
    return {"title": " ".join(baslik).strip(), "text": "\n".join(govde).strip()}


def atif(kunye_: Dict[str, Any], surum: Dict[str, Any], paragraf: Optional[str] = None) -> str:
    cit = (kunye_.get("citation") or "") + (", § %s" % paragraf if paragraf else "")
    if surum["version"] == "0000-00-00":
        return "%s (vyhlášené znění)" % cit
    y, m, d = surum["version"].split("-")
    return "%s, ve znění účinném od %d. %d. %s" % (cit, int(d), int(m), y)
