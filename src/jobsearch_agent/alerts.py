"""Turn job-alert messages (saved .eml files, or fetched by mailbox.py) into a review queue.

Message content is untrusted data. It is parsed, cleaned of control characters and stored; nothing in it is
followed or executed while importing. Recipient addresses and message bodies are not kept; links are followed
only when you run `jsa review resolve`. No job link is ever dropped: links
that can't be tied to an employer posting stay in the queue as unresolved, and a message with no usable link
gets its own entry.
"""
from __future__ import annotations

import base64
import datetime as dt
import email
import hashlib
import json
import os
import re
import time
from email import policy
from email.utils import getaddresses, parseaddr
from html.parser import HTMLParser
from pathlib import Path
from collections import Counter
from urllib.parse import parse_qs, quote, quote_plus, urlsplit

from . import linksafety, resolve
from .tracker import norm_url

MAX_BYTES = 5_000_000
# Footer links. Narrow on purpose: "Privacy Analyst" and "Help Center Technician" are jobs.
_UTILITY_URL = re.compile(r"unsubscribe|psettings|/(?:privacy(?:-policy)?|preferences)(?:[/?#]|$)", re.I)
_UTILITY_TEXT = re.compile(
    r"unsubscribe\b.*|(?:manage|edit|update)(?: your)?(?: job| email)? (?:alerts?|notifications|settings|preferences)|"
    r"(?:email |notification )?(?:preferences|settings)|privacy(?: policy)?|help(?: cent(?:er|re))?|"
    r"terms(?: of (?:use|service))?|view (?:this email )?in (?:your )?browser", re.I)
_TEXT_URL = re.compile(r"https?://[^\s<>\"')\]]+")


def clean(text: str | None, limit: int = 200) -> str:
    text = "".join(c if c.isprintable() else " " for c in str(text or ""))
    return " ".join(text.split())[:limit]


class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[list[str]] = []
        self._open = False

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = (dict(attrs).get("href") or "").strip()
            self._open = bool(href) and not href.lower().startswith(("mailto:", "tel:", "#"))
            if self._open:
                self.links.append([href, ""])

    def handle_endtag(self, tag):
        if tag == "a":
            self._open = False

    def handle_data(self, data):
        if self._open:
            self.links[-1][1] += data + " "


def _links(msg) -> list[tuple[str, str]]:
    body = msg.get_body(preferencelist=("html", "plain"))
    if body is None:
        return []
    content = body.get_content()
    if body.get_content_subtype() == "html":
        parser = _Anchors()
        parser.feed(content)
        found = [(url, clean(text)) for url, text in parser.links]
    else:
        found = [(url.rstrip(".,;:"), "") for url in _TEXT_URL.findall(content)]
    unique: dict[str, str] = {}
    for url, text in found:
        if not unique.get(url):
            unique[url] = text
    return list(unique.items())


def message_key(message_id: str) -> str:
    """Message ids are stored only as a digest."""
    return hashlib.sha256(message_id.encode()).hexdigest()[:16]


def _entry(message_id: str, url: str, **fields) -> dict:
    message = message_key(message_id)
    return {"key": hashlib.sha256(f"{message}|{url}".encode()).hexdigest()[:16], "message": message,
            "url": url, **fields}


def _scrubber(addresses: set[str]):
    """Remove the recipient's address, plain or encoded, from anything about to be stored."""
    forms = set()
    for address in addresses:
        for a in (address, address.lower()):
            raw = base64.b64encode(a.encode()).decode().rstrip("=")
            forms |= {a, quote(a, safe=""), quote_plus(a), raw, raw.replace("+", "-").replace("/", "_")}
    if not forms:
        return lambda value: value
    pattern = re.compile("|".join(sorted(map(re.escape, forms), key=len, reverse=True)), re.I)
    return lambda value: pattern.sub("redacted", value)


def too_large(message_id: str, subject: str, sender: str, size: int,
              own_address: str = "") -> tuple[list[dict], int, int]:
    subject = _scrubber({own_address} if own_address else set())(subject)
    return [_entry(message_id, "", title="", subject=subject, sender_domain=sender, board=_board(sender),
                   resolution="unresolved", link_status="none",
                   reason=f"message too large to read ({size:,} bytes); no job links extracted")], 0, 0


def _board(sender: str) -> str | None:
    return next((name for domain, name in linksafety.BOARDS.items()
                 if sender == domain or sender.endswith("." + domain)), None)


def parse_bytes(raw: bytes, name: str, own_address: str = "") -> tuple[list[dict], int, int]:
    """(queue entries, links seen, utility links ignored) for one raw message."""
    fallback_id = "sha:" + hashlib.sha256(raw).hexdigest()[:24]
    addresses = {own_address} if own_address else set()
    try:
        msg = email.message_from_bytes(raw, policy=policy.default)
        message_id = clean(msg.get("Message-ID")) or fallback_id
        sender = parseaddr(str(msg.get("From", "")))[1].rpartition("@")[2].lower()
        recipients = [str(v) for h in ("To", "Cc", "Bcc", "Delivered-To", "X-Original-To") for v in msg.get_all(h, [])]
        addresses |= {a for _, a in getaddresses(recipients) if "@" in a}
        subject, sent = clean(msg.get("Subject")), clean(msg.get("Date"), 60)
        links = _links(msg)
    except Exception as e:  # a malformed message is queued, never fatal
        message_id, sender, subject, sent, links = fallback_id, "", name, "", []
        problem = f"unreadable message ({type(e).__name__}); no job links extracted"
    else:
        problem = "no job links found in this message"
    scrub = _scrubber(addresses)
    common = {"subject": scrub(subject), "sent": sent, "sender_domain": clean(sender), "board": _board(sender)}
    entries, ignored = [], 0
    for url, text in links:
        if _UTILITY_URL.search(url) or _UTILITY_TEXT.fullmatch(text.strip(" .")):
            ignored += 1
            continue
        url, text = scrub(url), scrub(text)
        link = linksafety.check(url)
        if link.status != "ok":
            resolution, reason = "unresolved", f"{link.status}: {link.reason}"
        elif link.kind == "ats":
            resolution, reason = "employer_posting", f"direct {link.ats} link"
        elif link.kind == "board":
            resolution, reason = "unresolved", f"{link.board} link, not fetched; open it yourself"
        else:
            resolution, reason = "unresolved", "not resolved yet: run `jsa review resolve`"
        entries.append(_entry(message_id, url[:2000], title=text, link_status=link.status, kind=link.kind,
                              ats=link.ats, board_id=link.board_id, resolution=resolution, reason=reason, **common))
    if not entries:
        entries.append(_entry(message_id, "", title="", resolution="unresolved", link_status="none",
                              reason=problem, **common))
    return entries, len(links), ignored


def parse(path: Path) -> tuple[list[dict], int, int]:
    """parse_bytes for a saved .eml file."""
    size = path.stat().st_size
    if size > MAX_BYTES:
        return too_large(f"file:{path.name}:{size}", path.name, "", size)
    return parse_bytes(path.read_bytes(), path.name)


def load_queue(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def enqueue(parsed: list[tuple[list[dict], int, int]], queue_path: Path,
            failures: list[str] | None = None) -> tuple[dict, list[dict]]:
    """Append what isn't already queued. Returns (run report, new entries)."""
    known = {e["key"] for e in load_queue(queue_path)}
    new, links, ignored, repeats = [], 0, 0, 0
    for entries, seen, skipped in parsed:
        links, ignored = links + seen, ignored + skipped
        for entry in entries:
            if entry["key"] in known:
                repeats += 1
                continue
            known.add(entry["key"])
            new.append({**entry, "imported": dt.date.today().isoformat()})
    if new:
        queue_path.parent.mkdir(parents=True, exist_ok=True)
        with open(queue_path, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in new)
    unresolved = sum(e["resolution"] == "unresolved" for e in new)
    flags = {s: sum(e["link_status"] == s for e in new) for s in ("blocked", "suspicious")}
    report = {
        "stages": {"messages": len(parsed), "links": links, "ignored_utility_links": ignored, "queued": len(new),
                   "already_queued": repeats, "employer_postings": len(new) - unresolved, "unresolved": unresolved},
        "exclusion_reasons": {"account or unsubscribe link": ignored} if ignored else {},
        "link_flags": {k: v for k, v in flags.items() if v},
        "validation_failures": failures or [],
        "open_questions": [f"{unresolved} queued item(s) need you: run `jsa review list`"] if unresolved else [],
        "llm_calls": 0,
    }
    return report, new


def posting_key(url: str) -> str:
    """Identify the same job across alerts, whose links differ only in tracking details."""
    link = linksafety.check(url)
    parts = urlsplit(url) if link.status != "blocked" else None
    if parts and link.board == "linkedin":
        m = re.search(r"/jobs/view/(?:[^/?]*-)?(\d+)", parts.path)
        if m:
            return f"linkedin:{m.group(1)}"
    if parts and link.board == "indeed":
        ids = parse_qs(parts.query).get("jk") or parse_qs(parts.query).get("vjk")
        if ids:
            return f"indeed:{ids[0]}"
    if parts and link.board == "dice":
        m = re.search(r"/job-detail/([A-Za-z0-9-]+)", parts.path)
        if m:
            return f"dice:{m.group(1)}"
    return norm_url(resolve.strip_tracking(url)) if parts else url


def summary(entries: list[dict], history: list[dict], tracked_urls: list[str]) -> dict:
    """What alert ingestion has produced so far: resolved, unresolved, duplicates and errors."""
    linked = [e for e in entries if e.get("url")]
    keys = [posting_key(e.get("resolved_url") or e["url"]) for e in linked]
    found = {posting_key(e.get("resolved_url") or e["url"]) for e in linked if e["resolution"] == "employer_posting"}
    tracked = {posting_key(u) for u in tracked_urls if u}
    unresolved = [e for e in entries if e["resolution"] == "unresolved"]
    fetches = [h for h in history if h.get("event") == "email_fetch"]
    return {
        "mailbox_imports": len(fetches), "last_mailbox_import": fetches[-1].get("at") if fetches else None,
        "file_imports": sum(h.get("event") == "alerts_import" for h in history),
        "messages": len({e.get("message") for e in entries}), "job_links": len(linked),
        "resolved_employer_postings": len(found), "unresolved": len(unresolved),
        "unresolved_by_reason": dict(Counter(_category(e["reason"]) for e in unresolved).most_common()),
        "duplicates": {"repeated_across_alerts": len(keys) - len(set(keys)), "already_tracked": len(found & tracked)},
        "errors": {
            "mailbox_failures": sum(h.get("event") == "email_fetch_failed" for h in history),
            "unreadable_files": sum(h.get("validation_failures") or 0 for h in history
                                    if h.get("event") in ("alerts_import", "email_fetch")
                                    and isinstance(h.get("validation_failures"), int)),
            "links_that_failed": sum(e["reason"].startswith(("request failed", "HTTP ", "message too large",
                                                             "unreadable message")) for e in unresolved),
        },
    }


def import_files(source: Path, queue_path: Path) -> tuple[dict, list[dict]]:
    """Add every message under `source` to the queue."""
    files = [source] if source.is_file() else sorted(source.glob("*.eml")) if source.is_dir() else []
    if not files:
        raise FileNotFoundError(f"No .eml file found at {source}")
    parsed, failures = [], []
    for path in files:
        try:
            parsed.append(parse(path))
        except OSError as e:
            failures.append(f"{path.name}: {type(e).__name__}")
    return enqueue(parsed, queue_path, failures)


def _category(reason: str) -> str:
    """A resolution reason safe for the run log: no host names."""
    if reason.startswith("reached "):
        return "reached a page that is no recognised job board"
    return reason.split(" (")[0].split(",")[0]


def resolve_queue(queue_path: Path, limit: int = 20, pause: float = 0.5) -> tuple[dict, list[dict]]:
    """Follow up to `limit` queued links that haven't been tried. Entries are updated, never removed."""
    entries = load_queue(queue_path)
    waiting = [e for e in entries if e["resolution"] == "unresolved" and e.get("kind") == "other"
               and e.get("link_status") == "ok" and not e.get("attempted")]
    done, reasons = [], {}
    for n, entry in enumerate(waiting[:limit]):
        if n:
            time.sleep(pause)
        result = resolve.resolve(entry["url"], resolver=resolve.system_resolver)
        entry.update(attempted=dt.date.today().isoformat(), resolution=result.status, reason=result.reason)
        if result.url:
            entry["resolved_url"] = result.url
        if result.status == "employer_posting":
            entry.update(ats=result.ats, board_id=result.board_id)
        else:
            kind = _category(result.reason)
            reasons[kind] = reasons.get(kind, 0) + 1
        done.append(entry)
    if done:
        tmp = queue_path.with_suffix(".jsonl.tmp")
        tmp.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8")
        os.replace(tmp, queue_path)
    found = sum(e["resolution"] == "employer_posting" for e in done)
    left = len(waiting) - len(done)
    report = {
        "stages": {"queued": len(entries), "eligible": len(waiting), "attempted": len(done),
                   "employer_postings": found, "still_unresolved": len(done) - found},
        "exclusion_reasons": reasons, "validation_failures": [],
        "open_questions": [f"{left} link(s) not tried yet: run it again"] if left else [], "llm_calls": 0,
    }
    return report, done
