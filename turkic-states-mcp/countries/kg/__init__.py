"""Kirgizistan (kg) alt-alt ulke modulu (turkic-states-mcp, T122).

Kapsam (Faz 1, 02.01.2027 canli teyitli):
- Mevzuat: cbd.minjust.gov.kg (birincil, 181.789 yururlukte belge, RU ve KG), nbkr.kg (Ulusal Banka, RU/KG/EN),
  erkin-too.kg (Resmi Devlet Gazetesi).
- Ictihat: constsot.kg (Anayasa Mahkemesi, 1.019 karar, PDF tam metin), courteurasian.org (EAEU Mahkemesi, PDF tam
  metin), cbd.minjust.gov.kg icindeki Yuksek Mahkeme Plenum ve Anayasa Mahkemesi kayitlari.
- Kapsam disi (durust bildirim): portal.sot.kg, act.sot.kg ve sot.kg (genel mahkeme kararlari; 02.01.2027 canli
  yoklamada Turkiye'den TCP zaman asimi, resmi baglanti verilir).
"""

from __future__ import annotations

from typing import Any, Dict, List

import canli_kaynak as ck
from countries.kg import cbd, constsot, eaeu_court, erkintoo, nbkr

KOD = "kg"

GENEL_MAHKEME_KAPSAM_DISI = ck.not_({
    "tr": "Kırgızistan genel mahkeme kararları (portal.sot.kg, act.sot.kg, sot.kg) ağ kısıtı nedeniyle bu araçta "
          "aranmadı; yalnız Anayasa Mahkemesi, CBD içindeki Plenum kayıtları ve EAEU Mahkemesi tarandı. "
          "UYARI: veri çekilemedi, teyidiniz gerekli: https://portal.sot.kg/",
    "az": "Qırğızıstan ümumi məhkəmə qərarları (portal.sot.kg, act.sot.kg, sot.kg) şəbəkə məhdudiyyətinə görə bu "
          "alətdə axtarılmadı; yalnız Konstitusiya Məhkəməsi, CBD Plenum qeydləri və EAEU Məhkəməsi yoxlandı. "
          "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: https://portal.sot.kg/",
    "en": "Kyrgyzstan general court decisions (portal.sot.kg, act.sot.kg, sot.kg) were not searched here due to "
          "network reachability limits; only the Constitutional Court, CBD Plenum entries, and the Court of the EAEU "
          "were queried. WARNING: data could not be retrieved, please verify: https://portal.sot.kg/",
}, "KAPSAM_DISI")


def ozet() -> Dict[str, Any]:
    return {
        "country": KOD,
        "name_tr": "Kırgızistan",
        "name_az": "Qırğızıstan",
        "name_en": "Kyrgyz Republic (Kyrgyzstan)",
        "languages": ["ru", "kg", "en (nbkr)"],
        "legislation_sources": ["cbd", "nbkr", "erkintoo"],
        "caselaw_sources": ["constsot", "eaeu_court", "cbd_plenum"],
        "not_covered": ["portal.sot.kg", "act.sot.kg", "sot.kg"],
    }


def rehber() -> Dict[str, Any]:
    return {
        **ozet(),
        "norm_hierarchy": {
            "legal_basis": cbd.KADEME_DAYANAK,
            "order": [
                "1. Anayasa (Конституция КР, 05.05.2021)",
                "2. Usulüne uygun yürürlüğe giren Uluslararası Andlaşmalar ve Avrasya Ekonomik Birliği (EAEU) hukuku",
                "3. Anayasal Kanunlar (Конституционные законы)",
                "4. Kodlar (Кодексы)",
                "5. Kanunlar (Законы)",
                "6. Cumhurbaşkanı Kararnameleri (Указы Президента)",
                "7. Cogorku Keneş Kararları (Постановления Жогорку Кенеша)",
                "8. Bakanlar Kurulu Kararları (Постановления Кабинета Министров)",
                "9. Ulusal Banka İşlemleri (Акты НБКР)",
                "10. Bakanlık ve Kurum İşlemleri",
                "11. Yerel İdare İşlemleri",
            ],
        },
        "query_rules": {
            "tr": "Kırgızistan mevzuatı Kiril alfabesiyle Rusça (ru) ve Kırgızca (kg) yayımlanır. turkic_search_legislation "
                  "ve turkic_search_caselaw çağrılarında terimleri Rusça veya Kırgızca yazın (ör. 'Трудовой кодекс', "
                  "'расторжение трудового договора', 'эмгек келишими'). NBKR düzenlemeleri İngilizce de aranabilir. "
                  "Yürürlükteki metinler varsayılandır (status='active').",
            "az": "Qırğızıstan qanunvericiliyi Kiril əlifbası ilə rus (ru) və qırğız (kg) dillərində dərc olunur. "
                  "Axtarışda rus və ya qırğız hüquq terminlərindən istifadə edin.",
            "en": "Kyrgyz legislation is published in Cyrillic Russian (ru) and Kyrgyz (kg). Search using Russian or "
                  "Kyrgyz statutory terms; NBKR regulations also support English (lang='en'). Active law is queried by "
                  "default (status='active').",
        },
        "known_code_aliases": dict(cbd.BILINEN_KODLAR),
        "sources_detail": {
            "cbd": "https://cbd.minjust.gov.kg/ (primary legislation, RU & KG full text, historical editions, article parser)",
            "nbkr": "https://www.nbkr.kg/ (National Bank banking supervision regulations, RU/KG/EN full HTML)",
            "erkintoo": "https://erkin-too.kg/ (Official State Newspaper Erkin-Too, WP REST API full text)",
            "constsot": "https://constsot.kg/ (Constitutional Court of KR, binding decisions, WP REST API + PDF full text)",
            "eaeu_court": "https://courteurasian.org/ (Court of the EAEU, supranational case law affecting KR, PDF full text)",
            "cbd_plenum": "https://cbd.minjust.gov.kg/ (Supreme Court Plenum and Constitutional Court acts indexed in CBD)",
        },
        "not_covered_note": GENEL_MAHKEME_KAPSAM_DISI,
    }


def mevzuat_ara(query: str, source: str = "cbd", search_in: str = "auto", lang: str = "ru",
                status: str = "active", authority: str = "", date_from: str = "", date_to: str = "",
                limit: int = 10) -> Dict[str, Any]:
    kaynak = (source or "cbd").strip().lower()
    if kaynak == "cbd":
        return dict(cbd.ara(query, lang=lang, search_in=search_in, status=status, authority=authority, limit=limit),
                    country=KOD)
    if kaynak == "nbkr":
        return dict(nbkr.ara(query, lang=lang, limit=limit), country=KOD)
    if kaynak == "erkintoo":
        return dict(erkintoo.ara(query, date_from=date_from, date_to=date_to, limit=limit), country=KOD)
    if kaynak == "all":
        limit = ck.tam_sayi(limit, 10, 1, 30)
        bloklar: List[Dict[str, Any]] = []
        hatalar: List[Dict[str, Any]] = []
        ozetler: Dict[str, Any] = {}
        for ad, fn, sayfa in (
            ("cbd", lambda: cbd.ara(query, lang=lang, search_in=search_in, status=status, authority=authority,
                                    limit=limit), cbd.BASE + "/"),
            ("nbkr", lambda: nbkr.ara(query, lang=lang, limit=min(5, limit)), nbkr.BASE + "/"),
            ("erkintoo", lambda: erkintoo.ara(query, date_from=date_from, date_to=date_to, limit=min(5, limit)),
             erkintoo.BASE + "/"),
        ):
            try:
                r = fn()
                ozetler[ad] = {"total": r.get("total", 0), "returned": r.get("returned", 0)}
                bloklar.extend(r.get("results") or [])
            except ck.KaynakHatasi as exc:
                hatalar.append(dict(ck.hata_sonucu(exc, sayfa), source=ad))
        if hatalar and not bloklar:
            return dict(hatalar[0], country=KOD, query=query, source="all")
        out: Dict[str, Any] = {
            "country": KOD,
            "source": "all",
            "query": query,
            "lang": lang,
            "sources": ozetler,
            "returned": len(bloklar[:limit]),
            "results": bloklar[:limit],
            "notes": [cbd.ATIF_NOTU],
        }
        if hatalar:
            out["errors"] = hatalar
            out["uyarilar"] = [u for h in hatalar for u in h.get("uyarilar") or []]
            out["uyari"] = " ".join(u["tr"] for u in out["uyarilar"])
        return out
    raise ck.KaynakHatasi("BAD_REQUEST", "unknown Kyrgyzstan legislation source (use cbd, nbkr, erkintoo or all)",
                          cbd.BASE + "/")


def madde_getir(document_id: str, article: str = "", contents: bool = False, as_of: str = "",
                lang: str = "ru", find: str = "", offset: int = 0, max_chars: int = 20000) -> Dict[str, Any]:
    ham = (document_id or "").strip()
    low = ham.lower()
    if low.startswith("nbkr:"):
        return dict(nbkr.getir(ham, find=find, offset=offset, max_chars=max_chars), country=KOD)
    if low.startswith("erkintoo:"):
        return dict(erkintoo.getir(ham, find=find, offset=offset, max_chars=max_chars), country=KOD)
    return dict(
        cbd.getir(ham, article=article, contents=contents, as_of=as_of, lang=lang, find=find,
                  offset=offset, max_chars=max_chars),
        country=KOD,
    )


def _cbd_plenum_ara(query: str, lang: str = "ru", limit: int = 10) -> Dict[str, Any]:
    """CBD icinde kayitli Yuksek Mahkeme Plenum ve Anayasa Mahkemesi kararlarini arar."""
    q = " ".join((query or "").split())
    sonuclar: List[Dict[str, Any]] = []
    gorulen: set = set()
    # 0050.0030 Yuksek Mahkeme, 0050.0020 Anayasa Mahkemesi
    for auth in ("0050.0030", "0050.0020"):
        r = cbd.ara(q, lang=lang, search_in="title", status="all", authority=auth, limit=limit)
        for row in r.get("results") or []:
            kod = row.get("document_code") or ""
            if kod and kod not in gorulen:
                gorulen.add(kod)
                yururluk = bool(row.get("in_force", True))
                kayit: Dict[str, Any] = {
                    "decision_id": "cbd:" + kod,
                    "court": "cbd_plenum",
                    "court_name": "Верховный суд / Конституционный суд КР (ЦБД МЮ КР)",
                    "title": row["title"],
                    "date": row.get("date_adopted") or "",
                    "status": row.get("status") or "",
                    "in_force": yururluk,
                    "baglayicilik": "bağlayıcı" if yururluk else "yürürlükten kalkmış (mülga)",
                    "source_url": row["source_url"],
                    "citation": row["citation"],
                }
                if not yururluk:
                    kayit["notes"] = [cbd.MULGA_NOTU]
                sonuclar.append(kayit)
    return {
        "court": "cbd_plenum",
        "query": q,
        "total": len(sonuclar),
        "returned": len(sonuclar[:limit]),
        "results": sonuclar[:limit],
        "source_url": cbd.BASE + "/",
    }


def ictihat_ara(query: str, court: str = "all", kind: str = "all", lang: str = "ru",
                date_from: str = "", date_to: str = "", limit: int = 10) -> Dict[str, Any]:
    mahkeme = (court or "all").strip().lower()
    limit = ck.tam_sayi(limit, 10, 1, 30)
    if mahkeme == "constsot":
        return dict(constsot.ara(query, kind=kind, lang=lang, date_from=date_from, date_to=date_to, limit=limit),
                    country=KOD, not_covered=GENEL_MAHKEME_KAPSAM_DISI)
    if mahkeme == "eaeu_court":
        return dict(eaeu_court.ara(query, date_from=date_from, date_to=date_to, limit=limit),
                    country=KOD, not_covered=GENEL_MAHKEME_KAPSAM_DISI)
    if mahkeme == "cbd_plenum":
        return dict(_cbd_plenum_ara(query, lang=lang, limit=limit),
                    country=KOD, not_covered=GENEL_MAHKEME_KAPSAM_DISI)
    if mahkeme == "all":
        bloklar: List[Dict[str, Any]] = []
        hatalar: List[Dict[str, Any]] = []
        ozetler: Dict[str, Any] = {}
        for ad, fn, sayfa in (
            ("constsot", lambda: constsot.ara(query, kind=kind, lang=lang, date_from=date_from, date_to=date_to,
                                              limit=min(5, limit)), constsot.BASE + "/"),
            ("eaeu_court", lambda: eaeu_court.ara(query, date_from=date_from, date_to=date_to, limit=min(5, limit)),
             eaeu_court.BASE + eaeu_court.LISTE_YOL),
            ("cbd_plenum", lambda: _cbd_plenum_ara(query, lang=lang, limit=min(4, limit)), cbd.BASE + "/"),
        ):
            try:
                r = fn()
                ozetler[ad] = {"total": r.get("total", 0), "returned": r.get("returned", 0)}
                bloklar.extend(r.get("results") or [])
            except ck.KaynakHatasi as exc:
                hatalar.append(dict(ck.hata_sonucu(exc, sayfa), court=ad))
        if hatalar and not bloklar:
            return dict(hatalar[0], country=KOD, query=query, court="all", not_covered=GENEL_MAHKEME_KAPSAM_DISI)
        out: Dict[str, Any] = {
            "country": KOD,
            "court": "all",
            "query": query,
            "courts": ozetler,
            "returned": len(bloklar[:limit]),
            "results": bloklar[:limit],
            "not_covered": GENEL_MAHKEME_KAPSAM_DISI,
        }
        if hatalar:
            out["errors"] = hatalar
            out["uyarilar"] = [u for h in hatalar for u in h.get("uyarilar") or []]
            out["uyari"] = " ".join(u["tr"] for u in out["uyarilar"])
        return out
    raise ck.KaynakHatasi(
        "BAD_REQUEST",
        "unknown Kyrgyzstan court (use all, constsot, eaeu_court or cbd_plenum)",
        constsot.BASE + "/",
    )


def karar_getir(decision_id: str, document_index: int = 0, lang: str = "ru", find: str = "",
                offset: int = 0, max_chars: int = 20000) -> Dict[str, Any]:
    ham = (decision_id or "").strip()
    low = ham.lower()
    if low.startswith("constsot:"):
        return dict(constsot.getir(ham, find=find, offset=offset, max_chars=max_chars),
                    country=KOD, not_covered=GENEL_MAHKEME_KAPSAM_DISI)
    if low.startswith("eaeu:") or "courteurasian.org" in low or low.startswith("/court_cases/eaeu/"):
        return dict(eaeu_court.getir(ham, document_index=document_index, find=find, offset=offset, max_chars=max_chars),
                    country=KOD, not_covered=GENEL_MAHKEME_KAPSAM_DISI)
    if low.startswith("cbd:"):
        sonuc = cbd.getir(ham, lang=lang, find=find, offset=offset, max_chars=max_chars)
        sonuc.update(country=KOD, court="cbd_plenum", decision_id=ham, baglayicilik="bağlayıcı",
                     not_covered=GENEL_MAHKEME_KAPSAM_DISI)
        return sonuc
    raise ck.KaynakHatasi(
        "BAD_REQUEST",
        "unrecognized Kyrgyzstan decision_id. Expected prefix 'constsot:', 'eaeu:' or 'cbd:'.",
        constsot.BASE + "/",
    )


def durum() -> Dict[str, Any]:
    return {
        "country": KOD,
        "mode": "live, no local index; every request through sinir.py",
        "sources": {
            "legislation": [cbd.BASE, nbkr.BASE, erkintoo.BASE],
            "caselaw": [constsot.BASE, eaeu_court.BASE, cbd.BASE],
        },
        "not_covered": "General Kyrgyz courts (portal.sot.kg, act.sot.kg, sot.kg): unreachable from abroad.",
    }
