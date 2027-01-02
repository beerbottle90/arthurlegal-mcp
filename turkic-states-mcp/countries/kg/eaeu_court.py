"""Avrasya Ekonomik Birligi (EAEU) Mahkemesi (courteurasian.org) canli karar istemcisi.

Kirgizistan, Avrasya Ekonomik Birligi uye devletidir; EAEU Mahkemesi kararlari ve danisma gorusleri gumruk,
rekabet, ticaret ve isgucu dolasimi uyusmazliklarinda Kirgizistan hukuk uygulamasini dogrudan etkiler.

Her ag istegi ``canli_kaynak`` uzerinden ``sinir.py`` sinir katmanindan gecer.
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Tuple

import canli_kaynak as ck
import pdf_oku

BASE = "https://courteurasian.org"
LISTE_YOL = "/court_cases/eaeu/"
ARAMA_YOL = "/court_cases/eaeu/search/"
IZINLI = ("courteurasian.org",)

_KART_LINK = re.compile(r'href="(/court_cases/eaeu/([^"/?#]+)/?)"', re.I)
_PDF_LINK = re.compile(r'href="(/upload/iblock/[^"]+\.pdf)"', re.I)
_H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.I | re.S)
_DAVA_NO_RE = re.compile(r"^[СCРPП]\s*[\-\u2013]?\s*\d+\s*[/\.]\s*\d{2,4}$", re.I)
_TARIH_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SLUG_RE = re.compile(r"^[0-9A-Za-zА-Яа-яЁё%._\-]{2,180}$")

# Onemli nihai karar PDF'lerini one almak icin anahtar kelimeler
_ONCELIKLI_PDF = ("решение ап", "консультативное заключение", "решение кс", "решение коллегии", "решение")

ATIF_NOTU = ck.not_({
    "tr": "Kaynak: Avrasya Ekonomik Birliği Mahkemesi (courteurasian.org, resmî). Uyuşmazlık kararları taraflar için "
          "bağlayıcıdır; danışma görüşleri (Консультативное заключение) yorumlayıcı ve yol gösterici niteliktedir.",
    "az": "Mənbə: Avrasiya İqtisadi İttifaqı Məhkəməsi (courteurasian.org, rəsmi). Müqavilə və gömrük məsələlərində "
          "birbaşa təsirli məhkəmə təcrübəsi.",
    "en": "Source: Court of the Eurasian Economic Union (courteurasian.org, official). Judgments bind the parties; "
          "advisory opinions interpret EAEU law applicable in Kyrgyzstan.",
}, "ATIF")


def _kartlari_ayristir(html_sayfa: str) -> List[Dict[str, Any]]:
    """Dava listesi HTML'inden kartlari ve kisa basliklarini cikarir."""
    sonuclar: List[Dict[str, Any]] = []
    gorulen: set = set()
    for m in _KART_LINK.finditer(html_sayfa):
        yol, slug = m.group(1), m.group(2)
        if slug.lower() in ("search", "documents", "index.php"):
            continue
        if not yol.endswith("/"):
            yol += "/"
        if yol in gorulen:
            continue
        gorulen.add(yol)
        # Baglantidan onceki 600 karakterde kartin basligi/dava ozeti yer alir
        baglam = html_sayfa[max(0, m.start() - 700): m.start()]
        temiz_baglam = " ".join(ck.html_metne(baglam).split())
        baslik = temiz_baglam[-220:].strip() if temiz_baglam else slug
        # Eger kart basligi onceki kartin "Перейти" kelimesini iceriyorsa ondan sonrasini al
        if "Перейти" in baslik:
            baslik = baslik.rsplit("Перейти", 1)[-1].strip()
        if len(baslik) < 6:
            baslik = urllib.parse.unquote(slug).replace("-", " ")
        tam_url = BASE + yol
        sonuclar.append({
            "decision_id": "eaeu:" + slug,
            "court": "eaeu_court",
            "court_name": "Суд Евразийского экономического союза",
            "case_slug": slug,
            "title": baslik[:220],
            "baglayicilik": "yol gösterici",
            "baglayicilik_notu": "Статут Суда ЕАЭС (Приложение № 2 к Договору о ЕАЭС): решения обязательны для сторон, "
                                 "консультативные заключения носят рекомендательный характер.",
            "source_url": tam_url,
            "citation": "Суд ЕАЭС, %s (%s)" % (baslik[:120], slug),
        })
    return sonuclar


def _arama_istegi(params: Dict[str, str]) -> List[Dict[str, Any]]:
    qs = urllib.parse.urlencode(params)
    url = "%s%s?%s" % (BASE, ARAMA_YOL, qs)
    sayfa = ck.metin_al("GET", url, izinli=IZINLI, kabul="text/html", zaman_asimi=25.0)
    return _kartlari_ayristir(sayfa)


def ara(query: str, date_from: str = "", date_to: str = "", limit: int = 10) -> Dict[str, Any]:
    """EAEU Mahkemesi kararlarinda canli arama yapar."""
    q = " ".join((query or "").split())
    if not q:
        raise ck.KaynakHatasi("BAD_REQUEST", "query is required for EAEU Court search", BASE + LISTE_YOL)
    limit = ck.tam_sayi(limit, 10, 1, 30)

    taban: Dict[str, str] = {"set_filter": "Y"}
    if date_from:
        if not _TARIH_RE.match(date_from):
            raise ck.KaynakHatasi("BAD_REQUEST", "date_from must be YYYY-MM-DD", BASE + LISTE_YOL)
        taban["arrFilter_pf[DATE_LAST_UPDATE][LEFT]"] = date_from
    if date_to:
        if not _TARIH_RE.match(date_to):
            raise ck.KaynakHatasi("BAD_REQUEST", "date_to must be YYYY-MM-DD", BASE + LISTE_YOL)
        taban["arrFilter_pf[DATE_LAST_UPDATE][RIGHT]"] = date_to

    sonuclar: List[Dict[str, Any]] = []
    kanal = "name"
    if _DAVA_NO_RE.match(q):
        kanal = "case_number"
        sonuclar = _arama_istegi(dict(taban, **{"arrFilter_pf[CASE_NUMBER]": q}))
    if not sonuclar:
        kanal = "name"
        sonuclar = _arama_istegi(dict(taban, **{"arrFilter_ff[NAME]": q}))
    if not sonuclar:
        kanal = "keywords"
        sonuclar = _arama_istegi(dict(taban, **{"arrFilter_pf[KEYWORDS]": q}))

    kesilmis = sonuclar[:limit]
    return {
        "court": "eaeu_court",
        "query": q,
        "search_channel": kanal,
        "total": len(sonuclar),
        "returned": len(kesilmis),
        "results": kesilmis,
        "source_url": BASE + LISTE_YOL,
        "notes": [ATIF_NOTU],
    }


def _pdf_sirala(pdf_yollari: List[str]) -> List[str]:
    def puan(yol: str) -> Tuple[int, int]:
        ad = urllib.parse.unquote(yol).rsplit("/", 1)[-1].lower()
        for idx, k in enumerate(_ONCELIKLI_PDF):
            if k in ad:
                return (0, idx)
        return (1, 0)
    return sorted(pdf_yollari, key=puan)


def _slug_coz(decision_id: str) -> str:
    ham = (decision_id or "").strip()
    if ham.lower().startswith("eaeu:"):
        ham = ham[5:].strip()
    if ham.startswith(BASE + LISTE_YOL):
        ham = ham[len(BASE + LISTE_YOL):]
    elif ham.startswith(LISTE_YOL):
        ham = ham[len(LISTE_YOL):]
    ham = ham.strip("/")
    if not _SLUG_RE.match(ham) or ".." in ham or "/" in ham:
        raise ck.KaynakHatasi(
            "BAD_REQUEST",
            "invalid EAEU decision_id. Expected format: 'eaeu:C-8.24'.",
            BASE + LISTE_YOL,
        )
    return ham


def getir(decision_id: str, document_index: int = 0, find: str = "", offset: int = 0,
          max_chars: int = 20000) -> Dict[str, Any]:
    """Tek bir EAEU Mahkemesi dava kartini acar ve secilen karar PDF'inden tam metni cikarir."""
    slug = _slug_coz(decision_id)
    temiz_slug = urllib.parse.quote(urllib.parse.unquote(slug), safe="._-")
    kart_url = "%s%s%s/" % (BASE, LISTE_YOL, temiz_slug)
    sayfa = ck.metin_al("GET", kart_url, izinli=IZINLI, kabul="text/html", zaman_asimi=25.0)

    m_h1 = _H1_RE.search(sayfa)
    baslik = " ".join(ck.html_metne(m_h1.group(1)).split()) if m_h1 else slug

    ham_pdfler: List[str] = []
    for p in _PDF_LINK.findall(sayfa):
        temiz_p = _html.unescape(p)
        if temiz_p not in ham_pdfler:
            ham_pdfler.append(temiz_p)
    sirali_pdfler = _pdf_sirala(ham_pdfler)

    mevcut_belgeler = [
        {
            "index": i,
            "name": urllib.parse.unquote(p).rsplit("/", 1)[-1],
            "url": BASE + urllib.parse.quote(urllib.parse.unquote(p), safe="/:@!$&'()*+,;=-._~"),
        }
        for i, p in enumerate(sirali_pdfler)
    ]

    out: Dict[str, Any] = {
        "found": True,
        "court": "eaeu_court",
        "court_name": "Суд Евразийского экономического союза",
        "decision_id": "eaeu:" + slug,
        "title": baslik,
        "baglayicilik": "yol gösterici",
        "source_url": kart_url,
        "available_documents": mevcut_belgeler,
        "citation": "Суд ЕАЭС, %s" % baslik[:160],
        "notes": [ATIF_NOTU],
    }

    if not mevcut_belgeler:
        duz = ck.html_metne(sayfa)
        if not duz:
            out["text_available"] = False
            out.update(ck.uc_dil(ck.UYARI, kart_url, "METIN_YOK"))
            return out
        out["text_source"] = "html_card"
        out["text_available"] = True
        if find:
            out["matches"] = pdf_oku.icinde_bul(duz, find)
        out.update(ck.parcala(duz, offset, max_chars))
        return out

    idx = ck.tam_sayi(document_index, 0, 0, len(mevcut_belgeler) - 1)
    secilen = mevcut_belgeler[idx]
    pdf_url = secilen["url"]
    out["selected_document"] = secilen
    out["pdf_url"] = pdf_url

    metin = pdf_oku.onbellek_al(pdf_url)
    if not metin:
        _, _, pdf_bayt = ck.istek(
            "GET", pdf_url, izinli=IZINLI, kabul="application/pdf",
            zaman_asimi=60.0, en_cok_bayt=24 * 1024 * 1024,
        )
        try:
            metin = pdf_oku.pdf_metni(pdf_url, pdf_bayt)
        except Exception as exc:  # noqa: BLE001
            raise ck.KaynakHatasi("UPSTREAM_ERROR", "EAEU PDF metni okunamadi (%s)" % type(exc).__name__, kart_url) from None

    if not metin:
        out["text_available"] = False
        out.update(ck.uc_dil(ck.UYARI, pdf_url, "METIN_YOK"))
        return out
    out["text_source"] = "pdf"
    out["text_available"] = True
    if find:
        out["matches"] = pdf_oku.icinde_bul(metin, find)
    out.update(ck.parcala(metin, offset, max_chars))
    return out
