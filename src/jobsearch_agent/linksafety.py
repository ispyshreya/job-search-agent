"""Judge a link from an untrusted source by its text alone. Nothing here resolves or requests anything.

status  ok | suspicious (looks like an imitation; don't fetch) | blocked (never fetch)
kind    board (LinkedIn etc., never fetched) | ats (an employer's public job board) | other
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

BOARDS = {"linkedin.com": "linkedin", "lnkd.in": "linkedin", "licdn.com": "linkedin", "indeed.com": "indeed",
          "indeedemail.com": "indeed", "indeedmail.com": "indeed", "ziprecruiter.com": "ziprecruiter",
          "dice.com": "dice"}
OFFICIAL = set(BOARDS) | {"greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com", "myworkdayjobs.com"}
# Names worth imitating. Short ones ("dice", "lever") only match a whole label part, to spare ordinary words.
BRANDS = ("linkedin", "indeed", "ziprecruiter", "dice", "greenhouse", "lever", "ashbyhq", "smartrecruiters",
          "myworkdayjobs")
LOCAL_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".arpa", ".intranet", ".corp")
_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")


@dataclass(frozen=True)
class Link:
    url: str
    status: str
    reason: str = ""
    kind: str = "other"
    host: str = ""
    board: str | None = None
    ats: str | None = None
    board_id: str | None = None


def _one_edit(a: str, b: str) -> bool:
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return a[i + 1:] == b[i + 1:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i:]


def _lookalike(host: str) -> str | None:
    registrable = ".".join(host.split(".")[-2:])
    if registrable in OFFICIAL:
        return None
    labels = host.split(".")
    parts = {p for label in labels for p in label.split("-")}
    for brand in BRANDS:
        long_name = len(brand) >= 8 and any(brand in label for label in labels)
        typo = len(brand) >= 6 and any(_one_edit(p, brand) for p in parts)
        if brand in parts or long_name or typo:
            return brand
    return None


def _board_id(host: str, path: str, query: str) -> tuple[str | None, str | None]:
    segs = [s for s in path.split("/") if s]
    first = segs[0] if segs else None
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io"):
        ats, ident = "greenhouse", (parse_qs(query).get("for", [None])[0] if first == "embed" else first)
    elif host == "jobs.lever.co":
        ats, ident = "lever", first
    elif host == "jobs.ashbyhq.com":
        ats, ident = "ashby", first
    elif host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com"):
        ats, ident = "smartrecruiters", first
    elif re.fullmatch(r"[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com", host):
        if segs and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", segs[0]):
            segs = segs[1:]
        site = segs[0] if segs and _SLUG.fullmatch(segs[0]) else None
        return "workday", f"{host.removesuffix('.myworkdayjobs.com')}/{site}" if site else None
    else:
        return None, None
    return ats, ident if ident and _SLUG.fullmatch(ident) else None


def check(url: str) -> Link:
    url = (url or "").strip()

    def blocked(reason: str, host: str = "") -> Link:
        return Link(url, "blocked", reason, host=host)

    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").rstrip(".").lower(), parts.port
    except ValueError:
        return blocked("unreadable URL")
    if parts.scheme.lower() != "https":
        return blocked("not HTTPS")
    if not host:
        return blocked("no host name")
    if parts.username is not None or parts.password is not None:
        return blocked("contains a user name or password", host)
    if port not in (None, 443):
        return blocked("unusual port", host)
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return blocked("raw IP address" if address.is_global else "private or local address", host)
    labels = host.split(".")
    if all(re.fullmatch(r"0x[0-9a-f]+|\d+", label) for label in labels):
        return blocked("numeric address in disguise", host)
    if len(labels) < 2 or host.endswith(LOCAL_SUFFIXES):
        return blocked("local network name", host)
    if not host.isascii() or any(label.startswith("xn--") for label in labels):
        return Link(url, "suspicious", "international characters can imitate another domain", host=host)
    imitated = _lookalike(host)
    if imitated:
        return Link(url, "suspicious", f"looks like '{imitated}' but is a different domain", host=host)
    registrable = ".".join(labels[-2:])
    if registrable in BOARDS:
        return Link(url, "ok", kind="board", host=host, board=BOARDS[registrable])
    ats, ident = _board_id(host, parts.path, parts.query)
    if ats:
        return Link(url, "ok", kind="ats", host=host, ats=ats, board_id=ident)
    return Link(url, "ok", host=host)


def redact(url: str) -> str:
    """Host and path only: query strings and fragments often carry personal tracking tokens."""
    try:
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.hostname or ''}{parts.path[:80]}"
    except ValueError:
        return "(unreadable URL)"
