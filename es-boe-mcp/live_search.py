"""Live search of Spanish consolidated legislation: the BOE API's own query, re-ranked here.

Since the BOE published the query syntax of ``/legislacion-consolidada``
(APIconsolidada.pdf, 2 September 2025), the API searches by itself:

    ?query={"query": {"query_string": {"query": "titulo:arrendamientos and texto:\\"fianza\\""},
                      "range": {"fecha_disposicion": {"gte": "20070101", "lte": "20071231"}}},
            "sort": [{"fecha_publicacion": "desc"}]}
    Accept: application/json

``titulo`` searches the title, ``texto`` the whole consolidated text,
``vigencia_agotada:N`` keeps acts whose validity is not spent, ``numero_oficial``
the official number ("40/2015"). Checked live 2026-12-01.

What the API does not do is rank by relevance: results come in an order of its
own or by a field. Asked for "sociedades de capital" it puts the Ley de
Sociedades de Capital (RDLeg 1/2010) fifth behind amending acts. So two queries
fill a small pool (every title word, then the phrase in the text) and the pool is
ranked here by how the title answers the query: the act whose name is the query,
then acts with all the words in the title, then acts that only mention it in the
text; amending acts and corrections go down, laws and codes go up.
"""

from __future__ import annotations

import json
import re
import unicodedata
import urllib.parse
from typing import Any, Callable, Dict, List, Optional

API = "https://www.boe.es/datosabiertos/api/legislacion-consolidada"

STOP = {"a", "al", "con", "de", "del", "el", "en", "la", "las", "lo", "los", "o", "para", "por", "que",
        "se", "sobre", "su", "sus", "un", "una", "y", "e", "ley", "leyes"}
_NUM = re.compile(r"\b(\d{1,4}/\d{4})\b")
_STRONG = ("ley", "ley organica", "real decreto legislativo", "real decreto ley", "codigo", "constitucion")

Fetch = Callable[[str], Dict[str, Any]]


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9/]+", " ", s).strip()


def tokens(query: str) -> List[str]:
    return [w for w in fold(query).split() if w not in STOP and len(w) > 1 and "/" not in w]


def _clean(text: str) -> str:
    """Words only: the query syntax treats quotes, brackets and colons as operators."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s/-]", " ", text or "", flags=re.U)).strip()


def build_queries(query: str, only_in_force: bool = False) -> List[str]:
    tail = " and vigencia_agotada:N" if only_in_force else ""
    out = []
    for num in _NUM.findall(query):
        out.append('numero_oficial:"%s"%s' % (num, tail))
    words = [w for w in _clean(query).split() if fold(w) not in STOP and "/" not in w and len(fold(w)) > 1]
    if words:
        out.append(" and ".join("titulo:%s" % w for w in words) + tail)
        phrase = " ".join(w for w in _clean(_NUM.sub(" ", query)).split())
        if phrase:
            out.append('texto:"%s"%s' % (phrase, tail))
    return out


def _url(qs: str, limit: int, date_from: str = "", date_to: str = "") -> str:
    body: Dict[str, Any] = {"query": {"query_string": {"query": qs}}}
    rng = {}
    if date_from:
        rng["gte"] = re.sub(r"\D", "", date_from)[:8]
    if date_to:
        rng["lte"] = re.sub(r"\D", "", date_to)[:8]
    if rng:
        body["query"]["range"] = {"fecha_disposicion": rng}
    return API + "?" + urllib.parse.urlencode({"query": json.dumps(body, ensure_ascii=False), "limit": limit})


def _iso(compact: str) -> str:
    d = re.sub(r"\D", "", compact or "")[:8]
    return "%s-%s-%s" % (d[:4], d[4:6], d[6:8]) if len(d) == 8 else ""


_LEAD = re.compile(r"^(?:ley(?: organica)?|real decreto(?: legislativo| ley)?|orden|resolucion|instrumento|decreto)"
                   r"(?:\s+\d+/\d{4})?\s+de\s+\d+\s+de\s+[a-z]+(?:\s+de\s+\d{4})?\s*")
_INTRO = re.compile(r"^por (?:el|la) que se (?:aprueba|publica|regula|establece)n?\s+(?:el |la |los |las )?"
                    r"(?:texto refundido de (?:la )?)?")


def _bare(name: str) -> str:
    """'ley de sociedades de capital' -> 'sociedades de capital'; 'el codigo civil' -> 'codigo civil'."""
    name = re.sub(r"^(?:primera |general )?ley(?: organica)?\s+(?:de |del |sobre |reguladora de )?", "", name)
    name = re.sub(r"^(?:de |del |sobre |reguladora de )", "", name)
    return re.sub(r"^(?:la |el |los |las )", "", name).strip()


def name_of(title_folded: str) -> str:
    """The name part of a folded BOE title, without number, date and the approving formula."""
    rest = _LEAD.sub("", title_folded, count=1)
    rest = _INTRO.sub("", rest, count=1)
    return _bare(rest)


def score(item: Dict[str, Any], query: str, toks: List[str], in_title_pool: bool) -> float:
    t = fold(item.get("titulo", ""))
    phrase = " ".join(tokens(query))
    s = 0.0
    if toks:
        s += sum(1 for w in toks if re.search(r"\b%s" % re.escape(w), t)) / len(toks)
    if phrase and phrase in " ".join(w for w in t.split() if w not in STOP):
        s += 0.5
    # The act's NAME: what follows "Ley 29/1994, de 24 de noviembre," or "por el que se aprueba el texto
    # refundido de la Ley de". The act whose name begins with the query is the act asked for; an act that
    # only ends with the query (Ley 30/1992 "... y del Procedimiento Administrativo Comun") is weaker.
    if name_of(t).startswith(_bare(fold(query))) and _bare(fold(query)):
        s += 1.0
    elif t.endswith(fold(query)):
        s += 0.3
    ambito = item.get("ambito") or {}
    if fold(ambito.get("texto", "") if isinstance(ambito, dict) else str(ambito)) == "estatal":
        s += 0.2
    rango = fold((item.get("rango") or {}).get("texto", "") if isinstance(item.get("rango"), dict) else item.get("rango", ""))
    if any(rango.startswith(r) for r in _STRONG):
        s += 0.3
    elif rango.startswith("real decreto"):
        s += 0.1
    if re.search(r"\bmodifica|\bmodificacion|\bcorreccion de errores|\bse adapta|\badaptacion\b", t):
        s -= 0.6
    if not in_title_pool:
        s += 0.15
    return s


def search(fetch: Fetch, query: str, limit: int = 20, only_in_force: bool = False,
           date_from: str = "", date_to: str = "") -> Dict[str, Any]:
    """``fetch(url) -> parsed JSON``; the caller sets Accept: application/json."""
    toks = tokens(query)
    pool: Dict[str, Dict[str, Any]] = {}
    queries = build_queries(query, only_in_force)
    sent = []
    for i, qs in enumerate(queries):
        size = 100 if qs.startswith("titulo:") else 50
        data = fetch(_url(qs, size, date_from, date_to))
        items = data.get("data") or []
        sent.append({"query": qs, "returned": len(items)})
        for it in items:
            ident = it.get("identificador")
            if not ident:
                continue
            title_pool = not qs.startswith("texto:")
            if ident in pool:
                pool[ident]["_title_pool"] = pool[ident]["_title_pool"] or title_pool
                continue
            it = dict(it)
            it["_title_pool"] = title_pool
            it["_exact_number"] = qs.startswith("numero_oficial:")
            pool[ident] = it
    ranked = sorted(pool.values(), key=lambda it: (
        -(2.0 if it["_exact_number"] else 0.0) - score(it, query, toks, it["_title_pool"]),
        -int(re.sub(r"\D", "", it.get("fecha_disposicion", ""))[:8] or 0)))
    results = []
    for it in ranked[:max(1, min(int(limit), 50))]:
        spent = str(it.get("vigencia_agotada", "")).upper() == "S"
        rango = it.get("rango") or {}
        results.append({
            "ref": it["identificador"], "title": it.get("titulo", ""),
            "rango": rango.get("texto", "") if isinstance(rango, dict) else str(rango),
            "date": _iso(it.get("fecha_disposicion", "")), "published": _iso(it.get("fecha_publicacion", "")),
            "status": "vigencia agotada" if spent else "vigente",
            "matched_in": "title" if it["_title_pool"] else "text",
            "score": round(score(it, query, toks, it["_title_pool"]), 3),
            "citation": "%s (%s)" % (it.get("titulo", ""), it["identificador"]),
            "url": it.get("url_html_consolidada") or "https://www.boe.es/buscar/act.php?id=%s" % it["identificador"],
            "eli": it.get("url_eli", ""), "updated": it.get("fecha_actualizacion", "")})
    return {"query": query, "source": "live", "returned": len(results), "pool": len(pool),
            "upstream_queries": sent, "results": results,
            "method": "BOE legislacion-consolidada query (title words, then the phrase in the whole text), "
                      "ranked here by title match; the BOE API itself returns no relevance order."}
