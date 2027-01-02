"""PDF metin okuma ve uzun metin icinde arama yardimcilari (agsiz, is parcacigi guvenli).

PDFium birincil okuma motorudur (ukcases.py ile ayni kilitli desen); kurulu degilse pypdf yedek olur.
"""

from __future__ import annotations

import io
import re
import threading
from collections import OrderedDict
from typing import Any, Dict, List

_PDFIUM_KILIT = threading.Lock()
_ONBELLEK_KILIT = threading.Lock()
_ONBELLEK: "OrderedDict[str, str]" = OrderedDict()
_EN_COK_KAYIT = 8
_EN_COK_SAYFA = 600


def pdf_sayfalari(veri: bytes, en_cok_sayfa: int = _EN_COK_SAYFA) -> List[str]:
    """PDF baytlarindan sayfa metinlerini cikarir."""
    if not veri or not veri[:16].lstrip().startswith(b"%PDF"):
        raise ValueError("gecerli PDF belgesi degil")
    try:
        import pypdfium2
    except ImportError:
        import pypdf
        okuyucu = pypdf.PdfReader(io.BytesIO(veri))
        return [(s.extract_text() or "").replace("\r\n", "\n") for s in okuyucu.pages[:en_cok_sayfa]]
    with _PDFIUM_KILIT:
        belge = pypdfium2.PdfDocument(veri)
        try:
            sayfalar: List[str] = []
            for i in range(min(len(belge), en_cok_sayfa)):
                sayfa = belge[i]
                metin = sayfa.get_textpage()
                sayfalar.append(metin.get_text_range().replace("\r\n", "\n").replace("\ufffe", "-"))
                metin.close()
                sayfa.close()
            return sayfalar
        finally:
            belge.close()


def pdf_metni(anahtar: str, veri: bytes, en_cok_sayfa: int = _EN_COK_SAYFA) -> str:
    """PDF baytlarini tek temiz metne cevirir ve kisa bellek onbelleginde tutar."""
    with _ONBELLEK_KILIT:
        if anahtar in _ONBELLEK:
            _ONBELLEK.move_to_end(anahtar)
            return _ONBELLEK[anahtar]
    sayfalar = pdf_sayfalari(veri, en_cok_sayfa=en_cok_sayfa)
    temiz = "\n\n".join(s.strip() for s in sayfalar if s.strip())
    temiz = re.sub(r"\n{3,}", "\n\n", temiz).strip()
    if anahtar:
        with _ONBELLEK_KILIT:
            _ONBELLEK[anahtar] = temiz
            _ONBELLEK.move_to_end(anahtar)
            while len(_ONBELLEK) > _EN_COK_KAYIT:
                _ONBELLEK.popitem(last=False)
    return temiz


def onbellek_al(anahtar: str) -> str:
    with _ONBELLEK_KILIT:
        if anahtar in _ONBELLEK:
            _ONBELLEK.move_to_end(anahtar)
            return _ONBELLEK[anahtar]
    return ""


def onbellegi_bosalt() -> None:
    with _ONBELLEK_KILIT:
        _ONBELLEK.clear()


def icinde_bul(metin: str, ifade: str, en_cok: int = 12, baglam: int = 160) -> List[Dict[str, Any]]:
    """Uzun metinde bir ifadenin gectigi yerleri offset ve kisa baglamla dondurur."""
    ifade = " ".join((ifade or "").split())
    if not ifade or not metin:
        return []
    out: List[Dict[str, Any]] = []
    desen = re.compile(re.escape(ifade), re.IGNORECASE)
    for m in desen.finditer(metin):
        bas = max(0, m.start() - baglam)
        son = min(len(metin), m.end() + baglam)
        out.append({
            "offset": m.start(),
            "snippet": " ".join(metin[bas:son].split()),
        })
        if len(out) >= en_cok:
            break
    return out
