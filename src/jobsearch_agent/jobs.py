"""Normalize raw postings into the job schema and pull structured facts out of free text."""
from __future__ import annotations

import html
import re

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t]+")


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", text)
    text = _TAG.sub(" ", text)
    text = html.unescape(text)
    lines = [_WS.sub(" ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


_MONEY = r"[$£€]\s?(\d{1,3}(?:[,.]\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s?([kK])?"
_RANGE = re.compile(_MONEY + r"\s*(?:-|–|—|to)\s*" + _MONEY + r"(?:\s*(?:/|per|an?)\s*(hour|hr|year|yr|annum|day|month))?")
_SINGLE = re.compile(_MONEY + r"(?:\s*(?:/|per|an?)\s*(hour|hr|year|yr|annum|day|month))?")


def _num(amount: str, k: str | None) -> float:
    a = amount.replace(",", "")
    if a.count(".") > 1:  # 120.000 style thousands separators
        a = a.replace(".", "")
    v = float(a)
    return v * 1000 if k else v


def _period(word: str | None, value: float) -> str:
    if word:
        w = word.lower()
        return {"hr": "hour", "yr": "year", "annum": "year"}.get(w, w)
    return "hour" if value < 500 else "year"


def parse_pay(text: str | None) -> dict:
    """Find the first pay range (or single figure) in text."""
    out = {"pay_min": None, "pay_max": None, "pay_period": None, "pay_text": None}
    if not text:
        return out
    m = _RANGE.search(text)
    if m:
        lo, hi = _num(m.group(1), m.group(2)), _num(m.group(3), m.group(4))
        if hi >= lo:
            out.update(pay_min=lo, pay_max=hi, pay_period=_period(m.group(5), hi), pay_text=m.group(0).strip())
            return out
    m = _SINGLE.search(text)
    if m:
        v = _num(m.group(1), m.group(2))
        if v >= 10:
            out.update(pay_min=v, pay_max=v, pay_period=_period(m.group(3), v), pay_text=m.group(0).strip())
    return out


_YEARS = re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*(\d{1,2})\s*)?\+?\s*(?:years|yrs)", re.I)


def parse_years(text: str | None) -> float | None:
    """Years of experience asked for: the largest 'N years' stated near 'experience' (e.g. '3+ years ... 2 in management' -> 3)."""
    if not text:
        return None
    found = []
    for m in _YEARS.finditer(text):
        window = text[max(0, m.start() - 80): m.end() + 80].lower()
        if "experience" in window or "exp." in window:
            found.append(float(m.group(1)))
    found = [v for v in found if v <= 40]
    return max(found) if found else None


_TRAVEL = [
    re.compile(r"travel[^.\n%]{0,60}?(\d{1,3})\s*%", re.I),
    re.compile(r"(\d{1,3})\s*%[^.\n]{0,30}travel", re.I),
]


def parse_travel(text: str | None) -> float | None:
    if not text:
        return None
    vals = []
    for rx in _TRAVEL:
        for m in rx.finditer(text):
            v = float(m.group(1))
            if 0 <= v <= 100:
                vals.append(v)
    return max(vals) if vals else None


# IT work that uses these words without saying where the job is done
_IT_PHRASES = re.compile(
    r"\bremote\s+(?:desktop|support|access|assistance|troubleshooting|users?|monitoring|management|tools?|servers?|"
    r"connections?|sessions?|control|administration|sites?|offices?)\b|"
    r"\bhybrid\s+(?:cloud|environments?|infrastructure|azure|networks?|identity|exchange|it|systems?|architecture)\b")


def detect_arrangement(*texts: str | None) -> str:
    blob = " ".join(_IT_PHRASES.sub(" ", t.lower()) for t in texts if t)
    if not blob:
        return "unknown"
    if "hybrid" in blob:
        return "hybrid"
    if re.search(r"\bremote\b|work from home|wfh|anywhere in the", blob):
        if re.search(r"not remote|no remote|non-remote", blob):
            return "onsite"
        return "remote"
    if re.search(r"on-?site|in-office|in office|in person", blob):
        return "onsite"
    return "unknown"


def normalize(raw: dict, source: str = "manual") -> dict:
    """Fill derived fields (pay, years, travel, arrangement) without overwriting given ones."""
    job = dict(raw)
    job.setdefault("source", source)
    job["description"] = strip_html(job.get("description")) if re.search(r"<|&lt;", job.get("description") or "") else (job.get("description") or "")
    desc = job["description"]
    if job.get("pay_min") is None and job.get("pay_max") is None:
        job.update({k: v for k, v in parse_pay(job.get("pay_text") or desc).items() if v is not None})
    if job.get("years_required") is None:
        job["years_required"] = parse_years(desc)
    if job.get("travel_percent") is None:
        job["travel_percent"] = parse_travel(desc)
    if not job.get("work_arrangement") or job["work_arrangement"] == "unknown":
        job["work_arrangement"] = detect_arrangement(job.get("location"), job.get("title"), desc[:3000])
    job.setdefault("verified", False)
    return job
