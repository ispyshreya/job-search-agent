"""Load, validate, create, approve and summarize user profiles."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import jsonschema
import yaml

from . import geo, paths

REQUIRED_APPROVALS = [
    "submit_application", "send_message", "contact_person",
    "share_personal_data", "accept_offer", "make_commitment",
]
BUILTIN_CRITERIA = {"title", "content", "location", "compensation", "seniority",
                    "company", "travel", "arrangement", "industry", "requirements"}


def load(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        try:
            data = yaml.safe_load(f)
        except yaml.YAMLError as e:
            mark = getattr(e, "problem_mark", None)
            where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
            raise ValueError(f"{path} is not valid YAML{where}: {getattr(e, 'problem', e)}") from None
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a YAML mapping")
    return data


def save(profile: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".yaml.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        yaml.safe_dump(profile, f, sort_keys=False, allow_unicode=True, width=100)
    tmp.replace(path)


def schema() -> dict:
    with open(paths.SCHEMA_DIR / "user-profile.schema.json", encoding="utf-8") as f:
        return json.load(f)


def validate(profile: dict) -> list[str]:
    """Return a list of problems (empty = valid). Schema errors plus semantic checks."""
    errors = []
    validator = jsonschema.Draft202012Validator(schema())
    for err in sorted(validator.iter_errors(profile), key=lambda e: list(e.path)):
        loc = "/".join(str(p) for p in err.path) or "(root)"
        errors.append(f"{loc}: {err.message}")
    if errors:
        return errors

    bg = profile["background"]
    fact_ids = [f["id"] for f in bg.get("facts", [])]
    dupes = {i for i in fact_ids if fact_ids.count(i) > 1}
    if dupes:
        errors.append(f"background/facts: duplicate ids {sorted(dupes)}")
    for pos in bg.get("positions", []):
        for fid in pos.get("fact_ids", []):
            if fid not in fact_ids:
                errors.append(f"background/positions: '{pos['title']}' references unknown fact '{fid}'")

    named = set()
    for entry in bg.get("skill_entries", []):
        name = entry["skill"].lower()
        if name in named:
            errors.append(f"background/skill_entries: '{entry['skill']}' is recorded twice")
        named.add(name)
        if entry["verified"] and not entry.get("context"):
            errors.append(f"background/skill_entries: '{entry['skill']}' is confirmed but doesn't say where it was used")
        for fid in entry.get("evidence", []):
            if fid not in fact_ids:
                errors.append(f"background/skill_entries: '{entry['skill']}' cites unknown fact '{fid}'")

    crit = profile["evaluation"]["criteria"]
    if sum(c["weight"] for c in crit) <= 0:
        errors.append("evaluation/criteria: weights must sum to more than 0")
    for c in crit:
        if c["id"] not in BUILTIN_CRITERIA and not (c.get("positive_signals") or c.get("negative_signals")):
            errors.append(f"evaluation/criteria: custom criterion '{c['id']}' needs positive_signals or negative_signals")

    if (profile.get("pipeline") or {}).get("mode") == "automatic":
        errors.append("pipeline/mode: automatic isn't available, because docs/safety.md requires your approval for "
                      "every submission. Use dry-run or assisted.")
    cut = profile["evaluation"].get("tier_cutoffs")
    if cut and not cut["S"] > cut["A"] > cut["B"] > cut["C"]:
        errors.append("evaluation/tier_cutoffs: must decrease strictly (S > A > B > C)")
    for loc in profile["objectives"].get("locations", []):
        for key in ("region", "residency"):
            if key in loc and not geo.state_code(loc[key]):
                errors.append(f"objectives/locations: '{loc['name']}' {key} '{loc[key]}' isn't a US state")

    if profile["profile_status"] == "approved":
        blocking = [g for g in profile.get("gaps", []) if g.get("blocking")]
        if blocking:
            errors.append(f"profile is approved but has blocking gaps: {[g['field'] for g in blocking]}")
        if not profile.get("approved_at"):
            errors.append("profile is approved but approved_at is empty")
    return errors


def new_skeleton(user_id: str, name: str) -> dict:
    """A minimal draft profile the onboarding interview fills in."""
    today = dt.date.today().isoformat()
    return {
        "schema_version": 1,
        "profile_status": "draft",
        "approved_at": None,
        "user": {"id": user_id, "name": name},
        "background": {"summary": "", "years_experience": None, "education": [], "certifications": [],
                       "licenses": [], "skills": {}, "positions": [], "facts": [], "documents": []},
        "objectives": {"summary": "", "target_titles": ["TBD"], "locations": [], "work_arrangements": [],
                       "compensation": {"currency": "USD", "period": "year", "base_min": None, "base_target": None}},
        "evaluation": {
            "recommend_threshold": 6, "strong_match_threshold": 8, "hard_filters": [],
            "criteria": [
                {"id": "title", "weight": 3}, {"id": "content", "weight": 2}, {"id": "location", "weight": 3},
                {"id": "compensation", "weight": 2}, {"id": "seniority", "weight": 2},
                {"id": "arrangement", "weight": 1}, {"id": "company", "weight": 1},
            ],
            "caps": [], "adjustments": [],
        },
        "search": {"queries": [], "recency_days": 14, "sources": [], "job_boards": ["linkedin", "indeed"],
                   "frequency": "on_demand"},
        "application": {"resume": {"tailoring": "light"}, "cover_letter": {"when": "when_required"},
                        "demographic_questions": "decline",
                        "followup": {"days_after_apply": 7, "days_after_interview": 2, "max_followups": 2}},
        "permissions": {"may_fill_forms": False, "may_use_browser": True, "may_read_email": False,
                        "require_approval": list(REQUIRED_APPROVALS)},
        "automation": {"schedules": [], "notify": "only_on_change",
                       "integrations": {"email": "none", "calendar": "none", "browser": "none", "documents": "markdown"}},
        "extra_tracker_fields": [],
        "gaps": [{"field": "objectives.target_titles", "note": "Not collected yet", "blocking": True}],
        "changelog": [{"date": today, "change": "Profile created"}],
    }


def approve(path: Path) -> dict:
    prof = load(path)
    prof["profile_status"] = "approved"
    prof["approved_at"] = dt.datetime.now().isoformat(timespec="seconds")
    errors = validate(prof)
    if errors:
        raise ValueError("Cannot approve; fix these first:\n  " + "\n  ".join(errors))
    prof.setdefault("changelog", []).append({"date": dt.date.today().isoformat(), "change": "Profile approved"})
    save(prof, path)
    return prof


def mark_changed(path: Path, change: str) -> dict:
    """Record an edit. Any edit to an approved profile drops it back to draft until re-approved."""
    prof = load(path)
    prof.setdefault("changelog", []).append({"date": dt.date.today().isoformat(), "change": change})
    if prof.get("profile_status") == "approved":
        prof["profile_status"] = "draft"
        prof["approved_at"] = None
    save(prof, path)
    return prof


def from_template(name: str, user_id: str, user_name: str) -> dict:
    """A draft profile seeded from configuration/starter-<name>.yaml."""
    folder = paths.ENGINE_ROOT / "configuration"
    available = sorted(p.stem.removeprefix("starter-") for p in folder.glob("starter-*.yaml"))
    if name not in available:
        raise ValueError(f"Unknown template '{name}'. Available: {', '.join(available)}")
    prof = load(folder / f"starter-{name}.yaml")
    prof["user"].update(id=user_id, name=user_name)
    prof["changelog"] = [{"date": dt.date.today().isoformat(), "change": f"Created from the {name} starter"}]
    return prof


def _fmt_money(v, prof):
    if v is None:
        return "not set"
    comp = prof["objectives"].get("compensation", {})
    return f"{comp.get('currency', 'USD')} {v:,.0f}/{comp.get('period', 'year')}"


def summary_markdown(prof: dict) -> str:
    """Human-readable profile summary the user approves at the end of onboarding."""
    u, bg, ob, ev = prof["user"], prof["background"], prof["objectives"], prof["evaluation"]
    s, ap, perm = prof["search"], prof.get("application", {}), prof["permissions"]
    au = prof.get("automation", {})
    out = [f"# Job-search profile: {u.get('preferred_name') or u['name']}",
           f"Status: **{prof['profile_status']}**" + (f" (approved {prof['approved_at']})" if prof.get("approved_at") else ""), ""]

    out += ["## 1. Professional background", bg.get("summary") or "_missing_", ""]
    if bg.get("years_experience") is not None:
        out.append(f"- Experience: {bg['years_experience']} years")
    for e in bg.get("education", []):
        out.append(f"- Education: {e.get('degree', '')} {e.get('field', '')}, {e['institution']} "
                   f"({e.get('status', 'completed')}{', ' + str(e['year']) if e.get('year') else ''})")
    for c in bg.get("certifications", []) + bg.get("licenses", []):
        out.append(f"- Credential: {c['name']} ({c.get('status', 'active')})")
    for p in bg.get("positions", []):
        out.append(f"- {p['title']}, {p['employer']} ({p.get('start') or '?'} to {p.get('end') or 'present'})")
        if p.get("title_history"):
            out.append(f"  - formal titles: {' → '.join(p['title_history'])}")
        if p.get("resume_title"):
            out.append(f"  - shown on resumes as: {p['resume_title']} (applications use the title above)")
    facts = bg.get("facts", [])
    out.append(f"- Accomplishments ({len(facts)}). Only ✓ items are used in resumes, letters and answers; "
               "confirm or correct any marked ?:")
    for f in facts:
        out.append(f"  - {'✓' if f['verified'] else '?'} {f['text']} _(from {f['source']})_")
    if bg.get("skill_entries"):
        out.append("- Skill record (internal; levels never go on a resume):")
        for e in bg["skill_entries"]:
            where = ", ".join(e.get("context", []))
            level = e.get("level", "unrated")
            detail = ", ".join(x for x in (where, "" if level == "unrated" else level) if x)
            out.append(f"  - {e['skill']}: {detail}" if e["verified"] else f"  - {e['skill']}: not yet confirmed")
    if bg.get("do_not_claim"):
        out.append(f"- Never claim: {', '.join(bg['do_not_claim'])}")
    for c in bg.get("certifications", []) + bg.get("licenses", []) + bg.get("education", []):
        if c.get("verified") is False:
            out.append(f"  - ? credential/education not yet confirmed: {c.get('name') or c.get('institution')}")
    out.append("")

    out += ["## 2. Career objective", ob.get("summary") or "_missing_", "",
            f"- Target titles: {', '.join(ob['target_titles'])}"]
    if ob.get("target_industries"):
        out.append(f"- Industries: {', '.join(ob['target_industries'])}")
    if ob.get("seniority"):
        sen = ob["seniority"]
        out.append(f"- Seniority: {', '.join(sen.get('levels', [])) or 'any'}; postings asking up to "
                   f"{sen.get('max_years_required', '?')} yrs (+{sen.get('stretch_years', 0) or 0} stretch)")
    out.append("- Locations:" if ob.get("locations") else "- Locations: not set")
    for l in ob.get("locations", []):
        extra = []
        if l.get("aliases"):
            extra.append("also matches " + ", ".join(l["aliases"]))
        if l.get("max_commute_minutes"):
            extra.append(f"max {l['max_commute_minutes']} min commute")
        if l.get("remote_scope"):
            extra.append(f"scope {l['remote_scope']}")
        out.append(f"  - {l['name']} ({l.get('priority', 'acceptable')})" + (f": {'; '.join(extra)}" if extra else ""))
    if ob.get("relocation"):
        out.append(f"- Relocation: {'yes' if ob['relocation'].get('willing') else 'no'}"
                   + (f" ({ob['relocation']['conditions']})" if ob["relocation"].get("conditions") else ""))
    out.append(f"- Arrangements: {', '.join(ob.get('work_arrangements', [])) or 'any'}")
    comp = ob.get("compensation", {})
    out.append(f"- Pay floor: {_fmt_money(comp.get('base_min'), prof)}; target: {_fmt_money(comp.get('base_target'), prof)}")
    for o in comp.get("location_overrides", []):
        out.append(f"  - {o['location']}: floor {_fmt_money(o.get('base_min'), prof)}, target {_fmt_money(o.get('base_target'), prof)}")
    if ob.get("companies_target"):
        out.append(f"- Companies of interest: {', '.join(ob['companies_target'])}")
    if ob.get("companies_avoid"):
        out.append(f"- Companies to avoid: {', '.join(ob['companies_avoid'])}")
    if ob.get("travel"):
        out.append(f"- Travel: up to {ob['travel'].get('max_percent', '?')}% ({ob['travel'].get('preference', 'neutral')})")
    out.append("")

    out += ["## 3. Qualification framework",
            f"- Recommend at {ev.get('recommend_threshold', 6)}+/10; strong match at {ev.get('strong_match_threshold', 8)}+/10",
            "- Dealbreakers (auto-skip):"]
    implicit = []
    if ob.get("companies_avoid"):
        implicit.append("any company on the avoid list")
    if ob.get("title_keywords_exclude"):
        implicit.append(f"titles containing {', '.join(ob['title_keywords_exclude'])}")
    if ob.get("industries_avoid"):
        implicit.append(f"industries: {', '.join(ob['industries_avoid'])}")
    for r in ev.get("hard_filters", []):
        implicit.append(r.get("reason") or f"{r['field']} {r['op']} {r.get('value')}")
    out += [f"  - {x}" for x in implicit] or ["  - none"]
    total = sum(c["weight"] for c in ev["criteria"])
    out.append("- What counts, by weight:")
    for c in sorted(ev["criteria"], key=lambda c: -c["weight"]):
        out.append(f"  - {c.get('label') or c['id']}: {c['weight'] / total:.0%}" + (f" ({c['description']})" if c.get("description") else ""))
    for cap in ev.get("caps", []):
        out.append(f"- Cap: max {cap['max_score']} when {cap.get('reason') or cap['field'] + ' ' + cap['op']}")
    for adj in ev.get("adjustments", []):
        out.append(f"- Adjustment: {adj['points']:+} when {adj.get('reason') or adj['field'] + ' ' + adj['op']}")
    out.append("")

    out += ["## 4. Search strategy",
            f"- Frequency: {s.get('frequency', 'on_demand')}; look back {s.get('recency_days', '?')} days",
            f"- Queries: {', '.join(s.get('queries', [])) or 'derived from target titles'}"]
    out.append("")
    out += ["## 5. Search sources"]
    for src in s["sources"]:
        out.append(f"- {src['type']}: {src.get('name') or src.get('id') or src.get('url', '')}"
                   + ("" if src.get("enabled", True) else " (disabled)"))
    if s.get("job_boards"):
        out.append(f"- Click-through board links: {', '.join(s['job_boards'])} (never scraped)")
    out.append("")

    out += ["## 6. Application preferences"]
    r = ap.get("resume", {})
    out.append(f"- Resume: {r.get('master_path', 'not provided')}; tailoring: {r.get('tailoring', 'light')}"
               + (f"; max {r['max_pages']} page(s)" if r.get("max_pages") else ""))
    cl = ap.get("cover_letter", {})
    when = {"never": "never", "when_required": "only when the posting requires one",
            "strong_matches": "for strong matches", "always": "always"}.get(cl.get("when", "when_required"))
    out.append(f"- Cover letters: {when}" + (f", ~{cl['length_words']} words" if cl.get("length_words") else "")
               + (f", tone: {cl['tone']}" if cl.get("tone") else ""))
    ws = ap.get("writing_style", {})
    if ws:
        out.append(f"- Voice: {ws.get('voice', '')}; avoid: {', '.join(ws.get('avoid', []))}")
    if ap.get("private_topics"):
        out.append(f"- Never mention to employers: {len(ap['private_topics'])} private topic(s)")
    out.append(f"- Demographic questions: {ap.get('demographic_questions', 'decline').replace('_', ' ')}")
    for a in ap.get("standard_answers", []):
        out.append(f"- Standard answer{'' if a.get('approved') else ' (not yet approved)'}: \"{a['question']}\" → {a['answer']}")
    fu = ap.get("followup", {})
    out.append(f"- Follow up {fu.get('days_after_apply', 7)} days after applying, at most {fu.get('max_followups', 2)} times")
    out.append("")

    out += ["## 7. Automation and permissions",
            f"- Prefill forms (never submit): {'yes' if perm.get('may_fill_forms') else 'no'}; "
            f"use a browser to read pages: {'yes' if perm.get('may_use_browser') else 'no'}; "
            f"read job email (read-only): {'yes' if perm.get('may_read_email') else 'no'}",
            f"- Always asks you first: {', '.join(perm['require_approval'])}"]
    for sch in au.get("schedules", []):
        out.append(f"- Scheduled: {sch['task']} {sch.get('when', '')}" + ("" if sch.get("enabled", True) else " (off)"))
    integ = au.get("integrations", {})
    if integ:
        out.append("- Integrations: " + ", ".join(f"{k}={v}" for k, v in integ.items()))
    out.append("")

    out += ["## 8. Open gaps"]
    gaps = prof.get("gaps", [])
    out += [f"- {'BLOCKING ' if g.get('blocking') else ''}{g['field']}: {g['note']}" for g in gaps] or ["- none"]
    return "\n".join(out) + "\n"
