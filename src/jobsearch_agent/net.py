"""Job-board requests (docs/safety.md): GETs to public job-board APIs, and read-only POSTs to an employer's
public Workday listing endpoint. Alert links are resolved separately, in resolve.py.

Rate limits are respected, never worked around:
- every URL, including each redirect hop, is checked before it is requested
- Workday (which limits all tenants together) gets one request at a time, well spaced, within a per-run budget
- Retry-After is honoured; a wait too long to sit out, or a second 429, suspends that service, across runs
- successful Workday listings are cached, so a repeat search costs no request
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from contextlib import nullcontext
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from . import paths

API_HOSTS = frozenset({"boards-api.greenhouse.io", "api.lever.co", "api.ashbyhq.com", "api.smartrecruiters.com"})
UA = "job-search-agent/0.1"
TIMEOUT = 25.0
ATTEMPTS = 3                  # transient server and network errors
RATE_LIMIT_ATTEMPTS = 2       # a 429 gets one more try, then the service is suspended
RATE_LIMIT_DELAY = 30.0       # when a 429 doesn't say how long to wait
MAX_WAIT = 60.0               # a longer Retry-After is honoured by suspending instead of sleeping
MAX_REDIRECTS = 5
RETRY_CODES = frozenset({429, 500, 502, 503, 504})
SLOW_HOSTS = {"api.smartrecruiters.com": 2}   # posting detail reads: twice the usual gap between requests
WORKDAY = "workday"
WORKDAY_INTERVAL = 5.0
WORKDAY_REQUEST_BUDGET = 30   # per run; boards left over go first next time
SUSPEND_BASE = 3600.0         # doubles with each repeat
SUSPEND_MAX = 86400.0
CACHE_TTL = 12 * 3600.0
_WORKDAY_HOST = re.compile(r"([a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com")
_WORKDAY_PATH = re.compile(r"/wday/cxs/([A-Za-z0-9_-]+)/[A-Za-z0-9_-]+/jobs")


class BlockedURL(Exception):
    """The URL isn't one the engine is allowed to request."""


class StatusError(Exception):
    def __init__(self, code: int, url: str):
        super().__init__(f"HTTP {code}")
        self.code, self.url = code, url


class Held(Exception):
    """No request was made, on purpose."""


class Suspended(Held):
    """The service rate limited us and is being left alone for a while."""


class Deferred(Held):
    """This run has made enough requests to the service."""


def check_allowed(url: str) -> str:
    """Return the host if the engine may GET this URL, else raise BlockedURL."""
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise BlockedURL(f"unreadable URL: {url[:80]}") from None
    if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443) or host not in API_HOSTS:
        raise BlockedURL(f"not a public job-board API address: {parts.scheme}://{host}")
    return host


def check_listing_post(url: str, body: dict) -> str:
    """Return the host if this is a Workday listing search carrying only paging and search text."""
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise BlockedURL(f"unreadable URL: {url[:80]}") from None
    hosted, path = _WORKDAY_HOST.fullmatch(host), _WORKDAY_PATH.fullmatch(parts.path)
    if (parts.scheme != "https" or parts.username or parts.password or port not in (None, 443) or parts.query
            or not hosted or not path or path.group(1).lower() != hosted.group(1)):
        raise BlockedURL(f"not a Workday listing endpoint: {parts.scheme}://{host}{parts.path[:60]}")
    text = body.get("searchText")
    if (set(body) != {"appliedFacets", "limit", "offset", "searchText"} or body["appliedFacets"] != {}
            or type(body["limit"]) is not int or type(body["offset"]) is not int
            or not isinstance(text, str) or len(text) > 100 or "@" in text):
        raise BlockedURL("a listing request may only carry paging and search text")
    return host


def retry_after(response: httpx.Response, now: float) -> float | None:
    """Seconds the server asked us to wait (either header form), or None."""
    value = response.headers.get("Retry-After", "").strip()
    if value.isdigit():
        return float(value)
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - now)
    except (TypeError, ValueError):
        return None


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class Client:
    def __init__(self, transport: httpx.BaseTransport | None = None, min_interval: float = 0.5,
                 sleep=time.sleep, clock=time.monotonic, now=time.time, state_dir: Path | None = None):
        self._http = httpx.Client(transport=transport, timeout=TIMEOUT, follow_redirects=False,
                                  headers={"User-Agent": UA, "Accept": "application/json"})
        self._min_interval, self._sleep, self._clock, self._now = min_interval, sleep, clock, now
        self._dir = Path(state_dir) if state_dir else None
        self._guard = threading.Lock()
        self._hosts: dict[str, list] = {}  # key -> [lock, earliest next request]
        self._workday = threading.Lock()   # held for a whole Workday exchange: one in flight
        self._workday_used = 0
        self._limits: dict[str, dict] = {}
        self._cache: dict[str, dict] = {}

    # -- suspensions, kept across runs --
    def _load_limits(self) -> dict:
        if self._dir:
            self._limits = _read(self._dir / "net-state.json") or {}
        return self._limits

    def _save_limits(self) -> None:
        if self._dir:
            _write(self._dir / "net-state.json", self._limits)

    def _check_suspended(self, key: str) -> None:
        with self._guard:
            until = self._load_limits().get(key, {}).get("until", 0)
        if until > self._now():
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(until))
            raise Suspended(f"{key} is suspended until {when} after rate limiting; not requested")

    def _suspend(self, key: str, asked: float | None) -> None:
        with self._guard:
            strikes = self._load_limits().get(key, {}).get("strikes", 0) + 1
            wait = max(asked or 0.0, min(SUSPEND_BASE * 2 ** (strikes - 1), SUSPEND_MAX))
            self._limits[key] = {"until": self._now() + wait, "strikes": strikes}
            self._save_limits()

    def _clear(self, key: str) -> None:
        with self._guard:
            if self._load_limits().pop(key, None) is not None:
                self._save_limits()

    # -- cache of successful listings --
    def _cached(self, name: str):
        entry = _read(self._dir / "workday-cache" / f"{name}.json") if self._dir else self._cache.get(name)
        if entry and self._now() - entry["saved_at"] < CACHE_TTL:
            return entry["data"]
        return None

    def _store(self, name: str, data) -> None:
        entry = {"saved_at": self._now(), "data": data}
        if self._dir:
            _write(self._dir / "workday-cache" / f"{name}.json", entry)
        else:
            self._cache[name] = entry

    # -- requests --
    def _slot(self, key: str) -> list:
        with self._guard:
            return self._hosts.setdefault(key, [threading.Lock(), 0.0])

    def _wait_turn(self, key: str, interval: float) -> None:
        slot = self._slot(key)
        with slot[0]:
            wait = slot[1] - self._clock()
            if wait > 0:
                self._sleep(wait)
            slot[1] = self._clock() + interval

    def _send(self, host: str, url: str, body: dict | None = None) -> httpx.Response:
        workday = bool(_WORKDAY_HOST.fullmatch(host))
        key = WORKDAY if workday else host
        interval = WORKDAY_INTERVAL if workday else self._min_interval * SLOW_HOSTS.get(host, 1)
        with self._workday if workday else nullcontext():
            self._check_suspended(key)
            attempt = 0
            while True:
                attempt += 1
                if workday:
                    if self._workday_used >= WORKDAY_REQUEST_BUDGET:
                        raise Deferred("this run's Workday request budget is used; the rest waits for the next run")
                    self._workday_used += 1
                self._wait_turn(key, interval)
                delay = float(2 ** (attempt - 1))
                self._http.cookies.clear()
                try:
                    response = self._http.get(url) if body is None else self._http.post(url, json=body)
                except httpx.TransportError:
                    if attempt >= ATTEMPTS:
                        raise
                else:
                    self._http.cookies.clear()
                    code = response.status_code
                    if code not in RETRY_CODES:
                        if code < 400:
                            self._clear(key)
                        return response
                    asked = retry_after(response, self._now())
                    too_long = asked is not None and asked > MAX_WAIT
                    if too_long or (code == 429 and attempt >= RATE_LIMIT_ATTEMPTS):
                        self._suspend(key, asked)
                        return response
                    if attempt >= ATTEMPTS:
                        return response
                    if code == 429:
                        delay = RATE_LIMIT_DELAY
                    if asked is not None:
                        delay = asked
                finally:
                    if workday:  # space Workday requests from when the last one finished
                        self._slot(key)[1] = self._clock() + interval
                self._sleep(delay)

    def get_json(self, url: str):
        for _ in range(MAX_REDIRECTS + 1):
            response = self._send(check_allowed(url), url)
            if response.is_redirect:
                url = urljoin(url, response.headers.get("Location", ""))
                continue
            if response.status_code >= 400:
                raise StatusError(response.status_code, url)
            return response.json()
        raise BlockedURL("too many redirects")

    def get_json_cached(self, url: str):
        """get_json, remembering a successful answer for CACHE_TTL so a repeat run asks nothing."""
        name = "get-" + hashlib.sha256(url.encode()).hexdigest()[:32]
        cached = self._cached(name)
        if cached is not None:
            return cached
        data = self.get_json(url)
        self._store(name, data)
        return data

    def post_json(self, url: str, body: dict):
        host = check_listing_post(url, body)
        name = hashlib.sha256(f"{url}|{json.dumps(body, sort_keys=True)}".encode()).hexdigest()[:32]
        cached = self._cached(name)
        if cached is not None:
            return cached
        response = self._send(host, url, body)
        if response.is_redirect:
            raise BlockedURL("a listing request was redirected; not followed")
        if response.status_code >= 400:
            raise StatusError(response.status_code, url)
        data = response.json()
        self._store(name, data)
        return data


_default: Client | None = None
_default_guard = threading.Lock()


def default() -> Client:
    global _default
    with _default_guard:
        if _default is None:
            _default = Client(state_dir=paths.data_home() / "cache")
        return _default
