"""Build the hand-labeled evaluation set without writing YAML, and show eligibility failures for checking.

The sample is drawn once and frozen, so a session can stop and resume. Nothing the engine decided is shown
while labeling, so the labels aren't biased by it. Files stay in the user's data folder.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
from pathlib import Path

import yaml

from . import requirements
from .evaluate import evaluate

QUOTAS = {"promising": 6, "borderline": 6, "unrelated": 5, "failure": 4, "unknown": 4}
KEYS = {"a": "apply", "m": "maybe", "s": "skip", "u": "unsure"}
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_KEPT = ("title", "company", "location", "url", "description", "pay_text", "pay_min", "pay_max", "pay_period",
         "posted_date", "work_arrangement")


def item_id(job: dict) -> str:
    base = job.get("url") or "|".join(str(job.get(k)) for k in ("company", "title", "location"))
    return hashlib.sha1(base.encode()).hexdigest()[:12]


def _buckets(job: dict, prof: dict) -> set[str]:
    """Every quota this posting can fill. One with unknown eligibility can still be a promising or borderline match."""
    r = evaluate(job, prof)
    title = next((x["score"] for x in r["breakdown"] if x["criterion"] == "title"), None)
    if r["eligibility"]["status"] == "fail":
        return {"failure"}
    if title == 0:
        return {"unrelated"}
    found = {"unknown"} if r["eligibility"]["status"] == "unknown" else set()
    if r["verdict"] != "excluded":
        near = r["rule_score"] - prof["evaluation"].get("recommend_threshold", 6)
        if abs(near) <= 1:
            found.add("borderline")
        elif near > 1:
            found.add("promising")
    return found


def sample(pool: list[dict], prof: dict, seed: int | None = None) -> list[dict]:
    """25 postings by quota, in random order. A short bucket is filled from whatever is left."""
    rng = random.Random(seed)
    unique = {item_id(j): j for j in pool if (j.get("description") or "").strip()}
    items = [{"id": i, "bucket": None, "can": _buckets(j, prof), "job": j} for i, j in unique.items()]
    rng.shuffle(items)
    chosen, taken, names, per_company = [], set(), set(), {}

    def take(item, limit_company):
        company = (item["job"].get("company") or "").lower()
        name = (company, (item["job"].get("title") or "").lower())
        if item["id"] in taken or name in names or (limit_company and per_company.get(company, 0) >= 3):
            return False
        chosen.append(item)
        taken.add(item["id"])
        names.add(name)
        per_company[company] = per_company.get(company, 0) + 1
        return True

    for bucket, quota in QUOTAS.items():
        got = 0
        for item in items:
            if got < quota and bucket in item["can"] and take(item, True):
                item["bucket"] = bucket
                got += 1
    total = sum(QUOTAS.values())
    for limit_company in (True, False):
        for item in items:
            if len(chosen) < total:
                take(item, limit_company)
    rng.shuffle(chosen)
    return [{"id": i["id"], "bucket": i["bucket"] or "extra", "job": i["job"]} for i in chosen]


def render(job: dict, number: int, total: int) -> str:
    parts = requirements.sections(job.get("description") or "")
    pay = job.get("pay_text")
    if not pay and (job.get("pay_min") or job.get("pay_max")):
        pay = f"{job.get('pay_min') or '?'} to {job.get('pay_max') or '?'} per {job.get('pay_period') or 'year'}"
    out = ["", "=" * 72, f"Posting {number} of {total}", "", f"Title:    {job.get('title')}",
           f"Employer: {job.get('company')}", f"Location: {job.get('location') or 'not stated'}",
           f"Pay:      {pay or 'not posted'}"]
    for heading, key in (("Responsibilities", "responsibilities"), ("Requirements", "required"),
                         ("Preferred", "preferred")):
        if parts[key]:
            out += ["", f"{heading}:"] + [f"  - {line}" for line in parts[key][:15]]
    if not parts["responsibilities"] and not parts["required"]:  # no headings to go by
        out += ["", "Description:"] + [f"  {line}" for line in parts["other"][:40]]
    if job.get("url"):
        out += ["", f"Full posting: {job['url']}"]
    return _CONTROL.sub("", "\n".join(out))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def load_session(folder: Path) -> list[dict]:
    try:
        return json.loads((Path(folder) / "session.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def _load_labels(folder: Path) -> list[dict]:
    path = Path(folder) / "labels.yaml"
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or []) if path.is_file() else []


def label(folder: Path, pool: list[dict], prof: dict, ask=input, say=print, seed: int | None = None) -> dict:
    folder = Path(folder)
    items = load_session(folder)
    if not items:
        items = sample(pool, prof, seed)
        if not items:
            raise ValueError("no cached postings with descriptions: run `jsa discover` first")
        _write(folder / "session.json", json.dumps(items, ensure_ascii=False))
    entries = _load_labels(folder)
    done = {e.get("id") for e in entries}
    for item in [i for i in items if i["id"] not in done]:
        say(render(item["job"], sum(i["id"] in done for i in items) + 1, len(items)))
        answer = ""
        while answer not in (*KEYS, "q"):
            try:
                answer = ask("\n[A]pply  [M]aybe  [S]kip  [U]nsure  [Q]uit: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                answer = "q"
        if answer == "q":
            break
        entries.append({"id": item["id"], "label": KEYS[answer],
                        "job": {k: item["job"][k] for k in _KEPT if item["job"].get(k) not in (None, "")}})
        done.add(item["id"])
        _write(folder / "labels.yaml", yaml.safe_dump(entries, sort_keys=False, allow_unicode=True, width=100))
    answered = sum(i["id"] in done for i in items)
    return {"labeled": answered, "remaining": len(items) - answered}


def failures(folder: Path, pool: list[dict], prof: dict, limit: int = 20) -> dict:
    """A spread of eligibility failures with the text behind each, leaving out postings still to be labeled."""
    labeled = {e.get("id") for e in _load_labels(folder)}
    hidden = {i["id"] for i in load_session(folder)} - labeled
    groups: dict[str, dict] = {}
    counts: dict[str, int] = {}
    total = 0
    for job in {item_id(j): j for j in pool}.values():
        verdict = evaluate(job, prof)["eligibility"]
        if verdict["status"] != "fail":
            continue
        total += 1
        kind = verdict["failures"][0].split(":")[0]
        counts[kind] = counts.get(kind, 0) + 1
        if item_id(job) not in hidden:  # one example per distinct location
            groups.setdefault(kind, {}).setdefault(job.get("location"), {
                "company": job.get("company"), "title": job.get("title"), "location": job.get("location"),
                "url": job.get("url"), "reasons": verdict["failures"]})
    queues = [list(g.values()) for g in groups.values()]
    examples = []
    while len(examples) < limit and any(queues):
        for queue in queues:
            if queue and len(examples) < limit:
                examples.append(queue.pop(0))
    return {"failed": total, "by_reason": counts, "hidden_until_labeled": len(hidden), "examples": examples}
