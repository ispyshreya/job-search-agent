"""Work out a posting's employment type from explicit statements only. An empty result means 'not stated'."""
from __future__ import annotations

import re

_C2H = re.compile(r"contract[\s-]+to[\s-]+(?:hire|perm\w*)|temp(?:orary)?[\s-]+to[\s-]+(?:hire|perm\w*)|\bc2h\b", re.I)
_LABELS = (("internship", r"\bintern(?:ship)?\b"), ("part_time", r"part ?time"), ("contract", r"contract(?:or)?\b"),
           ("temporary", r"\btemp(?:orary)?\b"), ("freelance", r"freelance"), ("full_time", r"full ?time"))
_TITLE = (
    ("internship", r"\bintern(?:ship)?\b"), ("part_time", r"\bpart[\s-]?time\b"), ("full_time", r"\bfull[\s-]?time\b"),
    ("temporary", r"\btemporary\b|\(temp\)"),
    # delimited only: "Contract Administrator" is a job about contracts
    ("contract", r"(?:\(|\[|[-–—|,:]\s*)(?:\d+\+?[\s-]*(?:month|week|year)s?\s+)?(?:w-?2\s+)?contract(?:or)?\s*"
                 r"(?:\)|\]|$|[-–—|,])|\d+[\s-]*months?\s+contract\b"),
)
_LABELLED = re.compile(r"\b(?:employment|job|position)\s+type\s*[:\-]\s*([^\n.;|]{1,40})", re.I)
_THIS_IS = re.compile(
    r"\bthis\s+is\s+an?\s+(?:\d+[\s-]*(?:month|week|year)s?[\s-]+)?"
    r"((?:(?:full[\s-]?time|part[\s-]?time|contract|temporary|freelance|internship|on-?site|remote|hybrid|w-?2|"
    r"non-exempt|exempt)[\s,/]+)+)(?:position|role|opportunity|job|assignment|opening)\b", re.I)


def _from_label(label: str) -> set[str]:
    if _C2H.search(label):
        return {"contract_to_hire"}
    s = re.sub(r"[^a-z0-9]+", " ", label.lower())
    return {kind for kind, rx in _LABELS if re.search(rx, s)}


def classify(job: dict) -> set[str]:
    title, desc = job.get("title") or "", job.get("description") or ""
    found = _from_label(job.get("employment_type") or "")
    found |= {kind for kind, rx in _TITLE if re.search(rx, title, re.I)}
    if _C2H.search(title) or _C2H.search(desc):
        found.add("contract_to_hire")
    for rx in (_LABELLED, _THIS_IS):
        for m in rx.finditer(desc):
            found |= _from_label(m.group(1))
    if "contract_to_hire" in found:
        return {"contract_to_hire"}
    if found & {"contract", "temporary", "internship", "freelance"}:
        found.discard("full_time")  # full-time describes hours; the contract is the employment type
    return found
