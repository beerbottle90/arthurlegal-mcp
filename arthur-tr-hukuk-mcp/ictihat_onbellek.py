"""Learning cache of Turkish court decisions read through Bedesten (T113, decision A188).

Bedesten searches by keyword only and its result rows carry no text: every decision Arthur reads costs one
request at the shared 3.5 s bucket. This module keeps each decision that ``ictihat_getir`` or
``ictihat_semantik_ara`` reads (full text, citation, ids) and its vector in a local SQLite file next to the
index, so

* a decision that was read once is never fetched from Bedesten again (zero requests, zero embedding tokens);
* ``semantik_ara(kaynak="ictihat_onbellek")`` searches every decision read so far by meaning (hybrid rule of
  ``retrieval.Index``), and every answer says these are only decisions read before.

Nothing is downloaded in bulk and no upstream is added: the cache grows only with what users actually read.
Embedding tokens are counted from the provider's ``usage`` field, logged per call on stderr and added to a
running total that ``status`` shows.

Location: ``ICTIHAT_ONBELLEK_PATH`` (``off`` switches the cache off); on Fly it names a file on the mounted volume
(fly.toml ``[[mounts]]``, ``/onbellek``). Without it, or when that folder is missing, ``ictihat_onbellek.db`` in
the folder of ``INDEX_PATH``. The file is never committed (``*.db`` and ``data/`` are git ignored).
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import retrieval

HERE = os.path.dirname(os.path.abspath(__file__))
REF_ONEK = "bedesten:"
KONU = "ictihat_onbellek"
DOSYA_ADI = "ictihat_onbellek.db"
# One Bedesten request returns the whole decision; asking for one page this large keeps all of it.
TAM_METIN = 5_000_000
# Text that stands for "no text": never cached, so the next read tries Bedesten again.
_METINSIZ = ("(PDF metni çıkarılamadı",)
# Missing vectors filled per cache search: bounds what one search can spend on embeddings.
EKSIK_VEKTOR_SINIRI = 32
# Document text sent to the embeddings backend, as retrieval.Index.embed_missing clips it.
BELGE_KARAKTER = 8000

KAPSAM_UYARISI = {
    "tr": "Bu sonuçlar yalnız daha önce okunmuş kararlardır: Arthur'un daha önce Bedesten'den okuduğu kararlar, "
          "külliyatın tamamı değil. Burada çıkmaması konuda karar olmadığını göstermez; içtihat araması için "
          "tr_ictihat_ara.",
    "az": "Bu nəticələr yalnız əvvəllər oxunmuş qərarlardır: Arthur-un əvvəllər Bedesten-dən oxuduğu qərarlar, "
          "bütün məhkəmə təcrübəsi deyil. Burada çıxmaması mövzuda qərar olmadığını göstərmir; məhkəmə təcrübəsi "
          "axtarışı üçün tr_ictihat_ara.",
    "en": "These results are only decisions read before: decisions Arthur has already read from Bedesten, not the "
          "whole body of case law. A decision missing here does not mean there is none; search case law with "
          "tr_ictihat_ara.",
}

_TARIH = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$")
_yerel = threading.local()
_ACIK: Dict[str, "Onbellek"] = {}
_ACIK_KILIT = threading.Lock()
_YEDEK_NEDENI: Optional[str] = None


# --------------------------------------------------------------------------- #
# Embedding token count (per tool call, per thread)                            #
# --------------------------------------------------------------------------- #
def sayac_sifirla() -> Dict[str, Any]:
    """Start a fresh embedding token count for the tool call running on this thread."""
    _yerel.sayac = {"token": 0, "cagri": 0, "tahmini": False}
    return _yerel.sayac


def sayac() -> Dict[str, Any]:
    s = getattr(_yerel, "sayac", None)
    return dict(s) if s else {"token": 0, "cagri": 0, "tahmini": False}


def _say(token: int, tahmini: bool) -> None:
    s = getattr(_yerel, "sayac", None)
    if s is None:
        s = sayac_sifirla()
    s["token"] += int(token)
    s["cagri"] += 1
    s["tahmini"] = s["tahmini"] or tahmini


def gom(texts: Sequence[str], tur: str) -> Tuple[List[List[float]], int, bool]:
    """Embed ``texts`` (tur: query or document) and return unit vectors, tokens used and whether the count is
    an estimate. Same request as ``retrieval._embed``, which drops the provider's ``usage`` field."""
    if tur == "query":
        texts = [retrieval.query_text(t) for t in texts]   # kişisel tanımlayıcılar maskeli, kırpılmış
    else:
        texts = [str(t)[:BELGE_KARAKTER] for t in texts]
    retrieval.budget_check()        # the daily embedding budget covers this path too; raises before sending
    payload: Dict[str, Any] = {"input": list(texts), "model": retrieval.embeddings_model()}
    if retrieval._supports_input_type():
        payload["input_type"] = tur
    req = urllib.request.Request(retrieval.embeddings_url(), data=json.dumps(payload).encode("utf-8"),
                                 method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "arthurlegal-mcp/1.0 (+https://github.com/beerbottle90/arthurlegal-mcp)")
    key = os.environ.get("EMBEDDINGS_API_KEY")
    if key:
        req.add_header("Authorization", "Bearer %s" % key)
    try:                                            # retrieval's opener: a redirect is not followed with the key
        with retrieval._OPENER.open(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code != 429:
            raise
        time.sleep(1.5)
        with retrieval._OPENER.open(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    vecs = [it["embedding"] for it in data.get("data") or []]
    if len(vecs) != len(texts):
        raise RuntimeError("embeddings backend returned %d vectors for %d inputs" % (len(vecs), len(texts)))
    usage = data.get("usage") or {}
    token = usage.get("total_tokens") or usage.get("prompt_tokens")
    tahmini = not isinstance(token, int)
    if tahmini:                                     # Ollama answers no usage: about 4 characters a token
        token = sum(len(t) for t in texts) // 4 + len(texts)
    _say(token, tahmini)
    retrieval.budget_spend(token)
    sys.stderr.write("ictihat_onbellek: gomme tur=%s metin=%d token=%d%s model=%s\n"
                     % (tur, len(texts), token, " (tahmini)" if tahmini else "", retrieval.embeddings_model()))
    return [retrieval._normalise(v) for v in vecs], int(token), tahmini


# --------------------------------------------------------------------------- #
# The cache                                                                    #
# --------------------------------------------------------------------------- #
def varsayilan_yol() -> str:
    """The cache next to the index: on Fly the machine disk, which a deploy or restart wipes."""
    indeks = os.environ.get("INDEX_PATH") or os.path.join(HERE, "data", "index.db")
    return os.path.join(os.path.dirname(os.path.abspath(indeks)), DOSYA_ADI)


def yol() -> str:
    """The cache file, or "" when the cache is switched off.

    ``ICTIHAT_ONBELLEK_PATH`` names a file on a mounted volume (fly.toml ``[[mounts]]``). Its folder is the mount
    point and is never created here: when it is missing (no volume attached, as on a machine created before the
    volume or in the test app) the cache falls back to the file next to the index, says so on stderr and in
    ``status``, and the tools work as before. Creating the folder would put the "persistent" cache on a disk the
    next deploy wipes, and hide that it did."""
    deger = (os.environ.get("ICTIHAT_ONBELLEK_PATH") or "").strip()
    if deger.lower() in ("off", "0", "kapali", "kapalı"):
        return ""
    if deger:
        if os.path.isdir(os.path.dirname(os.path.abspath(deger))):
            return deger
        global _YEDEK_NEDENI
        if _YEDEK_NEDENI is None:
            sys.stderr.write("ictihat_onbellek: %s yok (birim bagli degil); onbellek indeksin yaninda, kalici degil\n"
                             % os.path.dirname(os.path.abspath(deger)))
        _YEDEK_NEDENI = "ICTIHAT_ONBELLEK_PATH klasörü yok (birim bağlı değil): önbellek indeksin yanında, kalıcı değil."
        return varsayilan_yol()
    return varsayilan_yol()


def konum() -> Dict[str, Any]:
    """Where the cache lives, for ``status``: on the configured volume or next to the index (and why)."""
    p = yol()
    if not p:
        return {"acik": False}
    istenen = (os.environ.get("ICTIHAT_ONBELLEK_PATH") or "").strip()
    out: Dict[str, Any] = {"acik": True, "birimde": bool(istenen) and p == istenen}
    if istenen and p != istenen:
        out["uyari"] = _YEDEK_NEDENI
    return out


def ac() -> Optional["Onbellek"]:
    """The open cache for the configured path (one per path and process), or None when it is off or cannot be
    opened. A cache that cannot be opened never breaks a search: the tools then read Bedesten as before."""
    p = yol()
    if not p:
        return None
    with _ACIK_KILIT:
        on = _ACIK.get(p)
        if on is None:
            try:
                if p != (os.environ.get("ICTIHAT_ONBELLEK_PATH") or "").strip():
                    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)   # the index folder, never a mount
                on = Onbellek(p)
            except Exception as exc:  # noqa: BLE001
                sys.stderr.write("ictihat_onbellek: acilamadi (%s): %s\n" % (p, exc))
                return None
            _ACIK[p] = on
        return on


def _iso(tarih: Any) -> str:
    m = _TARIH.match(str(tarih or "").strip())
    return "%s-%02d-%02d" % (m.group(3), int(m.group(2)), int(m.group(1))) if m else ""


def ref(document_id: Any) -> str:
    return REF_ONEK + str(document_id)


class Onbellek(retrieval.Index):
    """``retrieval.Index`` over decisions read from Bedesten, plus the citation rows seen in searches."""

    def __init__(self, path: str) -> None:
        super().__init__(path)
        self.kilit = threading.RLock()
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS kunye (document_id TEXT PRIMARY KEY, citation TEXT NOT NULL DEFAULT '', "
            "court TEXT NOT NULL DEFAULT '', court_type TEXT NOT NULL DEFAULT '', chamber TEXT NOT NULL DEFAULT '', "
            "esas_no TEXT NOT NULL DEFAULT '', karar_no TEXT NOT NULL DEFAULT '', karar_tarihi TEXT NOT NULL DEFAULT '', "
            "source_url TEXT NOT NULL DEFAULT '', goruldu REAL NOT NULL DEFAULT 0)")
        self.db.commit()

    # -- citation rows from searches ---------------------------------------- #
    def kunye_kaydet(self, rows: Iterable[Dict[str, Any]]) -> None:
        """Keep the citation fields of search rows. A decision cached without a citation (read on a machine
        that never saw its search row) gets it here, from the record, never by inference."""
        simdi = time.time()
        with self.kilit:
            for r in rows or []:
                did = str(r.get("document_id") or "").strip()
                if not did:
                    continue
                alanlar = [str(r.get(k) or "") for k in ("citation", "court", "court_type", "chamber", "esas_no",
                                                         "karar_no", "karar_tarihi", "source_url")]
                self.db.execute(
                    "INSERT INTO kunye(document_id,citation,court,court_type,chamber,esas_no,karar_no,karar_tarihi,"
                    "source_url,goruldu) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(document_id) DO UPDATE SET "
                    "citation=excluded.citation,court=excluded.court,court_type=excluded.court_type,"
                    "chamber=excluded.chamber,esas_no=excluded.esas_no,karar_no=excluded.karar_no,"
                    "karar_tarihi=excluded.karar_tarihi,source_url=excluded.source_url,goruldu=excluded.goruldu",
                    [did] + alanlar + [simdi])
                if alanlar[0]:
                    self._kunye_tamamla(did, r)
            self.db.commit()

    def _kunye_tamamla(self, did: str, r: Dict[str, Any]) -> None:
        row = self.db.execute("SELECT id, title, body, citation FROM docs WHERE ref = ?", (ref(did),)).fetchone()
        if row is None or row["citation"]:
            return
        yeni = str(r.get("citation") or "")
        # External content FTS: remove the old row's terms, then index the new ones.
        self.db.execute("INSERT INTO docs_fts(docs_fts, rowid, title, body, citation) VALUES('delete',?,?,?,?)",
                        (row["id"], row["title"], row["body"], row["citation"]))
        self.db.execute("INSERT INTO docs_tri(docs_tri, rowid, title, body) VALUES('delete',?,?,?)",
                        (row["id"], row["title"], row["body"]))
        self.db.execute("UPDATE docs SET title=?, citation=?, court=?, date=? WHERE id=?",
                        (yeni, yeni, str(r.get("court") or ""), _iso(r.get("karar_tarihi")), row["id"]))
        self.db.execute("INSERT INTO docs_fts(rowid, title, body, citation) VALUES(?,?,?,?)",
                        (row["id"], yeni, row["body"], yeni))
        self.db.execute("INSERT INTO docs_tri(rowid, title, body) VALUES(?,?,?)", (row["id"], yeni, row["body"]))

    def kunye(self, document_id: Any) -> Dict[str, Any]:
        with self.kilit:
            row = self.db.execute("SELECT * FROM kunye WHERE document_id = ?", (str(document_id),)).fetchone()
        return {k: row[k] for k in row.keys() if k != "goruldu"} if row else {}

    # -- decisions ---------------------------------------------------------- #
    def karar(self, document_id: Any) -> Optional[Dict[str, Any]]:
        """The cached decision (text, citation, ids), or None."""
        with self.kilit:
            row = self.db.execute("SELECT id, body, citation, url, meta FROM docs WHERE ref = ?",
                                  (ref(document_id),)).fetchone()
        if row is None:
            return None
        try:
            meta = json.loads(row["meta"] or "{}")
        except ValueError:
            meta = {}
        return {"id": row["id"], "text": row["body"], "citation": row["citation"], "source_url": row["url"],
                "meta": meta}

    def onbellekte(self, document_ids: Iterable[Any]) -> set:
        ids = [str(d) for d in document_ids if d]
        if not ids:
            return set()
        with self.kilit:
            rows = self.db.execute("SELECT ref FROM docs WHERE ref IN (%s)" % ",".join("?" * len(ids)),
                                   [ref(d) for d in ids]).fetchall()
        return {r["ref"][len(REF_ONEK):] for r in rows}

    def kaydet(self, document_id: Any, text: str, mime_type: str = "", satir: Optional[Dict[str, Any]] = None
               ) -> Optional[int]:
        """Keep one decision read from Bedesten. Returns its row id; None when there is no text to keep."""
        did = str(document_id or "").strip()
        if not did or not (text or "").strip() or text.startswith(_METINSIZ):
            return None
        with self.kilit:
            var = self.db.execute("SELECT id FROM docs WHERE ref = ?", (ref(did),)).fetchone()
            if var:
                return int(var["id"])
            k = dict(self.kunye(did))
            for alan, deger in (satir or {}).items():
                if deger and alan in ("citation", "court", "court_type", "chamber", "esas_no", "karar_no",
                                      "karar_tarihi", "source_url"):
                    k[alan] = deger
            citation = str(k.get("citation") or "")
            url = str(k.get("source_url") or "https://mevzuat.adalet.gov.tr/ictihat/%s" % did)
            meta = {"document_id": did, "court_type": k.get("court_type") or "", "chamber": k.get("chamber") or "",
                    "esas_no": k.get("esas_no") or "", "karar_no": k.get("karar_no") or "",
                    "karar_tarihi": k.get("karar_tarihi") or "", "mime_type": mime_type or "",
                    "okundu": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            doc_id = self.upsert({"ref": ref(did), "title": citation, "body": text, "url": url, "lang": "tr",
                                  "date": _iso(k.get("karar_tarihi")), "court": k.get("court") or "",
                                  "subject": KONU, "citation": citation, "meta": meta})
            self.db.execute("INSERT INTO docs_fts(rowid, title, body, citation) VALUES(?,?,?,?)",
                            (doc_id, citation, text, citation))
            self.db.execute("INSERT INTO docs_tri(rowid, title, body) VALUES(?,?,?)", (doc_id, citation, text))
            self.db.commit()
            return doc_id

    # -- vectors ------------------------------------------------------------ #
    def _token_ekle(self, token: int) -> None:
        with self.kilit:
            toplam = int(self.get_state("gomme_token_toplam", "0") or 0) + int(token)
            self.set_state("gomme_token_toplam", str(toplam))

    def gom(self, texts: Sequence[str], tur: str) -> List[List[float]]:
        vecs, token, _ = gom(texts, tur)
        self._token_ekle(token)
        return vecs

    def vektorler(self, ids: Sequence[int], doldur: bool = True) -> Dict[int, List[float]]:
        """Unit vectors of these rows for the configured model; missing ones are embedded and stored first."""
        ids = [int(i) for i in ids if i]
        if not ids:
            return {}
        model = retrieval.embeddings_model()
        isaret = ",".join("?" * len(ids))
        with self.kilit:
            rows = self.db.execute("SELECT doc_id, dim, vec FROM vecs WHERE model = ? AND doc_id IN (%s)" % isaret,
                                   [model] + ids).fetchall()
        out = {r["doc_id"]: list(retrieval._unpack(r["vec"], r["dim"])) for r in rows}
        eksik = [i for i in ids if i not in out]
        if eksik and doldur:
            with self.kilit:
                metin = {r["id"]: ((r["title"] or "") + "\n" + (r["body"] or ""))
                         for r in self.db.execute("SELECT id, title, body FROM docs WHERE id IN (%s)"
                                                  % ",".join("?" * len(eksik)), eksik)}
            sira = [i for i in eksik if i in metin]
            for bas in range(0, len(sira), 16):
                parca = sira[bas:bas + 16]
                vecs = self.gom([metin[i] for i in parca], "document")
                with self.kilit:
                    for i, v in zip(parca, vecs):
                        self.db.execute("INSERT OR REPLACE INTO vecs(doc_id, dim, vec, model) VALUES(?,?,?,?)",
                                        (i, len(v), retrieval._pack(v), model))
                        out[i] = v
                    self.db.commit()
            self._drop_resident()
        return out

    def eksik_vektorleri_doldur(self, sinir: int = EKSIK_VEKTOR_SINIRI) -> int:
        model = retrieval.embeddings_model()
        with self.kilit:
            ids = [r[0] for r in self.db.execute(
                "SELECT d.id FROM docs d LEFT JOIN vecs v ON v.doc_id = d.id AND v.model = ? WHERE v.doc_id IS NULL "
                "LIMIT ?", (model, int(sinir)))]
        if ids:
            self.vektorler(ids)
        return len(ids)

    def _semantic(self, query: str, filters: Dict[str, Any], k: int, scan_max: int) -> List[int]:
        """The meaning channel of ``search``, with the query embedded through ``gom`` so its tokens are counted.
        The cache is small (decisions people read), so a plain scan is enough."""
        try:
            qvec = self.gom([query], "query")[0]
        except Exception as exc:  # noqa: BLE001: an unreachable backend degrades to keyword search
            sys.stderr.write("ictihat_onbellek: sorgu gommesi basarisiz: %s\n" % exc)
            return []
        where, params = self._where(filters)
        with self.kilit:
            rows = self.db.execute(
                "SELECT v.doc_id AS id, v.dim, v.vec FROM vecs v JOIN docs d ON d.id = v.doc_id WHERE v.model = ?"
                + where + " LIMIT ?", [retrieval.embeddings_model()] + params + [scan_max]).fetchall()
        dim = len(qvec)
        scored = [(retrieval._dot(qvec, retrieval._unpack(r["vec"], dim)), r["id"]) for r in rows if r["dim"] == dim]
        scored.sort(reverse=True)
        return [i for _, i in scored[:k]]

    def ara(self, query: str, mode: str = "hybrid", limit: int = 10, date_from: str = "", date_to: str = "",
            snippet_chars: int = 400) -> Dict[str, Any]:
        if mode in ("hybrid", "semantic") and retrieval.embeddings_available():
            try:
                self.eksik_vektorleri_doldur()
            except Exception as exc:  # noqa: BLE001
                sys.stderr.write("ictihat_onbellek: vektor doldurma basarisiz: %s\n" % exc)
        filters: Dict[str, Any] = {"subject": KONU}
        if date_from:
            filters["date_from"] = date_from
        if date_to:
            filters["date_to"] = date_to
        with self.kilit:
            out = self.search(query, mode=mode, limit=limit, filters=filters, snippet_chars=snippet_chars)
        for r in out.get("results") or []:
            r["document_id"] = (r.get("ref") or "")[len(REF_ONEK):]
            r.pop("lang", None)
            r.pop("status", None)
        return out

    def ozet(self) -> Dict[str, Any]:
        with self.kilit:
            return {"kararlar": self.count(), "vektorlu": self.vector_count(),
                    "kunye": int(self.db.execute("SELECT COUNT(*) FROM kunye").fetchone()[0]),
                    "gomme_token_toplam": int(self.get_state("gomme_token_toplam", "0") or 0)}


# --------------------------------------------------------------------------- #
# Ranking a shortlist by meaning with stored vectors                           #
# --------------------------------------------------------------------------- #
def sirala(on: Onbellek, query: str, docs: List[Dict[str, Any]], limit: int) -> Dict[str, Any]:
    """Rank read decisions by meaning. A decision cached with a vector costs no embedding tokens; only the
    query and decisions without a vector are embedded. Falls back to BM25, and says so, like
    ``retrieval.semantic_rerank``."""
    if not docs:
        return {"method": "none", "results": []}
    if not retrieval.embeddings_available():
        harcandi = retrieval.budget_reason()
        return {"method": "lexical",
                "note": "Ranked by BM25 over the candidates. " + (
                    harcandi + ", so this is keyword overlap, not meaning." if harcandi else
                    "EMBEDDINGS_URL is not set or not answering, so this is keyword overlap, not meaning."),
                "results": retrieval.rerank(query, docs, fields=("title", "body"), limit=limit)}
    try:
        qv = on.gom([query], "query")[0]
        ids = [d["_onbellek_id"] for d in docs if d.get("_onbellek_id")]
        vecs = on.vektorler(ids)
        bos = [d for d in docs if not d.get("_onbellek_id")]
        if bos:   # read but not cacheable (no id): embed in memory, keep nothing
            ek = on.gom([(d.get("title") or "") + "\n" + (d.get("body") or "") for d in bos], "document")
            for d, v in zip(bos, ek):
                d["_vec"] = v
    except Exception as exc:  # noqa: BLE001: degrade, but never silently
        return {"method": "lexical",
                "warning": "Embeddings backend failed (%s: %s); fell back to BM25. These are keyword matches."
                           % (type(exc).__name__, exc),
                "results": retrieval.rerank(query, docs, fields=("title", "body"), limit=limit)}
    scored = []
    for d in docs:
        v = d.pop("_vec", None) or vecs.get(d.get("_onbellek_id"))
        skor = retrieval._dot(qv, v) if v else -1.0
        scored.append((skor, d))
    scored.sort(key=lambda p: p[0], reverse=True)
    out = []
    for skor, d in scored[:limit or len(scored)]:
        item = dict(d)
        item["_similarity"] = round(float(skor), 4)
        out.append(item)
    return {"method": "semantic", "model": retrieval.embeddings_model(), "results": out,
            "note": "Ranked by cosine similarity; vectors of decisions read before come from the cache."}
