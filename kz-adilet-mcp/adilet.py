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

import os
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import canli_kaynak as ck

SITE = "https://adilet.zan.kz/"
IZINLI = ("adilet.zan.kz",)
ATIF = "НЦПС «Әділет» (adilet.zan.kz)"
# 10.12.2026'dan beri sunucu TLS zincirinde ara sertifikayı göndermiyor; Linux'ta OpenSSL zinciri kuramıyor
# ("unable to get local issuer certificate"). Resmî ara sertifika (yaprağın AIA adresinden, DigiCert Global Root G2
# altında) yalnız bu ana bilgisayar için zincire eklenir; doğrulama kapanmaz (canli_kaynak.ara_sertifika_ekle).
ARA_SERTIFIKA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "guven", "adilet_ara_sertifika.pem")
ck.ara_sertifika_ekle("adilet.zan.kz", ARA_SERTIFIKA)
_NGR = re.compile(r"^[A-Za-z0-9_]{5,20}$")
_MADDE = re.compile(r"^[0-9]{1,4}(-[0-9]{1,3})?$")
# Açılış ve kapanış ayrı aranır, eşleştirme tek geçişte: kapanmayan binlerce <h3> ikinci dereceden yavaşlamaz
# (güvenlik incelemesi L2, 07.12.2026).
_H3_AC = re.compile(r"(?i)<h3\b[^<>]*>")
_H3_KAPA = re.compile(r"(?i)</h3\s*>")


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


def basliklar(html: str) -> List[Tuple[int, str]]:
    """Her ``<h3>`` başlığının başladığı yer ve iç HTML'i, sırayla. Bir açılış kendisinden sonraki ilk kapanışla
    eşleşir; arada kalan açılışlar o başlığın içindedir (eski ``<h3>(.*?)</h3>`` deseniyle aynı sonuç)."""
    kapanislar = [k for k in _H3_KAPA.finditer(html)]
    out: List[Tuple[int, str]] = []
    j, son = 0, 0
    for m in _H3_AC.finditer(html):
        if m.start() < son:
            continue
        while j < len(kapanislar) and kapanislar[j].start() < m.end():
            j += 1
        if j == len(kapanislar):
            break
        out.append((m.start(), html[m.end():kapanislar[j].start()]))
        son = kapanislar[j].end()
    return out


def madde_html(html: str, madde: str) -> Optional[str]:
    """``Статья <madde>.`` başlığından bir sonraki başlığa (h3) kadar olan HTML. Yoksa None."""
    html = html or ""
    bas = None
    desen = re.compile(r"^Статья\s+%s\.(\s|$)" % re.escape(madde))
    for yer, ic in basliklar(html):
        if bas is None:
            if desen.match(ck.html_metne(ic)):
                bas = yer
        else:
            return html[bas:yer]
    return html[bas:] if bas is not None else None
