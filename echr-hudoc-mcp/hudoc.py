"""HUDOC (Avrupa İnsan Hakları Mahkemesi) istemcisi: canlı, anahtarsız, tek istek (T088).

BELGELENMEMİŞ UÇ. HUDOC'un herkese açık bir API belgesi yok; aşağıdaki iki uç HUDOC arayüzünün kendi kullandığı
uçlardır ve istemci 07.12.2026 canlı yanıtlarına göre sabitlendi (``tests/fixtures``; ayrıca
``arthur-tr-hukuk-mcp/docs/SOURCES.md``). Biçim değişirse araç UYARI döner, boş sonuç göstermez.

  app/query/results?query=...&select=...&sort=...&start=..&length=..   arama (JSON: resultcount, results[].columns)
  app/conversion/docx/html/body?library=ECHR&id=<itemid>               kararın gövdesi (HTML)

Sorgu dili HUDOC arayüzününkidir: ``contentsitename:ECHR AND (...) AND appno:"14305/17" AND respondent:"TUR"``.
robots.txt yok (07.12.2026). Koşul (echr.coe.int/copyright-and-disclaimer): kaynak "© ECHR-CEDH" belirtilerek
bilgilendirme ve eğitim amacıyla, ücretsiz çoğaltma serbest; ticari kullanım yazılı izne bağlı. Arthur ticari değildir.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict, List, Optional

import canli_kaynak as ck

HUDOC = "https://hudoc.echr.coe.int/"
IZINLI = ("hudoc.echr.coe.int",)
SECIM = ("itemid,docname,appno,ecli,kpdate,doctype,languageisocode,importance,respondent,"
         "documentcollectionid2,conclusion,originatingbody")
KOLEKSIYONLAR = ("JUDGMENTS", "DECISIONS", "GRANDCHAMBER")
_ITEMID = re.compile(r"^[0-9]{3}-[0-9]{1,7}$")
_APPNO = re.compile(r"^[0-9]{1,6}/[0-9]{2}$")
_KOD3 = re.compile(r"^[A-Z]{3}$")
_TEMIZ = re.compile(r"[^\w\s'\-./]", re.UNICODE)
_ONEM = {"1": "key case", "2": "level 1", "3": "level 2", "4": "level 3"}
# İlgi sırası HUDOC'un kendisinindir: arayüz aramasında bu sıralama modeli kimliğini gönderir (belgelenmemiş; 07.12.2026
# canlı yanıtıyla sabitlendi). Kimlik verilmezse sıra keyfîdir: başvuru numarası 14305/17 ile Büyük Daire kararı
# (001-207173) 22 sonucun sonuncusu, kimlikle ilki oldu (kalite/yabanci_arama_kalemleri.json, echr-demirtas-2).
# Tarihe göre sıralamada gönderilmez.
SIRALAMA_MODELI = "11111111-0000-0000-0000-000000000000"


def kalici_baglanti(itemid: str) -> str:
    return HUDOC + "eng?i=" + itemid


def itemid_dogru(itemid: str) -> bool:
    return bool(_ITEMID.match(itemid or ""))


def appno_dogru(appno: str) -> bool:
    return bool(_APPNO.match(appno or ""))


def kod3_dogru(kod: str) -> bool:
    return bool(_KOD3.match(kod or ""))


def sorgu_kur(metin: Optional[str] = None, tam_ifade: bool = False, appno: Optional[str] = None,
              davali: Optional[str] = None, dil: Optional[str] = None, koleksiyon: Optional[str] = None,
              itemid: Optional[str] = None, tarih_bas: Optional[str] = None, tarih_son: Optional[str] = None) -> str:
    """HUDOC sorgu dizgesi. Serbest metin özel karakterlerden arındırılır; öteki alanlar çağıran tarafta doğrulanır."""
    parcalar = ["contentsitename:ECHR"]
    if metin:
        temiz = " ".join(_TEMIZ.sub(" ", metin).split())[:200]
        if temiz:
            parcalar.append('("%s")' % temiz if tam_ifade else "(%s)" % temiz)
    if itemid:
        parcalar.append('itemid:"%s"' % itemid)
    if appno:
        parcalar.append('appno:"%s"' % appno)
    if davali:
        parcalar.append('respondent:"%s"' % davali)
    if dil:
        parcalar.append('languageisocode:"%s"' % dil)
    if koleksiyon:
        parcalar.append('documentcollectionid2:"%s"' % koleksiyon)
    if tarih_bas or tarih_son:
        parcalar.append('kpdate>="%sT00:00:00.0Z" AND kpdate<="%sT00:00:00.0Z"' % (
            tarih_bas or "1959-01-01", tarih_son or "2100-01-01"))
    return " AND ".join(parcalar)


def ara(sorgu: str, baslangic: int = 0, adet: int = 10, yeni_once: bool = False) -> Dict[str, Any]:
    sira = ("sort=" + urllib.parse.quote("kpdate Descending")) if yeni_once else (
        "sort=&rankingModelId=" + SIRALAMA_MODELI)
    url = "%sapp/query/results?query=%s&select=%s&%s&start=%d&length=%d" % (
        HUDOC, urllib.parse.quote(sorgu), SECIM, sira, baslangic, adet)
    veri = ck.json_al("GET", url, izinli=IZINLI)
    if not isinstance(veri, dict) or "results" not in veri:
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "HUDOC yanıtının biçimi beklenen gibi değil (results yok)", url)
    return {"total": veri.get("resultcount"), "results": [kayit(r.get("columns") or {}) for r in veri["results"]]}


def kayit(c: Dict[str, Any]) -> Dict[str, Any]:
    """Arama satırı: künye HUDOC'un kendi alanlarından."""
    itemid = c.get("itemid") or ""
    tarih = (c.get("kpdate") or "")[:10] or None
    ad = " ".join((c.get("docname") or "").split())
    appno = (c.get("appno") or "").replace(";", ", ")
    ecli = c.get("ecli") or None
    atif = (ad + (", no. %s" % appno if appno else "") + (", %s" % tarih if tarih else "")
            + (", %s" % ecli if ecli else ""))
    return {
        "citation": atif,
        "item_id": itemid,
        "title": ad,
        "application_numbers": [a for a in (c.get("appno") or "").split(";") if a],
        "date": tarih,
        "ecli": ecli,
        "respondent": c.get("respondent") or None,
        "language": c.get("languageisocode") or None,
        "document_type": c.get("doctype") or None,
        "collections": [x for x in (c.get("documentcollectionid2") or "").split(";") if x],
        "importance": _ONEM.get(str(c.get("importance") or ""), c.get("importance")),
        "conclusion": c.get("conclusion") or None,
        "source_url": kalici_baglanti(itemid) if itemid else None,
    }


def govde_getir(itemid: str) -> str:
    url = "%sapp/conversion/docx/html/body?library=ECHR&id=%s" % (HUDOC, urllib.parse.quote(itemid))
    return ck.html_metne(ck.metin_al("GET", url, izinli=IZINLI, kabul="text/html"))


def kunye_getir(itemid: str) -> Optional[Dict[str, Any]]:
    sonuc: List[Dict[str, Any]] = ara(sorgu_kur(itemid=itemid), 0, 1)["results"]
    return sonuc[0] if sonuc else None
