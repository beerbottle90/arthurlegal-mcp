"""Normattiva open data collections to index update files (T101). Stdlib only; runs on a workstation or a runner.

Why. Normattiva's own search works on whole acts and returns them in date order, so a question ("the conditions of
tort liability") never reaches Codice civile art. 2043. Normattiva publishes its acts as open data collections
(CC BY 4.0, the documented ``collections`` endpoints of the API Open Data); this module turns the in force (V,
VIGENTE) Akoma Ntoso (AKN) archives into one row per article, written as index update files (``ek``,
``indeks_ek.py`` at the repository root) that ``it_dizin.py`` builds the search index from at boot.

What it reads (``api.normattiva.it`` only, every request through ``arthur-tr-hukuk-mcp/sinir.py``: at least 2 s
between requests, one at a time, daily ceiling, Retry-After, a pause after repeated errors; open client name):

    collections/collection-predefinite                       the list (name, format, creation date, act count)
    collections/download/collection-preconfezionata          the "Codici" collection, V, AKN (about 10 MB)
    ricerca-asincrona/nuova-ricerca, conferma-ricerca,       one custom collection per act outside "Codici"
      check-status/{token}, download/collection-asincrona      (``EK_ATTI``: L. 300/1970, L. 392/1978,
                                                                D.lgs. 23/2015), four requests each
    atto/dettaglio-atto-urn                                  the Costituzione, article by article (the export
                                                               returned it empty on 09.12.2026), only when the
                                                               index has none or it is older than COSTITUZIONE_GUN

A download answers with a redirect to a ``file-download`` address on the same host; it is read with a second
request through the same gate, never followed automatically. HTTP 403, 409 (the "sistemi di protezione" page), 429,
or a protection page in any answer stops the run at once (exit 3): no retry, no other identity.

Archives are never extracted: members are read in memory with caps on count, size and ratio, only ``*.xml`` names
are looked at, an XML with a DOCTYPE or ENTITY declaration is rejected, and some members arrive base64 encoded
(``PD94`` = ``<?xml``) and are decoded first.

    python it_koleksiyon.py isle --zip codici.zip --zip l300.zip --cikti out/it-normattiva-mcp/ek --tarih 2026-12-09
    python it_koleksiyon.py yenile --ek-klasor <veri/ek>/it-normattiva-mcp/ek --klasor indir --cikti out [--kuru]

``yenile`` rebuilds the published state from the update files, downloads what changed and writes update files with
the changed articles only (an article gone from an act gets status ``rimosso``). Without published files it writes
the whole base. Exit 0 done (files written or nothing changed), 1 error, 3 the source refused.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import datetime
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import canli_kaynak as ck  # noqa: E402
from normattiva import koruma_sayfasi_mi  # noqa: E402  (one rule for the server and the builder, T101 QA F1)

INDEX_NAME = "it-normattiva-mcp"
API = "https://api.normattiva.it/t/normattiva.api/bff-opendata/v1/api/v1/"
HOST = "api.normattiva.it"
ORIGIN = {"Origin": "https://dati.normattiva.it"}
PORTAL_URN = "https://www.normattiva.it/uri-res/N2Ls?"
KOLEKSIYON = "Codici"
# Acts outside the "Codici" collection that lawyers' questions reach (T101 scope): type, number, year.
EK_ATTI = (("LEGGE", 300, 1970), ("LEGGE", 392, 1978), ("DECRETO LEGISLATIVO", 23, 2015))
COSTITUZIONE = "urn:nir:stato:costituzione:1947-12-27"
COSTITUZIONE_MADDE = 139
COSTITUZIONE_GUN = 90

# Archive caps: the 09.12.2026 "Codici" archive is 10.6 MB with 80 entries, 96.5 MB unpacked, largest member
# 16.4 MB (Codice dell'ordinamento militare).
ZIP_EN_COK = 200 * 1024 * 1024
UYE_SAYISI = 2000
UYE_ACIK = 64 * 1024 * 1024
TOPLAM_ACIK = 1024 * 1024 * 1024
ORAN = 200
EK_BOYU = 10 * 1024 * 1024           # uncompressed bytes per update file (applying one holds it a few times over)

NS = "{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}"
NRDFA = "{http://www.normattiva.it/rdfa/}"
_DTD = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.I)
_VIGENZA = re.compile(r"_VIGENZA_(\d{4}-\d{2}-\d{2})_")
_SUFFISSI = ("bis", "ter", "quater", "quinquies", "sexies", "septies", "octies", "novies", "nonies", "decies",
             "undecies", "duodecies", "terdecies", "quaterdecies", "quinquiesdecies", "sexiesdecies",
             "septiesdecies", "octiesdecies")
_NUM = re.compile(r"(?i)\bart(?:icolo)?\.?\s*([0-9]{1,5})\s*[-‐.\s]?\s*(%s)?\b" % "|".join(
    sorted(_SUFFISSI, key=len, reverse=True)))
_DOC_ADI = re.compile(r"(?i)^(?P<pref>.*?)\s*-\s*art\.?\s*(?P<num>[0-9]{1,5}(?:\s*[-\s]?\s*[a-z]+)?)\s*\.?\s*$")
_ALLEGATO = re.compile(r"(?i)^allegato\s+([0-9]{1,2})\b")
_KOD = re.compile(r"\s*\(\s*[0-9]{2,3}[A-Z][0-9]{4,5}\s*\)\s*$")
_ABROGATO = re.compile(r"(?i)^[\s(]*(articolo|art\.)?\s*(abrogato|soppresso)")
# The uppercase note Normattiva puts in place of a repealed article or act (T102 G4): '((PROVVEDIMENTO ABROGATO DAL
# D.LGS. 31 MARZO 2023, N. 36))', '((ARTICOLO DA RITENERSI SOPPRESSO ...))', '((ARITCOLO ABROGATO ...))' (sic),
# 'IL D.LGS. ... HA CONFERMATO L'ABROGAZIONE DEL PRESENTE ARTICOLO'. 'COMMA ABROGATO' repeals a paragraph only.
_ABROGATO_NOTU = re.compile(r"^(?:PROVVEDIMENTO|ARTICOLO|ARITCOLO|ART\.)\b[^a-z]{0,40}?(?:ABROGAT|SOPPRESS)"
                            r"|^ARTICOLO NON PIU' PREVISTO|^ARTICOLO SOSTITUITO DA"
                            r"|^(?:IL|LA)\b[^a-z]{0,320}?(?:L'ABROGAZIONE DEL PRESENTE (?:ARTICOLO|PROVVEDIMENTO)"
                            r"|HA DISPOSTO LA SOSTITUZIONE DEL LIBRO)")
# 'Il D.Lgs. 6 settembre 2005, n. 206 ha disposto (...) che il presente articolo e' sostituito dall'attuale art. ...'
_SOSTITUITO = re.compile(r"(?i)^il\b.{0,200}?\bche il presente articolo e' sostituito\b")
_DOC_ONEK = re.compile(r"^[^\n]{1,80}?-\s*art\.?\s*[0-9]{1,5}(?:\s*-?\s*[a-z]{3,15})?\b\s*", re.I)
_KAYNAK_NOTU = re.compile(r"(?i)^\(\s*(?:ex\s+)?art(?:icol[oi])?\.?\s*[0-9]")
# 'Funzioni dei Comuni ... (Articoli 6 e 15 legge 225/1992; ...)': the source of a consolidated article after its heading
_KAYNAK_SONU = re.compile(r"\s*\((?:ex\s+)?(?:Articol[oi]|art\.)\s*[0-9].*$")
_NOT_NO = re.compile(r"\s*(?:\(\(\s*[0-9]{1,4}\s*\)\)|\(\s*[0-9]{1,4}\s*\))\s*$")      # '((37))', '(216)'
# A heading names a subject; a first sentence says something. Finite verbs that never stand in a heading.
# A first sentence starts with an article or a preposition; a heading does only when short ('Il ricorso', 'Le parti').
_CUMLE_BASI = re.compile(r"(?i)^(?:il|lo|la|le|gli|i|l'|un|uno|una|chi|chiunque|quando|se|qualora|nel|nei|nella|"
                         r"nelle|salvo|ove|per|in|con|ai|al|alla|alle|agli|dal|dalla|qualunque|ogni|tutti|tutte|presso|"
                         r"entro|chiusa|chiuso|fermo|ferma)\b")
_FIIL = frozenset(("e'", "è", "sono", "deve", "devono", "puo'", "può", "possono", "ha", "hanno", "viene", "vengono",
                   "si", "spetta", "spettano", "applica", "applicano", "approvato", "approvata", "resta", "restano",
                   "sia", "siano", "abbia", "abbiano", "intende", "intendono", "provvede", "provvedono", "stabilisce",
                   "stabiliscono", "costituisce", "costituiscono", "era", "erano", "sara'", "sarà", "avra'", "avrà", "saranno",
                   "ordina", "ordinano", "entrano", "entra", "conservano", "conserva", "comincia", "decorre", "decorrono",
                   "procede", "procedono", "puo", "punito", "punita"))

# Short names for the acts the questions reach; others take a name from their title (``kisa_ad``).
KISA_ADLAR = {
    COSTITUZIONE: "Costituzione",
    "urn:nir:stato:regio.decreto:1942-03-16;262:1": "Disposizioni sulla legge in generale (preleggi)",
    "urn:nir:stato:regio.decreto:1942-03-16;262:2": "Codice civile",
    "urn:nir:stato:regio.decreto:1930-10-19;1398:1": "Codice penale",
    "urn:nir:stato:regio.decreto:1940-10-28;1443:1": "Codice di procedura civile",
    "urn:nir:stato:regio.decreto:1941-12-18;1368:1": "Disposizioni di attuazione del codice di procedura civile",
    "urn:nir:stato:regio.decreto:1942-03-30;318:1": "Disposizioni di attuazione del codice civile",
    "urn:nir:stato:regio.decreto:1942-03-30;327:1": "Codice della navigazione",
    "urn:nir:stato:decreto.del.presidente.della.repubblica:1988-09-22;447": "Codice di procedura penale",
    "urn:nir:stato:decreto.legislativo:2005-09-06;206": "Codice del consumo",
    "urn:nir:stato:decreto.legislativo:2003-06-30;196": "Codice in materia di protezione dei dati personali",
    "urn:nir:stato:decreto.legislativo:2010-07-02;104:1": "Codice del processo amministrativo",
    "urn:nir:stato:decreto.legislativo:2019-01-12;14": "Codice della crisi d'impresa e dell'insolvenza",
    "urn:nir:stato:decreto.legislativo:2023-03-31;36": "Codice dei contratti pubblici (2023)",
    "urn:nir:stato:decreto.legislativo:2016-04-18;50": "Codice dei contratti pubblici (2016, abrogato)",
    "urn:nir:stato:decreto.legislativo:1992-04-30;285": "Codice della strada",
    "urn:nir:stato:decreto.legislativo:2005-03-07;82": "Codice dell'amministrazione digitale",
    "urn:nir:stato:decreto.legislativo:2004-01-22;42": "Codice dei beni culturali e del paesaggio",
    "urn:nir:stato:decreto.legislativo:2005-02-10;30": "Codice della proprietà industriale",
    "urn:nir:stato:decreto.legislativo:2005-09-07;209": "Codice delle assicurazioni private",
    "urn:nir:stato:decreto.legislativo:2006-04-03;152": "Codice dell'ambiente (Norme in materia ambientale)",
    "urn:nir:stato:decreto.legislativo:2006-04-11;198": "Codice delle pari opportunità",
    "urn:nir:stato:decreto.legislativo:2003-08-01;259": "Codice delle comunicazioni elettroniche",
    "urn:nir:stato:decreto.legislativo:2011-09-06;159": "Codice antimafia",
    "urn:nir:stato:decreto.legislativo:2017-07-03;117": "Codice del Terzo settore",
    "urn:nir:stato:decreto.legislativo:2018-01-02;1": "Codice della protezione civile",
    "urn:nir:stato:decreto.legislativo:2010-03-15;66": "Codice dell'ordinamento militare",
    "urn:nir:stato:decreto.legislativo:1989-07-28;271:1": "Norme di attuazione del codice di procedura penale",
    "urn:nir:stato:legge:1970-05-20;300": "Statuto dei lavoratori (L. 300/1970)",
    "urn:nir:stato:legge:1978-07-27;392": "Locazioni di immobili urbani (L. 392/1978)",
    "urn:nir:stato:decreto.legislativo:2015-03-04;23": "Contratto a tutele crescenti (D.lgs. 23/2015)",
}


class Reddedildi(Exception):
    """The source refused (403, 409 protection page, 429): the run stops, nothing is retried."""


class KoleksiyonHatasi(ValueError):
    """An archive or a member that does not pass the checks."""


# --------------------------------------------------------------------------- #
# Archive and XML                                                              #
# --------------------------------------------------------------------------- #
def uyeler(yol: str) -> Iterator[Tuple[str, bytes]]:
    """The XML members of an archive, read in memory with caps; never extracted."""
    if os.path.getsize(yol) > ZIP_EN_COK:
        raise KoleksiyonHatasi("archive larger than %d bytes" % ZIP_EN_COK)
    try:
        z = zipfile.ZipFile(yol)
    except zipfile.BadZipFile as exc:
        raise KoleksiyonHatasi("not a zip archive: %s" % exc) from None
    with z:
        bilgiler = z.infolist()
        if len(bilgiler) > UYE_SAYISI:
            raise KoleksiyonHatasi("too many members (%d)" % len(bilgiler))
        toplam = 0
        for b in bilgiler:
            if b.is_dir() or not b.filename.lower().endswith(".xml"):
                continue
            if b.file_size > UYE_ACIK or (b.compress_size and b.file_size / b.compress_size > ORAN):
                raise KoleksiyonHatasi("member too large or too compressed: %s" % b.filename[:120])
            toplam += b.file_size
            if toplam > TOPLAM_ACIK:
                raise KoleksiyonHatasi("archive unpacks to more than %d bytes" % TOPLAM_ACIK)
            with z.open(b) as fh:
                veri = fh.read(UYE_ACIK + 1)
            if len(veri) > UYE_ACIK:            # the header lied about the size
                raise KoleksiyonHatasi("member larger than declared: %s" % b.filename[:120])
            yield b.filename, veri


def xml_bayt(veri: bytes) -> bytes:
    """Some members arrive base64 encoded; DOCTYPE and ENTITY declarations are refused."""
    bas = veri.lstrip()[:8]
    if bas.startswith(b"PD94") or bas.startswith(b"77u/PD94"):
        try:
            veri = base64.b64decode(b"".join(veri.split()), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise KoleksiyonHatasi("base64 member does not decode: %s" % exc) from None
    if _DTD.search(veri):
        raise KoleksiyonHatasi("XML with a DOCTYPE or ENTITY declaration")
    return veri


def _ad(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


_BLOK = frozenset(("p", "paragraph", "subparagraph", "point", "list", "intro", "wrapUp", "alinea", "content",
                   "heading", "subheading", "blockList", "item", "tr", "table", "block", "clause", "section",
                   "article", "mainBody", "listIntroduction", "listWrapUp", "blockContainer", "eol", "br"))
_ATLA = frozenset(("meta", "notes", "authorialNote", "componentRef"))


def metin(el: ET.Element, atla: Iterable[ET.Element] = ()) -> str:
    """Plain text of an AKN element: block elements end a line, a paragraph or point number stays on its line."""
    atla_ = set(map(id, atla))
    parcalar: List[str] = []

    def yuru(e: ET.Element) -> None:
        ad = _ad(e)
        if ad in _ATLA or id(e) in atla_:
            return
        if e.text:
            parcalar.append(e.text if e.text.strip() else " ")    # pretty printing between elements is not a line
        for c in e:
            yuru(c)
            if c.tail:
                parcalar.append(c.tail if c.tail.strip() else " ")
        if ad == "num":
            parcalar.append(" ")
        elif ad in _BLOK:
            parcalar.append("\n")

    yuru(el)
    satirlar = [" ".join(s.split()) for s in "".join(parcalar).replace("\r", "").split("\n")]
    return "\n".join(s for s in satirlar if s)


def num_coz(metin_: str) -> str:
    """'Art. 2043.' -> '2043'; 'Art. 360-bis' -> '360bis'; '' when there is no article number."""
    m = _NUM.search(metin_ or "")
    if not m:
        return ""
    return m.group(1).lstrip("0") + (m.group(2) or "").lower() or "0"


def _doc_num(ham: str) -> str:
    ham = re.sub(r"[\s.-]+", "", (ham or "").lower())
    m = re.match(r"^([0-9]{1,5})([a-z]*)$", ham)
    if not m or (m.group(2) and m.group(2) not in _SUFFISSI):
        return ""
    return m.group(1).lstrip("0") + m.group(2)


def kisa_ad(urn_ek: str, baslik: str, onek: str = "") -> str:
    """Display name of an act (or of one annex of it)."""
    if urn_ek in KISA_ADLAR:
        return KISA_ADLAR[urn_ek]
    for aday in (onek, baslik):
        t = _KOD.sub("", " ".join((aday or "").replace("((", "").replace("))", "").split())).strip(" .")
        t = re.sub(r"(?i)^allegato\s+[0-9]+\s*", "", t)
        if not t:
            continue
        t = re.split(r",\s| in attuazione | a norma | ai sensi ", t, maxsplit=1)[0].strip(" .")
        if len(t) > 90:
            t = t[:87].rsplit(" ", 1)[0] + "..."
        return t[:1].upper() + t[1:] if t.isupper() is False else t.capitalize()
    return urn_ek


def rubrica_temiz(r: str) -> str:
    """'(( (Autorita' di controllo). ))' -> "Autorita' di controllo"; amendment markers and outer brackets go."""
    t = " ".join((r or "").replace("((", " ").replace("))", " ").split())
    for _ in range(3):
        t = t.strip(" .;:")
        if t.startswith("(") and t.endswith(")"):
            t = t[1:-1]
        elif t.endswith(")") and t.count(")") > t.count("("):
            t = t[:-1]
        elif t.startswith("(") and t.count("(") > t.count(")"):
            t = t[1:]
    return t.strip(" .;:")


def _baslik_gibi(t: str, uzun: bool = False) -> bool:
    """A line that reads as a heading: up to 25 words (``uzun``: a heading in amendment markers followed by the
    text in markers, up to 600 characters), no finite verb, not a numbered paragraph, not an uppercase note."""
    t = t.strip()
    if not t or len(t) > (600 if uzun else 300) or re.match(r"^(?:[0-9]+[.)]|[a-z]\))\s", t) or not re.search(r"[a-z]", t):
        return False
    ws = re.split(r"[\s,;:()]+", t.lower().replace("’", "'"))
    return (uzun or len([w for w in ws if w]) <= 25) and not any(w in _FIIL for w in ws)


def _parantez_sonu(t: str) -> int:
    """Index just past the bracket that closes the one ``t`` starts with; -1 when it does not close."""
    derin = 0
    for i, c in enumerate(t):
        if c == "(":
            derin += 1
        elif c == ")":
            derin -= 1
            if derin == 0:
                return i + 1
    return -1


def _rubrica_ayir(govde: str) -> Tuple[str, str]:
    """Raw article text that carries its heading inline (an annex doc, an article without a ``heading`` element,
    the Costituzione HTML): (rubrica, text without the article line and the rubrica). T102 G3: the forms found in
    the 09.12.2026 collection, each in a test:

    * '(Risarcimento per fatto illecito).', '(( (Competenza ...).', '(((Utenti della strada non motorizzati))).':
      the heading in brackets, amendment markers or not, nested markers inside ('(Corpo del genio ((della
      Marina)) ). ((37))') and over two lines ('(Potere discrezionale ...:\nlimiti)');
    * '((Risarcimento dei danni.)) ((La promessa ...': an amended heading in markers, the text on the same line;
    * 'Legittimari.', 'Domicilio dei coniugi, del minore e dell'interdetto.': a plain line, full stop or not, that
      reads as a heading (``_baslik_gibi``) and has text after it.

    An article with no heading at all (Costituzione, many implementing rules) keeps an empty rubrica."""
    satirlar = [s for s in govde.split("\n")]
    if satirlar and _NUM.match(satirlar[0].strip()) and len(satirlar[0]) < 40:
        satirlar = satirlar[1:]
    if not satirlar:
        return "", ""
    # '(ex art. 96 Codice 2003)', '(Art. 178 e 179 Cod. Str.)': a source note, not the heading; the heading may follow
    if len(satirlar) > 1 and _KAYNAK_NOTU.match(satirlar[0].strip()) and satirlar[1].strip().startswith("("):
        satirlar = satirlar[1:] + [satirlar[0]]
    ilk = satirlar[0].strip()
    # 1. in brackets
    bas = re.sub(r"^\(\(\s*(?=\()", "", ilk) if re.match(r"^\(\(\s*\(", ilk) else ilk
    if bas.startswith("(") and not bas.startswith("(("):
        birlesik, kac = bas, 1
        son = _parantez_sonu(birlesik)
        while son < 0 and kac < min(3, len(satirlar)) and len(birlesik) < 400:
            birlesik += " " + satirlar[kac].strip()
            kac += 1
            son = _parantez_sonu(birlesik)
        if 0 < son <= 400:
            r = rubrica_temiz(birlesik[1:son - 1])
            kalan = _NOT_NO.sub("", re.sub(r"^[\s.)]*", "", birlesik[son:]))
            kalan = re.sub(r"^(?:\(\(\s*[0-9]{1,4}\s*\)\)\s*)+", "", kalan).strip()
            if r and re.search(r"[a-z]", r) and not _KAYNAK_NOTU.match("(" + r + ")"):
                return r, "\n".join(([kalan] if kalan else []) + satirlar[kac:]).strip()
    # 2. an amended heading in markers: '((Risarcimento dei danni.)) ((La promessa ...', '((Compromesso).)) ...',
    #    over two lines ('((Legittimazione ... di figlio.\nImprescrittibilita'.)) ((L'azione ...')
    if re.match(r"^\(\((?!\s*\()", ilk):
        birlesik, kac = ilk, 1
        while "))" not in birlesik and kac < min(2, len(satirlar)):
            birlesik += " " + satirlar[kac].strip()
            kac += 1
        m = re.match(r"^\(\((?P<r>[^()]{2,600}?)(?:\)\.?)?\)\)\s*\.?\s*(?P<kalan>.*)$", birlesik)
        sonraki = m.group("kalan") if m and m.group("kalan") else (satirlar[kac] if len(satirlar) > kac else "")
        if m and sonraki and _baslik_gibi(m.group("r"), uzun=sonraki.startswith("((")):
            kalan = ([m.group("kalan")] if m.group("kalan") else []) + satirlar[kac:]
            return rubrica_temiz(m.group("r")), "\n".join(kalan).strip()
    # 3. a plain line that reads as a heading, with text after it ('((Navigazione oltre gli stretti\nSulle navi ...':
    #    the whole article amended, its heading the first line inside the markers)
    duz = _KAYNAK_SONU.sub("", _NOT_NO.sub("", ilk))
    if duz.startswith("((") and "))" not in duz and not duz.startswith("(( ("):
        duz = duz[2:].strip()
    if len(satirlar) > 1 and len(duz) < 250 and not duz.startswith("(") and not duz.endswith((";", ":", ",")) and (
            _baslik_gibi(duz) and not (_CUMLE_BASI.match(duz) and len(duz.split()) > 6)):
        return rubrica_temiz(duz), "\n".join(satirlar[1:]).strip()
    return "", "\n".join(satirlar).strip()


def abrogato_mu(govde: str, rubrica: str = "") -> bool:
    """True when the article (or its whole act) is repealed: 'Articolo abrogato', or the uppercase note in its place
    (T102 G4: the 222 rows of D.lgs. 50/2016 read 'PROVVEDIMENTO ABROGATO DAL D.LGS. 31 MARZO 2023, N. 36')."""
    if _ABROGATO.match(govde or "") or _ABROGATO.match(rubrica or ""):
        return True
    t = " ".join((govde or "")[:600].split())
    t = _DOC_ONEK.sub("", t, count=1) if re.match(r"^[A-Z][^\n]{0,80}?-\s*art\.?\s*[0-9]", t, re.I) else t
    t = re.sub(r"^[\s(]+", "", t)
    t = re.sub(r"^Art\.\s*[0-9]+(?:\s*-?\s*[a-z]{3,15})?\.\s*[\s(]*", "", t)     # 'Art. 1. ((ARTICOLO ABROGATO ...))'
    buyuk = re.match(r"^[^a-z]*", t).group(0)
    if _ABROGATO_NOTU.search(buyuk) or (len(t) < 600 and bool(_SOSTITUITO.match(t))):
        return True
    # T102 r2 (Quality K1): no text left, only an update note saying the article is repealed ('((16)) -----
    # AGGIORNAMENTO (16) Il D.Lgs. 18 aprile 2016, n. 50 ha disposto ... che il presente articolo e' abrogato')
    m = re.match(r"^[\s()0-9]*-{3,}\s*AGGIORNAMENTO\b", " ".join((govde or "").split()))
    return bool(m) and bool(re.search(r"(?i)\bche il presente articolo (?:e'|è) abrogato\b", (govde or "")[:1500]))


def _articles(el: ET.Element) -> Iterator[ET.Element]:
    """Top level ``article`` elements below ``el``: an article quoted inside another (an amendment) is not one."""
    for c in el:
        if _ad(c) == "article":
            yield c
        elif _ad(c) not in ("quotedStructure", "mod", "meta"):
            yield from _articles(c)


def atto_coz(veri: bytes, dosya_adi: str = "") -> Dict[str, Any]:
    """One AKN act: {urn, title, vigenza, articles: [{allegato, onek, num, rubrica, text}], skipped}."""
    try:
        kok = ET.fromstring(xml_bayt(veri))
    except ET.ParseError as exc:
        raise KoleksiyonHatasi("XML does not parse: %s" % exc) from None
    act = kok[0] if len(kok) else kok
    alias = act.find("%smeta/%sidentification/%sFRBRWork/%sFRBRalias[@name='urn:nir']" % (NS, NS, NS, NS))
    if alias is None or not (alias.get("value") or "").startswith("urn:nir:"):
        raise KoleksiyonHatasi("no urn:nir alias")
    urn = alias.get("value").strip().lower()
    span = act.find(".//%sspan[@property='eli:title']" % NRDFA)
    baslik = _KOD.sub("", " ".join(((span.get("content") if span is not None else "") or "").split())).strip()
    m = _VIGENZA.search(dosya_adi or "")
    out: Dict[str, Any] = {"urn": urn, "title": baslik, "vigenza": m.group(1) if m else "", "articles": [],
                           "skipped": 0}
    govde = act.find(NS + "body")
    if govde is not None:
        for art in _articles(govde):
            n = art.find(NS + "num")
            h = art.find(NS + "heading")
            num = num_coz(metin(n) if n is not None else "") or num_coz(art.get("eId", "").replace("_", " "))
            if not num:
                out["skipped"] += 1
                continue
            rubrica = rubrica_temiz(metin(h)) if h is not None else ""
            text = metin(art, [x for x in (n, h) if x is not None])
            if not rubrica:
                rubrica, text = _rubrica_ayir(text)
            out["articles"].append({"allegato": "", "onek": "", "num": num, "rubrica": rubrica, "text": text})
    ekler = act.find(NS + "attachments")
    sira: Dict[str, str] = {}
    if ekler is not None:
        for doc in ekler.iter(NS + "doc"):
            m2 = _DOC_ADI.match(" ".join((doc.get("name") or "").split()))
            num = _doc_num(m2.group("num")) if m2 else ""
            if not num:
                out["skipped"] += 1
                continue
            onek = m2.group("pref").strip()
            if re.match(r"(?i)^allegat", onek) and not _ALLEGATO.match(onek):
                # 'Allegato I.1', 'Allegato n. 10': the annex number of the URN cannot be read from the name, so the
                # article would carry an unverified URN. Left out (counted in skipped).
                out["skipped"] += 1
                continue
            if onek not in sira:
                a = _ALLEGATO.match(onek)
                sira[onek] = a.group(1) if a else str(1 + sum(1 for k in sira if not _ALLEGATO.match(k)))
            ana = doc.find(NS + "mainBody")
            if ana is None:
                out["skipped"] += 1
                continue
            icerik = list(_articles(ana))
            if icerik:
                h = icerik[0].find(NS + "heading")
                n = icerik[0].find(NS + "num")
                rubrica = metin(h) if h is not None else ""
                text = metin(icerik[0], [x for x in (n, h) if x is not None])
                if not rubrica_temiz(rubrica):
                    rubrica, text = _rubrica_ayir(text)
            else:
                rubrica, text = _rubrica_ayir(metin(ana))
            out["articles"].append({"allegato": sira[onek], "onek": onek, "num": num, "rubrica": rubrica_temiz(rubrica),
                                    "text": text})
    return out


def satirlar(atto: Dict[str, Any], kaynak: str) -> Tuple[List[Dict[str, Any]], int]:
    """Index rows (``indeks_ek.ALANLAR``) of a parsed act; returns (rows, duplicates dropped)."""
    out: List[Dict[str, Any]] = []
    gorulen = set()
    cift = 0
    for a in atto["articles"]:
        urn_ek = atto["urn"] + (":" + a["allegato"] if a["allegato"] else "")
        ref = "%s~art%s" % (urn_ek, a["num"])
        if ref in gorulen:
            cift += 1
            continue
        gorulen.add(ref)
        ad = kisa_ad(urn_ek, atto["title"], a["onek"])
        govde = a["text"][:4_900_000]
        durum = "abrogato" if abrogato_mu(govde, a["rubrica"]) else "vigente"
        atif = "%s, art. %s" % (ad, _num_goster(a["num"]))
        out.append({
            "ref": ref,
            "title": (atif + (" · " + a["rubrica"] if a["rubrica"] else ""))[:19_000],
            "body": govde,
            "url": PORTAL_URN + ref,
            "lang": "it",
            "date": atto.get("vigenza", ""),
            "status": durum,
            "court": urn_ek,
            "subject": "articolo",
            "citation": atif[:7_900],
            "meta": {"atto": atto["urn"], "allegato": a["allegato"], "num": a["num"], "rubrica": a["rubrica"][:2000],
                     "codice": ad, "titolo_atto": atto["title"][:600], "vigenza": atto.get("vigenza", ""),
                     "kaynak": kaynak},
        })
    return out, cift


def _num_goster(num: str) -> str:
    m = re.match(r"^([0-9]+)([a-z]*)$", num)
    return "%s-%s" % m.groups() if m and m.group(2) else num


def arsiv_satirlari(yol: str, kaynak: str, log: Callable[[str], None]) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    rows: List[Dict[str, Any]] = []
    say = {"atto": 0, "madde": 0, "atlanan": 0, "cift": 0, "hatali_uye": 0}
    for ad, veri in uyeler(yol):
        try:
            atto = atto_coz(veri, os.path.basename(ad))
        except KoleksiyonHatasi as exc:
            say["hatali_uye"] += 1
            log("member skipped: %s: %s" % (ad[:120], exc))
            continue
        r, cift = satirlar(atto, kaynak)
        rows.extend(r)
        say["atto"] += 1
        say["madde"] += len(r)
        say["atlanan"] += atto["skipped"]
        say["cift"] += cift
    return rows, say


# --------------------------------------------------------------------------- #
# Source requests                                                              #
# --------------------------------------------------------------------------- #
class _Yonlendirmesiz(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:  # a redirect comes back as an HTTPError
        return None


def _gonder(method: str, url: str, govde: Optional[bytes] = None, hedef: Optional[str] = None,
            zaman_asimi: float = 120.0) -> Tuple[int, Dict[str, str], bytes]:
    """One request through the gate. 3xx returns (status, headers, b''); a file download streams to ``hedef``
    with a size cap. 403, 409, 429 and a protection page raise Reddedildi."""
    parca = urllib.parse.urlsplit(url)
    if parca.scheme != "https" or (parca.hostname or "").lower() != HOST:
        raise KoleksiyonHatasi("address outside %s: %s" % (HOST, url[:120]))
    sinir = ck.sinir_modulu()
    kapi = sinir.al(url)
    if kapi is not None:
        try:
            kapi.gir()
        except sinir.SinirDoldu as exc:
            raise KoleksiyonHatasi("source limit: %s" % sinir.mesaj(HOST, exc.neden, exc.bekle_s)) from None
    durum, retry = 0, None
    basliklar = dict(ORIGIN, **{"User-Agent": ck.UA, "Accept": "*/*"})
    if govde is not None:
        basliklar["Content-Type"] = "application/json"
    try:
        req = urllib.request.Request(url, data=govde, method=method, headers=basliklar)
        try:
            resp = urllib.request.build_opener(_Yonlendirmesiz).open(req, timeout=zaman_asimi)
        except urllib.error.HTTPError as exc:
            durum = exc.code
            retry = exc.headers.get("Retry-After") if exc.headers else None
            bas = {k.lower(): v for k, v in (exc.headers or {}).items()}
            ilk = exc.read(4096) if hasattr(exc, "read") else b""
            if 300 <= exc.code < 400:
                # A redirect is not followed. Its body is kept (at most 4 KB): check-status answers 303 with the
                # status JSON in it when the custom collection is ready.
                return exc.code, bas, ilk or b""
            if exc.code in (403, 409, 429) or koruma_sayfasi_mi(ilk or b"", html_yeter=False):
                raise Reddedildi("HTTP %d from %s: %s" % (exc.code, parca.path[-60:], ilk[:160].decode(
                    "utf-8", "replace"))) from None
            raise KoleksiyonHatasi("HTTP %d from %s: %s" % (exc.code, parca.path[-60:], ilk[:200].decode(
                "utf-8", "replace"))) from None
        with resp:
            durum = resp.status
            bas = {k.lower(): v for k, v in resp.headers.items()}
            if hedef:
                n = 0
                with open(hedef + ".yaziliyor", "wb") as fh:
                    while True:
                        parca_ = resp.read(1 << 20)
                        if not parca_:
                            break
                        if n == 0 and koruma_sayfasi_mi(parca_):
                            raise Reddedildi("protection page instead of the archive")
                        n += len(parca_)
                        if n > ZIP_EN_COK:
                            raise KoleksiyonHatasi("download larger than %d bytes, stopped" % ZIP_EN_COK)
                        fh.write(parca_)
                os.replace(hedef + ".yaziliyor", hedef)
                return durum, bas, b""
            veri = resp.read(8 * 1024 * 1024 + 1)
            if koruma_sayfasi_mi(veri):
                raise Reddedildi("protection page")
            return durum, bas, veri
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
        if isinstance(exc, (KoleksiyonHatasi, Reddedildi)):
            raise
        durum = 0
        raise KoleksiyonHatasi("connection failed: %s" % exc) from None
    finally:
        if hedef and os.path.exists(hedef + ".yaziliyor"):
            os.remove(hedef + ".yaziliyor")
        if kapi is not None:
            kapi.cik(durum if not 300 <= durum < 400 else 200, retry)


class Istemci:
    """Counted requests to the API; every call is one request through the gate."""

    def __init__(self, gonder: Callable[..., Tuple[int, Dict[str, str], bytes]] = _gonder) -> None:
        self.gonder = gonder
        self.istek = 0

    def _cagir(self, method: str, yol: str, govde: Any = None, hedef: Optional[str] = None) -> Tuple[int, Dict[str, str], bytes]:
        self.istek += 1
        ham = json.dumps(govde).encode("utf-8") if govde is not None else None
        return self.gonder(method, yol if yol.startswith("https://") else API + yol, ham, hedef)

    def json(self, method: str, yol: str, govde: Any = None) -> Tuple[int, Any]:
        durum, _, veri = self._cagir(method, yol, govde)
        try:
            return durum, json.loads(veri.decode("utf-8-sig")) if veri else None
        except (UnicodeDecodeError, ValueError):
            return durum, veri.decode("utf-8", "replace")

    def indir(self, yol: str, hedef: str) -> int:
        """A download: the API answers 302 to a file-download address on the same host, or 200 with the file."""
        durum, bas, _ = self._cagir("GET", yol, hedef=hedef)
        if 300 <= durum < 400:
            konum = bas.get("location", "")
            p = urllib.parse.urlsplit(urllib.parse.urljoin(API, konum))
            if p.scheme != "https" or p.hostname != HOST or not p.path.startswith("/t/normattiva.api/file-download/"):
                raise KoleksiyonHatasi("unexpected download address: %s" % konum[:120])
            durum, _, _ = self._cagir("GET", urllib.parse.urlunsplit(p), hedef=hedef)
        if durum != 200 or not os.path.isfile(hedef):
            raise KoleksiyonHatasi("download answered HTTP %d" % durum)
        return os.path.getsize(hedef)


def koleksiyon_tarihi(ist: Istemci, ad: str = KOLEKSIYON) -> str:
    durum, liste = ist.json("GET", "collections/collection-predefinite")
    if durum != 200 or not isinstance(liste, list):
        raise KoleksiyonHatasi("collection list: HTTP %d" % durum)
    for k in liste:
        if isinstance(k, dict) and k.get("nomeCollezione") == ad and k.get("formatoCollezione") == "V":
            return str(k.get("dataCreazione") or "")[:10]
    raise KoleksiyonHatasi("collection %r (V) not in the list" % ad)


def koleksiyon_indir(ist: Istemci, hedef: str, ad: str = KOLEKSIYON) -> int:
    return ist.indir("collections/download/collection-preconfezionata?" + urllib.parse.urlencode(
        {"nome": ad, "formato": "AKN", "formatoRichiesta": "V"}), hedef)


def asenkron_indir(ist: Istemci, tur: str, numara: int, yil: int, hedef: str, bekle: Callable[[float], None] = time.sleep,
                   en_cok_yoklama: int = 12) -> int:
    """One act as a custom collection: new search, confirm, poll the status, download."""
    durum, tok = ist.json("POST", "ricerca-asincrona/nuova-ricerca", {
        "formato": "AKN", "richiestaExport": "V", "modalita": "C", "tipoRicerca": "A",
        "parametriRicerca": {"denominazioneAtto": tur, "numeroProvvedimento": numara, "annoProvvedimento": yil}})
    tok = str(tok or "").strip().strip('"')
    if durum not in (200, 202) or not re.match(r"^[0-9a-f-]{20,64}$", tok):
        raise KoleksiyonHatasi("new search: HTTP %d" % durum)
    durum, _ = ist.json("PUT", "ricerca-asincrona/conferma-ricerca", {"token": tok})
    if durum not in (200, 202, 204):
        raise KoleksiyonHatasi("confirm: HTTP %d" % durum)
    stato = None
    for _ in range(en_cok_yoklama):
        bekle(10.0)
        durum, st = ist.json("GET", "ricerca-asincrona/check-status/" + tok)
        if isinstance(st, str):                 # 303 carries the status in its body as text
            try:
                st = json.loads(st)
            except ValueError:
                st = {}
        stato = st.get("stato") if isinstance(st, dict) else None
        if stato == 3:
            break
        if stato in (4, 5) or durum not in (200, 202, 303):
            raise KoleksiyonHatasi("custom collection %s %d/%d: status %r" % (tur, numara, yil, stato))
    else:
        raise KoleksiyonHatasi("custom collection %s %d/%d not ready after %d checks (last status %r)" % (
            tur, numara, yil, en_cok_yoklama, stato))
    return ist.indir("collections/download/collection-asincrona/" + tok, hedef)


def costituzione_satirlari(ist: Istemci, tarih: str, log: Callable[[str], None],
                           madde_sayisi: int = COSTITUZIONE_MADDE) -> Tuple[List[Dict[str, Any]], List[int]]:
    """The Costituzione article by article from ``atto/dettaglio-atto-urn`` (the export returns it empty).

    Returns the rows and the numbers of the articles that could not be read. The API sometimes answers one call
    with HTTP 500 ("riprovare più tardi"): that article is skipped, listed and not retried in this run. Two failures
    in a row stop the run (the gate pauses at three anyway). A refusal (403, 409, 429) is never caught here."""
    out: List[Dict[str, Any]] = []
    eksik: List[int] = []
    ardisik = 0
    for n in range(1, madde_sayisi + 1):
        ref = "%s~art%d" % (COSTITUZIONE, n)
        try:
            durum, veri = ist.json("POST", "atto/dettaglio-atto-urn", {"urn": ref})
        except KoleksiyonHatasi as exc:
            durum, veri = 0, None
            log("Costituzione art. %d: %s" % (n, str(exc)[:160]))
        atto = ((veri or {}).get("data") or {}).get("atto") if isinstance(veri, dict) else None
        if durum != 200 or not isinstance(atto, dict):
            log("Costituzione art. %d: HTTP %d, no text" % (n, durum))
            eksik.append(n)
            ardisik += 1
            if ardisik >= 2:
                raise KoleksiyonHatasi("Costituzione: art. %d and art. %d failed in a row, the run stops" % (n - 1, n))
            continue
        ardisik = 0
        text = ck.html_metne(atto.get("articoloHtml") or "")
        rubrica, text = _rubrica_ayir(text)
        atif = "Costituzione, art. %d" % n
        out.append({
            "ref": ref, "title": atif + (" · " + rubrica if rubrica else ""), "body": text, "url": PORTAL_URN + ref,
            "lang": "it", "date": tarih, "status": "abrogato" if abrogato_mu(text, rubrica) else "vigente",
            "court": COSTITUZIONE, "subject": "articolo",
            "citation": atif,
            "meta": {"atto": COSTITUZIONE, "allegato": "", "num": str(n), "rubrica": rubrica, "codice": "Costituzione",
                     "titolo_atto": "Costituzione della Repubblica Italiana", "vigenza": tarih, "kaynak": "costituzione"},
        })
    return out, eksik


# --------------------------------------------------------------------------- #
# Update files                                                                 #
# --------------------------------------------------------------------------- #
def _indeks_ek() -> Any:
    mod = sys.modules.get("indeks_ek")
    if mod is not None:
        return mod
    yol = os.path.join(os.path.dirname(HERE), "indeks_ek.py")
    spec = importlib.util.spec_from_file_location("indeks_ek", yol)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["indeks_ek"] = mod
    spec.loader.exec_module(mod)
    return mod


def parmak(satir: Dict[str, Any]) -> str:
    return hashlib.sha1(json.dumps(satir, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def yayimlanan(ek_klasor: str) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    """The published state: ref -> {hash, court, row} of the last version of each article, and the corpus dates."""
    ie = _indeks_ek()
    durum: Dict[str, Dict[str, Any]] = {}
    corpus: Dict[str, str] = {}
    for yol in ie.ek_dosyalari(ek_klasor):
        baslik, belgeler = ie.dosya_oku(yol, INDEX_NAME)
        try:
            c = json.loads((baslik.get("durum") or {}).get("corpus") or "{}")
            if isinstance(c, dict):
                corpus.update({k: str(v) for k, v in c.items()})
        except ValueError:
            pass
        for b in belgeler:
            durum[b["ref"]] = {"hash": parmak(b), "court": b["court"], "row": b}
    return durum, corpus


def fark(onceki: Dict[str, Dict[str, Any]], yeni: Sequence[Dict[str, Any]],
         korunan: Iterable[str] = ()) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Rows to publish: new or changed articles, and ``rimosso`` for an article gone from an act read this time.

    ``korunan``: refs that could not be read in this run (a failed call); they keep their published row."""
    out: List[Dict[str, Any]] = []
    say = {"yeni": 0, "degisen": 0, "rimosso": 0}
    okunan_atti = {r["court"] for r in yeni}
    refler = set(korunan)
    for r in yeni:
        refler.add(r["ref"])
        o = onceki.get(r["ref"])
        if o is None:
            out.append(r)
            say["yeni"] += 1
        elif o["hash"] != parmak(r):
            out.append(r)
            say["degisen"] += 1
    for ref, o in onceki.items():
        if ref not in refler and o["court"] in okunan_atti and o["row"]["status"] != "rimosso":
            out.append(dict(o["row"], status="rimosso", body=""))
            say["rimosso"] += 1
    return out, say


def ek_yaz(cikti: str, tarih: str, rows: Sequence[Dict[str, Any]], durum: Dict[str, str], mevcut: Sequence[str] = ()) -> List[str]:
    """Update files of at most EK_BOYU uncompressed bytes each; returns their names."""
    ie = _indeks_ek()
    os.makedirs(cikti, exist_ok=True)
    adlar: List[str] = []
    parca: List[Dict[str, Any]] = []
    boy = 0

    def bosalt() -> None:
        if not parca:
            return
        ad = ie.sonraki_ad(list(mevcut) + adlar + os.listdir(cikti), tarih)
        ie.dosya_yaz(os.path.join(cikti, ad), {"ek": ie.SURUM, "indeks": INDEX_NAME, "tarih": tarih,
                                               "uretim": datetime.datetime.now(datetime.timezone.utc).strftime(
                                                   "%Y-%m-%dT%H:%M:%SZ"), "durum": durum}, parca)
        adlar.append(ad)

    for r in rows:
        n = len(json.dumps(r, ensure_ascii=False).encode("utf-8"))
        if parca and boy + n > EK_BOYU:
            bosalt()
            parca, boy = [], 0
        parca.append(r)
        boy += n
    bosalt()
    return adlar


# --------------------------------------------------------------------------- #
# Commands                                                                     #
# --------------------------------------------------------------------------- #
def _log(m: str) -> None:
    sys.stderr.write(m + "\n")
    sys.stderr.flush()


def isle(zipler: Sequence[str], cikti: str, tarih: str, kaynaklar: Optional[Sequence[str]] = None,
         ek_satirlar: Sequence[Dict[str, Any]] = (), corpus: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    sayac: Dict[str, Any] = {}
    for i, z in enumerate(zipler):
        kaynak = (kaynaklar[i] if kaynaklar else ("codici" if i == 0 else "ek_atti"))
        r, say = arsiv_satirlari(z, kaynak, _log)
        rows.extend(r)
        sayac[os.path.basename(z)] = say
    rows.extend(ek_satirlar)
    durum = {"last_crawl": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
             "corpus": json.dumps(corpus or {"codici": tarih, "ek_atti": tarih}, sort_keys=True)}
    adlar = ek_yaz(cikti, tarih, rows, durum)
    return {"dosyalar": adlar, "madde": len(rows), "arsiv": sayac}


def yenile(ek_klasor: str, klasor: str, cikti: str, kuru: bool = False, ist: Optional[Istemci] = None,
           bugun: Optional[str] = None, bekle: Callable[[float], None] = time.sleep) -> Dict[str, Any]:
    ist = ist or Istemci()
    t0 = time.time()
    bugun = bugun or datetime.date.today().isoformat()
    os.makedirs(klasor, exist_ok=True)
    onceki, corpus = yayimlanan(ek_klasor)
    ozet: Dict[str, Any] = {"onceki_madde": len(onceki), "corpus_onceki": dict(corpus)}
    rows: List[Dict[str, Any]] = []
    tarih = koleksiyon_tarihi(ist)
    ozet["koleksiyon_tarihi"] = tarih
    if tarih and tarih != corpus.get("codici"):
        z = os.path.join(klasor, "codici.zip")
        ozet["codici_bayt"] = koleksiyon_indir(ist, z)
        r, say = arsiv_satirlari(z, "codici", _log)
        if say["atto"] < 30 or say["madde"] < 10000:       # 40 codes, 23,000 articles on 09.12.2026
            raise KoleksiyonHatasi("collection looks incomplete: %s" % say)
        rows.extend(r)
        ozet["codici"] = say
        corpus["codici"] = tarih
    for tur, numara, yil in EK_ATTI:
        z = os.path.join(klasor, "%s_%d_%d.zip" % (tur.split()[-1].lower(), numara, yil))
        asenkron_indir(ist, tur, numara, yil, z, bekle)
        r, say = arsiv_satirlari(z, "ek_atti", _log)
        if not r:
            raise KoleksiyonHatasi("custom collection %s %d/%d returned no article" % (tur, numara, yil))
        rows.extend(r)
    corpus["ek_atti"] = bugun
    korunan: List[str] = []
    son = corpus.get("costituzione", "")
    eski = not son or (datetime.date.fromisoformat(bugun) - datetime.date.fromisoformat(son)).days > COSTITUZIONE_GUN
    if eski:
        c, eksik = costituzione_satirlari(ist, bugun, _log)
        if len(eksik) > 5:
            raise KoleksiyonHatasi("Costituzione: %d of %d articles unread" % (len(eksik), COSTITUZIONE_MADDE))
        rows.extend(c)
        korunan = ["%s~art%d" % (COSTITUZIONE, n) for n in eksik]
        ozet["costituzione_eksik"] = eksik
        corpus["costituzione"] = bugun
    yeni, say = fark(onceki, rows, korunan)
    ozet.update(say, okunan_madde=len(rows), istek=ist.istek, corpus=corpus)
    durum = {"last_crawl": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
             "corpus": json.dumps(corpus, sort_keys=True)}
    mevcut = [os.path.basename(p) for p in _indeks_ek().ek_dosyalari(ek_klasor)]
    if kuru:
        ozet["dosyalar"] = []
        ozet["yazilacak_madde"] = len(yeni)
    else:
        # The corpus dates move only through a file: with nothing changed, a small file carries the new check date,
        # so the server's age warning counts from this run (the France index does the same with last_crawl).
        if not yeni and onceki:
            yeni = [dict(next(iter(onceki.values()))["row"])]
        ozet["dosyalar"] = ek_yaz(cikti, bugun, yeni, durum, mevcut)
    ozet["sure_sn"] = round(time.time() - t0, 1)
    return ozet


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Normattiva open data collections to index update files (T101).")
    alt = p.add_subparsers(dest="cmd", required=True)
    a = alt.add_parser("isle", help="local archives to update files")
    a.add_argument("--zip", action="append", required=True, help="first: the Codici archive; then custom ones")
    a.add_argument("--cikti", required=True)
    a.add_argument("--tarih", required=True, help="collection date, YYYY-MM-DD")
    a.add_argument("--costituzione", action="store_true", help="also read the Costituzione live (139 requests)")
    y = alt.add_parser("yenile", help="refresh from the source (scheduled job)")
    y.add_argument("--ek-klasor", required=True, help="published update files (veri/ek copy)")
    y.add_argument("--klasor", required=True, help="download folder")
    y.add_argument("--cikti", required=True)
    y.add_argument("--kuru", action="store_true", help="read and report; write nothing")
    args = p.parse_args(argv)
    try:
        if args.cmd == "isle":
            ist = Istemci()
            ek, eksik = costituzione_satirlari(ist, args.tarih, _log) if args.costituzione else ([], [])
            corpus = {"codici": args.tarih, "ek_atti": args.tarih}
            if ek:
                corpus["costituzione"] = args.tarih
            ozet = isle(args.zip, args.cikti, args.tarih, ek_satirlar=ek, corpus=corpus)
            ozet.update(istek=ist.istek, costituzione_eksik=eksik)
        else:
            ozet = yenile(args.ek_klasor, args.klasor, args.cikti, args.kuru)
    except Reddedildi as exc:
        print(json.dumps({"reddedildi": str(exc)[:300]}, ensure_ascii=False))
        return 3
    except (KoleksiyonHatasi, OSError, ValueError) as exc:
        print(json.dumps({"hata": "%s: %s" % (type(exc).__name__, str(exc)[:300])}, ensure_ascii=False))
        return 1
    print(json.dumps(ozet, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
