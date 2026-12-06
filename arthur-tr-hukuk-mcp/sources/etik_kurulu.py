"""Kamu Görevlileri Etik Kurulu kararları (etik.gov.tr): etik ihlal kararları ve ilke kararları.

Two pages publish the Board's decisions, each in full on one page:

* ``/kararlar/etik-ihlal-kararlari/``: one card per decision (59 on 05.12.2026, 2008 to 2025) with the
  number (``data-title="2025/44"``), the PDF (``/media/<key>/<file>.pdf``), the subject (``Kararın Konusu``) and
  keywords (``Anahtar Kelimeler``);
* ``/kararlar/ilke-kararlari/``: the principle decisions (4) as ``2024/108 sayılı İlke Kararı`` links with
  their title in brackets.

The cards carry only part of each year's numbers (one 2025 decision, numbered 44), so the results say the list
is what the Board publishes on its site, not its whole archive. The decision PDFs are anonymised (``…``).
Search filters the two lists; the text comes from the PDF with ``get`` and is indexed by ``crawl``.

Citation from the list: ``Kamu Görevlileri Etik Kurulu, 2025/44 sayılı karar`` (the card gives no date; the
PDF's own date field is anonymised).
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from textx import paginate
from sources import Source
from sources.kurum_ortak import (HttpError, Onbellek, erisilemez, gecersiz, istemci, kunye, liste_suz,
                                 liste_tara, ozet, pdf_oku, sayi, yapi_degisti)

BASE = "https://www.etik.gov.tr"
IHLAL = "/kararlar/etik-ihlal-kararlari/"
ILKE = "/kararlar/ilke-kararlari/"
SAYFA = BASE + IHLAL

# www.etik.gov.tr sends only its leaf certificate (CN=etik.gov.tr, valid until 09.06.2027): the issuing CA is
# missing from the handshake, so a client without AIA fetching fails with "unable to get local issuer
# certificate" (seen from GitHub's runners on 05.12.2026) while browsers fetch the CA themselves. This is that
# CA, added to this client's store only (net.chain_context): verification stays on and the chain must still end
# at DigiCert TLS RSA4096 Root G5 from the system store.
# Source: the leaf's own AIA "CA Issuers" address
# http://cacerts.digicert.com/GeoTrustG5TLSRSA4096SHA3842022CA1.crt, fetched 05.12.2026. Subject: GeoTrust G5
# TLS RSA4096 SHA384 2022 CA1; issuer: DigiCert TLS RSA4096 Root G5; valid until 25.05.2032; SHA-256
# 00:30:C6:8C:53:FC:05:23:7F:CC:7A:B6:01:7D:81:FE:BB:A0:63:15:52:6C:57:F7:E7:29:07:C8:7B:98:2B:61
# (tests/test_kurum_dalga2.py checks it).
_GEOTRUST_G5_2022_CA1 = """-----BEGIN CERTIFICATE-----
MIIGuzCCBKOgAwIBAgIQDqcatLmzD2f1puYxdp3OnDANBgkqhkiG9w0BAQwFADBN
MQswCQYDVQQGEwJVUzEXMBUGA1UEChMORGlnaUNlcnQsIEluYy4xJTAjBgNVBAMT
HERpZ2lDZXJ0IFRMUyBSU0E0MDk2IFJvb3QgRzUwHhcNMjIwNTI2MDAwMDAwWhcN
MzIwNTI1MjM1OTU5WjBYMQswCQYDVQQGEwJVUzEXMBUGA1UEChMORGlnaUNlcnQs
IEluYy4xMDAuBgNVBAMTJ0dlb1RydXN0IEc1IFRMUyBSU0E0MDk2IFNIQTM4NCAy
MDIyIENBMTCCAiIwDQYJKoZIhvcNAQEBBQADggIPADCCAgoCggIBAL4V72JF7Pv3
nHcNcBJCuQbhZ4XfdWMJLRcbDKCOvqXu1zkIQYYSX5P/Q7I+G45fKK1AIfQNC2gp
2B2vHuncmqUUQtrDBXOpMq3D0MovcAaj7J0+TVAMTGv6aoG70u1hniQZEPOOT3sY
xwPxvQw1yoDLAv+90XTuQ4793V7Bq3j5FcLZSSx1M8CEDXj22hixzjiaxf6XNeM7
uEL/avWriOMv+HGE5gaKIe/QVGNqcJlnJLyyi2zHMPV+M5fF4/vwk9TOLY1FGNTg
l58tlqicKfsvoaftdoErQkRirjtG7wsLpmlUaw5vFxe3f0hByr6EFe6adp1yQU0D
moA06VJpceY6Jw2afvPOhAf/fSWQr1q9FRtTH25hh/wrAWiwR5cbJJMIkZv07oSH
s5qs3DxswsdwKe7BGRwA7kgxczZ13NX+r7iQOsIIhPuicapQg4OU5vNGSI6G9Ot5
uung6KMV3hDUjZvafqKfAyyAiTRF/tuGG+uqnGJySTmEPrr5RiP72NEg6htJdg4P
ID8wHZNm7OXhvFMEZvYs+veEqaj2ZiK3bgnhdkcvNbi69JhdvV19Et5LRvU5mhRH
Xj0z4E020S4GG9B7lsP39DlcLmH9O5KSk/DFcTyFeKJnZFWcvn/WV3+Hqd4XGMAF
xJIp36TGHS6tqcFoL2haw829jFbGXpw9AgMBAAGjggGKMIIBhjASBgNVHRMBAf8E
CDAGAQH/AgEAMB0GA1UdDgQWBBSYlEYfmEHMb9QUZN2KF32dOuwVSzAfBgNVHSME
GDAWgBRRMxztNkCvF9MlzWlo8q9OIz6zQTAOBgNVHQ8BAf8EBAMCAYYwHQYDVR0l
BBYwFAYIKwYBBQUHAwEGCCsGAQUFBwMCMHoGCCsGAQUFBwEBBG4wbDAkBggrBgEF
BQcwAYYYaHR0cDovL29jc3AuZGlnaWNlcnQuY29tMEQGCCsGAQUFBzAChjhodHRw
Oi8vY2FjZXJ0cy5kaWdpY2VydC5jb20vRGlnaUNlcnRUTFNSU0E0MDk2Um9vdEc1
LmNydDBGBgNVHR8EPzA9MDugOaA3hjVodHRwOi8vY3JsMy5kaWdpY2VydC5jb20v
RGlnaUNlcnRUTFNSU0E0MDk2Um9vdEc1LmNybDA9BgNVHSAENjA0MAsGCWCGSAGG
/WwCATAHBgVngQwBATAIBgZngQwBAgEwCAYGZ4EMAQICMAgGBmeBDAECAzANBgkq
hkiG9w0BAQwFAAOCAgEAP/rmk/NMCKHibrQF3m7KbdzCnaRwxJwqi8l1A+iJqjYC
5hb1X1R8xKEJtBZ7tBjoHsI5/TChrj/f8Ohe3RdilEz2jGjPX34AinRkUj1zXtFh
YmPOdI9nrmbjDJwjHPsnP1dcK3R+uqvRlCUy4eZAhSLxjt8EY8tdE+J37qqCOZWK
MPkVZMpB3cjCmj8Hnp3n7x7wCEDEKf2MBeFfbxYv5uiK+HpwMqNMttqGS8uTyhKn
Qyqj25+oovQssNc4Q8hkhpInaVjOEJktrKoVqrdXlrh0laEf1bks/WQWtKeyqWzN
vAtut82uXZ+ZL9e7+Fqgvis5Du394HoUdzS+BCiNeQnnAl5vDv7RL34EEnD4ExLW
JPGjBgU9TxZl+98UEbV+IEHvfc02awUeAr4/fMbdrBXTqkfIP37mHFeU82HvY/7h
33LhxYYACPLWAcCwYYyMd+bY4VTNoT+R9m6PlilbUbyRYVK5vWQz3lX3BvmnDp05
4KVJZEEolW0lILfaf8kYyeZaiQJqWxIJwCa2j1Whu1Lf3wFpu0JpgoNqOpO6QTj1
mSX+s8a6YgodE4XsXakXcpwcUnQtdGEDxMtkjYsmSCXggjF9zPFi9s4ySBhmjjw5
K2uxLnI+Cf0vWDn/wAOxm/sV4Aq8tMfRuAlF23HIHJVLVJ4OLeYKphjOq8+W/ZM=
-----END CERTIFICATE-----
"""

_http = istemci(BASE, ("www.etik.gov.tr", "etik.gov.tr"), timeout=60.0, intermediates=_GEOTRUST_G5_2022_CA1)

KAPSAM = ("Kurulun sitesinde yayımladığı kararlardır, tam arşiv değildir: ihlal kararları listesinde her yılın "
          "yalnız bir kısmı var (ör. 2025'ten yalnız 2025/44).")
_KART = re.compile(r'data-title="\s*(\d{4}/\d+)\s*"(.*?)(?=data-title="|\Z)', re.S)
_PDF = re.compile(r'href="(/media/[^"]+\.pdf)"', re.I)
_KONU = re.compile(r"Kararın Konusu</h6>\s*<p[^>]*>(.*?)</p>", re.S)
_ANAHTAR = re.compile(r"Anahtar Kelimeler</h6>\s*<p[^>]*>(.*?)</p>", re.S)
_ILKE = re.compile(r'<a[^>]*href="(/media/[^"]+\.pdf)"[^>]*>\s*(\d{4}/\d+)\s+sayılı İlke Kararı\s*</a>\s*\(([^)]*)\)',
                   re.I)
_KIMLIK = re.compile(r"^(?:etik_kurulu:)?(ihlal|ilke):(\d{4}/\d+)$")


def _yazi(parca: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", parca or ""))).strip()


def _url(yol: str) -> str:
    return BASE + urllib.parse.quote(urllib.parse.unquote(_html.unescape(yol)))


def ihlaller(sayfa: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    gorulen = set()
    for m in _KART.finditer(sayfa):
        no, govde = m.group(1), m.group(2)
        pdf = _PDF.search(govde)
        if not pdf or no in gorulen:
            continue
        gorulen.add(no)
        konu, anahtar = _KONU.search(govde), _ANAHTAR.search(govde)
        out.append({"id": "ihlal:%s" % no, "tur": "ihlal", "karar_no": no,
                    "konu": _yazi(konu.group(1)) if konu else "",
                    "anahtar_kelimeler": _yazi(anahtar.group(1)) if anahtar else "",
                    "source_url": _url(pdf.group(1)),
                    "citation": kunye("Kamu Görevlileri Etik Kurulu", "%s sayılı karar" % no)})
    return out


def ilkeler(sayfa: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    gorulen = set()
    for m in _ILKE.finditer(sayfa):
        no = m.group(2)
        if no in gorulen:
            continue
        gorulen.add(no)
        out.append({"id": "ilke:%s" % no, "tur": "ilke", "karar_no": no, "konu": _yazi(m.group(3)),
                    "anahtar_kelimeler": "", "source_url": _url(m.group(1)),
                    "citation": kunye("Kamu Görevlileri Etik Kurulu", "%s sayılı ilke kararı" % no)})
    return out


def _yukle() -> List[Dict[str, Any]]:
    kararlar = ihlaller(_http.get_text(IHLAL))
    if not kararlar:
        raise ValueError("ihlal kartı yok")
    return kararlar + ilkeler(_http.get_text(ILKE))


_liste = Onbellek(_yukle)


def _kararlar() -> Any:
    try:
        return _liste.al()
    except HttpError as exc:
        return erisilemez("Kamu Görevlileri Etik Kurulu", exc, SAYFA)
    except ValueError:
        return yapi_degisti("Kamu Görevlileri Etik Kurulu", SAYFA)


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    q = (args.get("query") or "").strip()
    tur = (args.get("tur") or "").strip().lower()
    if tur and tur not in ("ihlal", "ilke"):
        return gecersiz("tur 'ihlal' ya da 'ilke' olmalı.")
    limit = sayi(args.get("limit") or args.get("page_size"), 20)
    sayfa = sayi(args.get("page"), 1, en_cok=100)
    kayitlar = _kararlar()
    if isinstance(kayitlar, dict):
        return kayitlar
    yil = str(args.get("year") or "").strip()
    kayitlar = [k for k in kayitlar if (not tur or k["tur"] == tur) and (not yil or k["karar_no"].startswith(yil + "/"))]
    bulunan = liste_suz(kayitlar, q, ("konu", "anahtar_kelimeler", "karar_no"))
    sonuclar = []
    for k in bulunan[(sayfa - 1) * limit: sayfa * limit]:
        s = dict(k)
        s["excerpt"] = ozet(s["konu"], q)
        sonuclar.append(s)
    return {"query": q, "total": len(bulunan), "page": sayfa, "results": sonuclar, "source_url": SAYFA,
            "kapsam": KAPSAM,
            "note": "Arama kurulun listesinde (kararın konusu, anahtar kelimeler, numara). Tam metin "
                    "kurum_karari_getir(kurum='etik_kurulu', id=...) ile PDF'ten; kararlar anonimleştirilmiş "
                    "yayımlanır."}


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip()
    m = _KIMLIK.match(kimlik)
    if not m:
        return gecersiz("id, kurum_karari_ara sonucundaki kimliktir (ör. ihlal:2025/44 ya da ilke:2024/108).")
    kayitlar = _kararlar()
    if isinstance(kayitlar, dict):
        return kayitlar
    k = next((x for x in kayitlar if x["id"] == "%s:%s" % (m.group(1), m.group(2))), None)
    if k is None:
        return {"error": "Etik Kurulu listesinde %s yok." % kimlik, "error_code": "NOT_FOUND", "retry": False,
                "source_url": SAYFA}
    sonuc = pdf_oku(_http, k["source_url"][len(BASE):], k["source_url"], "Kamu Görevlileri Etik Kurulu")
    if isinstance(sonuc, dict):
        sonuc.update({"citation": k["citation"], "konu": k["konu"]})
        return sonuc
    metin, sayfa_sayisi = sonuc
    out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": k["id"], "source_url": k["source_url"], "citation": k["citation"], "karar_no": k["karar_no"],
                "konu": k["konu"], "pdf_sayfa": sayfa_sayisi, "kapsam": KAPSAM})
    return out


def crawl(index, limit: int = 40, log=print, **_: Any) -> Dict[str, Any]:
    kayitlar = _yukle()

    def kayit(k: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        sonuc = pdf_oku(_http, k["source_url"][len(BASE):], k["source_url"], "Kamu Görevlileri Etik Kurulu")
        if isinstance(sonuc, dict):
            if sonuc.get("error_code") in ("UPSTREAM_UNAVAILABLE", "UPSTREAM_RATE_LIMIT"):
                raise HttpError(0, k["source_url"], sonuc["error"].encode("utf-8"))
            return None
        yil = k["karar_no"][:4]
        return {"ref": k["ref"], "url": k["source_url"], "lang": "tr", "date": "", "status": k["tur"],
                "court": "Kamu Görevlileri Etik Kurulu",
                "title": "Etik Kurulu %s sayılı %s: %s" % (k["karar_no"], "ilke kararı" if k["tur"] == "ilke" else "karar",
                                                           k["konu"][:200]),
                "body": "%s\n\nAnahtar kelimeler: %s\n\n%s" % (k["konu"], k["anahtar_kelimeler"], sonuc[0]),
                "citation": k["citation"], "meta": {"kurum": "etik_kurulu", "tur": k["tur"], "yil": yil, "metin": "pdf"}}

    adaylar = [dict(k, ref="etik_kurulu:" + k["id"]) for k in kayitlar]
    return liste_tara(index, "etik_kurulu", adaylar, kayit, limit, log)


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Kararın konusu, anahtar kelimeler, numara"},
    "tur": {"type": "string", "enum": ["ihlal", "ilke"], "description": "ihlal kararı ya da ilke kararı (boş: ikisi)"},
    "year": {"type": "integer"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "kurum_karari_ara sonucundaki kimlik (ihlal:2025/44, ilke:2024/108)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="etik_kurulu", label="Kamu Görevlileri Etik Kurulu: etik ihlal kararları ve ilke kararları", kind="kurum",
    notes="Canlı + yerel indeks. Üst kademe kamu görevlileri hakkında etik ihlal kararları ve ilke kararları "
          "(2024/108 yapay zekâ). Kurulun sitesinde yayımladığı seçki, tam arşiv değil. Arama listede (konu, "
          "anahtar kelimeler); tam metin PDF'ten, kararlar anonimleştirilmiş.",
    search=search, get=get, crawl=crawl, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=SAYFA,
)
