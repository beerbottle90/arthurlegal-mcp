"""legislation.gov.uk, read live: search with the question, section level, official text with pending amendments (T112).

What went wrong before (T105, 10.12.2026): the search looked at titles, across every type at once, so the Act a
question was about came after its statutory instruments. Now:

* the text of primary legislation is searched first (exact phrase, then pairs
  of words, then all words) and its titles beside it;
* inside the best Acts the site itself says which sections contain the words (``/contents?text=`` marks them with
  ``MatchText``), so a hit is a section, not an Act;
* one section document carries its own list of amendments not yet applied to the text; they are filtered to the
  section and returned with it, so a text that is behind the law says so.

Quirks of the source, all observed live on 24.12.2026:

* a ``year=`` query parameter is accepted and silently ignored; the year goes in the path;
* results have no relevance sort; the order is the site's own;
* a section document repeats the Act's whole metadata, so the text is read from the provision's own element;
* ``RestrictEndDate`` on a contents row is the end of an older version, not a repeal (UCTA 1977 s 2 carries one and is
  in force), so only the provision's own document says whether it is in force;
* a provision can stand in one document more than once, one version per extent; all of them are returned;
* Acts before 1963 have regnal years in their address (``ukpga/Geo6/11-12/38``), so an item is identified by its
  address, never by year and number alone.

Every request goes through ``canli_kaynak`` (rate limits, one request in flight, no redirect followed).
"""

from __future__ import annotations

import datetime as _dt
import re
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

import canli_kaynak as ck

BASE = "https://www.legislation.gov.uk"
IZINLI = ("www.legislation.gov.uk",)
LISANS = "Contains public sector information licensed under the Open Government Licence v3.0."

ATOM = "{http://www.w3.org/2005/Atom}"
OS = "{http://a9.com/-/spec/opensearch/1.1/}"
LEG = "{http://www.legislation.gov.uk/namespaces/legislation}"
UKM = "{http://www.legislation.gov.uk/namespaces/metadata}"
DC = "{http://purl.org/dc/elements/1.1/}"
DCT = "{http://purl.org/dc/terms/}"

TYPES = {
    "primary": "all primary legislation (Acts)",
    "secondary": "all secondary legislation (statutory instruments)",
    "ukpga": "UK Public General Acts",
    "asp": "Acts of the Scottish Parliament",
    "asc": "Acts of Senedd Cymru",
    "anaw": "Acts of the National Assembly for Wales",
    "nia": "Acts of the Northern Ireland Assembly",
    "uksi": "UK Statutory Instruments",
    "ssi": "Scottish Statutory Instruments",
    "wsi": "Wales Statutory Instruments",
    "nisr": "Northern Ireland Statutory Rules",
    "eur": "assimilated (retained) EU Regulations",
}
# Names lawyers use for an item whose title on the site is different.
TAKMA_AD = {
    "uk gdpr": "eur/2016/679",
    "gdpr": "eur/2016/679",
    "general data protection regulation": "eur/2016/679",
}
# The contents of at most this many Acts are read per search. Three was one too few: for "unfair dismissal" the 1978 Act
# (consolidated into the Employment Rights Act 1996, though its title does not say "repealed") took the last place.
MAX_ACT = 4

_DURAK = frozenset("""a an and any are as at be been but by can could did do does for from had has have how i if in into
is it its may must my no not of on or our shall should so such than that the their them then there these they this to
under upon was were what when where which who whom whose will with would you your uk english england law act acts section
sections s""".split())
_KIMLIK = re.compile(r"^(?:https?://www\.legislation\.gov\.uk/)?(?:id/)?"
                     r"((?:ukpga|asp|asc|anaw|nia|uksi|ssi|wsi|nisr|eur|ukla|apni|mnia|aep|aosp|apgb|aip|eudn)"
                     r"/(?:[A-Za-z0-9]+(?:and\d+)?(?:-[A-Za-z0-9]+)*/)?[0-9A-Za-z-]+/[0-9]+)(?=/|$)")
_AD_YIL = re.compile(r"((?:[A-Z][\w'’-]*|\([^()]{1,60}\)|&|and|of|the|for|in|to|etc\.?|,)"
                     r"(?:[ ,]+(?:[A-Z][\w'’-]*|\([^()]{1,60}\)|&|and|of|the|for|in|to|etc\.?)){0,14}"
                     r"[ ,]+(?:Act|Measure|Regulations?|Order|Rules)(?: \([^()]{1,60}\))?) (\d{4})\b")
_TARIH = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_PARCA_TUR = {
    "s": "section", "ss": "section", "sec": "section", "section": "section", "sections": "section",
    "reg": "regulation", "regs": "regulation", "regulation": "regulation",
    "art": "article", "arts": "article", "article": "article", "rule": "rule", "r": "rule",
    "sch": "schedule", "sched": "schedule", "schedule": "schedule", "part": "part",
    "para": "paragraph", "paragraph": "paragraph",
}
_KISA = {"section": "s", "regulation": "reg", "article": "art", "rule": "r", "schedule": "Sch", "part": "Pt",
         "paragraph": "para"}


class UkError(ck.KaynakHatasi):
    """A request the caller has to change (``BAD_REQUEST``) or a record the source does not have (``NOT_FOUND``)."""


def _hatali(mesaj: str, kod: str = "BAD_REQUEST", url: str = BASE + "/") -> UkError:
    return UkError(kod, mesaj, url)


def bugun() -> str:
    """Today in London (GMT; the summer hour does not matter for a date of a statute)."""
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d")


# --------------------------------------------------------------------------- #
# Requests                                                                     #
# --------------------------------------------------------------------------- #
def _xml(yol: str) -> ET.Element:
    url = BASE + "/" + yol.lstrip("/")
    _, _, veri = ck.istek("GET", url, izinli=IZINLI, kabul="application/xml, application/atom+xml",
                          zaman_asimi=60.0, en_cok_bayt=24 * 1024 * 1024)
    try:
        kok = ET.fromstring(veri)
    except ET.ParseError:
        raise UkError("UPSTREAM_ERROR", "legislation.gov.uk returned something that is not XML", url) from None
    if kok.tag.lower().endswith("html"):      # a web page instead of data must not read as an empty result
        raise UkError("UPSTREAM_ERROR", "legislation.gov.uk returned a web page instead of data", url)
    return kok


def _ilk_surum(kimlik: str) -> str:
    """The name of an item's first version in its address: enacted (Acts), adopted (EU), made (instruments)."""
    tur = kimlik.split("/")[0]
    return "made" if tur in ("uksi", "ssi", "wsi", "nisr") else "adopted" if tur in ("eur", "eudn") else "enacted"


def _belge(kimlik: str, parca: str, as_of: str = "", sorgu: str = "") -> ET.Element:
    """A document of an item. The site redirects (307) an item it holds only as enacted or made; the redirect is not
    followed, the first version is asked for by its own address."""
    son = "/data.xml" + ("?" + urllib.parse.urlencode({"text": sorgu}) if sorgu else "")
    try:
        return _xml("%s/%s%s%s" % (kimlik, parca, "/" + as_of if as_of else "", son))
    except ck.KaynakHatasi as exc:
        if exc.durum not in (301, 302, 303, 307, 308):
            raise
    return _xml("%s/%s/%s%s" % (kimlik, parca, _ilk_surum(kimlik), son))


def _temiz(metin: Optional[str]) -> str:
    return re.sub(r"\s+", " ", metin or "").strip()


def _yol(adres: str) -> str:
    """``http://www.legislation.gov.uk/id/ukpga/1996/18/section/98`` -> ``ukpga/1996/18/section/98``."""
    yol = urllib.parse.urlsplit(adres or "").path.strip("/")
    return yol[3:] if yol.startswith("id/") else yol


# --------------------------------------------------------------------------- #
# Words                                                                        #
# --------------------------------------------------------------------------- #
def kelimeler(metin: str) -> List[str]:
    """The words that carry the question, in order, without repeats."""
    out: List[str] = []
    for k in re.findall(r"[A-Za-z0-9][A-Za-z0-9'’-]*", metin or ""):
        k = k.strip("'’-").lower()
        if len(k) > 1 and k not in _DURAK and k not in out:
            out.append(k)
    return out


def _kok(k: str) -> str:
    """A light stem, only to compare words with headings ("dismissed" and "dismissal")."""
    for ek in ("ations", "ation", "ingly", "ments", "ment", "ings", "ing", "als", "al", "ies", "ied", "ed", "ly", "es",
               "s", "y", "e"):
        if k.endswith(ek) and len(k) - len(ek) >= 4:
            return k[:-len(ek)]
    return k


def ortusme(aranan: List[str], metin: str) -> float:
    """Share of the searched words that stand in ``metin`` (0 to 1)."""
    if not aranan:
        return 0.0
    var = {_kok(k) for k in kelimeler(metin)}
    return sum(1 for k in aranan if _kok(k) in var) / len(aranan)


# --------------------------------------------------------------------------- #
# Items                                                                        #
# --------------------------------------------------------------------------- #
def _kayit(e: ET.Element) -> Dict[str, Any]:
    baslik = _temiz(e.findtext(ATOM + "title"))
    yil = e.find(UKM + "Year")
    kimlik = _yol(e.findtext(ATOM + "id") or "")
    return {
        "title": baslik,
        "legislation_id": kimlik,
        "type": kimlik.split("/")[0],
        "year": yil.get("Value", "") if yil is not None else "",
        "long_title": _temiz(e.findtext(ATOM + "summary"))[:400],
        "repealed": bool(re.search(r"\((?:repealed|revoked)", baslik, re.I)),
        "source_url": BASE + "/" + kimlik,
    }


def _besleme(tur: str, yil: str = "", **alan: str) -> Tuple[Optional[int], List[Dict[str, Any]]]:
    yol = "%s%s/data.feed?%s" % (tur, "/" + yil if yil else "", urllib.parse.urlencode(alan))
    kok = _xml(yol)
    ham = kok.findtext(OS + "totalResults")      # the site leaves the count out of a large result set
    toplam = int(ham) if (ham or "").isdigit() else None
    return toplam, [_kayit(e) for e in kok.findall(ATOM + "entry")]


def _sade(ad: str) -> str:
    ad = re.sub(r"\((?:repealed|revoked)[^)]*\)", "", ad or "", flags=re.I).lower().replace("’", "'")
    ad = re.sub(r"[^a-z0-9' ]+", " ", ad)
    return re.sub(r"^the ", "", re.sub(r"\s+", " ", ad).strip())


def bul(act: str) -> Dict[str, Any]:
    """The item a name or address points to. ``Employment Rights Act 1996``, ``ukpga/1996/18`` or ``UK GDPR``."""
    act = _temiz(act)
    if not act:
        raise _hatali("give act: a short title with its year, or a legislation_id such as ukpga/1996/18")
    m = _KIMLIK.match(act)
    if m:
        return {"legislation_id": m.group(1), "title": "", "type": m.group(1).split("/")[0]}
    if _sade(act) in TAKMA_AD:
        kimlik = TAKMA_AD[_sade(act)]
        return {"legislation_id": kimlik, "title": "UK GDPR", "type": "eur"}
    m = re.search(r"\b(1[2-9]\d\d|20\d\d)\b", act)
    yil = m.group(1) if m else ""
    ad = _temiz(re.sub(r"\b%s\b" % yil, " ", act)) if yil else act
    turler = ["all"]
    if re.search(r"\bAct\b", act, re.I):
        turler = ["primary"]
    elif re.search(r"\b(?:Regulations?|Order|Rules)\b", act, re.I):
        turler = ["secondary"]
    _, kayitlar = _besleme(turler[0], yil, title=ad)
    tam = [k for k in kayitlar if _sade(k["title"]) == _sade(act)]
    if tam:
        return next((k for k in tam if not k["repealed"]), tam[0])
    adaylar = [k["title"] for k in kayitlar if ortusme(kelimeler(ad), k["title"]) == 1.0]
    if len(adaylar) == 1:
        return next(k for k in kayitlar if k["title"] == adaylar[0])
    raise UkError("NOT_FOUND", "no item with exactly this title: %r. %s" % (
        act, ("Close titles: " + "; ".join((adaylar or [k["title"] for k in kayitlar])[:6]))
        if kayitlar else "Check the short title and its year."),
        BASE + "/search?" + urllib.parse.urlencode({"title": act}))


# --------------------------------------------------------------------------- #
# Contents                                                                     #
# --------------------------------------------------------------------------- #
def _ilk_hal(kok: ET.Element) -> bool:
    """The site holds only the first version of this item: it may have been amended or repealed since."""
    return any(e.get("Value") == "final" for e in kok.iter(UKM + "DocumentStatus"))


def _icindekiler(kimlik: str, metin: str = "") -> Tuple[str, List[Dict[str, Any]]]:
    """Provisions of an item, one row each, old versions folded; ``match`` when the site marked it for ``metin``."""
    kok = _belge(kimlik, "contents", sorgu=metin)
    ad = ""
    for n in kok.iter(DC + "title"):
        ad = _temiz(n.text)
        break
    satir: Dict[str, Dict[str, Any]] = {}

    def gez(dugum: ET.Element, ustler: List[str]) -> None:
        for c in dugum:
            etiket = c.tag.rpartition("}")[2]
            if not etiket.startswith("Contents") or etiket in ("ContentsNumber", "ContentsTitle"):
                continue
            no = _temiz("".join(c.find(LEG + "ContentsNumber").itertext())) \
                if c.find(LEG + "ContentsNumber") is not None else ""
            baslik = _temiz("".join(c.find(LEG + "ContentsTitle").itertext())) \
                if c.find(LEG + "ContentsTitle") is not None else ""
            adres = _yol(c.get("IdURI") or c.get("DocumentURI") or "")
            if etiket in ("ContentsItem", "ContentsSchedule") and adres.startswith(kimlik + "/"):
                s = satir.setdefault(adres, {"provision": adres[len(kimlik) + 1:], "number": no, "heading": baslik,
                                             "under": " > ".join(u for u in ustler if u), "match": False})
                s["match"] = s["match"] or c.get("MatchText") == "true"
                if c.get("Status") == "Repealed":     # marked in few Acts only: its absence says nothing
                    s["repealed"] = True
                if baslik and not re.search(r"[A-Za-z]", s["heading"]):
                    s.update(number=no or s["number"], heading=baslik)
            gez(c, ustler + [_temiz("%s %s" % (no, baslik))] if etiket != "ContentsItem" else ustler)

    for c in kok.iter(LEG + "Contents"):
        gez(c, [])
        break
    if _ilk_hal(kok):
        for s in satir.values():
            s["text_status"] = "first version only, may have been amended or repealed since"
    return ad, list(satir.values())


def icindekiler(act: str, query: str = "", limit: int = 200) -> Dict[str, Any]:
    oge = bul(act)
    kimlik = oge["legislation_id"]
    aranan = kelimeler(query)
    ad, satirlar = _icindekiler(kimlik, '"%s"' % _temiz(query).replace('"', "") if query else "")
    nasil = "phrase"
    if query and not any(s["match"] for s in satirlar) and len(aranan) > 1:
        ad, satirlar = _icindekiler(kimlik, " ".join(aranan))
        nasil = "all words"
    secilen = [s for s in satirlar if s["match"]] if query else satirlar
    return {
        "title": ad or oge["title"], "legislation_id": kimlik, "source_url": "%s/%s/contents" % (BASE, kimlik),
        **({"query": query, "match": nasil} if query else {}),
        "total": len(secilen), "returned": min(len(secilen), limit),
        "provisions": [{k: v for k, v in s.items() if k != "match"} for s in secilen[:limit]],
        "licence": LISANS,
    }


# --------------------------------------------------------------------------- #
# Search                                                                       #
# --------------------------------------------------------------------------- #
def ara(query: str, act: str = "", tur: str = "primary", yil: str = "", limit: int = 10) -> Dict[str, Any]:
    query = _temiz(query)
    tur = (tur or "primary").lower()
    if tur not in TYPES:
        raise _hatali("type is one of: " + ", ".join(TYPES))
    if yil and not re.match(r"^\d{4}$", yil):
        raise _hatali("year is one year, e.g. 1996")
    m = None if act else _AD_YIL.search(query)
    if m:                                       # the question names the statute: search inside it
        act = _temiz(m.group(0))
        act = re.sub(r"^(?:(?:the|of|in|under|and|for|to)\s+)+", "", act, flags=re.I)
        query = _temiz(query.replace(act, " "))
    aranan = kelimeler(query)
    if not aranan and not act:
        raise _hatali("give query: the words the statute itself uses, in English")

    denenen: List[str] = []
    if act:
        oge = bul(act)
        ogeler = [dict(oge, _puan=1.0)]
        nasil, toplam_ = "inside the named act", 1
    else:
        ogeler, nasil, toplam_ = _oge_ara(query, aranan, tur, yil, denenen)

    sonuclar: List[Dict[str, Any]] = []
    okunan: List[str] = []
    okunamayan: List[Dict[str, Any]] = []
    ifade = (query if '"' in query else '"%s"' % query) if query else ""
    for oge in ogeler[:MAX_ACT]:
        kimlik = oge["legislation_id"]
        try:
            ad, satirlar = _icindekiler(kimlik, oge.get("_metin", ifade))
        except ck.KaynakHatasi as exc:           # one Act that cannot be read must not hide the others
            if act or exc.kod == "UPSTREAM_RATE_LIMIT":
                raise
            okunamayan.append({"legislation_id": kimlik, "title": oge["title"], "error": exc.mesaj[:200],
                               "source_url": "%s/%s" % (BASE, kimlik)})
            continue
        if act and len(aranan) > 1 and '"' not in query and not any(s["match"] for s in satirlar):
            ad, satirlar = _icindekiler(kimlik, " ".join(aranan))
            nasil = "inside the named act, all words"
        okunan.append(kimlik)
        for s in satirlar:
            baslikta = ortusme(aranan, s["heading"])
            ustunde = ortusme(aranan, s["under"])
            # A heading that answers the words counts even where the exact phrase is not in the text.
            if not s["match"] and baslikta < 0.5:
                continue
            if not aranan:
                continue
            puan = oge["_puan"] + (0.6 if s["match"] else 0.0) + 1.0 * baslikta + 0.4 * ustunde \
                - (0.3 if s["provision"].startswith("schedule") else 0.0) - (0.5 if s.get("text_status") else 0.0) \
                - (2.0 if s.get("repealed") else 0.0)
            sonuclar.append({"title": ad or oge["title"], "legislation_id": kimlik, "provision": s["provision"],
                             "number": s["number"], "heading": s["heading"], "under": s["under"],
                             "text_match": s["match"], **{k: s[k] for k in ("repealed", "text_status") if k in s},
                             "source_url": "%s/%s/%s" % (BASE, kimlik, s["provision"]), "_puan": puan})
    if okunamayan and not okunan:
        raise UkError("UPSTREAM_ERROR", "none of the Acts found could be read: " + okunamayan[0]["error"],
                      okunamayan[0]["source_url"])
    sonuclar.sort(key=lambda r: -r["_puan"])     # stable: statute order among equals
    if not aranan and ogeler:                    # only a statute was named: point to it and its contents
        sonuclar = []
    out = {
        "query": query, **({"act": act} if act else {"type": tur, "type_label": TYPES[tur]}),
        **({"year": yil} if yil else {}),
        "match": nasil, "acts_found": toplam_ if toplam_ is not None else "many", "acts_read": okunan,
        "returned": min(len(sonuclar), limit),
        "results": [{k: v for k, v in r.items() if k != "_puan"} for r in sonuclar[:limit]],
        "other_acts": [{k: o[k] for k in ("title", "legislation_id", "repealed", "source_url") if k in o}
                       for o in ogeler[MAX_ACT:MAX_ACT + 12]],
        "source_url": BASE + "/search?" + urllib.parse.urlencode({"text": query or act}),
        "licence": LISANS,
    }
    if okunamayan:
        out["acts_not_read"] = okunamayan
        out.update(ck.uc_dil(ck.UYARI, okunamayan[0]["source_url"], "VERI_CEKILEMEDI"))
    if denenen:
        out["steps"] = denenen
    if not sonuclar and ogeler:
        out["note"] = ("The acts were found but no section carries the words. Read the table of contents "
                       "(get_contents) of: " + "; ".join("%s (%s)" % (o.get("title") or o["legislation_id"],
                                                                   o["legislation_id"]) for o in ogeler[:3]))
    return out


def _basamaklar(query: str, aranan: List[str]) -> List[Tuple[str, str, Dict[str, str], float]]:
    """(name, words for the contents, feed parameters, weight), strongest first.

    Measured 24.12.2026: the site ANDs quoted phrases, and "statutory interest" "late payment" brings the 1998 Act
    first; the same four words unquoted bring the longest Acts (Companies Act, Finance Acts). So pairs of neighbouring
    words are tried before loose words, and the title search runs beside the text search."""
    if '"' in query:                            # the caller quoted the phrases already
        return [("quoted phrases", query, {"text": query}, 1.0)]
    ifade = '"%s"' % query
    out = [("phrase", ifade, {"text": ifade}, 1.0)]
    if len(aranan) >= 1:
        out.append(("title", ifade, {"title": " ".join(aranan)}, 1.0))
    if len(aranan) >= 3:
        ciftler = ['"%s"' % " ".join(aranan[i:i + 2]) if i + 1 < len(aranan) else aranan[i]
                   for i in range(0, len(aranan), 2)]
        out.append(("word pairs", " ".join(ciftler), {"text": " ".join(ciftler)}, 0.9))
    if len(aranan) >= 2:
        out.append(("all words", " ".join(aranan), {"text": " ".join(aranan)}, 0.6))
    return out


def _oge_ara(query: str, aranan: List[str], tur: str, yil: str,
             denenen: List[str]) -> Tuple[List[Dict[str, Any]], str, Optional[int]]:
    """Items for the question, best first. The ladder stops when it has at least three items not repealed."""
    ogeler: Dict[str, Dict[str, Any]] = {}
    toplamlar: Dict[str, Optional[int]] = {}
    for ad, metin, alan, agirlik in _basamaklar(query, aranan):
        toplam, bulunan = _besleme(tur, yil, **alan)
        denenen.append(ad)
        toplamlar[ad] = toplam
        for i, o in enumerate(bulunan):
            o.update(_puan=agirlik - 0.04 * i, _metin=metin, found_by=ad)
            onceki = ogeler.setdefault(o["legislation_id"], o)
            if onceki is not o:
                onceki["_puan"] = max(onceki["_puan"], o["_puan"]) + 0.3      # found twice, by text and by title
        if sum(1 for o in ogeler.values() if not o["repealed"]) >= 3:
            break
    for o in ogeler.values():
        o["_puan"] += 1.0 * ortusme(aranan, o["title"]) + 0.4 * ortusme(aranan, o["long_title"])
        if o["repealed"]:
            o["_puan"] -= 2.0
        if re.match(r"(?i)an act (?:of the scottish parliament )?to (?:further )?amend\b", o["long_title"]) \
                or "(amendment)" in o["title"].lower():
            o["_puan"] -= 0.8                   # the amended Act carries the consolidated text
        if re.search(r"\((?:Northern Ireland|Scotland)\)", o["title"]) and not re.search(r"(?i)scot|ireland", query):
            o["_puan"] -= 0.3                   # the same rule for one part of the UK, beside the general Act
    sirali = sorted(ogeler.values(), key=lambda o: -o["_puan"])
    nasil = sirali[0]["found_by"] if sirali else "none"
    return sirali, nasil, toplamlar.get(nasil)


# --------------------------------------------------------------------------- #
# One provision                                                                #
# --------------------------------------------------------------------------- #
def parca_yolu(kimlik: str, provision: str) -> List[str]:
    """``s 98``, ``98(4)``, ``reg 4``, ``Sch 1 para 3`` -> the addresses to try, most likely first."""
    p = _temiz(provision).strip(" .").replace("§", "s ")
    p = re.sub(r"\([^)]*\)", "", p)              # a subsection is read with its section
    if re.match(r"^[a-z]+(?:/[0-9A-Za-z-]+)+$", p):
        return [p]
    parcalar = re.findall(r"([A-Za-z]+)\.?\s*([0-9]+[A-Za-z0-9]*)|([0-9]+[A-Za-z0-9]*)", p)
    yol: List[str] = []
    ciplak = ""
    for ad, no, tek in parcalar:
        if tek:
            ciplak = ciplak or tek
            continue
        tur = _PARCA_TUR.get(ad.lower())
        if tur is None:
            raise _hatali("provision looks like 's 98', 'reg 4', 'art 6', 'Sch 1' or 'Sch 1 para 3'")
        yol.append("%s/%s" % (tur, no))
    if yol:
        return ["/".join(yol)]
    if not ciplak:
        if re.match(r"(?i)^(the )?sch(ed(ule)?)?$", p):
            return ["schedule"]
        raise _hatali("provision looks like 's 98', 'reg 4', 'art 6', 'Sch 1' or 'Sch 1 para 3'")
    tur = kimlik.split("/")[0]
    if tur == "eur":
        return ["article/" + ciplak]
    if tur in ("uksi", "ssi", "wsi", "nisr"):
        return ["regulation/" + ciplak, "article/" + ciplak, "rule/" + ciplak]
    return ["section/" + ciplak]


_ATLA = {"CommentaryRef", "Commentaries", "Versions", "Resources", "FootnoteRef", "MarginNoteRef"}
_BOLUM = re.compile(r"^P([2-7])$")


def _metin(dugum: ET.Element) -> str:
    """A provision as lines: ``(1) ...``, indented ``(a) ...``; editorial markers left out."""
    parca: List[str] = []

    def yaz(n: ET.Element) -> None:
        ad = n.tag.rpartition("}")[2]
        if ad in _ATLA:
            return
        m = _BOLUM.match(ad)
        if m:
            parca.append("\n" + "  " * (int(m.group(1)) - 2))
        elif ad in ("P1", "P1group", "Schedule", "Part", "Chapter", "Pblock", "PsubBlock", "BlockAmendment", "tr", "P",
                    "ListItem", "Tabular", "ScheduleBody", "BlockText"):
            parca.append("\n")
        if ad == "Pnumber":
            no = _temiz("".join(t for t in _govde(n)))
            if no:
                alt = m_ust[-1] if m_ust else "P1"
                parca.append("%s " % no if alt == "P1" else "(%s) " % no.strip("()."))
            return
        if n.text:
            parca.append(re.sub(r"\s+", " ", n.text))
        for c in n:
            m_ust.append(c.tag.rpartition("}")[2] if c.tag.rpartition("}")[2] != "Pnumber" else ad)
            yaz(c)
            m_ust.pop()
            if c.tail:
                parca.append(re.sub(r"\s+", " ", c.tail))
        if ad in ("Title", "Number", "Text", "td", "th"):
            parca.append(" " if ad != "Title" else "\n")

    m_ust: List[str] = []

    def _govde(n: ET.Element) -> List[str]:
        out = [n.text or ""]
        for c in n:
            if c.tag.rpartition("}")[2] not in _ATLA:
                out += _govde(c)
            out.append(c.tail or "")
        return out

    yaz(dugum)
    t = "".join(parca)
    satir = [re.sub(r"(?<=\S) +", " ", s).rstrip() for s in t.split("\n")]
    t = "\n".join(s for s in satir if s.strip()).strip()
    return re.sub(r"([“‘(]) +", r"\1", re.sub(r" +([”)])", r"\1", t))


def _bekleyen(kok: ET.Element, kimlik: str, parca: str, ustler: List[str]) -> Tuple[List[Dict[str, Any]], int]:
    """Amendments not yet applied to this provision's text, and how many the whole item has."""
    hedef = parca.replace("/", "-")
    ust = {u[len(kimlik) + 1:].replace("/", "-") for u in ustler if u.startswith(kimlik + "/")}
    bugun_, out, toplam = bugun(), [], 0
    for e in kok.iter(UKM + "UnappliedEffect"):
        toplam += 1
        refs = set()
        kutu = e.find(UKM + "AffectedProvisions")
        for s in (kutu.iter() if kutu is not None else ()):
            for alan in ("Ref", "FoundRef", "StartRef", "EndRef"):
                if s.get(alan):
                    refs.add(s.get(alan))
        if not any(r == hedef or r.startswith(hedef + "-") or r in ust for r in refs):
            continue
        tarihler = [(t.get("Date") or "", t.get("Prospective") == "true") for t in e.iter(UKM + "InForce")]
        yururluk = sorted(t for t, _ in tarihler if t)
        out.append({
            "effect": e.get("Type", ""), "affects": e.get("AffectedProvisions", ""),
            "by": _temiz("%s, %s" % (e.findtext(UKM + "AffectingTitle") or _yol(e.get("AffectingURI", "")),
                                     e.get("AffectingProvisions", ""))).strip(", "),
            "in_force": yururluk[0] if yururluk else None,
            "status": ("in force, not yet in this text" if yururluk and yururluk[0] <= bugun_ else
                       "not in force yet" if yururluk or any(p for _, p in tarihler) else "date not stated"),
            "source_url": BASE + "/" + _yol(e.get("AffectingURI", "")),
        })
    return out, toplam


def hukum(act: str, provision: str, as_of: str = "", offset: Any = 0, max_chars: Any = 20000) -> Dict[str, Any]:
    if as_of and not _TARIH.match(as_of):
        raise _hatali("as_of is YYYY-MM-DD")
    oge = bul(act)
    kimlik = oge["legislation_id"]
    kok, parca = None, ""
    adaylar = parca_yolu(kimlik, provision)
    for i, parca in enumerate(adaylar):
        try:
            kok = _belge(kimlik, urllib.parse.quote(parca, safe="/"), as_of)
            break
        except ck.KaynakHatasi as exc:
            if exc.kod != "NOT_FOUND" or i == len(adaylar) - 1:
                raise UkError(exc.kod, "%s has no %s%s" % (kimlik, parca, " on " + as_of if as_of else "")
                              if exc.kod == "NOT_FOUND" else exc.mesaj, "%s/%s" % (BASE, kimlik), exc.durum) from None
    assert kok is not None
    ata = {c: n for n in kok.iter() for c in n}
    hedef = kimlik + "/" + parca
    dugumler = [n for n in kok.iter() if n.tag.startswith(LEG) and _yol(n.get("IdURI") or "").lower() == hedef.lower()
                and not n.tag.startswith(LEG + "Contents")]
    if not dugumler:
        raise UkError("UPSTREAM_ERROR", "the document came without the text of %s" % parca, BASE + "/" + hedef)

    def kutula(d: ET.Element) -> ET.Element:
        """A section's heading and its version dates sit on the group around it."""
        g = ata.get(d)
        return g if g is not None and g.tag == LEG + "P1group" and len(g.findall(LEG + "P1")) == 1 else d

    dugum = dugumler[0]
    kutu = kutula(dugum)
    baslik = kutu.find(LEG + "Title")
    if baslik is None and kutu.find(LEG + "TitleBlock") is not None:
        baslik = kutu.find(LEG + "TitleBlock").find(LEG + "Title")
    ustler, n = [], kutu
    while n in ata:
        n = ata[n]
        if n.get("IdURI"):
            ustler.append(_yol(n.get("IdURI")))
    metin = _metin(kutu)
    if len(dugumler) > 1:                       # one version per extent, or a prospective one beside the current
        metin = "\n\n".join("[Version: %s]\n%s" % (", ".join(x for x in (
            _oznitelik(d, kutula(d), "RestrictExtent"), _oznitelik(d, kutula(d), "Status"),
            "from " + _oznitelik(d, kutula(d), "RestrictStartDate") if _oznitelik(d, kutula(d), "RestrictStartDate")
            else "") if x) or "not stated", _metin(kutula(d))) for d in dugumler)
    ad = next((_temiz(t.text) for t in kok.iter(DC + "title")), oge["title"])
    surum = _oznitelik(dugum, kutu, "RestrictStartDate") or None
    bitis = _oznitelik(dugum, kutu, "RestrictEndDate")
    kapsam = _oznitelik(dugum, kutu, "RestrictExtent") or None
    durum = _oznitelik(dugum, kutu, "Status")
    belge = next((e.get("Value", "") for e in kok.iter(UKM + "DocumentStatus")), "")
    bekleyen, toplam = _bekleyen(kok, kimlik, parca, ustler)
    gecerli = as_of or bugun()
    bos = not re.search(r"[A-Za-z]{3}", re.sub(r"(?m)^.*\n?", "", metin, count=1) or metin)
    yururlukte: Optional[bool] = not (bitis and bitis <= gecerli) and durum != "Prospective" and not bos
    if yururlukte and _ilk_hal(kok):
        yururlukte = None                       # the site does not say; e.g. the repealed Companies Act 1948
    atif = "%s, %s" % (ad, _atif(parca))
    out: Dict[str, Any] = {
        "found": True, "title": ad, "legislation_id": kimlik, "provision": parca,
        "heading": _temiz("".join(t for t in baslik.itertext())) if baslik is not None else "",
        "citation": atif,
        "text_as_of": gecerli, "version_from": surum, "in_force": yururlukte,
        "extent": kapsam, "versions_in_text": len(dugumler), "document_status": belge,
        "amendments_not_in_text": bekleyen, "unapplied_in_whole_item": toplam,
        "source_url": BASE + "/" + hedef + ("/" + as_of if as_of else ""),
        "licence": LISANS,
    }
    if _ilk_hal(kok):
        out["document_status_note"] = ("first version only (as enacted, made or adopted): the site applies no later "
                                       "amendment to this text; check for changes before quoting it as current")
    out.update(ck.parcala(metin, offset, max_chars))
    uyarilar = []
    isleyen = [b for b in bekleyen if b["status"] != "not in force yet"]
    if isleyen and not as_of:
        uyarilar.append(_uyari("ISLENMEMIS_DEGISIKLIK", len(isleyen), out["source_url"]))
    yakin = sorted(b["in_force"] for b in bekleyen if b["in_force"] and b["in_force"] > gecerli)
    if yakin and not as_of:
        uyarilar.append(_uyari("ILERI_TARIHLI_DEGISIKLIK", len(yakin), out["source_url"], yakin[0]))
    if yururlukte is None:
        uyarilar.append(_uyari("YALNIZ_ILK_METIN", 0, out["source_url"]))
    if yururlukte is False:
        uyarilar.append(_uyari("YURURLUKTE_DEGIL", 0, out["source_url"]))
    if uyarilar:
        out["uyarilar"] = uyarilar
        out["uyari"] = " ".join(u["tr"] for u in uyarilar)
    return out


def _oznitelik(dugum: ET.Element, kutu: ET.Element, ad: str) -> str:
    return dugum.get(ad) or kutu.get(ad) or ""


def _atif(parca: str) -> str:
    p = parca.split("/")
    return " ".join("%s %s" % (_KISA.get(p[i], p[i]), p[i + 1]) for i in range(0, len(p) - 1, 2)) or parca


def _uyari(kod: str, n: int, url: str, tarih: str = "") -> Dict[str, str]:
    metin = {
        "ISLENMEMIS_DEGISIKLIK": {
            "tr": "UYARI: bu hükümde metne henüz işlenmemiş %d değişiklik var (amendments_not_in_text); güncel hali "
                  "teyit ediniz: %s" % (n, url),
            "az": "XƏBƏRDARLIQ: bu müddəada mətnə hələ işlənməmiş %d dəyişiklik var (amendments_not_in_text); güncəl "
                  "halını təsdiq edin: %s" % (n, url),
            "en": "WARNING: %d amendment(s) to this provision are not yet in the text (amendments_not_in_text); check "
                  "the current state: %s" % (n, url)},
        "ILERI_TARIHLI_DEGISIKLIK": {
            "tr": "NOT: bu hükümde ileri tarihli %d değişiklik var, ilki %s tarihinde yürürlüğe girer "
                  "(amendments_not_in_text): %s" % (n, tarih, url),
            "az": "QEYD: bu müddəada gələcək tarixli %d dəyişiklik var, birincisi %s tarixində qüvvəyə minir "
                  "(amendments_not_in_text): %s" % (n, tarih, url),
            "en": "NOTE: %d change(s) to this provision are dated in the future, the first takes effect on %s "
                  "(amendments_not_in_text): %s" % (n, tarih, url)},
        "YALNIZ_ILK_METIN": {
            "tr": "UYARI: sitede bu düzenlemenin yalnız ilk yayımlanan hâli var; sonradan değişmiş ya da yürürlükten "
                  "kalkmış olabilir, teyidiniz gerekli: %s" % url,
            "az": "XƏBƏRDARLIQ: saytda bu aktın yalnız ilk dərc olunmuş halı var; sonradan dəyişmiş və ya qüvvədən "
                  "düşmüş ola bilər, təsdiqiniz lazımdır: %s" % url,
            "en": "WARNING: the site holds only the first version of this item; it may have been amended or repealed "
                  "since, please verify: %s" % url},
        "YURURLUKTE_DEGIL": {
            "tr": "UYARI: bu hüküm bu tarihte yürürlükte görünmüyor (mülga, henüz yürürlüğe girmemiş ya da metni "
                  "kaldırılmış): %s" % url,
            "az": "XƏBƏRDARLIQ: bu müddəa bu tarixdə qüvvədə görünmür (ləğv edilib, hələ qüvvəyə minməyib və ya mətni "
                  "çıxarılıb): %s" % url,
            "en": "WARNING: this provision does not appear to be in force on this date (repealed, prospective or "
                  "omitted): %s" % url},
    }[kod]
    return ck.not_(metin, kod)
