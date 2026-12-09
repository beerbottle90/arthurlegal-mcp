"""Offline source for the foreign accuracy test (tests/test_yabanci_dogruluk.py): the answers ``duman.py --kaydet``
recorded on 2026-12-09 (``fixtures/canli_2026_12_09``), served by request. Same interface as the other backends'
``<prefix>_sahte`` helpers: ``kur(rotalar)``, ``sunucu()``, ``arac(mod, name, **args)``, ``birak()``. ``rotalar`` is
unused here: the index of the recording is the route table. The module name carries the backend's prefix.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import urllib.error
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
KAYIT = os.path.join(HERE, "fixtures", "canli_2026_12_09")
ANAHTAR_ENV = "GOVINFO_API_KEY"


class _Resp:
    def __init__(self, body: bytes, ctype: str):
        self.body, self.status, self.headers = body, 200, {"Content-Type": ctype}

    def read(self, n: int = -1) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *e):
        return False


class Sahte:
    def __init__(self) -> None:
        with open(os.path.join(KAYIT, "index.json"), encoding="utf-8") as fh:
            self.index: Dict[str, Dict[str, Any]] = json.load(fh)
        self.istekler: List[str] = []

    def __call__(self, req, timeout=None):
        key = "%s %s" % (req.get_method(), req.full_url) + ((" " + req.data.decode("utf-8")) if req.data else "")
        self.istekler.append(key)
        e = self.index.get(key)
        if e is None:
            raise AssertionError("beklenmeyen istek: " + key[:300])
        with open(os.path.join(KAYIT, e["file"]), "rb") as fh:
            body = fh.read()
        if e["status"] != 200:
            hdrs = {"Location": e["location"]} if e["location"] else {}
            raise urllib.error.HTTPError(req.full_url, e["status"], "x", hdrs, io.BytesIO(body))
        return _Resp(body, e["content_type"] or "")


_ESKI: Dict[str, Any] = {}


def sunucu() -> Any:
    """This backend's server.py under a name that does not clash with the other backends' ``server``."""
    ad = "srv_test_" + os.path.basename(BACKEND).replace("-", "_")
    if ad in sys.modules:
        return sys.modules[ad]
    if BACKEND not in sys.path:
        sys.path.insert(0, BACKEND)
    spec = importlib.util.spec_from_file_location(ad, os.path.join(BACKEND, "server.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[ad] = mod
    spec.loader.exec_module(mod)
    return mod


def kur(rotalar: Any = None) -> Sahte:
    """Plugs the recording in, resets the source limit (no waiting) and sets a stand in search key."""
    srv = sunucu()
    usfed = sys.modules[srv.UsClient.__module__]
    usfed.sinir_sifirla()
    for host in usfed.SINIRLAR:
        usfed.sinir_al(host, uyku=lambda s: None)
    sahte = Sahte()
    _ESKI["client"], _ESKI["env"] = srv._client, os.environ.get(ANAHTAR_ENV)
    srv._client = usfed.UsClient(opener=sahte)
    os.environ[ANAHTAR_ENV] = "deneme"
    return sahte


def birak() -> None:
    srv = sunucu()
    if "client" in _ESKI:
        srv._client = _ESKI.pop("client")
    eski = _ESKI.pop("env", None)
    if eski is None:
        os.environ.pop(ANAHTAR_ENV, None)
    else:
        os.environ[ANAHTAR_ENV] = eski


def arac(mod: Any, ad: str, **args: Any) -> Any:
    return next(t for t in mod.TOOLS if t.name == ad).handler(args)
