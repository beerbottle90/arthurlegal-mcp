"""Kirgiz Cumhuriyeti Adalet Bakanligi Merkezi Hukuki Bilgi Bankasi (cbd.minjust.gov.kg) canli istemcisi.

Resmi birincil mevzuat kaynagi: 212.625 toplam belge, 181.789 yururlukte normatif hukuki islem (02.01.2027 canli
olcumu; robots.txt tam acik). Rusca (ru) ve Kirgizca (kg) derlenmis metinler ve tarihsel baskilar.

Her ag istegi ``canli_kaynak`` uzerinden ``arthur-tr-hukuk-mcp/sinir.py`` sinir katmanindan gecer.
"""

from __future__ import annotations

import re
import urllib.parse
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import canli_kaynak as ck
import pdf_oku

BASE = "https://cbd.minjust.gov.kg"
API = BASE + "/api/v1"
IZINLI = ("cbd.minjust.gov.kg",)
BASLIKLAR = {"Origin": BASE, "Referer": BASE + "/"}

# 02.01.2027 canli GetMajorDocuments ve GetDocuments teyidiyle temel kanun kisayollari.
BILINEN_KODLAR: Dict[str, str] = {
    "constitution": "1-2",
    "anayasa": "1-2",
    "konstitutsiya": "1-2",
    "civil_code_1": "3-1",
    "civil_code_2": "3-2",
    "labor_code": "3-45",
    "labour_code": "3-45",
    "is_kanunu": "3-45",
    "tax_code": "3-39",
    "vergi_kanunu": "3-39",
    "criminal_code": "3-38",
    "ceza_kanunu": "3-38",
    "criminal_procedure_code": "3-37",
    "offenses_code": "3-36",
    "civil_procedure_code": "3-29",
    "admin_procedure_code": "3-28",
    "competition_law": "4-5762",
}

# 20.07.2009 tarihli ve 241 sayili Normatif Hukuki Islemler Kanunu norm kademeleri (sirali).
NORM_KADEME_SIRASI: Dict[str, int] = {
    "Anayasa": 1,
    "uluslararası andlaşma": 2,
    "anayasal kanun": 3,
    "kod": 4,
    "kanun": 5,
    "cumhurbaşkanı kararnamesi": 6,
    "parlamento kararı": 7,
    "bakanlar kurulu kararı": 8,
    "ulusal banka işlemi": 9,
    "bakanlık ve kurum işlemi": 10,
    "yerel idare işlemi": 11,
    "yargı içtihat birliği kararı": 12,
    "belirsiz": 99,
}

KADEME_DAYANAK = "Закон КР от 20.07.2009 № 241 «О нормативных правовых актах Кыргызской Республики»"

MULGA_NOTU = ck.not_({
    "tr": "Bu normatif hukuki işlem kaynakta yürürlükten kalkmış (Утратил силу) görünmektedir; yürürlükteki hukuk "
          "olarak alıntılamayınız.",
    "az": "Bu normativ hüquqi akt mənbədə qüvvədən düşmüş (Утратил силу) görünür; qüvvədə olan hüquq kimi "
          "istinad etməyin.",
    "en": "This act is marked as no longer in force (Утратил силу) in the official database; do not cite it as "
          "current law.",
}, "MULGA")

ATIF_NOTU = ck.not_({
    "tr": "Kaynak: Kırgız Cumhuriyeti Adalet Bakanlığı Merkezi Hukuki Bilgi Bankası (cbd.minjust.gov.kg, resmî). "
          "Türkiye hukukunda bağlayıcı değildir; karşılaştırmalı hukuk veya Kırgızistan hukuku kapsamında kullanılır.",
    "az": "Mənbə: Qırğız Respublikası Ədliyyə Nazirliyinin Mərkəzi Hüquqi Məlumat Bankı (cbd.minjust.gov.kg, rəsmi). "
          "Türkiyə hüququnda məcburi deyil; müqayisəli hüquq və ya Qırğızıstan hüququ çərçivəsində istifadə olunur.",
    "en": "Source: Centralized Bank of Legal Information of the Ministry of Justice of the Kyrgyz Republic "
          "(cbd.minjust.gov.kg, official). Not binding in Türkiye; for Kyrgyz or comparative law reference only.",
}, "ATIF")

_KOD_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z\-_]{0,39}$")
_TARIH_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_TARIH_NOKTA = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_MADDE_RE = re.compile(r"^[0-9]{1,4}(?:[\-\.][0-9A-Za-z]{1,6})?$")

# Rusca "Статья 83." / "Статья 83-1." ve Kirgizca "83-берене." / "83-1-берене." madde basliklari.
_BLOK_BAS = re.compile(r"(?i)(?=<(?:p|div|h[1-6]|li|tr|table)\b)")
_MADDE_RU = re.compile(r"^(?:Статья|СТАТЬЯ)\s+(\d+(?:[\-\.]\d+)?)\s*[\.\:\)\-]?\s*(.*)$")
_MADDE_KG = re.compile(r"^(\d+(?:[\-\.]\d+)?)[\-\u2013]?\s*(?:берене|Берене|БЕРЕНЕ)\s*[\.\:\)\-]?\s*(.*)$")
_DEGISIKLIK_BASLIK = re.compile(r"(?:о внесении изменени|өзгөртүүлөрдү киргизүү)", re.I)


def cbd_html_metne(html: str) -> str:
    """CBD Word-HTML ciktilarinda kapanissiz <p ...> bloklari yaygin oldugundan acilis etiketlerinde satir acar."""
    return ck.html_metne(_BLOK_BAS.sub("<br>", html or ""))


def sayfa_url(kod: str, lang: str = "ru", edition_id: Optional[int] = None) -> str:
    dil_yol = "ky-kg" if lang == "kg" else "ru-ru"
    url = "%s/act/view/%s/%s" % (BASE, dil_yol, urllib.parse.quote(kod, safe="-_"))
    if edition_id:
        url += "/%d" % int(edition_id)
    return url


def kademe_belirle(doc_code: str = "", ref_type: Any = None, name_ru: str = "", name_kg: str = "",
                   authority: Any = None) -> Tuple[str, Optional[Dict[str, str]]]:
    """241 sayili Kanun cercevesinde resmi alandan norm kademesi cikarir."""
    tur_ad = ""
    if isinstance(ref_type, dict):
        tur_ad = (ref_type.get("nameRus") or ref_type.get("nameKyr") or "").lower()
    elif isinstance(ref_type, str):
        tur_ad = ref_type.lower()
    kurum_ad = ""
    if isinstance(authority, dict):
        kurum_ad = (authority.get("nameRus") or authority.get("nameKyr") or "").lower()
    elif isinstance(authority, str):
        kurum_ad = authority.lower()
    baslik = (name_ru or name_kg or "").lower()
    prefix = (doc_code or "").split("-", 1)[0]

    if "конституция" in tur_ad or (prefix == "1" and "конституц" in baslik):
        return "Anayasa", None
    if "конституционный закон" in tur_ad or "конституционный закон" in baslik or "конституциялык мыйзам" in baslik:
        return "anayasal kanun", None
    if "международн" in tur_ad or "договор" in tur_ad or "соглашение" in tur_ad or "конвенция" in tur_ad:
        return "uluslararası andlaşma", None
    if "пленум" in baslik or "конституционн" in kurum_ad or "верховный суд" in kurum_ad:
        return "yargı içtihat birliği kararı", None
    if "кодекс" in tur_ad or prefix == "3" or baslik.startswith("кодекс ") or " кодекс " in baslik[:80]:
        return "kod", None
    if "закон" in tur_ad or baslik.startswith("закон ") or " мыйзамы" in baslik[:80]:
        return "kanun", None
    if "указ" in tur_ad or "президент" in kurum_ad or baslik.startswith("указ ") or "жарлыгы" in baslik[:80]:
        return "cumhurbaşkanı kararnamesi", None
    if "жогорку кенеш" in kurum_ad or "жогорку кенеш" in baslik[:100]:
        return "parlamento kararı", None
    if "кабинет министров" in kurum_ad or "правительств" in kurum_ad or "постановление правительства" in baslik[:90] or "постановление кабинета министров" in baslik[:100]:
        return "bakanlar kurulu kararı", None
    if "национальн" in kurum_ad and "банк" in kurum_ad:
        return "ulusal banka işlemi", None
    if any(w in tur_ad or w in baslik[:80] for w in ("положение", "инструкция", "приказ", "распоряжение", "регламент", "правила", "постановление")):
        if any(w in kurum_ad or w in baslik[:90] for w in ("айыл", "местн", "мэри", "кенеш", "городск")):
            return "yerel idare işlemi", None
        return "bakanlık ve kurum işlemi", None

    uyari = ck.not_({
        "tr": "Bu belgenin normlar hiyerarşisindeki kademesi resmî kayıttan kesin çıkarılamadı; metni kontrol edin.",
        "az": "Bu sənədin normalar iyerarxiyasındakı dərəcəsi rəsmi qeyddən dəqiq müəyyən edilmədi; mətni yoxlayın.",
        "en": "The norm hierarchy tier of this document could not be determined from the official metadata.",
    }, "KADEME_BELIRSIZ")
    return "belirsiz", uyari


def _durum_ozet(status_val: Any) -> Tuple[str, bool]:
    """(durum metni, yururlukte mi)."""
    if isinstance(status_val, dict):
        kod = str(status_val.get("code") or "")
        ad = status_val.get("nameRus") or status_val.get("nameKyr") or kod
        return str(ad), (kod == "10" or "действует" in str(ad).lower() or "күчүндө" in str(ad).lower())
    ad = str(status_val or "").strip()
    low = ad.lower()
    if "утратил" in low or "күчүн жоготту" in low:
        return ad, False
    if "действует" in low or "күчүндө" in low:
        return ad, True
    return ad, True


def _tarih_kisa(val: Any) -> str:
    s = str(val or "").strip()
    return s[:10] if len(s) >= 10 else s


def _sira_puani(row: Dict[str, Any], sorgu: str) -> Tuple[int, int, int, int, int]:
    """Soru odakli siralama: yururluk > asil kanun > tam baslik eslesmesi (RU/KG) > norm kademesi > yeni tarih."""
    q = " ".join((sorgu or "").lower().split())
    ad_ru = " ".join((row.get("title_ru") or "").lower().split())
    ad_kg = " ".join((row.get("title_kg") or "").lower().split())
    ad_birlesik = ad_ru + " " + ad_kg
    tam = 0 if (q and (q in ad_ru or q in ad_kg)) else 1
    degisiklik = 1 if _DEGISIKLIK_BASLIK.search(ad_birlesik) else 0
    kademe_no = NORM_KADEME_SIRASI.get(row.get("kademe", "belirsiz"), 99)
    yururluk = 0 if row.get("in_force", True) else 1
    tarih = row.get("date_adopted") or ""
    m_t = _TARIH_ISO.match(tarih)
    tarih_puani = -int(m_t.group(1) + m_t.group(2) + m_t.group(3)) if m_t else 0
    return (yururluk, degisiklik, tam, kademe_no, tarih_puani)


def _satir_bicimle(raw: Dict[str, Any], lang: str = "ru") -> Dict[str, Any]:
    kod = str(raw.get("documentCode") or "").strip()
    ad_ru = " ".join(str(raw.get("nameRu") or raw.get("nameRus") or "").split())
    ad_kg = " ".join(str(raw.get("nameKg") or raw.get("nameKyr") or "").split())
    durum_ad, yururluk = _durum_ozet(raw.get("status"))
    tarih = _tarih_kisa(raw.get("dateAdopted"))
    kademe, kademe_uyari = kademe_belirle(
        doc_code=kod,
        ref_type=raw.get("refTypeId"),
        name_ru=ad_ru,
        name_kg=ad_kg,
        authority=raw.get("authoritiesId"),
    )
    baslik = ad_kg if (lang == "kg" and ad_kg) else (ad_ru or ad_kg)
    out: Dict[str, Any] = {
        "document_id": "cbd:" + kod,
        "document_code": kod,
        "source": "cbd",
        "title": baslik,
        "title_ru": ad_ru,
        "title_kg": ad_kg,
        "date_adopted": tarih,
        "status": durum_ad,
        "in_force": yururluk,
        "kademe": kademe,
        "kademe_dayanak": KADEME_DAYANAK,
        "source_url": sayfa_url(kod, lang),
        "other_language_url": sayfa_url(kod, "ru" if lang == "kg" else "kg"),
        "citation": "%s (ЦБД МЮ КР, код %s)" % (baslik, kod),
    }
    if raw.get("lastEdition"):
        out["last_edition_id"] = raw.get("lastEdition")
    if kademe_uyari:
        out["kademe_uyari"] = kademe_uyari
    return out


def _post_arama(payload: Dict[str, Any], page_size: int = 20, page: int = 1) -> Dict[str, Any]:
    url = "%s/GetDocuments?pageNumber=%d&pageSize=%d" % (API, page, page_size)
    return ck.json_al("POST", url, izinli=IZINLI, govde=payload, basliklar=BASLIKLAR, zaman_asimi=30.0)


def ara(query: str, lang: str = "ru", search_in: str = "auto", status: str = "active",
        authority: str = "", limit: int = 10) -> Dict[str, Any]:
    """cbd.minjust.gov.kg uzerinde canli mevzuat aramasi (Rusca veya Kirgizca)."""
    q = " ".join((query or "").split())
    if not q and not authority:
        raise ck.KaynakHatasi("BAD_REQUEST", "query or authority is required for CBD search", BASE + "/")
    dil = "kg" if (lang or "").lower() == "kg" else "ru"
    limit = ck.tam_sayi(limit, 10, 1, 30)
    havuz = max(limit, 20)

    taban: Dict[str, Any] = {}
    if status != "all":
        taban["refStatusId"] = "10"
    if authority:
        taban["authoritiesId"] = authority.strip()

    baslik_alani = "nameKyr" if dil == "kg" else "nameRus"
    metin_alani = "searchByTextKg" if dil == "kg" else "searchByTextRu"

    ham_kayitlar: List[Dict[str, Any]] = []
    gorulen: set = set()
    toplam = 0
    kanallar: List[str] = []

    def ekle(veri: Dict[str, Any], kanal: str) -> None:
        nonlocal toplam
        kanallar.append(kanal)
        toplam = max(toplam, int(veri.get("filteredResultsCount") or 0))
        for r in veri.get("data") or []:
            kod = str(r.get("documentCode") or "").strip()
            if kod and kod not in gorulen:
                gorulen.add(kod)
                ham_kayitlar.append(_satir_bicimle(r, dil))

    if not q:
        ekle(_post_arama(taban, page_size=havuz), "authority")
    elif search_in == "title":
        ekle(_post_arama(dict(taban, **{baslik_alani: q}), page_size=havuz), "title")
    elif search_in == "fulltext":
        ekle(_post_arama(dict(taban, **{metin_alani: q}), page_size=havuz), "fulltext")
    else:
        # auto: once baslik aramasi (1 ile 2 sn); yeterli asil kanun bulunmazsa veya cok kelimeli hukuki soruysa tam metin
        ekle(_post_arama(dict(taban, **{baslik_alani: q}), page_size=havuz), "title")
        asil_sayisi = sum(1 for r in ham_kayitlar if not _DEGISIKLIK_BASLIK.search(r["title"]))
        if asil_sayisi < 3 or len(q.split()) >= 4:
            ekle(_post_arama(dict(taban, **{metin_alani: q}), page_size=havuz), "fulltext")

    # Siralama: yururlukteki asil kod/kanun one, degisiklik kanunlari geriye
    ham_kayitlar.sort(key=lambda r: _sira_puani(r, q))
    sonuclar = ham_kayitlar[:limit]
    return {
        "source": "cbd",
        "query": q,
        "lang": dil,
        "status_filter": status,
        "search_channels": kanallar,
        "total": toplam,
        "returned": len(sonuclar),
        "results": sonuclar,
        "source_url": BASE + "/",
        "notes": [ATIF_NOTU],
    }


def _baski_tarihi(ed: Dict[str, Any]) -> Optional[date]:
    s = str(ed.get("nameRus") or ed.get("nameKyr") or "").strip()
    m = _TARIH_NOKTA.match(s)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    m2 = _TARIH_ISO.match(s[:10])
    if m2:
        try:
            return date(int(m2.group(1)), int(m2.group(2)), int(m2.group(3)))
        except ValueError:
            return None
    return None


def _baski_sec(editions: List[Dict[str, Any]], as_of: str = "") -> Optional[Dict[str, Any]]:
    if not editions:
        return None
    if not as_of:
        return editions[-1]
    m = _TARIH_ISO.match(as_of.strip())
    if not m:
        raise ck.KaynakHatasi("BAD_REQUEST", "as_of must be YYYY-MM-DD", BASE + "/")
    hedef = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    uygun: List[Tuple[date, Dict[str, Any]]] = []
    for ed in editions:
        t = _baski_tarihi(ed)
        if t is not None and t <= hedef:
            uygun.append((t, ed))
    if not uygun:
        return None
    uygun.sort(key=lambda x: x[0])
    return uygun[-1][1]


def maddeleri_ayristir(duz_metin: str, lang: str = "ru") -> List[Dict[str, Any]]:
    """Kanun metnini madde basliklarina (Статья N / N-берене) gore boler."""
    satirlar = duz_metin.splitlines()
    desen = _MADDE_KG if lang == "kg" else _MADDE_RU
    yedek = _MADDE_RU if lang == "kg" else _MADDE_KG
    baslangiclar: List[Tuple[int, str, str]] = []
    for idx, satir in enumerate(satirlar):
        s = satir.strip()
        if not s or len(s) > 360:
            continue
        m = desen.match(s) or yedek.match(s)
        if m:
            no = m.group(1).strip()
            baslik = m.group(2).strip()
            baslangiclar.append((idx, no, baslik))
    maddeler: List[Dict[str, Any]] = []
    for i, (bas_i, no, baslik) in enumerate(baslangiclar):
        bit_i = baslangiclar[i + 1][0] if i + 1 < len(baslangiclar) else len(satirlar)
        govde = "\n".join(satirlar[bas_i:bit_i]).strip()
        maddeler.append({"article": no, "heading": baslik, "text": govde})
    return maddeler


def kodu_coz(document_id: str) -> str:
    ham = (document_id or "").strip()
    if ham.lower().startswith("cbd:"):
        ham = ham[4:].strip()
    if ham.lower() in BILINEN_KODLAR:
        return BILINEN_KODLAR[ham.lower()]
    if not _KOD_RE.match(ham):
        raise ck.KaynakHatasi(
            "BAD_REQUEST",
            "invalid CBD document_id. Use an id from turkic_search_legislation (e.g. 'cbd:3-45') or a "
            "known alias (%s)." % ", ".join(sorted(BILINEN_KODLAR)[:8]),
            BASE + "/",
        )
    return ham


def getir(document_id: str, article: str = "", contents: bool = False, as_of: str = "",
          lang: str = "ru", find: str = "", offset: int = 0, max_chars: int = 20000) -> Dict[str, Any]:
    """Tek bir Kirgizistan mevzuatinin tam metnini, tek maddesini veya icindekiler listesini canli getirir."""
    kod = kodu_coz(document_id)
    dil = "kg" if (lang or "").lower() == "kg" else "ru"
    madde_no = (article or "").strip()
    if madde_no and not _MADDE_RE.match(madde_no):
        raise ck.KaynakHatasi("BAD_REQUEST", "article must be a number like '1', '83' or '83-1'", sayfa_url(kod, dil))

    doc_url = "%s/GetDocument?DocumentCode=%s" % (API, urllib.parse.quote(kod, safe="-_"))
    doc = ck.json_al("GET", doc_url, izinli=IZINLI, basliklar=BASLIKLAR, zaman_asimi=30.0)
    if not isinstance(doc, dict) or not doc.get("documentCode"):
        sayfa = sayfa_url(kod, dil)
        return {"found": False, "document_id": "cbd:" + kod, "source_url": sayfa,
                **ck.uc_dil(ck.BULUNAMADI, sayfa, "NOT_FOUND")}

    editions = doc.get("editions") or []
    secili = _baski_sec(editions, as_of=as_of)
    if secili is None:
        sayfa = sayfa_url(kod, dil)
        return {"found": False, "document_id": "cbd:" + kod, "as_of": as_of, "source_url": sayfa,
                **ck.uc_dil(ck.BULUNAMADI, sayfa, "EDITION_NOT_FOUND")}

    ed_id = int(secili["id"])
    ed_url = "%s/GetEdition?editionId=%d&lang=%s" % (API, ed_id, dil)
    ed_veri = ck.json_al("GET", ed_url, izinli=IZINLI, basliklar=BASLIKLAR, zaman_asimi=30.0)
    # CBD API ozelligi: lang=kg istendiginde de HTML icerigi 'contentRu' anahtarinda gelebiliyor.
    html_icerik = ""
    if isinstance(ed_veri, dict):
        html_icerik = str(ed_veri.get("contentKg") or ed_veri.get("contentRu") or ed_veri.get("content") or "")
    duz = cbd_html_metne(html_icerik)

    ad_ru = " ".join(str(doc.get("nameRus") or doc.get("nameRu") or "").split())
    ad_kg = " ".join(str(doc.get("nameKyr") or doc.get("nameKg") or "").split())
    baslik = ad_kg if (dil == "kg" and ad_kg) else (ad_ru or ad_kg)
    durum_ad, yururluk = _durum_ozet(doc.get("status"))
    kademe, kademe_uyari = kademe_belirle(
        doc_code=kod,
        ref_type=doc.get("refTypeId"),
        name_ru=ad_ru,
        name_kg=ad_kg,
        authority=doc.get("authoritiesId"),
    )
    baski_tarihi = str(secili.get("nameRus") or secili.get("nameKyr") or "").strip()
    sayfa = sayfa_url(kod, dil, edition_id=ed_id if as_of else None)
    notlar = [ATIF_NOTU]
    if not yururluk:
        notlar.append(MULGA_NOTU)
    if kademe_uyari:
        notlar.append(kademe_uyari)

    yayim = doc.get("sourcePublicationsId")
    yayim_ad = yayim.get("nameRus") if isinstance(yayim, dict) else str(yayim or "")
    kurum = doc.get("authoritiesId")
    kurum_ad = kurum.get("nameRus") if isinstance(kurum, dict) else str(kurum or "")

    out: Dict[str, Any] = {
        "found": True,
        "source": "cbd",
        "document_id": "cbd:" + kod,
        "document_code": kod,
        "lang": dil,
        "title": baslik,
        "title_ru": ad_ru,
        "title_kg": ad_kg,
        "authority": kurum_ad,
        "date_adopted": _tarih_kisa(doc.get("dateAdopted")),
        "date_of_entry": _tarih_kisa(doc.get("dateOfEntry")),
        "date_publication": _tarih_kisa(doc.get("datePublication")),
        "publication_source": yayim_ad,
        "status": durum_ad,
        "in_force": yururluk,
        "kademe": kademe,
        "kademe_dayanak": KADEME_DAYANAK,
        "edition_id": ed_id,
        "edition_date": baski_tarihi,
        "editions_count": len(editions),
        "source_url": sayfa,
        "other_language_url": sayfa_url(kod, "ru" if dil == "kg" else "kg"),
        "citation": "%s (ред. от %s, ЦБД МЮ КР, код %s)" % (baslik, baski_tarihi, kod) if baski_tarihi else "%s (ЦБД МЮ КР, код %s)" % (baslik, kod),
        "notes": notlar,
    }
    if not duz:
        out["text_available"] = False
        out.update(ck.uc_dil(ck.UYARI, sayfa, "METIN_YOK"))
        return out

    maddeler = maddeleri_ayristir(duz, dil)
    if contents:
        q_bul = " ".join((find or "").lower().split())
        liste = []
        for m in maddeler:
            if not q_bul or q_bul in m["heading"].lower() or q_bul in m["text"].lower():
                liste.append({"article": m["article"], "heading": m["heading"]})
        out["contents"] = liste[:400]
        out["articles_total"] = len(maddeler)
        out["articles_matched"] = len(liste)
        return out

    if madde_no:
        eslesen = [m for m in maddeler if m["article"].lower() == madde_no.lower()]
        if not eslesen:
            out["found"] = False
            out["article"] = madde_no
            out["articles_total"] = len(maddeler)
            out.update(ck.uc_dil(ck.BULUNAMADI, sayfa, "MADDE_YOK"))
            return out
        # Ayni madde no birden fazla kisimda geciyorsa hepsini acikca birlestir
        secilen_metin = "\n\n".join(m["text"] for m in eslesen)
        out["article"] = madde_no
        out["article_heading"] = eslesen[0]["heading"]
        etiket = "%s-берене" % madde_no if dil == "kg" else "ст. %s" % madde_no
        out["citation"] = "%s, %s" % (out["citation"], etiket)
        out["text_available"] = True
        out.update(ck.parcala(secilen_metin, offset, max_chars))
        return out

    if find:
        out["matches"] = pdf_oku.icinde_bul(duz, find)
    out["text_available"] = True
    out["articles_total"] = len(maddeler)
    out.update(ck.parcala(duz, offset, max_chars))
    return out
