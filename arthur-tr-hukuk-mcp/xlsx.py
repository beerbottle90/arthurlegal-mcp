"""Minimal XLSX reader on the standard library (T070: TİTCK publishes its lists as Excel files).

An XLSX file is a zip of XML parts: ``xl/workbook.xml`` names the sheets, ``xl/_rels/workbook.xml.rels`` maps
each sheet to its part, ``xl/sharedStrings.xml`` holds the strings the cells point at, and each sheet part
holds rows of cells (``<c r="B3" t="s"><v>12</v></c>``). Only values are read: no formulas, styles or dates as
numbers (a date cell comes back as the serial number Excel stores; ``tarih`` turns it into ``GG.AA.YYYY``).
The file is opened from bytes in memory; a part larger than ``EN_BUYUK`` is refused so a broken or hostile
file cannot exhaust memory.
"""

from __future__ import annotations

import datetime
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from typing import Dict, List, Tuple

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
       "p": "http://schemas.openxmlformats.org/package/2006/relationships"}
EN_BUYUK = 40 * 1024 * 1024
_SUTUN = re.compile(r"^([A-Z]+)")


class XlsxHatasi(ValueError):
    pass


def _parca(z: zipfile.ZipFile, ad: str) -> bytes:
    try:
        bilgi = z.getinfo(ad)
    except KeyError:
        return b""
    if bilgi.file_size > EN_BUYUK:
        raise XlsxHatasi("%s çok büyük (%d bayt)" % (ad, bilgi.file_size))
    return z.read(ad)


def _sutun_no(ref: str) -> int:
    m = _SUTUN.match(ref or "")
    n = 0
    for ch in (m.group(1) if m else ""):
        n = n * 26 + (ord(ch) - 64)
    return max(n - 1, 0)


def _metin(el) -> str:
    return "".join(t.text or "" for t in el.iter("{%s}t" % _NS["m"]))


def sayfalar(veri: bytes) -> List[Tuple[str, List[List[str]]]]:
    """``[(sheet name, rows)]`` in workbook order; a row is a list of cell strings (empty cells are "").

    Any broken file (bad zip, a part whose checksum fails, XML that does not parse) raises ``XlsxHatasi``, so
    the caller answers with its UYARI line instead of an unexpected error."""
    try:
        return _sayfalar(veri)
    except (zipfile.BadZipFile, ET.ParseError, EOFError, KeyError) as exc:
        raise XlsxHatasi("XLSX okunamadı: %s" % exc)


def _sayfalar(veri: bytes) -> List[Tuple[str, List[List[str]]]]:
    z = zipfile.ZipFile(io.BytesIO(veri))
    with z:
        paylasilan: List[str] = []
        ham = _parca(z, "xl/sharedStrings.xml")
        if ham:
            for si in ET.fromstring(ham).findall("m:si", _NS):
                paylasilan.append(_metin(si))
        hedef: Dict[str, str] = {}
        ham = _parca(z, "xl/_rels/workbook.xml.rels")
        if ham:
            for rel in ET.fromstring(ham).findall("p:Relationship", _NS):
                t = rel.get("Target") or ""
                hedef[rel.get("Id") or ""] = t.lstrip("/") if t.startswith("/") else "xl/" + t
        kitap = _parca(z, "xl/workbook.xml")
        if not kitap:
            raise XlsxHatasi("xl/workbook.xml yok")
        out: List[Tuple[str, List[List[str]]]] = []
        for sh in ET.fromstring(kitap).findall("m:sheets/m:sheet", _NS):
            yol = hedef.get(sh.get("{%s}id" % _NS["r"]) or "", "")
            ham = _parca(z, yol) if yol else b""
            satirlar: List[List[str]] = []
            if ham:
                for row in ET.fromstring(ham).iter("{%s}row" % _NS["m"]):
                    hucreler: Dict[int, str] = {}
                    for c in row.findall("m:c", _NS):
                        tur = c.get("t") or ""
                        v = c.find("m:v", _NS)
                        if tur == "s" and v is not None and (v.text or "").isdigit():
                            i = int(v.text)
                            deger = paylasilan[i] if i < len(paylasilan) else ""
                        elif tur == "inlineStr":
                            is_ = c.find("m:is", _NS)
                            deger = _metin(is_) if is_ is not None else ""
                        else:
                            deger = (v.text or "") if v is not None else ""
                        hucreler[_sutun_no(c.get("r") or "")] = deger.strip()
                    if hucreler:
                        satirlar.append([hucreler.get(i, "") for i in range(max(hucreler) + 1)])
            out.append((sh.get("name") or "", satirlar))
        return out


def tarih(deger: str) -> str:
    """An Excel date serial (``46356``) → ``30.11.2026``; anything else unchanged."""
    s = (deger or "").strip()
    try:
        n = float(s)
    except ValueError:
        return s
    if not 20000 < n < 80000:
        return s
    return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(n))).strftime("%d.%m.%Y")


__all__ = ["sayfalar", "tarih", "XlsxHatasi", "EN_BUYUK"]
