"""Where a posting sits relative to the candidate (local, remote, relocation, international) and language
requirements. Synthetic data only."""
import json

import pytest

from conftest import ROOT, run_cli
from jobsearch_agent import discover, jobs, paths, profile as P
from jobsearch_agent.eligibility import check
from jobsearch_agent.evaluate import evaluate, geo_class


@pytest.fixture
def prof():
    p = P.load(ROOT / "configuration" / "starter-it-security-south-florida.yaml")
    p["objectives"]["locations"][-1:] = [{"name": "Remote", "priority": "primary", "residency": "FL", "remote_scope": "US"}]
    return p


def job(location, title="Help Desk Technician", description="Requirements\n- Communication skills", **kw):
    return jobs.normalize({"title": title, "company": "Acme", "location": location, "description": description, **kw})


@pytest.mark.parametrize("location,arrangement,expected", [
    ("Davie, FL", "onsite", "local"),
    ("Remote - United States", "remote", "us_remote"),
    ("Remote, Texas only", "remote", "us_relocation"),
    ("Orlando, FL", "onsite", "fl_relocation"),
    ("Austin, TX", "onsite", "us_relocation"),
    ("Tokyo, Japan", "onsite", "international"),
    ("Remote, Germany", "remote", "international"),
    ("Sao Paulo, Brazil (Hybrid)", "hybrid", "international"),
    ("", "unknown", "ambiguous"),
])
def test_geography_classes(prof, location, arrangement, expected):
    assert geo_class(job(location, work_arrangement=arrangement), prof)["class"] == expected


def test_a_remote_role_with_unclear_residency_needs_investigation(prof):
    r = geo_class(job("Remote, US Central Time", work_arrangement="remote"), prof)
    assert r["class"] == "ambiguous" and r["why"]


def test_international_is_out_of_scope_unless_enabled(prof):
    tokyo = job("Tokyo, Japan")
    assert geo_class(tokyo, prof)["in_scope"] is False
    prof["objectives"]["relocation"] = {"willing": True}
    assert geo_class(tokyo, prof)["in_scope"] is False
    prof["objectives"]["relocation"]["international"] = True
    assert geo_class(tokyo, prof)["in_scope"] is True


def test_out_of_state_is_in_scope_only_when_relocating(prof):
    austin = job("Austin, TX")
    assert geo_class(austin, prof)["in_scope"] is False
    prof["objectives"]["relocation"] = {"willing": True, "conditions": "for the right position"}
    assert geo_class(austin, prof)["in_scope"] is True


# ---- relocation willingness never opens the door to other countries ----

def test_willing_to_relocate_still_fails_a_foreign_posting(prof):
    prof["objectives"]["relocation"] = {"willing": True}
    assert check(job("Tokyo, Japan"), prof)["status"] == "fail"
    assert check(job("Austin, TX"), prof)["status"] == "pass"
    prof["objectives"]["relocation"]["international"] = True
    assert check(job("Tokyo, Japan"), prof)["status"] == "pass"


def test_a_foreign_posting_scores_nothing_for_location_even_when_relocating(prof):
    prof["objectives"]["relocation"] = {"willing": True}
    prof["evaluation"]["criteria"] = [{"id": "location", "weight": 1}]
    assert evaluate(job("Tokyo, Japan"), prof)["rule_score"] == 0
    assert evaluate(job("Austin, TX"), prof)["rule_score"] > 0


# ---- languages ----

def with_languages(prof, *entries):
    prof["background"]["languages"] = list(entries)
    return prof


@pytest.mark.parametrize("title,description", [
    ("L1 Support Engineer (Spanish-Speaking)", ""),
    ("Support Engineer", "Requirements\n- Fluent in Japanese and English"),
    ("Bilingual (Spanish) Help Desk Technician", ""),
])
def test_an_unrecorded_language_is_a_question_not_a_pass(prof, title, description):
    r = check(job("Remote, US", title=title, description=description), with_languages(prof))
    assert r["status"] == "unknown" and any("speak" in q.lower() for q in r["questions"])


def test_a_recorded_professional_language_passes(prof):
    p = with_languages(prof, {"language": "Spanish", "proficiency": "professional"})
    assert check(job("Davie, FL", title="Help Desk (Spanish-Speaking)"), p)["status"] == "pass"


def test_a_basic_level_does_not_meet_a_required_language(prof):
    p = with_languages(prof, {"language": "Spanish", "proficiency": "basic"})
    r = check(job("Davie, FL", title="Help Desk (Spanish-Speaking)"), p)
    assert r["status"] == "fail" and any("Spanish" in f for f in r["failures"])


def test_english_alone_is_not_a_language_requirement(prof):
    assert check(job("Davie, FL", description="Requirements\n- Excellent English communication"),
                 with_languages(prof))["status"] == "pass"


def test_nothing_is_checked_when_languages_were_never_recorded(prof):
    assert "languages" not in prof["background"]
    assert check(job("Davie, FL", title="Help Desk (Spanish-Speaking)"), prof)["status"] == "pass"


# ---- the report keeps relocation and out-of-scope postings off the local shortlist ----

def test_discover_separates_the_geography_groups(home, monkeypatch, capsys):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    path = paths.profile_path("me")
    p = P.load(path)
    p["objectives"]["relocation"] = {"willing": True, "conditions": "for the right position"}
    p["pipeline"]["enforce_eligibility"] = False  # nothing is dropped; the report only groups
    p["search"]["sources"] = [{"type": "greenhouse", "id": "a"}]
    P.save(p, path)
    run_cli("--user", "me", "profile", "approve")
    monkeypatch.setattr(discover, "fetch_source", lambda s: ([
        job("Davie, FL", url="https://x.example/1", work_arrangement="onsite"),
        job("Austin, TX", url="https://x.example/2", work_arrangement="onsite", title="IT Support Specialist"),
        job("Tokyo, Japan", url="https://x.example/3", work_arrangement="onsite", title="Service Desk Analyst"),
        job("", url="https://x.example/4", title="Desktop Support Technician")], None))
    capsys.readouterr()
    run_cli("--user", "me", "discover", "--days", "0")
    out = json.loads(capsys.readouterr().out)
    assert [t["location"] for t in out["top"]] == ["Davie, FL"]
    assert [t["location"] for t in out["relocation"]] == ["Austin, TX"]
    assert [t["title"] for t in out["to_investigate"]] == ["Desktop Support Technician"]
    assert out["geography"]["out_of_scope"] == {"international": 1}
    assert all(t["location"] != "Tokyo, Japan" for g in ("top", "relocation", "to_investigate") for t in out[g])


# ---- the evaluation report separates screening from recommendation quality ----

def test_eval_report_splits_screened_postings_from_realistic_ones(prof):
    from jobsearch_agent import evalharness
    entries = [
        {"label": "skip", "job": {"title": "Help Desk Technician", "company": "A", "location": "Tokyo, Japan",
                                   "description": "Requirements\n- Communication"}},
        {"label": "apply", "job": {"title": "Help Desk Technician", "company": "B", "location": "Davie, FL",
                                   "work_arrangement": "onsite", "description": "Requirements\n- Communication"}},
        {"label": "skip", "job": {"title": "Help Desk Technician", "company": "C", "location": "Davie, FL",
                                   "work_arrangement": "onsite", "description": "Requirements\n- Communication"}},
    ]
    report = evalharness.run(entries, prof)
    split = report["by_scope"]
    assert split["screened_out_by_rules"]["labeled"] == 1
    assert split["realistic_opportunities"]["labeled"] == 2
    assert split["realistic_opportunities"]["metrics"]["recommendation_precision"].startswith("1/2")
    assert report["metrics"]["false_exclusions"] == 0   # existing totals are unchanged


# ---- why a posting was turned down is recorded, and changes nothing by itself ----

def test_a_decision_reason_is_recorded_and_validated(home, prof):
    from jobsearch_agent.tracker import Tracker, REASONS
    t = Tracker(home / "t.csv")
    posting = job("Davie, FL", url="https://x.example/1")
    row, _ = t.add(posting, evaluate(posting, prof))
    t.update(row["id"], status="skipped", decision_reason="too_senior", note="wants 5 years")
    assert t.get(row["id"])["decision_reason"] == "too_senior"
    assert "too_senior" in REASONS and "relocation" in REASONS and "commute" in REASONS
    with pytest.raises(ValueError, match="decision_reason"):
        t.update(row["id"], decision_reason="because")


def test_a_reason_without_a_closing_status_is_refused(home, prof):
    from jobsearch_agent.tracker import Tracker
    t = Tracker(home / "t.csv")
    posting = job("Davie, FL", url="https://x.example/1")
    row, _ = t.add(posting, evaluate(posting, prof))
    with pytest.raises(ValueError, match="skipped"):
        t.update(row["id"], decision_reason="pay")
