"""Bir kaynağa kanca atmadan önce yoklama (T063): robots.txt, giriş zorunluluğu, CAPTCHA, WAF izi ve erişim.

    python kaynak_yoklama.py https://www.kaysis.gov.tr [--yol /ek/sayfa] [--json cikti.json]

Her istek açık istemci adıyla (net.ACIK_UA) ve en az 3 sn arayla gider; yalnız GET, yalnız verilen alan adı.
Çıktı: her sayfanın durum kodu, son adresi, içerik türü, boyutu, sayfadaki formlar (action, method, alan adları),
arama ya da mevzuat geçen bağlantılar, giriş, CAPTCHA ve WAF işaretleri; robots.txt metni ve verilen yolların
robots kurallarına göre okunup okunamayacağı. Karar vermez: yoklama sonucunu yazar, karar PM'indir.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.robotparser
from typing import Any, Dict, List

from net import ACIK_UA, Http, HttpError

ARALIK_SN = 3.0

_CAPTCHA = re.compile(r"recaptcha|hcaptcha|g-recaptcha|captcha|turnstile|cf-challenge", re.I)
_WAF = re.compile(r"cloudflare|cf-ray|incapsula|imperva|akamai|f5|bigip|request rejected|the requested url was "
                  r"rejected|access denied|erişim engellendi|support id", re.I)
_GIRIS = re.compile(r"type=[\"']password[\"']|e-devlet ile giriş|giriş yap|oturum aç|login", re.I)
_FORM = re.compile(r"<form\b([^>]*)>(.*?)</form>", re.I | re.S)
_ATTR = re.compile(r"(\w[\w-]*)\s*=\s*[\"']([^\"']*)[\"']")
_ALAN = re.compile(r"<(?:input|select|textarea)\b[^>]*\bname\s*=\s*[\"']([^\"']+)[\"']", re.I)
_LINK = re.compile(r"<a\b[^>]*href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
_ETIKET = re.compile(r"<[^>]+>")


def _sayfa(http: Http, url: str) -> Dict[str, Any]:
    kayit: Dict[str, Any] = {"url": url}
    try:
        durum, bas, govde, son = http.request("GET", url, retries=0)
    except HttpError as exc:
        kayit.update(durum=exc.status, hata=str(exc)[:300])
        govde_b = getattr(exc, "body", b"") or b""
        metin = govde_b.decode("utf-8", "replace") if isinstance(govde_b, bytes) else str(govde_b)
        kayit["waf_izi"] = sorted({m.group(0).lower() for m in _WAF.finditer(metin)})[:8]
        return kayit
    metin = govde.decode("utf-8", "replace") if isinstance(govde, bytes) else str(govde)
    kayit.update(durum=durum, son_adres=son, icerik_turu=bas.get("Content-Type", ""), boyut=len(metin),
                 sunucu=bas.get("Server", ""), cerez_adlari=sorted({c.split("=", 1)[0].strip() for c in
                                                                     bas.get("Set-Cookie", "").split(",") if "=" in c})[:10])
    formlar: List[Dict[str, Any]] = []
    for m in _FORM.finditer(metin):
        attrs = dict((k.lower(), v) for k, v in _ATTR.findall(m.group(1)))
        formlar.append({"action": attrs.get("action", ""), "method": attrs.get("method", "get").lower(),
                        "alanlar": _ALAN.findall(m.group(2))[:20]})
    kayit["formlar"] = formlar[:10]
    baglantilar = []
    for href, yazi in _LINK.findall(metin):
        yazi = " ".join(_ETIKET.sub(" ", yazi).split())[:80]
        if re.search(r"ara|search|mevzuat|sorgu|detay", href + " " + yazi, re.I):
            baglantilar.append({"href": urllib.parse.urljoin(son, href), "yazi": yazi})
    kayit["baglantilar"] = baglantilar[:40]
    kayit["captcha_izi"] = sorted({m.group(0).lower() for m in _CAPTCHA.finditer(metin)})[:8]
    kayit["waf_izi"] = sorted({m.group(0).lower() for m in _WAF.finditer(metin + json.dumps(bas))})[:8]
    kayit["giris_izi"] = sorted({m.group(0).lower() for m in _GIRIS.finditer(metin)})[:8]
    kayit["basi"] = " ".join(_ETIKET.sub(" ", metin).split())[:600]
    return kayit


def yokla(taban: str, yollar: List[str]) -> Dict[str, Any]:
    taban = taban.rstrip("/")
    host = urllib.parse.urlsplit(taban).hostname or ""
    alan = host[4:] if host.startswith("www.") else host
    http = Http(taban, {"User-Agent": ACIK_UA, "Accept": "text/html,text/plain,*/*"}, allowed_domains=[alan],
                timeout=30.0)
    sonuc: Dict[str, Any] = {"taban": taban, "istemci": ACIK_UA, "zaman": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                                                     time.gmtime())}
    robots = _sayfa(http, taban + "/robots.txt")
    rp = urllib.robotparser.RobotFileParser()
    if robots.get("durum") == 200:
        try:
            _, _, govde, _ = http.request("GET", taban + "/robots.txt", retries=0)
            metin = govde.decode("utf-8", "replace") if isinstance(govde, bytes) else str(govde)
        except HttpError:
            metin = ""
        robots["metin"] = metin[:3000]
        rp.parse(metin.splitlines())
        time.sleep(ARALIK_SN)
    sonuc["robots"] = robots
    sayfalar = []
    for yol in ["/"] + yollar:
        url = urllib.parse.urljoin(taban + "/", yol.lstrip("/"))
        izin = rp.can_fetch(ACIK_UA, url) if robots.get("durum") == 200 else None
        if izin is False:
            sayfalar.append({"url": url, "robots": "yasak", "istenmedi": True})
            continue
        time.sleep(ARALIK_SN)
        kayit = _sayfa(http, url)
        kayit["robots"] = "izinli" if izin else ("robots.txt yok" if izin is None else "yasak")
        sayfalar.append(kayit)
    sonuc["sayfalar"] = sayfalar
    return sonuc


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("taban")
    ap.add_argument("--yol", action="append", default=[])
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    sonuc = yokla(a.taban, a.yol)
    metin = json.dumps(sonuc, ensure_ascii=False, indent=1)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            f.write(metin)
    sys.stdout.buffer.write(metin.encode("utf-8") + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
