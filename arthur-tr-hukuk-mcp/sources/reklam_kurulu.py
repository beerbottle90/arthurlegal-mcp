"""Reklam Kurulu kararları: Ticaret Bakanlığı Reklam Kurulu basın bültenleri (ticaret.gov.tr).

The Board publishes no search: one page (``/tuketici/ticari-reklamlar/reklam-kurulu-kararlari``) links
the press bulletin of each meeting, 225 of them from 2008 (meeting 150) to 2026, as PDF, DOCX, DOC and a few ZIP
files under ``/data/5d1c9edd13b87615344cd4c8/``. A bulletin lists every file the meeting decided:
the newer ones as ``Dosya No: 2026/1294`` blocks (complainee, advertisement, findings, decision), the
older ones as ``1) 2008/104- …`` paragraphs.

So this source is a local index, not a live search: ``crawl`` reads the page, downloads the bulletins
the index does not hold yet (newest first, ``limit`` per run), and writes one record per decided file.
``tr_semantik_ara(kurum="reklam_kurulu")`` searches them, ``tr_kurum_karari_ara`` does the same through
the server, and ``get`` reads one file live from its bulletin when the index does not have it.

Citation from the record: ``Reklam Kurulu, 08.10.2026 tarihli 374 sayılı toplantı, Dosya No: 2026/1294``
(the meeting date and number from the page or the bulletin's own head, the file number from the
bulletin).
"""

from __future__ import annotations

import html as _html
import io
import re
import urllib.parse
import zipfile
import zlib
from typing import Any, Dict, List, Optional, Tuple

from textx import HAS_OLEFILE, HAS_PYPDF, doc_to_text, html_to_text, iso_tarih, paginate, pdf_to_text
from sources import Source
from sources.kurum_ortak import HttpError, erisilemez, gecersiz, istemci, kunye, yapi_degisti

BASE = "https://ticaret.gov.tr"
SAYFA = "/tuketici/ticari-reklamlar/reklam-kurulu-kararlari"
KLASOR = "/data/5d1c9edd13b87615344cd4c8/"
_http = istemci(BASE, timeout=90.0)

# A bulletin opened from a ZIP is read only if the unpacked file stays under this size.
ZIP_EN_COK = 40 * 1024 * 1024

_BAGLANTI = re.compile(r'<a[^>]*href="(https://ticaret\.gov\.tr' + re.escape(KLASOR) + r'[^"]+)"', re.I)
_AY = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7, "ağustos": 8,
       "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12}
_TARIHLI = re.compile(r"(\d{1,2})\s+(" + "|".join(_AY) + r")\s+(\d{4})\s+tarihli", re.I)
_SAYILI = re.compile(r"(\d{1,4})\s*\.?\s*Sayılı", re.I)
_BAS_TARIH = re.compile(r"Toplantı Tarihi\s*:\s*(\d{2}\.\d{2}\.\d{4})|(\d{2}\.\d{2}\.\d{4})\s+TAR[İI]H")
_BAS_TARIH_AY = re.compile(r"Toplantı Tarihi\s*:\s*(\d{1,2})\s+(" + "|".join(_AY) + r")\s+(\d{4})", re.I)
_GIRIS = re.compile(r"(?m)^\s*(\d{1,3})\s*[).-]\s*(?=\S)")
_DOSYA_YENI = re.compile(r"Dosya No\s*:\s*(\d{4}/\d+)")
_DOSYA_ESKI = re.compile(r"^\s*\d{1,3}\s*[).-]\s*(\d{4}/\d+)\s*[-–]")
_SIKAYET = re.compile(r"Şikayet Edilen\s*:\s*(.+)")


def _tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def bultenler(html: str) -> List[Dict[str, Any]]:
    """Every bulletin link on the page with its meeting number and, where the page says it, its date."""
    out: List[Dict[str, Any]] = []
    gorulen = set()
    onceki = 0
    for m in _BAGLANTI.finditer(html):
        url = _html.unescape(m.group(1))
        on = _html.unescape(re.sub(r"<[^>]+>", " ", html[max(onceki, m.start() - 400):m.start()]))
        onceki = m.end()
        sayi = _SAYILI.findall(on)
        if not sayi:
            continue
        no = sayi[-1]
        if no in gorulen:
            continue
        gorulen.add(no)
        t = list(_TARIHLI.finditer(on))
        tarih = ""
        if t:
            g, a, y = t[-1].groups()
            tarih = "%02d.%02d.%s" % (int(g), _AY[_tr_lower(a)], y)
        out.append({"toplanti": no, "tarih": tarih, "url": _bosluk_kodla(url),
                    "bicim": url.rsplit(".", 1)[-1].lower()})
    return out


def _bosluk_kodla(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((p.scheme, p.netloc, urllib.parse.quote(urllib.parse.unquote(p.path)), "", ""))


def _docx_text(veri: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(veri)) as z:
            if z.getinfo("word/document.xml").file_size > ZIP_EN_COK:
                return ""
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - damaged file: no text
        return ""
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    xml = re.sub(r"<w:br/>", "\n", xml)
    return re.sub(r"[ \t]+\n", "\n", _html.unescape(re.sub(r"<[^>]+>", "", xml))).strip()


def metin(veri: bytes, bicim: str, _derinlik: int = 0) -> Tuple[str, str]:
    """Bulletin bytes → (text, how it was read). Empty text when the format cannot be read here.

    A ZIP is opened one level deep: a bulletin inside it is read, a ZIP inside that is not."""
    if veri.startswith(b"%PDF"):
        return (pdf_to_text(veri)[0], "pdf") if HAS_PYPDF else ("", "pdf okuyucu yok")
    if veri.startswith(b"\xd0\xcf\x11\xe0"):
        return (doc_to_text(veri), "doc") if HAS_OLEFILE else ("", "doc okuyucu yok")
    if veri.startswith(b"PK"):
        try:
            z = zipfile.ZipFile(io.BytesIO(veri))
            adlar = z.namelist()
        except Exception:  # noqa: BLE001
            return "", "bozuk zip"
        if "word/document.xml" in adlar:
            return _docx_text(veri), "docx"
        if _derinlik:
            return "", "iç içe zip okunmaz"
        bozuk = False
        for ad in adlar:
            bilgi = z.getinfo(ad)
            if ad.lower().endswith((".pdf", ".docx", ".doc")) and bilgi.file_size <= ZIP_EN_COK:
                try:
                    ic, nasil = metin(z.read(ad), ad.rsplit(".", 1)[-1].lower(), _derinlik + 1)
                except (zipfile.BadZipFile, zlib.error, EOFError, OSError):
                    # Damaged member (CRC or size mismatch): this bulletin has no text, the crawl goes on.
                    bozuk = True
                    continue
                if ic:
                    return ic, "zip/" + nasil
        return "", "zip içinde bozuk dosya" if bozuk else "zip içinde okunur bülten yok"
    if bicim in ("htm", "html") or veri[:200].lstrip().lower().startswith(b"<"):
        return html_to_text(veri.decode("utf-8", "replace")), "html"
    return "", "biçim tanınmadı"


def bolumler(text: str) -> List[Dict[str, str]]:
    """Splits a bulletin into the files it decided. A numbered paragraph opens a new file only if a file
    number follows within its first lines; otherwise it belongs to the file before it."""
    parcalar: List[Tuple[int, str]] = []
    bas = [m.start() for m in _GIRIS.finditer(text)]
    for i, s in enumerate(bas):
        e = bas[i + 1] if i + 1 < len(bas) else len(text)
        parcalar.append((s, text[s:e]))
    out: List[Dict[str, str]] = []
    for _, parca in parcalar:
        no = _DOSYA_YENI.search(parca[:300]) or _DOSYA_ESKI.search(parca[:120])
        if no:
            sik = _SIKAYET.search(parca[:600])
            out.append({"dosya_no": no.group(1), "sikayet_edilen": sik.group(1).strip() if sik else "",
                        "metin": parca.strip()})
        elif out:
            out[-1]["metin"] += "\n" + parca.strip()
    return out


def _bas_tarihi(text: str) -> str:
    """The meeting date the bulletin's own head gives (``08.10.2026`` or ``12 Şubat 2019``); else empty."""
    bas = text[:1500]
    m = _BAS_TARIH.search(bas)
    if m:
        return m.group(1) or m.group(2)
    m = _BAS_TARIH_AY.search(bas)
    return "%02d.%02d.%s" % (int(m.group(1)), _AY[_tr_lower(m.group(2))], m.group(3)) if m else ""


def _kunye(tarih: str, toplanti: str, dosya: str = "") -> str:
    return kunye("Reklam Kurulu", "%s%s sayılı toplantı" % (tarih and "%s tarihli " % tarih, toplanti),
                 dosya and "Dosya No: %s" % dosya)


def _indir(b: Dict[str, Any]) -> bytes:
    yol = b["url"][len(BASE):]
    govde, _, _ = _http.get(yol, headers={"Accept": "*/*"})
    return govde


def kayitlar(b: Dict[str, Any], text: str, nasil: str) -> List[Dict[str, Any]]:
    tarih = b.get("tarih") or _bas_tarihi(text)
    ortak = {"url": b["url"], "lang": "tr", "date": iso_tarih(tarih), "status": "basın bülteni",
             "court": "Reklam Kurulu"}
    out = []
    gorulen: Dict[str, int] = {}
    for bol in bolumler(text):
        no = bol["dosya_no"]
        gorulen[no] = gorulen.get(no, 0) + 1
        ek = "" if gorulen[no] == 1 else "#%d" % gorulen[no]
        konu = bol["sikayet_edilen"] or re.sub(r"\s+", " ", bol["metin"][:160]).strip()
        out.append(dict(ortak, ref="reklam_kurulu:%s:%s%s" % (b["toplanti"], no, ek),
                        title="%s (Reklam Kurulu %s. toplantı, Dosya No %s)" % (konu, b["toplanti"], no),
                        body=bol["metin"], citation=_kunye(tarih, b["toplanti"], no),
                        meta={"kurum": "reklam_kurulu", "toplanti": b["toplanti"], "dosya_no": no,
                              "metin": nasil}))
    if not out and text.strip():
        out.append(dict(ortak, ref="reklam_kurulu:%s:bulten" % b["toplanti"],
                        title="Reklam Kurulu %s. toplantı basın bülteni" % b["toplanti"], body=text.strip(),
                        citation=_kunye(tarih, b["toplanti"]),
                        meta={"kurum": "reklam_kurulu", "toplanti": b["toplanti"], "metin": nasil}))
    return out


def crawl(index, limit: int = 0, log=print, **_: Any) -> Dict[str, Any]:
    """New bulletins only, newest first; ``limit`` bulletins per run (0: all)."""
    html = _http.get_text(SAYFA)
    liste = bultenler(html)
    if not liste:
        raise RuntimeError("Reklam Kurulu sayfasında bülten bağlantısı bulunamadı (sayfa yapısı değişmiş olabilir)")
    liste.sort(key=lambda b: int(b["toplanti"]), reverse=True)
    yeni = belge = metinsiz = 0
    for b in liste:
        if getattr(index, "exists_prefix", lambda p: False)("reklam_kurulu:%s:" % b["toplanti"]):
            continue
        if limit and yeni >= limit:
            break
        yeni += 1
        try:
            text, nasil = metin(_indir(b), b["bicim"])
        except HttpError as exc:
            log("reklam_kurulu: bülten %s failed: %s" % (b["toplanti"], exc))
            continue
        recs = kayitlar(b, text, nasil)
        if not recs:
            # Kept as a record of its own so the next run does not download it again; it says why it is empty.
            metinsiz += 1
            log("reklam_kurulu: bülten %s metin çıkmadı (%s)" % (b["toplanti"], nasil))
            tarih = b.get("tarih")
            recs = [{"ref": "reklam_kurulu:%s:bulten" % b["toplanti"], "url": b["url"], "lang": "tr",
                     "date": iso_tarih(tarih), "status": "basın bülteni (metin okunamadı)", "court": "Reklam Kurulu",
                     "title": "Reklam Kurulu %s. toplantı basın bülteni" % b["toplanti"],
                     "body": "Bu bültenin metni okunamadı (%s). Belge: %s" % (nasil, b["url"]),
                     "citation": _kunye(tarih, b["toplanti"]),
                     "meta": {"kurum": "reklam_kurulu", "toplanti": b["toplanti"], "metin": "yok"}}]
        for r in recs:
            index.upsert(r)
            belge += 1
        log("reklam_kurulu: bülten %s, %d kayıt (%s)" % (b["toplanti"], len(recs), nasil))
    return {"indexed": belge, "bulten": yeni, "metinsiz": metinsiz, "sayfadaki_bulten": len(liste)}


_KIMLIK = re.compile(r"^(?:reklam_kurulu:)?(\d{1,4})(?::(\d{4}/\d+(?:#\d+)?|bulten))?$")


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    """One decided file (or the whole bulletin) read live from the bulletin."""
    kimlik = str(args.get("id") or "").strip()
    m = _KIMLIK.match(kimlik)
    if not m:
        return gecersiz("id, semantik_ara sonucundaki ref'tir (ör. reklam_kurulu:374:2026/1294) "
                        "ya da toplantı sayısıdır (ör. 374).")
    toplanti, dosya = m.group(1), m.group(2) or ""
    sayfa_url = BASE + SAYFA
    try:
        liste = bultenler(_http.get_text(SAYFA))
        if not liste:
            return yapi_degisti("Reklam Kurulu", sayfa_url)
        b = next((x for x in liste if x["toplanti"] == toplanti), None)
        if b is None:
            return {"error": "Reklam Kurulu sayfasında %s sayılı toplantının bülteni yok." % toplanti,
                    "error_code": "NOT_FOUND", "retry": False, "source_url": sayfa_url}
        text, nasil = metin(_indir(b), b["bicim"])
    except HttpError as exc:
        return erisilemez("Reklam Kurulu", exc, sayfa_url)
    if not text.strip():
        return {"error": "Bültenin metni bu sunucuda okunamadı (%s)." % nasil, "error_code": "TEXT_UNREADABLE",
                "unavailable": True, "source_url": b["url"],
                "uyari": "UYARI: veri çekilemedi, teyidiniz gerekli: %s" % b["url"]}
    tarih = b.get("tarih") or _bas_tarihi(text)
    secilen, no = text, ""
    if dosya and dosya != "bulten":
        no, _, sira = dosya.partition("#")
        eslesen = [x for x in bolumler(text) if x["dosya_no"] == no]
        k = int(sira or 1) - 1
        if not 0 <= k < len(eslesen):
            return {"error": "%s sayılı toplantının bülteninde Dosya No %s bulunamadı." % (toplanti, dosya),
                    "error_code": "NOT_FOUND", "retry": False, "source_url": b["url"]}
        secilen = eslesen[k]["metin"]
    out = paginate(secilen, args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": kimlik, "source_url": b["url"], "toplanti": toplanti, "toplanti_tarihi": tarih,
                "dosya_no": no, "citation": _kunye(tarih, toplanti, no), "metin_kaynagi": "canlı (%s)" % nasil})
    return out


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Yerel indekste aranır (reklam veren, ürün, ifade, konu)"},
    "date_from": {"type": "string", "description": "Toplantı tarihi, YYYY-MM-DD"}, "date_to": {"type": "string"},
    "limit": {"type": "integer", "default": 10, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "semantik_ara ref'i (reklam_kurulu:374:2026/1294) ya da toplantı sayısı"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="reklam_kurulu", label="Reklam Kurulu: Ticaret Bakanlığı Reklam Kurulu kararları (basın bültenleri)",
    kind="kurum",
    notes="Yerel indeks. Kurulun arama sayfası yok; 2008'den bu yana toplantı bültenleri dosya dosya indekslenir "
          "(aldatıcı reklam, haksız ticari uygulama, idari para cezası). kurum_karari_ara ve semantik_ara "
          "(kurum='reklam_kurulu') indekste arar; yeni bültenler zamanlanmış taramayla eklenir.",
    get=get, crawl=crawl, live=False, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=BASE + SAYFA,
)
