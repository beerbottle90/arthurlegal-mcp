#!/usr/bin/env python3
"""cz-esbirka-mcp: Çek mevzuatı (e-Sbírka) ve mahkeme kararları (rozhodnuti.justice.cz), canlı (T088). Anahtar yok.

    python server.py                                 # stdio
    python server.py --transport http --port 8000    # http://127.0.0.1:8000/mcp

Yerel indeks ve döküm yok: her çağrı kaynağa en çok iki istek gönderir, ``canli_kaynak`` üzerinden (sınır katmanı).
"""

from __future__ import annotations

import re
from typing import Any, Dict

import canli_kaynak as ck
import esbirka as esb
import soudni_rozhodnuti as sr
from mcpcore import Tool, run

__version__ = "1.0.0"

MEVZUAT_NOTU = ck.not_({
    "tr": "Kaynak: e-Sbírka, Ministerstvo vnitra ČR, açık veri (CC0 karşılığı). Derlenmiş sürüm bilgilendirme "
          "amaçlıdır (informativní znění); bağlayıcı olan Sbírka zákonů'de yayımlanan metindir.",
    "az": "Mənbə: e-Sbírka, Ministerstvo vnitra ČR, açıq məlumat (CC0 ekvivalenti). Konsolidə edilmiş redaksiya "
          "məlumat xarakterlidir (informativní znění); məcburi olan Sbírka zákonů'də dərc edilmiş mətndir.",
    "en": "Source: e-Sbírka, Ministerstvo vnitra ČR, open data (CC0 equivalent). The consolidated version is for "
          "information (informativní znění); the binding text is the one published in the Sbírka zákonů.",
}, "ATIF")
KARAR_NOTU = ck.not_({
    "tr": "Kaynak: rozhodnuti.justice.cz, Çek Adalet Bakanlığı açık verisi (CC0 karşılığı). Karar anonimleştirilmiştir "
          "ve kişisel veri içerebilir; köşeli ayraçlı parça anonimleştirilmiştir. Kapsam ilk derece, bölge ve yüksek "
          "bölge mahkemeleridir; Anayasa Mahkemesi, Yüksek Mahkeme ve Yüksek İdare Mahkemesi kararları burada yoktur.",
    "az": "Mənbə: rozhodnuti.justice.cz, Çexiya Ədliyyə Nazirliyinin açıq məlumatı (CC0 ekvivalenti). Qərar anonim "
          "edilib və şəxsi məlumat ehtiva edə bilər; kvadrat mötərizədəki hissə anonim edilib. Əhatə rayon, regional "
          "və yuxarı regional məhkəmələrdir; Konstitusiya Məhkəməsi, Ali Məhkəmə və Ali İnzibati Məhkəmənin qərarları "
          "burada yoxdur.",
    "en": "Source: rozhodnuti.justice.cz, Czech Ministry of Justice open data (CC0 equivalent). The decision is "
          "anonymised and may contain personal data; a bracketed piece is anonymised. Coverage is district, regional "
          "and high courts; Constitutional Court, Supreme Court and Supreme Administrative Court decisions are not here.",
}, "ATIF")
KESIK = {
    "tr": "Kaynak bir sorguda en çok %d metin parçası verir; bu yasanın metni bu noktada kesildi. Tek paragraf için "
          "paragraph verin." % esb.EN_COK_PARCA,
    "az": "Mənbə bir sorğuda ən çox %d mətn hissəsi verir; bu qanunun mətni bu nöqtədə kəsildi. Tək paraqraf üçün "
          "paragraph verin." % esb.EN_COK_PARCA,
    "en": "The source returns at most %d text fragments per query; this act's text stops there. Pass paragraph for "
          "a single paragraph." % esb.EN_COK_PARCA,
}
_TARIH = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_PARAGRAF = re.compile(r"^[0-9]{1,4}[a-z]{0,2}$")


def _t_get_act(args: Dict[str, Any]) -> Any:
    yil = ck.tam_sayi(args.get("year"), 0, 0, 2100)
    numara = ck.tam_sayi(args.get("number"), 0, 0, 100000)
    surum = str(args.get("version") or "").strip()
    tarih = str(args.get("in_force_on") or "").strip()
    paragraf = str(args.get("paragraph") or "").strip().lower().lstrip("§").strip()
    if yil < 1918 or numara < 1:
        return {"error": "year (1918 or later) and number are required, e.g. year=2012 number=89 for 89/2012 Sb.",
                "error_code": "BAD_REQUEST"}
    if (surum and not _TARIH.match(surum)) or (tarih and not _TARIH.match(tarih)):
        return {"error": "version and in_force_on are YYYY-MM-DD", "error_code": "BAD_REQUEST"}
    if paragraf and not _PARAGRAF.match(paragraf):
        return {"error": "paragraph is a number with an optional letter, e.g. '2991' or '14a'",
                "error_code": "BAD_REQUEST"}
    portal = esb.portal_baglantisi(yil, numara)
    try:
        kunye = esb.kunye(yil, numara)
    except ck.KaynakHatasi as exc:
        return ck.hata_sonucu(exc, portal)
    if kunye is None:
        return {"found": False, "source_url": portal, **ck.uc_dil(ck.BULUNAMADI, portal, "NOT_FOUND")}
    surumler = kunye["versions"]
    if surum:
        secilen = next((s for s in surumler if s["version"] == surum), None)
        if secilen is None:
            return {"error": "no such version; versions: %s" % ", ".join(s["version"] for s in surumler[-15:]),
                    "error_code": "BAD_REQUEST", "versions": surumler}
    else:
        secilen = (esb.yururlukteki(surumler, tarih or esb.bugun())
                   or next((s for s in surumler if s["version"] == kunye["latest_version"]), None)
                   or (surumler[-1] if surumler else None))
        if secilen is None:
            return dict(kunye, found=True, **ck.uc_dil(ck.UYARI, portal, "SURUM_YOK"))
    baglanti = esb.portal_baglantisi(yil, numara, secilen["version"])
    out: Dict[str, Any] = {"found": True, "citation": esb.atif(kunye, secilen), "act": kunye["citation"],
                           "version": secilen["version"], "in_force_from": secilen.get("in_force_from"),
                           "version_type": secilen.get("type"), "eli": secilen["eli"],
                           "latest_version": kunye["latest_version"],
                           "promulgated_version": kunye["promulgated_version"],
                           "versions": surumler[-15:], "source_url": baglanti, "notes": [MEVZUAT_NOTU]}
    try:
        satirlar = esb.parcalar(secilen["eli"], paragraf or None)
    except ck.KaynakHatasi as exc:
        out.update(ck.hata_sonucu(exc, baglanti))
        return out
    metin = esb.metin_kur(satirlar)
    out["title"] = metin["title"] or None
    if not metin["text"]:
        if paragraf and satirlar:
            return dict(out, found=False, paragraph=paragraf, **ck.uc_dil(ck.BULUNAMADI, baglanti, "PARAGRAF_YOK"))
        return dict(out, text_available=False, **ck.uc_dil(ck.UYARI, baglanti, "METIN_YOK"))
    if paragraf:
        out["citation"] = esb.atif(kunye, secilen, paragraf)
        out["paragraph"] = paragraf
    elif len(satirlar) >= esb.EN_COK_PARCA:
        out["truncated"] = True
        out["truncated_note"] = ck.not_(KESIK, "KESIK")
    out.update(text_available=True, **ck.parcala(metin["text"], args.get("offset"), args.get("max_chars")))
    return out


def _t_by_date(args: Dict[str, Any]) -> Any:
    tarih = str(args.get("date") or "").strip()
    if not _TARIH.match(tarih):
        return {"error": "date is the publication day, YYYY-MM-DD", "error_code": "BAD_REQUEST"}
    y, m, d = (int(x) for x in tarih.split("-"))
    sayfa = ck.tam_sayi(args.get("page"), 0, 0, 1000)
    try:
        out = sr.gun_listesi(y, m, d, sayfa)
    except ck.KaynakHatasi as exc:
        return ck.hata_sonucu(exc, sr.PORTAL)
    mahkeme = str(args.get("court_contains") or "").strip().casefold()
    anahtar = str(args.get("keyword") or "").strip().casefold()
    hukum = str(args.get("provision") or "").strip().casefold()
    sonuc = out["results"]
    if mahkeme:
        sonuc = [r for r in sonuc if mahkeme in (r["court"] or "").casefold()]
    if anahtar:
        sonuc = [r for r in sonuc if any(anahtar in k.casefold() for k in r["keywords"])]
    if hukum:
        sonuc = [r for r in sonuc if any(hukum in k.casefold() for k in r["cited_provisions"])]
    out.update(results=sonuc, page_size_before_filters=len(out["results"]), date=tarih,
               filters_apply_to="this page only; ask for the next page to filter it too",
               source="rozhodnuti.justice.cz (Czech Ministry of Justice open data)", notes=[KARAR_NOTU])
    return out


def _t_decision(args: Dict[str, Any]) -> Any:
    uuid = str(args.get("decision_id") or "").strip().lower()
    if not sr.uuid_dogru(uuid):
        return {"error": "decision_id is the UUID from cz_court_decisions_by_date", "error_code": "BAD_REQUEST"}
    baglanti = sr.karar_baglantisi(uuid)
    try:
        out = sr.karar_getir(uuid)
    except ck.KaynakHatasi as exc:
        return ck.hata_sonucu(exc, baglanti)
    metin = out.pop("text")
    if not metin:
        return dict(out, found=True, **ck.uc_dil(ck.UYARI, baglanti, "METIN_YOK"))
    out.update(found=True, notes=[KARAR_NOTU], **ck.parcala(metin, args.get("offset"), args.get("max_chars")))
    return out


TOOLS = [
    Tool(
        "get_act",
        "A Czech act from e-Sbírka, the official Collection of Laws of the Ministry of the Interior, live through its "
        "open data SPARQL endpoint, by year and number (89/2012 Sb. is year=2012 number=89). Returns the official "
        "citation, all versions with their effective dates, the version in force today (or on in_force_on, or the "
        "version you name), the ELI and e-Sbírka links and the text of the whole act or one paragraph (§). The open "
        "data does not hold the text of every version; when it does not, the response says so with a warning.",
        {
            "type": "object",
            "properties": {
                "year": {"type": "integer", "description": "Year of the act, e.g. 2012."},
                "number": {"type": "integer", "description": "Number of the act in that year, e.g. 89."},
                "paragraph": {"type": "string", "description": "One paragraph (§), e.g. '2991' or '14a'."},
                "in_force_on": {"type": "string", "description": "YYYY-MM-DD: the version in force on that day."},
                "version": {"type": "string", "description": "A version date from versions, YYYY-MM-DD."},
                "offset": {"type": "integer", "default": 0},
                "max_chars": {"type": "integer", "default": 20000},
            },
            "required": ["year", "number"],
        },
        _t_get_act,
    ),
    Tool(
        "court_decisions_by_date",
        "Czech district, regional and high court decisions published on one day, live from the Ministry of "
        "Justice open data (rozhodnuti.justice.cz), 100 per page, with optional filters on this page: court name, "
        "keyword and cited provision ('89/2012'). Each item carries the case number, court, ECLI, subject, keywords, "
        "cited provisions and its decision_id for cz_get_court_decision. The source has no free text search.",
        {
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "Publication day, YYYY-MM-DD."},
                "page": {"type": "integer", "default": 0, "description": "0 based page of 100."},
                "court_contains": {"type": "string", "description": "Part of the court name, e.g. 'Praha'."},
                "keyword": {"type": "string", "description": "Part of a keyword, in Czech, e.g. 'nájem'."},
                "provision": {"type": "string", "description": "Part of a cited provision, e.g. '89/2012'."},
            },
            "required": ["date"],
        },
        _t_by_date,
    ),
    Tool(
        "get_court_decision",
        "Full text of one Czech district, regional or high court decision by its decision_id from "
        "cz_court_decisions_by_date: case number, court code, ECLI, decision type and result, judge, and the "
        "anonymised text (header, operative part, reasoning, instructions). Long texts come in slices.",
        {
            "type": "object",
            "properties": {
                "decision_id": {"type": "string", "description": "UUID from cz_court_decisions_by_date."},
                "offset": {"type": "integer", "default": 0},
                "max_chars": {"type": "integer", "default": 20000},
            },
            "required": ["decision_id"],
        },
        _t_decision,
    ),
]

INSTRUCTIONS = """Çekya: mevzuat e-Sbírka'dan (İçişleri Bakanlığı, resmî Sbírka zákonů) ve ilk derece, bölge, yüksek bölge
mahkemesi kararları rozhodnuti.justice.cz'den (Adalet Bakanlığı), açık veriden canlı; anahtarsız, CC0 karşılığı.

MEVZUAT. `cz_get_act(year, number)`: 89/2012 Sb. (Medeni Kanun) için year=2012 number=89. Bugün yürürlükteki
sürüm, `in_force_on` ile geçmiş bir günün sürümü, `paragraph` ile tek paragraf (§). `citation` resmî künye ve
sürüm tarihidir ("89/2012 Sb., ve znění účinném od 1. 1. 2026"). Açık veri her sürümün metnini taşımaz: metin
yoksa `text_available` false ve `uyari` gelir; eski bir sürümü bugünkü metin gibi sunmayın. Derlenmiş sürüm
bilgilendirme amaçlıdır; bağlayıcı olan Sbírka zákonů'de yayımlanan metindir.

KARARLAR. Kaynakta serbest metin araması yok. `cz_court_decisions_by_date(date)` o gün yayımlanan kararları
100'lük sayfalarla verir; süzgeçler (mahkeme, anahtar kelime, atıf yapılan hüküm) yalnız o sayfaya uygulanır.
Tam metin `cz_get_court_decision(decision_id)`. Karar anonimleştirilmiştir; kişisel veri içerebilir. Anayasa
Mahkemesi, Yüksek Mahkeme ve Yüksek İdare Mahkemesi kararları bu kaynakta yoktur.

ATIF. `citation`, ECLI ve `source_url` aynen yazılır; kaynak "e-Sbírka, Ministerstvo vnitra ČR" ya da
"rozhodnuti.justice.cz".

VERİ ÇEKİLEMEZSE yanıttaki `uyari` satırını aynen yazın; boşluğu hafızadan doldurmayın."""


if __name__ == "__main__":
    run(TOOLS, name="cz-esbirka-mcp", version=__version__, instructions=INSTRUCTIONS)
