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
import functools
import importlib.util
import json
import math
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


@functools.lru_cache(maxsize=100_000)
def _kok(w: str) -> str:
    if len(w) <= 5:
        return w
    for d in _DESINENZE:
        if w.endswith(d) and len(w) - len(d) >= (5 if len(d) >= 5 else 4):
            return w[:-len(d)]
    return w


# T102: a question's words. Ranking and match strength read up to SORGU_SOZCUK of them (T101 cut every text at 16
# distinct words, so a long question lost its end and an article's coverage was read from its first 16 distinct
# words only); one FTS expression takes FTS_SOZCUK (an AND of more never matches, the OR rung still finds them).
SORGU_SOZCUK = 40
FTS_SOZCUK = 24


def _olumsuz(t: str) -> str:
    """'danno non patrimoniale' -> 'danno non_patrimoniale': 'non' is a stop word, and without it the question asks
    for its opposite (T102 T07: CAP art. 137 'Danno patrimoniale' over c.c. art. 2059 'Danni non patrimoniali').
    The joined word searches as the phrase "non patrimoniale" (``_fts``)."""
    return re.sub(r"(?i)\bnon\s+(?=[^\W\d_]{3,})", "non_", t or "")


def _kelimeler(sorgu: str, en_cok: int = SORGU_SOZCUK) -> List[str]:
    t = _olumsuz((sorgu or "").lower().replace("’", "'").replace("*", " "))
    ws = [w for w in re.split(r"[^\w]+", t) if len(w) > 1]
    kalan = [w for w in ws if w not in _STOP] or ws
    return list(dict.fromkeys(kalan))[:en_cok]


def _fts(words: Sequence[str], prefix: bool, join: str, kok: bool = False) -> str:
    out = []
    for w in words:
        k = _kok(w) if kok else w
        k = k.replace('"', "")
        out.append('"%s"%s' % ("non " + k[4:] if k.startswith("non_") else k, "*" if prefix else ""))
    return (" %s " % join).join(dict.fromkeys(out))


HAVUZ = 200          # candidates re-ranked per search (bm25 order first)


def _koks(metin_: str) -> List[str]:
    return [_kok(w) for w in _kelimeler(metin_)]


def _soru_koks(words: Sequence[str]) -> List[str]:
    """The question's stems for ranking and strength ('non X' already joined by ``_kelimeler``)."""
    return list(dict.fromkeys(_kok(w) for w in _kelimeler(" ".join(words))))


def _tum_koks(metin_: str) -> List[str]:
    """Every word of a text as a stem, in order (stop words out). _koks keeps a query's first 16 words only."""
    t = (metin_ or "").lower().replace("’", "'")
    return [_kok(w) for w in re.split(r"[^\w]+", t) if len(w) > 1 and w not in _STOP]


def _esit(a: str, b: str) -> bool:
    """Two stems name the same word: equal, one a prefix of the other, or the same first six letters
    ('risolubilita', 'risoluzione')."""
    return (a == b or a.startswith(b) or b.startswith(a) or (len(a) >= 6 and len(b) >= 6 and a[:6] == b[:6])
            or (len(a) == len(b) == 5 and a[:4] == b[:4] and a[4] in "aeio" and b[4] in "aeio"))


# rerank weights: article coverage, heading coverage, heading precision, bm25 order, heading F1 (T102).
# Grid on Quality sets: F1 beats coverage plus precision; it keeps a short exact heading (c.c.ons. 52) in the top 3
RERANK = (3.0, 0.0, 0.0, 0.5, 3.0)
# heading F-beta: beta under 1 weighs the heading's precision over its coverage of the question
BETA = 0.7
# T102 r2: share of the question's weight an article must cover to be a strong match
KAPSAM_ESIGI = 0.75


def _agirlik(q: Sequence[str], agirlik: Optional[Dict[str, float]]) -> Dict[str, float]:
    return {k: (agirlik or {}).get(k, 1.0) for k in q}


class _Kume:
    """An article's stems with ``_esit`` lookups in a few steps (T101 compared every query stem with every stem)."""

    __slots__ = ("kume", "bas")

    def __init__(self, stems: Sequence[str]) -> None:
        self.kume = set(stems)
        self.bas: Dict[str, List[str]] = {}
        for t in self.kume:
            self.bas.setdefault(t[:2], []).append(t)

    def var(self, k: str) -> bool:
        return k in self.kume or any(_esit(k, t) for t in self.bas.get(k[:2], ()))


def _baslik_ve_govde(r: Any) -> Tuple[str, str]:
    baslik = (r["title"] or "").split(" · ", 1)[1] if " · " in (r["title"] or "") else ""
    return baslik, (r["body"] or "")[:20000]


def _ilk_cumle(govde: str) -> str:
    """A heading for an article that has none (the Costituzione, implementing rules): its first sentence, 25 words
    at most. 'Il diritto di sciopero si esercita nell'ambito delle leggi che lo regolano.' names Cost. art. 40."""
    cumle = re.split(r"(?<=[.;:])\s", govde.strip(), maxsplit=1)[0]
    return " ".join(cumle.split()[:25])


SINIR = "\x00"


def _yakin_ciftler(q: Sequence[str], tk: Sequence[str], pencere: int = 3) -> List[Tuple[str, str]]:
    """The question's consecutive stem pairs that stand within ``pencere`` words of each other in ``tk`` (T101 QA F2
    strength rule; T102 r2 also a ranking term). One pass over the text: each word is matched against the question's
    stems once (cached per distinct word)."""
    ciftler = list(zip(q, q[1:]))
    if not ciftler or not tk:
        return []
    onbellek: Dict[str, frozenset] = {}
    eslesen = []
    for t in tk:
        m = onbellek.get(t)
        if m is None:
            m = onbellek[t] = frozenset(k for k in q if _esit(k, t))
        eslesen.append(m)
    bulunan = set()
    for i, a_m in enumerate(eslesen):
        if not a_m:
            continue
        for j in range(i + 1, min(len(eslesen), i + 1 + pencere)):
            if tk[j] == SINIR:
                break
            for a, b in ciftler:
                if a in a_m and b in eslesen[j]:
                    bulunan.add((a, b))
    return [c for c in ciftler if c in bulunan]


def rerank(words: Sequence[str], rows: Sequence[Any], agirlik: Optional[Dict[str, float]] = None) -> List[Any]:
    """bm25 alone ranks a long article naming every word once over the article whose heading is the question
    ('Diritto di recesso', c. consumo art. 52, under 'Esercizio del diritto di recesso dai contratti a distanza
    conclusi ...'). Score = weighted share of the query's stems found in the article + weighted share found in its
    heading + share of the heading's words the query names + a small order term (bm25 order, strict rung first);
    ties keep that order. ``agirlik``: stem -> weight (``Index.agirlik``, rarer in the index weighs more: T102,
    'risarcimento del danno causato da animali' is about animals, c.c. art. 2052, not about 'risarcimento del
    danno', c.c. art. 1223)."""
    q = _soru_koks(words)
    if not q or not rows:
        return list(rows)
    w = _agirlik(q, agirlik)
    top = sum(w.values()) or 1.0
    puan = []
    qk = _Kume(q)
    for i, r in enumerate(rows):
        baslik, govde = _baslik_ve_govde(r)
        hk = _tum_koks(_olumsuz(baslik or _ilk_cumle(govde)))
        hkume = _Kume(hk)
        icerik = _Kume(hk + _tum_koks(_olumsuz(govde)))
        kapsama = sum(w[k] for k in q if icerik.var(k)) / top
        baslikta = sum(w[k] for k in q if hkume.var(k)) / top
        hassasiyet = (sum(1 for k in hk if qk.var(k)) / len(hk) if hk else 0.0)
        b2 = BETA * BETA
        f1 = ((1 + b2) * baslikta * hassasiyet / (b2 * hassasiyet + baslikta)) if baslikta + hassasiyet else 0.0
        puan.append((-(RERANK[0] * kapsama + RERANK[1] * baslikta + RERANK[2] * hassasiyet + RERANK[4] * f1
                       + RERANK[3] / (1 + i / 10.0)), i))
    return [rows[i] for _, i in sorted(puan)]


def eslesme_gucu(words: Sequence[str], row: Any, agirlik: Optional[Dict[str, float]] = None) -> str:
    """'strong' or 'weak' (T101 QA F2). A hit is weak when the query's words only occur somewhere in the article:
    'violazione dei dati personali notifica al Garante' finds all five words in the Codice della strada art. 201
    (notifying traffic fines), yet the article is not about personal data. A hit is strong when its heading names
    half of the query's stems by weight (two stems at least) or three of them ('Risarcimento per fatto illecito'
    for a seven stem question, T101 QA F5), or when half of the query's consecutive stem pairs, by weight, stand
    within three words of each other in the article, or when the act's own name carries a query stem and at least
    one pair stands together. T102: weights from ``Index.agirlik`` (a heading naming only the question's common
    words, 'provvedimento amministrativo' of 'obbligo di motivazione del provvedimento amministrativo', no longer
    makes a hit strong). T102 r2 (Quality r1 F1, wrong strong first results on questions the weights never saw):
    never strong when the article covers under KAPSAM_ESIGI of the question's weight ('responsabilità dei genitori
    per i danni causati dai figli minori' and c.c. art. 330, parental authority, no damage); a heading naming two
    stems is strong only when one is the question's rarest ('addebito della separazione al coniuge' and c.c. art.
    585, 'Successione del coniuge separato'); the pair rule needs two pairs standing together ('termine per
    proporre appello' and c.p.p. art. 322-bis, where only 'proporre appello' stands). Weak is a caution for the
    reader, not a verdict: the article may still be the rule. Measured on Quality's sets and on 22 questions
    Engineering wrote before changing the rule (T102 evidence)."""
    q = _soru_koks(words)
    if not q or row is None:
        return "weak"
    w = _agirlik(q, agirlik)
    top = sum(w.values()) or 1.0
    baslik_tam = row["title"] or ""
    yasa, _, baslik = baslik_tam.partition(" · ")
    hs = set(_tum_koks(_olumsuz(baslik)))
    # T102 r2: the heading's last word and the text's first word are not neighbours ('... coniuge separato' + 'Il
    # coniuge ...' made the pair 'separazione, coniuge' of c.c. art. 585); SINIR matches no stem
    tk = _tum_koks(_olumsuz(baslik)) + [SINIR] + _tum_koks(_olumsuz((row["body"] or "")[:20000]))
    hk = _Kume(list(hs))
    baslikta = [k for k in q if hk.var(k)]
    # a heading of three or more stems that are all the question's ('Risarcimento per fatto illecito' for Quality's
    # S1k, T101 QA F5) is the question's subject whatever else the question says: strong
    qk = _Kume(q)
    if len(baslikta) >= 3 and hs and all(qk.var(h) for h in hs):
        return "strong"
    icerik = _Kume(tk)
    if sum(w[k] for k in q if icerik.var(k)) / top < KAPSAM_ESIGI:
        return "weak"
    pay = sum(w[k] for k in baslikta) / top
    nadir = max(q, key=lambda k: w[k])
    tam = all(qk.var(h) for h in hs)                  # every heading word is the question's ('Responsabilita' del debitore')
    if (pay >= 0.5 and len(baslikta) >= min(2, len(q)) and (nadir in baslikta or tam)) or len(baslikta) >= 3:
        return "strong"
    yasa_payi = any(any(_esit(k, x) for x in _koks(yasa or "")) for k in q)
    ciftler = list(zip(q, q[1:]))
    if not ciftler:
        return "strong" if yasa_payi else "weak"
    tutan = _yakin_ciftler(q, tk)
    cift_top = sum((w[a] + w[b]) / 2 for a, b in ciftler) or 1.0
    if (len(tutan) >= min(2, len(ciftler)) and sum((w[a] + w[b]) / 2 for a, b in tutan) / cift_top >= 0.5) or (
            yasa_payi and tutan):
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
        # T102: the candidates of all three rungs, strict first. T101 stopped at the first rung with a hit, so an
        # article that words the question differently never met the re-ranking: 'contratto di appalto difformita'
        # e vizi dell'opera' found all five words in a regulation and never saw c.c. art. 1667, 'Difformita' e vizi
        # dell'opera', whose text does not say 'contratto'.
        fw = words[:FTS_SOZCUK]
        havuz: List[sqlite3.Row] = []
        kademe: Dict[int, str] = {}
        toplam = 0
        for rung, expr in (("all words", _fts(fw, False, "AND")),
                           ("all stems", _fts(fw, True, "AND", kok=True)),
                           ("some stems", _fts(fw, True, "OR", kok=True))):
            try:
                total = db.execute(count_sql, [expr] + params).fetchone()[0]
                if not total:
                    continue
                rows = db.execute(rows_sql, [expr] + params + [HAVUZ, 0]).fetchall()
            except sqlite3.OperationalError:
                continue
            toplam = max(toplam, int(total))            # the OR rung holds every article the others hold
            for r in rows:
                if r["id"] not in kademe:
                    kademe[r["id"]] = rung
                    havuz.append(r)
        if not havuz:
            return "none", 0, []
        havuz = rerank(words, havuz, self.agirlik(words))
        # T102 r2 (Quality K3): ``match`` is the rung of the first result; ``total`` the articles any rung found
        return kademe[havuz[0]["id"]], toplam, havuz[offset:offset + limit]

    def agirlik(self, words: Sequence[str]) -> Dict[str, float]:
        """Stem -> weight for ranking and strength: ln(N / articles holding the stem), at least 0.25 (T102). A stem
        no article holds weighs as one held by a single article. Cached per index file."""
        db = self._db()
        if db is None:
            return {}
        anahtar = _ident(self.path)
        if getattr(self, "_agirlik_anahtar", None) != anahtar:
            self._agirlik_onbellek: Dict[str, float] = {}
            self._agirlik_anahtar = anahtar
            self._agirlik_n = int(db.execute("SELECT COUNT(*) FROM docs").fetchone()[0]) or 1
        out: Dict[str, float] = {}
        for k in _soru_koks(words):
            if k not in self._agirlik_onbellek:
                ifade = _fts([k], True, "AND")
                try:
                    df = int(db.execute("SELECT COUNT(*) FROM docs_fts WHERE docs_fts MATCH ?", (ifade,)).fetchone()[0])
                except sqlite3.OperationalError:
                    df = 0
                self._agirlik_onbellek[k] = max(0.25, math.log(self._agirlik_n / max(1, df)))
            out[k] = self._agirlik_onbellek[k]
        return out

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
