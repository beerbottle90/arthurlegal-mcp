"""Geçmiş günlerin Resmî Gazete fihrist sayfaları: bir kez okunur, diskte saklanır.

Fihrist her çağrıda yeniden indiriliyordu: güncellik denetimi gün başına iki istek (asıl ve mükerrer), tarama gün
başına bir istek. 25.12.2026'da makine başına 750 istekli günlük sınır doldu ve bütün kullanıcılar için Resmî Gazete
o gün kapandı. Yayımlanmış bir günün fihristi değişmediği için aynı sayfayı yeniden istemek gerekmez.

Kurallar:

* Bugün ve önceki iki gün her zaman canlı okunur, hiç saklanmaz (akşam ya da gece çıkan mükerrer sayı kaçmasın).
* Sayfa yalnız gerçekten fihristse saklanır: Resmî Gazete başlığı, sayısı ve en az bir kalemi olmalı. Bakım ya da
  hata sayfası saklanmaz.
* "O gün yok" cevabı (404) yalnız 24 saat saklanır; yanlış bir 404 bir günü uzun süre görünmez yapmasın.
* Sayfa 30 günde bir yeniden istenir. Resmî Gazete o an cevap vermezse eldeki kopya kullanılır.
* Diğer hatalar (429, 5xx, zaman aşımı) hiç saklanmaz ve "o gün yok" sayılmaz.

Yer: ``RG_ONBELLEK_PATH`` (``off`` kapatır). Yoksa içtihat önbelleğinin yanında (Fly'da ``/onbellek`` birimi, makine
başına ayrı). İkisi de ayarlı değilse kapalıdır ve her gün canlı okunur. Yalnız resmî sayfa ve okunduğu an yazılır;
arama metni, kullanıcı ya da oturum bilgisi yazılmaz. Dosya açılamazsa araçlar eskisi gibi canlı okur.
"""

from __future__ import annotations

import os
import re
import sqlite3
import sys
import time
import zlib
from datetime import date as _date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, NamedTuple, Optional

import ictihat_onbellek
from net import HttpError

DOSYA_ADI = "rg_fihrist.db"
CANLI_GUN = 2                       # bugün ve önceki bu kadar gün hep canlı
SAYFA_OMRU_S = 30 * 86400.0
YOK_OMRU_S = 86400.0
_TR = timezone(timedelta(hours=3))
_BASLIK = re.compile(r"Tarihli\s+ve\s+\d+\s+Sayılı\s+Resm", re.S)
_KAPALI = ("off", "0", "kapali", "kapalı")


class Sayfa(NamedTuple):
    html: str
    okundu: str                     # kayıttan geldiyse okunduğu gün (YYYY-MM-DD), canlıysa ""


def _simdi() -> float:
    return time.time()


def _gun(ts: float) -> _date:
    return datetime.fromtimestamp(ts, _TR).date()


def yol() -> str:
    """Kayıt dosyası; kapalıysa "". Klasör burada oluşturulmaz (birim bağlı değilse kalıcı sanılmasın)."""
    p = (os.environ.get("RG_ONBELLEK_PATH") or "").strip()
    if p.lower() in _KAPALI:
        return ""
    if not p:
        if not (os.environ.get("ICTIHAT_ONBELLEK_PATH") or "").strip():
            return ""
        komsu = ictihat_onbellek.yol()
        p = os.path.join(os.path.dirname(os.path.abspath(komsu)), DOSYA_ADI) if komsu else ""
    return p if p and os.path.isdir(os.path.dirname(os.path.abspath(p))) else ""


def _calistir(is_: Callable[[sqlite3.Connection], Any]) -> Any:
    """Kısa ömürlü bağlantı (sunucu her isteği ayrı iş parçacığında karşılar). Hata aracı bozmaz: None döner."""
    p = yol()
    if not p:
        return None
    try:
        db = sqlite3.connect(p, timeout=5)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS sayfa (url TEXT PRIMARY KEY, govde BLOB, okundu REAL NOT NULL)")
            with db:
                return is_(db)
        finally:
            db.close()
    except (sqlite3.Error, OSError, zlib.error, UnicodeDecodeError) as exc:
        sys.stderr.write("rg_onbellek: kullanilamadi (%s): %s\n" % (p, exc))
        return None


def _oku(url: str) -> Optional[tuple]:
    def is_(db):
        r = db.execute("SELECT govde, okundu FROM sayfa WHERE url = ?", (url,)).fetchone()
        return None if r is None else (None if r[0] is None else zlib.decompress(r[0]).decode("utf-8"), r[1])
    return _calistir(is_)


def _yaz(url: str, html: Optional[str]) -> None:
    govde = None if html is None else zlib.compress(html.encode("utf-8"), 6)
    _calistir(lambda db: db.execute("INSERT OR REPLACE INTO sayfa(url, govde, okundu) VALUES(?,?,?)",
                                    (url, govde, _simdi())))


def getir(gun: _date, url: str, indir: Callable[[], str], kalem_var: Callable[[str], bool]) -> Sayfa:
    """Günün fihrist sayfası: geçerli kayıt varsa oradan, yoksa ``indir()`` ile. O gün Gazete yoksa ``indir`` gibi
    ``HttpError(404)`` yükseltir; öteki hatalar olduğu gibi geçer."""
    simdi = _simdi()
    if gun >= _gun(simdi) - timedelta(days=CANLI_GUN) or not yol():
        return Sayfa(indir(), "")
    kayit = _oku(url)
    if kayit is not None:
        html, okundu = kayit
        if simdi - okundu < (YOK_OMRU_S if html is None else SAYFA_OMRU_S):
            if html is None:
                raise HttpError(404, url, "kayıt: bu tarihte Resmî Gazete yok".encode("utf-8"))
            return Sayfa(html, _gun(okundu).isoformat())
    try:
        yeni = indir()
    except HttpError as exc:
        if exc.status == 404:
            _yaz(url, None)
        elif kayit is not None and kayit[0] is not None:
            return Sayfa(kayit[0], _gun(kayit[1]).isoformat())
        raise
    if _BASLIK.search(yeni) and kalem_var(yeni):
        _yaz(url, yeni)
    return Sayfa(yeni, "")


def durum() -> Dict[str, Any]:
    """``status`` için: açık mı, kaç sayfa ve kaç "o gün yok" kaydı var."""
    p = yol()
    if not p:
        return {"acik": False}
    r = _calistir(lambda db: db.execute("SELECT COUNT(govde), COUNT(*) - COUNT(govde) FROM sayfa").fetchone())
    if r is None:
        return {"acik": True, "error": "kayıt dosyası açılamadı; fihrist canlı okunuyor"}
    return {"acik": True, "sayfa": r[0], "yok_kaydi": r[1], "boyut_kb": round(os.path.getsize(p) / 1024)}
