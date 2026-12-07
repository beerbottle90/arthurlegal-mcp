"""DILA open data index: French codes in force (LEGI) and Conseil constitutionnel decisions (CONSTIT). Stdlib only.

Why an index (T092, A115). Légifrance's live API sits behind PISTE, and a PISTE account needs a company code
Arthur could not give (07.12.2026). DILA publishes the same funds as open data bulk dumps, without an account,
under the Licence Ouverte / Open Licence of Etalab (https://echanges.dila.gouv.fr/OPENDATA/; data.gouv.fr lists
LEGI and CONSTIT under it). Reuse is free, commercial reuse included; the source and the date of its last
update must be named, and the reuse must not suggest an official character. A bulk dump cannot be searched
where it lies, so its useful part is indexed here:

    LEGI     the articles in force of the codes in force (status VIGUEUR, and VIGUEUR_DIFF for a version
             whose entry into force is deferred), one document per article version (ref = LEGIARTI id)
    CONSTIT  every Conseil constitutionnel decision (ref = CONSTEXT id)

The server never contacts DILA. The index reaches the machine as index update files (``ek``, see
``indeks_ek.py`` at the repository root) built on a workstation or a GitHub runner by ``fr_dila_dizin.py``,
and ``start.sh`` builds the database from them at boot into a temporary file that is renamed into place
only when complete: a reader sees either no index or the whole index, never half of it.

The schema is the documents table every index of this server uses (``indeks_ek.ALANLAR``) with one
keyword search table. No trigram table and no vectors: about 150,000 short articles would cost the
shared machine hundreds of megabytes of page cache for little gain, and the vectors would not fit the
resident budget (fly.toml ``SEMANTIC_RESIDENT_MB``).

Fields per document:

    code article   title "Art. 1240 · Code civil · <section path>", body the text, url the Légifrance
                   article link, date the start of the version, status ETAT, court the LEGITEXT id of the
                   code, subject "code", citation "Art. 1240, Code civil", meta {num, numn, code, fin,
                   nota, type, versions}; the section path is read back from the title (``section``)
    decision       title the decision's title, body its text, url the Légifrance link, date DATE_DEC,
                   status SOLUTION, court "Conseil constitutionnel", subject "constit", citation
                   "Cons. const., décision n° 2024-1116 QPC du 10 janvier 2025", meta {number, nature,
                   ecli, titre_jo, url_cc, nor}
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
INDEX_NAME = "fr-piste-mcp"          # the backend folder: the ek files carry this name

IN_FORCE = ("VIGUEUR", "VIGUEUR_DIFF")
STALE_DAYS = 10                      # an index older than this carries a warning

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
CREATE INDEX IF NOT EXISTS docs_subject_status ON docs(subject, status);
CREATE TABLE IF NOT EXISTS state (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""
SCHEMA_FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
    title, body, citation,
    content='docs', content_rowid='id',
    tokenize="unicode61 remove_diacritics 2"
);
"""
SCHEMA = SCHEMA_DOCS + SCHEMA_FTS

LICENCE = ("Source: DILA open data (%s), Licence Ouverte / Open Licence (Etalab), https://echanges.dila.gouv.fr/OPENDATA/; index of "
           "the dump of %s. Not an official publication: the authentic text is the one published in the Journal "
           "officiel. Check a recent change on Légifrance (url).")

# Text shown to the lawyer: TR, AZ, EN (AL rule, Kurallar 12.11).
SOURCE_LINE = {
    "tr": "Kaynak: DILA açık verisi ({fon}), Licence Ouverte (Etalab); {tarih} tarihli döküm. Resmî metin Journal "
          "officiel'dedir; yakın tarihli bir değişikliği Légifrance bağlantısından teyit edin.",
    "az": "Mənbə: DILA açıq məlumatı ({fon}), Licence Ouverte (Etalab); {tarih} tarixli toplu fayl. Rəsmi mətn Journal "
          "officiel'dədir; yaxın tarixli dəyişikliyi Légifrance keçidindən təsdiqləyin.",
    "en": "Source: DILA open data ({fon}), Licence Ouverte (Etalab); dump of {tarih}. The authentic text is in the Journal "
          "officiel; check a recent change through the Légifrance link.",
}
NOT_READY = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.legifrance.gouv.fr/ (Fransa dizini bu "
          "sunucuda henüz hazır değil.)",
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: https://www.legifrance.gouv.fr/ (Fransa "
          "indeksi bu serverdə hələ hazır deyil.)",
    "en": "WARNING: data could not be retrieved, please verify: https://www.legifrance.gouv.fr/ (the France index "
          "is not ready on this server yet.)",
}
STALE = {
    "tr": "UYARI: Fransa dizini {gun} günlük ({tarih}); sonraki değişiklikler eksik olabilir, teyidiniz gerekli: {url}",
    "az": "XƏBƏRDARLIQ: Fransa indeksi {gun} günlükdür ({tarih}); sonrakı dəyişikliklər əskik ola bilər, təsdiqiniz "
          "tələb olunur: {url}",
    "en": "WARNING: the France index is {gun} days old ({tarih}); later changes may be missing, please verify: {url}",
}
NOT_IN_INDEX_VERSION = {
    "tr": "Bu tarihte yürürlükte olan sürümün metni dizinde yok (dizin yalnız yürürlükteki sürümleri taşır); "
          "metni Légifrance'tan teyit edin: {url}",
    "az": "Bu tarixdə qüvvədə olan versiyanın mətni indeksdə yoxdur (indeks yalnız qüvvədə olan versiyaları "
          "saxlayır); mətni Légifrance'dan təsdiqləyin: {url}",
    "en": "The text of the version in force on that date is not in the index (it holds the versions in force "
          "only); verify the text on Légifrance: {url}",
}

_MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre")
_STOP = frozenset("le la les l de des du d un une et en a à au aux pour par sur dans qui que ou ne pas se sa son "
                  "ses ce cet cette est sont il elle".split())


def article_url(article_id: str) -> str:
    return "https://www.legifrance.gouv.fr/codes/article_lc/%s" % article_id


def constit_url(decision_id: str) -> str:
    return "https://www.legifrance.gouv.fr/cons/id/%s" % decision_id


def date_fr(iso: str) -> str:
    """2025-01-10 -> '10 janvier 2025' (1er for the first day, the French usage)."""
    try:
        d = datetime.date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return "%s %s %d" % ("1er" if d.day == 1 else str(d.day), _MONTHS[d.month - 1], d.year)


def norm_num(num: str) -> str:
    """Article numbers as people type them: 'L. 442-1', 'l442-1', 'L 442-1' -> 'L442-1'; '1240' stays."""
    s = re.sub(r"\s+", "", (num or "").strip()).upper()
    s = re.sub(r"^([A-Z*]+)\.", r"\1", s)
    s = s.replace("ART.", "").replace("ARTICLE", "")
    return s.replace("‑", "-").replace("–", "-")


def stamp_date(stamp: str) -> str:
    """DILA file stamp '20261206-205548' -> '2026-12-06'."""
    m = re.match(r"(\d{4})(\d\d)(\d\d)", stamp or "")
    return "%s-%s-%s" % m.groups() if m else ""


def create(path: str, fts: bool = True) -> None:
    """An empty index with the schema. ``fts=False``: the documents table only; ``build`` adds the search table
    after the documents are in, one bulk pass instead of one search table write per document."""
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    db = sqlite3.connect(path)
    try:
        db.executescript(SCHEMA if fts else SCHEMA_DOCS)
        db.commit()
    finally:
        db.close()


def _indeks_ek() -> Any:
    """``indeks_ek.py`` at the repository root, loaded once under its own name."""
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
    """start.sh: the index from its update files alone. Built in ``<target>.yeni`` and renamed into place only
    when every file applied and the search table is complete; otherwise the old file (or none) stays."""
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
        db.execute("PRAGMA journal_mode=DELETE")      # one file: the rename moves the whole index
    finally:
        db.close()
    if not summary["documents"]:
        _remove(tmp)
        return summary
    os.replace(tmp, target)
    for p in (target + "-wal", target + "-shm"):          # left by an older file, never valid for the new one
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
    summary["ok"] = True
    summary["bytes"] = os.path.getsize(target)
    summary["sure_sn"] = round(time.time() - t0, 1)
    return summary


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
def _fts_expr(query: str, prefix: bool, join: str) -> str:
    words = [w for w in re.split(r"[^\w*]+", query.lower().replace("*", " ")) if len(w) > 1]
    kept = [w for w in words if w not in _STOP] or words
    return (" %s " % join).join('"%s"%s' % (w, "*" if prefix else "") for w in dict.fromkeys(kept))


def search_sql(where: str) -> Tuple[str, str]:
    """The count and page queries of a search. CROSS JOIN keeps the full text index as the outer loop: with a
    plain JOIN SQLite started from docs_court or docs_subject_status and ran the MATCH once per row, 1 to 3 s a
    query instead of milliseconds (measured 07.12.2026 on the full index; tests/test_dila.py checks the plan)."""
    base = "FROM docs_fts f CROSS JOIN docs d ON d.id = f.rowid WHERE docs_fts MATCH ?" + where
    return ("SELECT COUNT(*) " + base,
            "SELECT d.*, snippet(docs_fts, 1, '', '', ' … ', 40) AS snip " + base +
            " ORDER BY bm25(docs_fts, 4.0, 1.0, 2.0) LIMIT ? OFFSET ?")


class Index:
    """Read side of the France index. One connection per thread; the file is only read here."""

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = path or os.environ.get("FR_DILA_INDEX") or DEFAULT_PATH
        self._local = threading.local()

    # -- connection, state -------------------------------------------------- #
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

    def ready(self) -> bool:
        """Complete only when every ek file was applied (indeks_ek writes ``ek`` last)."""
        st = self.state()
        return bool(st.get("ek")) and self.count() > 0

    def count(self, subject: Optional[str] = None) -> int:
        db = self._db()
        if db is None:
            return 0
        try:
            if subject == "code":           # the articles in force; older versions stay with their new status
                sql, params = "SELECT COUNT(*) FROM docs WHERE subject = 'code' AND status IN (?, ?)", IN_FORCE
            elif subject:
                sql, params = "SELECT COUNT(*) FROM docs WHERE subject = ?", (subject,)
            else:
                sql, params = "SELECT COUNT(*) FROM docs", ()
            return int(db.execute(sql, params).fetchone()[0])
        except sqlite3.Error:
            return 0

    def dump_date(self, fund: str) -> str:
        """Date of the newest DILA file applied for a fund ('legi', 'constit')."""
        return stamp_date(self.corpus().get(fund, ""))

    def checked(self) -> str:
        """Date the builder last listed the DILA folders (state ``last_crawl``). CONSTIT publishes a file only
        when there is a new decision, so a dump can be old while the index is current: staleness counts from
        the last check, not from the newest file."""
        return (self.state().get("last_crawl") or "")[:10]

    def source(self, fund: str) -> Dict[str, Any]:
        """The source block every answer from the index carries: dump date, licence, TR AZ EN line, staleness."""
        tarih = self.dump_date(fund)
        name = {"legi": "LEGI", "constit": "CONSTIT"}.get(fund, fund.upper())
        kontrol = self.checked()
        out: Dict[str, Any] = {
            "source": "DILA open data index (%s)" % name, "dump_date": tarih, "checked": kontrol,
            "licence": LICENCE % (name, tarih or "unknown"),
            "source_line": {k: v.format(fon=name, tarih=_tr_date(tarih)) for k, v in SOURCE_LINE.items()}}
        age = _age_days(kontrol or tarih)
        if age is not None and age > STALE_DAYS:
            url = "https://www.legifrance.gouv.fr/"
            out["warning_stale"] = {k: v.format(gun=age, tarih=_tr_date(kontrol or tarih), url=url)
                                    for k, v in STALE.items()}
        return out

    def status(self) -> Dict[str, Any]:
        st = self.state()
        ek = {}
        try:
            ek = json.loads(st.get("ek") or "{}")
        except ValueError:
            pass
        return {"path_present": os.path.isfile(self.path), "ready": self.ready(),
                "code_articles_in_force": self.count("code"), "constit_decisions": self.count("constit"),
                "dumps": {k: stamp_date(v) for k, v in self.corpus().items()},
                "last_crawl": st.get("last_crawl", ""), "updates": ek}

    # -- codes -------------------------------------------------------------- #
    def search(self, query: str, subject: str, *, court: str = "", date_from: str = "", date_to: str = "",
               limit: int = 10, offset: int = 0) -> Tuple[str, int, List[sqlite3.Row]]:
        """Keyword search, strict first: all words, all words as prefixes, then any word. Returns
        (rung, total matches of that rung, rows) with a snippet of the body."""
        db = self._db()
        if db is None:
            return "none", 0, []
        where = " AND d.subject = ?"
        params: List[Any] = [subject]
        if subject == "code":
            where += " AND d.status IN (?, ?)"
            params += list(IN_FORCE)
        if court:
            where += " AND d.court = ?"
            params.append(court)
        if date_from:
            where += " AND d.date >= ?"
            params.append(date_from)
        if date_to:
            where += " AND d.date <= ?"
            params.append(date_to)
        count_sql, rows_sql = search_sql(where)
        for rung, expr in (("all words", _fts_expr(query, False, "AND")),
                           ("all words as prefixes", _fts_expr(query, True, "AND")),
                           ("some words", _fts_expr(query, True, "OR"))):
            if not expr:
                continue
            try:
                total = db.execute(count_sql, [expr] + params).fetchone()[0]
                if not total:
                    continue
                rows = db.execute(rows_sql, [expr] + params + [limit, offset]).fetchall()
            except sqlite3.OperationalError:
                continue
            return rung, int(total), rows
        return "none", 0, []

    def by_ref(self, ref: str) -> Optional[sqlite3.Row]:
        db = self._db()
        if db is None:
            return None
        return db.execute("SELECT * FROM docs WHERE ref = ?", (ref,)).fetchone()

    def article(self, code_id: str, num: str) -> List[sqlite3.Row]:
        """The in-force versions of one article of one code (VIGUEUR first, then VIGUEUR_DIFF)."""
        db = self._db()
        if db is None:
            return []
        return db.execute(
            "SELECT * FROM docs WHERE subject = 'code' AND court = ? AND status IN (?, ?) "
            "AND json_extract(meta, '$.numn') = ? ORDER BY status, date DESC",
            (code_id,) + IN_FORCE + (norm_num(num),)).fetchall()

    def nearby(self, code_id: str, num: str, limit: int = 8) -> List[str]:
        """Article numbers of the code that start like the one asked for (a typo, a missing letter)."""
        db = self._db()
        if db is None:
            return []
        want = norm_num(num)
        rows = db.execute(
            "SELECT json_extract(meta, '$.num') FROM docs WHERE subject = 'code' AND court = ? AND status IN (?, ?) "
            "AND json_extract(meta, '$.numn') LIKE ? LIMIT ?", (code_id,) + IN_FORCE + (want[:4] + "%", limit))
        return [r[0] for r in rows if r[0]]


def _ident(path: str) -> Tuple[int, int]:
    """Changes when start.sh renames a newly built index into place: the open connection is then replaced."""
    st = os.stat(path)
    return st.st_ino, st.st_mtime_ns


def _age_days(iso: str) -> Optional[int]:
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(iso)).days
    except ValueError:
        return None


def _tr_date(iso: str) -> str:
    try:
        return datetime.date.fromisoformat(iso).strftime("%d.%m.%Y")
    except ValueError:
        return iso or "?"


def section(row: sqlite3.Row) -> str:
    """The section path of a code article: the third part of its title."""
    parts = (row["title"] or "").split(" · ", 2)
    return parts[2] if len(parts) == 3 else ""


def meta(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        out = json.loads(row["meta"] or "{}")
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="France DILA index (fr-piste-mcp).")
    alt = p.add_subparsers(dest="cmd", required=True)
    b = alt.add_parser("build", help="build the index from the update files (start.sh)")
    b.add_argument("--ek", required=True, help="folder of the update files, e.g. ek")
    b.add_argument("--target", default=DEFAULT_PATH)
    args = p.parse_args(argv)
    summary = build(args.ek, args.target)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
