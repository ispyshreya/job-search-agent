"""Job-board requests (docs/safety.md): GETs to public job-board APIs, and read-only POSTs to an employer's
public Workday listing endpoint. Alert links are resolved separately, in resolve.py.

Retries transient failures with backoff, spaces requests per host, and checks every URL, including each
redirect hop, before it is requested.
"""
from __future__ import annotations

import re
import threading
import time
from urllib.parse import urljoin, urlsplit

import httpx

API_HOSTS = frozenset({"boards-api.greenhouse.io", "api.lever.co", "api.ashbyhq.com", "api.smartrecruiters.com"})
UA = "job-search-agent/0.1"
TIMEOUT = 25.0
ATTEMPTS = 3
MAX_REDIRECTS = 5
MAX_WAIT = 30.0
RETRY_CODES = frozenset({429, 500, 502, 503, 504})
WORKDAY_INTERVAL = 2.0  # one queue for all tenants: Workday limits them together
RATE_LIMIT_DELAY = 5.0
_WORKDAY_HOST = re.compile(r"([a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com")
_WORKDAY_PATH = re.compile(r"/wday/cxs/([A-Za-z0-9_-]+)/[A-Za-z0-9_-]+/jobs")


class BlockedURL(Exception):
    """The URL isn't one the engine is allowed to request."""


class StatusError(Exception):
    def __init__(self, code: int, url: str):
        super().__init__(f"HTTP {code}")
        self.code, self.url = code, url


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


class Client:
    def __init__(self, transport: httpx.BaseTransport | None = None, min_interval: float = 0.5,
                 sleep=time.sleep, clock=time.monotonic):
        self._http = httpx.Client(transport=transport, timeout=TIMEOUT, follow_redirects=False,
                                  headers={"User-Agent": UA, "Accept": "application/json"})
        self._min_interval, self._sleep, self._clock = min_interval, sleep, clock
        self._guard = threading.Lock()
        self._hosts: dict[str, list] = {}  # host -> [lock, earliest next request]
        self._workday_limited = False

    def _throttle(self, host: str) -> None:
        interval = self._min_interval
        if _WORKDAY_HOST.fullmatch(host):
            host, interval = "myworkdayjobs.com", max(interval, WORKDAY_INTERVAL) if interval else interval
        with self._guard:
            slot = self._hosts.setdefault(host, [threading.Lock(), 0.0])
        with slot[0]:
            wait = slot[1] - self._clock()
            if wait > 0:
                self._sleep(wait)
            slot[1] = self._clock() + interval

    def _send(self, host: str, url: str, body: dict | None = None) -> httpx.Response:
        self._http.cookies.clear()
        for attempt in range(1, ATTEMPTS + 1):
            self._throttle(host)
            delay = float(2 ** (attempt - 1))
            try:
                response = self._http.get(url) if body is None else self._http.post(url, json=body)
                self._http.cookies.clear()
            except httpx.TransportError:
                if attempt == ATTEMPTS:
                    raise
            else:
                if response.status_code not in RETRY_CODES or attempt == ATTEMPTS:
                    return response
                if response.status_code == 429:
                    delay = RATE_LIMIT_DELAY * attempt
                after = response.headers.get("Retry-After", "")
                if after.isdigit():
                    delay = min(float(after), MAX_WAIT)
            self._sleep(delay)
        raise AssertionError("unreachable")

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

    def post_json(self, url: str, body: dict):
        host = check_listing_post(url, body)
        if self._workday_limited:
            raise StatusError(429, url)  # still limited after retries: leave Workday alone for this run
        response = self._send(host, url, body)
        if response.status_code == 429:
            self._workday_limited = True
        if response.is_redirect:
            raise BlockedURL("a listing request was redirected; not followed")
        if response.status_code >= 400:
            raise StatusError(response.status_code, url)
        return response.json()


_default: Client | None = None
_default_guard = threading.Lock()


def default() -> Client:
    global _default
    with _default_guard:
        if _default is None:
            _default = Client()
        return _default
