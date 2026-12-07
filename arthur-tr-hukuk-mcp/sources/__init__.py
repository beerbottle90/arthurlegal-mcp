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
                 tur_etiketi: str = "", uyari: Optional[Dict[str, Any]] = None,
                 extra_tools: Optional[List[Any]] = None,
                 homepage: str = "") -> None:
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
        # T070: a registry (EPDK licences, TİTCK lists) is neither a decision source nor an index; the label says
        # so in the tool list ("canlı sicil"). Empty: the label follows live and crawlable as before.
        self.tur_etiketi = tur_etiketi
        # T070: the source's own scope warning in three languages (``uyarilar``, ``uyari``, ``uyari_diller``),
        # attached by the server to every answer of a source whose search runs in the local index (BEDK).
        self.uyari = uyari or {}
        self.extra_tools = extra_tools or []
        self.homepage = homepage

    def describe(self) -> Dict[str, Any]:
        return {"key": self.key, "label": self.label, "kind": self.kind, "live": self.live,
                "crawlable": self.crawlable, "homepage": self.homepage, "tur": self.tur()}

    def tur(self) -> str:
        """How the source answers, in the words the tool list shows: live, local index or both."""
        if self.live and self.crawlable:
            return "canlı + yerel indeks"
        if self.tur_etiketi:  # T070: a live registry that is not indexed says what it is ("canlı sicil")
            return self.tur_etiketi
        return "canlı" if self.live else "yerel indeks"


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
    # T070, third wave: BEDK examples, EPDK licence registry, TİTCK lists and circulars, KGK Board decisions,
    # ÇSGB collective agreement opinions.
    "bedk",
    "epdk_sicil",
    "titck",
    "kgk",
    "csgb_tsg",
    "tbmm",
    "ibk",
]

_loaded: Dict[str, Source] = {}
_failed: Dict[str, str] = {}


def load_all() -> Dict[str, Source]:
    if _loaded or _failed:
        return _loaded
    for name in MODULES:
        try:
            mod = importlib.import_module("sources." + name)
            src: Source = getattr(mod, "SOURCE")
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
