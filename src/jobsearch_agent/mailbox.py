"""Read job-alert email, strictly read-only (docs/safety.md "Reading job-alert email").

The only IMAP commands used are LOGIN, EXAMINE, UID SEARCH, UID FETCH with BODY.PEEK, and LOGOUT. Headers are
checked first; a body is downloaded only for a job-alert sender. Nothing is marked, moved, deleted or sent.
"""
from __future__ import annotations

import datetime as dt
import email
import imaplib
import re
import ssl
from email import policy
from email.utils import parseaddr
from pathlib import Path

from . import alerts

HOSTS = ("imap.gmail.com",)
SENDERS = ("linkedin.com", "indeed.com", "indeedemail.com", "indeedmail.com", "ziprecruiter.com", "dice.com")
TIMEOUT = 30
_HEADERS = "(RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT MESSAGE-ID)])"
# Job boards also send sign-in and password mail from the same domains. Those bodies are never downloaded.
# Narrow on purpose: "New Security Analyst jobs" is a job alert.
_ACCOUNT = re.compile(
    r"reset your password|password (?:reset|change)|verification code|security (?:code|alert|notice)|"
    r"sign[- ]?in (?:attempt|link|code)|new sign[- ]?in|verify your (?:email|account|identity)|"
    r"one[- ]time (?:code|passcode|password)|your (?:pin|passcode|code) is", re.I)


class MailError(Exception):
    """A mailbox problem, described without addresses or server text."""


def connect_tls(host: str):
    return imaplib.IMAP4_SSL(host, 993, ssl_context=ssl.create_default_context(), timeout=TIMEOUT)


def quote_folder(folder: str) -> str:
    if not folder or not folder.isprintable():
        raise MailError("the mailbox folder name is invalid")
    escaped = folder.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _ok(result):
    status, data = result
    if status != "OK":
        raise MailError("the mail server refused a read request")
    return data


def _literal(data) -> tuple[bytes, bytes]:
    for item in data:
        if isinstance(item, tuple):
            return item[0], item[1]
    return b"", b""


def fetch(address: str, secret, queue_path: Path, days: int = 7, host: str = HOSTS[0],
          folder: str = "INBOX") -> tuple[dict, list[dict]]:
    """Add new job-alert messages from the last `days` days to the review queue. Returns (report, new entries)."""
    if host not in HOSTS:
        raise MailError("that mail host isn't allowed")
    since = (dt.date.today() - dt.timedelta(days=days)).strftime("%d-%b-%Y")
    quoted = quote_folder(folder)
    known = {e.get("message") for e in alerts.load_queue(queue_path)}
    parsed, reasons, repeats, matched = [], {}, 0, 0

    def skip(reason):
        reasons[reason] = reasons.get(reason, 0) + 1

    try:
        conn = connect_tls(host)
    except (OSError, imaplib.IMAP4.error) as e:
        raise MailError(f"couldn't connect to the mail server ({type(e).__name__})") from None
    try:
        try:
            conn.login(address, secret.reveal())
        except (imaplib.IMAP4.error, UnicodeError):
            raise MailError("login failed: check the address and app password") from None
        if conn.select(quoted, readonly=True)[0] != "OK":  # EXAMINE
            raise MailError(f"the mailbox folder '{folder}' wasn't found: create the Gmail label and turn on "
                            "'Show in IMAP' for it")
        uids: set[int] = set()
        for domain in SENDERS:
            data = _ok(conn.uid("SEARCH", None, "SINCE", since, "FROM", f'"{domain}"'))
            uids.update(int(u) for u in (data[0] or b"").split())
        matched = len(uids)
        for uid in sorted(uids):
            meta, header = _literal(_ok(conn.uid("FETCH", str(uid), _HEADERS)))
            info = email.message_from_bytes(header, policy=policy.default)
            sender = parseaddr(str(info.get("From", "")))[1].rpartition("@")[2].lower()
            if not any(sender == d or sender.endswith("." + d) for d in SENDERS):
                skip("not from a job-alert sender, not downloaded")
                continue
            subject = alerts.clean(info.get("Subject"))
            if _ACCOUNT.search(subject):
                skip("account security message, not downloaded")
                continue
            message_id = alerts.clean(info.get("Message-ID"))
            if message_id and alerts.message_key(message_id) in known:
                repeats += 1
                continue
            size = re.search(rb"RFC822\.SIZE (\d+)", meta)
            length = int(size.group(1)) if size else 0
            if length <= alerts.MAX_BYTES:
                raw = _literal(_ok(conn.uid("FETCH", str(uid), "(BODY.PEEK[])")))[1]
                length = len(raw)
            if length > alerts.MAX_BYTES:
                parsed.append(alerts.too_large(message_id or f"uid:{uid}", subject, sender, length, address))
                continue
            parsed.append(alerts.parse_bytes(raw, f"message {uid}", own_address=address))
    except (OSError, imaplib.IMAP4.abort, imaplib.IMAP4.error) as e:
        raise MailError(f"mailbox error ({type(e).__name__})") from None
    finally:
        try:
            conn.logout()
        except (OSError, imaplib.IMAP4.error):
            pass
    report, new = alerts.enqueue(parsed, queue_path)
    report["stages"] = {"matched_search": matched, "already_imported": repeats, **report["stages"]}
    report["exclusion_reasons"] = {**reasons, **report["exclusion_reasons"]}
    return report, new
