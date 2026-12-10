#!/usr/bin/env python3
"""it-normattiva-mcp: Italian legislation from Normattiva (T088, T101). No key, stdlib only.

    python server.py                                 # stdio
    python server.py --transport http --port 8000    # http://127.0.0.1:8000/mcp

Two sources. An article level search index of the codes and core laws, built at boot from Normattiva's open data
collections (``it_dizin.py``, update files from the ``veri/ek`` branch; T101), and the live Normattiva API Open
Data for the current text of an article and for act level search, every request through ``canli_kaynak`` (the
source limit). The index never answers alone when the live text can be had: it finds the article, the live call
brings its text; the index text is the fallback, with its collection date and the UYARI line.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import canli_kaynak as ck
import it_dizin
import normattiva as nm
from mcpcore import Tool, run

__version__ = "1.1.0"

KAYNAK = nm.PORTAL
INDEX = it_dizin.Index()
ATIF_NOTU = ck.not_({
    "tr": "Kaynak: Normattiva (Istituto Poligrafico e Zecca dello Stato), CC BY 4.0. Madde metni istenen tarihte "
          "yürürlükte olan derlenmiş metindir; yayım künyesi gazette alanındadır.",
    "az": "Mənbə: Normattiva (Istituto Poligrafico e Zecca dello Stato), CC BY 4.0. Maddənin mətni tələb olunan "
          "tarixdə qüvvədə olan konsolidə edilmiş mətndir; dərc rekvizitləri gazette sahəsindədir.",
    "en": "Source: Normattiva (Istituto Poligrafico e Zecca dello Stato), CC BY 4.0. The article text is the "
          "consolidated text in force on the requested date; the publication reference is in the gazette field.",
}, "ATIF")
DIZIN_YEDEGI = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: {url} (Normattiva'dan güncel metin alınamadı; aşağıdaki metin "
          "{tarih} tarihli açık veri koleksiyonundandır.)",
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: {url} (Normattiva'dan cari mətn alınmadı; "
          "aşağıdakı mətn {tarih} tarixli açıq məlumat kolleksiyasındandır.)",
    "en": "WARNING: data could not be retrieved, please verify: {url} (the current text could not be fetched from "
          "Normattiva; the text below is from the open data collection of {tarih}.)",
}
DIZIN_DISI = ck.not_({
    "tr": "Dizin İtalya'nın 40 kanunnamesini, Anayasa'yı, L. 300/1970, L. 392/1978 ve D.lgs. 23/2015'i taşır. AB "
          "tüzükleri (ör. GDPR) dizinde yoktur; onların metni EUR-Lex'tedir (https://eur-lex.europa.eu/), Arthur getirmez. Öteki İtalyan kanunları için it_search_acts.",
    "az": "İndeks İtaliyanın 40 məcəlləsini, Konstitusiyanı, L. 300/1970, L. 392/1978 və D.lgs. 23/2015'i saxlayır. "
          "AB reqlamentləri (məs. GDPR) indeksdə yoxdur; onların mətni EUR-Lex-dədir (https://eur-lex.europa.eu/), Arthur gətirmir. Digər İtaliya qanunları üçün "
          "it_search_acts.",
    "en": "The index holds Italy's 40 codes, the Costituzione, L. 300/1970, L. 392/1978 and D.lgs. 23/2015. EU "
          "regulations (e.g. the GDPR) are not in it; their text is on EUR-Lex (https://eur-lex.europa.eu/), Arthur does not fetch it. For other Italian laws use it_search_acts.",
}, "KAPSAM")
# T101 QA F2: a first result that only shares words with the question is not presented as its answer.
ZAYIF = {
    "tr": "'{q}' için dizindeki ilk sonuç ({atif}) zayıf eşleşme: sorunun sözcükleri maddede geçiyor, ama başlığı "
          "soruyu açıkça adlandırmıyor. Alıntılamadan önce maddenin başlığını ve metnini soruyla karşılaştırın. "
          "Soruyu karşılıyorsa kaynağıyla verin; karşılamıyorsa dizinde bu soruya ait madde bulunamadığını söyleyin "
          "ve soruyu bir kanunun kullanacağı İtalyanca terimlerle yeniden arayın; dizin dışındaki İtalyan kanunları "
          "için it_search_acts, AB hukuku için EUR-Lex (Arthur getirmez).",
    "az": "'{q}' üçün indeksdəki ilk nəticə ({atif}) zəif uyğunluqdur: sualın sözləri maddədə keçir, amma başlığı "
          "sualı aydın adlandırmır. Sitat gətirməzdən əvvəl maddənin başlığını və mətnini sualla müqayisə edin. "
          "Sualı cavablandırırsa mənbəyi ilə verin; cavablandırmırsa indeksdə bu suala aid maddə tapılmadığını "
          "deyin və sualı qanunun işlədəcəyi italyan dilindəki terminlərlə yenidən axtarın; indeksdən kənar İtaliya "
          "qanunları üçün it_search_acts, AB hüququ üçün EUR-Lex (Arthur gətirmir).",
    "en": "For '{q}' the first result in the index ({atif}) is a weak match: the question's words occur in the "
          "article, but its heading does not clearly name the question. Before citing it, compare the article's "
          "heading and text with the question. If it answers the question, give it with its source; if not, say "
          "that no article for the question was found in the index and search again in the Italian terms a statute "
          "would use; for Italian laws outside the index use it_search_acts, for EU law EUR-Lex (Arthur does not fetch it).",
}
# Topics whose rule is an EU regulation, directly applicable in Italy and outside the index: the answer says so
# for the question at hand, whatever the index returns. (pattern on the query, pattern for the narrower rule,
# the narrower rule's article in TR, AZ and EN, the regulation's notes in TR, AZ and EN.)
AB_KONULARI = (
    (re.compile(r"(?i)dati\s+personali|protezione\s+dei\s+dati|trattamento\s+dei\s+dati|data\s+breach|"
                r"personal\s+data|\bgdpr\b|\bprivacy\b|ki[sş]isel\s+veri|[sş][əe]xsi\s+m[əe]lumat"),
     re.compile(r"(?i)violazion|breach|notific|ihlal|pozuntu"),
     {"tr": " Kişisel veri ihlalinin denetim makamına bildirimi m. 33, ilgili kişiye bildirimi m. 34'tedir.",
      "az": " Şəxsi məlumatların pozuntusu barədə nəzarət orqanına bildiriş m. 33, subyektə bildiriş m. 34'dədir.",
      "en": " Notifying a personal data breach to the supervisory authority is art. 33, to the data subject art. 34."},
     {"tr": "'{q}' sorusunun kuralı AB tüzüğündedir: Reg. (UE) 2016/679 (GDPR, CELEX 32016R0679) İtalya'da doğrudan "
            "uygulanır ve bu dizinde yoktur; metni https://eur-lex.europa.eu/legal-content/TR/TXT/?uri=CELEX:32016R0679 adresindedir, Arthur getirmez.{dar} D.lgs. 196/2003 "
            "(Codice in materia di protezione dei dati personali) tüzüğü yalnız tamamlar; dizindeki maddelerini "
            "tüzük hükmü yerine sunmayın.",
      "az": "'{q}' sualının qaydası AB reqlamentindədir: Reg. (UE) 2016/679 (GDPR, CELEX 32016R0679) İtaliyada "
            "birbaşa tətbiq olunur və bu indeksdə yoxdur; mətni https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679 ünvanındadır, Arthur gətirmir.{dar} "
            "D.lgs. 196/2003 (Codice in materia di protezione dei dati personali) reqlamenti yalnız tamamlayır; "
            "onun indeksdəki maddələrini reqlamentin hökmü yerinə təqdim etməyin.",
      "en": "The rule for '{q}' is in an EU regulation: Reg. (UE) 2016/679 (GDPR, CELEX 32016R0679) applies directly "
            "in Italy and is not in this index; its text is at https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679 (Arthur does not fetch it).{dar} D.lgs. "
            "196/2003 (Codice in materia di protezione dei dati personali) only supplements it; do not present its "
            "articles in the index as the regulation's rule."}),
    (re.compile(r"(?i)intelligenza\s+artificiale|artificial\s+intelligence|\bai\s+act\b|yapay\s+zek|"
                r"s[uü]ni\s+intellekt"),
     None, None,
     {"tr": "'{q}' sorusunun ana kuralı AB tüzüğündedir: Reg. (UE) 2024/1689 (yapay zekâ tüzüğü, CELEX 32024R1689) "
            "İtalya'da doğrudan uygulanır ve bu dizinde yoktur; metni https://eur-lex.europa.eu/legal-content/TR/TXT/?uri=CELEX:32024R1689 adresindedir, Arthur getirmez. "
            "İtalya'nın tamamlayıcı kanunları için it_search_acts.",
      "az": "'{q}' sualının əsas qaydası AB reqlamentindədir: Reg. (UE) 2024/1689 (süni intellekt reqlamenti, CELEX "
            "32024R1689) İtaliyada birbaşa tətbiq olunur və bu indeksdə yoxdur; mətni "
            "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32024R1689 ünvanındadır, Arthur gətirmir. İtaliyanın tamamlayıcı qanunları üçün it_search_acts.",
      "en": "The main rule for '{q}' is in an EU regulation: Reg. (UE) 2024/1689 (the AI Act, CELEX 32024R1689) "
            "applies directly in Italy and is not in this index; its text is at "
            "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32024R1689 (Arthur does not fetch it). For Italy's supplementing laws use it_search_acts."}),
)


# T102: Italian laws outside the index that a question often needs (Quality's fresh set: VAT rate, reasons for an
# administrative act, liability of entities, fixed term work). The note names the law and how to open it; the
# index may still hold a related article. (pattern on the query, name, act_type, date, number)
KANUN_KONULARI = (
    (re.compile(r"(?i)\biva\b|imposta\s+sul\s+valore\s+aggiunto|value\s+added\s+tax|\bvat\b|katma\s+de[gğ]er|"
                r"[əe]lav[əe]\s+d[əe]y[əe]r"),
     "D.P.R. 26 ottobre 1972, n. 633 (IVA)", "decreto.del.presidente.della.repubblica", "1972-10-26", "633"),
    (re.compile(r"(?i)procedimento\s+amministrativo|motivazione\s+del(?:l[ao])?\s+provvediment|"
                r"accesso\s+ai\s+documenti\s+amministrativi|silenzio[\s-]+assenso|responsabile\s+del\s+procedimento"),
     "L. 7 agosto 1990, n. 241 (procedimento amministrativo)", "legge", "1990-08-07", "241"),
    (re.compile(r"(?i)responsabilit\S*\s+amministrativ\S*\s+degli\s+enti|d\.?\s*lgs\.?\s*(?:n\.\s*)?231\b"),
     "D.lgs. 8 giugno 2001, n. 231 (responsabilità amministrativa degli enti)", "decreto.legislativo",
     "2001-06-08", "231"),
    (re.compile(r"(?i)(?:contratt\S*|lavor\S*)\s+(?:di\s+lavoro\s+)?a\s+tempo\s+determinato|"
                r"somministrazione\s+di\s+lavoro|lavoro\s+a\s+tempo\s+parziale|apprendistato"),
     "D.lgs. 15 giugno 2015, n. 81 (disciplina organica dei contratti di lavoro)", "decreto.legislativo",
     "2015-06-15", "81"),
)
KANUN_NOTU = {
    "tr": "'{q}' sorusunun ana kuralı dizinde olmayan bir kanundadır: {ad}. Maddesini it_get_article ile okuyun "
          "(act_type='{tur}', date='{tarih}', number='{no}', article=...), ya da it_search_acts ile bulun. Dizindeki "
          "sonuçlar bu kanunun hükmü değildir; alıntılamadan önce soruyu karşılayıp karşılamadığını karşılaştırın.",
    "az": "'{q}' sualının əsas qaydası indeksdə olmayan qanundadır: {ad}. Maddəsini it_get_article ilə oxuyun "
          "(act_type='{tur}', date='{tarih}', number='{no}', article=...), ya da it_search_acts ilə tapın. "
          "İndeksdəki nəticələr bu qanunun hökmü deyil; sitat gətirməzdən əvvəl sualın cavabı olub "
          "olmadığını müqayisə edin.",
    "en": "The main rule for '{q}' is in a law outside the index: {ad}. Read its article with it_get_article "
          "(act_type='{tur}', date='{tarih}', number='{no}', article=...), or find it with it_search_acts. The "
          "index results are not that law's rule; before citing one, compare it with the question.",
}


def _sorgu_kisa(sorgu: str) -> str:
    s = " ".join(sorgu.replace("'", " ").replace('"', " ").split())
    return s if len(s) <= 120 else s[:117].rstrip() + "..."


def soru_notlari(sorgu: str, ilk: Any, guc: str) -> List[Dict[str, str]]:
    """Notes for this question: the EU regulation or the Italian law outside the index that holds its rule, and a
    weak first result."""
    q = _sorgu_kisa(sorgu)
    out = []
    for desen, dar_desen, dar, metin in AB_KONULARI:
        if desen.search(sorgu):
            ek = dar if (dar and dar_desen is not None and dar_desen.search(sorgu)) else {"tr": "", "az": "", "en": ""}
            out.append(ck.not_({d: metin[d].format(q=q, dar=ek[d]) for d in ("tr", "az", "en")}, "AB_TUZUGU"))
    for desen, ad, tur, tarih, no in KANUN_KONULARI:
        if desen.search(sorgu):
            out.append(ck.not_({d: KANUN_NOTU[d].format(q=q, ad=ad, tur=tur, tarih=tarih, no=no)
                                for d in ("tr", "az", "en")}, "DIZIN_DISI_KANUN"))
    if ilk is not None and guc == "weak":
        atif = ilk["citation"] or ilk["ref"]
        out.append(ck.not_({d: ZAYIF[d].format(q=q, atif=atif) for d in ("tr", "az", "en")}, "ZAYIF_ESLESME"))
    return out


_TARIH = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_NUMARA = re.compile(r"^[0-9]{1,5}[a-z]{0,10}$")
_MADDE = re.compile(r"^[0-9]{1,5}[a-z]{0,16}$")
# Codes whose articles sit in an annex of the approving decree (the URN needs ':<annex>'), for when the index is
# not ready: verified live on 09.12.2026 (T101 probe) except the CPA, read from its collection annex name.
EKLI = {
    "urn:nir:stato:regio.decreto:1942-03-16;262": ("1", "2"),
    "urn:nir:stato:regio.decreto:1930-10-19;1398": ("1",),
    "urn:nir:stato:regio.decreto:1940-10-28;1443": ("1",),
    "urn:nir:stato:decreto.legislativo:2010-07-02;104": ("1",),
}


def _yedek_uyari(url: str, tarih: str) -> Dict[str, Any]:
    u = dict({d: DIZIN_YEDEGI[d].format(url=url, tarih=it_dizin.tr_date(tarih)) for d in ("tr", "az", "en")},
             kod="VERI_CEKILEMEDI")
    return {"uyarilar": [u], "uyari": u["tr"], "uyari_diller": {d: u[d] for d in ("tr", "az", "en")}}


def _hazir_degil() -> Dict[str, Any]:
    u = dict(it_dizin.NOT_READY, kod="VERI_CEKILEMEDI")
    return {"error": "the Italy article index is not ready on this server", "error_code": "INDEX_NOT_READY",
            "uyarilar": [u], "uyari": u["tr"], "uyari_diller": {d: u[d] for d in ("tr", "az", "en")},
            "hint": "Use it_search_acts (act level, Italian terms, date order) or it_get_article with a URN."}


def _satir(r: Any, snip: bool = True) -> Dict[str, Any]:
    m = it_dizin.meta(r)
    out = {"urn": r["ref"], "citation": r["citation"], "heading": m.get("rubrica", ""), "code": m.get("codice", ""),
           "act_urn": r["court"], "status": r["status"], "act_last_change": r["date"], "source_url": r["url"]}
    if snip:
        out["snippet"] = (r["snip"] if "snip" in r.keys() else "") or ""
    return out


# --------------------------------------------------------------------------- #
# Tools                                                                        #
# --------------------------------------------------------------------------- #
# T102: a lawyer's question in full (T101 cut it at 300 characters and ranked its first 16 words only).
SORGU_UZUNLUK = 600


def _t_search_articles(args: Dict[str, Any]) -> Any:
    sorgu = " ".join(str(args.get("query") or "").split())[:SORGU_UZUNLUK]
    if len(sorgu) < 2:
        return {"error": "query is required: Italian legal terms, e.g. 'risarcimento danno ingiusto fatto illecito'",
                "error_code": "BAD_REQUEST"}
    if not INDEX.ready():
        return _hazir_degil()
    courts: List[str] = []
    kod = str(args.get("code") or "").strip()
    if kod:
        courts = INDEX.resolve_code(kod)
        if not courts:
            return {"error": "no code in the index matches %r" % kod[:80], "error_code": "BAD_REQUEST",
                    "codes": [ad for _, ad in INDEX.codes()][:60]}
    limit = ck.tam_sayi(args.get("limit"), 5, 1, 10)
    offset = ck.tam_sayi(args.get("offset"), 0, 0, 190)
    rung, total, rows = INDEX.search(sorgu, courts, limit, offset)
    kelimeler = it_dizin._kelimeler(sorgu)
    agirlik = INDEX.agirlik(kelimeler)
    sonuclar = []
    for r in rows:
        satir = _satir(r)
        satir["match_quality"] = it_dizin.eslesme_gucu(kelimeler, r, agirlik)
        sonuclar.append(satir)
    guc = sonuclar[0]["match_quality"] if sonuclar else "none"
    out: Dict[str, Any] = {"query": sorgu, "match": rung, "total": total, "match_quality": guc, "results": sonuclar,
                           "mode": "index",
                           "notes": soru_notlari(sorgu, rows[0] if rows else None, guc) + [ATIF_NOTU, DIZIN_DISI]}
    out.update(INDEX.source("codici"))
    if not rows:
        out["hint"] = ("No article matched. Rephrase with the words an Italian statute would use (a heading such as "
                       "'Risarcimento per fatto illecito'), try a second and a third wording, or use it_search_acts "
                       "for laws outside the index.")
    return out


def _t_search(args: Dict[str, Any]) -> Any:
    sorgu = " ".join(str(args.get("query") or "").split())
    if len(sorgu) < 2:
        return {"error": "query is required (Italian terms, e.g. 'procedimento amministrativo')",
                "error_code": "BAD_REQUEST"}
    sira = args.get("order") if args.get("order") in ("recente", "vecchio") else "recente"
    tur = args.get("act_type_code") if args.get("act_type_code") in nm.TUR_KODLARI else None
    yil = ck.tam_sayi(args.get("year"), 0, 0, 2100) or None
    try:
        out = nm.ara(sorgu[:300], ck.tam_sayi(args.get("page"), 1, 1, 500), ck.tam_sayi(args.get("limit"), 10, 1, 20),
                     sira, tur, yil)
    except ck.KaynakHatasi as exc:
        return ck.hata_sonucu(exc, KAYNAK)
    out.update(query=sorgu, source="Normattiva API Open Data", licence=nm.LISANS, notes=[ATIF_NOTU])
    return out


def _ek_coz(urn: str) -> Dict[str, Any]:
    """A code article URN without its annex: the URN with the annex when the index (or the fixed table) knows a
    single one, else the candidates. {} when nothing is to be done."""
    p = nm.urn_parca(urn)
    if not p or p["ek"] or not p["madde"]:
        return {}
    ekler = INDEX.annexes_of(p["atto"]) if INDEX.ready() else []
    if ekler:
        rows = INDEX.article(ekler, p["madde"])
        if len(rows) == 1:
            return {"urn": rows[0]["ref"] + p["surum"]}
        if len(rows) > 1:
            return {"candidates": [_satir(r, snip=False) for r in rows]}
        return {"candidates": [], "annexes": ekler}
    if p["atto"] in EKLI:
        adaylar = [p["atto"] + ":" + e + "~art" + p["madde"] + p["surum"] for e in EKLI[p["atto"]]]
        if len(adaylar) == 1:
            return {"urn": adaylar[0]}
        return {"candidates": [{"urn": a} for a in adaylar]}
    return {}


def _t_article(args: Dict[str, Any]) -> Any:
    urn = str(args.get("urn") or "").strip().lower()
    madde = it_dizin.norm_num(args.get("article") or "")
    vigenza = str(args.get("in_force_on") or "").strip()
    kod = str(args.get("code") or "").strip()
    if madde and not _MADDE.match(madde):
        return {"error": "article must be a number with an optional suffix, e.g. '2' or '13bis'",
                "error_code": "BAD_REQUEST"}
    if vigenza and not _TARIH.match(vigenza):
        return {"error": "in_force_on must be YYYY-MM-DD", "error_code": "BAD_REQUEST"}
    surum = "@originale" if args.get("original") else ("!vig=%s" % vigenza if vigenza else "")
    notlar: List[str] = []
    if kod and not urn:
        if not madde:
            return {"error": "give article with code, e.g. code='codice civile', article='2043'",
                    "error_code": "BAD_REQUEST"}
        if not INDEX.ready():
            return _hazir_degil()
        courts = INDEX.resolve_code(kod)
        rows = INDEX.article(courts, madde) if courts else []
        if not rows:
            return {"error": "article %s not found in %r" % (madde, kod[:80]), "error_code": "NOT_FOUND",
                    "codes": [ad for c, ad in INDEX.codes() if c in courts][:20] or [ad for _, ad in INDEX.codes()][:60]}
        if len(rows) > 1:
            return {"error": "article %s exists in more than one code or annex; pass the urn of one" % madde,
                    "error_code": "AMBIGUOUS", "candidates": [_satir(r, snip=False) for r in rows]}
        urn = rows[0]["ref"] + surum
    elif not urn:
        tur = str(args.get("act_type") or "").strip()
        tarih = str(args.get("date") or "").strip()
        numara = str(args.get("number") or "").strip().lower()
        if tur not in nm.URN_TURLERI.values() or not _TARIH.match(tarih) or not _NUMARA.match(numara):
            return {"error": "give urn, code with article, or act_type (%s) with date (YYYY-MM-DD) and number"
                             % ", ".join(sorted(nm.URN_TURLERI.values())), "error_code": "BAD_REQUEST"}
        urn = nm.urn_kur(tur, tarih, numara, madde or None, vigenza or None, bool(args.get("original")))
    elif madde or vigenza or args.get("original"):
        if "~" in urn or "@" in urn or "!" in urn:
            return {"error": "the urn already names an article or a version; leave article, in_force_on and "
                             "original out", "error_code": "BAD_REQUEST"}
        urn = urn + ("~art%s" % madde if madde else "") + surum
    if not nm.urn_dogru(urn):
        return {"error": "not a Normattiva URN: urn:nir:stato:<type>:<yyyy-mm-dd>;<number>[:<annex>][~art<n>]"
                         "[@originale|!vig=yyyy-mm-dd]", "error_code": "BAD_REQUEST"}
    ek = _ek_coz(urn)
    if "urn" in ek:
        notlar.append("The articles of this code sit in an annex of the approving decree; the annex number was "
                      "added: %s" % ek["urn"])
        urn = ek["urn"]
    elif "candidates" in ek:
        return {"error": "the articles of this code sit in an annex of the approving decree, and the URN gives none",
                "error_code": "ANNEX_REQUIRED", "candidates": ek["candidates"], "annexes": ek.get("annexes", []),
                "hint": "Pass the urn of one candidate (it carries ':<annex>', e.g. "
                        "urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043 for Codice civile art. 2043)."}
    baglanti = nm.urn_baglantisi(urn)
    p = nm.urn_parca(urn) or {}
    satir = INDEX.by_ref(urn.split("@", 1)[0].split("!", 1)[0]) if INDEX.ready() else None
    try:
        out = nm.madde_getir(urn)
    except ck.KaynakHatasi as exc:
        if satir is not None and satir["status"] != "rimosso" and not p.get("surum"):
            return _dizinden(satir, baglanti, args, exc, notlar)
        sonuc = ck.hata_sonucu(exc, baglanti)
        sonuc["hint"] = ("Normattiva answers a URN it cannot resolve with HTTP 500. Take the article's urn from "
                         "it_search_articles, or the act's from it_search_acts, instead of composing one. Code "
                         "articles need the annex number (':2' for the Codice civile).")
        return sonuc
    if not out.get("found"):
        if satir is not None and satir["status"] != "rimosso" and not p.get("surum"):
            return _dizinden(satir, baglanti, args, None, notlar)
        out.update(urn=urn, source_url=baglanti, **ck.uc_dil(ck.BULUNAMADI, baglanti, "NOT_FOUND"))
        return out
    parca = ck.parcala(out.pop("text"), args.get("offset") or 0, args.get("max_chars") or 20000)
    m = p.get("madde") or madde
    atif = (satir["citation"] if satir is not None else out["title"] + (", art. %s" % m if m else "")) + (
        " (testo originario)" if "@originale" in urn else (" (vigente al %s)" % vigenza if vigenza else ""))
    out.update(citation=atif, act_title=out.get("title"), urn=urn, source_url=baglanti, licence=nm.LISANS,
               mode="live", notes=[ATIF_NOTU], **parca)
    if satir is not None:
        out["heading"] = it_dizin.meta(satir).get("rubrica", "")
    if notlar:
        out["annex_note"] = notlar[0]
    return out


def _dizinden(satir: Any, baglanti: str, args: Dict[str, Any], exc: Optional[ck.KaynakHatasi],
              notlar: List[str]) -> Dict[str, Any]:
    """The index text when the live text could not be had: its collection date and the UYARI line."""
    m = it_dizin.meta(satir)
    kaynak = INDEX.source(m.get("kaynak") or "codici")
    out: Dict[str, Any] = {"found": True, "mode": "index", "urn": satir["ref"], "citation": satir["citation"],
                           "heading": m.get("rubrica", ""), "code": m.get("codice", ""), "status": satir["status"],
                           "act_last_change": satir["date"], "source_url": baglanti, "licence": nm.LISANS,
                           "notes": [ATIF_NOTU]}
    out.update(kaynak)
    out.update(_yedek_uyari(baglanti, kaynak.get("collection_date", "")))
    if exc is not None:
        out["live_error"] = {"error": exc.mesaj, "error_code": exc.kod}
    out.update(ck.parcala(satir["body"], args.get("offset") or 0, args.get("max_chars") or 20000))
    if notlar:
        out["annex_note"] = notlar[0]
    return out


TOOLS = [
    Tool(
        "search_articles",
        "Find the articles of Italian law that answer a legal question: an article level index of Italy's 40 codes "
        "in force (Codice civile, penale, di procedura civile e penale, del consumo, privacy, processo "
        "amministrativo, crisi d'impresa, contratti pubblici and the others of Normattiva's 'Codici' collection), the "
        "Costituzione, the Statuto dei lavoratori (L. 300/1970), L. 392/1978 (urban leases) and D.lgs. 23/2015 "
        "(dismissal, tutele crescenti), built from Normattiva's official open data (CC BY 4.0). Translate the "
        "question into the Italian terms a statute would use (a heading such as 'Risarcimento per fatto illecito', "
        "'Diritto di recesso', 'Disdetta'), search, read the headings and snippets of the top results, try a "
        "second and a third wording when the first misses, then open the chosen article with it_get_article(urn) "
        "for its full current text. Results are ranked by relevance (heading weighted). Optional code filter: a "
        "name or abbreviation ('codice civile', 'c.p.c.', 'costituzione'). Each result carries match_quality: "
        "'weak' means the question's words occur in the article but its heading does not clearly name the question: "
        "before citing a weak result compare its heading and text with the question; cite it if it answers the "
        "question, otherwise say that no article in the index was found for it and search again in other words. "
        "A 'strong' match is no guarantee of correctness either: compare the article's heading and text with the "
        "question before citing it, and search in the source's own Italian terms (the wording a statute uses, e.g. "
        "'danno non patrimoniale', 'difformita' e vizi dell'opera'), not in a translation. "
        "TR: 'strong' eşleşme doğruluk güvencesi değildir; alıntılamadan önce maddenin başlığını ve metnini soruyla "
        "karşılaştırın, kaynağın kendi İtalyanca terimleriyle arayın. "
        "AZ: 'strong' uyğunluq düzgünlük zəmanəti deyil; sitat gətirməzdən əvvəl maddənin başlığını və mətnini "
        "sualla müqayisə edin, mənbənin öz italyan dilindəki terminləri ilə axtarın. "
        "Read the notes first: for a question whose rule is an EU regulation "
        "(personal data, the GDPR; artificial intelligence) a note names the regulation, its CELEX and its EUR-Lex link "
        "(Arthur does not fetch EU law); for one whose rule is in a frequently needed Italian law outside the index (VAT, D.P.R. 633/1972; "
        "administrative procedure, L. 241/1990; liability of entities, D.lgs. 231/2001; fixed term and other work "
        "contracts, D.lgs. 81/2015) a note names the law and how to open it. EU regulations are not in the index; "
        "other Italian laws are found act by act with it_search_acts.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string",
                          "description": "Italian legal terms, e.g. 'risarcimento danno ingiusto fatto illecito'."},
                "code": {"type": "string", "description": "Optional: one code, e.g. 'codice civile', 'c.p.', "
                                                          "'codice del consumo', 'costituzione'."},
                "limit": {"type": "integer", "default": 5, "description": "1 to 10."},
                "offset": {"type": "integer", "default": 0},
            },
            "required": ["query"],
        },
        _t_search_articles,
    ),
    Tool(
        "search_acts",
        "Search Italian national legislation act by act, live in Normattiva (the official database of the "
        "Istituto Poligrafico e Zecca dello Stato), through its documented Open Data API. For a legal question "
        "about the codes, the Costituzione or labour and lease law use it_search_articles first: this search finds "
        "whole acts, not articles, and returns them in date order (newest first, or oldest first with "
        "order='vecchio'), not by relevance; it matches Italian words anywhere in the text: on 2026-12-07 "
        "'procedimento amministrativo' gave 2179 acts and Law 241/1990 was not on the first page. Use Italian "
        "terms, and to reach a known act give year and act_type_code, or open it directly with it_get_article "
        "(act type, date and number). Each result carries the source's own reference (citation, Gazzetta "
        "Ufficiale number and date, codice redazionale), the permanent Normattiva link and, for laws, decree laws, "
        "legislative decrees and presidential decrees, the URN to pass to it_get_article.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Italian terms, e.g. 'procedimento amministrativo'."},
                "act_type_code": {"type": "string", "enum": sorted(nm.TUR_KODLARI),
                                  "description": "PLE legge, PDL decreto-legge, PLL decreto legislativo, PPR d.P.R., "
                                                 "DCT decreto, PDM decreto ministeriale, PRD regio decreto."},
                "year": {"type": "integer", "description": "Year of the act."},
                "order": {"type": "string", "enum": ["recente", "vecchio"], "default": "recente"},
                "page": {"type": "integer", "default": 1},
                "limit": {"type": "integer", "default": 10, "description": "1 to 20."},
            },
            "required": ["query"],
        },
        _t_search,
    ),
    Tool(
        "get_article",
        "The full text of one article of an Italian act, live from Normattiva: by urn (from it_search_articles or "
        "it_search_acts; code articles carry the annex number, urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043 "
        "is Codice civile art. 2043), by code and article (code='codice civile', article='2043'), or by act_type + "
        "date + number + article. Returns the consolidated text in force today, on in_force_on, or the original "
        "text (original=true), with the article's validity dates, the Gazzetta Ufficiale reference and the "
        "permanent Normattiva link (mode 'live'). A code URN without its annex is completed when the annex is "
        "unambiguous, else the candidates come back. If Normattiva cannot be reached, an indexed article comes from "
        "the index with its collection date and the UYARI line (mode 'index').",
        {
            "type": "object",
            "properties": {
                "urn": {"type": "string", "description": "A Normattiva URN, e.g. from it_search_articles."},
                "code": {"type": "string", "description": "Instead of urn: a code in the index, e.g. 'codice civile', "
                                                          "'c.p.c.', 'costituzione'; with article."},
                "act_type": {"type": "string", "enum": sorted(nm.URN_TURLERI.values()),
                             "description": "Instead of urn: the act type in URN form."},
                "date": {"type": "string", "description": "Instead of urn: date of the act, YYYY-MM-DD."},
                "number": {"type": "string", "description": "Instead of urn: number of the act, e.g. '241'."},
                "article": {"type": "string", "description": "Article number, e.g. '2', '13bis' or '360-bis'."},
                "in_force_on": {"type": "string", "description": "YYYY-MM-DD: the text in force on that date."},
                "original": {"type": "boolean", "description": "The text as originally published."},
                "offset": {"type": "integer", "default": 0},
                "max_chars": {"type": "integer", "default": 20000},
            },
        },
        _t_article,
    ),
]

INSTRUCTIONS = """İtalya mevzuatı, Normattiva'dan (Istituto Poligrafico e Zecca dello Stato), lisans CC BY 4.0: 40 kanunname,
Anayasa, L. 300/1970, L. 392/1978 ve D.lgs. 23/2015 için madde düzeyinde arama dizini (resmî açık veri koleksiyonu);
madde metni canlı API'den.

AKIŞ. Hukuki soruda önce `it_search_articles`: soruyu bir İtalyan kanununun kullanacağı terimlere çevirin (madde
başlığı gibi: "Risarcimento per fatto illecito", "Diritto di recesso", "Disdetta"), ilk sonuçların başlık ve
özetlerini okuyun, ilk ifade ıskalarsa ikinci ve üçüncü bir ifade deneyin. Seçilen maddenin tam ve güncel metni
için `it_get_article(urn=...)`. Kanunname maddelerinin URN'si ekin numarasını taşır (Medeni Kanun m. 2043:
`urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043`); URN'yi aramadan alın, uydurmayın. Dizin dışındaki
kanunlar için `it_search_acts` (işlem düzeyinde, tarih sırası, İtalyanca terim). AB tüzükleri (GDPR gibi) dizinde
yoktur; metinleri EUR-Lex'tedir, Arthur getirmez (T105). `match_quality: strong` da doğruluk güvencesi değildir: alıntılamadan önce maddenin başlığını
ve metnini soruyla karşılaştırın.

ATIF. Cevapta `citation` alanını ve `source_url` bağlantısını aynen yazın; kaynak satırı "Fonte: Normattiva (IPZS),
CC BY 4.0". `mode: index` ise metin canlı değil, koleksiyon tarihlidir: yanıttaki `uyari` satırını aynen yazın.

VERİ ÇEKİLEMEZSE yanıttaki `uyari` satırını aynen yazın; boşluğu hafızadan doldurmayın."""


if __name__ == "__main__":
    run(TOOLS, name="it-normattiva-mcp", version=__version__, instructions=INSTRUCTIONS)
