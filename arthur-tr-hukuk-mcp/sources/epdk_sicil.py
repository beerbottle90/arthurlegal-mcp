"""EPDK lisans ve şarj istasyonu sicili: EPDK's own web services (apigateway.epdk.gov.tr), live.

EPDK lists its web services on https://www.epdk.gov.tr/Detay/Icerik/3-0-226/web-servisler: one endpoint per
registry, each with its Swagger 2.0 description at ``https://apigateway.epdk.gov.tr/<name>?swagger`` (no
authentication, ``security: []``). Every registry endpoint is ``GET /<name>/`` with a JSON body; the client
below was written from those Swagger files (read 07.12.2026) and checked against live answers:

* licence registries (electricity, natural gas, petroleum, LPG, charging network operators): ``unvan``,
  ``lisansNo``, ``vergiNo``, ``lisansDurumu`` (required by the service: ONAYLANDI, SONLANDIRILDI, IPTAL_EDILDI,
  IADE_EDILDI, FAALIYETI_GECICI_DURDURULDU), start and end date ranges; dealer registries take ``bayiLisansNo``
  and ``dagiticiLisansNo`` instead of ``lisansNo``;
* ``petrolAkaryakitHariciUrunYetkileriSorgula``: ``yetkiDurumu`` and ``uygunlukYazisiNo``;
* ``sarjIstasyonlari``: ``lisansNo`` (the operator's), ``sarjIstasyonuNo``, ``sarjIstasyonuAdi``, ``markaAdi``,
  ``yesilSarjIstasyonuMu``, ``hizmetSekli``;
* ``lpgKarayoluAraciSorgula``: ``lisansNo``.

The answer is ``{"statusCode", "columnNames", "numRows", "data": [...], "errors"}``. The price bulletins on the
same gateway are not a registry and are left out.

A registry row is not a Board decision: every answer says so and points to ``kurum='epdk'`` for decisions. The
tax number column is not shown (it can identify a sole trader); a search by ``vergi_no`` still works. Nothing
is stored: no index, no crawl.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional, Tuple

from textx import tr_fold, tr_upper
from sources import Source, uc_dil
from sources.kurum_ortak import HttpError, gecersiz, istemci, kunye, sayi, tr_tarih

API = "https://apigateway.epdk.gov.tr"
SAYFA = "https://www.epdk.gov.tr/Detay/Icerik/3-0-226/web-servisler"

# apigateway.epdk.gov.tr falls under sinir.py's epdk.gov.tr row (2 s apart, one request at a time, daily cap).
_http = istemci(API, ("apigateway.epdk.gov.tr",), accept="application/json", timeout=60.0)

_LISANS = "lisans"
_BAYI = "bayi"
# Friendly key → (endpoint, label, body kind). Labels follow EPDK's own titles in the Swagger files.
TURLER: Dict[str, Tuple[str, str, str]] = {
    "elektrik_uretim": ("elektrikUretimLisansiSorgula", "Elektrik Üretim Lisansı", _LISANS),
    "elektrik_on_lisans": ("elektrikOnLisansiSorgula", "Elektrik Ön Lisansı", _LISANS),
    "elektrik_dagitim": ("elektrikDagitimLisansiSorgula", "Elektrik Dağıtım Lisansı", _LISANS),
    "elektrik_eb_dagitim": ("elektrikEBDagitimLisansiSorgula", "Elektrik EB Dağıtım Lisansı", _LISANS),
    "elektrik_osb_dagitim": ("elektrikOSBDagitimLisansiSorgula", "Elektrik OSB Dağıtım Lisansı", _LISANS),
    "elektrik_tedarik": ("elektrikTedarikLisansiSorgula", "Elektrik Tedarik Lisansı", _LISANS),
    "elektrik_toplayicilik": ("elektrikToplayicilikLisansiSorgula", "Elektrik Toplayıcılık Lisansı", _LISANS),
    "dogalgaz_dagitim": ("dogalgazDagitimLisansiSorgula", "Doğal Gaz Dağıtım Lisansı", _LISANS),
    "dogalgaz_depolama": ("dogalgazDepolamaLisansiSorgula", "Doğal Gaz Depolama Lisansı", _LISANS),
    "dogalgaz_ihracat": ("dogalgazIhracatLisansiSorgula", "Doğal Gaz İhracat Lisansı", _LISANS),
    "dogalgaz_iletim": ("dogalgazIletimLisansiSorgula", "Doğal Gaz İletim Lisansı", _LISANS),
    "dogalgaz_ithalat": ("dogalgazIthalatLisansiSorgula", "Doğal Gaz İthalat Lisansı", _LISANS),
    "dogalgaz_cng": ("dogalgazSikistirilmisCNGLisansiSorgula", "Doğal Gaz Sıkıştırılmış (CNG) Lisansı", _LISANS),
    "dogalgaz_toptan_satis": ("dogalgazToptanSatisLisansiSorgula", "Doğal Gaz Toptan Satış Lisansı", _LISANS),
    "dogalgaz_yapim_hizmet": ("dogalgazYapimVeHizmetSertifikasiSorgula",
                              "Doğal Gaz Yapım ve Hizmet Sertifikası", _LISANS),
    "petrol_bayilik": ("petrolBayilikLisansiSorgula", "Petrol Bayilik Lisansı", _BAYI),
    "petrol_dagitici": ("petrolDagiticiLisansSorgula", "Petrol Dağıtıcı Lisansı", _LISANS),
    "petrol_depolama": ("petrolDepolamaLisansSorgula", "Petrol Depolama Lisansı", _LISANS),
    "petrol_ihrakiye": ("petrolIhrakiyeTeslimLisansSorgula", "Petrol İhrakiye Teslim Lisansı", _LISANS),
    "petrol_iletim": ("petrolIletimLisansSorgula", "Petrol İletim Lisansı", _LISANS),
    "petrol_isleme": ("petrolIslemeLisansSorgula", "Petrol İşleme Lisansı", _LISANS),
    "petrol_madeni_yag": ("petrolMadeniYagLisansSorgula", "Petrol Madeni Yağ Lisansı", _LISANS),
    "petrol_rafinerici": ("petrolRafinericiLisansSorgula", "Petrol Rafinerici Lisansı", _LISANS),
    "petrol_serbest_kullanici": ("petrolSerbestKullaniciLisansSorgula", "Petrol Serbest Kullanıcı Lisansı",
                                 _LISANS),
    "petrol_tasima": ("petrolTasimaLisansSorgula", "Petrol Taşıma Lisansı", _LISANS),
    "petrol_akaryakit_harici_urun": ("petrolAkaryakitHariciUrunYetkileriSorgula",
                                     "Petrol Akaryakıt Harici Ürün Yetkisi", "yetki"),
    "lpg_bayilik": ("lpgBayilikLisansiSorgula", "LPG Bayilik Lisansı", _BAYI),
    "lpg_dagitici": ("lpgDagiticiLisansiSorgula", "LPG Dağıtıcı Lisansı", _LISANS),
    "lpg_depolama": ("lpgDepolamaLisansSorgula", "LPG Depolama Lisansı", _LISANS),
    "lpg_tasima": ("lpgTasimaLisansSorgula", "LPG Taşıma Lisansı", _LISANS),
    "lpg_tupu_imalati": ("lpgTupuImalatiLisansSorgula", "LPG Tüpü İmalatı Lisansı", _LISANS),
    "lpg_tupu_muayene": ("lpgTupuMuaynesiTamiriBakimiLisansiSorgula",
                         "LPG Tüpü Muayenesi, Tamiri ve Bakımı Lisansı", _LISANS),
    "lpg_karayolu_araci": ("lpgKarayoluAraciSorgula", "LPG Karayolu Aracı", "arac"),
    "sarj_agi_isletmeci": ("sarjAgiIsletmeciLisansiSorgula", "Şarj Ağı İşletmeci Lisansı", _LISANS),
    "sarj_istasyonu": ("sarjIstasyonlari", "Şarj İstasyonu", "istasyon"),
}
DURUMLAR = ["ONAYLANDI", "SONLANDIRILDI", "IPTAL_EDILDI", "IADE_EDILDI", "FAALIYETI_GECICI_DURDURULDU"]
# One answer is never larger than this many rows; a broader query is asked to narrow down.
EN_COK_SATIR = 2000
_GIZLI = ("vergiNo",)

UYARILAR: Dict[str, Dict[str, str]] = {
    "S1": {"tr": "Bu bir sicil kaydıdır, EPDK kurul kararı değildir. Lisansı veren ya da sona erdiren kurul "
                 "kararları için kurum_karari_ara(kurum='epdk') kullanınız. Kayıt EPDK web servisinden sorgu "
                 "anında okunmuştur: {0}",
           "az": "Bu reyestr qeydidir, EPDK şurasının qərarı deyil. Lisenziyanı verən və ya ləğv edən şura "
                 "qərarları üçün kurum_karari_ara(kurum='epdk') istifadə edin. Qeyd sorğu anında EPDK veb "
                 "xidmətindən oxunub: {0}",
           "en": "This is a registry record, not a decision of the EPDK Board. For the Board decisions that grant or "
                 "end a licence use kurum_karari_ara(kurum='epdk'). The record was read from EPDK's web service at "
                 "query time: {0}"},
    "S2": uc_dil.VERI_CEKILEMEDI,
    "S3": {"tr": "Sorgu {0} kayıttan fazlasını döndürüyor; yalnız ilk kayıtlar gösterildi. Unvanı, lisans "
                 "numarasını ya da tarih aralığını daraltınız.",
           "az": "Sorğu {0} qeyddən çox qaytarır; yalnız ilk qeydlər göstərildi. Adı, lisenziya nömrəsini və ya "
                 "tarix aralığını daraldın.",
           "en": "The query returns more than {0} records; only the first ones are shown. Narrow the name, the "
                 "licence number or the date range."},
}


def _tarih(deger: Any, son: bool = False) -> str:
    """``2024-01-31`` or ``31.01.2024`` → ``2024-01-31T00:00:00Z`` (the form in EPDK's Swagger example)."""
    s = str(deger or "").strip()
    if not s:
        return ""
    t = tr_tarih(s)
    if len(t) == 10 and t[2] == "." and t[5] == ".":
        s = "%s-%s-%s" % (t[6:], t[3:5], t[:2])
    if len(s) < 10 or s[4] != "-" or s[7] != "-":
        raise ValueError(s)
    return s[:10] + ("T23:59:59Z" if son else "T00:00:00Z")


def _durumlar(deger: Any) -> List[str]:
    if not deger:
        return list(DURUMLAR)
    parca = deger if isinstance(deger, list) else str(deger).replace(";", ",").split(",")
    out = [tr_fold(str(p).strip()).upper().replace(" ", "_") for p in parca if str(p).strip()]
    bad = [d for d in out if d not in DURUMLAR]
    if bad:
        raise ValueError("durum şunlardan biri olmalı: %s" % ", ".join(d.lower() for d in DURUMLAR))
    return out


def govde(tur: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """The JSON body for one registry from the tool's arguments; raises ValueError on a bad argument or on a
    query with no narrowing filter (a whole registry is not pulled in one call)."""
    _, _, cins = TURLER[tur]
    unvan = str(args.get("unvan") or args.get("query") or "").strip()
    body: Dict[str, Any] = {}
    if cins == "istasyon":
        alanlar = {"lisansNo": args.get("lisans_no"), "sarjIstasyonuNo": args.get("istasyon_no"),
                   "sarjIstasyonuAdi": args.get("istasyon_adi") or unvan, "markaAdi": args.get("marka")}
        body = {k: str(v).strip() for k, v in alanlar.items() if v and str(v).strip()}
        if not body:
            raise ValueError("sarj_istasyonu için lisans_no (işletmecinin), istasyon_no, istasyon_adi ya da marka "
                             "gerekli.")
        if args.get("yesil") is not None and str(args.get("yesil")).strip() != "":
            body["yesilSarjIstasyonuMu"] = str(args.get("yesil")).strip().lower() in ("1", "true", "evet", "yes")
        if args.get("hizmet_sekli"):
            body["hizmetSekli"] = tr_fold(str(args["hizmet_sekli"]).strip()).upper().replace(" ", "_")
        return body
    if cins == "arac":
        if not args.get("lisans_no"):
            raise ValueError("lpg_karayolu_araci için lisans_no gerekli.")
        return {"lisansNo": str(args["lisans_no"]).strip()}
    if unvan:
        body["unvan"] = tr_upper(unvan)
    if args.get("vergi_no"):
        body["vergiNo"] = str(args["vergi_no"]).strip()
    if cins == _BAYI:
        if args.get("lisans_no") or args.get("bayi_lisans_no"):
            body["bayiLisansNo"] = str(args.get("bayi_lisans_no") or args.get("lisans_no")).strip()
        if args.get("dagitici_lisans_no"):
            body["dagiticiLisansNo"] = str(args["dagitici_lisans_no"]).strip()
    elif cins == "yetki":
        if args.get("lisans_no") or args.get("uygunluk_yazisi_no"):
            body["uygunlukYazisiNo"] = str(args.get("uygunluk_yazisi_no") or args.get("lisans_no")).strip()
    elif args.get("lisans_no"):
        body["lisansNo"] = str(args["lisans_no"]).strip()
    for anahtar, alan, son in (("baslangic_from", "lisansBaslangicTarihiMin", False),
                               ("baslangic_to", "lisansBaslangicTarihiMax", True),
                               ("bitis_from", "lisansBitisTarihiMin", False),
                               ("bitis_to", "lisansBitisTarihiMax", True)):
        if args.get(anahtar):
            try:
                body[alan] = _tarih(args[anahtar], son)
            except ValueError:
                raise ValueError("%s tarih olmalı (YYYY-AA-GG ya da GG.AA.YYYY)." % anahtar)
    if not body:
        raise ValueError("Bir daraltma gerekli: unvan (ya da query), lisans_no, vergi_no ya da tarih aralığı.")
    if cins == "yetki":
        if args.get("durum"):
            body["yetkiDurumu"] = _durumlar(args["durum"])
    else:
        body["lisansDurumu"] = _durumlar(args.get("durum"))
    return body


def _sorgula(tur: str, body: Dict[str, Any]) -> Any:
    """``(rows, columns)`` from the registry, or the error dict to return."""
    ucu, _, _ = TURLER[tur]
    adres = "%s/%s/" % (API, ucu)
    try:
        _, _, ham, _ = _http.request("GET", "/%s/" % ucu, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                     headers={"Content-Type": "application/json; charset=utf-8"})
    except HttpError as exc:
        if exc.status in (400, 401, 422):
            # The gateway names a missing or wrong field in JSON ({"hata": ..., "lisansDurumu": [...]}).
            try:
                hata = json.loads(exc.body.decode("utf-8", "replace"))
            except ValueError:
                hata = {}
            if isinstance(hata, dict) and hata.get("hata"):
                return gecersiz("EPDK web servisi: %s %s" % (hata["hata"], json.dumps(
                    {k: v for k, v in hata.items() if k != "hata"}, ensure_ascii=False)))
        out = {"error": "EPDK web servisine erişilemedi: %s" % str(exc)[:300],
               "error_code": "UPSTREAM_RATE_LIMIT" if exc.status == 429 else "UPSTREAM_UNAVAILABLE",
               "unavailable": True, "retry": True, "retry_after_s": 60, "source_url": adres}
        return uc_dil.ekle(out, UYARILAR, ["S2"], adres)
    try:
        veri = json.loads(ham.decode("utf-8", "replace"))
    except ValueError:
        veri = None
    if not isinstance(veri, dict) or not isinstance(veri.get("data"), list):
        out = {"error": "EPDK web servisinin cevabı beklenen biçimde değil.", "error_code": "UPSTREAM_FORMAT",
               "unavailable": True, "retry": False, "source_url": adres}
        return uc_dil.ekle(out, UYARILAR, ["S2"], adres)
    return veri["data"], veri.get("columnNames") or []


def _no(satir: Dict[str, Any]) -> str:
    for alan in ("lisansNo", "bayiLisansNo", "sarjIstasyonuNo", "uygunlukYazisiNo", "plaka", "aracPlaka"):
        if satir.get(alan):
            return str(satir[alan])
    return ""


def _sade(satir: Dict[str, Any], vergi_goster: bool) -> Dict[str, Any]:
    out = {}
    for k, v in satir.items():
        if k in _GIZLI and not vergi_goster:
            continue
        if isinstance(v, str) and len(v) >= 10 and v[4:5] == "-" and v[7:8] == "-" and "T" in v:
            v = tr_tarih(v)
        out[k] = v
    return out


def _kunye(tur: str, satir: Dict[str, Any], sorgu_gunu: str) -> str:
    _, etiket, _ = TURLER[tur]
    sahip = satir.get("lisansSahibiUnvani") or satir.get("unvan") or satir.get("sarjIstasyonuAdi") or ""
    durum = satir.get("lisansDurumu") or satir.get("yetkiDurumu") or ""
    return "%s (EPDK web servisi, sorgu tarihi %s)" % (
        kunye("EPDK %s sicil kaydı" % etiket, _no(satir), sahip, "durum %s" % durum if durum else ""), sorgu_gunu)


def _bugun() -> str:
    return time.strftime("%d.%m.%Y", time.localtime())


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    tur = str(args.get("tur") or "").strip().lower()
    if tur not in TURLER:
        return gecersiz("tur gerekli; şunlardan biri: %s" % ", ".join(TURLER))
    try:
        body = govde(tur, args)
    except ValueError as exc:
        return gecersiz(str(exc))
    sonuc = _sorgula(tur, body)
    if isinstance(sonuc, dict):
        return sonuc
    satirlar, kolonlar = sonuc
    il = tr_fold(str(args.get("il") or "").strip())
    if il:
        satirlar = [s for s in satirlar if tr_fold(str(s.get("il") or "")) == il]
    limit = sayi(args.get("limit") or args.get("page_size"), 20)
    sayfa = sayi(args.get("page"), 1, en_cok=100)
    gun = _bugun()
    vergi = bool(args.get("vergi_no"))
    sonuclar = []
    for s in satirlar[(sayfa - 1) * limit: sayfa * limit]:
        r = _sade(s, vergi)
        r.update({"id": "%s:%s" % (tur, _no(s)), "citation": _kunye(tur, s, gun)})
        sonuclar.append(r)
    ucu, etiket, _ = TURLER[tur]
    out = {"query": body, "tur": tur, "sicil": etiket, "total": len(satirlar), "page": sayfa, "results": sonuclar,
           "source_url": "%s/%s/" % (API, ucu), "kolonlar": [k for k in kolonlar if k not in _GIZLI or vergi],
           "note": "Canlı sicil sorgusu (EPDK web servisi). Vergi numarası gösterilmez; vergi_no ile arama yapılabilir. "
                   "Kurul kararları için kurum='epdk'."}
    kodlar = ["S1"] + (["S3"] if len(satirlar) >= EN_COK_SATIR else [])
    return uc_dil.ekle(out, UYARILAR, kodlar, "%s/%s/" % (API, ucu), {"S3": str(EN_COK_SATIR)})


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip()
    tur, _, no = kimlik.partition(":")
    tur = tur.strip().lower()
    if tur not in TURLER or not no.strip():
        return gecersiz("id, kurum_karari_ara sonucundaki kimliktir (ör. sarj_agi_isletmeci:ŞH/11699-1/00117).")
    _, _, cins = TURLER[tur]
    arg = {"istasyon_no": no} if cins == "istasyon" else {"lisans_no": no}
    try:
        body = govde(tur, arg)
    except ValueError as exc:
        return gecersiz(str(exc))
    sonuc = _sorgula(tur, body)
    if isinstance(sonuc, dict):
        return sonuc
    satirlar = [s for s in sonuc[0] if _no(s) == no.strip()] or sonuc[0]
    ucu, etiket, _ = TURLER[tur]
    adres = "%s/%s/" % (API, ucu)
    if not satirlar:
        return {"error": "EPDK %s sicilinde %s yok." % (etiket, no), "error_code": "NOT_FOUND", "retry": False,
                "source_url": adres}
    gun = _bugun()
    out = {"id": kimlik, "sicil": etiket, "kayitlar": [_sade(s, False) for s in satirlar],
           "citation": _kunye(tur, satirlar[0], gun), "source_url": adres}
    return uc_dil.ekle(out, UYARILAR, ["S1"], adres)


SEARCH_SCHEMA = {"type": "object", "properties": {
    "tur": {"type": "string", "enum": list(TURLER), "description": "Hangi sicil (lisans türü ya da şarj istasyonu)"},
    "query": {"type": "string", "description": "Unvan (lisans sahibi) ya da şarj istasyonu adı"},
    "unvan": {"type": "string"}, "lisans_no": {"type": "string"}, "vergi_no": {"type": "string"},
    "durum": {"type": "string", "description": "onaylandi, sonlandirildi, iptal_edildi, iade_edildi, "
                                               "faaliyeti_gecici_durduruldu (virgülle birden çok; boş: hepsi)"},
    "baslangic_from": {"type": "string"}, "baslangic_to": {"type": "string"},
    "bitis_from": {"type": "string"}, "bitis_to": {"type": "string"},
    "bayi_lisans_no": {"type": "string"}, "dagitici_lisans_no": {"type": "string"},
    "istasyon_no": {"type": "string"}, "istasyon_adi": {"type": "string"}, "marka": {"type": "string"},
    "yesil": {"type": "boolean"}, "hizmet_sekli": {"type": "string"},
    "il": {"type": "string", "description": "Sonucu ile göre süzer (sicilin kendi il alanı)"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}},
    "required": ["tur"]}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Arama sonucundaki kimlik (<tur>:<lisans no>, ör. "
                                            "sarj_istasyonu:ŞRJ/5357)"}},
    "required": ["id"]}

SOURCE = Source(
    key="epdk_sicil", label="EPDK lisans ve şarj istasyonu sicili (EPDK web servisleri)", kind="kurum",
    notes="Canlı sicil. Elektrik, doğal gaz, petrol, LPG ve şarj ağı işletmeci lisansları ile şarj istasyonları, "
          "EPDK'nın kendi web servisinden sorgu anında. tur zorunlu; unvan, lisans no, vergi no ya da tarih "
          "aralığıyla daraltılır. Sicil kaydıdır, kurul kararı değildir (kararlar için kurum='epdk'). Vergi "
          "numarası gösterilmez.",
    search=search, get=get, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=SAYFA,
    tur_etiketi="canlı sicil",
)
