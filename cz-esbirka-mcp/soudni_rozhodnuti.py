"""Çek ilk derece, bölge ve yüksek bölge mahkemesi kararları: rozhodnuti.justice.cz açık verisi, canlı (T088).

Kaynak: Adalet Bakanlığı. Açık veri sayfası (https://rozhodnuti.justice.cz/opendata/, 07.12.2026) ağacı belgeler:
``/api/opendata``, ``/{yıl}``, ``/{yıl}/{ay}``, ``/{yıl}/{ay}/{gün}``; sayfa başına 100 kayıt, ``?page=0``. Karar
gövdesi kaydın ``odkaz`` alanındaki ``/api/finaldoc/{uuid}`` adresinden okunur (alanlar 07.12.2026 canlı yanıtına
göre sabitlendi; ``tests/fixtures``). robots.txt yok (404). Kullanım koşulu ulusal katalogdaki dağıtım kaydında
(https://data.gov.cz/zdroj/datové-sady/00025429/1525174511): CC0 karşılığı, telif konusu eser yok; kayıt kişisel veri
içerdiğini belirtir (karar anonimleştirilmiştir, hâkimin adı yayımlanır). Serbest metin araması yok: yalnız yayım
gününe göre liste ve kimlikle getirme. Toplu indirme yapılmaz.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import canli_kaynak as ck

API = "https://rozhodnuti.justice.cz/api/"
IZINLI = ("rozhodnuti.justice.cz",)
PORTAL = "https://rozhodnuti.justice.cz/"
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def uuid_dogru(deger: str) -> bool:
    return bool(_UUID.match(deger or ""))


def karar_baglantisi(uuid: str) -> str:
    return API + "finaldoc/" + uuid


def gun_listesi(yil: int, ay: int, gun: int, sayfa: int = 0) -> Dict[str, Any]:
    url = "%sopendata/%04d/%02d/%02d?page=%d" % (API, yil, ay, gun, sayfa)
    veri = ck.json_al("GET", url, izinli=IZINLI)
    if not isinstance(veri, dict) or not isinstance(veri.get("items"), list):
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "açık veri yanıtının biçimi beklenen gibi değil (items yok)", url)
    return {"results": [satir(i) for i in veri["items"] if isinstance(i, dict)],
            "page": veri.get("pageNumber"), "pages": veri.get("totalPages"), "total": veri.get("totalElements")}


def satir(i: Dict[str, Any]) -> Dict[str, Any]:
    odkaz = i.get("odkaz") or ""
    uuid = odkaz.rstrip("/").rsplit("/", 1)[-1] if "/finaldoc/" in odkaz else None
    return {
        "citation": _atif(i.get("soud"), i.get("jednaciCislo"), i.get("datumVydani"), i.get("ecli")),
        "decision_id": uuid,
        "case_number": i.get("jednaciCislo"),
        "court": i.get("soud"),
        "ecli": i.get("ecli"),
        "subject": i.get("predmetRizeni"),
        "decision_date": i.get("datumVydani"),
        "published": i.get("datumZverejneni"),
        "keywords": i.get("klicovaSlova") or [],
        "cited_provisions": i.get("zminenaUstanoveni") or [],
        "judge": i.get("autor"),
        "source_url": odkaz or None,
    }


def _atif(mahkeme: Any, numara: Any, tarih: Any, ecli: Any) -> str:
    parca = [str(x) for x in (mahkeme, numara) if x]
    if tarih:
        parca.append("ze dne %s" % _cek_tarih(str(tarih)))
    if ecli:
        parca.append(str(ecli))
    return ", ".join(parca)


def _cek_tarih(iso: str) -> str:
    try:
        y, m, d = iso[:10].split("-")
        return "%d. %d. %s" % (int(d), int(m), y)
    except ValueError:
        return iso


def _bolum(liste: Any) -> str:
    """Paragraf listesi metne; anonimleştirilmiş parça köşeli ayraçla gösterilir ([datum])."""
    satirlar: List[str] = []
    for p in liste or []:
        if not isinstance(p, dict):
            continue
        parca = []
        for t in p.get("texts") or []:
            metin = str(t.get("text") or "")
            parca.append("[%s]" % metin.strip() if t.get("anonStyle") not in (None, "NONE") else metin)
        s = " ".join("".join(parca).split())
        if s:
            satirlar.append(s)
    return "\n".join(satirlar)


def karar_getir(uuid: str) -> Dict[str, Any]:
    url = karar_baglantisi(uuid)
    d = ck.json_al("GET", url, izinli=IZINLI)
    if not isinstance(d, dict) or "metadata" not in d:
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "karar yanıtının biçimi beklenen gibi değil (metadata yok)", url)
    m = d.get("metadata") or {}
    cn = m.get("caseNumber") or {}
    numara: Optional[str] = None
    if cn.get("registry") and cn.get("index") and cn.get("year"):
        numara = "%s %s %s/%s" % (cn.get("senate") or "", cn["registry"], cn["index"], cn["year"])
        numara = numara.strip() + ("-%s" % cn["pageNumber"] if cn.get("pageNumber") else "")
    cozucu = m.get("solver") or {}
    hakim = " ".join(str(cozucu.get(k) or "") for k in ("titlesBefore", "firstName", "lastName", "titlesAfter"))
    bolumler = [("", _bolum(d.get("header"))), ("VÝROK", _bolum(d.get("verdict"))),
                ("ODŮVODNĚNÍ", _bolum(d.get("justification"))), ("POUČENÍ", _bolum(d.get("information")))]
    metin = "\n\n".join(("%s\n%s" % (b, t)).strip() for b, t in bolumler if t)
    return {
        "citation": _atif(None, numara, m.get("decisionAt"), m.get("ecli")),
        "decision_id": d.get("uuid") or uuid,
        "case_number": numara,
        "court_code": m.get("courtCode"),
        "ecli": m.get("ecli"),
        "decision_type": m.get("type"),
        "subject": m.get("caseSubject"),
        "result": m.get("caseResultType") or [],
        "decision_date": m.get("decisionAt"),
        "published": m.get("publishedAt"),
        "judge": " ".join(hakim.split()) or None,
        "judge_function": cozucu.get("function"),
        "text": metin,
        "source_url": url,
    }
