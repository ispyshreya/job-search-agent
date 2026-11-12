"""Pipeline reports and follow-up detection."""
from __future__ import annotations

import datetime as dt
from collections import Counter

from .tracker import OPEN_STATUSES, Tracker


def _date(s: str | None):
    try:
        return dt.date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def followups(tracker: Tracker, prof: dict, today: dt.date | None = None) -> list[dict]:
    today = today or dt.date.today()
    fu = prof.get("application", {}).get("followup", {})
    after_apply, after_iv = fu.get("days_after_apply", 7), fu.get("days_after_interview", 2)
    due = []
    for r in tracker.rows:
        st, sd = r.get("status"), _date(r.get("status_date"))
        nad = _date(r.get("next_action_date"))
        if nad and r.get("status") in OPEN_STATUSES and nad <= today + dt.timedelta(days=2):
            due.append({"id": r["id"], "company": r["company"], "role": r["role"], "why": f"next action due {nad}: {r.get('next_action', '')}".strip()})
            continue
        if nad and nad > today:
            continue  # a future action is already planned
        if st == "applied" and sd and (today - sd).days >= after_apply:
            due.append({"id": r["id"], "company": r["company"], "role": r["role"], "why": f"applied {(today - sd).days} days ago with no update"})
        elif st == "interviewing" and sd and (today - sd).days >= after_iv:
            due.append({"id": r["id"], "company": r["company"], "role": r["role"], "why": f"last interview activity {(today - sd).days} days ago"})
        dl = _date(r.get("deadline"))
        if dl and st in {"new", "drafted", "ready-to-submit", "needs-user"} and today <= dl <= today + dt.timedelta(days=3):
            due.append({"id": r["id"], "company": r["company"], "role": r["role"], "why": f"application deadline {dl}"})
    return due


def pipeline_report(tracker: Tracker, prof: dict, today: dt.date | None = None) -> str:
    today = today or dt.date.today()
    rows = tracker.rows
    counts = Counter(r.get("status", "") for r in rows)
    submitted = sum(counts[s] for s in ("applied", "interviewing", "offer", "accepted")) + \
        sum(1 for r in rows if r.get("status") in ("closed", "withdrawn") and "applied" in (r.get("notes") or "").lower())
    responses = counts["interviewing"] + counts["offer"] + counts["accepted"]
    week_ago = today - dt.timedelta(days=7)
    new_week = [r for r in rows if (_date(r.get("date_found")) or dt.date.min) >= week_ago]

    def score(r):
        try:
            return float(r.get("fit_score") or r.get("rule_score") or 0)
        except ValueError:
            return 0.0
    top_new = sorted((r for r in rows if r.get("status") == "new"), key=score, reverse=True)[:10]
    due = followups(tracker, prof, today)

    name = prof["user"].get("preferred_name") or prof["user"]["name"]
    out = [f"# Job-search report for {name}: {today.isoformat()}", "",
           f"**Tracked:** {len(rows)}  |  **Found this week:** {len(new_week)}  |  "
           f"**Submitted:** {submitted}  |  **Active (interviewing/offer):** {responses}", ""]
    out += ["## Pipeline by status", "| Status | Count |", "|---|---|"]
    out += [f"| {s} | {c} |" for s, c in sorted(counts.items(), key=lambda x: -x[1])]
    if submitted:
        out += ["", f"Response rate: {responses}/{submitted} submitted ({responses / submitted:.0%})"]
    out += ["", "## Best unapplied matches"]
    out += [f"- **{score(r):g}** {r['company']}: {r['role']} ({r.get('location', '')})"
            f"{' [unverified]' if r.get('verified') != 'yes' else ''}: {r.get('url', '')}" for r in top_new] or ["- none"]
    out += ["", "## Follow-ups and deadlines"]
    out += [f"- {d['company']}: {d['role']}: {d['why']} (id {d['id']})" for d in due] or ["- nothing due"]
    return "\n".join(out) + "\n"
