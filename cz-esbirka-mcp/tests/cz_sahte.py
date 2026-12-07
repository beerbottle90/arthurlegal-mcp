"""Çevrimdışı kaynak: ``canli_kaynak.GONDERICI`` yerine kayıtlı yanıtlar (T088).

Fikstürler bu arka ucun araçlarıyla 07.12.2026'da kaynaktan canlı alınmış yanıtlardır (``tests/fixtures``); test
içinde kurulan küçük JSON'lar yalnız boş sonuç ya da hata gibi kenar durumlarıdır. Modül adı arka ucun önekini taşır:
her arka ucun testleri kendi dizinini ``sys.path``'e koyar, ortak bir ad aynı süreçte çakışırdı.
"""

from __future__ import annotations

import gzip
import importlib.util
import os
import sys
import urllib.parse
from typing import Any, Dict, List, Sequence, Tuple, Union

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
FIXTURES = os.path.join(HERE, "fixtures")
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

import canli_kaynak as ck  # noqa: E402

_KOD = {400: "BAD_REQUEST", 401: "UPSTREAM_REFUSED", 403: "UPSTREAM_REFUSED", 404: "NOT_FOUND",
        429: "UPSTREAM_RATE_LIMIT"}
Cevap = Union[str, bytes, int, Exception]


def oku(ad: str) -> bytes:
    yol = os.path.join(FIXTURES, ad)
    if ad.endswith(".gz"):
        with gzip.open(yol, "rb") as fh:
            return fh.read()
    with open(yol, "rb") as fh:
        return fh.read()


class Sahte:
    """Her isteği kaydeder; iğnelerinin hepsi ``METHOD url body`` içinde geçen ilk rotanın cevabını verir.

    Cevap bir fikstür adı, ham bayt, HTTP durum kodu (hata olarak) ya da doğrudan bir istisnadır."""

    def __init__(self, rotalar: Sequence[Tuple[Sequence[str], Cevap]]) -> None:
        self.rotalar = list(rotalar)
        self.istekler: List[Dict[str, Any]] = []

    def __call__(self, method, url, govde, basliklar, zaman_asimi, en_cok_bayt, izinli):
        govde_ = (govde or b"").decode("utf-8")
        self.istekler.append({"method": method, "url": url, "body": govde_, "headers": dict(basliklar),
                              "izinli": tuple(izinli)})
        anahtar = "%s %s %s" % (method, urllib.parse.unquote(url), govde_)
        for igneler, cevap in self.rotalar:
            if all(i in anahtar for i in igneler):
                if isinstance(cevap, Exception):
                    raise cevap
                if isinstance(cevap, int):
                    raise ck.KaynakHatasi(_KOD.get(cevap, "UPSTREAM_ERROR"), "HTTP %d" % cevap, url, cevap)
                veri = cevap if isinstance(cevap, bytes) else oku(cevap)
                tur = "text/html; charset=utf-8" if str(cevap).endswith(".html") else "application/json; charset=utf-8"
                return 200, {"content-type": tur}, veri
        raise AssertionError("beklenmeyen istek: " + anahtar[:300])


def kur(rotalar: Sequence[Tuple[Sequence[str], Cevap]]) -> Sahte:
    """Sahte göndericiyi takar ve önbelleği boşaltır; testin ``tearDown``'ı ``birak()`` çağırır."""
    sahte = Sahte(rotalar)
    ck.onbellegi_bosalt()
    ck.GONDERICI = sahte
    return sahte


def birak() -> None:
    ck.GONDERICI = ck._gonder
    ck.onbellegi_bosalt()


def sunucu() -> Any:
    """Bu arka ucun server.py'si, öteki arka uçların ``server`` modülüyle çakışmayan bir adla."""
    ad = "srv_test_" + os.path.basename(BACKEND).replace("-", "_")
    if ad in sys.modules:
        return sys.modules[ad]
    spec = importlib.util.spec_from_file_location(ad, os.path.join(BACKEND, "server.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[ad] = mod
    spec.loader.exec_module(mod)
    return mod


def arac(mod: Any, ad: str, **args: Any) -> Any:
    return next(t for t in mod.TOOLS if t.name == ad).handler(args)
