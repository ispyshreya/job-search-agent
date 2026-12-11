"""Compare the engine with postings the user labeled by hand. Offline and read-only.

A label file is a YAML list. Each entry: `label` (apply | maybe | skip | unsure), optionally `eligibility`
(pass | fail | unknown), and `job` (title, company, location, description). `description_file` names a text
file next to the label file instead. Label files are personal data: keep them out of the repository.
"""
from __future__ import annotations

from pathlib import Path

from . import jobs
from .evaluate import evaluate

LABELS = ("apply", "maybe", "skip", "unsure")
ELIGIBILITY = ("pass", "fail", "unknown")


def predict(result: dict, prof: dict) -> str:
    ev = prof["evaluation"]
    if result["verdict"] == "excluded":
        return "skip"
    if result["rule_score"] >= ev.get("recommend_threshold", 6):
        return "apply"
    return "maybe" if result["rule_score"] >= (ev.get("tier_cutoffs") or {}).get("C", 5.5) else "skip"


def _reasons(result: dict) -> list[str]:
    if result["excluded_because"]:
        return result["excluded_because"]
    rows = sorted((b for b in result["breakdown"] if b["score"] is not None), key=lambda b: b["score"])
    return ([f"score {result['rule_score']}"] + [f"{b['criterion']} {b['score']}: {b['why']}" for b in rows[:3]]
            + result["adjustments_and_caps"])


def run(entries: list, prof: dict, folder: Path | None = None) -> dict:
    if not isinstance(entries, list) or not entries:
        raise ValueError("the label file must be a list with at least one entry")
    agreed = unsure = eligible_agreed = eligible_labeled = 0
    disagreements = []
    for n, entry in enumerate(entries, 1):
        entry = entry if isinstance(entry, dict) else {}
        if entry.get("label") not in LABELS:
            raise ValueError(f"entry {n}: label must be one of {', '.join(LABELS)}")
        if not isinstance(entry.get("job"), dict) or not entry["job"].get("title"):
            raise ValueError(f"entry {n}: job needs at least a title")
        expected = entry.get("eligibility")
        if expected is not None and expected not in ELIGIBILITY:
            raise ValueError(f"entry {n}: eligibility must be one of {', '.join(ELIGIBILITY)}")
        raw = dict(entry["job"])
        if entry.get("description_file"):
            raw["description"] = (Path(folder or ".") / entry["description_file"]).read_text(encoding="utf-8")
        result = evaluate(jobs.normalize(raw), prof)
        who = {"entry": n, "company": raw.get("company"), "title": raw["title"]}
        got = predict(result, prof)
        if entry["label"] == "unsure":
            unsure += 1
        elif got == entry["label"]:
            agreed += 1
        else:
            disagreements.append({**who, "about": "label", "you": entry["label"], "engine": got,
                                  "reasons": _reasons(result)})
        if expected:
            eligible_labeled += 1
            found = result["eligibility"]
            if found["status"] == expected:
                eligible_agreed += 1
            else:
                disagreements.append({**who, "about": "eligibility", "you": expected, "engine": found["status"],
                                      "reasons": found["failures"] + found["questions"] + found["notes"]
                                      or ["no requirement was detected in the posting"]})
    return {"labeled": len(entries), "label_agreement": f"{agreed}/{len(entries) - unsure}",
            "unsure": unsure,
            "eligibility_agreement": f"{eligible_agreed}/{eligible_labeled}", "disagreements": disagreements,
            "llm_calls": 0}
