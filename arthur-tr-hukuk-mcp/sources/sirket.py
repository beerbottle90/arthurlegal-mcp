"""Şirket kimliği ve oda kaydı: ``tr_sirket_ara`` (T089, A116, A117).

Three answers in one call, each labelled with what it is:

* **kimlik**: the GLEIF LEI record (``api.gleif.org``, open CC0 data). ``registeredAs`` is the MERSİS number when
  ``registeredAt`` is ``RA000560``: GLEIF's registration authority list names that code "Central Registry Number System
  (MERSIS)" (checked 07.12.2026, ``/api/v1/registration-authorities/RA000560``). A LEI record is not a state registry
  record; it says so in three languages.
* **oda**: the Ankara Chamber of Commerce member search (``www.atonet.org.tr/uye-sorgulama/?q=``, robots allows all,
  no CAPTCHA, no login). One request, first page only, only for the company asked; nothing is stored or indexed.
  A chamber membership record is not a state registry record; it says so. A hit whose title carries no company form
  (ŞİRKETİ, LTD, KOOPERATİF ...) may be a sole trader, a natural person: it is shown only when the query names it
  exactly (full title, registry number or tax number), otherwise only counted.
* **resmi_sorgu**: the official pages a lawyer opens with their own login (TTSG, MERSİS) or CAPTCHA (İTO), and the
  open ones (İZTO, ATO), with what to type there. The trade registry notices themselves are read by the local bridge
  in arthur-uyap (``tr_ticaret_sicili_*``) from the page the lawyer opened; this module never logs in.

The Turkish Trade Registry Gazette (TTSG) is not the Official Gazette: ``tr_resmi_gazete_*`` never returns a
registry notice, and the texts below say so.

Every request goes through ``net.Http`` and ``sinir.py`` (one request every 2 s per host, daily cap, Retry-After,
three errors in a row stop). Not a source module: it is not listed in ``sources.MODULES``.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sources.kurum_ortak import HttpError, UYARI, erisilemez, gecersiz, istemci, kunye, sayi, yapi_degisti
from textx import tr_fold, tr_upper

GLEIF_BASE = "https://api.gleif.org"
GLEIF_YOL = "/api/v1/lei-records"
GLEIF_ARAMA = "https://search.gleif.org/"
MERSIS_RA = "RA000560"
ATO_BASE = "https://www.atonet.org.tr"
ATO_YOL = "/uye-sorgulama/"
ATO_SAYFA = ATO_BASE + ATO_YOL

_gleif_http = istemci(GLEIF_BASE, domains=["api.gleif.org"], accept="application/vnd.api+json")
_ato_http = istemci(ATO_BASE, domains=["www.atonet.org.tr"])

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
    "oda": {
        "tr": "Devlet sicil kaydı değildir, oda üye kaydıdır (Ankara Ticaret Odası üye sorgusu).",
        "az": "Dövlət reyestri qeydi deyil, palata üzvlük qeydidir (Ankara Ticarət Palatasının üzv sorğusu).",
        "en": "Not a state registry record; this is a chamber membership record (Ankara Chamber of Commerce "
              "member search)."},
    "gleif_yok": {
        "tr": "GLEIF'te bu sorguya uyan Türkiye kaydı yok. LEI almamış şirket çoktur; bu, şirketin olmadığını "
              "göstermez.",
        "az": "GLEIF-də bu sorğuya uyğun Türkiyə qeydi yoxdur. LEI almayan şirkət çoxdur; bu, şirkətin olmadığını "
              "göstərmir.",
        "en": "GLEIF has no Turkish record matching this query. Many companies have no LEI; this does not show that "
              "the company does not exist."},
    "ato_yok": {
        "tr": "ATO üye sorgusunda eşleşen kayıt yok. ATO yalnız Ankara'daki üyeleri gösterir; bu, şirketin "
              "olmadığını göstermez.",
        "az": "ATO üzv sorğusunda uyğun qeyd yoxdur. ATO yalnız Ankaradakı üzvləri göstərir; bu, şirkətin "
              "olmadığını göstərmir.",
        "en": "The ATO member search has no matching record. ATO only lists members in Ankara; this does not show "
              "that the company does not exist."},
    "ato_il": {
        "tr": "ATO yalnız Ankara'daki üyeleri gösterir; {0} için oda kaydı canlı sorgulanmadı. İstanbul için İTO, "
              "İzmir için İZTO bağlantısı resmî sorgu listesinde.",
        "az": "ATO yalnız Ankaradakı üzvləri göstərir; {0} üçün palata qeydi canlı sorğulanmadı. İstanbul üçün İTO, "
              "İzmir üçün İZTO keçidi rəsmi sorğu siyahısındadır.",
        "en": "ATO only lists members in Ankara; no live chamber query was made for {0}. The İTO (Istanbul) and "
              "İZTO (Izmir) links are in the official search list."},
    "ato_gleif_disi": {
        "tr": "GLEIF kaydındaki adres Ankara dışında ({0}); ATO sorgulanmadı.",
        "az": "GLEIF qeydindəki ünvan Ankaradan kənardadır ({0}); ATO sorğulanmadı.",
        "en": "The address in the GLEIF record is outside Ankara ({0}); ATO was not queried."},
    "gizlenen": {
        "tr": "Gerçek kişi tacir olabilecek {0} kayıt adıyla gösterilmedi (kişisel veri); tam unvan, sicil ya da "
              "vergi numarasıyla sorun.",
        "az": "Fiziki şəxs tacir ola biləcək {0} qeyd adı ilə göstərilmədi (şəxsi məlumat); tam ad, reyestr və ya "
              "vergi nömrəsi ilə soruşun.",
        "en": "{0} records that may be sole traders were not shown by name (personal data); ask with the full trade "
              "name, registry number or tax number."},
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
    {"ad": {"tr": "ATO Üye Sorgulama", "az": "ATO üzv sorğusu", "en": "ATO member search"},
     "url": ATO_SAYFA,
     "giris": "",
     "ne_yazilir": {
         "tr": "Girişsiz; unvanın en az 3 harfi, ticaret sicil numarası ya da 10 haneli vergi numarası.",
         "az": "Girişsiz; adın ən azı 3 hərfi, ticarət reyestri nömrəsi və ya 10 rəqəmli vergi nömrəsi.",
         "en": "No login; at least 3 letters of the trade name, the trade registry number or the 10 digit tax "
               "number."},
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
# Company forms in a folded (lower case ASCII) title. A title with none of them may be a sole trader.
_TUZEL = re.compile(r"(^|[^a-z])(sirketi?|ltd|limited|sti|a\s?\.\s?s|kooperatif\w*|birligi|vakfi|dernegi|"
                    r"kollektif|komandit\w*|holding|bankasi|odasi|universitesi|belediyesi)([^a-z]|$)")

_ATO_TOPLAM = re.compile(r'member-query-summary">\s*<strong>(\d+)</strong>')
_ATO_HIT = re.compile(r'<a class="member-query-hit" href="([^"]*)">(.*?)</a>', re.S)
_ATO_BASLIK = re.compile(r'member-query-hit-title">(.*?)</span>', re.S)
_ATO_SPAN = re.compile(r"<span>(.*?)</span>", re.S)
_ATO_ADRES = re.compile(r'member-query-hit-address">(.*?)</span>', re.S)
_ATO_SICIL = re.compile(r"Sicil No\s*<strong>(\d+)</strong>")
_ETIKET = re.compile(r"<[^>]+>")


def _duz(parca: str) -> str:
    return " ".join(html.unescape(_ETIKET.sub(" ", parca or "")).split())


def _tuzel_mi(unvan: str) -> bool:
    return bool(_TUZEL.search(tr_fold(unvan)))


def _ankara_mi(il: str) -> bool:
    return tr_fold(il or "").strip() == "ankara"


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
# ATO                                                                          #
# --------------------------------------------------------------------------- #
def ato_ayikla(metin: str) -> Optional[Tuple[int, List[Dict[str, Any]]]]:
    """``(total, hits)`` of an ATO member search page, or None when the page is not the expected one."""
    if "member-query" not in metin:
        return None
    m = _ATO_TOPLAM.search(metin)
    if not m:
        return (0, []) if "kaydı bulunamadı" in metin else None
    isabetler: List[Dict[str, Any]] = []
    for href, govde in _ATO_HIT.findall(metin):
        baslik = _ATO_BASLIK.search(govde)
        sicil = _ATO_SICIL.search(govde)
        adres = _ATO_ADRES.search(govde)
        komite = [_duz(s) for s in _ATO_SPAN.findall(govde) if "Sicil No" not in s]
        url = html.unescape(href)
        if not url.startswith(ATO_BASE + "/"):
            url = ATO_SAYFA + "?q=" + (sicil.group(1) if sicil else "")
        isabetler.append({"unvan": _duz(baslik.group(1)) if baslik else "",
                          "sicil_no": sicil.group(1) if sicil else "",
                          "meslek_komitesi": komite[0] if komite else "",
                          "adres": _duz(adres.group(1)) if adres else "",
                          "source_url": url})
    return int(m.group(1)), isabetler


def _ato(q: str, tam: bool, limit: int, gleif_adlari: Sequence[str] = ()) -> Dict[str, Any]:
    adres = ATO_SAYFA + "?q=" + urllib.parse.quote(q)
    try:
        metin = _ato_http.get_text(ATO_YOL, params={"q": q})
    except HttpError as exc:
        return dict(erisilemez("ATO", exc, ATO_SAYFA), kaynak="ATO", etiket=_uc("oda"))
    ayik = ato_ayikla(metin)
    if ayik is None:
        return dict(yapi_degisti("ATO", ATO_SAYFA), kaynak="ATO", etiket=_uc("oda"))
    toplam, isabetler = ayik
    rakam = q.isdigit()
    gosterilen: List[Dict[str, Any]] = []
    gizlenen = 0
    for h in isabetler:
        tam_eslesme = rakam or tr_fold(h["unvan"]) == tr_fold(q)
        if not _tuzel_mi(h["unvan"]) and not (tam or tam_eslesme):
            gizlenen += 1
            continue
        h["citation"] = kunye("Ankara Ticaret Odası üye kaydı", h["sicil_no"] and "sicil no " + h["sicil_no"])
        gosterilen.append(h)
    # The record the lawyer named comes first, then the one whose title is GLEIF's exact legal name (07.12.2026: for
    # "ASELSAN" ATO lists a subsidiary before the company itself), so the limit never cuts them off.
    adlar = {tr_fold(a) for a in gleif_adlari if a}

    def sira(h: Dict[str, Any]) -> int:
        if h["sicil_no"] == q or tr_fold(h["unvan"]) == tr_fold(q):
            return 0
        return 1 if tr_fold(h["unvan"]) in adlar else 2
    gosterilen.sort(key=sira)
    sonuc = {"kaynak": "ATO", "etiket": _uc("oda"), "sorgu_metni": q, "toplam": toplam,
             "ilk_sayfada": len(isabetler), "sonuclar": gosterilen[:limit], "source_url": adres}
    if gizlenen:
        sonuc["gizlenen_kayit"] = gizlenen
        sonuc["gizlilik"] = _uc("gizlenen", gizlenen)
    if not isabetler:
        sonuc["bulunamadi"] = _uc("ato_yok")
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
        "vergi_no": {"type": "string", "description": "10 haneli vergi numarası (yalnız ATO üye sorgusunda kullanılır)"},
        "sicil_no": {"type": "string", "description": "Ankara ticaret sicil numarası (yalnız ATO üye sorgusunda)"},
        "il": {"type": "string", "description": "Şirketin ili. Ankara değilse ATO sorgulanmaz, oda bağlantıları verilir."},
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
    vergi = _RAKAM.sub("", str(args.get("vergi_no") or ""))
    sicil = _RAKAM.sub("", str(args.get("sicil_no") or ""))
    lei = str(args.get("lei") or "").strip().upper()
    il = " ".join(str(args.get("il") or "").split())
    limit = sayi(args.get("limit"), 5, en_cok=10)
    if not (unvan or mersis or vergi or sicil or lei):
        return gecersiz("unvan, mersis_no, lei, vergi_no ya da sicil_no verin.")
    if unvan and len(unvan.replace(" ", "")) < 3:
        return gecersiz("unvan en az 3 harf olmalı.")
    if args.get("mersis_no") and len(mersis) != 16:
        return gecersiz("mersis_no 16 haneli olmalı.")
    if args.get("vergi_no") and len(vergi) != 10:
        return gecersiz("vergi_no 10 haneli olmalı.")
    if lei and not _LEI.match(lei):
        return gecersiz("lei 20 karakter olmalı (18 harf ya da rakam ve 2 denetim rakamı).")

    sonuc: Dict[str, Any] = {
        "sorgu": {k: v for k, v in (("unvan", unvan), ("mersis_no", mersis), ("lei", lei), ("vergi_no", vergi),
                                    ("sicil_no", sicil), ("il", il)) if v},
        "ttsg_notu": _uc("ttsg"),
        "ilan": _uc("ilan_yok"),
    }
    uyarilar: List[str] = []

    kimlik: Dict[str, Any] = {}
    if unvan or mersis or lei:
        kimlik = _gleif(unvan, mersis, lei, il, limit)
        sonuc["kimlik"] = kimlik
        if kimlik.get("uyari"):
            uyarilar.append(kimlik["uyari"])

    # ATO: only Ankara, only the company asked. The query is the registry or tax number when given, else the name;
    # with only a MERSİS number or LEI, the single GLEIF hit's exact legal name.
    gleif_kayitlari = kimlik.get("sonuclar") or []
    q, tam = "", False
    if sicil:
        q, tam = sicil, True
    elif vergi:
        q, tam = vergi, True
    elif unvan:
        q = tr_upper(unvan)
    elif len(gleif_kayitlari) == 1:
        q, tam = gleif_kayitlari[0]["unvan"], True
    # A GLEIF hit outside Ankara stops the ATO query only when it is certainly the company asked (LEI, MERSİS or the
    # exact legal name); a partial name hit elsewhere must not hide an Ankara company that has no LEI.
    kesin = [k for k in gleif_kayitlari if lei or mersis or tr_fold(k.get("unvan") or "") == tr_fold(unvan)]
    if q:
        if il and not _ankara_mi(il):
            sonuc["oda"] = {"kaynak": "ATO", "sorgulanmadi": _uc("ato_il", il)}
        elif not il and not (sicil or vergi) and kesin and not any(_ankara_mi(k.get("il") or "") for k in kesin):
            sonuc["oda"] = {"kaynak": "ATO", "sorgulanmadi": _uc("ato_gleif_disi", kesin[0].get("il") or "")}
        else:
            sonuc["oda"] = _ato(q, tam, limit, [k.get("unvan") or "" for k in gleif_kayitlari])
            if sonuc["oda"].get("uyari"):
                uyarilar.append(sonuc["oda"]["uyari"])

    sonuc["resmi_sorgu"] = RESMI_SORGU
    sonuc["sayfaya_yazilacak"] = _yazilacak(unvan, mersis, kimlik)
    sonuc["yerel_kopru"] = YEREL_KOPRU
    if uyarilar:
        sonuc["uyari"] = " ".join(uyarilar)
    parcalar = [p for p in (sonuc.get("kimlik"), sonuc.get("oda")) if p and "sorgulanmadi" not in p]
    if parcalar and all(p.get("unavailable") for p in parcalar):
        sonuc.update({"unavailable": True, "error_code": parcalar[0].get("error_code", "UPSTREAM_UNAVAILABLE"),
                      "retry": True})
    return sonuc


__all__ = ["ara", "ato_ayikla", "SCHEMA", "METIN", "RESMI_SORGU", "YEREL_KOPRU", "MERSIS_RA", "UYARI"]
