"""US geography: is a place local, and is a remote job open to residents of one state?

Deliberately conservative. "ineligible" needs an explicit statement in the posting, "eligible" needs one too,
and everything else is "unknown" so a person can check. Postings are data: nothing here executes or obeys them.
"""
from __future__ import annotations

import re

STATES = dict(pair.split(":") for pair in (
    "AL:Alabama,AK:Alaska,AZ:Arizona,AR:Arkansas,CA:California,CO:Colorado,CT:Connecticut,DE:Delaware,"
    "DC:District of Columbia,FL:Florida,GA:Georgia,HI:Hawaii,ID:Idaho,IL:Illinois,IN:Indiana,IA:Iowa,KS:Kansas,"
    "KY:Kentucky,LA:Louisiana,ME:Maine,MD:Maryland,MA:Massachusetts,MI:Michigan,MN:Minnesota,MS:Mississippi,"
    "MO:Missouri,MT:Montana,NE:Nebraska,NV:Nevada,NH:New Hampshire,NJ:New Jersey,NM:New Mexico,NY:New York,"
    "NC:North Carolina,ND:North Dakota,OH:Ohio,OK:Oklahoma,OR:Oregon,PA:Pennsylvania,RI:Rhode Island,"
    "SC:South Carolina,SD:South Dakota,TN:Tennessee,TX:Texas,UT:Utah,VT:Vermont,VA:Virginia,WA:Washington,"
    "WV:West Virginia,WI:Wisconsin,WY:Wyoming").split(","))
_BY_NAME = {name.lower(): code for code, name in STATES.items()}
_NAMES = re.compile(r"\b(" + "|".join(sorted(map(re.escape, _BY_NAME), key=len, reverse=True)) + r")\b", re.I)
_CODES = re.compile(r"(?<![A-Za-z])(" + "|".join(STATES) + r")(?![A-Za-z])")
_WORDLIKE = {"IN", "OR", "ME", "OK", "HI"}  # only read as states when punctuated like a list
_US = re.compile(r"(?<![A-Za-z])(?:US|USA)(?![A-Za-z])|(?i:united states|anywhere in the country|all (?:50|fifty) states)")
_FOREIGN = re.compile(
    r"(?<![A-Za-z])UK(?![A-Za-z])|(?i:\b(?:canada|united kingdom|india|mexico|brazil|philippines|germany|france|"
    r"spain|poland|ireland|australia|new zealand|europe|emea|apac|latam|latin america|colombia|argentina|"
    r"netherlands|portugal|romania|singapore|japan|israel|costa rica|pakistan|south africa|china|korea|italy|"
    r"sweden|denmark|norway|finland|belgium|switzerland|austria|czech\w*|hungary|ukraine|turkey|united arab "
    r"emirates|uae|egypt|nigeria|kenya|vietnam|thailand|indonesia|malaysia|taiwan|hong kong|chile|peru|"
    r"dominican republic|bulgaria|serbia|greece|lithuania|latvia|estonia|bangladesh|sri lanka|ghana)\b)")

_EXCLUDE = re.compile(
    r"\b(?:(?:not|unable|cannot|can't|can not)\s+(?:currently\s+)?(?:able\s+to\s+|eligible\s+(?:to\s+|for\s+)?|be\s+)?"
    r"(?:to\s+)?(?:hire|hiring|employ\w*|consider\w*|accept\w*|available|open|offered)|exclud(?:ing|es?)|"
    r"except(?:\s+for)?|with\s+the\s+exception\s+of)\b", re.I)
# Residency requirements. Salary-transparency and privacy notices name states too, so they must not match.
_MUST = re.compile(
    r"\bmust\s+(?:currently\s+)?(?:be\s+)?(?:currently\s+)?(?:a\s+)?(?:(?:reside|residing|resident|live|living|located|"
    r"based|local)(?=\s*:|\s+(?:in|within|near|of|out\s+of|to)\b)|work\s+from\b)|"
    r"\b(?:only\s+(?:able\s+to\s+)?(?:hire|hiring|employ)\w*|(?:hire|hiring|employ)\w*\s+only)\b|"
    r"\b(?:hire|hiring|employ)\w*(?:\s+\w+){0,3}?\s+in\s+(?:the\s+following\s+|these\s+)?states?\b", re.I)
_OPEN_TO = re.compile(r"\b(?:open|available|limited|restricted)\s+(?:only\s+)?to\s+(?:\w+\s+)?"
                      r"(?:candidates|applicants|residents|individuals|those)\b", re.I)
_HIRING = re.compile(r"\b(?:hir\w+|consider\w*|position|role|job|opportunity|opening|open|candidates?|applicants?|"
                     r"remote\w*|anywhere|states?|accept\w*)\b", re.I)
_REGIONAL = re.compile(r"\b(?:east|west|central|pacific|mountain|north\w*|south\w*|mid\w*|coast|time\s?zone)\b", re.I)
_LIMITING = re.compile(r"commut|within\s+\d+\s*miles|\blocal|time\s?zone|certain|select|specific|approved|metro|"
                       r"\barea\b|\bregion|\boffice", re.I)
_US_DESC = re.compile(
    r"(?i:anywhere in the (?:united states|country)|all (?:50|fifty) states|united states[- ](?:based )?remote|"
    r"remote\s+(?:\w+\s+)?(?:within|in|across)\s+(?:the\s+)?united states)|anywhere in the USA?\b|"
    r"\bUSA?[- ](?i:(?:based )?remote)|(?i:remote)\s+(?:\w+\s+)?(?i:within|in|across)\s+(?i:the\s+)?USA?\b|"
    r"(?i:remote)[\s\-–(]+USA?\b")


def state_code(value: str | None) -> str | None:
    v = (value or "").strip()
    if v.upper() in STATES:
        return v.upper()
    return _BY_NAME.get(v.lower())


def _clean(text: str | None) -> str:
    t = text or ""
    t = re.sub(r"U\.S\.(?:A\.)?(?=\s+(?:We|This|Our|The|You|Candidates|Applicants)\b)", "US.", t)
    t = re.sub(r"U\.S\.(?:A\.)?", "US", t)
    return re.sub(r"Washington,?\s+D\.?C\.?", "DC", t)


def states_in(text: str) -> list[str]:
    found = [(m.start(), _BY_NAME[m.group(1).lower()]) for m in _NAMES.finditer(text)]
    for m in _CODES.finditer(text):
        code = m.group(1)
        if code in _WORDLIKE and not (re.search(r"[,/(]\s*$", text[: m.start()]) or re.match(r"\s*[,/)]", text[m.end():])):
            continue
        found.append((m.start(), code))
    return [c for _, c in sorted(found)]


def _foreign(text: str) -> bool:
    return bool(_FOREIGN.search(_NAMES.sub(" ", text)))  # "New Mexico" is not Mexico


def mentions_place(text: str | None, name: str, region: str) -> bool:
    """True if `name` appears and isn't followed by another state or country ('Weston, MA' is not in FL)."""
    if not name:
        return False
    home = state_code(region)
    text = text or ""
    for m in re.finditer(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", text, re.I):
        after = re.match(r"\s*,\s*([A-Za-z][A-Za-z .]*?)\s*(?=[,;/|()]|$)", text[m.end():])
        if after:
            qualifier = after.group(1)
            other = state_code(qualifier)
            if (other and other != home) or _foreign(qualifier):
                continue
        return True
    return False


def _segment(text: str, start: int) -> tuple[str, int]:
    """The rest of the sentence after a trigger, including a short list on following lines."""
    m = re.compile(r"[.;!?\n]").search(text, start)
    end = m.start() if m else len(text)
    if m and m.group(0) == "\n" and (not text[start:end].strip() or text[start:end].rstrip().endswith(":")):
        for line in re.compile(r"[^\n]*\n?").finditer(text, end + 1):
            if not line.group(0).strip() or len(line.group(0).strip()) > 40:
                break
            end = line.end()
    return text[start:end], end


def _sentence(text: str, start: int, end: int) -> str:
    left = max(text.rfind(c, 0, start) for c in ".;!?\n")
    return text[left + 1:end]


def _excluded(text: str, home: str) -> tuple[str | None, str]:
    """(clause that excludes the home state, or None; text with other exclusion clauses removed)."""
    name = re.escape(STATES[home])
    direct = re.search(rf"(?i:\b(?:{name}|{home})\s+(?:residents|applicants|candidates)\s+(?:are\s+)?"
                       r"(?:not\s+eligible|ineligible|cannot\s+be\s+considered))", text)
    if direct:
        return direct.group(0), text
    spans = []
    for m in _EXCLUDE.finditer(text):
        seg, end = _segment(text, m.end())
        found = states_in(seg)
        if not found:
            continue
        first = min(x.start() for x in (_NAMES.search(seg), _CODES.search(seg)) if x)
        before = seg[:first]
        if not (re.fullmatch(r"[\s:,]*", before) or re.search(r"\b(?:in|from|of)\b|states?\b|residents?\b|:\s*$", before, re.I)):
            continue
        sentence = _sentence(text, m.start(), end)
        if not _HIRING.search(sentence):
            continue
        if home in found:
            return " ".join(sentence.split())[:160], text
        spans.append((m.start(), end))
    for a, b in reversed(spans):
        text = text[:a] + " " + text[b:]
    return None, text


def _restrictions(text: str, home: str) -> dict[str, str]:
    """Verdicts found in residency clauses: allow | narrow | unclear | us, each with the clause as evidence."""
    out: dict[str, str] = {}
    for rx, strict in ((_MUST, True), (_OPEN_TO, False)):
        for m in rx.finditer(text):
            seg, end = _segment(text, m.end())
            clause = " ".join(text[m.start():end].split())[:160]
            seg = re.split(r"(?i)prefer|ideally", seg)[0]
            found, us = states_in(seg), bool(_US.search(seg))
            if home in found:
                kind = "allow"
            elif found:
                kind = "unclear" if us else "narrow"
            elif _foreign(seg) and not us:
                kind = "narrow"
            elif _LIMITING.search(seg):
                kind = "unclear"
            elif us:
                kind = "us"
            elif strict:
                kind = "unclear"
            else:
                continue
            out.setdefault(kind, clause)
    return out


def _location_verdict(location: str, home: str) -> str | None:
    found, us = states_in(location), bool(_US.search(location))
    if "remote" not in location.lower():
        if _foreign(location) and not us and not found:
            return "narrow"  # the posting is remote and based in another country
        return "us" if us and not found else None
    if home in found:
        return "allow"
    if found:
        rest = _US.sub(" ", _CODES.sub(" ", _NAMES.sub(" ", location)))
        rest = re.sub(r"(?i)\b(?:remote|only|in|or|and|within)\b", " ", rest)
        if re.search(r"[A-Za-z]{2,}", rest):
            return "unclear"  # "Austin, TX (Remote)": a city, not clearly a residency limit
        return "unclear" if us else "narrow"
    if _foreign(location) and not us:
        return "narrow"
    if us and _REGIONAL.search(location):
        return "unclear"
    return "us" if us else None


def remote_eligibility(job: dict, state: str | None) -> tuple[str, str]:
    """(eligible | ineligible | unknown, reason) for a resident of `state`."""
    home = state_code(state)
    if not home:
        return "unknown", "your home state isn't a recognized US state"
    location = _clean(job.get("location"))
    text = _clean(job.get("description"))
    excluded_desc, text = _excluded(text, home)
    excluded_loc, location = _excluded(location, home)
    if excluded_desc or excluded_loc:
        return "ineligible", f"the posting excludes {STATES[home]}: '{excluded_desc or excluded_loc}'"
    rules = _restrictions(text, home)
    loc = _location_verdict(location, home)
    if "allow" in rules:
        return "eligible", f"posting allows {STATES[home]}: '{rules['allow']}'"
    if "narrow" in rules:
        return "ineligible", f"residency limited elsewhere: '{rules['narrow']}'"
    if loc == "narrow":
        return "ineligible", f"remote location is '{location}'"
    if loc == "allow" or re.search(rf"(?i:remote\s+(?:in|within)\s+(?:the\s+state\s+of\s+)?{STATES[home]})", text):
        return "eligible", f"posting names {STATES[home]}"
    if "unclear" in rules:
        return "unknown", f"residency rule needs checking: '{rules['unclear']}'"
    if "us" in rules or _US_DESC.search(text):
        return "eligible", "posting is open across the United States"
    if loc == "us":
        return "eligible", "posting is open across the United States"
    if loc == "unclear":
        return "unknown", f"location '{location}' may limit who can work remotely"
    return "unknown", "posting says remote but not which states are eligible"
