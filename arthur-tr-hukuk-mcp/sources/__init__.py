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
                 tur_etiketi: str = "", uyari: Optional[Dict[str, Any]] = None,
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
        # T070: a registry (EPDK licences, TİTCK lists) is neither a decision source nor an index; the label says
        # so in the tool list ("canlı sicil"). Empty: the label follows live and crawlable as before.
        self.tur_etiketi = tur_etiketi
        # T070: the source's own scope warning in three languages (``uyarilar``, ``uyari``, ``uyari_diller``),
        # attached by the server to every answer of a source whose search runs in the local index (BEDK).
        self.uyari = uyari or {}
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
        if self.tur_etiketi:  # T070: a live registry that is not indexed says what it is ("canlı sicil")
            return self.tur_etiketi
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
    # T070, third wave: BEDK examples, TİTCK lists and circulars, KGK Board decisions, ÇSGB collective agreement
    # opinions. T099 (A137): epdk_sicil, kik, ibk and spor_baglanti are out of this list (no decision read in the
    # 09.12.2026 live probe); their modules stay. server.KALDIRILAN_KURUMLAR answers an old desk that still sends them.
    # A171 (11.12.2026): kgk is out of this list too (two subpages of its decisions page were not read in the 11.12
    # check); its module stays and server.KALDIRILAN_KURUMLAR answers an old desk. TİTCK stays for its three lists;
    # its circulars are closed in server.py (TITCK_KALDIRILAN_TUR).
    "bedk",
    "titck",
    "csgb_tsg",
    "tbmm",
    # Sports law (T071): TFF boards live, CAS and FIBA BAT live per requested decision.
    "tff",
    "cas",
    "fiba_bat",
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
