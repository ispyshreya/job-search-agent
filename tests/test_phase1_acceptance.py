"""Phase 1 acceptance: every search preference is changeable by editing YAML, never Python."""
import datetime as dt
import json

import pytest

from conftest import run_cli
from jobsearch_agent import config, discover, jobs, paths, profile as P

TEMPLATE = "it-security-south-florida"


@pytest.fixture
def me(home):
    run_cli("init", "--user", "me", "--name", "Test Person", "--template", TEMPLATE)
    return paths.profile_path("me")


def edit(path, change):
    prof = P.load(path)
    change(prof)
    P.save(prof, path)
    assert P.validate(prof) == []


def posting(**kw):
    base = {"title": "IT Support Specialist", "company": "Acme", "location": "Davie, FL", "description": "",
            "employment_type": "Full-time", "url": "https://example.com/1"}
    return {**base, **kw}


def evaluate(capsys, tmp_path, job):
    f = tmp_path / "job.json"
    f.write_text(json.dumps(job), encoding="utf-8")
    capsys.readouterr()
    run_cli("--user", "me", "evaluate", "--job-file", str(f))
    return json.loads(capsys.readouterr().out)


def shown(capsys):
    capsys.readouterr()
    run_cli("--user", "me", "config", "show", "--json")
    return {s["key"]: s for s in json.loads(capsys.readouterr().out)["settings"]}


def test_starter_profile_matches_the_spec(me):
    prof = P.load(me)
    assert P.validate(prof) == [] and prof["profile_status"] == "draft"
    assert prof["user"] == {"id": "me", "name": "Test Person", "location": {"region": "FL", "country": "US"}}
    assert "contact" not in prof["user"] and prof["background"]["facts"] == []
    assert prof["pipeline"] == {"mode": "dry-run", "max_daily_applications": 25, "enforce_employment_types": True,
                                "enforce_eligibility": True}
    ob = prof["objectives"]
    assert ob["employment_types"] == ["full_time", "contract", "contract_to_hire"]
    assert [l["name"] for l in ob["locations"]] == ["Broward", "Palm Beach", "Miami-Dade", "Remote"]
    assert ob["locations"][3]["residency"] == "FL"
    assert len(ob["title_synonyms"]) == 14


@pytest.mark.parametrize("title", [
    "Help Desk Technician I", "Service Desk Analyst", "Desktop Support Technician", "IT Specialist", "IT Technician",
    "Technical Support Representative", "Application Support Analyst", "SOC Analyst I", "Junior Security Analyst",
    "NOC Technician", "Network Support Technician", "Junior SysAdmin", "IT Operations Analyst", "IAM Analyst",
    "Access Analyst", "GRC Analyst", "IT Risk Analyst", "IT Compliance Analyst",
])
def test_every_seeded_title_matches(me, tmp_path, capsys, title):
    ev = evaluate(capsys, tmp_path, posting(title=title))
    scored = {b["criterion"]: b["score"] for b in ev["breakdown"]}
    assert ev["verdict"] != "excluded" and scored["title"] == 1.0, ev


@pytest.mark.parametrize("change,job", [
    (lambda p: p["objectives"]["locations"].append({"name": "Orlando", "priority": "primary", "region": "FL"}),
     posting(location="Orlando, FL")),
    (lambda p: p["objectives"].update(employment_types=["full_time"]), posting(employment_type="Contract")),
    (lambda p: p["pipeline"].update(enforce_employment_types=False), posting(employment_type="Part-time")),
    (lambda p: p["objectives"]["title_keywords_exclude"].append("specialist"), posting()),
    (lambda p: p["objectives"].update(companies_avoid=["Acme"]), posting()),
    (lambda p: p["evaluation"].update(recommend_threshold=10, strong_match_threshold=10), posting()),
    (lambda p: p["objectives"]["title_synonyms"].update(av=["audio visual technician"]),
     posting(title="Audio Visual Technician")),
    (lambda p: p["objectives"].update(target_titles=["Audio Visual Technician"]),
     posting(title="Audio Visual Technician")),
    (lambda p: p["objectives"]["locations"][3].update(residency="TX"), posting(location="Remote - Texas")),
    (lambda p: p["objectives"]["seniority"].update(max_years_required=8),
     posting(description="Requires 6 years of experience.")),
    (lambda p: p["objectives"].update(work_arrangements=["remote"]), posting(work_arrangement="onsite")),
    (lambda p: p["objectives"]["compensation"].update(base_min=60000),
     posting(description="Pay: $40,000 per year")),
    (lambda p: p["objectives"]["content_keywords"]["prefer"].append("printers"),
     posting(description="Fix printers.")),
    (lambda p: p["evaluation"]["criteria"][0].update(weight=20), posting(location="Boise, ID")),
    (lambda p: p["evaluation"].update(hard_filters=[{"field": "description", "op": "contains_any",
                                                     "value": ["night shift"]}]), posting(description="Night shift.")),
], ids=["locations", "employment-types", "enforce-types", "excluded-title-words", "excluded-companies", "thresholds",
        "synonyms", "target-titles", "residency", "years", "arrangements", "pay-floor", "keywords", "weights",
        "hard-filters"])
def test_editing_yaml_changes_the_evaluation(me, tmp_path, capsys, change, job):
    before = evaluate(capsys, tmp_path, job)
    edit(me, change)
    after = evaluate(capsys, tmp_path, job)
    assert (before["verdict"], before["rule_score"]) != (after["verdict"], after["rule_score"])


def test_editing_yaml_changes_search_links(me, capsys):
    def links():
        capsys.readouterr()
        run_cli("--user", "me", "search-links")
        return capsys.readouterr().out
    before = links()
    edit(me, lambda p: p["search"].update(queries=["noc technician"], job_boards=["dice"]))
    after = links()
    assert before != after and "noc technician" in after and "linkedin" not in after


def test_discover_obeys_sources_and_recency_and_reports_the_run(me, capsys, monkeypatch):
    old = (dt.date.today() - dt.timedelta(days=20)).isoformat()
    today = dt.date.today().isoformat()
    found = [
        posting(url="https://example.com/a", posted_date=today),
        posting(url="https://example.com/b", title="Senior IT Specialist", posted_date=today),
        posting(url="https://example.com/c", title="NOC Technician", location="Remote", posted_date=today),
        posting(url="https://example.com/d", title="Help Desk", posted_date=old),
    ]
    monkeypatch.setattr(discover, "fetch_source", lambda src: ([jobs.normalize(j) for j in found], None))
    edit(me, lambda p: p["search"].update(sources=[{"type": "greenhouse", "id": "mock"}]))
    run_cli("--user", "me", "profile", "approve")
    capsys.readouterr()
    run_cli("--user", "me", "discover")
    out = json.loads(capsys.readouterr().out)
    assert out["stages"] == {"seen": 4, "outside_recency_window": 1, "excluded": 1, "below_min_score": 0,
                             "duplicates": 0, "candidates": 2, "added": 0, "secondary_review": 0, "needs_description": 0}
    assert out["exclusion_reasons"] == {"title contains excluded word(s)": 1}
    assert out["llm_calls"] == 0 and out["validation_failures"] == [] and out["mode"] == "dry-run"
    question = next(q for q in out["open_questions"] if q["question"].startswith("Can FL residents"))
    assert question["count"] == 1 and "NOC Technician" in question["examples"][0]

    edit(me, lambda p: p["search"].update(recency_days=30))
    run_cli("--user", "me", "discover")
    assert json.loads(capsys.readouterr().out)["stages"]["outside_recency_window"] == 0
    edit(me, lambda p: p["search"].update(sources=[]))
    run_cli("--user", "me", "discover")
    assert json.loads(capsys.readouterr().out)["stages"]["seen"] == 0


@pytest.mark.parametrize("key,change,value", [
    ("pipeline.mode", lambda p: p["pipeline"].update(mode="assisted"), "assisted"),
    ("pipeline.max_daily_applications", lambda p: p["pipeline"].update(max_daily_applications=5), 5),
    ("evaluation.tier_cutoffs", lambda p: p["evaluation"].update(tier_cutoffs={"S": 9, "A": 8, "B": 7, "C": 6}),
     {"S": 9, "A": 8, "B": 7, "C": 6}),
])
def test_reserved_settings_are_saved_shown_and_labelled(me, capsys, key, change, value):
    edit(me, change)
    entry = shown(capsys)[key]
    assert entry["value"] == value and entry["status"] == "reserved" and "Phase" in entry["note"]


def test_defaults_apply_to_a_profile_without_the_new_keys(me, capsys):
    edit(me, lambda p: p.pop("pipeline"))
    s = shown(capsys)
    assert s["pipeline.mode"]["value"] == "dry-run"
    assert s["pipeline.max_daily_applications"]["value"] == 25
    assert s["objectives.employment_types"]["status"] == "inactive"


def test_settings_without_effect_are_labelled_inactive(me, capsys):
    s = shown(capsys)
    assert s["objectives.travel"]["status"] == "inactive"          # no travel criterion in the starter
    assert s["objectives.work_arrangements"]["status"] == "scoring"
    assert s["objectives.companies_avoid"]["status"] == "enforced"
    assert s["objectives.employment_types"]["status"] == "enforced"
    assert s["objectives.locations.residency"]["status"] == "enforced"
    assert s["objectives.locations"]["status"] == "scoring"


def test_config_show_covers_every_preference_in_the_schema():
    schema = P.schema()["properties"]
    expected = {f"{section}.{key}" for section in ("objectives", "search", "evaluation", "pipeline")
                for key in schema[section]["properties"]} - {"objectives.summary", "objectives.private_goals"}
    listed = {s["key"] for s in config.settings(P.new_skeleton("x", "X"))}
    assert expected <= listed, sorted(expected - listed)


def test_config_show_text_separates_enforced_from_reserved(me, capsys):
    capsys.readouterr()
    run_cli("--user", "me", "config", "show")
    out = capsys.readouterr().out
    assert out.index("ENFORCED NOW") < out.index("SCORING ONLY") < out.index("RESERVED") < out.index("INACTIVE")
    assert out.index("pipeline.mode") > out.index("RESERVED")


def test_config_show_reports_validation_errors(me, capsys):
    prof = P.load(me)
    prof["pipeline"]["mode"] = "automatic"
    P.save(prof, me)
    with pytest.raises(SystemExit) as stop:
        run_cli("--user", "me", "config", "show")
    assert stop.value.code == 1
    assert "automatic isn't available" in capsys.readouterr().out


def test_unknown_template_lists_the_available_ones(home):
    with pytest.raises(SystemExit, match=TEMPLATE):
        run_cli("init", "--user", "x", "--name", "X", "--template", "nope")
    assert not paths.profile_path("x").exists()


def test_template_names_cannot_escape_the_configuration_folder(home):
    with pytest.raises(SystemExit):
        run_cli("init", "--user", "x", "--name", "X", "--template", "../examples/hypothetical-profiles/construction-pm")
