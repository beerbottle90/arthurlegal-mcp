"""Article level search index of Italian codes and core laws (T101). Stdlib only.

Why. Normattiva's search finds whole acts in date order, not articles by relevance: a question such as "the
conditions of tort liability" never reaches Codice civile art. 2043. The index holds one row per article of the
"Codici" open data collection (40 codes, in force text, Akoma Ntoso), of three laws outside it (L. 300/1970,
L. 392/1978, D.lgs. 23/2015) and of the Costituzione, built by ``it_koleksiyon.py`` into index update files
(``ek``, ``indeks_ek.py``) published on the ``veri/ek`` branch. ``start.sh`` builds the database from them at boot
into a temporary file that is renamed into place only when complete. The tools search here and fetch the current
text live by URN (``normattiva.madde_getir``); the index text is the fallback, with its date and the UYARI line.

Row: ref the article URN with the annex number (``urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043``), title
"Codice civile, art. 2043 · Risarcimento per fatto illecito", body the text, url the Normattiva URN link, date the
act's last change in the collection, status ``vigente``, ``abrogato`` or ``rimosso``, court the act URN with its
annex, subject ``articolo``, citation "Codice civile, art. 2043", meta {atto, allegato, num, rubrica, codice,
titolo_atto, vigenza, kaynak}. Keyword search only (FTS5, diacritics folded: the collection writes "e'" for "è").

    python it_dizin.py build --ek ek --target data/index.db
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import re
import sqlite3
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PATH = os.path.join(HERE, "data", "index.db")
INDEX_NAME = "it-normattiva-mcp"
# The refresh job runs Monday and Thursday (gap at most 4 days); the collection is recreated daily and its codes
# change several times a week. An index unchecked for longer than this carries a warning on every answer.
STALE_DAYS = 10
PORTAL = "https://www.normattiva.it/"

SCHEMA_DOCS = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS docs (
    id       INTEGER PRIMARY KEY,
    ref      TEXT UNIQUE NOT NULL,
    title    TEXT NOT NULL DEFAULT '',
    body     TEXT NOT NULL DEFAULT '',
    url      TEXT NOT NULL DEFAULT '',
    lang     TEXT NOT NULL DEFAULT '',
    date     TEXT NOT NULL DEFAULT '',
    status   TEXT NOT NULL DEFAULT '',
    court    TEXT NOT NULL DEFAULT '',
    subject  TEXT NOT NULL DEFAULT '',
    citation TEXT NOT NULL DEFAULT '',
    meta     TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS docs_court ON docs(court);
CREATE TABLE IF NOT EXISTS state (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""
SCHEMA_FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
    title, body, citation,
    content='docs', content_rowid='id',
    tokenize="unicode61 remove_diacritics 2"
);
"""

SOURCE_LINE = {
    "tr": "Kaynak: Normattiva (Istituto Poligrafico e Zecca dello Stato), CC BY 4.0; açık veri koleksiyonu {tarih} "
          "tarihli. Resmî metin Gazzetta Ufficiale'dedir; güncel metni Normattiva bağlantısından teyit edin.",
    "az": "Mənbə: Normattiva (Istituto Poligrafico e Zecca dello Stato), CC BY 4.0; açıq məlumat kolleksiyası {tarih} "
          "tarixlidir. Rəsmi mətn Gazzetta Ufficiale'dədir; cari mətni Normattiva keçidindən təsdiqləyin.",
    "en": "Source: Normattiva (Istituto Poligrafico e Zecca dello Stato), CC BY 4.0; open data collection of {tarih}. "
          "The authentic text is in the Gazzetta Ufficiale; check the current text through the Normattiva link.",
}
NOT_READY = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.normattiva.it/ (İtalya madde dizini bu sunucuda "
          "henüz hazır değil.)",
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: https://www.normattiva.it/ (İtaliya maddə "
          "indeksi bu serverdə hələ hazır deyil.)",
    "en": "WARNING: data could not be retrieved, please verify: https://www.normattiva.it/ (the Italy article index "
          "is not ready on this server yet.)",
}
STALE = {
    "tr": "UYARI: İtalya madde dizini {gun} günlük ({tarih}); sonraki değişiklikler eksik olabilir, teyidiniz "
          "gerekli: {url}",
    "az": "XƏBƏRDARLIQ: İtaliya maddə indeksi {gun} günlükdür ({tarih}); sonrakı dəyişikliklər əskik ola bilər, "
          "təsdiqiniz tələb olunur: {url}",
    "en": "WARNING: the Italy article index is {gun} days old ({tarih}); later changes may be missing, please "
          "verify: {url}",
}

_STOP = frozenset((
    "il lo la i gli le l un uno una un' di a da in con su per tra fra e ed o od che chi cui del dello della dei "
    "degli delle dell al allo alla ai agli alle all dal dallo dalla dai dagli dalle dall nel nello nella nei negli "
    "nelle nell sul sullo sulla sui sugli sulle sull non si se come anche quale quali essere sono e' è ha hanno "
    "art articolo comma").split())
# Light Italian stemming for the prefix rung: 'licenziamento' and 'licenziare' meet at 'licenzia'.
_DESINENZE = ("amenti", "imenti", "amento", "imento", "azioni", "azione", "izioni", "izione", "abili", "ibili",
              "abile", "ibile", "mente", "atori", "atrice", "atore", "anze", "enze", "anza", "enza", "ivi", "ive",
              "iva", "ivo", "are", "ere", "ire", "ato", "ata", "ati", "ate", "uto", "uta", "uti", "ute", "ito",
              "ita", "iti", "ite", "ali", "ale", "ici", "ico", "ica", "che", "chi", "i", "e", "o", "a")
# Ways a lawyer names the codes; matched against the index's own names as well.
ALIAS = {
    "cc": "Codice civile", "c.c.": "Codice civile", "codice civile": "Codice civile",
    "cp": "Codice penale", "c.p.": "Codice penale", "codice penale": "Codice penale",
    "cpc": "Codice di procedura civile", "c.p.c.": "Codice di procedura civile",
    "cpp": "Codice di procedura penale", "c.p.p.": "Codice di procedura penale",
    "cost": "Costituzione", "cost.": "Costituzione", "costituzione": "Costituzione",
    "preleggi": "Disposizioni sulla legge in generale (preleggi)",
    "codice del consumo": "Codice del consumo", "privacy": "Codice in materia di protezione dei dati personali",
    "cpa": "Codice del processo amministrativo", "c.p.a.": "Codice del processo amministrativo",
    "statuto dei lavoratori": "Statuto dei lavoratori (L. 300/1970)",
}


def _kok(w: str) -> str:
    if len(w) <= 5:
        return w
    for d in _DESINENZE:
        if w.endswith(d) and len(w) - len(d) >= (5 if len(d) >= 5 else 4):
            return w[:-len(d)]
    return w


def _kelimeler(sorgu: str) -> List[str]:
    t = (sorgu or "").lower().replace("’", "'").replace("*", " ")
    ws = [w for w in re.split(r"[^\w]+", t) if len(w) > 1]
    kalan = [w for w in ws if w not in _STOP] or ws
    return list(dict.fromkeys(kalan))[:16]


def _fts(words: Sequence[str], prefix: bool, join: str, kok: bool = False) -> str:
    out = []
    for w in words:
        k = _kok(w) if kok else w
        out.append('"%s"%s' % (k.replace('"', ""), "*" if prefix else ""))
    return (" %s " % join).join(dict.fromkeys(out))


HAVUZ = 200          # candidates re-ranked per search (bm25 order first)


def _koks(metin_: str) -> List[str]:
    return [_kok(w) for w in _kelimeler(metin_)]


def _tum_koks(metin_: str) -> List[str]:
    """Every word of a text as a stem, in order (stop words out). _koks keeps a query's first 16 words only."""
    t = (metin_ or "").lower().replace("’", "'")
    return [_kok(w) for w in re.split(r"[^\w]+", t) if len(w) > 1 and w not in _STOP]


def _esit(a: str, b: str) -> bool:
    """Two stems name the same word: equal, one a prefix of the other, or the same first six letters
    ('risolubilita', 'risoluzione')."""
    return a == b or a.startswith(b) or b.startswith(a) or (len(a) >= 6 and len(b) >= 6 and a[:6] == b[:6])


def rerank(words: Sequence[str], rows: Sequence[Any]) -> List[Any]:
    """bm25 alone ranks a long article naming every word once over the article whose heading is the question
    ('Diritto di recesso', c. consumo art. 52, under 'Esercizio del diritto di recesso dai contratti a distanza
    conclusi ...'). Score = share of the query's stems found in the article + share of the heading's words the
    query names + a small bm25 order term; ties keep the bm25 order."""
    q = set(_kok(w) for w in words)
    if not q or not rows:
        return list(rows)
    puan = []
    for i, r in enumerate(rows):
        baslik = (r["title"] or "").split(" · ", 1)[1] if " · " in (r["title"] or "") else ""
        metin_ = (baslik + " " + (r["body"] or "")[:20000]).lower()
        icerik = set(_koks(metin_))
        kapsama = sum(1 for k in q if k in icerik or any(_esit(k, t) for t in icerik)) / len(q)
        hk = [k for k in _koks(baslik)]
        hassasiyet = (sum(1 for k in hk if any(_esit(k, x) for x in q)) / len(hk) if hk else 0.0)
        puan.append((-(2.0 * kapsama + 1.0 * hassasiyet + 0.5 / (1 + i / 10.0)), i))
    return [rows[i] for _, i in sorted(puan)]


def eslesme_gucu(words: Sequence[str], row: Any) -> str:
    """'strong' or 'weak' (T101 QA F2). A hit is weak when the query's words only occur somewhere in the article:
    'violazione dei dati personali notifica al Garante' finds all five words in the Codice della strada art. 201
    (notifying traffic fines), yet the article is not about personal data. A hit is strong when its heading names
    half of the query's stems (two at least) or three of them ('Risarcimento per fatto illecito' for a seven stem
    question, T101 QA F5), or when half of the query's consecutive stem pairs stand within three words of each
    other in the article, or when the act's own name carries a query stem and at least one pair stands together.
    Weak is a caution for the reader, not a verdict: the article may still be the rule. Measured 09.12.2026 on 16
    queries, then on Quality's 22 and 20 query sets: the CdS art. 201 heading names two of S5's five stems and
    stays weak."""
    q = list(dict.fromkeys(_kok(w) for w in words))
    if not q or row is None:
        return "weak"
    baslik_tam = row["title"] or ""
    yasa, _, baslik = baslik_tam.partition(" · ")
    hs = set(_koks(baslik))
    baslikta = sum(1 for k in q if any(_esit(k, x) for x in hs))
    if (baslikta / len(q) >= 0.5 and baslikta >= min(2, len(q))) or baslikta >= 3:
        return "strong"
    yasa_payi = any(any(_esit(k, x) for x in _koks(yasa or "")) for k in q)
    ciftler = list(zip(q, q[1:]))
    if not ciftler:
        return "strong" if yasa_payi else "weak"
    tk = _tum_koks(baslik + " . " + (row["body"] or "")[:20000])
    yakin = set((tk[i], tk[j]) for i in range(len(tk)) for j in range(i + 1, min(len(tk), i + 4)))
    tutan = sum(1 for a, b in ciftler if any(_esit(a, x) and _esit(b, y) for x, y in yakin))
    if tutan / len(ciftler) >= 0.5 or (yasa_payi and tutan):
        return "strong"
    return "weak"


def norm_num(num: str) -> str:
    """'2043', 'art. 360-bis', '360 bis' -> '2043', '360bis'."""
    s = re.sub(r"(?i)^\s*art(icolo)?\.?\s*", "", str(num or ""))
    return re.sub(r"[\s.\-‐]+", "", s).lower()


def create(path: str, fts: bool = True) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    db = sqlite3.connect(path)
    try:
        db.executescript(SCHEMA_DOCS + (SCHEMA_FTS if fts else ""))
        db.commit()
    finally:
        db.close()


def _indeks_ek() -> Any:
    mod = sys.modules.get("indeks_ek")
    if mod is not None:
        return mod
    path = os.path.join(os.path.dirname(HERE), "indeks_ek.py")
    spec = importlib.util.spec_from_file_location("indeks_ek", path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["indeks_ek"] = mod
    spec.loader.exec_module(mod)
    return mod


def _remove(path: str) -> None:
    for p in (path, path + "-wal", path + "-shm", path + "-journal"):
        try:
            os.remove(p)
        except FileNotFoundError:
            pass


def build(ek_dir: str, target: str, log: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """start.sh: the index from its update files alone, in ``<target>.yeni``, renamed into place only when every
    file applied and the search table is complete; otherwise the old file (or none) stays."""
    log = log or (lambda m: sys.stderr.write(m + "\n"))
    t0 = time.time()
    tmp = target + ".yeni"
    _remove(tmp)
    create(tmp, fts=False)
    summary = _indeks_ek().uygula(tmp, ek_dir, INDEX_NAME, log=log)
    summary["ok"] = False
    if summary.get("hata") or summary.get("atlanan") or not summary.get("dosya"):
        _remove(tmp)
        summary["sure_sn"] = round(time.time() - t0, 1)
        return summary
    db = sqlite3.connect(tmp, isolation_level=None)
    try:
        t1 = time.time()
        db.executescript(SCHEMA_FTS)
        db.execute("INSERT INTO docs_fts(docs_fts) VALUES('rebuild')")
        db.execute("INSERT INTO docs_fts(docs_fts) VALUES('optimize')")
        summary["fts_sn"] = round(time.time() - t1, 1)
        summary["documents"] = db.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.execute("PRAGMA journal_mode=DELETE")
    finally:
        db.close()
    if not summary["documents"]:
        _remove(tmp)
        return summary
    os.replace(tmp, target)
    for p in (target + "-wal", target + "-shm"):
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
    summary["ok"] = True
    summary["bytes"] = os.path.getsize(target)
    summary["sure_sn"] = round(time.time() - t0, 1)
    return summary


def _ident(path: str) -> Tuple[int, int]:
    st = os.stat(path)
    return st.st_ino, st.st_mtime_ns


def _age_days(iso: str, today: Optional[datetime.date] = None) -> Optional[int]:
    try:
        return ((today or datetime.date.today()) - datetime.date.fromisoformat(iso[:10])).days
    except ValueError:
        return None


def tr_date(iso: str) -> str:
    try:
        return datetime.date.fromisoformat(iso[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return iso or "?"


def meta(row: Any) -> Dict[str, Any]:
    try:
        out = json.loads(row["meta"] or "{}")
    except (ValueError, TypeError):
        return {}
    return out if isinstance(out, dict) else {}


class Index:
    """Read side. One connection per thread; the file is only read here."""

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = path or os.environ.get("IT_DIZIN_INDEX") or DEFAULT_PATH
        self._local = threading.local()
        self._codes: Optional[Tuple[Tuple[int, int], List[Tuple[str, str]]]] = None

    def _db(self) -> Optional[sqlite3.Connection]:
        if not os.path.isfile(self.path):
            return None
        db = getattr(self._local, "db", None)
        if db is None or getattr(self._local, "ino", None) != _ident(self.path):
            if db is not None:
                db.close()
            db = sqlite3.connect(self.path, check_same_thread=False)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only = 1")
            self._local.db, self._local.ino = db, _ident(self.path)
        return db

    def state(self) -> Dict[str, str]:
        db = self._db()
        if db is None:
            return {}
        try:
            return {r[0]: r[1] for r in db.execute("SELECT k, v FROM state")}
        except sqlite3.Error:
            return {}

    def corpus(self) -> Dict[str, str]:
        try:
            out = json.loads(self.state().get("corpus") or "{}")
        except ValueError:
            return {}
        return out if isinstance(out, dict) else {}

    def count(self) -> int:
        db = self._db()
        if db is None:
            return 0
        try:
            return int(db.execute("SELECT COUNT(*) FROM docs WHERE status = 'vigente'").fetchone()[0])
        except sqlite3.Error:
            return 0

    def ready(self) -> bool:
        return bool(self.state().get("ek")) and self.count() > 0

    def checked(self) -> str:
        return (self.state().get("last_crawl") or "")[:10]

    def source(self, kaynak: str = "codici", today: Optional[datetime.date] = None) -> Dict[str, Any]:
        """Source block of every answer from the index: collection date, licence line TR AZ EN, staleness."""
        tarih = self.corpus().get(kaynak) or self.corpus().get("codici", "")
        kontrol = self.checked() or tarih
        out: Dict[str, Any] = {"source": "Normattiva open data collection index", "collection_date": tarih,
                               "checked": kontrol, "licence": "CC BY 4.0 (Normattiva, Istituto Poligrafico e Zecca "
                                                              "dello Stato)",
                               "source_line": {k: v.format(tarih=tr_date(tarih)) for k, v in SOURCE_LINE.items()}}
        age = _age_days(kontrol, today) if kontrol else None
        if age is not None and age > STALE_DAYS:
            out["warning_stale"] = {k: v.format(gun=age, tarih=tr_date(kontrol), url=PORTAL) for k, v in STALE.items()}
        return out

    def status(self) -> Dict[str, Any]:
        st = self.state()
        try:
            ek = json.loads(st.get("ek") or "{}")
        except ValueError:
            ek = {}
        return {"path_present": os.path.isfile(self.path), "ready": self.ready(), "articles_in_force": self.count(),
                "collections": self.corpus(), "last_crawl": st.get("last_crawl", ""), "updates": ek}

    # -- codes -------------------------------------------------------------- #
    def codes(self) -> List[Tuple[str, str]]:
        """(court, name) of every act or annex in the index."""
        db = self._db()
        if db is None:
            return []
        ident = _ident(self.path)
        if self._codes and self._codes[0] == ident:
            return self._codes[1]
        rows = db.execute("SELECT court, json_extract(meta, '$.codice') AS ad, COUNT(*) AS n FROM docs "
                          "WHERE status = 'vigente' GROUP BY court ORDER BY n DESC").fetchall()
        out = [(r["court"], r["ad"] or r["court"]) for r in rows]
        self._codes = (ident, out)
        return out

    def resolve_code(self, code: str) -> List[str]:
        """Courts matching a code name, an alias ('c.c.') or an act URN."""
        q = " ".join((code or "").lower().split())
        if not q:
            return []
        q = ALIAS.get(q, q).lower()
        codes = self.codes()
        if q.startswith("urn:nir:"):
            return [c for c, _ in codes if c == q or c.startswith(q + ":")]
        exact = [c for c, ad in codes if ad.lower() == q]
        return exact or [c for c, ad in codes if q in ad.lower()]

    def search(self, query: str, courts: Sequence[str] = (), limit: int = 5,
               offset: int = 0) -> Tuple[str, int, List[sqlite3.Row]]:
        """Strict first: all words, all stems as prefixes, then any stem. The heading weighs most."""
        db = self._db()
        if db is None:
            return "none", 0, []
        words = _kelimeler(query)
        if not words:
            return "none", 0, []
        where = " AND d.status = 'vigente'"
        params: List[Any] = []
        if courts:
            where += " AND d.court IN (%s)" % ",".join("?" * len(courts))
            params += list(courts)
        base = "FROM docs_fts f CROSS JOIN docs d ON d.id = f.rowid WHERE docs_fts MATCH ?" + where
        count_sql = "SELECT COUNT(*) " + base
        rows_sql = ("SELECT d.*, snippet(docs_fts, 1, '', '', ' … ', 32) AS snip " + base +
                    " ORDER BY bm25(docs_fts, 6.0, 1.0, 2.0) LIMIT ? OFFSET ?")
        for rung, expr in (("all words", _fts(words, False, "AND")),
                           ("all stems", _fts(words, True, "AND", kok=True)),
                           ("some stems", _fts(words, True, "OR", kok=True))):
            try:
                total = db.execute(count_sql, [expr] + params).fetchone()[0]
                if not total:
                    continue
                rows = db.execute(rows_sql, [expr] + params + [HAVUZ, 0]).fetchall()
            except sqlite3.OperationalError:
                continue
            rows = rerank(words, rows)
            return rung, int(total), rows[offset:offset + limit]
        return "none", 0, []

    def by_ref(self, ref: str) -> Optional[sqlite3.Row]:
        db = self._db()
        if db is None:
            return None
        return db.execute("SELECT * FROM docs WHERE ref = ?", (ref,)).fetchone()

    def article(self, courts: Sequence[str], num: str) -> List[sqlite3.Row]:
        """Rows of article ``num`` in the given acts (several when an act has annexes)."""
        db = self._db()
        if db is None or not courts:
            return []
        return db.execute(
            "SELECT * FROM docs WHERE court IN (%s) AND json_extract(meta, '$.num') = ? AND status != 'rimosso' "
            "ORDER BY court" % ",".join("?" * len(courts)), list(courts) + [norm_num(num)]).fetchall()

    def annexes_of(self, act_urn: str) -> List[str]:
        """Courts of the annexes of an act ('...;262' -> ['...;262:1', '...;262:2'])."""
        return [c for c, _ in self.codes() if c.startswith(act_urn + ":")]


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Italy article index (it-normattiva-mcp).")
    alt = p.add_subparsers(dest="cmd", required=True)
    b = alt.add_parser("build", help="build the index from the update files (start.sh)")
    b.add_argument("--ek", required=True)
    b.add_argument("--target", default=DEFAULT_PATH)
    args = p.parse_args(argv)
    summary = build(args.ek, args.target)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
