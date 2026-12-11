"""Deterministic, explainable job scoring driven entirely by the user profile.

Pipeline: hard filters -> weighted criteria (each 0..1) -> adjustments -> caps.
Unknown data scores a neutral 0.5 and is listed in `unknowns` so Claude (or the
user) can check it. This baseline is a "rule score"; Claude records its own
judgement separately as the fit score.
"""
from __future__ import annotations

import re

from . import eligibility, employment, geo, requirements, signals

STOP = {"and", "or", "of", "the", "a", "an", "for", "to", "in", "at", "with", "&", "-", "/", "i", "ii", "iii"}
LEVEL_WORDS = [
    ("executive", r"\b(chief|ceo|cfo|coo|cto|cmo|president|evp|svp)\b"),
    ("vp", r"\b(vp|vice president)\b"),
    ("director", r"\b(director|head of)\b"),
    ("manager", r"\bmanager\b"),
    ("lead", r"\b(lead|principal|staff)\b"),
    ("senior", r"\b(senior|sr\.?)\b"),
    ("intern", r"\b(intern|internship|co-op)\b"),
    ("entry", r"\b(junior|jr\.?|entry[- ]level|graduate|new grad|trainee|apprentice|assistant)\b"),
    ("associate", r"\bassociate\b"),
]
SIZE_WORDS = {"startup": "startup", "small": "small", "mid": "mid", "large": "large", "enterprise": "enterprise"}


def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9+#]+", (s or "").lower()) if t not in STOP}


def _has(text: str, phrase: str) -> bool:
    p = phrase.lower().strip()
    if not p:
        return False
    if re.fullmatch(r"[a-z0-9 ]+", p):
        return re.search(r"\b" + re.escape(p) + r"\b", text) is not None
    return p in text


def _hits(text: str, phrases) -> list[str]:
    t = (text or "").lower()
    return [p for p in phrases or [] if _has(t, p)]


def _get(job: dict, field: str):
    if field in job:
        return job[field]
    return (job.get("extra") or {}).get(field)


def rule_matches(rule: dict, job: dict) -> bool:
    """True when the job meets the rule's condition. Missing data never matches (except op=missing)."""
    val, op, target = _get(job, rule["field"]), rule["op"], rule.get("value")
    if op == "missing":
        return val in (None, "", [])
    if val in (None, ""):
        return False
    if op in ("contains_any", "not_contains_any"):
        hit = bool(_hits(str(val), target if isinstance(target, list) else [target]))
        return hit if op == "contains_any" else not hit
    if op == "equals":
        return str(val).lower() == str(target).lower()
    if op in ("in", "not_in"):
        inside = str(val).lower() in [str(x).lower() for x in target]
        return inside if op == "in" else not inside
    try:
        v, t = float(val), float(target)
    except (TypeError, ValueError):
        return False
    return {"lt": v < t, "lte": v <= t, "gt": v > t, "gte": v >= t}[op]


def _rule_text(rule: dict) -> str:
    return rule.get("reason") or f"{rule['field']} {rule['op']} {rule.get('value')}"


# ---- built-in criteria: each returns (score 0..1 or None for unknown, explanation) ----

def _norm_phrase(s: str) -> str:
    s = (s or "").lower().replace("&", " and ")
    s = re.sub(r"\bjr\b", "junior", re.sub(r"\bsr\b", "senior", s))
    return " " + " ".join(re.findall(r"[a-z0-9+#]+", s)) + " "


def excluded_roles(title: str, objectives: dict) -> list[str]:
    """Phrases from role_titles_exclude found in a title, unless it also names IT work to keep."""
    t = _norm_phrase(title)
    if any(_norm_phrase(k) in t for k in objectives.get("role_titles_keep") or []):
        return []
    return [p for p in objectives.get("role_titles_exclude") or [] if _norm_phrase(p) in t]


# Words that make a title a different job level. "II" and "2" are a step up; the rest are well above entry level.
_SENIOR = {"senior", "lead", "principal", "staff", "manager", "director", "head", "vp", "vice", "president", "chief",
           "architect", "supervisor", "iii", "iv", "v", "vi", "3", "4"}
_STEP_UP = {"ii", "2"}
# Words that say what kind of worker, not which field. A title made only of these tells us nothing.
_NEUTRAL = {"entry", "level", "junior", "jr", "associate", "tier", "1", "i", "remote", "hybrid", "onsite", "it", "full",
            "time", "part", "contract", "temporary", "new", "grad", "graduate"}
_GENERIC = {"analyst", "specialist", "technician", "associate", "coordinator", "representative", "administrator",
            "engineer", "support", "assistant", "consultant", "agent", "officer", "clerk", "tech", "of", "the", "and"}


def _words(text: str) -> list[str]:
    return _norm_phrase(text).split()


def _find(words: list[str], phrase: list[str]) -> int | None:
    for i in range(len(words) - len(phrase) + 1):
        if words[i:i + len(phrase)] == phrase:
            return i
    return None


def c_title(job, prof):
    """1.0 only when a target title or synonym appears whole, as words, with no other job level in the title."""
    title = job.get("title", "")
    words = _words(re.split(r"\s[-–—|]\s|[,(|/:]", title)[0]) or _words(title)  # before any "- Miami" tail
    phrases = [(t, None) for t in prof["objectives"]["target_titles"]]
    for family, items in (prof["objectives"].get("title_synonyms") or {}).items():
        phrases += [(p, family) for p in items]
    best, why = 0.0, "title doesn't resemble any target title"
    for phrase, family in phrases:
        target = _words(phrase)
        at = _find(words, target) if target else None
        if at is None:
            continue
        extras = words[:at] + words[at + len(target):]
        label = f"'{phrase}'" + (f" ({family.replace('_', ' ')})" if family else "")
        found = {w for w in extras if w in _SENIOR}
        if found:
            score, note = 0.3, f"title names a more senior level ({', '.join(sorted(found))}) than {label}"
        elif any(w in _STEP_UP for w in extras):
            score, note = 0.6, f"title is a second level of {label}"
        elif [w for w in extras if w not in _NEUTRAL | _GENERIC]:
            score, note = 0.6, f"title adds other words to {label}: {' '.join(extras)}"
        else:
            score, note = 1.0, f"title matches {'target ' if family is None else ''}{label}"
        if score > best:
            best, why = score, note
    if best:
        return best, why
    # no whole phrase: compare words, but generic words alone never make a match
    mine = set(_tokens(title))
    for target in prof["objectives"]["target_titles"]:
        want = set(_tokens(target))
        if not want:
            continue
        overlap = len(want & mine) / len(want)
        if not (want - _GENERIC) & mine:
            overlap = min(overlap, 0.3)
        if mine & _SENIOR or set(words) & _SENIOR:
            overlap = min(overlap, 0.3)
        overlap = min(overlap, 0.7)
        if overlap > best:
            best, why = round(overlap, 2), f"title partially matches '{target}' ({overlap:.0%} of its words)"
    return best, why


def c_content(job, prof):
    kw = prof["objectives"].get("content_keywords", {})
    text = f"{job.get('title', '')} {job.get('description', '')}"
    if not job.get("description"):
        return None, "no description to judge the work"
    pos, neg = _hits(text, kw.get("prefer")), _hits(text, kw.get("avoid"))
    if not kw.get("prefer") and not kw.get("avoid"):
        return None, "no content keywords configured"
    score = max(0.0, min(1.0, 0.4 + 0.15 * min(len(pos), 4) - 0.2 * min(len(neg), 3)))
    parts = []
    if pos:
        parts.append(f"wanted work: {', '.join(pos[:8])}")
    if neg:
        parts.append(f"unwanted work: {', '.join(neg[:3])}")
    return score, "; ".join(parts) or "no preferred-work keywords found"


def _is_remote(job) -> bool:
    return job.get("work_arrangement") == "remote" or "remote" in (job.get("location") or "").lower()


def remote_check(job, prof) -> tuple[str, str, str] | None:
    """(state, status, reason) when the job is remote and the profile asks for a residency check."""
    for loc in prof["objectives"].get("locations", []):
        if loc["name"].lower() == "remote" and loc.get("residency") and _is_remote(job):
            return (geo.state_code(loc["residency"]) or loc["residency"],
                    *geo.remote_eligibility(job, loc["residency"]))
    return None


def _location_hit(job, loc):
    jl = (job.get("location") or "").lower()
    names = [loc["name"]] + loc.get("aliases", [])
    if loc["name"].lower() == "remote":
        if not _is_remote(job):
            return False
        return not loc.get("residency") or geo.remote_eligibility(job, loc["residency"])[0] == "eligible"
    if loc.get("region"):
        return any(geo.mentions_place(job.get("location"), n, loc["region"]) for n in names)
    return any(n.lower() in jl for n in names if n)


def geo_class(job, prof) -> dict:
    """Where the posting sits relative to the candidate, separate from how well it fits.

    local | us_remote | fl_relocation | us_relocation | international | ambiguous, plus `in_scope`:
    whether the profile allows considering it. Out-of-state is in scope only when relocating is allowed, and
    other countries only when `relocation.international` is also set.
    """
    ob = prof["objectives"]
    reloc = ob.get("relocation") or {}
    locs = ob.get("locations") or []
    where = job.get("location") or ""
    homes = {geo.state_code(l.get("region")) for l in locs} - {None}
    clean = geo._clean(where)
    states = geo.states_in(clean)
    us = bool(geo._US.search(clean))

    def out(cls, why):
        scope = {"local": True, "us_remote": True, "ambiguous": True, "fl_relocation": True,
                 "us_relocation": bool(reloc.get("willing")),
                 "international": bool(reloc.get("willing") and reloc.get("international"))}[cls]
        return {"class": cls, "in_scope": scope, "why": why}

    if geo._foreign(clean) and not us and not states:
        return out("international", f"outside the United States ({where})")
    if _is_remote(job):
        check = remote_check(job, prof)
        if check is None:
            return out("us_remote", "remote")
        if check[1] == "eligible":
            return out("us_remote", f"remote, open to {check[0]} residents")
        if check[1] == "ineligible":
            return out("us_relocation", f"remote but residency elsewhere: {check[2]}")
        return out("ambiguous", f"remote; residency rule unclear: {check[2]}")
    if any(_location_hit(job, l) for l in locs if l["name"].lower() != "remote"):
        return out("local", f"in {where}")
    if states and homes & set(states):
        return out("fl_relocation", f"in-state but outside your commuting areas ({where})")
    if states:
        return out("us_relocation", f"out of state ({where})")
    return out("ambiguous", "location not stated" if not where else f"can't place '{where}'")


def c_location(job, prof):
    locs = prof["objectives"].get("locations", [])
    if not locs:
        return None, "no locations configured"
    if not job.get("location") and job.get("work_arrangement") in (None, "unknown"):
        return None, "location not stated"
    weights = {"primary": 1.0, "secondary": 0.75, "acceptable": 0.5}
    best = None
    for loc in locs:
        if _location_hit(job, loc):
            w = weights.get(loc.get("priority", "acceptable"), 0.5)
            if best is None or w > best[0]:
                best = (w, loc["name"])
    check = remote_check(job, prof)
    if not best and check and check[1] == "unknown":
        return None, f"remote, but eligibility for {check[0]} residents isn't confirmed"
    if best:
        return best[0], f"in {best[1]} ({'primary' if best[0] == 1 else 'secondary' if best[0] == .75 else 'acceptable'} area)"
    reloc = prof["objectives"].get("relocation", {})
    if reloc.get("willing"):
        if geo_class(job, prof)["class"] == "international" and not reloc.get("international"):
            return 0.0, f"outside the United States ({job.get('location')})"
        return 0.25, f"outside target areas ({job.get('location')}); would need relocation"
    return 0.0, f"outside target areas ({job.get('location')})"


def _annual(v, period):
    if v is None:
        return None
    mult = {"hour": 2080, "day": 260, "month": 12}.get((period or "year"), 1)
    return v * mult


def c_compensation(job, prof):
    comp = prof["objectives"].get("compensation", {})
    floor, target = comp.get("base_min"), comp.get("base_target")
    for o in comp.get("location_overrides", []):
        if o["location"].lower() in (job.get("location") or "").lower():
            floor, target = o.get("base_min", floor), o.get("base_target", target)
            break
    if floor is None and target is None:
        return None, "no pay floor configured"
    want_period = comp.get("period", "year")
    hi = job.get("pay_max") if job.get("pay_max") is not None else job.get("pay_min")
    if hi is None:
        return None, "pay not posted"
    hi_a = _annual(hi, job.get("pay_period"))
    floor_a, target_a = _annual(floor, want_period), _annual(target, want_period)
    if floor_a is not None and hi_a < floor_a:
        return 0.0, f"top of posted pay ({hi:,.0f}) is below your floor"
    if target_a is None or hi_a >= target_a:
        return 1.0, f"posted pay reaches your target ({job.get('pay_text') or f'{hi:,.0f}'})"
    lo = floor_a if floor_a is not None else 0
    frac = (hi_a - lo) / (target_a - lo) if target_a > lo else 1
    return round(0.5 + 0.5 * frac, 2), "posted pay clears the floor but is under target"


def _detect_level(title):
    t = (title or "").lower()
    for level, rx in LEVEL_WORDS:
        if re.search(rx, t):
            return level
    return None


def c_seniority(job, prof):
    sen = prof["objectives"].get("seniority", {})
    if not sen:
        return None, "no seniority preferences"
    notes, scores = [], []
    yrs = job.get("years_required")
    mx, stretch, mn = sen.get("max_years_required"), sen.get("stretch_years") or 0, sen.get("min_years_required")
    if yrs is not None and mx is not None:
        if yrs <= mx:
            scores.append(1.0); notes.append(f"asks {yrs:g} yrs (within your range)")
        elif yrs <= mx + stretch:
            scores.append(0.5); notes.append(f"asks {yrs:g} yrs (stretch)")
        else:
            scores.append(round(max(0.1, 0.4 - 0.1 * (yrs - mx - stretch)), 2))  # a penalty, never zero
            notes.append(f"asks {yrs:g} yrs (too senior)")
    if yrs is not None and mn is not None and yrs < mn:
        scores.append(0.3); notes.append(f"asks only {yrs:g} yrs (likely too junior)")
    lvl = _detect_level(job.get("title"))
    if lvl and sen.get("levels"):
        ok = lvl in sen["levels"]
        scores.append(1.0 if ok else 0.2)
        notes.append(f"title reads as {lvl}-level" + ("" if ok else " (not a level you're targeting)"))
    if not scores:
        return None, "years required not stated"
    return min(scores), "; ".join(notes)


def c_company(job, prof):
    ob = prof["objectives"]
    name = (job.get("company") or "").lower()
    if any(c.lower() in name for c in ob.get("companies_target", []) if c):
        return 1.0, "on your target-company list"
    pref = ob.get("company_size_preference", [])
    size = (job.get("company_size") or "").lower()
    if pref and "any" not in pref and size:
        hit = any(p in size for p in pref)
        return (0.8, f"company size '{size}' matches preference") if hit else (0.3, f"company size '{size}' isn't preferred")
    return None, "no company signal"


def c_travel(job, prof):
    tr = prof["objectives"].get("travel", {})
    pct = job.get("travel_percent")
    if not tr:
        return None, "no travel preference"
    if pct is None:
        return None, "travel not stated"
    mx, pref = tr.get("max_percent"), tr.get("preference", "neutral")
    if mx is not None and pct > mx:
        return 0.0, f"{pct:g}% travel exceeds your max {mx:g}%"
    if pref == "seek":
        return min(1.0, 0.4 + pct / 100), f"{pct:g}% travel (you want travel)"
    if pref == "avoid":
        return max(0.0, 1 - pct / 50), f"{pct:g}% travel (you prefer little)"
    return 1.0, f"{pct:g}% travel is acceptable"


def c_arrangement(job, prof):
    want = prof["objectives"].get("work_arrangements", [])
    arr = job.get("work_arrangement") or "unknown"
    if not want:
        return None, "no arrangement preference"
    if arr == "unknown":
        return None, "remote/onsite not stated"
    return (1.0, f"{arr} matches") if arr in want else (0.0, f"{arr} isn't an arrangement you accept")


def c_industry(job, prof):
    ob = prof["objectives"]
    text = f"{job.get('company', '')} {job.get('title', '')} {job.get('description', '')}"
    bad = _hits(text, ob.get("industries_avoid"))
    if bad:
        return 0.0, f"industry you avoid: {', '.join(bad)}"
    good = _hits(text, ob.get("target_industries"))
    if good:
        return 1.0, f"target industry: {', '.join(good[:3])}"
    return None, "industry unclear"


def c_custom(job, prof, crit):
    text = f"{job.get('title', '')} {job.get('company', '')} {job.get('location', '')} {job.get('description', '')}"
    pos, neg = _hits(text, crit.get("positive_signals")), _hits(text, crit.get("negative_signals"))
    if not pos and not neg:
        return None, "no signals found"
    score = max(0.0, min(1.0, 0.5 + 0.25 * len(pos) - 0.3 * len(neg)))
    bits = ([f"+ {', '.join(pos[:3])}"] if pos else []) + ([f"- {', '.join(neg[:3])}"] if neg else [])
    return score, " ".join(bits)


BUILTINS = {"title": c_title, "content": c_content, "location": c_location, "compensation": c_compensation,
            "seniority": c_seniority, "company": c_company, "travel": c_travel, "arrangement": c_arrangement,
            "industry": c_industry}


def _with_derived(job: dict) -> dict:
    """Add period-normalized pay fields so rules can compare hourly and annual postings safely."""
    j = dict(job)
    for side in ("min", "max"):
        v = job.get(f"pay_{side}")
        annual = _annual(v, job.get("pay_period"))
        j[f"pay_{side}_annual"] = annual
        j[f"pay_{side}_hourly"] = None if annual is None else round(annual / 2080, 2)
    return j


def evaluate(job: dict, prof: dict, analysis: dict | None = None) -> dict:
    """`analysis` is a cached LLM reading of the requirements (see analysis.py); it replaces the rules' reading."""
    ob, ev = prof["objectives"], prof["evaluation"]
    job = _with_derived(job)
    excluded = []
    company = (job.get("company") or "").lower()
    for c in ob.get("companies_avoid", []):
        if c and c.lower() in company:
            excluded.append(f"company on your avoid list ({c})")
    bad_title = _hits(job.get("title", ""), ob.get("title_keywords_exclude"))
    if bad_title:
        excluded.append(f"title contains excluded word(s): {', '.join(bad_title)}")
    roles = excluded_roles(job.get("title", ""), ob)
    if roles:
        excluded.append(f"title is an excluded role: {', '.join(roles)}")
    bad_industry = _hits(f"{job.get('company', '')} {job.get('title', '')} {job.get('description', '')}",
                         ob.get("industries_avoid"))
    if bad_industry:
        excluded.append(f"industry you avoid: {', '.join(bad_industry)}")
    wanted = ob.get("employment_types") or []
    enforce_types = bool(wanted) and (prof.get("pipeline") or {}).get("enforce_employment_types", False)
    types = employment.classify(job) if enforce_types else set()
    if types and not types & set(wanted):
        excluded.append(f"employment type not accepted: {', '.join(sorted(types))}")
    check = remote_check(job, prof)
    if check and any(_location_hit(job, l) for l in ob.get("locations", []) if l["name"].lower() != "remote"):
        check = None  # also in a local area, so remote residency rules don't decide it
    if check and check[1] == "ineligible":
        excluded.append(f"remote role not open to {check[0]} residents: {check[2]}")
    for rule in ev.get("hard_filters", []):
        if rule_matches(rule, job):
            excluded.append(_rule_text(rule))

    qualify = eligibility.check(job, prof)
    if (prof.get("pipeline") or {}).get("enforce_eligibility"):
        excluded += [f"not eligible: {f}" for f in qualify["failures"]
                     if not (f.startswith("remote role") and any(x.startswith("remote role") for x in excluded))]

    breakdown, unknowns, total_w, acc = [], [], 0.0, 0.0
    match = analysis or requirements.assess(job, prof)
    for crit in ev["criteria"]:
        fn = BUILTINS.get(crit["id"])
        if crit["id"] == "requirements":
            score = match["score"]
            met = sum(r["status"] == "strong" for r in match["requirements"] if r["kind"] == "required")
            total = sum(r["kind"] == "required" for r in match["requirements"])
            why = f"{met} of {total} stated requirements met professionally" if total else "no requirement recognized"
        else:
            score, why = fn(job, prof) if fn else c_custom(job, prof, crit)
        label = crit.get("label") or crit["id"]
        w = crit["weight"]
        if score is None:
            unknowns.append(f"{label}: {why}")
            score_used = 0.5
        else:
            score_used = score
        total_w += w
        acc += w * score_used
        breakdown.append({"criterion": label, "weight": w, "score": None if score is None else round(score, 2), "why": why})

    # Facts the profile cares about but the posting doesn't state, even when no criterion scores them.
    unknown_text = " ".join(unknowns).lower()
    checks = [
        ("pay", ob.get("compensation", {}).get("base_min") is not None and job.get("pay_max") is None and job.get("pay_min") is None,
         "pay: not posted"),
        ("years", bool(ob.get("seniority")) and job.get("years_required") is None, "years required: not stated"),
        ("remote", set(ob.get("work_arrangements") or ["remote", "hybrid", "onsite"]) != {"remote", "hybrid", "onsite"}
         and job.get("work_arrangement") in (None, "unknown"), "remote/onsite: not stated"),
        ("travel", (ob.get("travel") or {}).get("max_percent") is not None and job.get("travel_percent") is None,
         "travel: not stated"),
    ]
    for key, missing, text in checks:
        if missing and key not in unknown_text:
            unknowns.append(text)

    if enforce_types and not types:
        unknowns.append("employment type: not stated in the posting")
    if check and check[1] == "unknown":
        unknowns.append(f"remote eligibility ({check[0]}): {check[2]}")

    raw = 10 * acc / total_w if total_w else 0.0
    weighted = raw
    notes = []
    for adj in ev.get("adjustments", []):
        if rule_matches(adj, job):
            raw += adj["points"]
            notes.append(f"{adj['points']:+g}: {_rule_text(adj)}")
    floor = ev.get("min_title_match")
    secondary = False
    qualifying = not excluded and raw >= ev.get("recommend_threshold", 6)
    if floor is not None and c_title(job, prof)[0] < floor:
        limit = round(ev.get("recommend_threshold", 6) - 0.1, 1)
        if raw > limit:
            secondary = qualifying  # kept for a second look
            raw = limit
            notes.append(f"capped at {limit:g}: title doesn't resemble your targets closely enough (minimum {floor:g})")
    needs_description = False
    if ev.get("require_description") and not (job.get("description") or "").strip():
        limit = round(ev.get("recommend_threshold", 6) - 0.1, 1)
        if raw > limit:
            needs_description = qualifying and not secondary
            raw = limit
            notes.append(f"capped at {limit:g}: no description to read; open the posting before deciding")
    for cap in ev.get("caps", []):
        if rule_matches(cap, job) and raw > cap["max_score"]:
            raw = cap["max_score"]
            notes.append(f"capped at {cap['max_score']:g}: {_rule_text(cap)}")
    if raw > 10:
        notes.append(f"clipped from {raw:.1f} to the 10-point maximum")
    score = float(round(max(0.0, min(10.0, float(raw))), 1))

    if excluded:
        verdict = "excluded"
    elif score >= ev.get("strong_match_threshold", 8):
        verdict = "strong"
    elif score >= ev.get("recommend_threshold", 6):
        verdict = "recommend"
    else:
        verdict = "weak"
    return {"title": job.get("title"), "company": job.get("company"), "url": job.get("url"),
            "rule_score": score, "weighted_score": round(weighted, 2), "verdict": verdict, "excluded_because": excluded,
            "geography": geo_class(job, prof), "open_status": signals.open_status(job, prof), "secondary_review": secondary, "needs_description": needs_description,
            "breakdown": breakdown, "adjustments_and_caps": notes, "unknowns": unknowns,
            "eligibility": qualify, "competitiveness": match, "friction": signals.friction(job),
            "tier": signals.tier(score, verdict, prof, signals.friction(job)["level"]),
            "fresh": signals.is_fresh(job, prof), "credibility": signals.credibility(job),
            "verified": bool(job.get("verified"))}
