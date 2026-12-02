"""PISTE gateway client: OAuth token, one shared request gate, a small cache. Stdlib only.

PISTE (piste.gouv.fr) is the French state's API gateway. Two of its APIs serve
French law live:

    Légifrance (DILA)          https://api.piste.gouv.fr/dila/legifrance/lf-engine-app
    Judilibre (Cour de cass.)  https://api.piste.gouv.fr/cassation/judilibre/v1.0

Both need one PISTE application owned by the ArthurLegal organisation. The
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
the server shares them: one gate spaces the requests on each machine, a 429
waits once as told, and the cache keeps repeated questions off the API.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from typing import Any, Callable, Dict, Optional, Tuple

__version__ = "0.1.0"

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


class NotConfigured(Exception):
    """The PISTE credentials are not set on this server."""


class PisteError(Exception):
    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


def _urllib_transport(method: str, url: str, headers: Dict[str, str],
                      body: Optional[bytes]) -> Tuple[int, Dict[str, str], bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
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
                 sleep: Callable[[float], None] = time.sleep) -> None:
        env = os.environ if env is None else env
        self._id = (env.get("PISTE_CLIENT_ID") or "").strip()
        self._secret = (env.get("PISTE_CLIENT_SECRET") or "").strip()
        self._key = (env.get("PISTE_KEY_ID") or "").strip()
        self.env = "sandbox" if (env.get("PISTE_ENV") or "").strip().lower() == "sandbox" else "prod"
        self.token_url, self.api = HOSTS[self.env]
        rps = float(env.get("FR_PISTE_RPS") or 2.0)
        self.min_interval = (1.0 / rps) if min_interval is None else min_interval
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
    def _wait_turn(self) -> None:
        with self._lock:
            now = self._clock()
            gap = self._last + self.min_interval - now
            if gap > 0:
                self._sleep(gap)
                now = self._clock()
            self._last = now

    def _get_token(self, force: bool = False) -> str:
        if not self.configured:
            raise NotConfigured("PISTE credentials are not set on this server")
        if not force and self._token and self._clock() < self._token_until:
            return self._token
        body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self._id,
                                       "client_secret": self._secret, "scope": "openid"}).encode()
        self._wait_turn()
        status, _, data = self._transport("POST", self.token_url, {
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
        retried_auth = retried_429 = False
        while True:
            token = self._get_token(force=retried_auth)
            headers = {"Authorization": "Bearer " + token, "Accept": "application/json", "User-Agent": _UA}
            if self._key:
                headers["KeyId"] = self._key
            if body is not None:
                headers["Content-Type"] = "application/json"
            self._wait_turn()
            status, rh, data = self._transport(method, url, headers, body)
            self.calls += 1
            if status == 401 and not retried_auth:
                retried_auth = True
                continue
            if status == 429 and not retried_429:
                retried_429 = True
                try:
                    wait = min(10.0, float(rh.get("Retry-After") or 2))
                except ValueError:
                    wait = 2.0
                self._sleep(wait)
                continue
            break
        if status != 200:
            detail = self._scrub(data.decode("utf-8", "replace"))
            self.last_error = "HTTP %s on %s" % (status, path)
            if status == 404:
                raise PisteError("not found (404)", status)
            if status == 429:
                raise PisteError("PISTE quota reached for the ArthurLegal application (429); try again later", status)
            if status in (401, 403):
                raise PisteError("PISTE refused the ArthurLegal application (HTTP %s): access or subscription "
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
                "min_interval_seconds": round(self.min_interval, 3),
                "last_error": self.last_error or None}
