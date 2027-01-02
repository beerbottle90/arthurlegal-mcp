"""Resmî Gazete izi: hangi yayın hangi kanuna dokunuyor (``mevzuat_onbellek`` kayıtlarının güncelliği için).

Kaynak modülü değildir (``sources.MODULES``'ta yok, araç açmaz). Bir kanun istendiğinde, süresi yaklaşan günler tek bir
arka plan iş parçacığında okunur; araç cevabı yalnız elindeki kayıt denetim beklediğinde en çok ``BEKLE_S`` bekler.

Okunan: günün asıl ve mükerrer fihristi (geçmiş gün ``rg_onbellek`` kaydından); KANUN bölümündeki kanunların metni
ve AYM'nin norm denetimi kararları, yayın başına bir kez. AYM kararının metni AYM karar bankasından karar numarasıyla
okunur: Resmî Gazete'deki karar PDF'leri taranmış görüntüdür (RG 02.12.2026, S. 33448'de ölçüldü). Milletlerarası andlaşma onay kanunları ve bireysel
başvuru kararları okunmaz. Cumhurbaşkanı kararı başlığında bir kanunu numarasıyla anıyorsa o kanunun kaydı düşer
(ör. 4760 sayılı Kanuna ekli listeler), metni okunmaz ve uyarı üretmez.

Yük: ``net.Http`` sınırlarına ek olarak bu modül işlem başına günde en çok ``GUNLUK_ISTEK`` istek yapar; bir hatada o
turu bırakır, ``HATA_ARASI_S`` geçmeden yeniden denemez.
"""

from __future__ import annotations

import re
import sys
import threading
import time
from datetime import date as _date
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import mevzuat_onbellek as mo
from net import HttpError, decode
from sources import anayasa as ay, resmi_gazete as rg
from textx import html_to_text, pdf_to_text, tr_fold

GUNLUK_ISTEK = 80                   # RG'nin günlük sınırı makine başına 750
GERIYE_TUR = 6                      # bir turda geriye bakıştan okunacak en çok gün
TUR_ARASI_S = 60.0                  # başarılı turdan sonra yeniden bakma aralığı
HATA_ARASI_S = 1800.0
ISTEK_SURESI_S = 20.0
BEKLE_S = 15.0
MUKERRER_AZAMI = 5

_FIHRIST = re.compile(r"Tarihli\s+ve\s+\d+\s+Sayılı\s+Resm", re.S)
_NO = re.compile(r"(?<![\d/.])(\d{2,5})\s+say[ıi]l[ıi]", re.I)
_FIIL = (r"(?:de[ğg]i[şs]tirilmi[şs]|eklenmi[şs]|kald[ıi]r[ıi]lm[ıi][şs]|[çc][ıi]kar[ıi]lm[ıi][şs]|"
         r"d[üu]zenlenmi[şs]|konulmu[şs]|ettirilmi[şs])")
# "MADDE 3- 22/5/2003 tarihli ve 4857 sayılı ..." ya da "MADDE 3- 4857 sayılı ...": değiştiren maddenin başı.
_MADDE_BASI = re.compile(r"(?:^|\n)\s*(?:GE[ÇC][İI]C[İI]\s+)?MADDE\s+\d+\s*[-–—]\s*(?:\(\d+\)\s*)?"
                         r"(?:\d{1,2}/\d{1,2}/\d{4}\s+tarihli\s+ve\s+)?(\d{2,5})\s+say[ıi]l[ıi]", re.I)
_HUKUM = re.compile(r"(?m)^\s*[IVX]+\.\s*H[ÜU]K[ÜU]M\s*$")
_HUKUM_SONU = re.compile(r"KAR[ŞS]I\s*OY|AYRI[ŞS]IK\s+G[ÖO]R[ÜU][ŞS]|EK\s+GEREK[ÇC]E|FARKLI\s+GEREK[ÇC]E")
_IPTAL = re.compile(r"[İI]PTAL(?:LER)?[İI]NE|DURDURULMASINA")
# İptal edilen kanun olmayan anmalar: 6216'nın dayanak gösterilmesi (m. 66 erteleme; "43. maddesinin (4) numaralı
# fıkrası gereğince", K. 2026/149) ve kuralı getiren değişiklik kanunu ("6487 sayılı Kanun'un 21. maddesiyle ...
# değiştirilen"). 6216'nın kendi kuralı iptal edilirse anma düşmez.
_ARA = r"(?:(?!say[ıi]l[ıi])[^.;]){0,160}?"
_USUL = re.compile(r"6216\s+say[ıi]l[ıi]" + _ARA + r"(?:66\.|\d+\.\s+madde" + _ARA + r"(?:gere[ğg]ince|uyar[ıi]nca))"
                   r"|\d{3,5}\s+say[ıi]l[ıi]" + _ARA + r"\d+\.\s+maddesiyle", re.I)

UYARI: Dict[str, Dict[str, str]] = {
    "RI": {"tr": "UYARI: Resmî Gazete'de bu kanunu değiştiren ya da iptal eden, metne henüz işlenmemiş olabilecek yayın "
                 "var; bu cevaptaki metin eski olabilir. Resmî Gazete metnini esas alınız: {0}",
           "az": "XƏBƏRDARLIQ: Rəsmi Qəzetdə bu qanunu dəyişdirən və ya ləğv edən, mətnə hələ daxil edilməmiş ola bilən "
                 "dərc var; bu cavabdakı mətn köhnə ola bilər. Rəsmi Qəzetin mətnini əsas götürün: {0}",
           "en": "WARNING: the Official Gazette has published an act amending or annulling provisions of this law that "
                 "may not yet be reflected in the text; the text in this answer may be outdated. Rely on the Gazette text: {0}"}}


class _Okunamadi(Exception):
    """Sayfa geldi ama fihrist değil (bakım ya da hata sayfası)."""


_kilit = threading.Lock()
_durum: Dict[str, Any] = {"bitti": None, "sonraki": 0.0, "gun": None, "istek": 0}


def sifirla() -> None:
    """Testler için: iş parçacığı ve istek sayacı durumu."""
    with _kilit:
        _durum.update(bitti=None, sonraki=0.0, gun=None, istek=0)


def _al(url: str) -> Tuple[bytes, Dict[str, Any]]:
    bugun = mo.gunu(mo._simdi())
    with _kilit:
        if _durum["gun"] != bugun:
            _durum.update(gun=bugun, istek=0)
        if _durum["istek"] >= GUNLUK_ISTEK:
            raise HttpError(429, url, "kanun güncellik denetiminin günlük RG payı doldu".encode("utf-8"))
        _durum["istek"] += 1
    _, hdrs, body, _ = rg._http.request("GET", url, timeout=ISTEK_SURESI_S, retries=0)
    return body, hdrs


def _fihrist(d: _date, muk: int) -> Optional[Tuple[str, List[Dict[str, Any]]]]:
    """(künye, kalemler); o sayı yoksa None."""
    url = rg._day_url(d, muk)

    def indir() -> str:
        body, hdrs = _al(url)
        return decode(body, hdrs)
    try:
        html = rg.gun_sayfasi(d, url, indir).html
    except HttpError as exc:
        if exc.status == 404:
            return None
        raise
    html = re.sub(r"<script.*?</script>", "", html, flags=re.S)
    kalemler = rg._kalemler(html, url)
    if not kalemler or not _FIHRIST.search(html):
        raise _Okunamadi(url)
    m = re.search(r"Tarihli\s+ve\s+(\d+)\s+Sayılı", html)
    return "RG %s, S. %s%s" % (d.strftime("%d.%m.%Y"), m.group(1) if m else "?", " (Mükerrer)" if muk else ""), kalemler


def _sinifla(it: Dict[str, Any]) -> Tuple[str, str]:
    """(tür, metinde aranacak işaret); kanunlara dokunmayan kalemde ("", "")."""
    bolum, baslik = " ".join(tr_fold(it.get("section") or "").split()), " ".join(tr_fold(it.get("title") or "").split())
    if it.get("kanun_no") or rg._KANUN_BOLUMU.match(bolum):
        return ("", "") if "uygun bulun" in baslik else ("KANUN", str(it.get("kanun_no") or ""))
    if "anayasa mahkemesi" in bolum or baslik.startswith("anayasa mahkemesi"):
        if "basvuru" in baslik:
            return "", ""
        k = rg._IBK_K.search(it.get("title") or "")
        return "AYM kararı", re.sub(r"\s+", "", k.group(1)) if k else ""
    if bolum.startswith("cumhurbaskani karar"):
        return "CB kararı", ""
    return "", ""


def _metin(url: str) -> str:
    if not rg._rg_adresi(url):
        return ""
    body, hdrs = _al(url)
    if "pdf" in (hdrs.get("Content-Type") or "").lower() or url.lower().endswith(".pdf"):
        return pdf_to_text(body)[0]
    return html_to_text(decode(body, hdrs))


def kanun_dokunan(metin: str) -> Optional[Tuple[Set[str], Set[str]]]:
    """(anılan kanunlar, değiştirilen kanunlar). Metin kanun gibi görünmüyorsa None (okunamadı)."""
    if len(metin) < 200 or not re.search(r"MADDE\s+\d+", metin, re.I):
        return None
    anilan = set(_NO.findall(metin))
    degisen = set(_MADDE_BASI.findall(metin))
    for no in anilan - degisen:
        if re.search(r"(?<![\d/.])%s\s+say[ıi]l[ıi][^.]{0,1500}?%s" % (no, _FIIL), metin, re.I):
            degisen.add(no)
    return anilan, degisen


def aym_dokunan(metin: str) -> Optional[Tuple[Set[str], Set[str]]]:
    """Norm denetimi kararının HÜKÜM bölümünde iptal ya da yürürlüğü durdurma varsa orada anılan kanunlar. Hüküm
    başlığı bulunamazsa None (okunamadı); ret kararı hiçbir kanuna dokunmaz."""
    basliklar = list(_HUKUM.finditer(metin or ""))
    if not basliklar:
        return None
    bas = basliklar[-1].end()
    son = _HUKUM_SONU.search(metin, bas)
    bolum = metin[bas:son.start() if son else len(metin)]
    if not _IPTAL.search(bolum):
        return set(), set()
    anilan, degisen = set(_NO.findall(bolum)), set(_NO.findall(_USUL.sub(" ", bolum)))
    if not degisen and "kararname" not in tr_fold(bolum):
        return None                                 # iptal var ama hangi kanun olduğu okunamadı
    return anilan, degisen


def _aym_oku(karar_no: str) -> Optional[Tuple[Set[str], Set[str]]]:
    """AYM karar bankasından, karar numarasıyla. Karar bankada yoksa ya da banka yanıt vermezse None (okunamadı)."""
    if not karar_no:
        return None
    govde = {"kararTipi": "NormDenetimi", "page": 1, "size": 5}
    try:
        satirlar = (ay._http.post_json(ay.NORM_HOST + ay.PATH, dict(govde, kararNo=karar_no)) or {}).get("data") or []
        r = next((x for x in satirlar if re.sub(r"\s+", "", str(x.get("kararNo") or "")) == karar_no), None)
        if r is None:
            return None
        sonuc = tr_fold(ay._sonuc(r))
        if "ret" in sonuc.split() and "iptal" not in sonuc:
            return set(), set()
        tam = (ay._http.post_json(ay.NORM_HOST + ay.PATH, dict(govde, id=r.get("id"), size=1)) or {}).get("data") or []
        d = aym_dokunan(ay.html_to_text(tam[0].get("icerik") or "")) if tam else None
        return None if d == (set(), set()) and "iptal" in sonuc else d      # etiket iptal, hüküm okunamadı
    except HttpError:
        return None


def _gunu_oku(d: _date, dustu: Callable[[Set[str]], None]) -> None:
    for muk in range(MUKERRER_AZAMI + 1):
        f = _fihrist(d, muk)
        if f is None:
            break
        kunye, kalemler = f
        for it in kalemler:
            tur, isaret = _sinifla(it)
            url, baslik = it.get("url") or "", " ".join((it.get("title") or "").split())
            if not tur:
                continue
            anahtar = url or "%s#%s" % (rg._day_url(d, muk), baslik[:80])
            if not mo.yayin_okunmali(anahtar):
                continue
            sonuc: Optional[Tuple[Set[str], Set[str]]]
            if tur == "CB kararı":
                sonuc = set(re.findall(r"(?<![\d/.])(\d{3,5})\s+say[ıi]l[ıi][^()]*?kanun", baslik, re.I)), set()
            elif tur == "AYM kararı":
                sonuc = _aym_oku(isaret)
            else:
                try:
                    metin = _metin(url)
                except HttpError as exc:
                    if exc.status in (0, 429) or exc.status >= 500:
                        raise                       # Resmî Gazete yanıt vermiyor: gün okunmuş sayılmaz
                    metin = ""
                sonuc = kanun_dokunan(metin)
            if sonuc and sonuc[0]:
                # Önce kayıt düşer, sonra yayın okunmuş yazılır: arada kesilirse yayın yeniden okunur.
                mo.dusur(sonuc[0], d)
                dustu(sonuc[0])
            mo.yayin_yaz(anahtar, d, kunye, baslik, tur, isaret, None if sonuc is None else sonuc[1])
    mo.gun_yaz(d)


def _tur_at(dustu: Callable[[Set[str]], None], bitti: threading.Event, gunler: List[_date], geri: List[_date]) -> None:
    ara = TUR_ARASI_S
    try:
        for i, d in enumerate(gunler + geri[:GERIYE_TUR]):
            if i == len(gunler):
                bitti.set()                         # bekleyen araç geriye bakışın kalanını beklemesin
            _gunu_oku(d, dustu)
    except Exception as exc:  # noqa: BLE001 (gün okunmuş sayılmaz; kayıtlar kısa ömürle kullanılır)
        ara = HATA_ARASI_S
        sys.stderr.write("rg_izi: okunamadi: %s\n" % str(exc)[:200])
    finally:
        with _kilit:
            _durum.update(bitti=None, sonraki=time.monotonic() + ara)
        bitti.set()


def tetikle(dustu: Callable[[Set[str]], None], bekle_s: float = 0.0) -> None:
    """Okunacak gün varsa arka planda okumayı başlatır (aynı anda tek tur); ``bekle_s`` kadar bitmesini bekler."""
    with _kilit:
        bitti = _durum["bitti"]
        if bitti is None:
            if time.monotonic() < _durum["sonraki"] or not mo.yol():
                return
            gunler, geri = mo.okunacak_gunler()
            if not gunler and not geri:
                _durum["sonraki"] = time.monotonic() + TUR_ARASI_S
                return
            bitti = _durum["bitti"] = threading.Event()
            threading.Thread(target=_tur_at, args=(dustu, bitti, gunler, geri), daemon=True, name="rg_izi").start()
    if bekle_s > 0:
        bitti.wait(bekle_s)
