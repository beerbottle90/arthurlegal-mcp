"""Güncellik denetimi (T063 Kurgu 2): metne işlenmiş son değişiklikten bugüne, metne henüz işlenmemiş olabilecek
değişikliklerin adayları.

Okuma sırası (A50): metin Bedesten'den gelir; bu araç yalnız sonuca bağlanan cevapta (görüş, dilekçe, "güncel mi"
sorusu, son değişiklik yakın tarihliyse) çağrılır, her madde getirmede değil. Üç yere bakar:

1. Bedesten: kanunu numarasıyla anan ("4857 sayılı") daha yeni kanun ve KHK kayıtları. Sıra RG SAYISIyla kurulur
   (Resmî Gazete sayıları yayım sırasıyla artar); Bedesten'de RG tarihi boş kayıtlar da böylece kaçmaz.
2. Resmî Gazete fihristi: Bedesten'in kapsam sınırından sonraki günler (asıl ve mükerrer sayılar). Gün başına
   istek gider; bir çağrı en çok ``rg_gun`` gün tarar, kalan günler ``devam`` alanıyla sonraki çağrıya bırakılır.
3. AYM: kanunu numarasıyla anan norm denetimi kararlarından RG'de daha sonra yayımlananlar.

Her aday RG künyesi, bağlantı ve "metne henüz işlenmemiş olabilir" notuyla döner. Aday çıkmazsa sonuç taranan
aralığı söyler; okunamayan gün ya da kaynak varsa bunu da söyler ve asla "değişiklik yok" demez. RG'deki
değişiklik metni Bedesten metniyle çelişirse RG esas alınır (çelişki sırası RG, sonra Bedesten).
"""

from __future__ import annotations

import re
import time
from datetime import date as _date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from net import HttpError
from textx import tr_fold
from sources import Source
from sources import anayasa as ay
from sources import bedesten_mevzuat as bm
from sources import resmi_gazete as rg
from sources import normlar

class _Atla(Exception):
    """Devam çağrısında atlanan adım."""


NOT_ISLENMEMIS = "metne henüz işlenmemiş olabilir"
KURAL = ("Okuma sırası: metin Bedesten'den; bu denetim RG ve AYM'de metne işlenmemiş değişiklik arar. Çelişkide "
         "önce RG, sonra Bedesten: RG'deki değişiklik metni Bedesten metniyle çelişirse RG esas "
         "alınır ve çelişki cevapta belirtilir.")
UYARI = "UYARI: veri çekilemedi, teyidiniz gerekli: %s"

RG_GUN_VARSAYILAN = 15          # bir çağrıda taranan RG günü (asıl + mükerrer = gün başına 2 istek, 2 sn arayla)
RG_GUN_EN_COK = 30
SURE_BUTCESI_S = 80.0           # istemci yaklaşık 100 sn'de keser; RG taraması bu süreyi aşmaz
METIN_OKU_EN_COK = 6            # metni okunan en çok Bedesten adayı (her biri bir istek, 3,5 sn arayla)
RG_ISTEK_SURESI_S = 15.0        # fihrist isteği zaman aşımı (genel 60 sn; denetim bütçesi için kısa)
RG_ARDISIK_OKUNAMAYAN = 2       # art arda bu kadar gün okunamazsa tarama durur (RG erişilemiyor)

# Kanunun türüne göre onu değiştirebilecek mevzuat türleri (Bedesten tür adları).
_DEGISTIREBILEN = {"KANUN": ["KANUN", "KHK"], "KHK": ["KANUN", "KHK", "CB_KARARNAME"],
                   "CB_KARARNAME": ["KANUN", "CB_KARARNAME"]}
_MEVZUAT_TUR_KODU = {"KANUN": 1, "KHK": 4, "CB_KARARNAME": 19}

_TARIH = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b")
_YURURLUK_CUMLESI = re.compile(r"y[üu]r[üu]rl[üu][ğg]e\s+girer", re.I)
_MADDE_BASI = re.compile(r"(?:^|\n)\s*(?:MADDE|Madde)\s+\d+\s*[-–—]", re.M)
_TORBA = re.compile(r"baz[ıi]\s+kanun", re.I)
_DEGISTIRME_FIILI = (r"(?:de[ğg]i[şs]tirilmi[şs]tir|eklenmi[şs]tir|y[üu]r[üu]rl[üu]kten\s+kald[ıi]r[ıi]lm[ıi][şs]t[ıi]r|"
                     r"y[üu]r[üu]rl[üu][ğg]e\s+konulmu[şs]tur|madde\s+eklenmi[şs]tir)")


def degistirir_mi(metin: str, number: str) -> bool:
    """Metin kanunu değiştiriyor mu: '<numara> sayılı …' ile başlayan ve değiştirme fiiliyle biten cümle.
    Yalnız anan kayıt (ör. 'ilgili 1475 sayılı Kanun uyarınca') aday sayılmaz."""
    cumle = re.compile(r"(?<!\d)%s\s+say[ıi]l[ıi][^.]{0,700}?%s" % (re.escape(number), _DEGISTIRME_FIILI), re.I)
    return cumle.search(metin or "") is not None


def _rg_kunye(tarih: str, sayi: Any, mukerrer: Any = None) -> str:
    """'RG 12.03.2026, S. 33240' ; eksik parça tahmin edilmez, yazılmaz."""
    parca = []
    if tarih:
        try:
            parca.append(datetime.strptime(tarih[:10], "%Y-%m-%d").strftime("%d.%m.%Y"))
        except ValueError:
            pass
    s = "RG " + ", ".join(parca) if parca else "RG"
    if _sayi(sayi) is not None:
        s += "%sS. %d" % (", " if parca else " ", _sayi(sayi))
        if _mukerrer_mi(mukerrer, sayi):
            s += " (Mükerrer)"
    if not parca:
        s += " (tarih kayıtta yok)"
    return s


def _gun(s: str) -> Optional[_date]:
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _sayi(v: Any) -> Optional[int]:
    """'33240' ya da '30471 (Mükerrer)' → sayı; sayı yoksa None."""
    m = re.match(r"\s*(\d+)", str(v or ""))
    return int(m.group(1)) if m else None


def _mukerrer_mi(deger: Any, rg_sayisi: Any = "") -> bool:
    """Bedesten 'mukerrer' alanı 'EVET'/'HAYIR' taşır; RG sayısında '(Mükerrer)' de olabilir."""
    return (tr_fold(str(deger or "")).strip() in ("evet", "true", "1")
            or "mukerrer" in tr_fold(str(rg_sayisi or "")))


def _bugun() -> _date:
    return bm._bugun().date()


def yururluk_oku(metin: str, rg_tarihi: Optional[_date], bugun: Optional[_date] = None) -> Dict[str, Any]:
    """Değiştiren metnin yürürlük maddesinden yürürlük durumu. Tarih tahmin edilmez: süreli yürürlük
    ("yayımını izleyen altıncı ay") hesaplanmaz, metniyle bırakılır."""
    bugun = bugun or _bugun()
    eslesen = list(_YURURLUK_CUMLESI.finditer(metin or ""))
    if not eslesen:
        return {"okundu": False, "durum": "yürürlük maddesi okunamadı; RG metninden teyit edin"}
    son = eslesen[-1]
    basi = [m.start() for m in _MADDE_BASI.finditer(metin, 0, son.start())]
    bas = basi[-1] if basi else max(0, son.start() - 600)
    bitis = metin.find("\n\n", son.end())
    madde = " ".join(metin[bas:bitis if bitis > 0 else son.end() + 300].split())[:700]
    tarihler: List[_date] = []
    for g, a, y in _TARIH.findall(madde):
        try:
            tarihler.append(_date(int(y), int(a), int(g)))
        except ValueError:
            continue
    yayim = bool(re.search(r"yay[ıi]m[ıi]\s+tarihinde", madde, re.I))
    sureli = bool(re.search(r"yay[ıi]m[ıi]n[ıi]\s+izleyen", madde, re.I))
    out: Dict[str, Any] = {"okundu": True, "madde": madde,
                           "tarihler": [t.isoformat() for t in tarihler]}
    ileri = sorted(t for t in tarihler if t > bugun)
    if ileri:
        x = ileri[-1].strftime("%d.%m.%Y") if len(ileri) == 1 else ", ".join(t.strftime("%d.%m.%Y") for t in ileri)
        out["durum"] = ("yayımlandı, yürürlük tarihi %s; bugün yürürlükte değil%s"
                        % (x, " (öteki hükümler yayımı tarihinde)" if yayim else ""))
        out["bugun_yururlukte"] = False if not yayim else "kısmen"
    elif sureli:
        out["durum"] = "süreli yürürlük (yayımını izleyen süre); tarih metinden ve RG tarihinden hesaplanmalı"
    elif yayim and rg_tarihi:
        out["durum"] = "yayımı tarihinde yürürlüğe girdi (RG %s)" % rg_tarihi.strftime("%d.%m.%Y")
        out["bugun_yururlukte"] = rg_tarihi <= bugun
    elif yayim:
        out["durum"] = "yayımı tarihinde yürürlüğe girer; RG tarihi kayıtta yok, RG künyesinden teyit edin"
    elif tarihler:
        out["durum"] = "yürürlük tarihleri geçmiş: %s" % ", ".join(t.strftime("%d.%m.%Y") for t in tarihler)
        out["bugun_yururlukte"] = True
    else:
        out["durum"] = "yürürlük maddesi var ama tarihi okunamadı; RG metninden teyit edin"
    return out


def _kanunu_bul(number: str, tur: str) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    r = bm.search({"number": number, "types": [tur], "page_size": 5})
    if r.get("error"):
        return None, r
    for it in r.get("results") or []:
        if str(it.get("number")) == number and (it.get("type") or tur) == tur:
            return it, None
    return None, None


def _rg_sayisi_al(no: str, gorulen: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Değiştiren kanunun Bedesten kaydı (RG sayısı için); bulunamazsa None, tahmin yok."""
    if no in gorulen:
        return gorulen[no]
    tur = "KHK" if no.upper().startswith("KHK") else "KANUN"
    sade = re.sub(r"\D", "", no)
    if not sade:
        return None
    try:
        it, _ = _kanunu_bul(sade, tur)
    except Exception:  # noqa: BLE001
        it = None
    if it:
        gorulen[no] = it
    return it


def _bedesten_adaylari(number: str, tur: str, mid: str, taban_sayi: Optional[int], taban_gun: Optional[_date],
                       uygulanan: Set[str]) -> Dict[str, Any]:
    """Kanunu numarasıyla anan, tabandan sonraki kayıtlar (mevzuat numarasına göre yeniden eskiye, en çok 2 sayfa)."""
    ifade = "%s sayılı" % number if tur != "CB_KARARNAME" else "%s sayılı Cumhurbaşkanlığı Kararnamesi" % number
    data = {"phrase": ifade, "basliktaAra": False, "tamCumle": True,
            "mevzuatTurList": _DEGISTIREBILEN.get(tur, [tur, "KANUN"]),
            "sortFields": ["MEVZUAT_NO"], "sortDirection": "desc", "pageSize": 20}
    adaylar: List[Dict[str, Any]] = []
    taranan, toplam, eski_goruldu = 0, None, False
    for sayfa in (1, 2):
        data["pageNumber"] = sayfa
        d = bm._fetch("/searchDocuments", dict(data), paging=True) or {}
        lst = d.get("mevzuatList") or []
        toplam = d.get("total", toplam)
        taranan += len(lst)
        for m in lst:
            bm._kayit_hatirla(m)
            s = bm._satir(m)
            no = str(s.get("number") or "")
            if str(s.get("mevzuat_id")) == mid or no == number:
                continue
            rs, rgun = _sayi(s.get("rg_number")), _gun(s.get("rg_date") or "")
            if taban_sayi is not None and rs is not None:
                yeni = rs > taban_sayi
            elif taban_gun is not None and rgun is not None:
                yeni = rgun > taban_gun
            else:
                yeni = None
            if no in uygulanan:
                yeni = False
            if yeni is False:
                eski_goruldu = True
                continue
            a = {"kaynak": "Bedesten (kanunu numarasıyla anan kayıt)", "baslik": s.get("title"),
                 "tur": s.get("type"), "numara": no, "mevzuat_id": s.get("mevzuat_id"),
                 "rg": _rg_kunye(s.get("rg_date") or "", s.get("rg_number"), s.get("mukerrer")),
                 "rg_date": s.get("rg_date") or None, "rg_number": s.get("rg_number"),
                 "baglanti": _mevzuat_baglantisi(s), "not": NOT_ISLENMEMIS, "_mukerrer": s.get("mukerrer")}
            if rgun:
                a["rg_fihrist"] = rg._day_url(rgun)
            if yeni is None:
                a["sira_notu"] = "RG künyesi kayıtta eksik; tabandan sonra mı belirlenemedi"
            if _TORBA.search(tr_fold(s.get("title") or "")):
                a["torba"] = True
            adaylar.append(a)
        if eski_goruldu or len(lst) < data["pageSize"]:
            break
    out: Dict[str, Any] = {"adaylar": adaylar, "taranan_kayit": taranan, "toplam": toplam, "ifade": ifade}
    if not eski_goruldu and taranan and toplam and taranan < int(toplam):
        out["eksik"] = "ilk %d kayıt tarandı, tabana inilemedi; daha eski aday kalmış olabilir" % taranan
    return out


def _mevzuat_baglantisi(s: Dict[str, Any]) -> str:
    kod = _MEVZUAT_TUR_KODU.get(s.get("type") or "")
    if kod and s.get("number") and s.get("tertip"):
        return "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=%s&MevzuatTur=%d&MevzuatTertip=%s" % (
            s["number"], kod, s["tertip"])
    return s.get("source_url") or ""


def _rg_eslesir(baslik: str, number: str, ad_anahtari: str) -> bool:
    f = " ".join(tr_fold(baslik).split())
    return (re.search(r"(?<!\d)%s(?!\d)" % re.escape(number), f) is not None
            or (len(ad_anahtari) >= 6 and ad_anahtari in f) or _TORBA.search(f) is not None)


def _fihrist_oku(d: _date, mukerrer: int, timeout: float) -> Dict[str, Any]:
    """``rg.fihrist`` ile aynı çözümleme, kısa zaman aşımı ve yeniden denemesiz (denetim süre bütçesi için)."""
    from net import decode
    url = rg._day_url(d, mukerrer)

    def indir() -> str:
        _, rh, body, _ = rg._http.request("GET", url, timeout=timeout, retries=0)
        return decode(body, rh)

    try:
        ham, okundu = rg.gun_sayfasi(d, url, indir)
    except HttpError as exc:
        if exc.status == 404:
            return {"yok": True, "url": url}
        return {"error": str(exc)[:200], "url": url}
    html = re.sub(r"<script.*?</script>", "", ham, flags=re.S)
    m = re.search(r"Tarihli ve (\d+) Sayılı", html)
    sayi = m.group(1) if m else ""
    return {"url": url, "number": sayi, "items": rg._kalemler(html, url), "okundu": okundu,
            "citation": "RG %s, S. %s" % (d.strftime("%d.%m.%Y"), sayi or "?")}


def _rg_tara(bas: _date, son: _date, number: str, ad: str, gun_siniri: int,
             bitis_saati: float) -> Dict[str, Any]:
    """Fihristin KANUN ve AYM kalemleri; asıl ve mükerrer sayı. Okunamayan gün ayrıca sayılır."""
    ad_anahtari = re.sub(r"\s*kanunu?\s*$", "", " ".join(tr_fold(ad or "").split()))
    adaylar: List[Dict[str, Any]] = []
    okunan, okunamayan, rg_yok = [], [], []
    kayitli = 0
    d = bas
    ardisik = 0
    durma = ""
    while d <= son and len(okunan) + len(okunamayan) + len(rg_yok) < gun_siniri:
        kalan = bitis_saati - time.monotonic()
        if kalan < 3:
            break
        gun_hatasi = ""
        asil_var = False
        for muk in (0, 1):
            if muk and not asil_var:
                break
            r = _fihrist_oku(d, muk, max(3.0, min(RG_ISTEK_SURESI_S, kalan)))
            if r.get("yok"):
                if not muk:
                    rg_yok.append(d.isoformat())
                continue
            if r.get("error"):
                gun_hatasi = r["error"]
                break
            asil_var = asil_var or not muk
            kayitli += 1 if r.get("okundu") and not muk else 0
            for it in r.get("items") or []:
                bolum = tr_fold(it.get("section") or "")
                kanun = bool(it.get("kanun_no")) or "kanun" in bolum
                aym = "anayasa mahkemesi" in bolum or "anayasa mahkemesi" in tr_fold(it.get("title") or "")
                if not (kanun or aym) or not _rg_eslesir(it.get("title") or "", number, ad_anahtari):
                    continue
                a = {"kaynak": "Resmî Gazete fihristi", "baslik": it.get("title"), "bolum": it.get("section"),
                     "rg": (r.get("citation") or "") + (" (Mükerrer)" if muk else ""),
                     "rg_date": d.isoformat(), "rg_number": r.get("number"), "baglanti": it.get("url"),
                     "rg_fihrist": r.get("url"), "not": NOT_ISLENMEMIS}
                if it.get("kanun_no"):
                    a["numara"] = it["kanun_no"]
                if _TORBA.search(tr_fold(it.get("title") or "")):
                    a["torba"] = True
                    a["torba_notu"] = "torba kanun: değiştirdiği kanunlar metninden okunmalı"
                if aym:
                    a["tur"] = "AYM kararı"
                adaylar.append(a)
        if gun_hatasi:
            okunamayan.append({"gun": d.isoformat(), "hata": gun_hatasi})
            ardisik += 1
        else:
            ardisik = 0
            if d.isoformat() not in rg_yok:
                okunan.append(d.isoformat())
        d += timedelta(days=1)
        if ardisik >= RG_ARDISIK_OKUNAMAYAN:
            durma = "art arda %d gün okunamadı; Resmî Gazete'ye erişilemiyor, tarama durdu" % ardisik
            break
    out: Dict[str, Any] = {"aralik": [bas.isoformat(), son.isoformat()], "okunan_gun": len(okunan),
                           "rg_yayimlanmayan_gun": rg_yok, "okunamayan_gunler": okunamayan, "adaylar": adaylar}
    if kayitli:
        out["kayitli_gun"] = kayitli    # okunan_gun içinde kayıttan okunan gün sayısı (rg_onbellek)
    if d <= son:
        out["taranmayan"] = [d.isoformat(), son.isoformat()]
        out["devam"] = {"rg_date_from": d.isoformat()}
    if durma:
        out["durma"] = durma
    if okunamayan:
        out["uyari"] = UYARI % (rg.BASE + "/")
    return out


def _aym_sayfa(number: str, sayfa: int) -> Dict[str, Any]:
    """``anayasa.search`` ile aynı uç ve alanlar; konu metni kısaltılmadan (torba kanun davalarında kanunun
    numarası konunun 600. karakterinden sonra geçebilir)."""
    body = {"kararTipi": "NormDenetimi", "query": '"%s sayılı"' % number, "page": sayfa, "size": AYM_SAYFA}
    data = ay._http.post_json(ay.NORM_HOST + ay.PATH, body) or {}
    items = []
    for r in data.get("data") or []:
        uuid = r.get("id") or ""
        it = {"id": uuid, "kind": "norm", "karar_no": r.get("kararNo"), "esas_no": r.get("esasNo"),
              "karar_tarihi": (r.get("kararTarihi") or "")[:10],
              "rg": "%s/%s" % ((r.get("resmiGazeteTarihi") or "")[:10], r.get("resmiGazeteSayisi") or "")
              if r.get("resmiGazeteTarihi") else None,
              "subject": ay.strip_tags(r.get("kararKonusu") or ""),
              "source_url": ay._spa_url("NormDenetimi", uuid)}
        it["citation"] = ay._citation(it)
        items.append(it)
    return {"results": items, "total": int(data.get("total") or 0)}


AYM_SAYFA = 50
AYM_HUKUM_OKU_EN_COK = 3        # hüküm fıkrası okunan en çok AYM adayı (her biri bir istek)
_HUKUM_BASLIGI = re.compile(r"(?m)^\s*[IVX]+\.\s*H[ÜU]K[ÜU]M\s*$")
_HUKUM_SONU = re.compile(r"KAR[ŞS]I\s*OY|AYRI[ŞS]IK\s+G[ÖO]R[ÜU][ŞS]|EK\s+GEREK[ÇC]E|FARKLI\s+GEREK[ÇC]E")
_IPTAL = re.compile(r"[İI]PTAL[İI]NE")                     # hüküm büyük harfle yazılır; gerekçedeki küçük harf sayılmaz
_RET = re.compile(r"REDD[İI]NE")
_YER_YOK = re.compile(r"YER\s+OLMADI[ĞG]INA")
_ERTELEME = re.compile(r"[^.]{0,200}(?:ay|g[üu]n)\s+sonra\s+y[üu]r[üu]rl[üu][ğg]e\s+girmesine[^.]{0,80}", re.I)


_SAYI_SOZ = {"bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9,
             "on": 10, "on bir": 11, "on iki": 12, "on beş": 15, "otuz": 30, "altmış": 60, "doksan": 90}
_ERTELEME_SURESI = re.compile(r"(\d{1,3}|on\s+bir|on\s+iki|on\s+be[şs]|[a-zçğıöşü]+)\s+(ay|g[üu]n)\s+sonra", re.I)


def _ay_ekle(g: _date, ay_: int) -> _date:
    y, a = divmod(g.month - 1 + ay_, 12)
    yil, ayi = g.year + y, a + 1
    for gun in (g.day, 30, 29, 28):
        try:
            return _date(yil, ayi, gun)
        except ValueError:
            continue
    return _date(yil, ayi, 28)


def iptal_yururlugu(erteleme: str, rg_gun: Optional[_date], bugun: Optional[_date] = None) -> Dict[str, Any]:
    """'Kararın RG'de yayımlanmasından başlayarak dokuz ay sonra yürürlüğe girmesine' → RG tarihi + süre.
    Süre ya da RG tarihi okunamazsa tarih yazılmaz. ``iptal_bugun_yururlukte``: İPTALİN bugün yürürlükte olup
    olmadığı (madde getirdeki ``hukum_bugun_yururlukte`` hükmün kendisi içindir, ters anlamdadır);
    ``bugun_yururlukte`` aynı değeri taşıyan eski ad, yayımlanmış yanıtlar kırılmasın diye durur."""
    bugun = bugun or _bugun()
    m = _ERTELEME_SURESI.search(erteleme or "")
    n = None
    if m:
        k = " ".join(m.group(1).lower().split())
        n = int(k) if k.isdigit() else _SAYI_SOZ.get(k)
    if not m or n is None or rg_gun is None:
        return {"okundu": False, "durum": "iptal ertelendi; yürürlük tarihi karar metninden hesaplanmalı: %s"
                % erteleme}
    tarih = _ay_ekle(rg_gun, n) if m.group(2).lower().startswith("ay") else rg_gun + timedelta(days=n)
    durum = ("yayımlandı, iptal kararın RG'de yayımlanmasından %s %s sonra yürürlüğe girer (hesaplanan tarih %s); "
             % (m.group(1).lower(), m.group(2).lower(), tarih.strftime("%d.%m.%Y")))
    durum += ("bugün yürürlükte değil: iptal edilen hüküm o tarihe kadar uygulanır" if tarih > bugun
              else "iptal yürürlüğe girdi")
    return {"okundu": True, "durum": durum, "iptal_yururluk_tarihi": tarih.isoformat(),
            "iptal_bugun_yururlukte": tarih <= bugun, "bugun_yururlukte": tarih <= bugun, "erteleme": erteleme}


def aym_hukmu(metin: str) -> Dict[str, Any]:
    """Kararın 'IV. HÜKÜM' bölümünden (karşıoy gerekçesine kadar) sonuç: iptal, ret, kısmi ya da karar
    verilmesine yer olmadığı; iptalin ertelenmesi varsa o cümle. Hüküm başlığı yoksa 'okunamadı', tahmin yok."""
    basliklar = list(_HUKUM_BASLIGI.finditer(metin or ""))
    if not basliklar:
        return {"sonuc": "okunamadı", "not": "hüküm başlığı bulunamadı; karar metninden okunmalı"}
    i = basliklar[-1].end()
    son = _HUKUM_SONU.search(metin, i)
    bolum = metin[i:son.start() if son else len(metin)]
    iptal, ret, yer_yok = bool(_IPTAL.search(bolum)), bool(_RET.search(bolum)), bool(_YER_YOK.search(bolum))
    if iptal and (ret or yer_yok):
        sonuc = "kısmen iptal"
    elif iptal:
        sonuc = "iptal"
    elif ret:
        sonuc = "ret"
    elif yer_yok:
        sonuc = "karar verilmesine yer olmadığı"
    else:
        sonuc = "okunamadı"
    out: Dict[str, Any] = {"sonuc": sonuc, "hukum": " ".join(bolum.split())[:900]}
    e = _ERTELEME.search(bolum)
    if e:
        out["erteleme"] = " ".join(e.group(0).split())
    return out


def _aym_metni(uuid: str) -> str:
    data = ay._http.post_json(ay.NORM_HOST + ay.PATH, {"kararTipi": "NormDenetimi", "id": uuid, "page": 1,
                                                       "size": 1}) or {}
    rows = data.get("data") or []
    return ay.html_to_text(rows[0].get("icerik") or "") if rows else ""
AYM_SAYFA_EN_COK = 4            # tırnaklı aramada 4857 için 120, 6098 için 76 sonuç (canlı, 06.12.2026)


def _aym_adaylari(number: str, taban_sayi: Optional[int], taban_gun: Optional[_date],
                  tablo_metni: str) -> Dict[str, Any]:
    """AYM arama ilgiye göre sıralar, tarihe göre değil: tırnaklı ifadeyle bütün sayfalar okunur, yalnız
    konusunda kanunun numarası geçen ve RG'de yayımlanmış kararlar kalır."""
    sonuclar: List[Dict[str, Any]] = []
    toplam = 0
    for sayfa in range(1, AYM_SAYFA_EN_COK + 1):
        try:
            veri = _aym_sayfa(number, sayfa)
        except HttpError as exc:
            if not sonuclar:
                return {"hata": str(exc)[:300], "uyari": UYARI % (ay.NORM_HOST + "/")}
            return {"adaylar": [], "hata": "sayfa %d alınamadı" % sayfa, "taranan_karar": len(sonuclar),
                    "uyari": UYARI % (ay.NORM_HOST + "/")}
        sonuclar.extend(veri["results"])
        toplam = veri["total"]
        if len(sonuclar) >= toplam or not veri["results"]:
            break
    r = {"results": sonuclar}
    konu_re = re.compile(r"(?<!\d)%s\s+say[ıi]l[ıi]" % re.escape(number), re.I)
    adaylar = []
    metinde_anilan: List[Dict[str, Any]] = []
    for it in r.get("results") or []:
        rg_alan = str(it.get("rg") or "")
        if not konu_re.search(it.get("subject") or ""):
            continue                                   # karar kanunu yalnız anıyor, konusu başka norm
        if not rg_alan:
            continue                                   # RG'de yayımlanmamış: metne işlenecek bir iptal yok
        rg_tarih, _, rg_sayi = rg_alan.partition("/")
        rs, rgun = _sayi(rg_sayi), _gun(rg_tarih)
        if taban_sayi is not None and rs is not None:
            yeni = rs > taban_sayi
        elif taban_gun is not None and rgun is not None:
            yeni = rgun > taban_gun
        else:
            yeni = True
        if not yeni:
            continue
        kno = str(it.get("karar_no") or "")
        if kno and re.search(r"(?<![\d/])%s(?![\d/])" % re.escape(kno), tablo_metni):
            metinde_anilan.append({"kunye": it.get("citation"), "rg": _rg_kunye(rg_tarih, rg_sayi)})
            continue                                   # tabloda ya da dipnotta var: metne işlenmiş
        a = {"kaynak": "AYM norm denetimi (RG'de yayımlanmış)", "tur": "AYM kararı", "baslik": (it.get("subject") or "")[:600],
             "kunye": it.get("citation"), "rg": _rg_kunye(rg_tarih, rg_sayi), "rg_date": rg_tarih,
             "rg_number": rg_sayi, "baglanti": it.get("source_url"), "not": NOT_ISLENMEMIS,
             "sonuc_notu": "kararın sonucu (iptal, ret) ve iptalin yürürlüğü karar metninden okunmalı; "
                           "erteleme varsa iptal o tarihte yürürlüğe girer"}
        if rgun:
            a["rg_fihrist"] = rg._day_url(rgun)
        a["_id"] = it.get("id")
        adaylar.append(a)
    for a in sorted(adaylar, key=lambda x: _sayi(x.get("rg_number")) or 0, reverse=True)[:AYM_HUKUM_OKU_EN_COK]:
        try:
            h = aym_hukmu(_aym_metni(str(a["_id"])))
        except Exception as exc:  # noqa: BLE001
            h = {"sonuc": "okunamadı", "not": str(exc)[:160]}
        a["hukum"] = h
        if h["sonuc"] in ("ret", "karar verilmesine yer olmadığı"):
            a["not"] = "%s: metni değiştirmez" % h["sonuc"]
        elif "iptal" in h["sonuc"]:
            rgun = _gun(a.get("rg_date") or "")
            if h.get("erteleme"):
                a["yururluk"] = iptal_yururlugu(h["erteleme"], rgun)
            else:
                a["yururluk"] = {"okundu": True, "iptal_bugun_yururlukte": True, "bugun_yururlukte": True,
                                 "durum": "iptal, kararın RG'de yayımlandığı gün yürürlüğe girdi (%s)" % a["rg"]}
            # T064: aynı satır madde dipnotundaki iptalle: "iptal edildi, yürürlükten kalkacağı tarih X".
            a.update(normlar.iptal_satiri(a["yururluk"], _bugun()))
    for a in adaylar:
        a.pop("_id", None)
    metni_degistirmez = [a for a in adaylar if (a.get("hukum") or {}).get("sonuc") in
                         ("ret", "karar verilmesine yer olmadığı")]
    adaylar = [a for a in adaylar if a not in metni_degistirmez]
    out = {"adaylar": adaylar, "taranan_karar": len(sonuclar), "metinde_anilan": metinde_anilan,
           "metni_degistirmeyen": [{"kunye": a.get("kunye"), "rg": a.get("rg"), "sonuc": a["hukum"]["sonuc"]}
                                   for a in metni_degistirmez], "toplam": toplam,
           "ifade": '"%s sayılı" (norm denetimi, konusunda numara geçenler)' % number}
    if len(sonuclar) < toplam:
        out["eksik"] = "%d kararın %d tanesi okundu" % (toplam, len(sonuclar))
    return out


def _iptal_uyarisi(out: Dict[str, Any], adaylar: List[Dict[str, Any]]) -> None:
    """T064: AYM iptali olan adaylar için IP, IE (yürürlükten kalkacağı tarihle) ya da IT uyarısı, üç dilde."""
    kodlar: List[str] = []
    tarihler: List[str] = []
    for a in adaylar:
        kod = a.pop("uyari_kodlari", None) or []
        kodlar.extend(kod)
        if "IE" in kod and a.get("iptal_yururluk_tarihi"):
            g = _date.fromisoformat(a["iptal_yururluk_tarihi"]).strftime("%d.%m.%Y")
            if g not in tarihler:
                tarihler.append(g)
    if kodlar:
        normlar.uc_dil_ekle(out, kodlar, ay.NORM_HOST + "/", {"IE": ", ".join(tarihler)} if tarihler else None)


def guncellik(args: Dict[str, Any], _saat: Callable[[], float] = time.monotonic) -> Dict[str, Any]:
    baslangic = _saat()
    number = str(args.get("number") or "").strip()
    tur = str(args.get("type") or "KANUN").strip().upper()
    if not re.fullmatch(r"\d{1,6}", number):
        return {"error": "number gerekli (ör. \"4857\").", "error_code": "INVALID_ARGUMENT", "retry": False}
    if tur not in _DEGISTIREBILEN:
        return {"error": "type KANUN, KHK ya da CB_KARARNAME olmalı.", "error_code": "INVALID_ARGUMENT",
                "retry": False}
    try:
        gun_siniri = max(1, min(int(args.get("rg_gun") or RG_GUN_VARSAYILAN), RG_GUN_EN_COK))
    except (TypeError, ValueError):
        gun_siniri = RG_GUN_VARSAYILAN
    bugun = _bugun()
    devam_bas: Optional[_date] = None
    if args.get("rg_date_from"):
        devam_bas = _gun(str(args["rg_date_from"]))
        if devam_bas is None:
            return {"error": "rg_date_from YYYY-MM-DD olmalı.", "error_code": "INVALID_ARGUMENT", "retry": False}

    # 1. Kanun ve metne işlenmiş son değişiklik (Bedesten metni, değişiklik tablosu).
    try:
        kanun, hata = _kanunu_bul(number, tur)
    except HttpError as exc:
        return bm._hata(exc, "kanun kaydı")
    if hata:
        return hata
    if not kanun:
        return {"error": "%s sayılı %s Bedesten'de bulunamadı." % (number, bm.TYPES.get(tur, tur)),
                "error_code": "NOT_FOUND", "retry": False,
                "sonraki_adim": ("Resmî Gazete (tr_resmi_gazete_fihrist, tr_resmi_gazete_tara); teyit için "
                                 + bm.BULUNAMADI_TEYIT + "."),
                "uyari": bm.BULUNAMADI_UYARI, "uyari_diller": dict(bm.BULUNAMADI_UYARI_DILLER)}
    mid = str(kanun.get("mevzuat_id"))
    try:
        c, metin_yasi = bm._icerik("MEVZUAT", mid)
        metin = c.get("text") or ""
    except Exception as exc:  # noqa: BLE001
        return dict(bm._hata(exc, "kanun metni"), number=number)
    son = bm._son_degisiklik_alani(metin, "")
    satirlar = bm.degisiklik_satirlari(metin) or []
    uygulanan = {str(s.get("degistiren")) for s in satirlar if s.get("degistiren")}
    tablo_metni = "\n".join(" ".join(str(v) for v in s.values()) for s in satirlar)
    i = tr_fold(metin).rfind("ek ve degisiklik getiren")
    if i > 0:
        tablo_metni += "\n" + metin[i:]

    # 2. Taban: son uygulanan değişikliğin RG sayısı ve tarihi (yoksa kanunun kendi künyesi).
    taban_sayi: Optional[int] = None
    taban_gun: Optional[_date] = None
    taban_notu = ""
    gorulen: Dict[str, Dict[str, Any]] = {}
    if son.get("okundu"):
        no = str(son.get("degistiren") or "")
        rec = _rg_sayisi_al(no, gorulen) if re.fullmatch(r"(?:KHK\s*/\s*)?\d{2,5}", no) else None
        if rec:
            taban_sayi, taban_gun = _sayi(rec.get("rg_number")), _gun(rec.get("rg_date") or "")
            taban_notu = "son uygulanan %s (%s)" % (no, _rg_kunye(rec.get("rg_date") or "", rec.get("rg_number")))
        else:
            taban_gun = _gun(son.get("rg_tarihi") or "") or _gun(son.get("yururluk_tarihi") or "")
            taban_notu = ("son uygulanan %s; RG sayısı alınamadı, taban %s tarihi"
                          % (no, "RG" if son.get("rg_tarihi") else "yürürlük"))
    if taban_sayi is None and taban_gun is None:
        taban_sayi, taban_gun = _sayi(kanun.get("rg_number")), _gun(kanun.get("rg_date") or "")
        taban_notu = "değişiklik tablosu okunamadı; taban kanunun kendi künyesi (%s)" % _rg_kunye(
            kanun.get("rg_date") or "", kanun.get("rg_number"))

    taranan: Dict[str, Any] = {}
    adaylar: List[Dict[str, Any]] = []
    eksikler: List[str] = []

    # 3. Bedesten: kanunu numarasıyla anan daha yeni kayıtlar. Devam çağrısında (rg_date_from) 3 ile 5 atlanır:
    # ilk çağrıda yapıldı; yalnız kalan RG günleri taranır.
    if devam_bas is not None:
        taranan["devam_cagrisi"] = ("yalnız RG fihristi taranır; Bedesten ve AYM ilk çağrıda tarandı")
    try:
        if devam_bas is not None:
            raise _Atla()
        b = _bedesten_adaylari(number, tur, mid, taban_sayi, taban_gun, uygulanan)
        adaylar.extend(b.pop("adaylar"))
        taranan["bedesten"] = b
        if b.get("eksik"):
            eksikler.append("Bedesten: " + b["eksik"])
    except _Atla:
        pass
    except Exception as exc:  # noqa: BLE001
        taranan["bedesten"] = {"hata": str(exc)[:300]}
        eksikler.append("Bedesten araması yapılamadı")

    # 4. AYM: RG'de yayımlanmış norm denetimi kararları.
    try:
        if devam_bas is not None:
            raise _Atla()
        a = _aym_adaylari(number, taban_sayi, taban_gun, tablo_metni)
        adaylar.extend(a.pop("adaylar", []))
        taranan["aym"] = a
        if a.get("hata"):
            eksikler.append("AYM kararları okunamadı")
        elif a.get("eksik"):
            eksikler.append("AYM: " + a["eksik"])
    except _Atla:
        pass
    except Exception as exc:  # noqa: BLE001
        taranan["aym"] = {"hata": str(exc)[:300]}
        eksikler.append("AYM kararları okunamadı")

    # 5. Bedesten adaylarının metni: değiştirme ifadesi (yalnız anan kayıt aday değildir), RG künyesi, yürürlük.
    okunan = 0
    yalniz_anan: List[Dict[str, Any]] = []
    for a in sorted([x for x in adaylar if x.get("mevzuat_id")],
                    key=lambda x: (_sayi(x.get("rg_number")) or 0), reverse=True):
        if okunan >= METIN_OKU_EN_COK or _saat() - baslangic > SURE_BUTCESI_S:
            a["metin_notu"] = "metin bu çağrıda okunmadı (süre ya da adet sınırı); değiştirip değiştirmediği teyit edilmeli"
            continue
        try:
            cc, _ = bm._icerik("MEVZUAT", str(a["mevzuat_id"]))
        except Exception:  # noqa: BLE001
            a["metin_notu"] = "metin alınamadı; değiştirip değiştirmediği teyit edilmeli"
            continue
        okunan += 1
        t = cc.get("text") or ""
        m = bm._KUNYE_RG_RE.search(t)
        rg_gun = _gun(a.get("rg_date") or "")
        if m and not rg_gun and _sayi(a.get("rg_number")) == int(m.group(4)):
            rg_gun = _date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            a["rg"] = _rg_kunye(rg_gun.isoformat(), a.get("rg_number"), a.get("_mukerrer"))
            a["rg_date"] = rg_gun.isoformat()
            a["rg_fihrist"] = rg._day_url(rg_gun)
        if a.get("sira_notu") and rg_gun and taban_gun:
            if rg_gun <= taban_gun:
                a["eski"] = True
            a.pop("sira_notu", None)
        a["degistirme_ifadesi"] = degistirir_mi(t, number)
        if a["degistirme_ifadesi"] and not a.get("eski"):
            a["yururluk"] = yururluk_oku(t, rg_gun, bugun)
    for a in list(adaylar):
        a.pop("_mukerrer", None)
        if a.get("eski") or a.get("degistirme_ifadesi") is False:
            adaylar.remove(a)
            if not a.get("eski"):
                yalniz_anan.append({k: a.get(k) for k in ("baslik", "numara", "rg", "baglanti")})
    for a in adaylar:
        a.setdefault("yururluk", {"okundu": False, "durum": "yürürlük RG künyesinden ya da RG metnindeki "
                                                             "yürürlük maddesinden okunmalı"})
    if yalniz_anan:
        taranan.setdefault("bedesten", {})["yalniz_anan"] = yalniz_anan

    # 6. Bedesten'in kapsam sınırından sonrası için RG fihristi: en sonda, kalan süreyle.
    try:
        kapsam = bm._kapsam_siniri()
    except Exception as exc:  # noqa: BLE001
        kapsam = None
        eksikler.append("Bedesten kapsam sınırı alınamadı: %s" % str(exc)[:160])
    taranan["bedesten_kapsam_siniri"] = kapsam
    rg_bas: Optional[_date] = devam_bas
    if rg_bas is not None:
        pass
    elif kapsam and _gun(kapsam.get("rg_date") or ""):
        rg_bas = _gun(kapsam["rg_date"]) + timedelta(days=1)  # type: ignore[operator]
        if taban_gun and taban_gun + timedelta(days=1) > rg_bas:
            rg_bas = taban_gun + timedelta(days=1)
    if rg_bas is None:
        eksikler.append("RG fihristi taranmadı: başlangıç günü belirlenemedi (Bedesten kapsam sınırı yok)")
    elif rg_bas <= bugun:
        r = _rg_tara(rg_bas, bugun, number, kanun.get("title") or "", gun_siniri,
                     baslangic + SURE_BUTCESI_S)
        adaylar.extend(r.pop("adaylar"))
        taranan["rg_fihristi"] = r
        if r.get("okunamayan_gunler"):
            eksikler.append("RG fihristi: %d gün okunamadı" % len(r["okunamayan_gunler"]))
        if r.get("taranmayan"):
            eksikler.append("RG fihristi: %s ile %s arası bu çağrıda taranmadı (devam alanı)" % tuple(r["taranmayan"]))
    else:
        taranan["rg_fihristi"] = {"not": "Bedesten bugüne kadar güncel; RG fihristinin taranacak günü yok"}
    for a in adaylar:
        a.setdefault("yururluk", {"okundu": False, "durum": "yürürlük RG künyesinden ya da RG metnindeki "
                                                             "yürürlük maddesinden okunmalı"})

    ozet_aralik = "taban %s; Bedesten %s kaydı; RG fihristi %s; AYM %s karar" % (
        taban_notu or "?", taranan.get("bedesten", {}).get("taranan_kayit", "?"),
        "%s ile %s (%d gün okundu)" % (taranan["rg_fihristi"]["aralik"][0], taranan["rg_fihristi"]["aralik"][1],
                                      taranan["rg_fihristi"]["okunan_gun"])
        if isinstance(taranan.get("rg_fihristi"), dict) and taranan["rg_fihristi"].get("aralik") else "taranmadı",
        taranan.get("aym", {}).get("taranan_karar", "?"))
    out: Dict[str, Any] = {
        "number": number, "type": tur, "title": kanun.get("title"), "mevzuat_id": mid,
        "citation": kanun.get("citation"), "last_applied_change": son, "taban": taban_notu,
        "bugun": bugun.isoformat(), "taranan": taranan, "adaylar": adaylar, "kural": KURAL}
    bm._tazelik(out, metin_yasi)
    if adaylar:
        out["sonuc"] = ("%d aday bulundu (%s). Her aday %s: cevapta RG metnini esas alın, yürürlük durumunu "
                        "adayın yürürlük alanından yazın." % (len(adaylar), ozet_aralik, NOT_ISLENMEMIS))
    elif eksikler:
        out["sonuc"] = ("Taranan kısımda aday çıkmadı (%s), ama tarama eksik: %s. Bu yüzden 'değişiklik yok' "
                        "denemez." % (ozet_aralik, "; ".join(eksikler)))
    else:
        out["sonuc"] = ("Taranan aralıkta metne işlenmemiş değişiklik adayı bulunmadı (%s). Bu, taranan "
                        "kaynaklar ve aralık için geçerlidir." % ozet_aralik)
    if eksikler:
        out["eksik"] = eksikler
        out["uyari"] = UYARI % ("https://www.resmigazete.gov.tr/" if any("RG" in e for e in eksikler)
                                else "https://www.mevzuat.gov.tr/")
    if isinstance(taranan.get("rg_fihristi"), dict) and taranan["rg_fihristi"].get("devam"):
        out["devam"] = dict(taranan["rg_fihristi"]["devam"], number=number, type=tur)
    _iptal_uyarisi(out, adaylar)
    out["sure_s"] = round(_saat() - baslangic, 1)
    return out


SCHEMA = {
    "type": "object",
    "properties": {
        "number": {"type": "string", "description": "Kanun numarası (ör. \"4857\")"},
        "type": {"type": "string", "enum": list(_DEGISTIREBILEN), "default": "KANUN"},
        "rg_gun": {"type": "integer", "minimum": 1, "maximum": RG_GUN_EN_COK, "default": RG_GUN_VARSAYILAN,
                   "description": "Bu çağrıda taranacak en çok Resmî Gazete günü (Bedesten'in kapsam sınırından "
                                  "sonrası). Kalan günler 'devam' alanıyla döner."},
        "rg_date_from": {"type": "string", "description": "YYYY-MM-DD; önceki çağrının devam.rg_date_from değeri"},
    },
    "required": ["number"],
}

SOURCE = Source(
    key="mevzuat_guncellik",
    label="Mevzuat güncellik denetimi (Bedesten, Resmî Gazete, AYM)",
    kind="mevzuat",
    notes=("Sonuca bağlanan cevapta (görüş, dilekçe, 'güncel mi' sorusu, son değişiklik yakın tarihliyse) "
           "çağrılır; her madde getirmede değil. Adaylar metne henüz işlenmemiş olabilir; aday yoksa sonuç "
           "taranan aralığı söyler, okunamayan gün varsa 'değişiklik yok' demez."),
    search=guncellik, get=guncellik, search_schema=SCHEMA, get_schema=SCHEMA,
    homepage="https://www.resmigazete.gov.tr",
)
