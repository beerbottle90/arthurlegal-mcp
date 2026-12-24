"""UK case law from the two official sources whose own licence covers this use (T112).

* UK Supreme Court: supremecourt.uk, the Court's own case search and the judgment PDF (Open Government Licence).
* Tribunals: GOV.UK's search API and content API, full text of the decisions (Open Government Licence v3.0):
  Employment Appeal Tribunal, Upper Tribunal (Administrative Appeals; Tax and Chancery), employment tribunals,
  property tribunals.

Not here: the Court of Appeal and the High Court. Their judgments are on Find Case Law (The National Archives), whose
licence keeps building AI services for a separate, free licence. Until that licence is granted this module sends no
request there: it only builds the search address for the reader and says so in every answer.

The Supreme Court's search has no documented API. The page calls a server action whose id changes when the site is
rebuilt; ``_eylem_no`` finds the current id in the page's own scripts when the known one stops working. The search looks
at the case name, the citation and the summary of the issues, not at the judgment text.
"""

from __future__ import annotations

import io
import json
import re
import threading
import urllib.parse
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

import canli_kaynak as ck
from uklaw import UkError, _hatali, kelimeler, ortusme

UKSC = "https://supremecourt.uk"
GOVUK = "https://www.gov.uk"
UKSC_IZINLI = ("supremecourt.uk",)
GOVUK_IZINLI = ("www.gov.uk", "assets.publishing.service.gov.uk")
FCL = "https://caselaw.nationalarchives.gov.uk/search"
LISANS = "Contains public sector information licensed under the Open Government Licence v3.0."

# court -> (GOV.UK document type, name, weight of its decisions)
MAHKEMELER: Dict[str, Tuple[str, str, str]] = {
    "eat": ("employment_appeal_tribunal_decision", "Employment Appeal Tribunal", "appellate, binding on employment tribunals"),
    "utaac": ("utaac_decision", "Upper Tribunal (Administrative Appeals Chamber)", "appellate, binding on the First-tier Tribunal"),
    "uttcc": ("tax_tribunal_decision", "Upper Tribunal (Tax and Chancery Chamber)", "appellate, binding on the First-tier Tribunal"),
    "et": ("employment_tribunal_decision", "Employment Tribunal", "first instance, not binding"),
    "property": ("residential_property_tribunal_decision", "First-tier Tribunal (Property Chamber)", "first instance, not binding"),
}
TUR_MAHKEME = {v[0]: k for k, v in MAHKEMELER.items()}
UST = ("eat", "utaac", "uttcc")                  # what "all" covers beside the Supreme Court
SIRALAR = ("relevance", "newest")
_TARIH = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UKSC_ID = re.compile(r"^(?:https?://(?:www\.)?supremecourt\.uk/cases/)?uksc[/-](\d{4})[/-](\d{1,4})(?:[/-]([a-z]))?/?$", re.I)
_UKSC_ATIF = re.compile(r"\[?(20\d\d)\]?\s*UKSC\s*(\d{1,3})\b", re.I)
_FCL_ATIF = re.compile(r"\[?(\d{4})\]?\s*(EWCA|EWHC|EWCOP|EWFC|UKPC|UKFTT)\b[^\n]{0,40}", re.I)
_GOVUK_ATIF = re.compile(r"\[?(\d{4})\]?\s*(EAT|UKUT)\s*(\d{1,5})\b(?:\s*\(?(AAC|TCC)\)?)?|\b(UKEATS?/\d{4}/\d{2})", re.I)
_GOVUK_YOL = re.compile(r"^(?:https?://www\.gov\.uk)?/?((?:employment-appeal-tribunal-decisions|employment-tribunal-decisions"
                        r"|administrative-appeals-tribunal-decisions|tax-and-chancery-tribunal-decisions"
                        r"|residential-property-tribunal-decisions)/[a-z0-9-]+)/?$")
KAPSAM_DISI = ck.not_({
    "tr": "Court of Appeal ve High Court kararları (ve İskoçya, Kuzey İrlanda mahkemeleri) bu araçta aranmadı. UYARI: veri "
          "çekilemedi, teyidiniz gerekli: {0}",
    "az": "Court of Appeal və High Court qərarları (həmçinin Şotlandiya və Şimali İrlandiya məhkəmələri) bu alətdə "
          "axtarılmadı. XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: {0}",
    "en": "The Court of Appeal and the High Court (and the courts of Scotland and Northern Ireland) were not searched "
          "here. WARNING: data could not be retrieved, please verify: {0}",
}, "KAPSAM_DISI")


def fcl_adresi(sorgu: str) -> str:
    return FCL + "?" + urllib.parse.urlencode({"query": sorgu}) if sorgu else FCL


def kapsam_notu(sorgu: str) -> Dict[str, str]:
    return {k: v.replace("{0}", fcl_adresi(sorgu)) for k, v in KAPSAM_DISI.items()}


# --------------------------------------------------------------------------- #
# UK Supreme Court                                                             #
# --------------------------------------------------------------------------- #
_EYLEM_KILIT = threading.Lock()
_eylem = {"no": "78418354c4842fb65ce2566f8f41051619552ad542"}   # observed 24.12.2026
_EYLEM_DESEN = re.compile(r'createServerReference\)?\(\s*"([0-9a-f]{40,44})"[^)]{0,160}?"updateCases"')
_SUZGEC_BOS = {"startDate": "", "endDate": ""}


def _eylem_no() -> str:
    """The current id of the search action, read from the page's own scripts (the page's own chunk is among the last)."""
    sayfa = ck.metin_al("GET", UKSC + "/cases", izinli=UKSC_IZINLI, kabul="text/html")
    betikler: List[str] = []
    for b in re.findall(r"/_next/static/chunks/[\w.~-]+\.js", sayfa):
        if b not in betikler:
            betikler.append(b)
    for b in list(reversed(betikler))[:20]:
        m = _EYLEM_DESEN.search(ck.metin_al("GET", UKSC + b, izinli=UKSC_IZINLI, kabul="*/*"))
        if m:
            return m.group(1)
    raise UkError("UPSTREAM_ERROR", "supremecourt.uk changed its case search; the search action was not found",
                  UKSC + "/cases")


def _uksc_istek(sorgu: str, bas: str, son: str, sira: str, sayfa: int = 1) -> Tuple[int, List[Dict[str, Any]]]:
    suzgec = {"caseStatus": ["Judgment given"], "dateOfIssue": {"options": [], "date": _SUZGEC_BOS},
              "permissionToAppealDecision": {"options": [], "date": _SUZGEC_BOS}, "hearingDate": _SUZGEC_BOS,
              "judgmentDate": {"startDate": bas, "endDate": son}, "areaOfLaw": [], "jurisdiction": []}
    govde = json.dumps([suzgec, sayfa, sorgu, sira], ensure_ascii=False)

    def gonder(no: str) -> str:
        return ck.metin_al("POST", UKSC + "/cases", izinli=UKSC_IZINLI, govde=govde, kabul="text/x-component",
                           basliklar={"Next-Action": no, "Content-Type": "text/plain;charset=UTF-8"})

    no = _eylem["no"]
    try:
        ham = gonder(no)
        veri = _uksc_coz(ham)
    except ck.KaynakHatasi as exc:
        # an unknown action id: 404, or the page itself instead of the action's answer
        if exc.kod != "NOT_FOUND" and exc.durum != 200:
            raise
        with _EYLEM_KILIT:
            if _eylem["no"] == no:
                _eylem["no"] = _eylem_no()
        veri = _uksc_coz(gonder(_eylem["no"]))
    return ck.tam_sayi((veri.get("pagination") or {}).get("total"), 0, 0, 10 ** 6), veri.get("caseData") or []


def _uksc_coz(ham: str) -> Dict[str, Any]:
    """The action's answer: numbered lines, long strings on their own ``N:T<hex length>,`` rows, referred to as ``$N``."""
    veri = ham.encode("utf-8")
    satir: Dict[str, Any] = {}
    i = 0
    while i < len(veri):
        m = re.compile(rb"([0-9a-f]+):").match(veri, i)
        if not m:
            i = veri.find(b"\n", i) + 1 or len(veri)
            continue
        ad, i = m.group(1).decode(), m.end()
        t = re.compile(rb"T([0-9a-f]+),").match(veri, i)
        if t:
            bitis = t.end() + int(t.group(1), 16)
            satir[ad] = veri[t.end():bitis].decode("utf-8", "replace")
            i = bitis
            continue
        bitis = veri.find(b"\n", i)
        bitis = len(veri) if bitis < 0 else bitis
        try:
            satir[ad] = json.loads(veri[i:bitis].decode("utf-8", "replace"))
        except ValueError:
            pass                                   # module and hint rows
        i = bitis + 1

    def ac(d: Any) -> Any:
        if isinstance(d, str) and re.match(r"^\$[0-9a-f]+$", d):
            return satir.get(d[1:], d)
        if isinstance(d, list):
            return [ac(x) for x in d]
        if isinstance(d, dict):
            return {k: ac(v) for k, v in d.items()}
        return d

    for d in satir.values():
        if isinstance(d, dict) and "caseData" in d:
            return ac(d)
    raise UkError("UPSTREAM_ERROR", "supremecourt.uk did not answer the case search in the expected form",
                  UKSC + "/cases", 200)


def _uksc_satir(c: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(c.get("caseId") or "")
    konu = " ".join(str(c.get("issues") or "").split())
    return {
        "court": "uksc", "court_name": "UK Supreme Court", "weight": "binding on all lower courts",
        "case_id": kimlik, "citation": c.get("neutralCitationListing") or "", "title": c.get("caseName") or "",
        "area_of_law": c.get("areaOfLaw") or "",
        "issues": "" if konu.lower() == "see judgment" else konu[:1200],
        "source_url": "%s/cases/%s" % (UKSC, kimlik.lower().replace("/", "-")),
    }


def _uksc_atifla(atif: str) -> List[Dict[str, Any]]:
    """The cases that carry exactly this citation. The site matches the beginning, so "[2021] UKSC 5" also brings 50 to 58
    and the page holds 15 rows: read on, oldest first (small numbers come early), until the citation itself appears."""
    okunan = 0
    for sayfa in range(1, 9):
        toplam, ham = _uksc_istek(atif, "", "", "judgmentDateOldest", sayfa)
        satirlar = [s for s in map(_uksc_satir, ham)
                    if re.search(re.escape(atif) + r"(?!\d)", " ".join(s["citation"].split()))]
        okunan += len(ham)
        if satirlar or not ham or okunan >= toplam:
            return satirlar
    return []


def uksc_ara(sorgu: str, bas: str = "", son: str = "", sira: str = "relevance",
             limit: int = 10) -> Tuple[List[Dict[str, Any]], str, int]:
    """The site matches the text as one phrase; without a hit the most telling words are tried one by one."""
    duz = " ".join(sorgu.replace('"', " ").split())
    m = _UKSC_ATIF.search(duz)
    if m:
        satirlar = _uksc_atifla("[%s] UKSC %d" % (m.group(1), int(m.group(2))))
        if satirlar:
            return satirlar[:limit], "citation", len(satirlar)
    toplam, ham = _uksc_istek(duz, bas, son, "judgmentDateNewest")
    if ham:
        return [_uksc_satir(c) for c in ham[:limit]], "phrase", toplam
    aranan = kelimeler(duz)
    if len(aranan) < 2:
        return [], "phrase", 0
    bulunan: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
    for k in sorted(aranan, key=lambda x: -len(x))[:3]:
        for c in _uksc_istek(k, bas, son, "judgmentDateNewest")[1]:
            bulunan.setdefault(str(c.get("caseId")), c)
    esik = 0.6 if len(aranan) > 2 else 1.0
    puanli = [(ortusme(aranan, "%s %s %s" % (c.get("caseName"), c.get("areaOfLaw"), c.get("issues"))), c)
              for c in bulunan.values()]
    puanli = [p for p in puanli if p[0] >= esik]
    puanli.sort(key=lambda p: -p[0])
    return [_uksc_satir(c) for _, c in puanli[:limit]], "words", len(puanli)


# --------------------------------------------------------------------------- #
# GOV.UK tribunals                                                             #
# --------------------------------------------------------------------------- #
_ALANLAR = "title,link,format,description,tribunal_decision_decision_date"


def govuk_ara(sorgu: str, mahkemeler: Tuple[str, ...], bas: str = "", son: str = "", sira: str = "relevance",
              limit: int = 10, start: int = 0) -> Tuple[List[Dict[str, Any]], int]:
    alan: List[Tuple[str, str]] = [("q", sorgu), ("count", str(limit)), ("start", str(start)), ("fields", _ALANLAR)]
    alan += [("filter_format", MAHKEMELER[m][0]) for m in mahkemeler]
    if bas or son:
        alan.append(("filter_tribunal_decision_decision_date",
                     ",".join(x for x in ("from:" + bas if bas else "", "to:" + son if son else "") if x)))
    if sira == "newest":
        alan.append(("order", "-tribunal_decision_decision_date"))
    veri = ck.json_al("GET", GOVUK + "/api/search.json?" + urllib.parse.urlencode(alan), izinli=GOVUK_IZINLI)
    out = []
    for r in veri.get("results") or []:
        kod = TUR_MAHKEME.get(r.get("format") or r.get("document_type") or "", "")
        baslik = " ".join(str(r.get("title") or "").split())
        out.append({
            "court": kod, "court_name": MAHKEMELER[kod][1] if kod else "", "weight": MAHKEMELER[kod][2] if kod else "",
            "case_id": str(r.get("link") or "").strip("/"), "citation": _atif(baslik), "title": baslik,
            "date": str(r.get("tribunal_decision_decision_date") or "")[:10] or None,
            "source_url": GOVUK + str(r.get("link") or ""),
        })
    return out, ck.tam_sayi(veri.get("total"), 0, 0, 10 ** 9)


def _atif(baslik: str) -> str:
    """The reference as the title writes it (neutral citation or appeal number); empty when there is none."""
    m = re.search(r"\[\d{4}\]\s*(?:EAT|UKUT)\s*\d+(?:\s*\((?:AAC|TCC)\))?", baslik)
    if m:
        return " ".join(m.group(0).split())
    m = re.search(r":\s*([A-Z0-9][^:]*\d{2,}/[^:]*)$", baslik)
    return m.group(1).strip() if m else ""


# --------------------------------------------------------------------------- #
# Search                                                                       #
# --------------------------------------------------------------------------- #
def ara(query: str, court: str = "all", date_from: str = "", date_to: str = "", sort: str = "relevance",
        limit: Any = 10, start: Any = 0) -> Dict[str, Any]:
    query = " ".join((query or "").split())
    court = (court or "all").lower()
    limit, start = ck.tam_sayi(limit, 10, 1, 30), ck.tam_sayi(start, 0, 0, 5000)
    if not query:
        raise _hatali("give query: English legal terms, a party name or a neutral citation")
    if court not in ("all", "uksc") + tuple(MAHKEMELER):
        raise _hatali("court is one of: all, uksc, " + ", ".join(MAHKEMELER))
    if sort not in SIRALAR:
        raise _hatali("sort is relevance or newest")
    for d in (date_from, date_to):
        if d and not _TARIH.match(d):
            raise _hatali("date_from and date_to are YYYY-MM-DD")
    out: Dict[str, Any] = {"query": query, "court": court}
    bloklar: List[List[Dict[str, Any]]] = []
    hatalar: List[Dict[str, Any]] = []
    if court in ("all", "uksc") and not start:
        try:
            satirlar, nasil, toplam = uksc_ara(query, date_from, date_to, sort, limit if court == "uksc" else min(5, limit))
            out["uksc"] = {"match": nasil, "total": toplam,
                           "searches": "case name, citation and summary of the issues, not the judgment text"}
            bloklar.append(satirlar)
        except ck.KaynakHatasi as exc:
            hatalar.append(dict(ck.hata_sonucu(exc, UKSC + "/cases"), court="uksc"))
    if court != "uksc":
        try:
            satirlar, toplam = govuk_ara(query, UST if court == "all" else (court,), date_from, date_to, sort,
                                         limit, start)
            out["tribunals"] = {"courts": list(UST) if court == "all" else [court], "total": toplam,
                                "searches": "full text of the decisions, ranked by GOV.UK; the total counts any word"}
            bloklar.append(satirlar)
        except ck.KaynakHatasi as exc:
            hatalar.append(dict(ck.hata_sonucu(exc, GOVUK + "/employment-appeal-tribunal-decisions"),
                                court="tribunals"))
    if court in ("all", "uksc") and out.get("uksc", {}).get("total") == 0:
        out["uksc"]["hint"] = ("no hit in names and issues does not mean the Court has not decided the point: search a "
                               "party name of the leading case (e.g. Makdessi) or read its citation with get_decision")
    if hatalar and not bloklar:
        return dict(hatalar[0], query=query, not_covered=kapsam_notu(query))
    sonuclar = [r for b in bloklar for r in b][:limit]       # the Supreme Court first: it binds the others
    out.update(returned=len(sonuclar), results=sonuclar, not_covered=kapsam_notu(query), licence=LISANS)
    if hatalar:                                              # one source failed: say so, do not look complete
        out["errors"] = hatalar
        out["uyarilar"] = [u for h in hatalar for u in h["uyarilar"]]
        out["uyari"] = " ".join(u["tr"] for u in out["uyarilar"])
    return out


# --------------------------------------------------------------------------- #
# One decision                                                                 #
# --------------------------------------------------------------------------- #
_PDF_KILIT = threading.Lock()
_PDF: "OrderedDict[str, str]" = OrderedDict()                # address -> text; a judgment is read in several parts
PDF_EN_COK = 6
PDF_SAYFA = 600
KISA_METIN = 6000                                            # shorter page texts are checked against the decision's file


_PDFIUM_KILIT = threading.Lock()                             # PDFium is not thread safe


def _pdf_sayfalari(veri: bytes) -> List[str]:
    """Page texts. PDFium first: a 123 page judgment takes 0.3 s; pypdf needed 107 s for it on the server's shared CPU
    (24.12.2026), longer than a client waits. pypdf stays as the fallback where PDFium is not installed."""
    try:
        import pypdfium2
    except ImportError:
        import pypdf
        return [s.extract_text() or "" for s in pypdf.PdfReader(io.BytesIO(veri)).pages[:PDF_SAYFA]]
    with _PDFIUM_KILIT:
        belge = pypdfium2.PdfDocument(veri)
        try:
            out = []
            for i in range(min(len(belge), PDF_SAYFA)):
                sayfa = belge[i]
                metin = sayfa.get_textpage()
                out.append(metin.get_text_range().replace("\r\n", "\n").replace("\ufffe", "-"))
                metin.close()
                sayfa.close()
            return out
        finally:
            belge.close()


def _pdf_metni(url: str, izinli: Tuple[str, ...]) -> str:
    with _PDF_KILIT:
        if url in _PDF:
            _PDF.move_to_end(url)
            return _PDF[url]
    _, _, veri = ck.istek("GET", url, izinli=izinli, kabul="application/pdf", zaman_asimi=60.0,
                          en_cok_bayt=24 * 1024 * 1024)
    try:
        sayfalar = _pdf_sayfalari(veri)
    except ImportError:
        raise UkError("UPSTREAM_ERROR", "this server cannot read PDF files (pypdfium2 or pypdf is missing)", url) from None
    except Exception as exc:  # noqa: BLE001 - the PDF readers raise many kinds; the reader gets the link instead
        raise UkError("UPSTREAM_ERROR", "the PDF could not be read (%s)" % type(exc).__name__, url) from None
    metin = "\n\n".join("[page %d]\n%s" % (i + 1, "\n".join(" ".join(x.split()) for x in s.split("\n") if x.strip()))
                        for i, s in enumerate(sayfalar) if s.strip())
    if len(re.findall(r"[A-Za-z]{3,}", metin)) < 50:
        raise UkError("UPSTREAM_ERROR", "the PDF has no readable text (scanned)", url)
    with _PDF_KILIT:
        _PDF[url] = metin
        while len(_PDF) > PDF_EN_COK:
            _PDF.popitem(last=False)
    return metin


def _gecisler(metin: str, find: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(re.escape(find), metin, re.I):
        out.append({"offset": max(0, m.start() - 200),
                    "context": " ".join(metin[max(0, m.start() - 150):m.end() + 250].split())})
        if len(out) == 10:
            break
    return out


def _bitir(out: Dict[str, Any], metin: str, find: str, offset: Any, max_chars: Any) -> Dict[str, Any]:
    out["licence"] = LISANS
    if find:
        out["find"] = find
        out["passages"] = _gecisler(metin, find)
    out.update(ck.parcala(metin, offset, max_chars))
    return out


def karar(case: str, find: str = "", offset: Any = 0, max_chars: Any = 20000) -> Dict[str, Any]:
    case = " ".join((case or "").split())
    if not case:
        raise _hatali("give case: case_id from search_caselaw, or a neutral citation such as [2015] UKSC 67")
    m = _GOVUK_YOL.match(case)
    if m:
        return _govuk_karar(m.group(1), find, offset, max_chars)
    m = _UKSC_ID.match(case)
    if m:
        no = "uksc-%s-%04d%s" % (m.group(1), int(m.group(2)), "-" + m.group(3).lower() if m.group(3) else "")
        return _uksc_karar(no, find, offset, max_chars)
    m = _UKSC_ATIF.search(case)
    if m:
        atif = "[%s] UKSC %d" % (m.group(1), int(m.group(2)))
        satirlar = _uksc_atifla(atif)
        if not satirlar:
            raise UkError("NOT_FOUND", "the case search of supremecourt.uk does not list the citation %s; the judgment may "
                          "still exist: search a party name with search_caselaw" % atif, UKSC + "/cases")
        out = _uksc_karar(satirlar[0]["source_url"].rsplit("/", 1)[1], find, offset, max_chars)
        if len(satirlar) > 1:
            out["same_judgment_as"] = [{"case_id": s["case_id"], "title": s["title"]} for s in satirlar[1:]]
        return out
    m = _FCL_ATIF.search(case)
    if m:
        return {"found": False, "case": case, "error_code": "NOT_COVERED",
                "error": "judgments of this court are on Find Case Law, which this tool does not read",
                "source_url": fcl_adresi(case), "not_covered": kapsam_notu(case),
                **ck.uc_dil(ck.UYARI, fcl_adresi(case), "VERI_CEKILEMEDI")}
    m = _GOVUK_ATIF.search(case)
    if m:
        parca = m.group(5) or "[%s] %s %d" % (m.group(1), m.group(2).upper(), int(m.group(3)))
        # GOV.UK writes the same number as 121, 0121 or 00121, and its phrase search does not equate them.
        yazimlar = [parca]
        if m.group(2) and m.group(2).upper() == "UKUT":
            yazimlar += ["[%s] UKUT %s" % (m.group(1), m.group(3).lstrip("0").zfill(n)) for n in (5, 4)]
        satirlar: List[Dict[str, Any]] = []
        for y in dict.fromkeys(yazimlar):
            satirlar = [s for s in govuk_ara('"%s"' % y, UST, limit=10)[0] if _ayni_atif(parca, s["title"])
                        and (not m.group(4) or m.group(4).upper() in s["title"].upper())]
            if satirlar:
                break
        if not satirlar:
            raise UkError("NOT_FOUND", "GOV.UK has no decision with the reference " + parca,
                          GOVUK + "/search/all?" + urllib.parse.urlencode({"keywords": parca}))
        return _govuk_karar(satirlar[0]["case_id"], find, offset, max_chars)
    raise _hatali("case is a case_id from search_caselaw (UKSC/2013/0280 or employment-appeal-tribunal-decisions/...) "
                  "or a neutral citation ([2015] UKSC 67, [2024] EAT 19, [2016] UKUT 121 (TCC))")


def _ayni_atif(parca: str, baslik: str) -> bool:
    m = re.match(r"\[(\d{4})\] (EAT|UKUT) (\d+)$", parca)
    if not m:
        return parca.lower() in re.sub(r"\s*/\s*", "/", baslik.lower())
    return bool(re.search(r"\[?%s\]?\s*%s\s*0*%s\b" % m.groups(), baslik, re.I))


def _uksc_karar(no: str, find: str, offset: Any, max_chars: Any) -> Dict[str, Any]:
    adres = "%s/cases/%s" % (UKSC, no)
    sayfa = ck.metin_al("GET", adres, izinli=UKSC_IZINLI, kabul="text/html")
    duz = re.sub(r"\s+", " ", ck.html_metne(sayfa))
    baslik = re.search(r"<title>(.*?)</title>", sayfa, re.S)
    ad = ck.html_metne(baslik.group(1)).rsplit(" - UK Supreme Court", 1)[0].strip() if baslik else no
    atif = re.search(r"Neutral citation\s*(\[\d{4}\] UKSC \d+)", duz)
    tarih = re.search(r"Judgment date\s*(\d{1,2} [A-Z][a-z]+ \d{4})", duz)
    pdfler = list(OrderedDict.fromkeys(re.findall(r"https://supremecourt\.uk/uploads/[\w.-]+\.pdf", sayfa)))
    out: Dict[str, Any] = {
        "court": "uksc", "court_name": "UK Supreme Court", "weight": "binding on all lower courts",
        "case_id": no.upper().replace("-", "/"), "title": ad, "citation": atif.group(1) if atif else "",
        "judgment_date": tarih.group(1) if tarih else None, "source_url": adres,
    }
    ozet = next((p for p in pdfler if "press_summary" in p), None)
    if ozet:
        out["press_summary_url"] = ozet
    hukum = next((p for p in pdfler if "judgment" in p and "press_summary" not in p), None)
    if hukum is None:
        return dict(out, found=False, error_code="NOT_FOUND",
                    error="the case page has no judgment file (the judgment may not have been given)",
                    **ck.uc_dil(ck.UYARI, adres, "VERI_CEKILEMEDI"))
    out.update(found=True, text_from=hukum)
    return _bitir(out, _pdf_metni(hukum, UKSC_IZINLI), find, offset, max_chars)


def _govuk_karar(yol: str, find: str, offset: Any, max_chars: Any) -> Dict[str, Any]:
    veri = ck.json_al("GET", GOVUK + "/api/content/" + yol, izinli=GOVUK_IZINLI)
    if not isinstance(veri, dict) or veri.get("base_path") != "/" + yol:
        raise UkError("NOT_FOUND", "GOV.UK has no decision at this address", GOVUK + "/" + yol)
    ayrinti = veri.get("details") or {}
    kunye = ayrinti.get("metadata") or {}
    kod = TUR_MAHKEME.get(veri.get("document_type") or "", "")
    baslik = " ".join(str(veri.get("title") or "").split())
    ekler = [a.get("url") for a in ayrinti.get("attachments") or [] if str(a.get("url") or "").lower().endswith(".pdf")]
    out: Dict[str, Any] = {
        "found": True, "court": kod, "court_name": MAHKEMELER[kod][1] if kod else "",
        "weight": MAHKEMELER[kod][2] if kod else "", "case_id": yol, "title": baslik, "citation": _atif(baslik),
        "judgment_date": str(kunye.get("tribunal_decision_decision_date") or "")[:10] or None,
        "source_url": GOVUK + "/" + yol, "documents": ekler[:10],
    }
    if (veri.get("withdrawn_notice") or {}).get("explanation"):
        out["withdrawn"] = ck.html_metne(veri["withdrawn_notice"]["explanation"])[:500]
    metin = str(kunye.get("hidden_indexable_content") or "")
    metin = re.sub(r"[ \t\xa0]+", " ", metin.replace("\r", ""))
    metin = re.sub(r" ?\n ?", "\n", metin)
    metin = re.sub(r"\n{3,}", "\n\n", metin).strip()
    izinli = [e for e in ekler if urllib.parse.urlsplit(e).hostname in GOVUK_IZINLI]
    if len(metin) >= KISA_METIN or (len(metin) >= 500 and not izinli):
        out["text_from"] = "the text GOV.UK publishes with the decision"
    elif len(metin) >= 500:
        # The page text is sometimes only the head of the decision ([2024] UKUT 60 (AAC)): the file decides.
        out["text_from"] = "the text GOV.UK publishes with the decision"
        try:
            dosya = _pdf_metni(izinli[0], GOVUK_IZINLI)
            if len(dosya) > len(metin):
                out["text_from"], metin = izinli[0], dosya
        except ck.KaynakHatasi:
            out["note"] = "the page text is short and the decision's file could not be read; the text may be only a part"
    elif ekler:
        if not izinli:
            raise UkError("UPSTREAM_ERROR", "the decision's file is on a host this tool does not read", out["source_url"])
        out["text_from"] = izinli[0]
        metin = _pdf_metni(izinli[0], GOVUK_IZINLI)
        if len(izinli) > 1:
            out["note"] = "the decision has %d files; the text is the first one, the others are in documents" % len(izinli)
    elif not metin:
        return dict(out, found=False, error_code="NOT_FOUND", error="GOV.UK publishes no text for this decision",
                    **ck.uc_dil(ck.UYARI, out["source_url"], "VERI_CEKILEMEDI"))
    return _bitir(out, metin, find, offset, max_chars)
