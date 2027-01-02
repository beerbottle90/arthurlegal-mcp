"""Kanun metinlerinin kalıcı kaydı: tam metin, madde ağacı ve künye bir kez alınır, diskte en çok 7 gün durur.

Bellekteki kayıt (``bedesten_mevzuat._CACHE``) her dağıtımda siliniyor ve metni 6 saatte bir yeniden istiyordu; bir
kanunun ilk maddesi 3-4 Bedesten isteği harcıyordu (arthurlegal-ofis #38). Kayıt burada durduğu sürece aynı kanunun
bütün maddeleri Bedesten'e istek göndermez.

Eski metin güncelmiş gibi sunulmasın diye (Resmî Gazete'yi ``sources/rg_izi.py`` okur, sonucunu buraya yazar):

* Kaydın gününden bugüne bütün Resmî Gazete günleri ve ondan önceki ``GERIYE_GUN`` gün okunmuşsa kayıt en çok 7 gün
  kullanılır. Geriye bakış gerekir, çünkü Bedesten değişikliği haftalarca geç işleyebiliyor.
* Bu günlerden biri okunamadıysa kayıt yalnız kısa ömür boyunca (metin 6, ağaç ve künye 24 saat: bellekteki bugünkü
  süreler) kullanılır, sonra Bedesten'den yeniden okunur. Yani Resmî Gazete okunamazsa davranış bugünkü gibidir.
* Kanunu anan yeni bir kanun ya da AYM iptali yayımlanınca kanunun bütün kayıtları silinir (``dusur``).
* Yayımlanmış değişiklik metinde henüz yoksa (``islenmemis``) metin yine kısa ömürlüdür ve cevap uyarı taşır.

Yalnız türü KANUN olan kayıt saklanır. Yer: ``MEVZUAT_ONBELLEK_PATH`` (``off`` kapatır); yoksa içtihat önbelleğinin
yanında (Fly'da ``/onbellek`` birimi, makine başına ayrı); o da ayarlı değilse kapalıdır. Yalnız resmî metin, resmî
künye, Resmî Gazete yayınlarının künyesi ve okunma zamanları yazılır; arama metni, kullanıcı ya da oturum bilgisi
yazılmaz. Dosya açılamazsa araçlar eskisi gibi canlı okur.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import time
import zlib
from datetime import date as _date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import ictihat_onbellek

DOSYA_ADI = "mevzuat.db"
SURUM = 1                           # biçim ya da metin çözümleme değişirse artırılır: eski kayıtlar silinir
AZAMI_OMUR_S = 7 * 86400.0
GERIYE_GUN = 45                     # Bedesten gecikmesi 39 gün ölçüldü (26.10.2026: en yeni kayıt 17.09.2026)
KESIN_GUN = 2                       # gün bitince geç çıkan mükerrer için bu kadar gün daha yeniden okunur
BUGUN_OMRU_S = 6 * 3600.0           # bugünün fihristi en çok bu kadar eski olabilir
DUN_OMRU_S = 24 * 3600.0            # kesinleşmemiş geçmiş günlerin fihristi
DENEME_AZAMI = 4                    # yayın metni bu kadar okunamazsa geriye bakışı tutmaz, cevapta yazılır
DENEME_ARASI_S = 12 * 3600.0        # AYM kararı kendi bankasına Resmî Gazete'den sonra girebilir
YAYIN_GUN = 120                     # yayın ve gün kayıtları bu kadar gün durur
AZAMI_BAYT = int(float(os.environ.get("MEVZUAT_ONBELLEK_MB") or 100) * 1024 * 1024)
_TR = timezone(timedelta(hours=3))
_KAPALI = ("off", "0", "kapali", "kapalı")
_SEMA = """
CREATE TABLE IF NOT EXISTS kayit (tur TEXT, anahtar TEXT, mid TEXT NOT NULL, no TEXT NOT NULL, govde BLOB NOT NULL,
    alindi REAL NOT NULL, PRIMARY KEY (tur, anahtar));
CREATE INDEX IF NOT EXISTS kayit_no ON kayit(no);
CREATE TABLE IF NOT EXISTS rg_gun (gun TEXT PRIMARY KEY, okundu REAL NOT NULL);
CREATE TABLE IF NOT EXISTS rg_yayin (url TEXT PRIMARY KEY, gun TEXT NOT NULL, kunye TEXT, baslik TEXT, tur TEXT,
    isaret TEXT, degistiren TEXT, okundu INTEGER NOT NULL, deneme INTEGER NOT NULL, denendi REAL NOT NULL);
"""


def _simdi() -> float:
    return time.time()


def gunu(ts: float) -> _date:
    """Zaman damgasının Türkiye günü."""
    return datetime.fromtimestamp(ts, _TR).date()


def tarih_saat(ts: float) -> str:
    return datetime.fromtimestamp(ts, _TR).strftime("%d.%m.%Y %H:%M")


def yol() -> str:
    """Kayıt dosyası; kapalıysa "". Klasör burada oluşturulmaz (birim bağlı değilse kalıcı sanılmasın)."""
    p = (os.environ.get("MEVZUAT_ONBELLEK_PATH") or "").strip()
    if p.lower() in _KAPALI:
        return ""
    if not p:
        if not (os.environ.get("ICTIHAT_ONBELLEK_PATH") or "").strip():
            return ""
        komsu = ictihat_onbellek.yol()
        p = os.path.join(os.path.dirname(os.path.abspath(komsu)), DOSYA_ADI) if komsu else ""
    return p if p and os.path.isdir(os.path.dirname(os.path.abspath(p))) else ""


def _calistir(is_: Callable[[sqlite3.Connection], Any], hata: Any = None) -> Any:
    """Kısa ömürlü bağlantı (sunucu her isteği ayrı iş parçacığında karşılar). Hata aracı bozmaz: ``hata`` döner."""
    p = yol()
    if not p:
        return hata
    try:
        db = sqlite3.connect(p, timeout=5)
        try:
            # Dosyanın kesin üst sınırı (içerik sınırının üstünde küçük pay: dizin ve boş sayfalar).
            db.execute("PRAGMA max_page_count = %d" % (AZAMI_BAYT * 5 // 4 // 4096 + 64))
            if db.execute("PRAGMA user_version").fetchone()[0] != SURUM:
                db.executescript("DROP TABLE IF EXISTS kayit; DROP TABLE IF EXISTS rg_gun; "
                                 "DROP TABLE IF EXISTS rg_yayin;" + _SEMA + "PRAGMA user_version = %d;" % SURUM)
            with db:
                return is_(db)
        finally:
            db.close()
    except (sqlite3.Error, OSError, zlib.error, ValueError) as exc:
        sys.stderr.write("mevzuat_onbellek: kullanilamadi (%s): %s\n" % (p, exc))
        return hata


def acik() -> bool:
    """Yol ayarlı ve dosya gerçekten açılıyor. Açılamıyorsa araçlar eskisi gibi çalışır."""
    return bool(_calistir(lambda db: True, False))


# --------------------------------------------------------------------------- #
# Kanun kayıtları                                                              #
# --------------------------------------------------------------------------- #
def yaz(tur: str, anahtar: str, mid: str, no: str, deger: Any) -> None:
    """``tur``: METIN, AGAC ya da KUNYE. Boş değer yazılmaz. Yer dolunca en eski kayıtlar silinir."""
    if not deger or not mid or not no:
        return
    govde = zlib.compress(json.dumps(deger, ensure_ascii=False).encode("utf-8"), 6)
    if len(govde) > AZAMI_BAYT:
        return

    def is_(db: sqlite3.Connection) -> None:
        db.execute("DELETE FROM kayit WHERE (tur = ? AND anahtar = ?) OR alindi < ?",
                   (tur, anahtar, _simdi() - AZAMI_OMUR_S))
        toplam = db.execute("SELECT COALESCE(SUM(LENGTH(govde)), 0) FROM kayit").fetchone()[0]
        if toplam + len(govde) > AZAMI_BAYT:
            for rid, boy in db.execute("SELECT rowid, LENGTH(govde) FROM kayit ORDER BY alindi").fetchall():
                db.execute("DELETE FROM kayit WHERE rowid = ?", (rid,))
                toplam -= boy
                if toplam + len(govde) <= AZAMI_BAYT:
                    break
        db.execute("INSERT INTO kayit(tur, anahtar, mid, no, govde, alindi) VALUES(?,?,?,?,?,?)",
                   (tur, anahtar, mid, no, govde, _simdi()))
    _calistir(is_)


def oku(tur: str, anahtar: str, kisa_omur_s: float, mid: str = "") -> Tuple[Optional[Tuple[Any, float]], bool]:
    """((değer, alındığı an) ya da None, beklemeye değer mi). İkincisi: kayıt 7 günden genç, ama Resmî Gazete
    denetimi eksik olduğu için verilmedi; denetim bitince verilebilir. ``mid`` verilirse anahtar yerine o aranır."""
    def is_(db: sqlite3.Connection) -> Tuple[Optional[Tuple[Any, float]], bool]:
        r = db.execute("SELECT govde, alindi, no FROM kayit WHERE tur = ? AND %s = ? ORDER BY alindi DESC"
                       % ("mid" if mid else "anahtar"), (tur, mid or anahtar)).fetchone()
        if r is None:
            return None, False
        govde, alindi, no = r
        yas = _simdi() - alindi
        if not 0 <= yas < AZAMI_OMUR_S:
            return None, False
        deger = json.loads(zlib.decompress(govde).decode("utf-8"))
        if yas < kisa_omur_s:
            return (deger, alindi), False
        yayin = _yayinlar(db, no)
        if tur == "METIN":
            yayin = islenmemis(yayin, deger.get("text") or "")
        if yayin:                       # değişiklik işlenirken 7 gün beklenmez
            return None, False
        return ((deger, alindi), False) if _denetim_tam(db, gunu(alindi)) else (None, True)
    return _calistir(is_, (None, False))


def dusur(numaralar: Iterable[str], gun: _date) -> int:
    """``gun`` tarihli yayının andığı kanunların, o günden önce ya da o gün alınmış bütün kayıtlarını siler."""
    nolar = sorted(set(numaralar))
    sinir = datetime(gun.year, gun.month, gun.day, tzinfo=_TR).timestamp() + 86400.0
    return _calistir(lambda db: sum(db.execute("DELETE FROM kayit WHERE no = ? AND alindi < ?", (n, sinir)).rowcount
                                    for n in nolar), 0)


# --------------------------------------------------------------------------- #
# Resmî Gazete izi (yazan: sources/rg_izi.py)                                  #
# --------------------------------------------------------------------------- #
def _kesin(gun: _date, okundu: float) -> bool:
    return gunu(okundu) >= gun + timedelta(days=KESIN_GUN)


def _taze(gun: _date, okundu: float, pay: float = 1.0) -> bool:
    simdi = _simdi()
    omur = BUGUN_OMRU_S if gun >= gunu(simdi) else DUN_OMRU_S
    return _kesin(gun, okundu) or simdi - okundu < omur * pay


def _gunler(db: sqlite3.Connection) -> Dict[str, float]:
    return dict(db.execute("SELECT gun, okundu FROM rg_gun").fetchall())


def _denetim_tam(db: sqlite3.Connection, ilk: _date) -> bool:
    """Kaydın gününden (``ilk``) bugüne her gün taze ve yayınları okunmuş; önceki ``GERIYE_GUN`` gün okunmuş."""
    bugun, okunan = gunu(_simdi()), _gunler(db)
    acikta = {g for g, in db.execute("SELECT gun FROM rg_yayin WHERE okundu = 0")}
    denenecek = {g for g, in db.execute("SELECT gun FROM rg_yayin WHERE okundu = 0 AND deneme < ?", (DENEME_AZAMI,))}
    for k in range(GERIYE_GUN + 1):
        d = bugun - timedelta(days=k)
        g = d.isoformat()
        if g not in okunan or not _taze(d, okunan[g]) or g in (acikta if d >= ilk else denenecek):
            return False
    return True


def okunacak_gunler(pay: float = 0.5) -> Tuple[List[_date], List[_date]]:
    """(öncelikli günler, geriye bakış günleri), yeniden eskiye. Öncelikli: bugünden en eski kaydın gününe, en az son
    üç gün. ``pay``: süresinin yarısı dolan gün, araç beklemeden yenilensin diye önceden listelenir."""
    def is_(db: sqlite3.Connection) -> Tuple[List[_date], List[_date]]:
        bugun, okunan = gunu(_simdi()), _gunler(db)
        en_eski = db.execute("SELECT MIN(alindi) FROM kayit WHERE alindi > ?", (_simdi() - AZAMI_OMUR_S,)).fetchone()[0]
        ilk = min(bugun - timedelta(days=KESIN_GUN), gunu(en_eski) if en_eski else bugun)
        yarim = {g for g, in db.execute("SELECT gun FROM rg_yayin WHERE okundu = 0 AND deneme < ? AND denendi < ?",
                                        (DENEME_AZAMI, _simdi() - DENEME_ARASI_S))}
        on, geri = [], []
        for k in range(GERIYE_GUN + 1):
            d = bugun - timedelta(days=k)
            g = d.isoformat()
            if g not in okunan or not _taze(d, okunan[g], pay) or g in yarim:
                (on if d >= ilk else geri).append(d)
        return on, geri
    return _calistir(is_, ([], []))


def gun_yaz(gun: _date) -> None:
    """Günün bütün sayıları okundu (metni okunamayan yayın ``rg_yayin``'de okundu=0 durur). Eski izler silinir."""
    esik = (gunu(_simdi()) - timedelta(days=YAYIN_GUN)).isoformat()

    def is_(db: sqlite3.Connection) -> None:
        db.execute("INSERT OR REPLACE INTO rg_gun(gun, okundu) VALUES(?,?)", (gun.isoformat(), _simdi()))
        db.execute("DELETE FROM rg_gun WHERE gun < ?", (esik,))
        db.execute("DELETE FROM rg_yayin WHERE gun < ?", (esik,))
    _calistir(is_)


def yayin_okunmali(url: str) -> bool:
    """Yayın hiç görülmedi ya da metni okunamadı ve yeniden denemenin zamanı geldi."""
    r = _calistir(lambda db: db.execute("SELECT okundu, deneme, denendi FROM rg_yayin WHERE url = ?", (url,)).fetchone())
    return r is None or (not r[0] and r[1] < DENEME_AZAMI and _simdi() - r[2] >= DENEME_ARASI_S)


def yayin_yaz(url: str, gun: _date, kunye: str, baslik: str, tur: str, isaret: str,
              degistiren: Optional[Iterable[str]]) -> None:
    """``isaret``: metne işlenince orada görünecek numara (kanun no ya da AYM karar no). ``degistiren``: değiştirdiği
    kanunların numaraları; None: metin okunamadı."""
    okundu = degistiren is not None
    nolar = json.dumps(sorted(set(degistiren or ())))
    _calistir(lambda db: db.execute(
        "INSERT INTO rg_yayin(url, gun, kunye, baslik, tur, isaret, degistiren, okundu, deneme, denendi) "
        "VALUES(?,?,?,?,?,?,?,?,1,?) ON CONFLICT(url) DO UPDATE SET degistiren = excluded.degistiren, "
        "okundu = excluded.okundu, deneme = deneme + 1, denendi = excluded.denendi",
        (url, gun.isoformat(), kunye, baslik, tur, isaret, nolar, int(okundu), _simdi())))


def _yayinlar(db: sqlite3.Connection, no: str) -> List[Dict[str, Any]]:
    out = []
    for r in db.execute("SELECT url, gun, kunye, baslik, tur, isaret, degistiren FROM rg_yayin WHERE okundu = 1 "
                        "ORDER BY gun"):
        if no in json.loads(r[6]):
            out.append(dict(zip(("baglanti", "rg_date", "rg", "baslik", "tur", "isaret"), r)))
    return out


def yayinlar(no: str) -> List[Dict[str, Any]]:
    """Kanunu değiştiren, son ``YAYIN_GUN`` günde Resmî Gazete'de okunmuş yayınlar."""
    return _calistir(lambda db: _yayinlar(db, no), [])


def islenmemis(yayin: List[Dict[str, Any]], text: Optional[str]) -> List[Dict[str, Any]]:
    """Metinde izi görünmeyen yayınlar. Bedesten işlediği değişikliği numarasıyla yazar ("7554/3 md.", "7554 sayılı",
    değişiklik tablosunda tek başına satır; AYM kararında "K.: 2026/48"). Metin yoksa hepsi işlenmemiş sayılır."""
    out = []
    for y in yayin:
        i = y.get("isaret") or ""
        if "/" in i:
            # yalnız "K.:" sonrası: aynı sayı başka bir kararın esas numarası olabilir ("E.: 2026/48")
            desen = r"(?<!\w)K\s*[.:]+\s*%s(?![\d/])" % r"\s*/\s*".join(re.escape(p) for p in i.split("/"))
        else:
            desen = r"(?<!\d)%s(?:\s*/|\s+say[ıi]l[ıi]|[ \t]*$)" % re.escape(i)
        if not i or not text or not re.search(desen, text, re.M | re.I):
            out.append(y)
    return out


def denetim_ozeti() -> Dict[str, Any]:
    """Cevapta yazılacak aralık: bugünden geriye kesintisiz okunmuş günler ve metni okunamayan yayınlar."""
    def is_(db: sqlite3.Connection) -> Dict[str, Any]:
        bugun, okunan = gunu(_simdi()), _gunler(db)
        bas = None
        for k in range(YAYIN_GUN):
            d = bugun - timedelta(days=k)
            g = d.isoformat()
            if g not in okunan or not _taze(d, okunan[g]):
                break
            bas = d
        return {"aralik": (bas, bugun) if bas else None,
                "okunamayan": [{"rg": k, "baslik": b, "baglanti": u} for k, b, u in db.execute(
                    "SELECT kunye, baslik, url FROM rg_yayin WHERE okundu = 0 ORDER BY gun")]}
    return _calistir(is_, {"aralik": None, "okunamayan": []})


def durum() -> Dict[str, Any]:
    """``status`` için: açık mı, kaç kayıt, Resmî Gazete denetimi tam mı."""
    p = yol()
    if not p:
        return {"acik": False}

    def is_(db: sqlite3.Connection) -> Dict[str, Any]:
        n = dict(db.execute("SELECT tur, COUNT(*) FROM kayit GROUP BY tur").fetchall())
        return {"acik": True, "metin": n.get("METIN", 0), "agac": n.get("AGAC", 0), "kunye": n.get("KUNYE", 0),
                "rg_gun": db.execute("SELECT COUNT(*) FROM rg_gun").fetchone()[0],
                "rg_okunamayan_yayin": db.execute("SELECT COUNT(*) FROM rg_yayin WHERE okundu = 0").fetchone()[0],
                "rg_denetimi_tam": _denetim_tam(db, gunu(_simdi())),
                "boyut_kb": round(os.path.getsize(p) / 1024)}
    return _calistir(is_, {"acik": True, "error": "kayıt dosyası açılamadı; metinler canlı okunuyor"})
