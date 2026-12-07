"""Adilet (Kazakistan Cumhuriyeti normatif hukuki işlemler veri tabanı) istemcisi: yalnız numarayla getirme (T088).

BELGELENMEMİŞ UÇ. ``/api/documents/by-ngr/{NGR}`` Adilet'in kendi sayfalarının kullandığı uçtur; herkese açık API
belgesi yok. İstemci 07.12.2026 canlı yanıtına göre sabitlendi (``tests/fixtures``; ayrıca
``arthur-tr-hukuk-mcp/docs/SOURCES.md``): yanıt ``{"document": {...}}``; metin ``text_content`` (HTML), madde
başlıkları ``<h3 id=..> Статья N. ...</h3>``.

robots.txt (07.12.2026): ``Disallow: /api/`` ama ``Allow: /api/documents/by-ngr/`` (sayfa adresindeki belgeyi
çözmek için açık bırakılmış); arama sonuçları "içerik değil yük" diye kapalı. Bu yüzden araç arama yapmaz, yalnız
kullanıcının verdiği devlet kayıt numarasıyla (NGR, ör. K940001000_) tek belgeyi getirir. Koşul (adilet.zan.kz/terms,
07.12.2026): normatif hukuki işlem metinleri telif konusu değildir, mesleki kullanım serbesttir, kaynak "НЦПС
«Әділет»" gösterilir, aşırı yük getiren robot yasaktır.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict, Optional

import canli_kaynak as ck

SITE = "https://adilet.zan.kz/"
IZINLI = ("adilet.zan.kz",)
ATIF = "НЦПС «Әділет» (adilet.zan.kz)"
_NGR = re.compile(r"^[A-Za-z0-9_]{5,20}$")
_MADDE = re.compile(r"^\d{1,4}(-\d{1,3})?$")
_H3 = re.compile(r"(?is)<h3\b[^>]*>(.*?)</h3\s*>")


def ngr_dogru(ngr: str) -> bool:
    return bool(_NGR.match(ngr or ""))


def madde_dogru(madde: str) -> bool:
    return bool(_MADDE.match(madde or ""))


def sayfa_baglantisi(ngr: str, dil: str = "rus") -> str:
    return "%s%s/docs/%s" % (SITE, dil, ngr)


def belge_getir(ngr: str) -> Optional[Dict[str, Any]]:
    url = SITE + "api/documents/by-ngr/" + urllib.parse.quote(ngr)
    try:
        veri = ck.json_al("GET", url, izinli=IZINLI)
    except ck.KaynakHatasi as exc:
        if exc.kod == "NOT_FOUND":
            return None
        raise
    if not isinstance(veri, dict) or not isinstance(veri.get("document"), dict):
        raise ck.KaynakHatasi("UPSTREAM_ERROR", "Adilet yanıtının biçimi beklenen gibi değil (document yok)", url)
    return veri["document"]


def kunye(d: Dict[str, Any], ngr: str) -> Dict[str, Any]:
    ext = d.get("extended_metadata") or {}
    resmi = (ext.get("voa") or d.get("official_name") or "").strip()
    baslik = (d.get("title_ru") or "").strip()
    atif = baslik if not resmi or resmi.rstrip(".") == baslik.rstrip(".") else "%s (%s)" % (baslik, resmi.rstrip("."))
    return {
        "citation": atif or resmi,
        "title": baslik or None,
        "official_name": resmi or None,
        "registration_number": d.get("group_number") or ngr,
        "document_type": d.get("document_type_name_ru") or d.get("document_type") or None,
        "adoption_number": d.get("adoption_number") or None,
        "publication": ext.get("pub") or d.get("publication_reference") or None,
        "legal_sphere": d.get("legal_sphere_name_ru") or None,
        "is_actual": d.get("is_actual"),
        "available_languages": d.get("available_languages") or [],
        "source_url": sayfa_baglantisi(ngr),
        "other_language_urls": {dl: sayfa_baglantisi(ngr, dl) for dl in (d.get("available_languages") or [])
                                if dl in ("kaz", "eng")},
    }


def madde_html(html: str, madde: str) -> Optional[str]:
    """``Статья <madde>.`` başlığından bir sonraki başlığa (h3) kadar olan HTML. Yoksa None."""
    bas = None
    for m in _H3.finditer(html or ""):
        icerik = ck.html_metne(m.group(1))
        if bas is None:
            if re.match(r"^Статья\s+%s\.(\s|$)" % re.escape(madde), icerik):
                bas = m.start()
        else:
            return html[bas:m.start()]
    return html[bas:] if bas is not None else None
