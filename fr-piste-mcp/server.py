#!/usr/bin/env python3
"""fr-piste-mcp: French law from official sources. Stdlib only.

    python server.py                                 # stdio
    python server.py --transport http --port 8096    # http://127.0.0.1:8096/mcp

The aggregator loads it under the fr_ prefix. Two official sources:

    Légifrance API (DILA)        codes and articles, Conseil constitutionnel   live, needs PISTE
    DILA open data (LEGI, CONSTIT) the same two funds as bulk dumps            index, no account
    Judilibre API (Cour de cass.) Cour de cassation, cours d'appel, tribunaux judiciaires,
                                  tribunaux de commerce, conseils de prud'hommes  live, needs PISTE

Codes and Conseil constitutionnel (T092, A115). With PISTE credentials the four tools ask Légifrance live;
without them, or when the live call fails, they answer from the DILA open data index (fr_dila.py) with the
date of the dump, the licence line and the Légifrance link of every article or decision. Without either the
tools answer with the UYARI line; nothing is guessed.

Judicial decisions stay live only: Judilibre needs PISTE, and the bulk dumps of the Cour de cassation (CASS)
and of the administrative courts (JADE) are not indexed here (size; see README).

Judges and court clerks. Reusing their identity data to evaluate, analyse,
compare or predict their professional practice is a criminal offence in France
(Code de l'organisation judiciaire L111-13; Code de justice administrative L10).
So no tool takes a judge as a parameter, and decisions are returned through a
whitelist that leaves out the fields naming them (Légifrance `president`,
`rapporteur`, `avocatGl`, `commissaire`; Judilibre `legacy`). The decision text
itself is returned as published (Judilibre: pseudonymised by the Cour de cassation).
"""

from __future__ import annotations

import datetime
import html
import json
import os
import re
from typing import Any, Dict, List, Optional

import fr_dila
import piste
from mcpcore import McpError, Tool, run

__version__ = piste.__version__

HERE = os.path.dirname(os.path.abspath(__file__))
_api = piste.Piste()
_index = fr_dila.Index()

WARN_LF = "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.legifrance.gouv.fr/"
WARN_JL = "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.courdecassation.fr/recherche-judilibre"
CONSEIL_ETAT = {
    "search": "https://www.conseil-etat.fr/arianeweb/",
    "open_data": "https://opendata.justice-administrative.fr/",
    "note": "Conseil d'État and administrative courts: no live API is used here yet. Give the lawyer "
            "these official links (ArianeWeb search; open data of the administrative courts).",
}
LICENCE_LF = ("Source: DILA, Légifrance (API Légifrance), Licence Ouverte (Etalab); retrieved %s. Not an official "
              "publication: the authentic text is the one published in the Journal officiel.")
LICENCE_JL = ("Source: Cour de cassation, Judilibre open data, Licence Ouverte (Etalab); last update %s. "
              "Pseudonymised by the Cour de cassation; not changed here.")

# Légifrance filter names used below. The Swagger (2.4.2) documents the filter shape
# (FiltreDTO: facette, valeurs, singleDate, dates) but not the list of facet names: that
# list is a spreadsheet on legifrance.gouv.fr behind a bot check, not read. These names
# are confirmed on the first live call once the PISTE application exists (T041 r2).
FACET_CODE = "NOM_CODE"
FACET_DATE_VERSION = "DATE_VERSION"
FACET_DATE_DECISION = "DATE_DECISION"

TTL_LF = 24 * 3600
TTL_JL = 72 * 3600   # Judilibre CGU §V: refresh what is kept, 72 hours or less recommended
PAGE_CHARS = 20000

JUDGE_FIELDS = ("president", "rapporteur", "avocatGl", "commissaire", "avocats")

# The 75 codes in force: LEGITEXT id and title, from the DILA LEGI archive
# (Freemium_legi_global_20261108, Licence Ouverte), so a code name resolves without a call.
try:
    with open(os.path.join(HERE, "codes.json"), encoding="utf-8") as fh:
        CODES: Dict[str, str] = json.load(fh)
except (OSError, ValueError):
    CODES = {}

INSTRUCTIONS = """Fransız hukuku, resmî kaynaktan: kanunnameler ve Anayasa Konseyi kararları DILA'nın (Légifrance'ı yayımlayan kurum) açık veri dökümünden kurulan dizinden ya da PISTE yapılandırılmışsa Légifrance API'sinden canlı.<JUDILIBRE_GIRIS>

NE ZAMAN. Kanunname maddesi: get_article(code="Code civil", num="1240"). Kanunnamelerde
konu araması: search_codes. Anayasa Konseyi (Conseil constitutionnel): search_constit,
get_constit_decision.<JUDILIBRE_NE_ZAMAN>

DİZİN. Cevapta "mode": "index" varsa metin DILA dökümündendir: `dump_date` (döküm tarihi) ve
`source_line` satırını (tr, az, en) kullanıcının dilinde cevaba yazın, atıfla birlikte `url`
(Légifrance) bağlantısını verin. Dizin yalnız bugün yürürlükte olan madde sürümlerini taşır;
geçmiş bir tarihteki sürüm sorulursa dönen `as_of_note` satırını aynen yazın. `warning_stale`
varsa onu da aynen yazın.
Dizin anahtar sözcükle ve ilgiye göre sıralar: kanunname belliyse search_codes'a `code` verin
(ör. "légitime défense" için Code pénal), yoksa aynı sözcüğü taşıyan başka kanunnamenin kısa
maddeleri öne geçebilir.

DANIŞTAY. Conseil d'État ve idare mahkemeleri burada canlı aranmaz: kullanıcıya ArianeWeb
(https://www.conseil-etat.fr/arianeweb/) ve idari yargı açık verisi
(https://opendata.justice-administrative.fr/) bağlantısını verin.

ATIF. Her sonuçta `citation`, `url` ve `licence` alanı vardır; birebir kullanın. Légifrance
metni resmî yayın değildir, resmî metin Journal officiel'dedir.<JUDILIBRE_ATIF>

HÂKİMLER. Fransız hukuku hâkim ve zabıt kâtibi kimliğinin uygulamalarını değerlendirmek,
karşılaştırmak ya da öngörmek için kullanılmasını suç sayar (COJ L111-13, CJA L10). Hâkim adına
göre arama, gruplama ya da analiz yapmayın; araçlar bu alanları zaten döndürmez.

ÇEKİLEMEZSE. Araç "configured": false ya da hata dönerse cevabı ezberden yazmayın; dönen
`warning` satırını ("UYARI: veri çekilemedi, teyidiniz gerekli: ...") aynen yazın."""

# T099 (A137): the Judilibre tools need the PISTE credentials. Without them the gateway does not list
# search_case_law and get_case_decision, so the instructions name them only when the credentials exist.
# Without them a question on French judicial decisions gets the official Judilibre page, not a tool.
_JUDILIBRE = {
    "<JUDILIBRE_GIRIS>": " Yargı kararları Judilibre API'sinden (Cour de cassation) canlı.",
    "<JUDILIBRE_NE_ZAMAN>": (" Yargıtay (Cour de cassation), istinaf (cours d'appel), ilk derece\n"
                             "(tribunaux judiciaires), ticaret ve iş mahkemeleri: search_case_law, get_case_decision.\n"
                             "Yargı kararları dizinde yoktur, yalnız canlıdır."),
    "<JUDILIBRE_ATIF>": (" Judilibre kararında mahkeme,\ndaire, yer ve tarih ile \"Cour de cassation açık verisi, "
                         "son güncelleme\" satırı yazılır."),
}
_JUDILIBRE_YOK = {
    "<JUDILIBRE_GIRIS>": (" Yargı kararları (Cour de cassation ve öteki yargı mahkemeleri) bu sunucuda okunmuyor: "
                          "kullanıcıya Judilibre arama sayfasını (https://www.courdecassation.fr/recherche-judilibre) "
                          "verin, kararı ezberden yazmayın."),
    "<JUDILIBRE_NE_ZAMAN>": "",
    "<JUDILIBRE_ATIF>": "",
}
for _yer, _metin in (_JUDILIBRE if _api.configured else _JUDILIBRE_YOK).items():
    INSTRUCTIONS = INSTRUCTIONS.replace(_yer, _metin)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _today() -> str:
    return datetime.date.today().isoformat()


def _date(value: Any) -> str:
    """Légifrance dates come as epoch milliseconds or ISO strings; 2999 means open ended."""
    if value in (None, ""):
        return ""
    s = str(value)
    if re.fullmatch(r"-?\d{9,}", s):
        d = datetime.datetime.fromtimestamp(int(s) / 1000, tz=datetime.timezone.utc).date().isoformat()
    else:
        d = s[:10]
    return "" if d.startswith("2999") else d


def _plain(text: str) -> str:
    text = re.sub(r"<br\s*/?>|</p>", "\n", text or "", flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


def _fold(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def resolve_code(name: str) -> Optional[Dict[str, str]]:
    """'Code civil', 'civil', 'code du travail', or a LEGITEXT id -> {id, title}."""
    name = (name or "").strip()
    if re.fullmatch(r"LEGITEXT\d{12}", name):
        return {"id": name, "title": CODES.get(name, "")}
    want = _fold(name)
    if not want:
        return None
    if not want.startswith("code"):
        want = "code " + want
    exact = [k for k, t in CODES.items() if _fold(t) == want]
    if exact:
        return {"id": exact[0], "title": CODES[exact[0]]}
    # "code commerce" for "Code de commerce": compare without the small words
    small = lambda s: " ".join(w for w in _fold(s).split() if w not in ("de", "du", "des", "la", "l", "le", "d"))  # noqa: E731
    loose = [k for k, t in CODES.items() if small(t) == small(want)]
    if len(loose) == 1:
        return {"id": loose[0], "title": CODES[loose[0]]}
    return None


def _code_candidates(name: str, limit: int = 8) -> List[Dict[str, str]]:
    words = [w for w in _fold(name).split() if w not in ("code", "de", "du", "des", "la", "le", "l", "d")]
    hits = [(k, t) for k, t in CODES.items() if words and all(w in _fold(t) for w in words)]
    return [{"id": k, "title": t} for k, t in sorted(hits, key=lambda x: x[1])[:limit]]


def _not_configured(warning: str) -> Dict[str, Any]:
    return {"configured": False,
            "error": "The French live sources (PISTE: Légifrance, Judilibre) are not configured on this "
                     "server yet. Do not answer from memory.",
            "warning": warning}


def _fail(exc: Exception, warning: str) -> Dict[str, Any]:
    if isinstance(exc, piste.NotConfigured):
        return _not_configured(warning)
    return {"error": str(exc), "warning": warning}


def _article_url(article_id: str) -> str:
    return fr_dila.article_url(article_id)


def _code_url(code_id: str) -> str:
    return "https://www.legifrance.gouv.fr/codes/texte_lc/%s" % code_id


# --------------------------------------------------------------------------- #
# DILA open data index (no PISTE account): answers carry mode "index", the dump
# date, the licence and a TR AZ EN source line (fr_dila.Index.source).
# --------------------------------------------------------------------------- #
def _use_index(exc: Optional[Exception] = None) -> bool:
    """The index answers when PISTE is not configured, or when the live call failed for a reason that is not
    the lawyer's question (quota, outage, refused application). A ready index is required either way."""
    return _index.ready()


def _not_ready(warning: str) -> Dict[str, Any]:
    out = _not_configured(warning)
    out["index"] = {"ready": False, "warning": fr_dila.NOT_READY}
    return out


def _live_note(exc: Optional[Exception]) -> Dict[str, Any]:
    if exc is None or isinstance(exc, piste.NotConfigured):
        return {}
    return {"live_error": str(exc)[:300],
            "live_note": "The live Légifrance call failed; this answer comes from the DILA open data index."}


def _row_article(r: Any, text_chars: int = 600) -> Dict[str, Any]:
    m = fr_dila.meta(r)
    return {"code": m.get("code") or CODES.get(r["court"], ""), "code_id": r["court"],
            "section": fr_dila.section(r), "article": m.get("num", ""), "article_id": r["ref"],
            "legal_status": r["status"], "in_force_from": r["date"], "in_force_until": m.get("fin", ""),
            "excerpt": (r["snip"] if "snip" in r.keys() else (r["body"] or ""))[:text_chars],
            "citation": r["citation"], "url": r["url"]}


def _idx_search_codes(query: str, code: Optional[Dict[str, str]], args: Dict[str, Any],
                      exc: Optional[Exception] = None) -> Dict[str, Any]:
    page = max(1, int(args.get("page") or 1))
    size = max(1, min(25, int(args.get("limit") or 10)))
    rung, total, rows = _index.search(query, "code", court=code["id"] if code else "",
                                      limit=size, offset=(page - 1) * size)
    out: Dict[str, Any] = {"mode": "index", "query": query, "code": code["title"] if code else None,
                           "page": page, "total": total, "returned": len(rows), "match": rung,
                           "results": [_row_article(r) for r in rows],
                           "note": "Read the article with get_article before quoting it."}
    out.update(_index.source("legi"))
    as_of = str(args.get("as_of") or "").strip()
    if as_of and as_of < _today():
        out["as_of_note"] = {k: v.format(url="https://www.legifrance.gouv.fr/")
                             for k, v in fr_dila.NOT_IN_INDEX_VERSION.items()}
    out.update(_live_note(exc))
    return out


def _pick_version(rows: List[Any], as_of: str) -> Optional[Any]:
    """The version in force on as_of (default today) among the in-force versions of the index."""
    day = as_of or _today()
    for r in rows:
        if (r["date"] or "0") <= day < (fr_dila.meta(r).get("fin") or "9999"):
            return r
    return None


def _idx_get_article(args: Dict[str, Any], exc: Optional[Exception] = None) -> Dict[str, Any]:
    article_id = str(args.get("article_id") or "").strip()
    as_of = str(args.get("as_of") or "").strip()
    code: Optional[Dict[str, str]] = None
    if article_id:
        row = _index.by_ref(article_id)
        rows = [row] if row is not None and row["subject"] == "code" and row["status"] in fr_dila.IN_FORCE else []
        if row is not None and row["subject"] == "code" and not rows:
            out = {"mode": "index", "error": "Article %s is no longer in force in the DILA index (status %s)."
                                             % (article_id, row["status"]),
                   "url": _article_url(article_id),
                   "note": "Check the version in force on Légifrance (url)."}
            out.update(_index.source("legi"))
            return out
        if not rows:
            out = {"mode": "index", "error": "Article %s is not in the DILA index: it is not in force, or not an "
                                             "article of a code in force." % article_id,
                   "url": _article_url(article_id),
                   "note": "Check it on Légifrance (url); the index holds the articles in force only."}
            out.update(_index.source("legi"))
            return out
    else:
        num = str(args.get("num") or "").strip()
        code = resolve_code(str(args.get("code") or ""))
        if not code:
            return {"error": "Unknown code: %s" % args.get("code"), "candidates": _code_candidates(str(args.get("code")))}
        rows = _index.article(code["id"], num)
        if not rows:
            out = {"mode": "index",
                   "error": "No article %s in force in the %s in the DILA index." % (num, code["title"]),
                   "nearby": _index.nearby(code["id"], num), "url": _code_url(code["id"]),
                   "note": "The article may be repealed, renumbered or not yet in force: check the code on "
                           "Légifrance (url)."}
            out.update(_index.source("legi"))
            return out
    art = _pick_version(rows, as_of)
    as_of_note = None
    if art is None:
        art = rows[0]
        if as_of:
            as_of_note = {k: v.format(url=art["url"]) for k, v in fr_dila.NOT_IN_INDEX_VERSION.items()}
    m = fr_dila.meta(art)
    text = art["body"] or ""
    page = max(1, int(args.get("page") or 1))
    out = {"mode": "index", "code": m.get("code") or (code or {}).get("title", ""), "code_id": art["court"],
           "article": m.get("num", ""), "article_id": art["ref"], "status": art["status"],
           "in_force_from": art["date"], "in_force_until": m.get("fin", ""), "section": fr_dila.section(art),
           "text": text[(page - 1) * PAGE_CHARS: page * PAGE_CHARS], "nota": (m.get("nota") or "")[:2000],
           "versions": (m.get("versions") or [])[:20], "citation": art["citation"], "url": art["url"]}
    later = [r for r in rows if r["ref"] != art["ref"] and (r["date"] or "") > (art["date"] or "")]
    if later:
        out["upcoming_version"] = {"article_id": later[0]["ref"], "status": later[0]["status"],
                                   "in_force_from": later[0]["date"], "url": later[0]["url"]}
    if as_of_note:
        out["as_of_note"] = as_of_note
    if len(text) > page * PAGE_CHARS:
        out["next_page"] = page + 1
    out.update(_index.source("legi"))
    out.update(_live_note(exc))
    return out


def _row_decision(r: Any) -> Dict[str, Any]:
    m = fr_dila.meta(r)
    return {"id": r["ref"], "title": m.get("title") or r["title"], "date": r["date"],
            "number": m.get("number", ""), "nature": m.get("nature", ""), "solution": r["status"],
            "ecli": m.get("ecli", ""), "court": r["court"] or "Conseil constitutionnel",
            "citation": r["citation"], "url": r["url"]}


def _idx_search_constit(query: str, args: Dict[str, Any], exc: Optional[Exception] = None) -> Dict[str, Any]:
    page = max(1, int(args.get("page") or 1))
    size = max(1, min(25, int(args.get("limit") or 10)))
    rung, total, rows = _index.search(query, "constit", date_from=str(args.get("date_from") or ""),
                                      date_to=str(args.get("date_to") or ""), limit=size, offset=(page - 1) * size)
    results = []
    for r in rows:
        d = _row_decision(r)
        d["excerpt"] = (r["snip"] or "")[:600]
        results.append(d)
    out: Dict[str, Any] = {"mode": "index", "query": query, "page": page, "total": total, "returned": len(rows),
                           "match": rung, "results": results,
                           "note": "Read a decision with get_constit_decision(id) before quoting it."}
    out.update(_index.source("constit"))
    out.update(_live_note(exc))
    return out


def _idx_get_constit_decision(did: str, args: Dict[str, Any], exc: Optional[Exception] = None) -> Dict[str, Any]:
    r = _index.by_ref(did)
    if r is None or r["subject"] != "constit":
        out = {"mode": "index", "error": "Decision %s is not in the DILA index." % did, "url": fr_dila.constit_url(did),
               "note": "Check it on Légifrance (url)."}
        out.update(_index.source("constit"))
        return out
    text = r["body"] or ""
    page = max(1, int(args.get("page") or 1))
    out = _row_decision(r)
    out.update({"mode": "index", "text": text[(page - 1) * PAGE_CHARS: page * PAGE_CHARS],
                "titre_jo": fr_dila.meta(r).get("titre_jo", ""), "url_cc": fr_dila.meta(r).get("url_cc", "")})
    if len(text) > page * PAGE_CHARS:
        out["next_page"] = page + 1
    out.update(_index.source("constit"))
    out.update(_live_note(exc))
    return out


def _search_body(fond: str, query: str, filtres: List[Dict[str, Any]], page: int, size: int,
                 pagination: str = "DEFAUT", sort: str = "PERTINENCE") -> Dict[str, Any]:
    return {"fond": fond, "recherche": {
        "champs": [{"typeChamp": "ALL", "operateur": "ET",
                    "criteres": [{"typeRecherche": "TOUS_LES_MOTS_DANS_UN_CHAMP", "valeur": query, "operateur": "ET"}]}],
        "filtres": filtres, "pageNumber": page, "pageSize": size, "operateur": "ET",
        "sort": sort, "typePagination": pagination}}


# --------------------------------------------------------------------------- #
# Légifrance: codes
# --------------------------------------------------------------------------- #
def _t_search_codes(args: Dict[str, Any]) -> Any:
    query = str(args.get("query") or "").strip()
    if not query:
        raise McpError("query is required, in French: e.g. 'imprévision', 'clause abusive'.")
    filtres: List[Dict[str, Any]] = []
    code = None
    if args.get("code"):
        code = resolve_code(str(args["code"]))
        if not code:
            return {"error": "Unknown code: %s" % args["code"], "candidates": _code_candidates(str(args["code"]))}
        filtres.append({"facette": FACET_CODE, "valeurs": [code["title"]]})
    if not _api.configured:
        return _idx_search_codes(query, code, args) if _use_index() else _not_ready(WARN_LF)
    filtres.append({"facette": FACET_DATE_VERSION, "singleDate": str(args.get("as_of") or _today())})
    page = max(1, int(args.get("page") or 1))
    size = max(1, min(25, int(args.get("limit") or 10)))
    try:
        data = _api.call("POST", piste.LEGIFRANCE + "/search",
                         payload=_search_body("CODE_DATE", query, filtres, page, size, "ARTICLE"), ttl=TTL_LF)
    except Exception as exc:  # noqa: BLE001
        return _idx_search_codes(query, code, args, exc) if _use_index(exc) else _fail(exc, WARN_LF)
    out: List[Dict[str, Any]] = []
    for r in data.get("results") or []:
        title = (r.get("titles") or [{}])[0]
        for sec in r.get("sections") or []:
            for ex in sec.get("extracts") or []:
                if ex.get("type") not in (None, "", "articles", "ARTICLE", "article"):
                    continue
                aid = ex.get("id") or ""
                out.append({
                    "code": title.get("title", ""), "code_id": title.get("cid") or title.get("id", ""),
                    "section": sec.get("title", ""), "article": ex.get("num", ""), "article_id": aid,
                    "legal_status": ex.get("legalStatus", ""), "in_force_from": _date(ex.get("dateDebut")),
                    "excerpt": _plain(" … ".join(ex.get("values") or []))[:600],
                    "citation": ("Art. %s, %s" % (ex.get("num", ""), title.get("title", ""))).strip(", "),
                    "url": _article_url(aid) if aid else ""})
    return {"mode": "live", "query": query, "code": code["title"] if code else None, "page": page,
            "total": data.get("totalResultNumber"), "returned": len(out), "results": out,
            "licence": LICENCE_LF % _today(),
            "note": "Read the article with get_article before quoting it."}


def _t_get_article(args: Dict[str, Any]) -> Any:
    article_id = str(args.get("article_id") or "").strip()
    if article_id and not re.fullmatch(r"LEGIARTI\d{12}", article_id):
        raise McpError("article_id is a LEGIARTI id, e.g. LEGIARTI000032041571")
    if not article_id and (not args.get("code") or not str(args.get("num") or "").strip()):
        raise McpError("Give code and num (code='Code civil', num='1240') or article_id.")
    if not _api.configured:
        return _idx_get_article(args) if _use_index() else _not_ready(WARN_LF)
    try:
        if article_id:
            data = _api.call("POST", piste.LEGIFRANCE + "/consult/getArticle", payload={"id": article_id}, ttl=TTL_LF)
            code = None
        else:
            num = str(args.get("num") or "").strip()
            if not args.get("code") or not num:
                raise McpError("Give code and num (code='Code civil', num='1240') or article_id.")
            code = resolve_code(str(args["code"]))
            if not code:
                return {"error": "Unknown code: %s" % args["code"], "candidates": _code_candidates(str(args["code"]))}
            data = _api.call("POST", piste.LEGIFRANCE + "/consult/getArticleWithIdAndNum",
                             payload={"id": code["id"], "num": num}, ttl=TTL_LF)
        art = data.get("article") or {}
        if not art:
            return {"error": "No such article in Légifrance", "warning": WARN_LF}
        as_of = str(args.get("as_of") or "").strip()
        if as_of:
            pick = [v for v in art.get("articleVersions") or []
                    if (_date(v.get("dateDebut")) or "0") <= as_of < (_date(v.get("dateFin")) or "9999")]
            if pick and pick[0].get("id") and pick[0]["id"] != art.get("id"):
                art = (_api.call("POST", piste.LEGIFRANCE + "/consult/getArticle",
                                 payload={"id": pick[0]["id"]}, ttl=TTL_LF).get("article") or art)
    except McpError:
        raise
    except Exception as exc:  # noqa: BLE001
        return _idx_get_article(args, exc) if _use_index(exc) else _fail(exc, WARN_LF)
    text = _plain(art.get("texteHtml") or art.get("texte") or "")
    page = max(1, int(args.get("page") or 1))
    chunk = text[(page - 1) * PAGE_CHARS: page * PAGE_CHARS]
    code_title = (code or {}).get("title") or ((art.get("textTitles") or [{}])[0].get("titre", ""))
    aid = art.get("id", "")
    out = {
        "mode": "live", "code": code_title, "article": art.get("num", ""), "article_id": aid,
        "status": art.get("etat", ""),
        "in_force_from": _date(art.get("dateDebut")), "in_force_until": _date(art.get("dateFin")),
        "section": art.get("fullSectionsTitre", ""), "text": chunk,
        "nota": _plain(art.get("notaHtml") or art.get("nota") or "")[:2000],
        "versions": [{"id": v.get("id"), "status": v.get("etat"), "from": _date(v.get("dateDebut")),
                      "until": _date(v.get("dateFin"))} for v in art.get("articleVersions") or []][:20],
        "citation": ("Art. %s, %s" % (art.get("num", ""), code_title)).strip(", "),
        "url": _article_url(aid) if aid else "", "licence": LICENCE_LF % _today()}
    if len(text) > page * PAGE_CHARS:
        out["next_page"] = page + 1
    return out


# --------------------------------------------------------------------------- #
# Légifrance: Conseil constitutionnel
# --------------------------------------------------------------------------- #
def _decision_fields(t: Dict[str, Any]) -> Dict[str, Any]:
    """Whitelist: what a Conseil constitutionnel decision returns. No member or rapporteur fields."""
    return {"id": t.get("id", ""), "title": t.get("titre") or t.get("titreLong", ""),
            "date": _date(t.get("dateTexte")), "number": t.get("num") or t.get("numeroAffaire", ""),
            "nature": t.get("nature", ""), "solution": t.get("solution", ""), "ecli": t.get("ecli", ""),
            "court": t.get("juridiction") or "Conseil constitutionnel"}


def _t_search_constit(args: Dict[str, Any]) -> Any:
    query = str(args.get("query") or "").strip()
    if not query:
        raise McpError("query is required, in French: e.g. 'garde à vue', 'liberté d'entreprendre'.")
    filtres: List[Dict[str, Any]] = []
    if args.get("date_from") or args.get("date_to"):
        filtres.append({"facette": FACET_DATE_DECISION, "dates": {
            "start": str(args.get("date_from") or "1958-01-01"), "end": str(args.get("date_to") or _today())}})
    if not _api.configured:
        return _idx_search_constit(query, args) if _use_index() else _not_ready(WARN_LF)
    page = max(1, int(args.get("page") or 1))
    size = max(1, min(25, int(args.get("limit") or 10)))
    try:
        data = _api.call("POST", piste.LEGIFRANCE + "/search",
                         payload=_search_body("CONSTIT", query, filtres, page, size), ttl=TTL_LF)
    except Exception as exc:  # noqa: BLE001
        return _idx_search_constit(query, args, exc) if _use_index(exc) else _fail(exc, WARN_LF)
    out = []
    for r in data.get("results") or []:
        t = (r.get("titles") or [{}])[0]
        cid = t.get("id") or t.get("cid") or ""
        out.append({"id": cid, "title": t.get("title", ""), "date": _date(r.get("date") or r.get("dateSignature")),
                    "nature": r.get("nature", ""), "number": r.get("num", ""),
                    "url": "https://www.legifrance.gouv.fr/cons/id/%s" % cid if cid else ""})
    return {"mode": "live", "query": query, "page": page, "total": data.get("totalResultNumber"),
            "returned": len(out), "results": out, "licence": LICENCE_LF % _today(),
            "note": "Read a decision with get_constit_decision(id) before quoting it."}


def _t_get_constit_decision(args: Dict[str, Any]) -> Any:
    did = str(args.get("id") or "").strip()
    if not re.fullmatch(r"CONSTEXT\d{12}", did):
        raise McpError("id is a CONSTEXT id from search_constit, e.g. CONSTEXT000022762681")
    if not _api.configured:
        return _idx_get_constit_decision(did, args) if _use_index() else _not_ready(WARN_LF)
    try:
        data = _api.call("POST", piste.LEGIFRANCE + "/consult/juri", payload={"textId": did}, ttl=TTL_LF)
    except Exception as exc:  # noqa: BLE001
        return _idx_get_constit_decision(did, args, exc) if _use_index(exc) else _fail(exc, WARN_LF)
    t = data.get("text") or {}
    if not t:
        return {"error": "No such decision in Légifrance", "warning": WARN_LF}
    text = _plain(t.get("texteHtml") or t.get("texte") or "")
    page = max(1, int(args.get("page") or 1))
    out = _decision_fields(t)
    out.update({"mode": "live", "text": text[(page - 1) * PAGE_CHARS: page * PAGE_CHARS],
                "url": "https://www.legifrance.gouv.fr/cons/id/%s" % did,
                "citation": ("Cons. const., %s, n° %s" % (out["date"], out["number"])).strip(", n° "),
                "licence": LICENCE_LF % _today()})
    if len(text) > page * PAGE_CHARS:
        out["next_page"] = page + 1
    return out


# --------------------------------------------------------------------------- #
# Judilibre: judicial courts
# --------------------------------------------------------------------------- #
JURISDICTIONS = ("cc", "ca", "tj", "tcom", "cph")
_JL_SHORT = ("id", "jurisdiction", "chamber", "formation", "location", "number", "numbers", "ecli",
             "decision_date", "type", "solution", "solution_alt", "summary", "publication", "bulletin", "themes")


def _jl_citation(d: Dict[str, Any]) -> str:
    parts = [d.get("jurisdiction") or "", d.get("chamber") or "", d.get("location") or "",
             d.get("decision_date") or "", ("n° %s" % d["number"]) if d.get("number") else ""]
    return ", ".join(p for p in parts if p)


def _t_search_case_law(args: Dict[str, Any]) -> Any:
    query = str(args.get("query") or "").strip()
    if not query:
        raise McpError("query is required, in French: e.g. 'clause limitative de responsabilité obligation essentielle'.")
    juris = args.get("jurisdiction") or ["cc"]
    juris = [juris] if isinstance(juris, str) else list(juris)
    bad = [j for j in juris if j not in JURISDICTIONS]
    if bad:
        raise McpError("jurisdiction is one or more of %s" % ", ".join(JURISDICTIONS))
    params = {"query": query, "jurisdiction": juris, "date_start": args.get("date_from"),
              "date_end": args.get("date_to"), "sort": args.get("sort") or "scorepub",
              "order": "desc", "page_size": max(1, min(50, int(args.get("limit") or 10))),
              "page": max(0, int(args.get("page") or 0)), "publication": args.get("publication")}
    try:
        data = _api.call("GET", piste.JUDILIBRE + "/search", params=params, ttl=TTL_JL)
    except Exception as exc:  # noqa: BLE001
        return _fail(exc, WARN_JL)
    out = []
    for r in data.get("results") or []:
        d = {k: r.get(k) for k in _JL_SHORT if r.get(k) not in (None, "", [])}
        d["score"] = r.get("score")
        d["citation"] = _jl_citation(d)
        d["url"] = "https://www.courdecassation.fr/decision/%s" % r.get("id", "")
        out.append(d)
    return {"query": query, "jurisdiction": juris, "page": params["page"], "total": data.get("total"),
            "returned": len(out), "results": out, "licence": LICENCE_JL % "see each decision",
            "note": "Read a decision with get_case_decision(id) before quoting it; give court, chamber, "
                    "seat and date with it."}


def _t_get_case_decision(args: Dict[str, Any]) -> Any:
    did = str(args.get("id") or "").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{24}|[A-Za-z0-9_\-]{6,64}", did):
        raise McpError("id is the Judilibre id from search_case_law")
    try:
        data = _api.call("GET", piste.JUDILIBRE + "/decision", params={"id": did}, ttl=TTL_JL)
    except Exception as exc:  # noqa: BLE001
        return _fail(exc, WARN_JL)
    if not data or not data.get("id"):
        return {"error": "No such decision in Judilibre", "warning": WARN_JL}
    out = {k: data.get(k) for k in _JL_SHORT if data.get(k) not in (None, "", [])}
    text = data.get("text") or ""
    page = max(1, int(args.get("page") or 1))
    out.update({
        "text": text[(page - 1) * PAGE_CHARS: page * PAGE_CHARS],
        "visa": [v.get("title") if isinstance(v, dict) else v for v in data.get("visa") or []][:30],
        "contested": data.get("contested"), "forward": data.get("forward"),
        "update_date": data.get("update_date") or "",
        "citation": _jl_citation(data),
        "url": "https://www.courdecassation.fr/decision/%s" % did,
        "licence": LICENCE_JL % (data.get("update_date") or "unknown"),
    })
    if data.get("partial"):
        out["warning_partial"] = "Judilibre marks this decision as partial (its content is incomplete)."
    if data.get("to_be_deleted"):
        out["warning_deleted"] = "Judilibre marks this decision for deletion: do not rely on it."
    if len(text) > page * PAGE_CHARS:
        out["next_page"] = page + 1
    return out


def _t_status(args: Dict[str, Any]) -> Any:
    live = _api.configured
    idx = _index.status()
    mode = {"codes_and_constit": "live (Légifrance), index as fallback" if live else
            ("index (DILA open data)" if idx.get("ready") else "not configured, index not ready"),
            "case_law": "live (Judilibre)" if live else "not configured"}
    return {"server": "fr-piste-mcp", "version": __version__, "mode": mode,
            "sources": {"legifrance": "https://api.piste.gouv.fr" + piste.LEGIFRANCE,
                        "judilibre": "https://api.piste.gouv.fr" + piste.JUDILIBRE,
                        "dila_open_data": "https://echanges.dila.gouv.fr/OPENDATA/"},
            "piste": _api.status(), "dila_index": idx, "codes_known": len(CODES), "conseil_etat": CONSEIL_ETAT,
            "licence": "Licence Ouverte / Open Licence, Etalab (DILA; Cour de cassation)",
            "facets_to_confirm_on_first_live_call": [FACET_CODE, FACET_DATE_VERSION, FACET_DATE_DECISION]}


_DATE = {"type": "string", "description": "YYYY-MM-DD"}
_PAGE = {"type": "integer", "minimum": 1, "default": 1}

TOOLS = [
    Tool("search_codes",
         "Search the articles in force of the French codes, French terms: from the DILA open data index "
         "(Légifrance's own data; dump date in the answer) or live from Légifrance when PISTE is configured. "
         "Optional code ('Code civil', 'Code de commerce', 'Code du travail' or a LEGITEXT id): give it when "
         "the code is known, the index ranks by keyword relevance and short articles of another code that share "
         "the words can come first ('légitime défense' without a code: the Code de la défense). Returns "
         "article numbers, LEGIARTI ids, excerpts and Légifrance links.",
         {"type": "object", "properties": {
             "query": {"type": "string", "description": "French words, e.g. 'imprévision renégociation'."},
             "code": {"type": "string", "description": "Code name or LEGITEXT id; omit for all codes."},
             "as_of": _DATE, "page": _PAGE,
             "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10}},
          "required": ["query"]},
         _t_search_codes),
    Tool("get_article",
         "Text of one article of a French code: code='Code civil', num='1240', or article_id='LEGIARTI…'. "
         "From the DILA open data index (the version in force; dump date and licence line in the answer) or "
         "live from Légifrance when PISTE is configured. With status, in-force dates, versions, section and "
         "the Légifrance link; as_of gives the version in force on that date (live), the index holds the "
         "versions in force only.",
         {"type": "object", "properties": {
             "code": {"type": "string", "description": "Code name or LEGITEXT id."},
             "num": {"type": "string", "description": "Article number: '1240', 'L442-1', 'R123-4'."},
             "article_id": {"type": "string", "description": "LEGIARTI id instead of code and num."},
             "as_of": _DATE, "page": _PAGE}},
         _t_get_article),
    Tool("search_constit",
         "Search Conseil constitutionnel decisions (CONSTIT: DILA open data index, or Légifrance live when "
         "PISTE is configured): QPC, DC and others. French terms; optional date range.",
         {"type": "object", "properties": {
             "query": {"type": "string"}, "date_from": _DATE, "date_to": _DATE, "page": _PAGE,
             "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10}},
          "required": ["query"]},
         _t_search_constit),
    Tool("get_constit_decision",
         "Full text of a Conseil constitutionnel decision by its CONSTEXT id, with date, number, "
         "solution, ECLI, citation and link.",
         {"type": "object", "properties": {"id": {"type": "string"}, "page": _PAGE}, "required": ["id"]},
         _t_get_constit_decision),
    Tool("search_case_law",
         "Search French judicial court decisions (Judilibre, live, relevance ranked): Cour de cassation (cc, "
         "default), cours d'appel (ca), tribunaux judiciaires (tj), tribunaux de commerce (tcom), conseils de "
         "prud'hommes (cph). Not the Conseil d'État or administrative courts.",
         {"type": "object", "properties": {
             "query": {"type": "string", "description": "French words."},
             "jurisdiction": {"type": "array", "items": {"type": "string", "enum": list(JURISDICTIONS)}},
             "date_from": _DATE, "date_to": _DATE,
             "sort": {"type": "string", "enum": ["scorepub", "score", "date"], "default": "scorepub"},
             "publication": {"type": "array", "items": {"type": "string"},
                             "description": "Publication level keys, e.g. 'b' (Bulletin)."},
             "page": {"type": "integer", "minimum": 0, "default": 0},
             "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10}},
          "required": ["query"]},
         _t_search_case_law),
    Tool("get_case_decision",
         "Full pseudonymised text of a judicial decision by its Judilibre id, with court, chamber, seat, "
         "date, number, ECLI, solution, applied texts and the Cour de cassation open data line.",
         {"type": "object", "properties": {"id": {"type": "string"}, "page": _PAGE}, "required": ["id"]},
         _t_get_case_decision),
    Tool("server_status", "Whether the PISTE credentials are set, the DILA index (dump dates, counts), requests "
                          "sent, the source limit, last error.",
         {"type": "object", "properties": {}}, _t_status),
]


if __name__ == "__main__":
    run(TOOLS, name="fr-piste-mcp", version=__version__, instructions=INSTRUCTIONS)
