"""Mandatory vs preferred, transferable experience, friction, tiers, freshness and credibility. Synthetic data."""
import datetime as dt

import pytest

from jobsearch_agent import jobs, profile as P, signals
from jobsearch_agent.eligibility import check
from jobsearch_agent.evaluate import evaluate
from jobsearch_agent.requirements import assess, sections

from conftest import ROOT


@pytest.fixture
def prof():
    p = P.load(ROOT / "configuration" / "starter-it-security-south-florida.yaml")
    p["background"].update(
        positions=[{"title": "Front Desk Associate", "employer": "Example Gym", "fact_ids": ["w1", "w2"]}],
        facts=[
            {"id": "w1", "source": "user", "verified": True,
             "text": "Resolved member account problems at the front desk and explained fixes to customers"},
            {"id": "w2", "source": "user", "verified": True, "text": "Wrote step-by-step guides for new staff"},
            {"id": "s1", "source": "user", "verified": True, "text": "Configured Active Directory users in a home lab"},
            {"id": "x1", "source": "resume", "verified": False, "text": "Administered Linux servers"},
        ],
        skill_entries=[{"skill": "Splunk", "verified": True, "context": ["lab"], "level": "assisted"}],
        certifications=[], licenses=[])
    return p


def job(description="", **kw):
    return jobs.normalize({"title": "Help Desk Technician", "company": "Acme", "location": "Miami, FL",
                           "description": description, **kw})


POSTING = """About the role
You will answer tickets.
What you'll do
- Troubleshoot user problems
Must haves
- Customer service experience
- Active Directory
Nice to have
- CCNA
- Splunk
Benefits
- Free CCNA training
"""


def test_headings_separate_mandatory_preferred_and_duties():
    s = sections(POSTING)
    assert s["required"] == ["Customer service experience", "Active Directory"]
    assert s["preferred"] == ["CCNA", "Splunk"]
    assert s["responsibilities"] == ["You will answer tickets.", "Troubleshoot user problems"]


# ---- mandatory versus preferred certifications ----

@pytest.mark.parametrize("text,status", [
    ("Requirements\n- CompTIA Security+ certification", "unknown"),
    ("Preferred qualifications\n- CompTIA Security+ certification", "pass"),
    ("Nice to have\n- Security+ certification required for promotion", "pass"),
    ("Security+ required. CCNA preferred.", "unknown"),
    ("Security+ preferred, not required.", "pass"),
])
def test_certification_is_mandatory_only_when_the_posting_says_so(prof, text, status):
    assert check(job(text), prof)["status"] == status


def test_preferred_certification_never_fails_even_when_absence_is_confirmed(prof):
    prof["background"]["not_held"] = ["CCNA"]
    assert check(job("Requirements\n- Windows\nBonus\n- CCNA"), prof)["status"] == "pass"
    assert check(job("Requirements\n- CCNA"), prof)["status"] == "fail"


# ---- clearance required versus ability to obtain ----

@pytest.mark.parametrize("text,status", [
    ("Active Secret clearance required.", "fail"),
    ("Ability to obtain a Secret clearance.", "pass"),
    ("Must be able to obtain and maintain a Secret clearance.", "pass"),
    ("Requirements\n- Eligible for a Secret clearance", "pass"),
])
def test_obtaining_a_clearance_is_not_holding_one(prof, text, status):
    prof["background"]["not_held"] = ["security clearance"]
    prof["user"]["work_authorization"] = "US citizen"
    assert check(job(text), prof)["status"] == status


def test_obtaining_a_clearance_takes_citizenship(prof):
    prof["user"]["work_authorization"] = "Permanent resident"
    assert check(job("Ability to obtain a Secret clearance."), prof)["status"] == "fail"


# ---- ambiguous remote restrictions ----

@pytest.mark.parametrize("text", [
    "Remote. Candidates must be located in select states.",
    "Remote. Must be based within commuting distance of an office.",
    "Remote. Must reside in the Eastern time zone.",
])
def test_ambiguous_remote_rules_are_questions_not_rejections(prof, text):
    assert check(job(text, location="Remote"), prof)["status"] == "unknown"


# ---- alternative qualifications ----

def test_or_equivalent_experience_never_fails_a_certification(prof):
    prof["background"]["not_held"] = ["Security+"]
    assert check(job("Security+ or equivalent experience required."), prof)["status"] == "unknown"


def test_equivalent_experience_satisfies_a_degree_line(prof):
    [r] = assess(job("Requirements\n- Bachelor's degree or equivalent customer service experience"), prof)["requirements"]
    assert r["status"] == "strong"


def test_either_of_two_skills_is_enough(prof):
    [r] = assess(job("Requirements\n- Experience with Splunk or QRadar"), prof)["requirements"]
    assert r["status"] != "missing"


# ---- transferable experience ----

def test_professional_work_transfers_across_job_titles(prof):
    result = assess(job("Requirements\n- Customer service experience\n- Technical documentation"), prof)
    assert [r["status"] for r in result["requirements"]] == ["strong", "strong"]
    assert all(e["professional"] and e["transferable"] for r in result["requirements"] for e in r["evidence"])
    assert result["level"] == "strong"


def test_lab_work_is_labelled_non_professional_and_only_partial(prof):
    [r] = assess(job("Requirements\n- Active Directory"), prof)["requirements"]
    assert r["status"] == "partial" and [e["professional"] for e in r["evidence"]] == [False]
    assert r["evidence"][0]["source"] == "s1"


def test_unverified_facts_are_never_evidence(prof):
    [r] = assess(job("Requirements\n- Linux administration"), prof)["requirements"]
    assert (r["status"], r["evidence"]) == ("missing", [])


def test_lab_exposure_does_not_meet_a_years_of_experience_requirement(prof):
    [r] = assess(job("Requirements\n- 3+ years of production experience with Splunk"), prof)["requirements"]
    assert r["status"] == "missing"


def test_preferred_gaps_cost_nothing(prof):
    base = "Requirements\n- Customer service"
    assert assess(job(base), prof)["score"] == assess(job(base + "\nNice to have\n- Kubernetes"), prof)["score"]


def test_no_recognized_requirements_is_unknown_not_zero(prof):
    assert assess(job("We are a friendly team."), prof)["score"] is None


def test_requirements_criterion_moves_the_score_only_when_configured(prof):
    good, bad = job("Requirements\n- Customer service"), job("Requirements\n- Kubernetes")
    prof["evaluation"]["criteria"] = [{"id": "title", "weight": 1}]
    assert evaluate(good, prof)["rule_score"] == evaluate(bad, prof)["rule_score"]
    prof["evaluation"]["criteria"].append({"id": "requirements", "weight": 1})
    assert evaluate(good, prof)["rule_score"] > evaluate(bad, prof)["rule_score"]


# ---- friction ----

@pytest.mark.parametrize("text,level", [
    ("Apply with your resume.", "low"), ("Include a cover letter.", "medium"),
    ("Candidates complete a technical assessment.", "high"),
])
def test_friction_levels(text, level):
    assert signals.friction(job(text))["level"] == level


def test_friction_never_changes_the_score(prof):
    assert evaluate(job("A technical assessment."), prof)["rule_score"] == evaluate(job("A phone call."), prof)["rule_score"]


# ---- tiers ----

@pytest.mark.parametrize("score,tier", [(9, "S"), (8.5, "S"), (8, "A"), (7, "B"), (6, "C"), (5.4, "D")])
def test_tiers_follow_the_configured_cutoffs(prof, score, tier):
    assert signals.tier(score, "recommend", prof, "low")["tier"] == tier


def test_excluded_is_tier_d_and_tier_c_needs_low_friction(prof):
    assert signals.tier(9, "excluded", prof, "low")["tier"] == "D"
    assert signals.tier(6, "recommend", prof, "high")["action"].startswith("skip")
    assert signals.tier(6, "recommend", prof, "low")["action"].startswith("apply")


# ---- freshness ----

def test_fresh_postings_rank_first_within_a_tier(prof):
    today = dt.date.today()
    old = evaluate(job(posted_date=(today - dt.timedelta(days=10)).isoformat()), prof)
    new = evaluate(job(posted_date=today.isoformat()), prof)
    assert (new["fresh"], old["fresh"]) == (True, False) and new["rule_score"] == old["rule_score"]
    assert sorted([old, new], key=signals.rank)[0] is new


# ---- credibility ----

@pytest.mark.parametrize("text,flag", [
    ("Email your resume to hiring.manager@gmail.com.", "personal email"),
    ("You must pay a $200 training fee before starting.", "payment"),
    ("Please send your Social Security number with your application.", "SSN or bank"),
    ("This is a reposted position.", "repost"),
])
def test_credibility_flags(text, flag):
    assert any(flag in f for f in signals.credibility(job(text)))


@pytest.mark.parametrize("text", [
    "We will never ask you to pay a fee.", "We never ask for your Social Security number or bank details by email.",
    "You will support our payments and banking products.",
])
def test_warnings_and_ordinary_wording_are_not_flagged(text):
    assert signals.credibility(job(text)) == []


def test_old_and_outlier_postings_are_flagged():
    old = job(posted_date=(dt.date.today() - dt.timedelta(days=90)).isoformat(), pay_min=300000, pay_max=400000,
              pay_period="year")
    flags = " ".join(signals.credibility(old))
    assert "90 days" in flags and "pay" in flags


# ---- found by auditing real rejections ----

@pytest.mark.parametrize("location", [
    "Austin, Texas, United States; Canada; Florida, USA; Colombia",
    "Texas, USA; Canada; United States",
])
def test_a_location_list_with_a_possible_option_is_not_rejected(prof, location):
    assert check(job(location=location), prof)["status"] == "unknown"


@pytest.mark.parametrize("line", [
    "Strong understanding of ITIL processes and incident management",
    "Experience with ITIL principles and change management",
    "Knowledge of regulatory frameworks: FedRAMP, FISMA and CISA guidance",
])
def test_knowing_a_framework_is_not_a_certification_requirement(prof, line):
    assert check(job(f"Requirements\n- {line}"), prof)["status"] == "pass"


def test_named_certification_is_still_required(prof):
    assert check(job("Requirements\n- ITIL Foundation certification"), prof)["status"] == "unknown"
