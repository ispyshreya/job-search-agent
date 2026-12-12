"""The last postings read from each source, so a changed profile can be re-scored without new requests."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path

from .jobs import strip_html


def load(path: Path) -> dict:
    """{source label: {"source": {...}, "fetched_at": iso, "jobs": [...]}}"""
    try:
        sources = json.loads(path.read_text(encoding="utf-8"))["sources"]
    except (OSError, ValueError, KeyError):
        return {}
    for entry in sources.values():  # postings cached before escaped HTML was cleaned
        for job in entry.get("jobs", []):
            if re.search(r"<(?:/?\w)|&lt;", job.get("description") or ""):
                job["description"] = strip_html(job["description"])
    return sources


def _label(source: dict) -> str:
    return f"{source['type']}:{source.get('id')}"


def update(path: Path, fetched: list[tuple[dict, list[dict], str | None]]) -> None:
    """A clean result replaces what was cached; a partial one adds to it; a failure leaves it alone."""
    cache = load(path)
    now = dt.datetime.now().isoformat(timespec="seconds")
    for source, found, error in fetched:
        if error and not found:
            continue
        label = _label(source)
        if error:
            merged = {j.get("url") or json.dumps(j, sort_keys=True): j
                      for j in cache.get(label, {}).get("jobs", []) + found}
            found = list(merged.values())
        cache[label] = {"source": {"type": source["type"], "id": source.get("id")}, "fetched_at": now, "jobs": found}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"sources": cache}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
