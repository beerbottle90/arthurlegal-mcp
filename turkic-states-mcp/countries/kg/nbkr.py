"""Kirgiz Cumhuriyeti Ulusal Bankasi (www.nbkr.kg) bankacilik mevzuati canli istemcisi.

Rusca (RUS), Kirgizca (KGZ) ve Ingilizce (ENG) uc dilde normatif islemler ve bankacilik gozetim duzenlemeleri.
Her ag istegi ``canli_kaynak`` uzerinden ``sinir.py`` sinir katmanindan gecer.
"""

from __future__ import annotations

import html as _html
import re
from typing import Any, Dict, List, Tuple

import canli_kaynak as ck
import pdf_oku

BASE = "https://www.nbkr.kg"
IZINLI = ("www.nbkr.kg",)

DIL_KODU = {"ru": "RUS", "kg": "KGZ", "en": "ENG"}
LISTE_OGELERI = ("101", "103", "105")  # Normatif aktlar, bankacilik duzenlemesi, banka disi finansal kurumlar

_LINK_RE = re.compile(r'<a[^>]+href="(contout\.jsp\?[^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
_PARAM_RE = re.compile(r"(?:^|&)item=(\d+).*?(?:^|&)material=(\d+)", re.I)
_ID_RE = re.compile(r"^(?:nbkr:)?(RUS|KGZ|ENG|ru|kg|en):(\d{1,6}):(\d{1,9})$", re.I)

ATIF_NOTU = ck.not_({
    "tr": "Kaynak: Kırgız Cumhuriyeti Ulusal Bankası (www.nbkr.kg, resmî). Bankacılık ve ödeme sistemleri düzenlemesi.",
    "az": "Mənbə: Qırğız Respublikasının Milli Bankı (www.nbkr.kg, rəsmi). Bank və ödəniş sistemləri tənzimləməsi.",
    "en": "Source: National Bank of the Kyrgyz Republic (www.nbkr.kg, official banking supervision regulations).",
}, "ATIF")


def _dil_kodu(lang: str) -> str:
    return DIL_KODU.get((lang or "ru").lower(), "RUS")


def _liste_oku(nbkr_lang: str) -> List[Dict[str, Any]]:
    kayitlar: List[Dict[str, Any]] = []
    gorulen: set = set()
    for item in LISTE_OGELERI:
        url = "%s/index1.jsp?item=%s&lang=%s" % (BASE, item, nbkr_lang)
        try:
            sayfa = ck.metin_al("GET", url, izinli=IZINLI, kabul="text/html", zaman_asimi=25.0)
        except ck.KaynakHatasi:
            if kayitlar:
                continue
            raise
        for href, etiket in _LINK_RE.findall(sayfa):
            temiz_href = _html.unescape(href)
            qs = temiz_href.split("?", 1)[1] if "?" in temiz_href else ""
            m_item = re.search(r"(?:^|&)item=(\d+)", qs, re.I)
            m_mat = re.search(r"(?:^|&)material=(\d+)", qs, re.I)
            if not (m_item and m_mat):
                continue
            it_no, mat_no = m_item.group(1), m_mat.group(1)
            if mat_no in gorulen:
                continue
            baslik = " ".join(ck.html_metne(etiket).split())
            if not baslik or len(baslik) < 5:
                continue
            gorulen.add(mat_no)
            tam_url = "%s/contout.jsp?item=%s&lang=%s&material=%s" % (BASE, it_no, nbkr_lang, mat_no)
            kayitlar.append({
                "document_id": "nbkr:%s:%s:%s" % (nbkr_lang, it_no, mat_no),
                "source": "nbkr",
                "lang": nbkr_lang.lower()[:2] if nbkr_lang != "KGZ" else "kg",
                "title": baslik,
                "item": it_no,
                "material": mat_no,
                "kademe": "ulusal banka işlemi",
                "source_url": tam_url,
                "citation": "НБКР, %s (material=%s)" % (baslik[:140], mat_no),
            })
    return kayitlar


def _eslesme_puani(baslik: str, kelimeler: List[str], tam_sorgu: str) -> int:
    low = baslik.lower()
    if tam_sorgu and tam_sorgu in low:
        return 100 + len(kelimeler)
    puan = 0
    for k in kelimeler:
        if k in low:
            puan += 10
        elif len(k) >= 5 and k[:5] in low:
            puan += 4
    return puan


def ara(query: str, lang: str = "ru", limit: int = 10) -> Dict[str, Any]:
    """NBKR bankacilik ve finans duzenlemelerinde baslik aramasi yapar (RU, KY veya EN)."""
    q = " ".join((query or "").split())
    if not q:
        raise ck.KaynakHatasi("BAD_REQUEST", "query is required for NBKR search", BASE + "/")
    nbkr_lang = _dil_kodu(lang)
    limit = ck.tam_sayi(limit, 10, 1, 30)
    tum = _liste_oku(nbkr_lang)

    kelimeler = [w for w in re.findall(r"[0-9A-Za-zА-Яа-яЁёӨөҮүҢң]{2,}", q.lower())]
    tam_q = q.lower()
    puanli: List[Tuple[int, Dict[str, Any]]] = []
    for k in tum:
        p = _eslesme_puani(k["title"], kelimeler, tam_q)
        if p > 0:
            puanli.append((p, k))
    puanli.sort(key=lambda x: (-x[0], x[1]["title"]))
    sonuclar = [k for _, k in puanli[:limit]]
    return {
        "source": "nbkr",
        "query": q,
        "lang": lang,
        "total": len(puanli),
        "indexed_on_page": len(tum),
        "returned": len(sonuclar),
        "results": sonuclar,
        "source_url": "%s/index1.jsp?item=101&lang=%s" % (BASE, nbkr_lang),
        "notes": [ATIF_NOTU],
    }


def _govde_ayikla(html_sayfa: str) -> str:
    """NBKR JSP sayfasindan menuleri eleyip duzenleme metnini cikarir."""
    duz = ck.html_metne(html_sayfa)
    # Sayfa icinde "Print version" / "Версия для печати" / "Басып чыгаруу" sonrasinda asil icerik baslar.
    for isaret in ("Версия для печати", "Print version", "Басып чыгаруу"):
        pos = duz.find(isaret)
        if 0 <= pos < 8000:
            duz = duz[pos + len(isaret):].strip()
            break
    return duz


def getir(document_id: str, find: str = "", offset: int = 0, max_chars: int = 20000) -> Dict[str, Any]:
    """Tek bir NBKR duzenlemesinin tam HTML metnini canli getirir."""
    m = _ID_RE.match((document_id or "").strip())
    if not m:
        raise ck.KaynakHatasi(
            "BAD_REQUEST",
            "invalid NBKR document_id. Expected format: 'nbkr:RUS:102:128165'.",
            BASE + "/",
        )
    dil_ham, item, material = m.group(1), m.group(2), m.group(3)
    nbkr_lang = DIL_KODU.get(dil_ham.lower(), dil_ham.upper())
    url = "%s/contout.jsp?item=%s&lang=%s&material=%s" % (BASE, item, nbkr_lang, material)
    sayfa = ck.metin_al("GET", url, izinli=IZINLI, kabul="text/html", zaman_asimi=25.0)
    metin = _govde_ayikla(sayfa)

    # Ilk anlamli satiri baslik olarak al
    ilk_satirlar = [s.strip() for s in metin.splitlines() if len(s.strip()) > 8]
    baslik = ilk_satirlar[0][:180] if ilk_satirlar else "NBKR material %s" % material

    out: Dict[str, Any] = {
        "found": bool(metin),
        "source": "nbkr",
        "document_id": "nbkr:%s:%s:%s" % (nbkr_lang, item, material),
        "lang": nbkr_lang,
        "title": baslik,
        "kademe": "ulusal banka işlemi",
        "source_url": url,
        "citation": "НБКР, %s (material=%s)" % (baslik[:140], material),
        "notes": [ATIF_NOTU],
    }
    if not metin:
        out["text_available"] = False
        out.update(ck.uc_dil(ck.UYARI, url, "METIN_YOK"))
        return out
    if find:
        out["matches"] = pdf_oku.icinde_bul(metin, find)
    out["text_available"] = True
    out.update(ck.parcala(metin, offset, max_chars))
    return out
