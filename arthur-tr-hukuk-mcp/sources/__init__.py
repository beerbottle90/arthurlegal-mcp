"""Source registry for arthur-tr-hukuk-mcp.

Every upstream is a module in this package exposing a ``SOURCE`` object. The
server iterates the registry to build tools and the ``status`` report; the
crawler iterates it to build the local index. Adding a regulator means adding
one module here and nothing else.

A source declares:

``key``        short id used in tool parameters (``rekabet``, ``epdk`` …)
``label``      human label with the issuing body's full Turkish name
``kind``       ``ictihat`` | ``mevzuat`` | ``kurum`` | ``gazete`` | ``kurallar``
``live``       True when search/get go to the upstream at query time
``crawlable``  True when ``crawl(index, **opts)`` can populate the local index
``notes``      what the model must know before citing this source
``search(args) -> dict``  and  ``get(args) -> dict`` are the tool handlers.
``nitelik``    the body's legal nature when it is not a state source (sports bodies)
``baglanti(args) -> dict``  a link only source: official pages and why decisions are not read here

A module exposes ``SOURCE`` (one upstream) or ``SOURCES`` (several boards of one body sharing one client).
"""

from __future__ import annotations

import importlib
from typing import Any, Callable, Dict, List, Optional


class Source:
    def __init__(self, key: str, label: str, kind: str, notes: str,
                 search: Optional[Callable[[Dict[str, Any]], Any]] = None,
                 get: Optional[Callable[[Dict[str, Any]], Any]] = None,
                 crawl: Optional[Callable[..., Dict[str, Any]]] = None,
                 live: bool = True, search_schema: Optional[Dict[str, Any]] = None,
                 get_schema: Optional[Dict[str, Any]] = None,
                 extra_tools: Optional[List[Any]] = None,
                 homepage: str = "", nitelik: str = "",
                 baglanti: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None) -> None:
        self.key = key
        self.label = label
        self.kind = kind
        self.notes = notes
        self.search = search
        self.get = get
        self.crawl = crawl
        self.live = live
        self.crawlable = crawl is not None
        self.search_schema = search_schema or {}
        self.get_schema = get_schema or {}
        self.extra_tools = extra_tools or []
        self.homepage = homepage
        # The issuing body's legal nature when it is not a state source (T071: "devlet kaynağı değil, ...").
        self.nitelik = nitelik
        # A link only source (T071): no search, no get, no index; ``baglanti(args)`` answers with the official
        # pages and the reason the decisions are not read here. Never an empty result list.
        self.baglanti = baglanti

    def describe(self) -> Dict[str, Any]:
        out = {"key": self.key, "label": self.label, "kind": self.kind, "live": self.live,
               "crawlable": self.crawlable, "homepage": self.homepage, "tur": self.tur()}
        if self.nitelik:
            out["nitelik"] = self.nitelik
        return out

    def tur(self) -> str:
        """How the source answers, in the words the tool list shows: live, local index, both or link only."""
        if self.baglanti is not None and not self.search and not self.crawlable:
            return "yalnız bağlantı"
        if self.live and self.crawlable:
            return "canlı + yerel indeks"
        return "canlı" if self.live else "yerel indeks"

    def karar_verir(self) -> bool:
        """True when the source returns decisions (live or from the index); False for a link only source."""
        return self.tur() != "yalnız bağlantı"


# Order matters: it is the order the model sees in `kurum` enums and in status.
MODULES = [
    "bedesten_ictihat",
    "anayasa",
    "uyusmazlik",
    "bedesten_mevzuat",
    "resmi_gazete",
    "rekabet",
    "epdk",
    "spk",
    "bddk",
    "kvkk",
    "btk",
    "gib",
    "sigorta_tahkim",
    "tihek",
    "tbb_disiplin",
    "rtuk",
    "sayistay",
    "reklam_kurulu",
    "ysk",
    "etik_kurulu",
    "hsk",
    "aihm_ceviri",
    "tbmm",
    "ibk",
    # Sports law (T071): TFF boards live, CAS and FIBA BAT live per requested decision, the rest link only.
    "tff",
    "cas",
    "fiba_bat",
    "spor_baglanti",
]

_loaded: Dict[str, Source] = {}
_failed: Dict[str, str] = {}


def load_all() -> Dict[str, Source]:
    if _loaded or _failed:
        return _loaded
    for name in MODULES:
        try:
            mod = importlib.import_module("sources." + name)
            # A module is one upstream (``SOURCE``) or several boards of one body sharing a client (``SOURCES``).
            liste: List[Source] = list(getattr(mod, "SOURCES", None) or [getattr(mod, "SOURCE")])
            for src in liste:
                _loaded[src.key] = src
        except Exception as exc:  # noqa: BLE001 - one bad adapter must not sink the rest
            _failed[name] = "%s: %s" % (type(exc).__name__, exc)
    return _loaded


def failed() -> Dict[str, str]:
    return dict(_failed)


def get(key: str) -> Optional[Source]:
    return load_all().get(key)


def kurum_sources() -> List[Source]:
    return [s for s in load_all().values() if s.kind in ("kurum", "kurallar")]
