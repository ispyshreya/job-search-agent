"""Can the user hold this job at all? PASS, FAIL or UNKNOWN, separate from how well it matches.

FAIL only when the profile confirms the user doesn't meet a requirement. A profile that says nothing gives
UNKNOWN and a question: an empty license list means "not recorded", not "none held". Confirmed absences go in
`background.not_held`. Requirements are read from English wording in the posting, which is data and never obeyed.
"""
from __future__ import annotations

import re

from . import geo, requirements

CLEARANCES = (("ts/sci", 4, r"ts\s*/\s*sci"), ("top secret", 3, r"top[\s-]secret"), ("secret", 2, r"secret"),
              ("public trust", 1, r"public[\s-]trust"))
CERTS = {"A+": r"(?<![A-Za-z0-9])A\+", "Network+": r"\bNetwork\+", "Security+": r"\bSecurity\+",
         "CySA+": r"\bCySA\+", "CCNA": r"\bCCNA\b", "CISSP": r"\bCISSP\b", "CISA": r"\bCISA\b",
         "CISM": r"\bCISM\b", "ITIL": r"\bITIL\b", "MD-102": r"\bMD-102\b", "SC-900": r"\bSC-900\b",
         "AZ-900": r"\bAZ-900\b"}
_REQUIRED = re.compile(r"\b(?:required|requires?|requirement|must|mandatory)\b", re.I)
_OPTIONAL = re.compile(r"\b(?:preferred|a plus|desired|desirable|nice to have|bonus|ideally|not required|"
                       r"not necessary)\b|\bno\b[^,]{0,40}\b(?:required|needed)\b", re.I)
_OBTAIN_WITHIN = re.compile(r"\b(?:obtain|acquire|earn|complete)\w*[^.]{0,60}?\bwithin\s+(\d+\s*(?:day|week|month|year)s?)",
                            re.I)
_CITIZEN = re.compile(r"\b(?:US|USA|United States)\s+citizen(?:s|ship)?\b", re.I)
_NO_SPONSOR = re.compile(r"\b(?:not|unable|cannot|can't|won't)\b[^.]{0,40}\bsponsor|\bwithout\b[^.]{0,30}\bsponsorship|"
                         r"\bno\s+(?:visa\s+)?sponsorship", re.I)
_LICENSE = re.compile(r"\bdriver'?s?'?\s*licen[cs]e\b", re.I)


def _sentences(text: str):
    """(sentence, same sentence without its 'preferred' / 'not required' clauses)."""
    for s in re.split(r"(?<=[.;!?])\s+|\n+", text):
        kept = ", ".join(c for c in s.split(",") if not _OPTIONAL.search(c))
        if kept.strip() or _NO_SPONSOR.search(s):
            yield " ".join(s.split())[:160], kept


def _authorization(value: str | None) -> tuple[str | None, bool | None]:
    """(citizen | permanent | other | None, needs sponsorship: True / False / None)."""
    v = (value or "").lower()
    if not v.strip():
        return None, None
    status = "other"
    if re.search(r"permanent resident|green[\s-]card", v):
        status = "permanent"
    elif "citizen" in v and not re.search(r"\b(?:not|non)\b[^,]{0,15}citizen", v):
        status = "citizen"
    if status != "other" or re.search(r"\b(?:no|not|without|doesn't|does not)\b[^,]{0,20}sponsor", v):
        return status, False
    if re.search(r"sponsor|h-?1b|\bvisa\b", v):
        return "visa", True
    return status, None


class _Result:
    def __init__(self):
        self.failures, self.questions, self.notes = [], [], []

    def add(self, bucket: list, text: str):
        if text not in bucket:
            bucket.append(text)

    def citizenship(self, status: str | None, allow_permanent: bool, evidence: str):
        if status == "citizen" or (allow_permanent and status == "permanent"):
            return
        if status in (None, "other"):
            self.add(self.questions, f"Are you a US citizen? The posting says: '{evidence}'")
        else:
            self.add(self.failures, f"requires US citizenship: '{evidence}'")

    def as_dict(self) -> dict:
        status = "fail" if self.failures else "unknown" if self.questions else "pass"
        return {"status": status, "failures": self.failures, "questions": self.questions, "notes": self.notes}


def _not_held(bg: dict, pattern: str) -> bool:
    return any(re.search(pattern, str(x), re.I) for x in bg.get("not_held") or [])


def _clearance(r: _Result, bg: dict, status, kept: str, evidence: str, listed: bool):
    if not re.search(r"\bclearance\b", kept, re.I):
        return
    obtain = re.search(r"\b(?:ability to obtain|able to obtain|obtain|eligib)\w*", kept, re.I)
    if not (obtain or listed or _REQUIRED.search(kept) or re.search(r"\bactive\b", kept, re.I)):
        return
    if obtain:
        r.citizenship(status, False, evidence)  # obtaining a clearance takes citizenship
        return
    level = next((rank for _, rank, rx in CLEARANCES if re.search(rx, kept, re.I)), 1)
    held = [rank for h in bg.get("clearances") or [] for _, rank, rx in CLEARANCES if re.search(rx, h, re.I)]
    if held and max(held) >= level:
        return
    if held or _not_held(bg, "clearance"):
        r.add(r.failures, f"requires a clearance you don't hold: '{evidence}'")
    else:
        r.add(r.questions, f"Do you hold a security clearance? The posting says: '{evidence}'")


def _drivers_license(r: _Result, bg: dict, kept: str, evidence: str, listed: bool):
    if not _LICENSE.search(kept) or not (listed or _REQUIRED.search(kept) or re.search(r"\bvalid\b", kept, re.I)):
        return
    held = [l for l in bg.get("licenses") or [] if re.search("driver", l.get("name", ""), re.I)]
    if any(l.get("status", "active") == "active" for l in held):
        return
    if held or _not_held(bg, "driver"):
        r.add(r.failures, f"requires a driver's license: '{evidence}'")
    else:
        r.add(r.questions, f"Do you have a valid driver's license? The posting says: '{evidence}'")


def _certifications(r: _Result, bg: dict, kept: str, evidence: str, listed: bool):
    if re.search(r"\b(?:understanding|knowledge|familiar\w*|principles|processes|frameworks?|experience (?:with|in))\b",
                 kept, re.I) and not re.search(r"\bcertifi\w+", kept, re.I):
        return  # knowing about something isn't holding its certificate
    wanted = [n for n, rx in CERTS.items() if re.search(rx, kept, re.I)]
    if not wanted or not (listed or _REQUIRED.search(kept)):
        return

    def state(name):
        for c in bg.get("certifications") or []:
            if re.search(CERTS[name], c.get("name", ""), re.I):
                return c.get("status", "active")
        return "absent" if _not_held(bg, CERTS[name]) else None

    states = {n: state(n) for n in wanted}
    held = [n for n in wanted if states[n] == "active"]
    any_one = bool(re.search(r"\bor\b|/", kept, re.I))
    if (any_one and held) or len(held) == len(wanted):
        return
    missing = [n for n in wanted if n not in held]
    label = (" or " if any_one else " and ").join(missing)
    window = _OBTAIN_WITHIN.search(kept)
    if window:
        r.add(r.notes, f"{label} can be obtained within {window.group(1)} of hire")
    elif re.search(r"\bor equivalent\b", kept, re.I):
        r.add(r.questions, f"Does your experience count as equivalent to {label}? The posting says: '{evidence}'")
    elif all(states[n] in ("absent", "expired") for n in missing):
        r.add(r.failures, f"requires {label}: '{evidence}'")
    elif any(states[n] in ("in_progress", "planned") for n in missing):
        r.add(r.questions, f"{label} is not finished yet; will they accept that? '{evidence}'")
    else:
        r.add(r.questions, f"Do you hold {label}? The posting says: '{evidence}'")


def _location(r: _Result, job: dict, prof: dict):
    from .evaluate import _is_remote, _location_hit, geo_class, remote_check
    ob = prof["objectives"]
    locations = ob.get("locations") or []
    if not locations or any(_location_hit(job, l) for l in locations):
        return
    where = job.get("location") or ""
    if _is_remote(job):
        check = remote_check(job, prof)
        if check and check[1] == "ineligible":
            r.add(r.failures, f"remote role not open to {check[0]} residents: {check[2]}")
        else:
            r.add(r.questions, f"Can you hold this remote job? {check[2] if check else where}")
        return
    reloc = ob.get("relocation") or {}
    if reloc.get("willing"):
        if not reloc.get("international") and geo_class(job, prof)["class"] == "international":
            r.add(r.failures, f"location is outside the United States: {where}")
        return
    homes = {geo.state_code(l.get("region")) for l in locations} - {None}
    states = set(geo.states_in(where))
    elsewhere = bool(states and homes and not states & homes) or (not states and geo._foreign(where))
    if elsewhere and not re.search(r"(?:^|;)\s*(?:US|USA|United States)\s*(?:;|$)", geo._clean(where)):
        r.add(r.failures, f"location is outside your areas: {where}")
    else:
        r.add(r.questions, f"Is '{where or 'an unstated location'}' within your areas?")


LANGUAGES = ("Spanish|French|German|Portuguese|Japanese|Chinese|Mandarin|Cantonese|Korean|Italian|Russian|Arabic|"
             "Hindi|Dutch|Polish|Vietnamese|Haitian Creole|Creole|Tagalog|Turkish|Hebrew|Swedish|Hungarian")
_LANGUAGE = re.compile(
    rf"\b({LANGUAGES})[\s-]+speaking\b|\bbilingual\b[^.\n]{{0,25}}?\b({LANGUAGES})\b|\b({LANGUAGES})\b[^.\n]{{0,12}}"
    rf"\bbilingual\b|\b(?:fluen\w*|proficien\w*|native)\b[^.\n]{{0,25}}?\b({LANGUAGES})\b", re.I)
_MEETS = {"native": 3, "professional": 3, "conversational": 2, "basic": 1, "none": 0}


def _languages(r: _Result, bg: dict, kept: str, evidence: str):
    """Foreign-language requirements against the languages the user recorded; never an invented ability."""
    known = {str(e.get("language", "")).lower(): e.get("proficiency", "none") for e in bg.get("languages") or []}
    for m in _LANGUAGE.finditer(kept):
        language = next(g for g in m.groups() if g).title()
        level = known.get(language.lower())
        if level is None:
            r.add(r.questions, f"Do you speak {language} well enough for work? It isn't recorded. "
                               f"The posting says: '{evidence}'")
        elif _MEETS.get(level, 0) >= 3:
            continue
        elif _MEETS.get(level, 0) == 2:
            r.add(r.questions, f"You recorded {language} as {level}: is that enough? The posting says: '{evidence}'")
        else:
            r.add(r.failures, f"needs {language}, which you recorded as {level}: '{evidence}'")


def check(job: dict, prof: dict) -> dict:
    """{"status": pass | fail | unknown, "failures": [...], "questions": [...], "notes": [...]}."""
    r, bg = _Result(), prof.get("background") or {}
    status, needs_sponsor = _authorization(prof["user"].get("work_authorization"))
    text = geo._clean(f"{job.get('title', '')}.\n{job.get('description', '')}".replace("’", "'"))
    for section, line in requirements.lines(text):
        listed, optional = section == "required", section == "preferred"
        for evidence, kept in _sentences(line):
            if _NO_SPONSOR.search(evidence):
                if needs_sponsor:
                    r.add(r.failures, f"won't sponsor a visa: '{evidence}'")
                elif needs_sponsor is None:
                    r.add(r.questions, f"Do you need visa sponsorship? The posting says: '{evidence}'")
            if optional:
                continue
            _clearance(r, bg, status, kept, evidence, listed)
            _drivers_license(r, bg, kept, evidence, listed)
            _certifications(r, bg, kept, evidence, listed)
            if "languages" in bg:
                _languages(r, bg, kept, evidence)
            if (_CITIZEN.search(kept) and (listed or re.search(r"\b(?:must|require\w*|only|mandatory)\b", kept, re.I))
                    and not re.search(r"work authorization|authorized to work", kept, re.I)):
                r.citizenship(status, bool(re.search(r"permanent resident|green[\s-]card", evidence, re.I)), evidence)
    _location(r, job, prof)
    return r.as_dict()
