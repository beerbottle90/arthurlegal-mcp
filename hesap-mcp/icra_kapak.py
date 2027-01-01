"""icra_kapak: icra kapak hesabı (TBK m. 100 kronolojik mahsup, AAÜT m. 11, 492 s.K. harçları, 2548 s.K. cezaevi harcı).

Bu modülde SABİT ORAN YA DA TUTAR YOKTUR. Bütün tarife tutarları, harç oranları, çarpanlar ve faiz verileri
`veri/tarife_2026.json` içindeki resmî kaynak kayıtlarından okunur. Her kalem kendi Resmî Gazete ya da kanun
dayanağıyla döner; İcra Dairesine ödeme ile Haricen Anlaşma / Vazgeçme (492 s.K. m. 23) ayrı ayrı gösterilir.

Metinden açıkça çıkmayan uygulama ayrıntıları (tahsil harcı matrahı, haricen tahsilde cezaevi harcı)
`teyit_edin` notuyla açıkça belirtilir.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
import re
from typing import Any, Dict, List, Optional, Tuple

import faiz
import hesap
import iscilik
from hesap import HesapHatasi, _bicim, _d, _tl, kaynak

_IK: Dict[str, Any] = hesap._VERI.get("icra_kapak") or {}
_KURUS = Decimal("0.01")


def _tarih(g: date) -> str:
    return g.strftime("%d.%m.%Y")


def _yuzde(x: Decimal) -> str:
    s = format(x.normalize(), "f")
    return "%" + s.replace(".", ",")


def _asama_bul(kod: str) -> Dict[str, Any]:
    for a in _IK.get("asamalar") or []:
        if a["kod"] == kod:
            return a
    gecerli = ", ".join("'%s'" % a["kod"] for a in (_IK.get("asamalar") or []))
    raise HesapHatasi("`asama`: %s." % gecerli)


def _faiz_hesapla(faiz_turu: str, anapara: Decimal, bas: date, bit: date,
                  oran: Optional[float]) -> Tuple[Decimal, List[Dict[str, Any]]]:
    if faiz_turu == "yok" or anapara <= 0 or bit <= bas:
        return Decimal(0), []
    sonuc = faiz.faiz(faiz_turu, float(anapara), bas, bit, oran)
    return _d(sonuc["toplam_tl"]), list(sonuc.get("kalemler") or [])


def _odemeleri_ayikla(kismi_odemeler: Optional[List[Dict[str, Any]]],
                      takip_tarihi: date, hesap_tarihi: date) -> List[Tuple[date, Decimal]]:
    if not kismi_odemeler:
        return []
    if not isinstance(kismi_odemeler, list):
        raise HesapHatasi("`kismi_odemeler` tarih ve tutar içeren liste olmalı.")
    if len(kismi_odemeler) > 200:
        raise HesapHatasi("`kismi_odemeler` en çok 200 kayıt alabilir.")
    out: List[Tuple[date, Decimal]] = []
    for idx, kayit in enumerate(kismi_odemeler, 1):
        if not isinstance(kayit, dict):
            raise HesapHatasi("`kismi_odemeler[%d]` nesne olmalı: {\"tarih\": ..., \"tutar\": ...}." % idx)
        g = iscilik.tarih_ayikla(kayit.get("tarih"), "kismi_odemeler[%d].tarih" % idx)
        if g is None:
            raise HesapHatasi("`kismi_odemeler[%d].tarih` gerekli." % idx)
        if g < takip_tarihi or g > hesap_tarihi:
            raise HesapHatasi("Kısmi ödeme tarihi (%s) takip tarihi (%s) ile hesap tarihi (%s) arasında olmalı."
                              % (_tarih(g), _tarih(takip_tarihi), _tarih(hesap_tarihi)))
        ham = kayit.get("tutar")
        if ham is None or isinstance(ham, bool):
            raise HesapHatasi("`kismi_odemeler[%d].tutar` geçerli bir tutar olmalı." % idx)
        if isinstance(ham, str):
            s = ham.strip().replace(" ", "").replace("TL", "").replace("₺", "")
            if "," in s and "." in s:
                s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
            elif "," in s:
                s = s.replace(",", ".")
            elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
                s = s.replace(".", "")
            ham = s
        try:
            t = _d(ham)
        except Exception:  # noqa: BLE001
            raise HesapHatasi("`kismi_odemeler[%d].tutar` sayı olmalı." % idx) from None
        if not t.is_finite() or t <= 0 or t > Decimal("1e13"):
            raise HesapHatasi("`kismi_odemeler[%d].tutar` sıfırdan büyük olmalı." % idx)
        out.append((g, t.quantize(_KURUS, rounding=ROUND_HALF_UP)))
    out.sort(key=lambda x: x[0])
    return out


def _yuvarla(x: Decimal) -> Decimal:
    return x.quantize(_KURUS, rounding=ROUND_HALF_UP)


def icra_kapak(asil_alacak: Optional[float], takip_tarihi: Optional[date], hesap_tarihi: Optional[date],
               takip_turu: str = "ilamsiz", faiz_turu: str = "kanuni", faiz_orani: Optional[float] = None,
               takip_oncesi_faiz: Optional[float] = None, masraflar: Optional[float] = None,
               asama: str = "haciz_oncesi", odeme_suresinde: bool = False,
               pesin_harc_odendi: Optional[bool] = None,
               kismi_odemeler: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """İcra kapak hesabı: kronolojik TBK m. 100 mahsubu, AAÜT m. 11, 492 s.K. harçları ve 2548 s.K. cezaevi harcı."""
    if not _IK:
        raise HesapHatasi("İcra kapak verisi yüklenemedi.")
    if asil_alacak is None or asil_alacak <= 0:
        raise HesapHatasi("`asil_alacak` gerekli: takibe konu asıl alacak tutarı (TL).")
    if takip_tarihi is None or hesap_tarihi is None:
        raise HesapHatasi("`takip_tarihi` ve `hesap_tarihi` gerekli (GG.AA.YYYY ya da YYYY-AA-GG).")
    if hesap_tarihi < takip_tarihi:
        raise HesapHatasi("`hesap_tarihi` takip tarihinden önce olamaz.")
    if takip_turu not in ("ilamsiz", "ilamli"):
        raise HesapHatasi("`takip_turu`: 'ilamsiz' ya da 'ilamli'.")
    if faiz_turu not in ("kanuni", "ticari", "sabit", "yok"):
        raise HesapHatasi("`faiz_turu`: 'kanuni', 'ticari', 'sabit' ya da 'yok'.")
    if faiz_turu == "sabit" and (faiz_orani is None or faiz_orani <= 0):
        raise HesapHatasi("`faiz_orani` gerekli: sabit faizde yıllık yüzde oran (örn. 36).")
    if faiz_turu != "sabit" and faiz_orani is not None:
        raise HesapHatasi("`faiz_orani` yalnız 'sabit' faiz türünde verilir.")

    asama_kaydi = _asama_bul(asama)
    harc_satiri = hesap._HARC.get(asama_kaydi["harc_kodu"])
    if harc_satiri is None:
        raise HesapHatasi("Tahsil harcı kalemi veride yok: %s" % asama_kaydi["harc_kodu"])

    kalan_asil = _yuvarla(_d(asil_alacak))
    onceki_faiz = _yuvarla(_d(takip_oncesi_faiz or 0))
    kalan_faiz = onceki_faiz
    kalan_masraf = _yuvarla(_d(masraflar or 0))
    takip_cikisi = kalan_asil + onceki_faiz

    odemeler = _odemeleri_ayikla(kismi_odemeler, takip_tarihi, hesap_tarihi)
    mahsup_kurali = _IK["mahsup"]

    onceki_tarih = takip_tarihi
    toplam_isleyen_faiz = Decimal(0)
    faiz_donemleri: List[Dict[str, Any]] = []
    mahsup_dokumu: List[Dict[str, Any]] = []
    toplam_kismi_odeme = Decimal(0)

    for odeme_tarihi, odeme_tutari in odemeler:
        if odeme_tarihi > onceki_tarih and kalan_asil > 0:
            f_tutar, f_kalemler = _faiz_hesapla(faiz_turu, kalan_asil, onceki_tarih, odeme_tarihi, faiz_orani)
            toplam_isleyen_faiz += f_tutar
            kalan_faiz += f_tutar
            faiz_donemleri.extend(f_kalemler)
            onceki_tarih = odeme_tarihi
        toplam_kismi_odeme += odeme_tutari
        kalan_odeme = odeme_tutari
        masrafa = min(kalan_odeme, kalan_masraf)
        kalan_masraf -= masrafa
        kalan_odeme -= masrafa
        faize = min(kalan_odeme, kalan_faiz)
        kalan_faiz -= faize
        kalan_odeme -= faize
        asila = min(kalan_odeme, kalan_asil)
        kalan_asil -= asila
        kalan_odeme -= asila
        mahsup_dokumu.append({
            "tarih": odeme_tarihi.isoformat(),
            "odeme_tl": _tl(odeme_tutari),
            "masrafa_mahsup_tl": _tl(masrafa),
            "faize_mahsup_tl": _tl(faize),
            "asil_alacaga_mahsup_tl": _tl(asila),
            "fazla_odeme_tl": _tl(kalan_odeme),
            "kalan_asil_tl": _tl(kalan_asil),
            "kalan_faiz_tl": _tl(kalan_faiz),
            "kalan_masraf_tl": _tl(kalan_masraf),
            "dayanak": mahsup_kurali["citation"],
        })

    if hesap_tarihi > onceki_tarih and kalan_asil > 0:
        f_tutar, f_kalemler = _faiz_hesapla(faiz_turu, kalan_asil, onceki_tarih, hesap_tarihi, faiz_orani)
        toplam_isleyen_faiz += f_tutar
        kalan_faiz += f_tutar
        faiz_donemleri.extend(f_kalemler)

    vekalet_sonuc = hesap.vekalet_icra("para", float(takip_cikisi), odeme_suresinde=bool(odeme_suresinde))
    icra_vekalet = _yuvarla(_d(vekalet_sonuc["asgari_tl"]))
    vekalet_dayanak = vekalet_sonuc["kalemler"][0]["dayanak"]

    # Tahsil harcı (492 s.K. (1) sayılı tarife B-I-3)
    tahsil_orani = _d(harc_satiri["oran_yuzde"])
    tahsil_matrahi = kalan_asil + kalan_faiz
    tahsil_harci_brut = _yuvarla(tahsil_matrahi * tahsil_orani / Decimal(100))

    # Peşin harç mahsubu (492 s.K. m. 29: ilamsız takipte binde 5)
    pesin_kurali = _IK["pesin_harc"]
    pesin_uygula = (takip_turu == "ilamsiz") if pesin_harc_odendi is None else bool(pesin_harc_odendi)
    pesin_orani_binde = _d(pesin_kurali["oran_binde"])
    pesin_harc_tam = _yuvarla(takip_cikisi * pesin_orani_binde / Decimal(1000)) if pesin_uygula else Decimal(0)
    pesin_mahsup_icra = min(pesin_harc_tam, tahsil_harci_brut)
    odenecek_tahsil_harci = tahsil_harci_brut - pesin_mahsup_icra

    # Cezaevi harcı (2548 s.K. m. 1: %2, borçluya yükletilemez)
    cezaevi_kurali = _IK["cezaevi_harci"]
    cezaevi_orani = _d(cezaevi_kurali["oran_yuzde"])
    cezaevi_harci = _yuvarla(tahsil_matrahi * cezaevi_orani / Decimal(100))

    # Haricen anlaşma ve vazgeçme (492 s.K. m. 23)
    vazgecme_kurali = _IK["vazgecme"]
    vazgecme_carpani = _d(vazgecme_kurali["satis_sonrasi_carpan"] if asama_kaydi.get("satis_sonrasi")
                          else vazgecme_kurali["carpan"])
    haricen_tahsil_brut = _yuvarla(tahsil_harci_brut * vazgecme_carpani)
    pesin_mahsup_haricen = min(pesin_harc_tam, haricen_tahsil_brut)
    haricen_odenecek_harc = haricen_tahsil_brut - pesin_mahsup_haricen

    alacakli_toplam = kalan_asil + kalan_faiz + kalan_masraf + icra_vekalet
    icra_dairesi_toplam = alacakli_toplam + odenecek_tahsil_harci
    alacakliya_net = max(Decimal(0), alacakli_toplam - cezaevi_harci)
    haricen_toplam = alacakli_toplam + haricen_odenecek_harc

    harc_dayanak = hesap._harc_dayanak(asama_kaydi["harc_kodu"])
    basvurma = hesap._HARC["B-I-1"]

    kalemler = [
        {"kod": "asil_alacak", "kalem": "Kalan asıl alacak", "tutar_tl": _tl(kalan_asil),
         "dayanak": mahsup_kurali["citation"] if odemeler else "Takip talebi (kullanıcı girdisi)"},
        {"kod": "faiz", "kalem": "Kalan işlemiş faiz", "tutar_tl": _tl(kalan_faiz),
         "dayanak": "3095 s.K. ve %s" % mahsup_kurali["citation"] if faiz_turu != "yok" else "Faizsiz takip",
         "hesap": "Takip öncesi %s TL + takip sonrası işleyen %s TL (kısmi ödeme mahsubu sonrası)"
                  % (_bicim(_tl(onceki_faiz)), _bicim(_tl(toplam_isleyen_faiz)))},
        {"kod": "masraflar", "kalem": "Kalan takip masrafları", "tutar_tl": _tl(kalan_masraf),
         "dayanak": "Kullanıcı girdisi (güncel icraya başvurma harcı: %s TL, %s)"
                    % (_bicim(basvurma["tutar_tl"]), hesap._harc_dayanak("B-I-1"))},
        {"kod": "icra_vekalet", "kalem": "İcra vekâlet ücreti (asgari)", "tutar_tl": _tl(icra_vekalet),
         "dayanak": vekalet_dayanak,
         "hesap": "Takip çıkışı %s TL üzerinden AAÜT hesabı%s"
                  % (_bicim(_tl(takip_cikisi)), " (ödeme süresi indirimi, AAÜT m. 11/4)" if odeme_suresinde else "")},
        {"kod": asama_kaydi["harc_kodu"], "kalem": "Tahsil harcı (%s, net)" % asama_kaydi["ad"],
         "tutar_tl": _tl(odenecek_tahsil_harci),
         "dayanak": "%s; %s" % (harc_dayanak, pesin_kurali["citation"]) if pesin_mahsup_icra else harc_dayanak,
         "hesap": "Matrah %s TL × %s = %s TL%s" % (
             _bicim(_tl(tahsil_matrahi)), _yuzde(tahsil_orani), _bicim(_tl(tahsil_harci_brut)),
             ("; peşin harç mahsubu (%s TL) düşüldü" % _bicim(_tl(pesin_mahsup_icra))) if pesin_mahsup_icra else "")},
    ]

    ayrica = [
        {"kod": "cezaevi_harci", "kalem": "Cezaevi harcı (alacaklıdan kesilir, borçluya yükletilemez)",
         "tutar_tl": _tl(cezaevi_harci),
         "dayanak": cezaevi_kurali["citation"],
         "hesap": "Matrah %s TL × %s = %s TL (alacaklıya net kalan: %s TL)"
                  % (_bicim(_tl(tahsil_matrahi)), _yuzde(cezaevi_orani), _bicim(_tl(cezaevi_harci)),
                     _bicim(_tl(alacakliya_net)))},
    ]

    notlar = [
        "Takip çıkışı %s TL (asıl alacak %s TL + takip öncesi faiz %s TL); hesap aralığı %s ile %s arası."
        % (_bicim(_tl(takip_cikisi)), _bicim(asil_alacak), _bicim(_tl(onceki_faiz)),
           _tarih(takip_tarihi), _tarih(hesap_tarihi)),
        "İcra Dairesine ödenecek kapak toplamı %s TL; Haricen anlaşma ve vazgeçme toplamı %s TL."
        % (_bicim(_tl(icra_dairesi_toplam)), _bicim(_tl(haricen_toplam))),
        "Cezaevi harcı (%s TL, %s) borçluya yükletilemez; icra veznesinden tahsilatta alacaklıdan kesilir."
        % (_bicim(_tl(cezaevi_harci)), cezaevi_kurali["citation"]),
        "Haricen vazgeçme harcı: %s: %s" % (vazgecme_kurali["citation"], vazgecme_kurali["alinti"]),
        "İcraya başvurma harcı (B-I-1) güncel tutarı %s TL; takip masrafları toplamına kullanıcı girdisi olarak eklenir."
        % _bicim(basvurma["tutar_tl"]),
    ]
    if odemeler:
        notlar.insert(
            4,
            "Kısmi ödeme mahsubu (%s): önce takip giderleri, sonra işlemiş faiz, kalanı asıl alacaktan düşüldü."
            % mahsup_kurali["citation"],
        )

    teyit = [x for x in hesap.dogrulanamayanlar() if x.startswith("İcra kapak:")]
    if faiz_turu != "yok":
        teyit += [x for x in hesap.dogrulanamayanlar() if x.startswith("Faiz:") and "gün sayımı" in x]

    kaynak_kodlari = ["AAUT2026", hesap._VERI["harc"]["kaynak"], "K492", "K2548", "K6098"]
    if faiz_turu in ("kanuni", "ticari"):
        kaynak_kodlari += ["K3095", "K7589", "TCMBTABLO"]

    return {
        "islem": "icra_kapak",
        "ad": "İcra Kapak Hesabı",
        "toplam_tl": _tl(icra_dairesi_toplam),
        "toplam_etiketi": "İcra Dairesine ödenecek kapak toplamı",
        "takip": {
            "takip_turu": takip_turu,
            "takip_tarihi": takip_tarihi.isoformat(),
            "hesap_tarihi": hesap_tarihi.isoformat(),
            "asama": asama,
            "asama_adi": asama_kaydi["ad"],
            "faiz_turu": faiz_turu,
            "asil_alacak_baslangic_tl": _tl(_d(asil_alacak)),
            "takip_oncesi_faiz_tl": _tl(onceki_faiz),
            "takip_cikisi_tl": _tl(takip_cikisi),
            "toplam_kismi_odeme_tl": _tl(toplam_kismi_odeme),
        },
        "kalemler": kalemler,
        "ayrica": ayrica,
        "icra_dairesi": {
            "alacakli_toplam_tl": _tl(alacakli_toplam),
            "tahsil_harci_matrahi_tl": _tl(tahsil_matrahi),
            "tahsil_harci_orani_yuzde": float(tahsil_orani),
            "tahsil_harci_brut_tl": _tl(tahsil_harci_brut),
            "pesin_harc_mahsup_tl": _tl(pesin_mahsup_icra),
            "odenecek_tahsil_harci_tl": _tl(odenecek_tahsil_harci),
            "borclunun_odeyecegi_toplam_tl": _tl(icra_dairesi_toplam),
            "cezaevi_harci_tl": _tl(cezaevi_harci),
            "alacakliya_net_gececek_tl": _tl(alacakliya_net),
        },
        "haricen_anlasma": {
            "alacakli_toplam_tl": _tl(alacakli_toplam),
            "vazgecme_carpani": float(vazgecme_carpani),
            "haricen_tahsil_harci_brut_tl": _tl(haricen_tahsil_brut),
            "pesin_harc_mahsup_tl": _tl(pesin_mahsup_haricen),
            "odenecek_vazgecme_harci_tl": _tl(haricen_odenecek_harc),
            "borclunun_odeyecegi_toplam_tl": _tl(haricen_toplam),
            "cezaevi_harci_tl": 0.0,
            "alacakliya_net_gececek_tl": _tl(alacakli_toplam),
            "dayanak": vazgecme_kurali["citation"],
        },
        "faiz_dokumu": faiz_donemleri,
        "mahsup_dokumu": mahsup_dokumu,
        "notlar": notlar,
        "teyit_edin": teyit,
        "kaynaklar": [kaynak(k) for k in dict.fromkeys(kaynak_kodlari)],
        "uyari": _IK.get("uyari"),
    }


def menu() -> Dict[str, Any]:
    asamalar = [{"kod": a["kod"], "ad": a["ad"]} for a in (_IK.get("asamalar") or [])]
    return {
        "surum": hesap._VERI.get("surum"),
        "islemler": [{
            "kod": "icra_kapak",
            "ad": "İcra kapak hesabı (İcra Dairesi ve Haricen Anlaşma)",
            "girdiler": [
                {"ad": "asil_alacak", "tur": "tutar", "etiket": "Asıl alacak (TL)", "zorunlu": True},
                {"ad": "takip_tarihi", "tur": "tarih", "etiket": "Takip tarihi", "zorunlu": True},
                {"ad": "hesap_tarihi", "tur": "tarih", "etiket": "Kapak hesap tarihi", "zorunlu": True},
                {"ad": "takip_turu", "tur": "secim", "etiket": "Takip türü", "zorunlu": False,
                 "secenekler": [{"kod": "ilamsiz", "ad": "İlamsız icra takibi (peşin harç mahsuplu)"},
                                {"kod": "ilamli", "ad": "İlamlı icra takibi"}]},
                {"ad": "faiz_turu", "tur": "secim", "etiket": "Faiz türü", "zorunlu": False,
                 "secenekler": [{"kod": "kanuni", "ad": "Kanuni faiz"},
                                {"kod": "ticari", "ad": "Ticari temerrüt (avans) faizi"},
                                {"kod": "sabit", "ad": "Sabit oran"},
                                {"kod": "yok", "ad": "Faizsiz"}]},
                {"ad": "faiz_orani", "tur": "oran", "etiket": "Yıllık sabit faiz oranı (%)", "zorunlu": False,
                 "yalniz": {"faiz_turu": "sabit"}},
                {"ad": "takip_oncesi_faiz", "tur": "tutar", "etiket": "Takip öncesi işlemiş faiz (TL)", "zorunlu": False},
                {"ad": "masraflar", "tur": "tutar", "etiket": "Takip masrafları toplamı (TL)", "zorunlu": False},
                {"ad": "asama", "tur": "secim", "etiket": "Tahsil aşaması", "zorunlu": False, "secenekler": asamalar},
                {"ad": "odeme_suresinde", "tur": "onay", "etiket": "Ödeme süresi içinde ödeme (AAÜT m. 11/4)", "zorunlu": False},
            ],
        }],
        "kaynaklar": [kaynak(k) for k in ("AAUT2026", hesap._VERI["harc"]["kaynak"], "K492", "K2548", "K6098")],
    }


def durum() -> Dict[str, Any]:
    return {"asama": len(_IK.get("asamalar") or []),
            "cezaevi_orani_yuzde": (_IK.get("cezaevi_harci") or {}).get("oran_yuzde"),
            "pesin_oran_binde": (_IK.get("pesin_harc") or {}).get("oran_binde")}
