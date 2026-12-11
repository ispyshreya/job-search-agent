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
CATEGORIES = ("promising", "borderline", "unrelated", "failure", "unknown")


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


def _ratio(n: int, d: int) -> str:
    return f"{n}/{d} ({round(100 * n / d)}%)" if d else f"{n}/{d} (n/a)"


def run(entries: list, prof: dict, folder: Path | None = None, buckets: dict | None = None) -> dict:
    if not isinstance(entries, list) or not entries:
        raise ValueError("the label file must be a list with at least one entry")
    agreed = unsure = eligible_agreed = eligible_labeled = 0
    disagreements, rows, false_exclusions, realistic = [], [], [], []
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
        category = entry.get("bucket") or (buckets or {}).get(entry.get("id")) or "unassigned"
        if entry["label"] != "unsure":
            rows.append((category, entry["label"], got))
            # screened = the rules would have dropped it (excluded, outside the profile's scope, ineligible)
            realistic.append(result["verdict"] != "excluded" and result["geography"]["in_scope"]
                             and result["eligibility"]["status"] != "fail")
            if result["verdict"] == "excluded" and entry["label"] in ("apply", "maybe"):
                false_exclusions.append({**who, "you": entry["label"], "reasons": _reasons(result)})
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
    said_apply = [r for r in rows if r[1] == "apply"]
    engine_apply = [r for r in rows if r[2] == "apply"]
    def measure(subset):
        said = [r for r in subset if r[1] == "apply"]
        engine = [r for r in subset if r[2] == "apply"]
        return {"apply_recall": _ratio(sum(r[2] == "apply" for r in said), len(said)),
                "recommendation_precision": _ratio(sum(r[1] == "apply" for r in engine), len(engine)),
                "you_apply_engine_skip": sum(r[2] == "skip" for r in said),
                "you_skip_engine_apply": sum(r[1] == "skip" for r in engine)}

    metrics = {**measure(rows), "false_exclusions": len(false_exclusions)}
    screened = [r for r, ok in zip(rows, realistic) if not ok]
    kept = [r for r, ok in zip(rows, realistic) if ok]
    by_scope = {
        "screened_out_by_rules": {"labeled": len(screened), "agreed": sum(r[1] == r[2] for r in screened),
                                  "note": "tests exclusion behaviour; says nothing about recommendation quality"},
        "realistic_opportunities": {"labeled": len(kept), "agreed": sum(r[1] == r[2] for r in kept),
                                    "metrics": measure(kept)}}
    per_category = {}
    for name in sorted({r[0] for r in rows} | set(CATEGORIES)):
        mine = [r for r in rows if r[0] == name]
        per_category[name] = {"labeled": len(mine), "agreed": sum(r[1] == r[2] for r in mine),
                              "you": {k: sum(r[1] == k for r in mine) for k in ("apply", "maybe", "skip")},
                              "engine": {k: sum(r[2] == k for r in mine) for k in ("apply", "maybe", "skip")}}
    return {"labeled": len(entries), "label_agreement": f"{agreed}/{len(entries) - unsure}",
            "unsure": unsure, "metrics": metrics, "by_scope": by_scope, "per_category": per_category,
            "false_exclusion_list": false_exclusions,
            "eligibility_agreement": f"{eligible_agreed}/{eligible_labeled}", "disagreements": disagreements,
            "llm_calls": 0}
