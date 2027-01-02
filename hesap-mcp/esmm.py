"""esmm: Serbest Meslek Makbuzu (e-SMM) hesabı (KDV, GVK m. 94 stopaj, KDV tevkifatı).

Bu modülde SABİT ORAN YA DA TUTAR YOKTUR. Stopaj oranı (BKK 2009/14592), KDV oranları (CB Kararı 7346 ve 1594),
KDV tevkifat oranı (KDV GUT I/C-2.1.3.2.2) ve tevkifat alt sınırı (VUK m. 232, VUK Genel Tebliği Sıra No: 602)
`veri/tarife_2026.json` içindeki resmî kayıtlardan okunur.

Desteklenen yönler: brütten nete (`brutten`), netten brüte (`netten`), KDV dahilden (`kdv_dahil`).
Desteklenen alıcı kırılımı: vergi mükellefi olmayan gerçek kişi (`sahis`), şirket / vergi mükellefi (`sirket`),
belirlenmiş alıcı kamu kurumu / banka / borsaya kote şirket (`kurum`).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional

import hesap
from hesap import HesapHatasi, _bicim, _d, _tl, kaynak

_E: Dict[str, Any] = hesap._VERI.get("esmm") or {}
_KURUS = Decimal("0.01")


def _yuvarla(x: Decimal) -> Decimal:
    return x.quantize(_KURUS, rounding=ROUND_HALF_UP)


def _yuzde(x: Decimal) -> str:
    s = format(x.normalize(), "f")
    return "%" + s.replace(".", ",")


def _musteri_bul(kod: str) -> Dict[str, Any]:
    for m in _E.get("musteri_turleri") or []:
        if m["kod"] == kod:
            return m
    gecerli = ", ".join("'%s'" % m["kod"] for m in (_E.get("musteri_turleri") or []))
    raise HesapHatasi("`musteri_turu`: %s." % gecerli)


def _hizmet_bul(kod: str) -> Dict[str, Any]:
    for h in _E.get("hizmet_turleri") or []:
        if h["kod"] == kod:
            return h
    gecerli = ", ".join("'%s'" % h["kod"] for h in (_E.get("hizmet_turleri") or []))
    raise HesapHatasi("`hizmet_turu`: %s." % gecerli)


def _kdv_bul(kod: str) -> Dict[str, Any]:
    kdv_map = _E.get("kdv") or {}
    if kod not in kdv_map:
        gecerli = ", ".join("'%s'" % k for k in kdv_map)
        raise HesapHatasi("`kdv_turu`: %s." % gecerli)
    return kdv_map[kod]


def esmm(tutar: Optional[float], hesap_yonu: str = "brutten", musteri_turu: str = "sirket",
         hizmet_turu: str = "dava_icra", kdv_turu: str = "genel",
         kdv_tevkifati: Optional[bool] = None) -> Dict[str, Any]:
    """Serbest Meslek Makbuzu (e-SMM) hesabı."""
    if not _E:
        raise HesapHatasi("e-SMM verisi yüklenemedi.")
    if tutar is None or tutar <= 0:
        raise HesapHatasi("`tutar` gerekli: makbuz tutarı (TL).")
    if hesap_yonu not in ("brutten", "netten", "kdv_dahil"):
        raise HesapHatasi("`hesap_yonu`: 'brutten', 'netten' ya da 'kdv_dahil'.")

    musteri = _musteri_bul(musteri_turu)
    hizmet = _hizmet_bul(hizmet_turu)
    kdv_kaydi = _kdv_bul(kdv_turu)
    stopaj_kaydi = _E["stopaj"]
    tevkifat_kaydi = _E["tevkifat"]

    t = _d(tutar)
    stopaj_orani = _d(stopaj_kaydi["oran_yuzde"]) / Decimal(100) if musteri["stopaj"] else Decimal(0)
    kdv_orani = _d(kdv_kaydi["oran_yuzde"]) / Decimal(100)
    tev_pay = Decimal(tevkifat_kaydi["pay"])
    tev_payda = Decimal(tevkifat_kaydi["payda"])
    tev_orani = tev_pay / tev_payda
    alt_sinir = _d(tevkifat_kaydi["alt_sinir_tl"])

    otomatik_tevkifat_aday = bool(musteri["kdv_tevkifati_olasi"] and hizmet["kdv_tevkifatina_tabi"])
    notlar: List[str] = []
    ek_teyit: List[str] = []

    if kdv_tevkifati is not None:
        tevkifat_uygulanir = bool(kdv_tevkifati)
        if tevkifat_uygulanir and not hizmet["kdv_tevkifatina_tabi"]:
            ek_teyit.append(
                "KDV tevkifatı kullanıcı tarafından zorunlu açıldı; ancak KDV GUT I/C-2.1.3.2.2 uyarınca yargı "
                "mercileri nezdindeki vekâlet hizmetleri (dava ve icra) tevkifata tabi değildir."
            )
        if tevkifat_uygulanir and not musteri["kdv_tevkifati_olasi"]:
            ek_teyit.append(
                "KDV tevkifatı kullanıcı tarafından zorunlu açıldı; ancak danışmanlık hizmetlerinde %d/%d KDV "
                "tevkifatı yalnız KDV GUT I/C-2.1.3.1/b kapsamındaki belirlenmiş alıcılar için uygulanır."
                % (tevkifat_kaydi["pay"], tevkifat_kaydi["payda"])
            )
    else:
        tevkifat_uygulanir = False
        if otomatik_tevkifat_aday:
            if hesap_yonu == "brutten":
                kdv_dahil_aday = t * (Decimal(1) + kdv_orani)
                tevkifat_uygulanir = kdv_dahil_aday > alt_sinir
            elif hesap_yonu == "kdv_dahil":
                tevkifat_uygulanir = t > alt_sinir
            else:
                carpan_yok = Decimal(1) - stopaj_orani + kdv_orani
                brut_yok = t / carpan_yok
                kdv_dahil_yok = brut_yok * (Decimal(1) + kdv_orani)
                tevkifat_uygulanir = kdv_dahil_yok > alt_sinir
            if not tevkifat_uygulanir:
                notlar.append(
                    "İşlemin KDV dahil bedeli %d yılı tevkifat alt sınırını (%s TL, VUK m. 232) aşmadığından "
                    "KDV tevkifatı uygulanmadı." % (tevkifat_kaydi["alt_sinir_yil"], _bicim(alt_sinir))
                )

    etkin_tev = tev_orani if tevkifat_uygulanir else Decimal(0)

    if hesap_yonu == "brutten":
        brut = _yuvarla(t)
    elif hesap_yonu == "kdv_dahil":
        brut = _yuvarla(t / (Decimal(1) + kdv_orani))
    else:
        carpan = Decimal(1) - stopaj_orani + kdv_orani * (Decimal(1) - etkin_tev)
        if carpan <= 0:
            raise HesapHatasi("Oran bileşimi geçersiz.")
        brut = _yuvarla(t / carpan)

    stopaj = _yuvarla(brut * stopaj_orani)
    net_ucret = brut - stopaj
    hesaplanan_kdv = _yuvarla(brut * kdv_orani)
    tevkif_edilen_kdv = _yuvarla(hesaplanan_kdv * etkin_tev) if tevkifat_uygulanir else Decimal(0)
    beyan_edilen_kdv = hesaplanan_kdv - tevkif_edilen_kdv
    tahsil_edilen = net_ucret + beyan_edilen_kdv
    kdv_dahil_toplam = brut + hesaplanan_kdv

    if kdv_tevkifati is True and kdv_dahil_toplam <= alt_sinir:
        ek_teyit.append(
            "KDV dahil tutar (%s TL) %d yılı fatura düzenleme ve tevkifat alt sınırının (%s TL) altında; "
            "tevkifat uygulanıp uygulanmayacağını teyit edin."
            % (_bicim(_tl(kdv_dahil_toplam)), tevkifat_kaydi["alt_sinir_yil"], _bicim(alt_sinir))
        )

    kdv_kaynak_obj = kaynak(kdv_kaydi["kaynak"])
    kdv_oran_kaynak = kaynak(kdv_kaydi.get("oran_kaynak") or kdv_kaydi["kaynak"])
    stopaj_kaynak_obj = kaynak(stopaj_kaydi["kaynak"])
    vuk_kaynak_obj = kaynak(tevkifat_kaydi["alt_sinir_kaynak"])
    kdv_gut_kaynak = kaynak(tevkifat_kaydi["teblig_kaynak"])
    kdv_gut50_kaynak = kaynak(tevkifat_kaydi["sinir_teblig_kaynak"])

    if kdv_turu == "indirimli":
        kdv_dayanak = "%s; %s (%s); oran: %s (%s)" % (
            kdv_kaydi["kanun_citation"], kdv_kaynak_obj["ad"], kdv_kaynak_obj["rg"],
            kdv_oran_kaynak["ad"], kdv_oran_kaynak["rg"],
        )
    else:
        kdv_dayanak = "%s; %s (%s)" % (kdv_kaydi["kanun_citation"], kdv_kaynak_obj["ad"], kdv_kaynak_obj["rg"])

    stopaj_dayanak = (
        "%s; %s (%s)" % (stopaj_kaydi["kanun_citation"], stopaj_kaynak_obj["ad"], stopaj_kaynak_obj["rg"])
        if musteri["stopaj"]
        else "%s (vergi mükellefi olmayan gerçek kişi stopaj yükümlüsü değildir)" % stopaj_kaydi["kanun_citation"]
    )

    tevkifat_dayanak = "%s; %s I/C-2.1.3.2.2; sınır: %s (%s) ve %s (%s)" % (
        tevkifat_kaydi["kanun_citation"], kdv_gut_kaynak["ad"],
        kdv_gut50_kaynak["ad"], kdv_gut50_kaynak["rg"],
        vuk_kaynak_obj["ad"], vuk_kaynak_obj["rg"],
    )

    kalemler = [
        {"kod": "brut_ucret", "kalem": "Brüt serbest meslek ücreti", "tutar_tl": _tl(brut),
         "dayanak": _E["kazanc_citation"]},
        {"kod": "stopaj", "kalem": "Gelir vergisi stopajı (%s)" % _yuzde(stopaj_orani * 100),
         "tutar_tl": _tl(stopaj), "dayanak": stopaj_dayanak,
         "hesap": "%s TL × %s" % (_bicim(_tl(brut)), _yuzde(stopaj_orani * 100))},
        {"kod": "net_ucret", "kalem": "Net ücret (stopaj sonrası)", "tutar_tl": _tl(net_ucret),
         "dayanak": stopaj_kaydi["kanun_citation"],
         "hesap": "%s TL eksi %s TL" % (_bicim(_tl(brut)), _bicim(_tl(stopaj)))},
        {"kod": "hesaplanan_kdv", "kalem": "Hesaplanan KDV (%s)" % _yuzde(kdv_orani * 100),
         "tutar_tl": _tl(hesaplanan_kdv), "dayanak": kdv_dayanak,
         "hesap": "%s TL × %s" % (_bicim(_tl(brut)), _yuzde(kdv_orani * 100))},
    ]

    if tevkifat_uygulanir:
        kalemler.append({
            "kod": "kdv_tevkifati",
            "kalem": "Tevkif edilen KDV (%d/%d, alıcı 2 No.lu KDV ile öder)" % (tevkifat_kaydi["pay"], tevkifat_kaydi["payda"]),
            "tutar_tl": _tl(tevkif_edilen_kdv),
            "dayanak": tevkifat_dayanak,
            "hesap": "%s TL × %d/%d" % (_bicim(_tl(hesaplanan_kdv)), tevkifat_kaydi["pay"], tevkifat_kaydi["payda"]),
        })
        kalemler.append({
            "kod": "beyan_edilen_kdv",
            "kalem": "Avukata ödenen KDV (%d/%d)" % (tevkifat_kaydi["payda"] - tevkifat_kaydi["pay"], tevkifat_kaydi["payda"]),
            "tutar_tl": _tl(beyan_edilen_kdv),
            "dayanak": tevkifat_dayanak,
            "hesap": "%s TL eksi %s TL" % (_bicim(_tl(hesaplanan_kdv)), _bicim(_tl(tevkif_edilen_kdv))),
        })

    kalemler.append({
        "kod": "tahsil_edilen",
        "kalem": "Net tahsil edilen (avukata ödenecek toplam)",
        "tutar_tl": _tl(tahsil_edilen),
        "dayanak": "%s; %s" % (stopaj_kaydi["kanun_citation"], kdv_kaydi["kanun_citation"]),
        "hesap": "Net ücret %s TL + ödenen KDV %s TL" % (_bicim(_tl(net_ucret)), _bicim(_tl(beyan_edilen_kdv))),
    })

    notlar = [
        "Alıcı: %s; hizmet: %s; KDV: %s." % (musteri["ad"], hizmet["ad"], kdv_kaydi["ad"]),
        "KDV dahil toplam hizmet bedeli %s TL; avukatın net tahsil edeceği tutar %s TL."
        % (_bicim(_tl(kdv_dahil_toplam)), _bicim(_tl(tahsil_edilen))),
        "Müvekkilin vergi dairesine beyan edip ödeyeceği toplam kesinti: stopaj %s TL%s."
        % (_bicim(_tl(stopaj)),
           (" + KDV tevkifatı %s TL = %s TL" % (_bicim(_tl(tevkif_edilen_kdv)), _bicim(_tl(stopaj + tevkif_edilen_kdv))))
           if tevkifat_uygulanir else ""),
    ] + notlar

    if musteri_turu == "sirket" and hizmet_turu == "danismanlik" and not tevkifat_uygulanir:
        notlar.append(
            "Alıcı şirket KDV GUT I/C-2.1.3.1/b kapsamındaki belirlenmiş alıcılardan (ör. borsada işlem gören "
            "şirket, banka, kamu kurumu) ise `musteri_turu=\"kurum\"` seçin: danışmanlıkta %d/%d KDV tevkifatı uygulanır."
            % (tevkifat_kaydi["pay"], tevkifat_kaydi["payda"])
        )

    teyit = [x for x in hesap.dogrulanamayanlar() if x.startswith("e-SMM:")] + ek_teyit

    kaynak_kodlari = ["K193", stopaj_kaydi["kaynak"], "K3065", kdv_kaydi["kaynak"]]
    if kdv_kaydi.get("oran_kaynak"):
        kaynak_kodlari.append(kdv_kaydi["oran_kaynak"])
    kaynak_kodlari += [tevkifat_kaydi["teblig_kaynak"], tevkifat_kaydi["sinir_teblig_kaynak"],
                       tevkifat_kaydi["alt_sinir_kaynak"]]

    return {
        "islem": "esmm",
        "ad": "Serbest Meslek Makbuzu (e-SMM)",
        "toplam_tl": _tl(tahsil_edilen),
        "toplam_etiketi": "Net tahsil edilen (avukata ödenecek toplam)",
        "hesap_yonu": hesap_yonu,
        "musteri_turu": musteri_turu,
        "hizmet_turu": hizmet_turu,
        "kdv_turu": kdv_turu,
        "brut_ucret_tl": _tl(brut),
        "stopaj_orani_yuzde": float(stopaj_orani * 100),
        "stopaj_tl": _tl(stopaj),
        "net_ucret_tl": _tl(net_ucret),
        "kdv_orani_yuzde": float(kdv_orani * 100),
        "hesaplanan_kdv_tl": _tl(hesaplanan_kdv),
        "kdv_tevkifati_uygulandi": tevkifat_uygulanir,
        "kdv_tevkifat_orani": "%d/%d" % (tevkifat_kaydi["pay"], tevkifat_kaydi["payda"]) if tevkifat_uygulanir else None,
        "tevkif_edilen_kdv_tl": _tl(tevkif_edilen_kdv),
        "beyan_edilen_kdv_tl": _tl(beyan_edilen_kdv),
        "kdv_dahil_toplam_tl": _tl(kdv_dahil_toplam),
        "tahsil_edilen_tl": _tl(tahsil_edilen),
        "alici_vergi_dairesi_toplam_tl": _tl(stopaj + tevkif_edilen_kdv),
        "tevkifat_alt_sinir_tl": _tl(alt_sinir),
        "kalemler": kalemler,
        "notlar": notlar,
        "teyit_edin": teyit,
        "kaynaklar": [kaynak(k) for k in dict.fromkeys(kaynak_kodlari)],
        "uyari": _E.get("uyari"),
    }


def menu() -> Dict[str, Any]:
    musteriler = [{"kod": m["kod"], "ad": m["ad"]} for m in (_E.get("musteri_turleri") or [])]
    hizmetler = [{"kod": h["kod"], "ad": h["ad"]} for h in (_E.get("hizmet_turleri") or [])]
    kdvler = [{"kod": k, "ad": v["ad"]} for k, v in (_E.get("kdv") or {}).items()]
    return {
        "surum": hesap._VERI.get("surum"),
        "islemler": [{
            "kod": "esmm",
            "ad": "Serbest Meslek Makbuzu (e-SMM)",
            "girdiler": [
                {"ad": "tutar", "tur": "tutar", "etiket": "Tutar (TL)", "zorunlu": True},
                {"ad": "hesap_yonu", "tur": "secim", "etiket": "Hesap yönü", "zorunlu": False,
                 "secenekler": [{"kod": "brutten", "ad": "Brüt ücretten hesapla"},
                                {"kod": "netten", "ad": "Net tahsil edilenden (ele geçenden) hesapla"},
                                {"kod": "kdv_dahil", "ad": "KDV dahil tutardan hesapla"}]},
                {"ad": "musteri_turu", "tur": "secim", "etiket": "Alıcı (müvekkil) türü", "zorunlu": False,
                 "secenekler": musteriler},
                {"ad": "hizmet_turu", "tur": "secim", "etiket": "Hizmet türü", "zorunlu": False,
                 "secenekler": hizmetler},
                {"ad": "kdv_turu", "tur": "secim", "etiket": "KDV oranı", "zorunlu": False,
                 "secenekler": kdvler},
                {"ad": "kdv_tevkifati", "tur": "onay",
                 "etiket": "KDV tevkifatını zorunlu uygula (%d/%d)"
                           % ((_E.get("tevkifat") or {}).get("pay", 0), (_E.get("tevkifat") or {}).get("payda", 0)),
                 "zorunlu": False},
            ],
        }],
        "kaynaklar": [kaynak(k) for k in ("BKK2009_14592", "CBK7346", "CBK1594", "KDVGUT50", "VUK602")],
    }


def durum() -> Dict[str, Any]:
    return {
        "stopaj_orani_yuzde": (_E.get("stopaj") or {}).get("oran_yuzde"),
        "kdv_turu": len(_E.get("kdv") or {}),
        "tevkifat_alt_sinir_tl": (_E.get("tevkifat") or {}).get("alt_sinir_tl"),
    }
