"""Build the France index (fr_dila.py) from DILA's open data dumps and turn it into index update files. Stdlib only.

Runs on a workstation or a GitHub runner, never on the server. DILA publishes, without an account and under
the Licence Ouverte 2.0, one full dump per fund (``Freemium_<fund>_global_<stamp>.tar.gz``) and a delta for
each working day (``<FUND>_<stamp>.tar.gz``) at https://echanges.dila.gouv.fr/OPENDATA/<FUND>/.

    python fr_dila_dizin.py indir  --fon LEGI --klasor DIR [--tam] [--sonra 20261108-140000]
    python fr_dila_dizin.py isle   --db is.db DOSYA.tar.gz ...            # full dump first, then deltas in order
    python fr_dila_dizin.py ek     --yeni is.db [--taban taban.db] --klasor ek/ [--tarih 2026-12-07]
    python fr_dila_dizin.py gunluk --ek-klasor ek/ --klasor indirilen/ --cikti yeni_ek/

``isle`` keeps, from LEGI, the articles of the codes in force whose version is in force (VIGUEUR or
VIGUEUR_DIFF), and from CONSTIT every decision. A delta that changes an article already in the working
database is applied whatever its new status (an article replaced by a new version becomes MODIFIE, an
abrogated one ABROGE): documents are never deleted, because index update files carry no deletions
(``indeks_ek.uret``). A file on a delta's deletion list becomes status SUPPRIME.

``ek`` writes the documents that differ between a base and the working database as index update files,
split so that every file stays under the limits of ``indeks_ek`` and under GitHub's 50 MB warning.

``gunluk`` is the refresh: it rebuilds the base from the update files already published, downloads the
deltas DILA published after the base's stamps, applies them and writes one new update file. It needs no
state of its own. If DILA has published a new full dump and removed the deltas between, it stops with exit
code 2: the refresh then starts again from the new full dump (``isle`` and ``ek`` against the base).

Requests to DILA pass the server's own source limit (``arthur-tr-hukuk-mcp/sinir.py``): at least 2 s between
requests after the previous one ended, one at a time, a daily ceiling, Retry-After honoured, a pause after
3 errors in a row. A download is one request. Archives are read as data: XML parsed, nothing executed,
nothing extracted to disk.
"""

from __future__ import annotations

import argparse
import gzip
import html
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import fr_dila  # noqa: E402


def _yukle(ad: str, yol: str) -> Any:
    mod = sys.modules.get(ad)
    if mod is not None:
        return mod
    spec = importlib.util.spec_from_file_location(ad, yol)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[ad] = mod
    spec.loader.exec_module(mod)
    return mod


indeks_ek = _yukle("indeks_ek", os.path.join(ROOT, "indeks_ek.py"))

BASE = "https://echanges.dila.gouv.fr/OPENDATA/"
UA = "Arthur/1.0 (arthurlegal-mcp, DILA open data; +https://github.com/beerbottle90/arthurlegal-mcp)"
FONLAR = ("LEGI", "CONSTIT")
UYE_SINIRI = 32 * 1024 * 1024          # one XML file; the largest LEGI article is far smaller
DOSYA_HEDEF = 45 * 1024 * 1024         # compressed bytes per update file (GitHub warns at 50 MB)
ACIK_HEDEF = 12 * 1024 * 1024          # uncompressed bytes per update file: applying one reads it whole and parses
                                       # it (about 5 times its size in memory, measured 07.12.2026) on a 1 GB machine
                                       # that also serves; indeks_ek allows 512 MB
_DAMGA = re.compile(r"(\d{8}-\d{6})")


# --------------------------------------------------------------------------- #
# Text
# --------------------------------------------------------------------------- #
def duz(html_text: str) -> str:
    """DILA's HTML fragment as plain text: paragraphs and line breaks kept, table cells separated."""
    t = html_text or ""
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", t)
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", t)
    t = re.sub(r"(?i)</t[dh]>", " | ", t)
    t = re.sub(r"(?i)</tr>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def _ic(xml: str, etiket: str) -> str:
    m = re.search(r"<%s>(.*?)</%s>" % (etiket, etiket), xml, re.S)
    return html.unescape(m.group(1)).strip() if m else ""


def _icerik(xml: str, kap: str) -> str:
    """Raw content of <kap><CONTENU>...</CONTENU></kap> (the HTML fragment), or ''."""
    m = re.search(r"<%s>\s*<CONTENU>(.*?)</CONTENU>\s*</%s>" % (kap, kap), xml, re.S)
    return m.group(1) if m else ""


def _attr(etiket: str) -> Dict[str, str]:
    return {k: html.unescape(v) for k, v in re.findall(r'(\w+)="([^"]*)"', etiket)}


# --------------------------------------------------------------------------- #
# LEGI
# --------------------------------------------------------------------------- #
_YOL_MADDE = re.compile(r"/code_et_TNC_en_vigueur/code_en_vigueur/LEGI/TEXT/(?:\d\d/){5}(LEGITEXT\d{12})/article/"
                        r"(?:LEGI/ARTI/(?:\d\d/){5})?(LEGIARTI\d{12})(?:\.xml)?$")


def _bolum(baglam: str) -> Tuple[str, str, str]:
    """(code title, LEGITEXT id, section path) from the CONTEXTE block, current titles chosen."""
    try:
        kok = ET.fromstring(baglam)
    except ET.ParseError:
        return "", "", ""
    metin = kok.find("TEXTE")
    if metin is None:
        return "", "", ""
    basliklar = metin.findall("TITRE_TXT")
    secilen = _guncel(basliklar)
    kod = (secilen.get("c_titre_court") or (secilen.text or "")).strip() if secilen is not None else ""
    kod_id = (secilen.get("id_txt") if secilen is not None else "") or metin.get("cid", "")
    yol: List[str] = []
    tm = metin.find("TM")
    while tm is not None:
        t = _guncel(tm.findall("TITRE_TM"))
        if t is not None and (t.text or "").strip():
            yol.append(re.sub(r"\s+", " ", t.text.strip()))
        tm = tm.find("TM")
    return kod, kod_id, " > ".join(yol)


def _guncel(ogeler: Sequence[ET.Element]) -> Optional[ET.Element]:
    if not ogeler:
        return None
    acik = [o for o in ogeler if (o.get("fin") or "").startswith("2999")]
    return (acik or list(ogeler))[-1]


def legi_madde(xml: str) -> Optional[Dict[str, Any]]:
    """One LEGI article file as an index document, or None if it is not an article."""
    if "<ARTICLE>" not in xml[:400]:
        return None
    aid = _ic(xml, "ID")
    if not re.fullmatch(r"LEGIARTI\d{12}", aid):
        return None
    num = _ic(xml, "NUM")
    durum = _ic(xml, "ETAT")
    bas, son = _ic(xml, "DATE_DEBUT"), _ic(xml, "DATE_FIN")
    m = re.search(r"<CONTEXTE>.*?</CONTEXTE>", xml, re.S)
    kod, kod_id, bolum = _bolum(m.group(0)) if m else ("", "", "")
    surumler = [{"id": a.get("id", ""), "status": a.get("etat", ""), "from": a.get("debut", ""),
                 "until": "" if (a.get("fin") or "").startswith("2999") else a.get("fin", "")}
                for a in (_attr(e) for e in re.findall(r"<LIEN_ART\s[^>]*>", xml))][:40]
    metin = duz(_icerik(xml, "BLOC_TEXTUEL"))
    nota = duz(_icerik(xml, "NOTA"))[:4000]
    etiket = ("Art. %s" % num) if num else "Article"
    return {
        "ref": aid,
        "title": " · ".join(p for p in (etiket, kod, bolum) if p)[:20000],
        "body": metin,
        "url": fr_dila.article_url(aid),
        "lang": "fr",
        "date": bas,
        "status": durum,
        "court": kod_id,
        "subject": "code",
        "citation": ("%s, %s" % (etiket, kod)).strip(", ")[:8000],
        # The section path is in the title only (fr_dila.section reads it back): 50 MB less than twice.
        "meta": {"num": num, "numn": fr_dila.norm_num(num), "code": kod, "fin": "" if son.startswith("2999") else son,
                 "nota": nota, "type": _ic(xml, "TYPE"), "versions": surumler},
    }


# --------------------------------------------------------------------------- #
# CONSTIT
# --------------------------------------------------------------------------- #
def constit_karar(xml: str) -> Optional[Dict[str, Any]]:
    if "<TEXTE_JURI_CONSTIT>" not in xml[:400]:
        return None
    did = _ic(xml, "ID")
    if not re.fullmatch(r"CONSTEXT\d{12}", did):
        return None
    numero, nature = _ic(xml, "NUMERO"), _ic(xml, "NATURE")
    tarih = _ic(xml, "DATE_DEC")
    baslik = _ic(xml, "TITRE")
    atif = "Cons. const., décision n° %s %s du %s" % (numero, nature, fr_dila.date_fr(tarih))
    return {
        "ref": did,
        "title": ("Décision n° %s %s du %s · %s" % (numero, nature, fr_dila.date_fr(tarih), baslik))[:20000],
        "body": duz(_icerik(xml, "BLOC_TEXTUEL")),
        "url": fr_dila.constit_url(did),
        "lang": "fr",
        "date": tarih,
        "status": _ic(xml, "SOLUTION"),
        "court": _ic(xml, "JURIDICTION") or "Conseil constitutionnel",
        "subject": "constit",
        "citation": re.sub(r"\s+", " ", atif).strip(),
        "meta": {"number": numero, "nature": nature, "title": baslik, "ecli": _ic(xml, "ECLI"),
                 "titre_jo": _ic(xml, "TITRE_JO"), "url_cc": _ic(xml, "URL_CC"), "nor": _ic(xml, "NOR")},
    }


# --------------------------------------------------------------------------- #
# Archives
# --------------------------------------------------------------------------- #
def arsiv_turu(yol: str) -> Tuple[str, str, bool]:
    """('legi'|'constit', stamp, full?) from the DILA file name."""
    ad = os.path.basename(yol)
    damga = _DAMGA.search(ad)
    if not damga:
        raise ValueError("DILA dosya adı değil: %s" % ad)
    kucuk = ad.lower()
    for fon in ("legi", "constit"):
        if kucuk.startswith("freemium_%s_global_" % fon) or kucuk.startswith("%s_" % fon):
            return fon, damga.group(1), kucuk.startswith("freemium_")
    raise ValueError("desteklenmeyen fon: %s" % ad)


def uyeler(yol: str, sec: Optional[Callable[[str], bool]] = None) -> Iterator[Tuple[str, bytes]]:
    """(name, bytes) of the regular files of an archive, in archive order, without extracting.

    The archive is read as a stream and the member list is emptied after every file: the LEGI dump has
    millions of files and ``tarfile`` would otherwise keep a header object for each (gigabytes). Only the
    files ``sec`` accepts are read."""
    with tarfile.open(yol, "r|gz") as t:
        for m in t:
            try:
                if not m.isfile() or m.size > UYE_SINIRI or (sec is not None and not sec(m.name)):
                    continue
                fh = t.extractfile(m)
                if fh is not None:
                    yield m.name, fh.read()
            finally:
                t.members = []


def is_db(yol: str) -> sqlite3.Connection:
    """The working database: the index schema without its search table (only ``indeks_ek.uret`` reads it)."""
    db = sqlite3.connect(yol, isolation_level=None)
    db.executescript(fr_dila.SCHEMA_DOCS)
    return db


def _yaz(db: sqlite3.Connection, belge: Dict[str, Any]) -> None:
    alanlar = indeks_ek.ALANLAR
    degerler = [belge[a] if a != "meta" else json.dumps(belge["meta"], ensure_ascii=False, sort_keys=True)
                for a in alanlar]
    db.execute("INSERT INTO docs(%s) VALUES(%s) ON CONFLICT(ref) DO UPDATE SET %s" % (
        ", ".join(alanlar), ", ".join("?" * len(alanlar)),
        ", ".join("%s = excluded.%s" % (a, a) for a in alanlar[1:])), degerler)


def _var(db: sqlite3.Connection, ref: str) -> bool:
    return db.execute("SELECT 1 FROM docs WHERE ref = ?", (ref,)).fetchone() is not None


def isle(db: sqlite3.Connection, yol: str, log=print) -> Dict[str, Any]:
    """Apply one DILA archive (full or delta) to the working database. Order matters: full dump, then deltas."""
    fon, damga, tam = arsiv_turu(yol)
    onceki = json.loads(_durum(db).get("corpus") or "{}")
    if not tam and onceki.get(fon, "") >= damga:
        log("%s: zaten uygulanmış (%s <= %s), atlandı" % (os.path.basename(yol), damga, onceki.get(fon)))
        return {"dosya": os.path.basename(yol), "atlandi": True}
    sayac = {"dosya": os.path.basename(yol), "yazilan": 0, "yururlukte_degil_atlanan": 0, "silinen": 0,
             "okunamayan": 0}
    t0 = time.time()
    def sec(ad: str) -> bool:
        if ad.endswith(".dat"):
            return "suppression" in ad
        if not ad.endswith(".xml"):
            return False
        return bool(_YOL_MADDE.search(ad)) if fon == "legi" else "/CONS/TEXT/" in ad

    db.execute("BEGIN")
    for ad, veri in uyeler(yol, sec):
        if ad.endswith(".dat") and "suppression" in ad:
            sayac["silinen"] += _silme_listesi(db, fon, veri.decode("utf-8", "replace"))
            continue
        if not ad.endswith(".xml"):
            continue
        if fon == "legi":
            if not _YOL_MADDE.search(ad):
                continue
            belge = legi_madde(veri.decode("utf-8", "replace"))
            if belge is None:
                sayac["okunamayan"] += 1
                continue
            if belge["status"] not in fr_dila.IN_FORCE and not _var(db, belge["ref"]):
                sayac["yururlukte_degil_atlanan"] += 1
                continue
        else:
            if "/CONS/TEXT/" not in ad:
                continue
            belge = constit_karar(veri.decode("utf-8", "replace"))
            if belge is None:
                sayac["okunamayan"] += 1
                continue
        _yaz(db, belge)
        sayac["yazilan"] += 1
    onceki[fon] = damga
    son = max((v for v in onceki.values()), default=damga)
    _durum_yaz(db, {"corpus": json.dumps(onceki, sort_keys=True),
                    "last_crawl": "%s-%s-%sT%s:%s:%s" % (son[:4], son[4:6], son[6:8], son[9:11], son[11:13], son[13:15]),
                    "coverage": "DILA LEGI: articles in force of the codes in force; DILA CONSTIT: all decisions"})
    db.execute("COMMIT")
    sayac["sure_sn"] = round(time.time() - t0, 1)
    log(json.dumps(sayac, ensure_ascii=False))
    return sayac


def _silme_listesi(db: sqlite3.Connection, fon: str, metin: str) -> int:
    """Lines of liste_suppression_<fund>.dat name removed files; known documents become SUPPRIME."""
    n = 0
    for satir in metin.splitlines():
        m = re.search(r"((?:LEGIARTI|CONSTEXT)\d{12})", satir)
        if not m:
            continue
        if fon == "legi" and "/code_en_vigueur/" not in satir:
            continue
        n += db.execute("UPDATE docs SET status = 'SUPPRIME' WHERE ref = ? AND status != 'SUPPRIME'",
                        (m.group(1),)).rowcount
    return n


def _durum(db: sqlite3.Connection) -> Dict[str, str]:
    return {r[0]: r[1] for r in db.execute("SELECT k, v FROM state")}


def _durum_yaz(db: sqlite3.Connection, degerler: Dict[str, str]) -> None:
    for k, v in degerler.items():
        db.execute("INSERT OR REPLACE INTO state(k, v) VALUES(?, ?)", (k, v))


# --------------------------------------------------------------------------- #
# Update files
# --------------------------------------------------------------------------- #
def ek_yaz(yeni: str, klasor: str, taban: Optional[str] = None, tarih: Optional[str] = None,
           log=print, dolu: Sequence[str] = ()) -> List[str]:
    """The documents that differ from the base as update files in ``klasor``; returns the paths written.
    ``dolu``: names already taken elsewhere (the published update files), so a refresh written to an empty
    folder on the same day as an earlier file gets the next free name instead of overwriting it."""
    tarih = tarih or time.strftime("%Y-%m-%d", time.gmtime())
    gecici = None
    if not taban:
        gecici = tempfile.mkdtemp(prefix="fr-taban-")
        taban = os.path.join(gecici, "bos.db")
        is_db(taban).close()
    try:
        baslik, belgeler = indeks_ek.uret(taban, yeni, fr_dila.INDEX_NAME, tarih)
        tdb = indeks_ek.salt_okunur(taban)
        taban_refler = {r[0] for r in tdb.execute("SELECT ref FROM docs")}
        tdb.close()
    finally:
        if gecici:
            shutil.rmtree(gecici, ignore_errors=True)
    if not belgeler:
        log("değişen belge yok; ek dosyası yazılmadı")
        return []
    os.makedirs(klasor, exist_ok=True)
    yazilan: List[str] = []
    parca: List[Dict[str, Any]] = []
    boyut = 0
    gruplar: List[List[Dict[str, Any]]] = []
    for b in belgeler:
        n = len(json.dumps(b, ensure_ascii=False).encode("utf-8"))
        if parca and (boyut + n > ACIK_HEDEF or len(parca) >= indeks_ek.BELGE_SINIRI):
            gruplar.append(parca)
            parca, boyut = [], 0
        parca.append(b)
        boyut += n
    gruplar.append(parca)
    while gruplar:
        grup = gruplar.pop(0)
        ad = indeks_ek.sonraki_ad(list(os.listdir(klasor)) + [os.path.basename(x) for x in dolu], tarih)
        yol = os.path.join(klasor, ad)
        yeni_n = sum(1 for b in grup if b["ref"] not in taban_refler)
        indeks_ek.dosya_yaz(yol, dict(baslik, yeni=yeni_n, degisen=len(grup) - yeni_n), grup)
        if os.path.getsize(yol) > DOSYA_HEDEF and len(grup) > 1:
            os.remove(yol)                              # too large compressed: halve and write again
            yarim = len(grup) // 2
            gruplar[:0] = [grup[:yarim], grup[yarim:]]
            continue
        indeks_ek.dosya_oku(yol, fr_dila.INDEX_NAME)     # written file reads back and validates
        log("%s: %d belge, %.1f MB" % (ad, len(grup), os.path.getsize(yol) / 1e6))
        yazilan.append(yol)
    return yazilan


# --------------------------------------------------------------------------- #
# Download (through the source limit)
# --------------------------------------------------------------------------- #
def _sinir() -> Any:
    """The server's source limit, the one module every live source passes (arthur-tr-hukuk-mcp/sinir.py)."""
    return _yukle("sinir", os.path.join(ROOT, "arthur-tr-hukuk-mcp", "sinir.py"))


def _istek(url: str, hedef: Optional[str] = None, zaman_asimi: int = 120) -> Tuple[int, bytes]:
    sinir = _sinir()
    kapi = sinir.al(url)
    try:
        kapi.gir()
    except sinir.SinirDoldu as exc:
        raise RuntimeError(str(exc)) from None
    durum, ra = 0, None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=zaman_asimi) as r:
            durum = r.status
            if hedef is None:
                return durum, r.read(4 * 1024 * 1024)
            beklenen = int(r.headers.get("Content-Length") or 0)
            t0, alinan = time.time(), 0
            with open(hedef + ".part", "wb") as f:
                while True:
                    parca = r.read(1 << 20)
                    if not parca:
                        break
                    f.write(parca)
                    alinan += len(parca)
            if beklenen and alinan != beklenen:
                raise RuntimeError("eksik indirme: %d / %d bayt" % (alinan, beklenen))
            os.replace(hedef + ".part", hedef)
            sure = max(0.001, time.time() - t0)
            print("indirildi %s: %.1f MB, %.0f sn, %.2f MB/sn" % (os.path.basename(hedef), alinan / 1e6, sure,
                                                                   alinan / sure / 1e6), flush=True)
            return durum, b""
    except urllib.error.HTTPError as exc:
        durum, ra = exc.code, exc.headers.get("Retry-After") if exc.headers else None
        raise RuntimeError("HTTP %s: %s" % (exc.code, url)) from None
    except (urllib.error.URLError, OSError) as exc:
        durum = 0
        raise RuntimeError("bağlantı hatası: %s (%s)" % (url, exc)) from None
    finally:
        kapi.cik(durum, ra)


def liste(fon: str) -> List[Tuple[str, str, str]]:
    """(file name, last modified, size label) of a fund's folder, from the server's directory listing."""
    _, govde = _istek(BASE + fon + "/")
    metin = govde.decode("latin-1")
    return re.findall(r'<a href="([^"?/][^"/]*\.tar\.gz)">[^<]*</a>\s+(\d{4}-\d\d-\d\d \d\d:\d\d)\s+(\S+)', metin)


def indir(fon: str, klasor: str, tam: bool = False, sonra: str = "", en_cok: int = 60) -> List[str]:
    """Download the full dump (``tam``) or the deltas newer than ``sonra``, oldest first."""
    os.makedirs(klasor, exist_ok=True)
    dosyalar = [ad for ad, _, _ in liste(fon)]
    if tam:
        secilen = [ad for ad in dosyalar if ad.lower().startswith("freemium_")][-1:]
    else:
        secilen = sorted((ad for ad in dosyalar if not ad.lower().startswith("freemium_")
                          and _DAMGA.search(ad) and _DAMGA.search(ad).group(1) > sonra),
                         key=lambda a: _DAMGA.search(a).group(1))
    if len(secilen) > en_cok:
        raise RuntimeError("%d dosya, sınır %d: önce tam döküm gerekir mi bakın" % (len(secilen), en_cok))
    yazilan = []
    for ad in secilen:
        hedef = os.path.join(klasor, ad)
        if not os.path.exists(hedef):
            _istek(BASE + fon + "/" + ad, hedef, zaman_asimi=600)
        yazilan.append(hedef)
    return yazilan


def bosluk_var(fon: str, sonra: str) -> bool:
    """True when the newest full dump is newer than our stamp and the deltas between are gone."""
    dosyalar = [ad for ad, _, _ in liste(fon)]
    tamlar = [_DAMGA.search(a).group(1) for a in dosyalar if a.lower().startswith("freemium_") and _DAMGA.search(a)]
    deltalar = sorted(_DAMGA.search(a).group(1) for a in dosyalar
                      if not a.lower().startswith("freemium_") and _DAMGA.search(a))
    if not tamlar or max(tamlar) <= sonra:
        return False
    return not deltalar or deltalar[0] > max(sonra, "")


# --------------------------------------------------------------------------- #
# Refresh
# --------------------------------------------------------------------------- #
def taban_kur(ek_klasoru: str, yol: str) -> Dict[str, Any]:
    """The base: the published update files applied to an empty working database."""
    is_db(yol).close()
    return indeks_ek.uygula(yol, ek_klasoru, fr_dila.INDEX_NAME)


def _simdi() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def gunluk(ek_klasoru: str, klasor: str, cikti: str, tarih: Optional[str] = None) -> int:
    calisma = tempfile.mkdtemp(prefix="fr-gunluk-")
    try:
        taban = os.path.join(calisma, "taban.db")
        ozet = taban_kur(ek_klasoru, taban)
        if ozet.get("atlanan") or ozet.get("hata"):
            print("taban kurulamadı: %s" % ozet, file=sys.stderr)
            return 1
        db = sqlite3.connect(taban)
        corpus = json.loads(_durum(db).get("corpus") or "{}")
        db.close()
        yeni = os.path.join(calisma, "yeni.db")
        shutil.copyfile(taban, yeni)
        db = is_db(yeni)
        for fon in FONLAR:
            sonra = corpus.get(fon.lower(), "")
            if not sonra:
                print("%s tabanda yok: önce tam döküm (isle, ek)" % fon, file=sys.stderr)
                return 2
            if bosluk_var(fon, sonra):
                print("%s: yeni tam döküm var, aradaki deltalar kalkmış: tam dökümden yeniden kurun" % fon,
                      file=sys.stderr)
                return 2
            for yol in indir(fon, klasor, sonra=sonra):
                isle(db, yol)
        # The folders were listed just now: that is the check date the server counts staleness from.
        _durum_yaz(db, {"last_crawl": _simdi()})
        db.close()
        ek_yaz(yeni, cikti, taban=taban, tarih=tarih, dolu=os.listdir(ek_klasoru))
        return 0
    finally:
        shutil.rmtree(calisma, ignore_errors=True)


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    alt = p.add_subparsers(dest="komut", required=True)
    a = alt.add_parser("indir")
    a.add_argument("--fon", choices=FONLAR, required=True)
    a.add_argument("--klasor", required=True)
    a.add_argument("--tam", action="store_true")
    a.add_argument("--sonra", default="")
    b = alt.add_parser("isle")
    b.add_argument("--db", required=True)
    b.add_argument("dosyalar", nargs="+")
    b.add_argument("--kontrol", help="when the DILA folders were listed (UTC, YYYY-MM-DDTHH:MM:SS); "
                                     "default: the stamp of the newest file")
    c = alt.add_parser("ek")
    c.add_argument("--yeni", required=True)
    c.add_argument("--taban")
    c.add_argument("--klasor", required=True)
    c.add_argument("--tarih")
    d = alt.add_parser("gunluk")
    d.add_argument("--ek-klasor", required=True)
    d.add_argument("--klasor", required=True)
    d.add_argument("--cikti", required=True)
    d.add_argument("--tarih")
    args = p.parse_args(argv)
    if args.komut == "indir":
        for y in indir(args.fon, args.klasor, tam=args.tam, sonra=args.sonra):
            print(y)
        return 0
    if args.komut == "isle":
        db = is_db(args.db)
        try:
            for y in sorted(args.dosyalar, key=lambda y: (not arsiv_turu(y)[2], arsiv_turu(y)[1])):
                isle(db, y)
            if args.kontrol:
                _durum_yaz(db, {"last_crawl": args.kontrol})
        finally:
            db.close()
        return 0
    if args.komut == "ek":
        for y in ek_yaz(args.yeni, args.klasor, taban=args.taban, tarih=args.tarih):
            print(y)
        return 0
    return gunluk(args.ek_klasor, args.klasor, args.cikti, tarih=args.tarih)


if __name__ == "__main__":
    sys.exit(main())
