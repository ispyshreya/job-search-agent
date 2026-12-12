"""Ranking signals beside the score: friction, tier, freshness and credibility flags.

None of these changes the rule score or excludes a posting. Tiers are rankings, not probabilities.
"""
from __future__ import annotations

import datetime as dt
import re

DEFAULT_CUTOFFS = {"S": 8.5, "A": 7.5, "B": 6.5, "C": 5.5}
ACTIONS = {"S": "apply: deep tailoring, cover letter and an outreach draft (drafts only)",
           "A": "apply: tailored resume", "B": "apply: best base resume",
           "C": "apply with the base resume: low friction", "D": "skip"}
_ORDER = "SABCD"
_HIGH = (r"(technical|skills?|online|coding|take[- ]home) (assessment|test|challenge|exercise)|"
         r"complete (an|a) (assessment|test)|create (an )?account|upload (your )?references")
_MEDIUM = r"cover letter|writing sample|portfolio|answer the following|screening questions|video (introduction|response)"
_PERSONAL_MAIL = r"[\w.+-]+@(gmail|yahoo|hotmail|outlook|aol|proton(mail)?|icloud)\.com\b"
_PAYMENT = (r"\b(you|applicants?|candidates?)\b[^.]{0,60}\b(pay|purchase|buy|deposit|send)\b[^.]{0,60}"
            r"\b(fee|deposit|training|equipment|starter kit|background check)\b|\b(application|training) fee\b")
_IDENTITY = (r"\b(send|provide|include|submit|email)\b[^.]{0,80}"
             r"\b(social security (number)?|ssn|bank (account|details)|routing number)\b")
_NEGATED = r"\b(never|not|no|won't|don't)\b"


def friction(job: dict) -> dict:
    text = (job.get("description") or "").replace("’", "'")
    for level, rx in (("high", _HIGH), ("medium", _MEDIUM)):
        found = re.search(rx, text, re.I)
        if found:
            return {"level": level, "why": f"mentions '{found.group(0)}'"}
    if str(job.get("source", "")).startswith("workday"):
        return {"level": "high", "why": "Workday applications need an account"}
    return {"level": "low", "why": "no extra steps mentioned; the form may still ask questions"}


def tier(score: float, verdict: str, prof: dict, friction_level: str) -> dict:
    cut = prof["evaluation"].get("tier_cutoffs") or DEFAULT_CUTOFFS
    letter = "D" if verdict == "excluded" else next((t for t in "SABC" if score >= cut[t]), "D")
    action = "skip: C tier with extra application steps" if letter == "C" and friction_level != "low" else ACTIONS[letter]
    return {"tier": letter, "action": action}


def age_days(job: dict) -> int | None:
    try:
        return (dt.date.today() - dt.date.fromisoformat(str(job.get("posted_date"))[:10])).days
    except ValueError:
        return None


def open_status(job: dict, prof: dict) -> str:
    """current | stale | undated. Off (always current) unless `evaluation.stale_days` is set.

    A board lists a posting while it is published, but a listing years old is usually an evergreen or forgotten
    requisition, and one with no date can't be checked. Neither counts as a current opening.
    """
    limit = prof["evaluation"].get("stale_days")
    if not limit:
        return "current"
    age = age_days(job)
    if age is None:
        return "undated"
    return "stale" if age > limit else "current"


def is_fresh(job: dict, prof: dict) -> bool:
    age = age_days(job)
    return age is not None and age < prof["evaluation"].get("fresh_days", 2)


def rank(result: dict) -> tuple:
    """Sort key: tier, then fresh postings, then score."""
    return _ORDER.index(result["tier"]["tier"]), not result["fresh"], -result["rule_score"]


def _stated(text: str, rx: str) -> bool:
    return any(re.search(rx, s, re.I) and not re.search(_NEGATED, s, re.I)
               for s in re.split(r"(?<=[.;!?])\s+|\n+", text))


def credibility(job: dict) -> list[str]:
    text = (job.get("description") or "").replace("’", "'")
    flags = []
    age = age_days(job)
    if age is not None and age > 60:
        flags.append(f"posted {age} days ago")
    if re.search(r"\brepost(ed|ing)?\b", text, re.I):
        flags.append("says it is a repost")
    if re.search(_PERSONAL_MAIL, text, re.I):
        flags.append("asks you to use a personal email address")
    if _stated(text, _PAYMENT):
        flags.append("asks for payment")
    if _stated(text, _IDENTITY):
        flags.append("asks for SSN or bank details early")
    factor = {"hour": 2080, "day": 260, "month": 12}.get(job.get("pay_period") or "year", 1)
    high = job.get("pay_max") or job.get("pay_min")
    if high and not 25_000 <= high * factor <= 250_000:
        flags.append(f"unusual pay: about {high * factor:,.0f} a year")
    return flags
