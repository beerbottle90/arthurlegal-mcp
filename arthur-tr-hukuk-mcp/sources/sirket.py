"""Şirket kimliği: ``tr_sirket_ara`` (T089, A116, A117).

Two answers in one call, each labelled with what it is:

* **kimlik**: the GLEIF LEI record (``api.gleif.org``, open CC0 data). ``registeredAs`` is the MERSİS number when
  ``registeredAt`` is ``RA000560``: GLEIF's registration authority list names that code "Central Registry Number System
  (MERSIS)" (checked 07.12.2026, ``/api/v1/registration-authorities/RA000560``). A LEI record is not a state registry
  record; it says so in three languages.
* **resmi_sorgu**: the official pages a lawyer opens with their own login (TTSG, MERSİS) or CAPTCHA (İTO), and the
  open one (İZTO), with what to type there. The trade registry notices themselves are read by the local bridge
  in arthur-uyap (``tr_ticaret_sicili_*``) from the page the lawyer opened; this module never logs in.

The Ankara Chamber of Commerce (ATO) member search was removed on 16.12.2026: it answered GitHub's
machines abroad with a different page and kept closing the deploy gate. Do not re-add it.

The Turkish Trade Registry Gazette (TTSG) is not the Official Gazette: ``tr_resmi_gazete_*`` never returns a
registry notice, and the texts below say so.

Every request goes through ``net.Http`` and ``sinir.py`` (one request every 2 s per host, daily cap, Retry-After,
three errors in a row stop). Not a source module: it is not listed in ``sources.MODULES``.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from sources.kurum_ortak import HttpError, UYARI, erisilemez, gecersiz, istemci, kunye, sayi, yapi_degisti
from textx import tr_fold, tr_upper

GLEIF_BASE = "https://api.gleif.org"
GLEIF_YOL = "/api/v1/lei-records"
GLEIF_ARAMA = "https://search.gleif.org/"
MERSIS_RA = "RA000560"

_gleif_http = istemci(GLEIF_BASE, domains=["api.gleif.org"], accept="application/vnd.api+json")

DILLER = ("tr", "az", "en")

METIN: Dict[str, Dict[str, str]] = {
    "ttsg": {
        "tr": "Türkiye Ticaret Sicili Gazetesi (TTSG) Resmî Gazete değildir; Resmî Gazete araçları "
              "(tr_resmi_gazete_*) sicil ilanı getirmez.",
        "az": "Türkiyə Ticarət Sicili Qəzeti (TTSG) Rəsmi Qəzet deyil; Rəsmi Qəzet alətləri (tr_resmi_gazete_*) "
              "reyestr elanlarını gətirmir.",
        "en": "The Turkish Trade Registry Gazette (TTSG) is not the Official Gazette; the Official Gazette tools "
              "(tr_resmi_gazete_*) do not return registry notices."},
    "kimlik": {
        "tr": "GLEIF LEI kaydıdır, devlet sicil kaydı değildir. MERSİS numarası LEI kaydında sicil numarası olarak "
              "yazılan değerdir; güncel sicil durumu MERSİS ve TTSG'den teyit edilir.",
        "az": "Bu, GLEIF LEI qeydidir, dövlət reyestri qeydi deyil. MERSİS nömrəsi LEI qeydində reyestr nömrəsi kimi "
              "yazılan dəyərdir; cari reyestr vəziyyəti MERSİS və TTSG üzərindən təsdiqlənir.",
        "en": "This is a GLEIF LEI record, not a state registry record. The MERSİS number is the value the LEI record "
              "gives as its registry number; check the current registry status in MERSİS and the TTSG."},
    "gleif_yok": {
        "tr": "GLEIF'te bu sorguya uyan Türkiye kaydı yok. LEI almamış şirket çoktur; bu, şirketin olmadığını "
              "göstermez.",
        "az": "GLEIF-də bu sorğuya uyğun Türkiyə qeydi yoxdur. LEI almayan şirkət çoxdur; bu, şirkətin olmadığını "
              "göstərmir.",
        "en": "GLEIF has no Turkish record matching this query. Many companies have no LEI; this does not show that "
              "the company does not exist."},
    "ilan_yok": {
        "tr": "Bu araç sicil ilanı, ortak ya da yetkili getirmez. İlan için TTSG'yi kendi e-Devlet girişinizle açın; "
              "açtığınız sayfayı ya da kaydettiğiniz ilan PDF'ini Arthur yerel köprüyle okur.",
        "az": "Bu alət reyestr elanı, ortaq və ya səlahiyyətli şəxs gətirmir. Elan üçün TTSG-ni öz e-Devlet "
              "girişinizlə açın; açdığınız səhifəni və ya saxladığınız elan PDF-ini Arthur yerli körpü ilə oxuyur.",
        "en": "This tool returns no registry notice, partner or officer. For a notice, open the TTSG with your own "
              "e-Devlet login; Arthur's local bridge reads the page you opened or the notice PDF you saved."},
}


def _uc(anahtar: str, *degerler: Any) -> Dict[str, str]:
    return {d: METIN[anahtar][d].format(*degerler) for d in DILLER}


# The official pages, what to type there and whether the local bridge reads the result (K2 hosts only).
RESMI_SORGU: List[Dict[str, Any]] = [
    {"ad": {"tr": "TTSG İlan Görüntüleme", "az": "TTSG elanlara baxış", "en": "TTSG notice search"},
     "url": "https://www.ticaretsicil.gov.tr/view/hizlierisim/ilangoruntuleme.php",
     "giris": "e-Devlet",
     "ne_yazilir": {
         "tr": "e-Devlet ile girin; unvanı ve biliyorsanız ticaret sicil müdürlüğünü ve sicil numarasını yazın. "
               "Arama ücretsizdir; onaylı suret ücretlidir.",
         "az": "e-Devlet ilə daxil olun; şirkətin adını, bilirsinizsə ticarət reyestri idarəsini və reyestr "
               "nömrəsini yazın. Axtarış pulsuzdur; təsdiqli surət ödənişlidir.",
         "en": "Log in with e-Devlet; type the trade name and, if known, the trade registry office and registry "
               "number. Searching is free; certified copies are paid."},
     "yerel_kopru": True},
    {"ad": {"tr": "TTSG Unvan Sorgulama", "az": "TTSG ad sorğusu", "en": "TTSG trade name search"},
     "url": "https://www.ticaretsicil.gov.tr/view/hizlierisim/unvansorgulama.php",
     "giris": "e-Devlet",
     "ne_yazilir": {
         "tr": "Unvanı yazın; unvanın hangi sicil müdürlüğünde hangi numarayla kayıtlı olduğunu gösterir.",
         "az": "Şirkətin adını yazın; adın hansı reyestr idarəsində hansı nömrə ilə qeydiyyatda olduğunu göstərir.",
         "en": "Type the trade name; it shows which registry office holds it and under which number."},
     "yerel_kopru": True},
    {"ad": {"tr": "MERSİS Firma Sorgu", "az": "MERSİS şirkət sorğusu", "en": "MERSİS company search"},
     "url": "https://mersis.ticaret.gov.tr/",
     "giris": "MERSİS",
     "ne_yazilir": {
         "tr": "Kendi hesabınızla girin; Sorgular, Firma Sorgu ekranında MERSİS numarasını ya da unvanı yazın.",
         "az": "Öz hesabınızla daxil olun; Sorgular, Firma Sorgu ekranında MERSİS nömrəsini və ya adı yazın.",
         "en": "Log in with your own account; on Sorgular, Firma Sorgu type the MERSİS number or the trade name."},
     "yerel_kopru": True},
    {"ad": {"tr": "MERSİS Belge Doğrulama", "az": "MERSİS sənəd yoxlaması", "en": "MERSİS document check"},
     "url": "https://mersis.ticaret.gov.tr/Portal/Dogrulama/BelgeDogrula",
     "giris": "CAPTCHA",
     "ne_yazilir": {
         "tr": "Belgedeki doğrulama kodunu yazın; ekrandaki işlemi (CAPTCHA) kendiniz çözersiniz.",
         "az": "Sənəddəki yoxlama kodunu yazın; ekrandakı əməliyyatı (CAPTCHA) özünüz həll edirsiniz.",
         "en": "Type the verification code on the document; you solve the on screen check (CAPTCHA) yourself."},
     "yerel_kopru": True},
    {"ad": {"tr": "İTO Bilgi Bankası, Firma Bilgileri", "az": "İTO məlumat bankı, şirkət məlumatları",
            "en": "İTO data bank, company details"},
     "url": "https://bilgibankasi.ito.org.tr/tr/bilgi-bankasi/firma-bilgileri",
     "giris": "reCAPTCHA",
     "ne_yazilir": {
         "tr": "Unvan, eski unvan, ticaret sicil no, oda sicil no ya da MERSİS no ile arayın; reCAPTCHA'yı kendiniz "
               "çözersiniz. Oda kaydıdır, devlet sicil kaydı değildir.",
         "az": "Ad, köhnə ad, ticarət reyestri nömrəsi, palata nömrəsi və ya MERSİS nömrəsi ilə axtarın; "
               "reCAPTCHA-nı özünüz həll edirsiniz. Palata qeydidir, dövlət reyestri qeydi deyil.",
         "en": "Search by trade name, former name, trade registry number, chamber number or MERSİS number; you solve "
               "the reCAPTCHA yourself. A chamber record, not a state registry record."},
     "yerel_kopru": True},
    {"ad": {"tr": "İZTO Oda Sicil Üye Firma Sorgulama", "az": "İZTO üzv şirkət sorğusu",
            "en": "İZTO member company search"},
     "url": "https://eportal.izto.org.tr/web/Uye_Firmalar_Yeni.aspx",
     "giris": "",
     "ne_yazilir": {
         "tr": "Girişsiz; unvan, oda sicil no ya da ticaret sicil no ile arayın. Oda kaydıdır, devlet sicil kaydı "
               "değildir.",
         "az": "Girişsiz; ad, palata nömrəsi və ya ticarət reyestri nömrəsi ilə axtarın. Palata qeydidir, dövlət "
               "reyestri qeydi deyil.",
         "en": "No login; search by trade name, chamber number or trade registry number. A chamber record, not a "
               "state registry record."},
     "yerel_kopru": False},

]

YEREL_KOPRU = {
    "araclar": ["tr_ticaret_sicili_sayfa_oku", "tr_ticaret_sicili_pdf_oku"],
    "tr": "Avukat sayfayı kendi tarayıcısında (Arthur'un UYAP için açtığı giriş tarayıcısında) açar; köprü yalnız o "
          "sayfayı ya da kaydedilen PDF'i okur, siteye istek göndermez, giriş ve CAPTCHA'ya dokunmaz.",
    "az": "Vəkil səhifəni öz brauzerində (Arthur-un UYAP üçün açdığı giriş brauzerində) açır; körpü yalnız həmin "
          "səhifəni və ya saxlanılan PDF-i oxuyur, sayta sorğu göndərmir, girişə və CAPTCHA-ya toxunmur.",
    "en": "The lawyer opens the page in their own browser (the login browser Arthur opens for UYAP); the bridge "
          "only reads that page or the saved PDF, sends no request to the site and never touches login or CAPTCHA.",
}

_LEI = re.compile(r"^[A-Z0-9]{18}[0-9]{2}$")
_RAKAM = re.compile(r"\D")
# --------------------------------------------------------------------------- #
# GLEIF                                                                        #
# --------------------------------------------------------------------------- #
def _adres(a: Dict[str, Any]) -> str:
    if not isinstance(a, dict):
        return ""
    satir = " ".join(x for x in (a.get("addressLines") or []) if x)
    ek = [x for x in (a.get("postalCode"), a.get("city")) if x and tr_fold(x) not in tr_fold(satir)]
    return " ".join([satir] + ek).strip()


def _gleif_kayit(x: Dict[str, Any]) -> Dict[str, Any]:
    a = x.get("attributes") or {}
    e = a.get("entity") or {}
    r = a.get("registration") or {}
    lei = x.get("id") or a.get("lei") or ""
    ra = (e.get("registeredAt") or {}).get("id") or ""
    no = e.get("registeredAs") or ""
    guncelleme = (r.get("lastUpdateDate") or "")[:10]
    kayit = {
        "lei": lei,
        "unvan": (e.get("legalName") or {}).get("name") or "",
        "diger_adlar": [n.get("name") for n in (e.get("otherNames") or []) if isinstance(n, dict) and n.get("name")],
        "mersis_no": no if ra == MERSIS_RA else "",
        "sicil_kayit_no": no,
        "sicil_otoritesi": ra,
        "elf_kodu": (e.get("legalForm") or {}).get("id") or "",
        "il": (e.get("legalAddress") or {}).get("city") or "",
        "kayitli_adres": _adres(e.get("legalAddress") or {}),
        "merkez_adres": _adres(e.get("headquartersAddress") or {}),
        "sirket_durumu": e.get("status") or "",
        "lei_durumu": r.get("status") or "",
        "dogrulama": r.get("corroborationLevel") or "",
        "son_guncelleme": guncelleme,
        "sonraki_yenileme": (r.get("nextRenewalDate") or "")[:10],
        "source_url": GLEIF_BASE + GLEIF_YOL + "/" + lei if lei else "",
        "citation": kunye("GLEIF LEI kaydı", lei, guncelleme and "son güncelleme " + guncelleme),
    }
    sona = e.get("expiration") or {}
    if sona.get("date") or sona.get("reason"):
        kayit["sona_erme"] = {"tarih": (sona.get("date") or "")[:10], "neden": sona.get("reason") or ""}
    halef = e.get("successorEntity") or {}
    if halef.get("lei") or halef.get("name"):
        kayit["halef"] = {"lei": halef.get("lei") or "", "unvan": halef.get("name") or ""}
    return kayit


def _gleif_sorgu(params: Dict[str, Any]) -> Tuple[Optional[List[Dict[str, Any]]], int, Optional[Dict[str, Any]]]:
    try:
        veri = _gleif_http.get_json(GLEIF_YOL, params=params)
    except HttpError as exc:
        return None, 0, erisilemez("GLEIF", exc, GLEIF_ARAMA)
    except ValueError:
        return None, 0, yapi_degisti("GLEIF", GLEIF_ARAMA)
    if not isinstance(veri, dict) or not isinstance(veri.get("data"), list):
        return None, 0, yapi_degisti("GLEIF", GLEIF_ARAMA)
    toplam = ((veri.get("meta") or {}).get("pagination") or {}).get("total") or len(veri["data"])
    return [_gleif_kayit(x) for x in veri["data"] if isinstance(x, dict)], int(toplam), None


def _gleif(unvan: str, mersis: str, lei: str, il: str, limit: int) -> Dict[str, Any]:
    if lei:
        try:
            veri = _gleif_http.get_json(GLEIF_YOL + "/" + lei)
        except HttpError as exc:
            if getattr(exc, "status", 0) == 404:
                kayitlar, toplam, hata = [], 0, None
            else:
                kayitlar, toplam, hata = None, 0, erisilemez("GLEIF", exc, GLEIF_ARAMA)
        except ValueError:
            kayitlar, toplam, hata = None, 0, yapi_degisti("GLEIF", GLEIF_ARAMA)
        else:
            x = veri.get("data") if isinstance(veri, dict) else None
            if isinstance(x, dict):
                kayitlar, toplam, hata = [_gleif_kayit(x)], 1, None
            else:
                kayitlar, toplam, hata = None, 0, yapi_degisti("GLEIF", GLEIF_ARAMA)
    else:
        temel = {"filter[entity.jurisdiction]": "TR", "page[size]": limit}
        if mersis:
            kayitlar, toplam, hata = _gleif_sorgu(dict(temel, **{"filter[entity.registeredAs]": mersis}))
        else:
            # GLEIF is not Turkish case aware: "aselsan elektronik" finds nothing, "ASELSAN ELEKTRONİK" does.
            kayitlar, toplam, hata = _gleif_sorgu(dict(temel, **{"filter[fulltext]": tr_upper(unvan)}))
            katli = tr_fold(unvan).upper()
            if kayitlar == [] and katli != tr_upper(unvan):
                kayitlar, toplam, hata = _gleif_sorgu(dict(temel, **{"filter[fulltext]": katli}))
    if hata is not None:
        return dict(hata, kaynak="GLEIF", etiket=_uc("kimlik"))
    if il:
        kayitlar.sort(key=lambda k: tr_fold(k.get("il") or "") != tr_fold(il))
    sonuc = {"kaynak": "GLEIF", "etiket": _uc("kimlik"), "toplam": toplam, "sonuclar": kayitlar,
             "arama_sayfasi": GLEIF_ARAMA, "lisans": "CC0"}
    if not kayitlar:
        sonuc["bulunamadi"] = _uc("gleif_yok")
    return sonuc


# --------------------------------------------------------------------------- #
# Tool                                                                         #
# --------------------------------------------------------------------------- #
SCHEMA = {
    "type": "object",
    "properties": {
        "unvan": {"type": "string", "description": "Şirket unvanı ya da bir kısmı (en az 3 harf). Müvekkil adı yazmayın."},
        "mersis_no": {"type": "string", "description": "16 haneli MERSİS numarası"},
        "lei": {"type": "string", "description": "20 karakterlik LEI"},
        "il": {"type": "string", "description": "Şirketin ili; aynı adlı kayıtlardan bu ildekiler öne alınır."},
        "limit": {"type": "integer", "minimum": 1, "maximum": 10, "description": "Kaynak başına en çok sonuç (varsayılan 5)"},
    },
}


def _yazilacak(unvan: str, mersis: str, kimlik: Dict[str, Any]) -> Dict[str, str]:
    """What to type on the official pages: the GLEIF legal name and MERSİS number when there is exactly one hit."""
    kayitlar = kimlik.get("sonuclar") or []
    tek = kayitlar[0] if len(kayitlar) == 1 else None
    yaz = {"unvan": (tek or {}).get("unvan") or tr_upper(unvan),
           "mersis_no": (tek or {}).get("mersis_no") or mersis,
           "il": (tek or {}).get("il") or ""}
    return {k: v for k, v in yaz.items() if v}


def ara(args: Dict[str, Any]) -> Dict[str, Any]:
    unvan = " ".join(str(args.get("unvan") or args.get("query") or "").split())
    mersis = _RAKAM.sub("", str(args.get("mersis_no") or ""))
    lei = str(args.get("lei") or "").strip().upper()
    il = " ".join(str(args.get("il") or "").split())
    limit = sayi(args.get("limit"), 5, en_cok=10)
    if not (unvan or mersis or lei):
        return gecersiz("unvan, mersis_no ya da lei verin.")
    if unvan and len(unvan.replace(" ", "")) < 3:
        return gecersiz("unvan en az 3 harf olmalı.")
    if args.get("mersis_no") and len(mersis) != 16:
        return gecersiz("mersis_no 16 haneli olmalı.")
    if lei and not _LEI.match(lei):
        return gecersiz("lei 20 karakter olmalı (18 harf ya da rakam ve 2 denetim rakamı).")

    sonuc: Dict[str, Any] = {
        "sorgu": {k: v for k, v in (("unvan", unvan), ("mersis_no", mersis), ("lei", lei), ("il", il)) if v},
        "ttsg_notu": _uc("ttsg"),
        "ilan": _uc("ilan_yok"),
    }
    uyarilar: List[str] = []

    kimlik = _gleif(unvan, mersis, lei, il, limit)
    sonuc["kimlik"] = kimlik
    if kimlik.get("uyari"):
        uyarilar.append(kimlik["uyari"])

    sonuc["resmi_sorgu"] = RESMI_SORGU
    sonuc["sayfaya_yazilacak"] = _yazilacak(unvan, mersis, kimlik)
    sonuc["yerel_kopru"] = YEREL_KOPRU
    if uyarilar:
        sonuc["uyari"] = " ".join(uyarilar)
    if kimlik.get("unavailable"):
        sonuc.update({"unavailable": True, "error_code": kimlik.get("error_code", "UPSTREAM_UNAVAILABLE"),
                      "retry": True})
    return sonuc


__all__ = ["ara", "SCHEMA", "METIN", "RESMI_SORGU", "YEREL_KOPRU", "MERSIS_RA", "UYARI"]
