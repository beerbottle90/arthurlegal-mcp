"""Hâkimler ve Savcılar Kurulu (hsk.gov.tr): örnek disiplin kararları ve ilke kararları.

Two pages publish what this adapter reads:

* ``/disiplin-kararlari_4242``: one table, grouped by penalty (``UYARMA (MADDE 63)``, ``KINAMA (MADDE 65)``,
  ``MESLEKTEN ÇIKARMA (MADDE 69)``, ``CEZA TAYİNİNE YER OLMADIĞI``, ``İŞLEMDEN KALDIRMA (MADDE 87)`` ...), each
  group a row of labels (``A-1``, ``B-2``, ``son-1`` ...) linking one anonymised decision PDF under
  ``/Eklentiler/Dosyalar/<guid>.pdf`` (40 on 05.12.2026). The PDFs keep the Daire and the reasoning; Esas No,
  Karar No and dates are blanked (``.....``);
* ``/ilke-kararlari``: the Board's principle decisions and recommendations, one titled PDF link each.

Both are a selection the Board publishes, not its archive, so every result carries the scope line.
Citation from the page's own fields: ``Hâkimler ve Savcılar Kurulu, Disiplin Kararları, UYARMA (MADDE 63) A-1
(anonimleştirilmiş örnek karar)``; principle decisions by their published title.
"""

from __future__ import annotations

import hashlib
import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from textx import paginate, tr_fold
from sources import Source
from sources.kurum_ortak import (HttpError, Onbellek, erisilemez, gecersiz, istemci, kunye, liste_suz,
                                 liste_tara, ozet, pdf_oku, sayi, yapi_degisti)

BASE = "https://www.hsk.gov.tr"
DISIPLIN = "/disiplin-kararlari_4242"
ILKE = "/ilke-kararlari"
SAYFA = BASE + DISIPLIN
ILKE_SAYFA = BASE + ILKE
KURUM = "Hâkimler ve Savcılar Kurulu"
KAPSAM = ("Kurulun sitesinde yayımladığı seçkidir (anonimleştirilmiş örnek disiplin kararları ve ilke "
          "kararları), tam arşiv değildir; esas, karar numarası ve tarih örnek kararlarda gizlenmiştir.")

_http = istemci(BASE, ("www.hsk.gov.tr", "hsk.gov.tr"), timeout=60.0)

_SATIR = re.compile(r"<tr[^>]*>(.*?)(?=<tr[^>]*>|</table>)", re.S | re.I)
_HUCRE = re.compile(r"<td[^>]*>(.*?)(?=<td[^>]*>|</tr>|\Z)", re.S | re.I)
_PDF = re.compile(r"""href=["']?([^"' >]+\.pdf)["']?""", re.I)
_BAGLANTI = re.compile(r"""<a[^>]+href=["']?([^"' >]+\.pdf)["']?[^>]*>(.*?)</a>""", re.S | re.I)
_KIMLIK = re.compile(r"^(?:hsk:)?(disiplin|ilke):([0-9a-f]{12})$")


def _yazi(parca: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", parca or ""))).strip()


def _url(yol: str) -> str:
    yol = _html.unescape(yol)
    if yol.startswith("http"):
        p = urllib.parse.urlsplit(yol)
        yol = p.path
    return BASE + urllib.parse.quote(urllib.parse.unquote(yol))


def _kisa(url: str) -> str:
    """Stable 12 character key of a PDF address (the GUID file names are long; titles can change)."""
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def disiplin(sayfa: str) -> List[Dict[str, Any]]:
    """The anonymised decisions of the discipline table, in page order, one per PDF."""
    i = sayfa.find("<table")
    j = sayfa.find("</table>", i)
    if i < 0 or j < 0:
        return []
    tablo = sayfa[i:j + len("</table>")]
    out: List[Dict[str, Any]] = []
    gorulen = set()
    ceza = ""
    for satir in _SATIR.finditer(tablo):
        hucreler = _HUCRE.findall(satir.group(1))
        if not hucreler:
            continue
        ilk = _yazi(hucreler[0])
        if ilk and not _PDF.search(hucreler[0]) and (ilk.isupper() or "MADDE" in ilk):
            ceza = ilk
            continue
        for h in hucreler:
            pdf = _PDF.search(h)
            etiket = _yazi(h)
            if not pdf or not etiket or not ceza:
                continue
            url = _url(pdf.group(1))
            if url in gorulen:
                continue
            gorulen.add(url)
            out.append({"id": "disiplin:%s" % _kisa(url), "tur": "disiplin", "ceza": ceza, "etiket": etiket,
                        "baslik": "%s %s" % (ceza, etiket), "source_url": url,
                        "citation": kunye(KURUM, "Disiplin Kararları",
                                          "%s %s (anonimleştirilmiş örnek karar)" % (ceza, etiket))})
    return out


def ilkeler(sayfa: str) -> List[Dict[str, Any]]:
    """The principle decisions and recommendations linked on the principle page (site footer links left out)."""
    out: List[Dict[str, Any]] = []
    gorulen = set()
    for m in _BAGLANTI.finditer(sayfa):
        baslik = _yazi(m.group(2))
        katli = tr_fold(baslik)
        if not baslik or not ("ilke" in katli or "tavsiye" in katli):
            continue
        url = _url(m.group(1))
        if url in gorulen:
            continue
        gorulen.add(url)
        out.append({"id": "ilke:%s" % _kisa(url), "tur": "ilke", "ceza": "", "etiket": "", "baslik": baslik,
                    "source_url": url, "citation": kunye(KURUM, baslik)})
    return out


def _yukle() -> List[Dict[str, Any]]:
    kararlar = disiplin(_http.get_text(DISIPLIN))
    if not kararlar:
        raise ValueError("disiplin tablosu yok")
    return kararlar + ilkeler(_http.get_text(ILKE))


_liste = Onbellek(_yukle)


def _kararlar() -> Any:
    try:
        return _liste.al()
    except HttpError as exc:
        return erisilemez(KURUM, exc, SAYFA)
    except ValueError:
        return yapi_degisti(KURUM, SAYFA)


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    q = (args.get("query") or "").strip()
    tur = (args.get("tur") or "").strip().lower()
    if tur and tur not in ("disiplin", "ilke"):
        return gecersiz("tur 'disiplin' ya da 'ilke' olmalı.")
    limit = sayi(args.get("limit") or args.get("page_size"), 20)
    sayfa = sayi(args.get("page"), 1, en_cok=100)
    kayitlar = _kararlar()
    if isinstance(kayitlar, dict):
        return kayitlar
    kayitlar = [k for k in kayitlar if not tur or k["tur"] == tur]
    bulunan = liste_suz(kayitlar, q, ("baslik",))
    sonuclar = []
    for k in bulunan[(sayfa - 1) * limit: sayfa * limit]:
        s = dict(k)
        s["excerpt"] = ozet(s["baslik"], q)
        sonuclar.append(s)
    return {"query": q, "total": len(bulunan), "page": sayfa, "results": sonuclar, "source_url": SAYFA,
            "kapsam": KAPSAM,
            "note": "Arama kurulun listesinde (ceza türü ve madde, ilke kararı başlığı). Kararın gerekçesinde "
                    "arama için semantik_ara(kurum='hsk') ya da kurum_karari_ara'nın tam metin sonuçları; tam "
                    "metin kurum_karari_getir(kurum='hsk', id=...) ile PDF'ten."}


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip()
    m = _KIMLIK.match(kimlik)
    if not m:
        return gecersiz("id, kurum_karari_ara sonucundaki kimliktir (ör. disiplin:1a2b3c4d5e6f).")
    kayitlar = _kararlar()
    if isinstance(kayitlar, dict):
        return kayitlar
    k = next((x for x in kayitlar if x["id"] == "%s:%s" % (m.group(1), m.group(2))), None)
    if k is None:
        return {"error": "HSK listesinde %s yok." % kimlik, "error_code": "NOT_FOUND", "retry": False,
                "source_url": SAYFA}
    sonuc = pdf_oku(_http, k["source_url"][len(BASE):], k["source_url"], KURUM)
    if isinstance(sonuc, dict):
        sonuc.update({"citation": k["citation"], "baslik": k["baslik"]})
        return sonuc
    metin, sayfa_sayisi = sonuc
    out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": k["id"], "source_url": k["source_url"], "citation": k["citation"], "baslik": k["baslik"],
                "pdf_sayfa": sayfa_sayisi, "kapsam": KAPSAM})
    return out


def crawl(index, limit: int = 60, log=print, **_: Any) -> Dict[str, Any]:
    kayitlar = _yukle()

    def kayit(k: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        sonuc = pdf_oku(_http, k["source_url"][len(BASE):], k["source_url"], KURUM)
        if isinstance(sonuc, dict):
            if sonuc.get("error_code") in ("UPSTREAM_UNAVAILABLE", "UPSTREAM_RATE_LIMIT"):
                raise HttpError(0, k["source_url"], sonuc["error"].encode("utf-8"))
            return None
        return {"ref": k["ref"], "url": k["source_url"], "lang": "tr", "date": "", "status": k["tur"],
                "court": KURUM, "title": "HSK %s" % k["baslik"][:220],
                "body": "%s\n\n%s" % (k["baslik"], sonuc[0]), "citation": k["citation"],
                "meta": {"kurum": "hsk", "tur": k["tur"], "ceza": k["ceza"], "metin": "pdf"}}

    adaylar = [dict(k, ref="hsk:" + k["id"]) for k in kayitlar]
    return liste_tara(index, "hsk", adaylar, kayit, limit, log)


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Ceza türü ya da madde (uyarma, kınama, madde 69), ilke kararı konusu"},
    "tur": {"type": "string", "enum": ["disiplin", "ilke"], "description": "örnek disiplin kararı ya da ilke kararı"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "kurum_karari_ara sonucundaki kimlik (disiplin:<12 hane>, ilke:<12 hane>)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="hsk", label="Hâkimler ve Savcılar Kurulu: örnek disiplin kararları ve ilke kararları", kind="kurum",
    notes="Canlı + yerel indeks. Hâkim ve savcılar hakkında anonimleştirilmiş örnek disiplin kararları (2802 "
          "sayılı Kanun m. 63 ile 69 cezaları, ceza tayinine yer olmadığı, işlemden kaldırma) ve Kurulun ilke "
          "kararları. Yayımlanan seçki, tam arşiv değil; tam metin PDF'ten.",
    search=search, get=get, crawl=crawl, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=SAYFA,
)
