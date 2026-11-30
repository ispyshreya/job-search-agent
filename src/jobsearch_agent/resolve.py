"""Follow a job-alert link to the employer's posting, as docs/safety.md "Following links" allows.

Each hop is checked before it is requested: HTTPS, not a job board, not an imitation, not an account action,
and a host name that resolves only to public addresses. The connection goes to the checked address (so a
second DNS answer can't redirect it), without cookies, credentials, proxies or a referrer. Page bodies
are never read.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit

import httpx

from . import linksafety, net
from .tracker import TRACKING_PARAMS

MAX_HOPS = 5
TIMEOUT = 10.0
_PERSONAL_KEY = re.compile(r"e?mail|recipient|user(?:id|_id)?|mc_[ce]id|_hsenc|_hsmi|mkt_tok", re.I)
# A GET on these can change something (confirm, unsubscribe, accept): leave them for the person.
_ACTION = re.compile(r"(?<![a-z])(?:confirm|verify|unsubscribe|opt-?out|delete|remove|accept|decline|log-?in|"
                     r"sign-?in|reset|activate)(?![a-z])", re.I)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


@dataclass(frozen=True)
class Result:
    status: str  # employer_posting | unresolved
    reason: str
    url: str | None = None
    ats: str | None = None
    board_id: str | None = None


def system_resolver(host: str) -> list[str]:
    try:
        found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return []
    return list(dict.fromkeys(info[4][0] for info in found))


def default_transport() -> httpx.BaseTransport | None:
    return None  # httpx's own; replaced in tests


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    if ip.version == 6:
        if ip.teredo:
            return False
        embedded = ip.ipv4_mapped or ip.sixtofour
        if ip in _NAT64:
            embedded = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if embedded:
            ip = embedded
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def strip_tracking(url: str) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not (TRACKING_PARAMS.match(k) or _PERSONAL_KEY.fullmatch(k) or "@" in unquote(v))]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def _get(url: str, address: str, transport) -> httpx.Response:
    """One request to the already-checked address, presenting the original host name for HTTP and TLS."""
    original = httpx.URL(url)
    with httpx.Client(transport=transport, trust_env=False, follow_redirects=False, timeout=TIMEOUT) as client:
        request = client.build_request("GET", original.copy_with(host=address),
                                       headers={"Host": original.host, "User-Agent": net.UA},
                                       extensions={"sni_hostname": original.host})
        response = client.send(request, stream=True)
        response.close()  # status and headers are all we need
    return response


def resolve(url: str, resolver=None, transport: httpx.BaseTransport | None = None) -> Result:
    resolver = resolver or system_resolver
    transport = transport or default_transport()
    for hop in range(MAX_HOPS + 1):
        link = linksafety.check(url)
        if link.status != "ok":
            return Result("unresolved", f"{link.status}: {link.reason}")
        if link.kind == "board":
            return Result("unresolved", f"leads to a job board ({link.board}); not requested")
        url = strip_tracking(url)
        if link.kind == "ats":
            return Result("employer_posting", f"employer's {link.ats} board", url, link.ats, link.board_id)
        if hop == MAX_HOPS:
            break
        parts = urlsplit(url)
        if _ACTION.search(f"{parts.path}?{parts.query}"):
            return Result("unresolved", "looks like it performs an account action; not requested")
        addresses = resolver(link.host)
        if not addresses:
            return Result("unresolved", "host name did not resolve")
        if not all(is_public(a) for a in addresses):
            return Result("unresolved", "resolves to a private or local address; not requested")
        try:
            response = _get(url, addresses[0], transport)
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            return Result("unresolved", f"request failed ({type(e).__name__})")
        if response.is_redirect:
            url = urljoin(url, response.headers.get("Location", ""))
            continue
        if response.is_success:
            return Result("unresolved", f"reached {link.host}, which is no recognised job board system", url)
        return Result("unresolved", f"HTTP {response.status_code}")
    return Result("unresolved", "too many redirects")
