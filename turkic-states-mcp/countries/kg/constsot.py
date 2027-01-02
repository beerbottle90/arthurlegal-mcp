"""Kirgiz Cumhuriyeti Anayasa Mahkemesi (constsot.kg) canli karar istemcisi.

Resmi WordPress REST API (https://constsot.kg/ru/wp-json/wp/v2/posts ve /kg/...) uzerinden karar arama ve
ekli PDF belgelerinden tam metin cikarma (pypdfium2 + pypdf yedek).

Her ag istegi ``canli_kaynak`` uzerinden ``sinir.py`` sinir katmanindan gecer.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict, List, Tuple

import canli_kaynak as ck
import pdf_oku

BASE = "https://constsot.kg"
IZINLI = ("constsot.kg",)

# 02.01.2027 canli /wp-json/wp/v2/categories teyidi:
KATEGORILER: Dict[str, str] = {
    "all": "4",           # Акты (tum 1.019 anayasa yargisi karari)
    "decisions": "5",     # Решения (348 esas karari)
    "resolutions": "7",   # Постановления (143 karar)
    "rulings": "6,9",     # Определения ve Определения коллегий (56 + 227)
    "conclusions": "8",   # Заключения (2 sonuc karari)
}

BAGLAYICILIK_ATFI = "Конституция Кыргызской Республики (05.05.2021), ст. 97; Конституционный закон КР «О Конституционном суде КР»"

_TARIH_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_PDF_RE = re.compile(r'https://constsot\.kg/[^\s"\'<>]+\.pdf', re.I)
_ID_RE = re.compile(r"^(?:constsot:)?(?:(ru|kg):)?(\d{1,9})$", re.I)


def _pdf_bul(post: Dict[str, Any]) -> List[str]:
    ham = " ".join([
        str((post.get("title") or {}).get("rendered") or ""),
        str((post.get("content") or {}).get("rendered") or ""),
        str((post.get("excerpt") or {}).get("rendered") or ""),
    ])
    bulunan: List[str] = []
    for u in _PDF_RE.findall(ham):
        temiz = u.replace("&amp;", "&")
        if temiz not in bulunan:
            bulunan.append(temiz)
    return bulunan


def _baslik_temiz(post: Dict[str, Any]) -> str:
    ham = str((post.get("title") or {}).get("rendered") or "")
    return " ".join(ck.html_metne(ham).split())


def ara(query: str, kind: str = "all", lang: str = "ru", date_from: str = "", date_to: str = "",
        limit: int = 10) -> Dict[str, Any]:
    """constsot.kg WP REST API uzerinden Anayasa Mahkemesi kararlarinda arama yapar."""
    q = " ".join((query or "").split())
    if not q:
        raise ck.KaynakHatasi("BAD_REQUEST", "query is required for constsot.kg search", BASE + "/")
    dil = "kg" if (lang or "").lower() == "kg" else "ru"
    kat = KATEGORILER.get((kind or "all").lower(), "4")
    limit = ck.tam_sayi(limit, 10, 1, 30)

    params: Dict[str, Any] = {
        "categories": kat,
        "search": q,
        "per_page": limit,
    }
    if date_from:
        if not _TARIH_RE.match(date_from):
            raise ck.KaynakHatasi("BAD_REQUEST", "date_from must be YYYY-MM-DD", BASE + "/")
        params["after"] = date_from + "T00:00:00"
    if date_to:
        if not _TARIH_RE.match(date_to):
            raise ck.KaynakHatasi("BAD_REQUEST", "date_to must be YYYY-MM-DD", BASE + "/")
        params["before"] = date_to + "T23:59:59"

    url = "%s/%s/wp-json/wp/v2/posts?%s" % (BASE, dil, urllib.parse.urlencode(params))
    _, basliklar, veri = ck.istek("GET", url, izinli=IZINLI, kabul="application/json", zaman_asimi=25.0)
    import json
    try:
        kayitlar = json.loads(veri.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "constsot.kg JSON cozulmedi (%s)" % type(exc).__name__, BASE + "/") from None
    if not isinstance(kayitlar, list):
        kayitlar = []

    toplam = ck.tam_sayi(basliklar.get("x-wp-total"), len(kayitlar), 0, 10 ** 6)
    sonuclar: List[Dict[str, Any]] = []
    for p in kayitlar[:limit]:
        pid = p.get("id")
        baslik = _baslik_temiz(p)
        tarih = str(p.get("date") or "")[:10]
        ham_link = str(p.get("link") or "")
        link = ham_link if ham_link.startswith(BASE + "/") else "%s/%s/?p=%s" % (BASE, dil, pid)
        pdfs = _pdf_bul(p)
        sonuclar.append({
            "decision_id": "constsot:%s:%s" % (dil, pid),
            "court": "constsot",
            "court_name": "Конституционный суд Кыргызской Республики",
            "title": baslik,
            "date": tarih,
            "baglayicilik": "bağlayıcı",
            "baglayicilik_atfi": BAGLAYICILIK_ATFI,
            "pdf_urls": pdfs,
            "source_url": link,
            "citation": "Конституционный суд КР, %s (%s)" % (baslik[:140], tarih),
        })

    return {
        "court": "constsot",
        "query": q,
        "lang": dil,
        "kind": kind,
        "total": toplam,
        "returned": len(sonuclar),
        "searches": "WordPress REST API title and summary search over category 4 (official acts); full PDF text is "
                    "read via turkic_get_decision.",
        "results": sonuclar,
        "source_url": BASE + "/" + dil + "/",
    }


def _kimlik_coz(decision_id: str) -> Tuple[str, str]:
    m = _ID_RE.match((decision_id or "").strip())
    if not m:
        raise ck.KaynakHatasi(
            "BAD_REQUEST",
            "invalid constsot decision_id. Expected format: 'constsot:ru:29999'.",
            BASE + "/",
        )
    dil = (m.group(1) or "ru").lower()
    return dil, m.group(2)


def getir(decision_id: str, find: str = "", offset: int = 0, max_chars: int = 20000) -> Dict[str, Any]:
    """Tek bir Anayasa Mahkemesi kararinin tam metnini PDF dosyasindan canli cikarir."""
    dil, pid = _kimlik_coz(decision_id)
    api_url = "%s/%s/wp-json/wp/v2/posts/%s" % (BASE, dil, pid)
    post = ck.json_al("GET", api_url, izinli=IZINLI, zaman_asimi=25.0)
    if not isinstance(post, dict) or not post.get("id"):
        sayfa = "%s/%s/?p=%s" % (BASE, dil, pid)
        return {"found": False, "decision_id": decision_id, "source_url": sayfa,
                **ck.uc_dil(ck.BULUNAMADI, sayfa, "NOT_FOUND")}

    baslik = _baslik_temiz(post)
    tarih = str(post.get("date") or "")[:10]
    ham_link = str(post.get("link") or "")
    link = ham_link if ham_link.startswith(BASE + "/") else "%s/%s/?p=%s" % (BASE, dil, pid)
    pdfs = _pdf_bul(post)
    icerik_html = str((post.get("content") or {}).get("rendered") or "")

    metin = ""
    metin_kaynagi = "html"
    secili_pdf = pdfs[0] if pdfs else ""
    if secili_pdf:
        onbellekli = pdf_oku.onbellek_al(secili_pdf)
        if onbellekli:
            metin = onbellekli
            metin_kaynagi = "pdf"
        else:
            # URL icinde Kiril karakter varsa guvenli kodla
            parca = urllib.parse.urlsplit(secili_pdf)
            temiz_yol = urllib.parse.quote(urllib.parse.unquote(parca.path), safe="/:@!$&'()*+,;=-._~")
            temiz_url = urllib.parse.urlunsplit((parca.scheme, parca.netloc, temiz_yol, parca.query, ""))
            _, _, pdf_bayt = ck.istek(
                "GET", temiz_url, izinli=IZINLI, kabul="application/pdf",
                zaman_asimi=60.0, en_cok_bayt=24 * 1024 * 1024,
            )
            try:
                metin = pdf_oku.pdf_metni(secili_pdf, pdf_bayt)
                metin_kaynagi = "pdf"
            except Exception as exc:  # noqa: BLE001
                raise ck.KaynakHatasi("UPSTREAM_ERROR", "PDF metni okunamadi (%s)" % type(exc).__name__, link) from None

    if not metin:
        metin = ck.html_metne(icerik_html)
        metin_kaynagi = "html"

    out: Dict[str, Any] = {
        "found": True,
        "court": "constsot",
        "court_name": "Конституционный суд Кыргызской Республики",
        "decision_id": "constsot:%s:%s" % (dil, pid),
        "lang": dil,
        "title": baslik,
        "date": tarih,
        "baglayicilik": "bağlayıcı",
        "baglayicilik_atfi": BAGLAYICILIK_ATFI,
        "source_url": link,
        "pdf_url": secili_pdf or None,
        "available_documents": pdfs,
        "text_source": metin_kaynagi,
        "citation": "Конституционный суд КР, %s (%s)" % (baslik[:140], tarih),
    }
    if not metin:
        out["text_available"] = False
        out.update(ck.uc_dil(ck.UYARI, link, "METIN_YOK"))
        return out
    if find:
        out["matches"] = pdf_oku.icinde_bul(metin, find)
    out["text_available"] = True
    out.update(ck.parcala(metin, offset, max_chars))
    return out
