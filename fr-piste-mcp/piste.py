"""PISTE gateway client: OAuth token, one shared request gate, a small cache. Stdlib only.

PISTE (piste.gouv.fr) is the French state's API gateway. Two of its APIs serve
French law live:

    Légifrance (DILA)          https://api.piste.gouv.fr/dila/legifrance/lf-engine-app
    Judilibre (Cour de cass.)  https://api.piste.gouv.fr/cassation/judilibre/v1.0

Both need one PISTE application owned by the Arthur organisation. The
credentials live ONLY in the server environment (Fly secrets):

    PISTE_CLIENT_ID       OAuth client id of the PISTE application
    PISTE_CLIENT_SECRET   OAuth client secret of the same application
    PISTE_KEY_ID          optional: the application's API key. Judilibre's own
                          OpenAPI (1.2.5) declares a `KeyId` header; its CGU says
                          OAuth. With a key set, both are sent.
    PISTE_ENV             optional: "sandbox" for the test environment (default
                          production)

The PISTE terms bind the keys to one application and forbid sharing them outside
the organisation (CGU §3.1.1, §3.1.2), so nothing here ever returns, logs or
echoes them: errors are scrubbed (``_scrub``) before they leave this module.
Quotas are per application (§3.1.3) and are not published, so every user of
the server shares them, and the cache keeps repeated questions off the API.

Every request (token and API) passes the server's source limit, the same one the
Turkish sources pass (``arthur-tr-hukuk-mcp/sinir.py``, T063; T092 moved PISTE onto
it): at least 2 s between requests after the previous one ended (multiplied by the
number of machines), one request at a time, a daily ceiling, the Retry-After of a 429
or 503 honoured (no request until it has passed), a pause after 3 errors in a row.
Both PISTE hosts count as one source (``piste.gouv.fr``). ``FR_PISTE_RPS`` may only
narrow it: 0.2 means at least 5 s; a value above the limit is ignored. If the limit
module cannot be loaded no request is sent at all.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from typing import Any, Callable, Dict, Optional, Tuple

__version__ = "0.2.0"

_UA = "arthurlegal-mcp/fr-piste-%s (+https://github.com/beerbottle90/arthurlegal-mcp)" % __version__

HOSTS = {
    "prod": ("https://oauth.piste.gouv.fr/api/oauth/token", "https://api.piste.gouv.fr"),
    "sandbox": ("https://sandbox-oauth.piste.gouv.fr/api/oauth/token", "https://sandbox-api.piste.gouv.fr"),
}
LEGIFRANCE = "/dila/legifrance/lf-engine-app"
JUDILIBRE = "/cassation/judilibre/v1.0"

SECRET_NAMES = ("PISTE_CLIENT_ID", "PISTE_CLIENT_SECRET", "PISTE_KEY_ID")

# Transport: (method, url, headers, body) -> (status, headers, body). Tests replace it.
Transport = Callable[[str, str, Dict[str, str], Optional[bytes]], Tuple[int, Dict[str, str], bytes]]


LIMIT_HOST = "piste.gouv.fr"      # oauth. and api. share one application quota: one source


def _limit_module() -> Any:
    """The server's source limit. In the aggregator the Turkish backend has loaded it already (it loads first);
    standalone it is loaded from the repository under the same name, so there is still one limit per process."""
    mod = sys.modules.get("sinir")
    if mod is not None and hasattr(mod, "al") and hasattr(mod, "SinirDoldu"):
        return mod
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arthur-tr-hukuk-mcp", "sinir.py")
    spec = importlib.util.spec_from_file_location("sinir", path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sinir"] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop("sinir", None)
        raise
    return mod


class NotConfigured(Exception):
    """The PISTE credentials are not set on this server."""


class PisteError(Exception):
    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect comes back as an HTTPError 3xx and is not followed: urllib would otherwise
    resend the Authorization header (the OAuth token) to whatever address the redirect names."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect())


def _urllib_transport(method: str, url: str, headers: Dict[str, str],
                      body: Optional[bytes]) -> Tuple[int, Dict[str, str], bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with _OPENER.open(req, timeout=45) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        try:
            data = exc.read()
        except Exception:  # noqa: BLE001 - diagnostics only
            data = b""
        return exc.code, dict(exc.headers or {}), data
    except urllib.error.URLError as exc:
        raise PisteError("PISTE unreachable: %s" % exc.reason) from exc


class Piste:
    """One per process. Thread safe: the gateway serves many users at once."""

    def __init__(self, env: Optional[Dict[str, str]] = None, transport: Optional[Transport] = None,
                 min_interval: Optional[float] = None, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, gate: Any = None) -> None:
        env = os.environ if env is None else env
        self._id = (env.get("PISTE_CLIENT_ID") or "").strip()
        self._secret = (env.get("PISTE_CLIENT_SECRET") or "").strip()
        self._key = (env.get("PISTE_KEY_ID") or "").strip()
        self.env = "sandbox" if (env.get("PISTE_ENV") or "").strip().lower() == "sandbox" else "prod"
        self.token_url, self.api = HOSTS[self.env]
        # FR_PISTE_RPS narrows the source limit, never widens it (see the module docstring).
        try:
            rps = float(env.get("FR_PISTE_RPS") or 0)
        except ValueError:
            rps = 0.0
        self.min_interval = ((1.0 / rps) if rps > 0 else 0.0) if min_interval is None else min_interval
        self._gate_obj = gate
        self._limit: Any = None
        self._transport = transport or _urllib_transport
        self._clock, self._sleep = clock, sleep
        self._lock = threading.Lock()
        self._token = ""
        self._token_until = 0.0
        self._last = 0.0
        self._cache: "OrderedDict[str, Tuple[float, Any]]" = OrderedDict()
        self.calls = 0
        self.cache_hits = 0
        self.last_error = ""

    # -- configuration ---------------------------------------------------- #
    @property
    def configured(self) -> bool:
        return bool(self._id and self._secret)

    def _scrub(self, text: str) -> str:
        for s in (self._id, self._secret, self._key, self._token):
            if s:
                text = text.replace(s, "***")
        return text[:400]

    # -- gate, token ------------------------------------------------------ #
    def _gate(self) -> Any:
        if self._gate_obj is None:
            try:
                self._limit = _limit_module()
            except Exception as exc:  # noqa: BLE001 (fail closed: no limit, no request)
                raise PisteError("the source limit layer could not be loaded (%s); no request was sent"
                                 % type(exc).__name__) from None
            self._gate_obj = self._limit.al(LIMIT_HOST)
        return self._gate_obj

    def _wait_turn(self) -> None:
        """FR_PISTE_RPS only: extra spacing on top of the source limit when it asks for more."""
        if self.min_interval <= 0:
            return
        with self._lock:
            now = self._clock()
            gap = self._last + self.min_interval - now
            if gap > 0:
                self._sleep(gap)
                now = self._clock()
            self._last = now

    def _send(self, method: str, url: str, headers: Dict[str, str],
              body: Optional[bytes]) -> Tuple[int, Dict[str, str], bytes]:
        """One request through the source limit; its status and Retry-After are reported back to it."""
        gate = self._gate()
        try:
            gate.gir()
        except Exception as exc:  # noqa: BLE001 (SinirDoldu: daily ceiling, pause, Retry-After, queue)
            if type(exc).__name__ != "SinirDoldu":
                raise
            self.last_error = "local source limit"
            raise PisteError("PISTE: local source limit (%s); try again in %.0f s"
                             % (getattr(exc, "neden", "limit"), getattr(exc, "bekle_s", 0)), 429) from None
        status, retry_after = 0, None
        try:
            self._wait_turn()
            status, rh, data = self._transport(method, url, headers, body)
            retry_after = next((v for k, v in rh.items() if k.lower() == "retry-after"), None)
            return status, rh, data
        finally:
            gate.cik(status, retry_after)

    def _get_token(self, force: bool = False) -> str:
        if not self.configured:
            raise NotConfigured("PISTE credentials are not set on this server")
        if not force and self._token and self._clock() < self._token_until:
            return self._token
        body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self._id,
                                       "client_secret": self._secret, "scope": "openid"}).encode()
        status, _, data = self._send("POST", self.token_url, {
            "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json",
            "User-Agent": _UA}, body)
        self.calls += 1
        if status != 200:
            self.last_error = "token HTTP %s" % status
            raise PisteError("PISTE refused the token request (HTTP %s)" % status, status)
        try:
            tok = json.loads(data.decode("utf-8"))
            self._token = tok["access_token"]
            self._token_until = self._clock() + max(60, int(tok.get("expires_in") or 3600) - 60)
        except (ValueError, KeyError) as exc:
            raise PisteError("PISTE token answer was not readable") from exc
        return self._token

    # -- calls ------------------------------------------------------------ #
    def call(self, method: str, path: str, *, params: Optional[Dict[str, Any]] = None,
             payload: Optional[Dict[str, Any]] = None, ttl: float = 0.0) -> Any:
        """GET or POST a JSON API path under the gateway; returns the parsed JSON."""
        query = urllib.parse.urlencode(
            [(k, v) for k, vs in (params or {}).items() if vs not in (None, "", [])
             for v in (vs if isinstance(vs, (list, tuple)) else [vs])])
        url = self.api + path + (("?" + query) if query else "")
        key = "%s %s %s" % (method, url, json.dumps(payload, sort_keys=True, ensure_ascii=False) if payload else "")
        if ttl:
            with self._lock:
                hit = self._cache.get(key)
                if hit and hit[0] > self._clock():
                    self._cache.move_to_end(key)
                    self.cache_hits += 1
                    return hit[1]
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        retried_auth = False
        while True:
            token = self._get_token(force=retried_auth)
            headers = {"Authorization": "Bearer " + token, "Accept": "application/json", "User-Agent": _UA}
            if self._key:
                headers["KeyId"] = self._key
            if body is not None:
                headers["Content-Type"] = "application/json"
            status, rh, data = self._send(method, url, headers, body)
            self.calls += 1
            if status == 401 and not retried_auth:
                retried_auth = True       # the token expired early: one new token, one new request
                continue
            break                         # a 429 is not retried here: the source limit waits its Retry-After
        if status != 200:
            detail = self._scrub(data.decode("utf-8", "replace"))
            self.last_error = "HTTP %s on %s" % (status, path)
            if status == 404:
                raise PisteError("not found (404)", status)
            if status == 429:
                ra = next((v for k, v in rh.items() if k.lower() == "retry-after"), "")
                raise PisteError("PISTE quota reached for the Arthur application (429); try again %s"
                                 % (("in %s s" % ra) if ra else "later"), status)
            if status in (401, 403):
                raise PisteError("PISTE refused the Arthur application (HTTP %s): access or subscription "
                                 "to this API is not active" % status, status)
            raise PisteError("PISTE HTTP %s: %s" % (status, detail), status)
        try:
            out = json.loads(data.decode("utf-8"))
        except ValueError as exc:
            raise PisteError("PISTE answer was not JSON") from exc
        if ttl:
            with self._lock:
                self._cache[key] = (self._clock() + ttl, out)
                while len(self._cache) > 512:
                    self._cache.popitem(last=False)
        return out

    def status(self) -> Dict[str, Any]:
        return {"configured": self.configured, "environment": self.env,
                "secrets_expected": list(SECRET_NAMES[:2]) + ["PISTE_KEY_ID (optional)"],
                "key_id_set": bool(self._key), "requests_sent": self.calls,
                "cache_hits": self.cache_hits, "cached_answers": len(self._cache),
                "extra_min_interval_seconds": round(self.min_interval, 3),
                "source_limit": self._limit_status(),
                "last_error": self.last_error or None}

    def _limit_status(self) -> Dict[str, Any]:
        gate = self._gate_obj
        if gate is None:
            return {"host": LIMIT_HOST, "loaded": False}
        try:
            return dict(gate.durum(), loaded=True)
        except Exception:  # noqa: BLE001
            return {"host": LIMIT_HOST, "loaded": True}
