"""The effective search settings of a profile, labelled by whether they do anything yet.

enforced  changes what is searched, kept or excluded today
scoring   changes how jobs rank, never excludes on its own
reserved  validated and saved, but nothing reads it yet
inactive  has no effect as the profile is currently written
"""
from __future__ import annotations

DEFAULT_MODE = "dry-run"
DEFAULT_MAX_DAILY_APPLICATIONS = 25
STATUS_HEADINGS = (
    ("enforced", "ENFORCED NOW (changes what is searched, kept or excluded)"),
    ("scoring", "SCORING ONLY (changes rank, never excludes)"),
    ("reserved", "RESERVED (saved and validated, not used yet)"),
    ("inactive", "INACTIVE (no effect as written)"),
)


def settings(prof: dict) -> list[dict]:
    ob, ev, s = prof["objectives"], prof["evaluation"], prof["search"]
    pipe = prof.get("pipeline") or {}
    weighted = {c["id"] for c in ev["criteria"] if c["weight"] > 0}
    out: list[dict] = []

    def put(key, value, status, note=""):
        out.append({"key": key, "value": value, "status": status, "note": note})

    def scored(key, criterion, note=""):
        value = ob.get(key)
        if criterion not in weighted:
            put(f"objectives.{key}", value, "inactive", f"add a '{criterion}' entry to evaluation.criteria to use it")
        elif not value:
            put(f"objectives.{key}", value, "inactive", "not set")
        else:
            put(f"objectives.{key}", value, "scoring", note)

    put("objectives.title_keywords_exclude", ob.get("title_keywords_exclude", []), "enforced",
        "whole words in the title exclude the job")
    excluded_roles = ob.get("role_titles_exclude", [])
    for key, note in (("role_titles_exclude", "a title containing one is excluded"),
                      ("role_titles_keep", "titles containing one are never dropped as an excluded role")):
        put(f"objectives.{key}", ob.get(key, []), "enforced" if excluded_roles and ob.get(key) else "inactive",
            note if excluded_roles and ob.get(key) else "not set")
    comp = ob.get("compensation") or {}
    extra = {k: comp[k] for k in ("preferred_min", "strong_offer", "aspirational", "part_time_min_hourly",
                                  "contract_preferred_hourly") if comp.get(k) is not None}
    if extra:
        put("objectives.compensation.targets", extra, "reserved",
            "ranking by these arrives in Phase 3; today only base_min and base_target affect scores")
    put("objectives.companies_avoid", ob.get("companies_avoid", []), "enforced",
        "excludes any company whose name contains the text")
    put("objectives.industries_avoid", ob.get("industries_avoid", []), "enforced", "excludes postings naming them")
    types = ob.get("employment_types", [])
    if pipe.get("enforce_employment_types") and types:
        put("objectives.employment_types", types, "enforced", "stated other types are excluded; unstated are flagged")
    else:
        put("objectives.employment_types", types, "inactive", "set pipeline.enforce_employment_types: true")
    put("pipeline.enforce_employment_types", bool(pipe.get("enforce_employment_types")), "enforced",
        "switch for objectives.employment_types")
    ev = prof.get("evaluation") or {}
    floor = ev.get("min_title_match")
    put("evaluation.min_title_match", floor, "enforced" if floor is not None else "inactive",
        "titles scoring below this are never recommended" if floor is not None else "set e.g. 0.5 to stop unrelated titles being recommended")
    need = bool(ev.get("require_description"))
    put("evaluation.require_description", need, "enforced" if need else "inactive",
        "postings with no description are held for reading, never recommended blind" if need
        else "set true so postings with no description (SmartRecruiters, Workday) aren't recommended blind")
    stale = ev.get("stale_days")
    put("evaluation.stale_days", stale, "enforced" if stale else "inactive",
        "older or undated postings are listed apart from current openings" if stale
        else "set e.g. 90 so old or undated listings don't count as current openings")
    put("search.read_posting_details", bool((prof.get("search") or {}).get("read_posting_details")),
        "enforced" if (prof.get("search") or {}).get("read_posting_details") else "inactive",
        "reads public detail pages for postings that could matter (capped per run)")
    put("evaluation.fresh_days", ev.get("fresh_days", 2), "enforced", "newer postings rank first within a tier")
    put("evaluation.analysis_model", ev.get("analysis_model", "claude-code"), "enforced",
        "part of the requirement-analysis cache key")
    put("pipeline.enforce_eligibility", bool(pipe.get("enforce_eligibility")), "enforced",
        "excludes confirmed misses (clearance, citizenship, license, certification, location); unknowns are questions")

    locations = ob.get("locations", [])
    residency = next((l["residency"] for l in locations if l["name"].lower() == "remote" and l.get("residency")), None)
    if residency:
        put("objectives.locations.residency", residency, "enforced",
            "remote jobs closed to this state are excluded; unclear ones are flagged")
    else:
        put("objectives.locations.residency", None, "inactive", "add residency to the Remote location")
    scored("locations", "location", "jobs outside these areas score low; enforce_eligibility excludes onsite jobs in other states")
    scored("target_titles", "title")
    scored("title_synonyms", "title", "also used for search links when search.queries is empty")
    scored("work_arrangements", "arrangement")
    scored("seniority", "seniority")
    scored("compensation", "compensation")
    scored("content_keywords", "content")
    scored("target_industries", "industry")
    scored("companies_target", "company")
    scored("company_size_preference", "company")
    scored("travel", "travel")
    scored("relocation", "location")

    put("search.sources", s.get("sources", []), "enforced", "boards read by `jsa discover`")
    put("search.recency_days", s.get("recency_days"), "enforced", "`jsa discover` skips older postings")
    put("search.queries", s.get("queries", []), "enforced", "`jsa search-links`; empty = titles plus synonym families")
    put("search.job_boards", s.get("job_boards", []), "enforced", "`jsa search-links` (links you open yourself)")
    put("search.frequency", s.get("frequency", "on_demand"), "reserved",
        "the engine doesn't schedule anything; unattended runs are checked in a later Phase before use")

    put("search.use_company_registry", bool(s.get("use_company_registry")), "enforced",
        "`jsa discover` records employers and also reads their public boards")
    mail = s.get("email_alerts") or {}
    reading = bool(mail.get("enabled") and prof["permissions"].get("may_read_email"))
    put("search.email_alerts", {"enabled": bool(mail.get("enabled"))}, "enforced" if reading else "inactive",
        "`jsa email fetch` reads job alerts, read-only" if reading
        else "off: needs enabled: true here and permissions.may_read_email: true")
    put("evaluation.recommend_threshold", ev.get("recommend_threshold", 6), "enforced",
        "`jsa discover --add` tracks jobs at or above it")
    put("evaluation.strong_match_threshold", ev.get("strong_match_threshold", 8), "enforced", "sets the 'strong' verdict")
    put("evaluation.hard_filters", ev.get("hard_filters", []), "enforced", "each rule excludes matching jobs")
    put("evaluation.criteria", [{"id": c["id"], "weight": c["weight"]} for c in ev["criteria"]], "scoring")
    for key in ("caps", "adjustments"):
        put(f"evaluation.{key}", ev.get(key, []), "scoring" if ev.get(key) else "inactive", "" if ev.get(key) else "not set")

    put("evaluation.tier_cutoffs", ev.get("tier_cutoffs"), "reserved", "tiers S-D arrive in Phase 3")
    put("pipeline.mode", pipe.get("mode", DEFAULT_MODE), "reserved",
        "enforced in Phase 5; no current command submits or uploads anything")
    put("pipeline.max_daily_applications", pipe.get("max_daily_applications", DEFAULT_MAX_DAILY_APPLICATIONS),
        "reserved", "enforced in Phase 5")
    return out


def _format(value) -> str:
    if value is None or value == [] or value == {}:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        if all(isinstance(v, str) for v in value):
            return ", ".join(value)
        return "; ".join(_format(v) for v in value)
    if isinstance(value, dict):
        if "name" in value:  # a location
            bits = [str(value[k]) for k in ("priority", "region") if value.get(k)]
            if value.get("residency"):
                bits.append(f"residency {value['residency']}")
            if value.get("aliases"):
                bits.append(f"{len(value['aliases'])} other names")
            return value["name"] + (f" ({', '.join(bits)})" if bits else "")
        if value and all(isinstance(v, list) for v in value.values()) and "prefer" not in value:
            return f"{len(value)} groups: {', '.join(value)}"
        return ", ".join(f"{k}={_format(v)}" for k, v in value.items())
    return str(value)


def render(prof: dict) -> str:
    entries = settings(prof)
    lines = [f"Settings for user {prof['user']['id']} (profile: {prof['profile_status']})"]
    for status, heading in STATUS_HEADINGS:
        rows = [e for e in entries if e["status"] == status]
        lines += ["", heading]
        if not rows:
            lines.append("  none")
        for e in rows:
            lines.append(f"  {e['key']} = {_format(e['value'])}")
            if e["note"]:
                lines.append(f"      {e['note']}")
    return "\n".join(lines) + "\n"
