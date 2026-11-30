"""Optional job-alert mailbox settings and its password.

The password comes from the JSA_IMAP_PASSWORD environment variable or the operating system's credential store.
It is never written to a file, logged, printed or accepted as a command-line argument.
"""
from __future__ import annotations

import os

PASSWORD_ENV = "JSA_IMAP_PASSWORD"
SERVICE = "jsa-imap"
DEFAULT_HOST = "imap.gmail.com"


class Secret:
    def __init__(self, value: str):
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret(***)"


def _keyring():
    """The credential-store library, or None when it's missing or has no secure backend."""
    try:
        import keyring
        backend = keyring.get_keyring()
    except Exception:  # optional dependency; any backend problem means "not available"
        return None
    return keyring if getattr(backend, "priority", 0) >= 1 else None


def _squash(value: str | None) -> str:
    return "".join((value or "").split())  # Google shows app passwords in spaced groups


def _lookup(address: str) -> tuple[Secret | None, str | None]:
    value = _squash(os.environ.get(PASSWORD_ENV))
    if value:
        return Secret(value), "environment variable"
    store = _keyring()
    if store and address:
        try:
            value = _squash(store.get_password(SERVICE, address))
        except Exception:
            value = ""
        if value:
            return Secret(value), "credential store"
    return None, None


def password(address: str = "") -> Secret | None:
    return _lookup(address)[0]


def require_store():
    store = _keyring()
    if not store:
        raise ValueError(f"No credential store is available (pip install \"job-search-agent[email]\"). "
                         f"Set {PASSWORD_ENV} for the current session instead.")
    return store


def save_password(address: str, value: str) -> None:
    store = require_store()
    if not _squash(value):
        raise ValueError("No password entered; nothing saved.")
    store.set_password(SERVICE, address, _squash(value))


def forget_password(address: str) -> bool:
    store = _keyring()
    if not store or not store.get_password(SERVICE, address):
        return False
    store.delete_password(SERVICE, address)
    return True


def _mask(address: str) -> str:
    name, at, domain = address.partition("@")
    return f"{name[:1]}***@{domain}" if at else ("***" if address else "")


def settings(prof: dict) -> dict:
    cfg = prof["search"].get("email_alerts") or {}
    return {"enabled": bool(cfg.get("enabled")), "permitted": bool(prof["permissions"].get("may_read_email")),
            "address": cfg.get("address", ""), "host": cfg.get("host", DEFAULT_HOST),
            "folder": cfg.get("folder", "INBOX")}


def missing(prof: dict) -> list[str]:
    """What still has to be switched on before the mailbox may be read."""
    s = settings(prof)
    out = []
    if not s["enabled"]:
        out.append("set search.email_alerts.enabled: true")
    if not s["permitted"]:
        out.append("set permissions.may_read_email: true")
    if not s["address"]:
        out.append("set search.email_alerts.address")
    if not password(s["address"]):
        out.append(f"provide the app password (`jsa email setup`, or {PASSWORD_ENV})")
    return out


def status(prof: dict) -> dict:
    s = settings(prof)
    source = _lookup(s["address"])[1]
    return {"enabled": s["enabled"], "permission_may_read_email": s["permitted"], "address": _mask(s["address"]),
            "host": s["host"], "folder": s["folder"], "password_set": source is not None, "password_source": source,
            "settings_complete": not missing(prof), "still_needed": missing(prof),
            "access": "read-only (EXAMINE and BODY.PEEK)"}
