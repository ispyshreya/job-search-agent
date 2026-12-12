"""Eligibility: FAIL only when the profile confirms it; missing information is a question."""
import pytest

from jobsearch_agent import jobs, profile as P
from jobsearch_agent.eligibility import check
from jobsearch_agent.evaluate import evaluate

from conftest import ROOT


@pytest.fixture
def prof():
    return P.load(ROOT / "configuration" / "starter-it-security-south-florida.yaml")


def job(description="", **kw):
    return jobs.normalize({"title": "Help Desk Technician", "company": "Acme", "location": "Miami, FL",
                           "description": description, **kw})


def test_plain_local_posting_passes(prof):
    assert check(job("Troubleshoot tickets."), prof)["status"] == "pass"


def test_required_clearance_without_profile_information_is_a_question(prof):
    r = check(job("An active Secret clearance is required."), prof)
    assert r["status"] == "unknown" and "clearance" in r["questions"][0].lower()


def test_required_clearance_confirmed_absent_fails(prof):
    prof["background"]["not_held"] = ["security clearance"]
    assert check(job("An active Secret clearance is required."), prof)["status"] == "fail"


@pytest.mark.parametrize("held,status", [("Top Secret", "pass"), ("Public Trust", "fail")])
def test_clearance_level_is_compared(prof, held, status):
    prof["background"]["clearances"] = [held]
    assert check(job("Must have an active Secret clearance."), prof)["status"] == status


@pytest.mark.parametrize("text", ["Secret clearance preferred.", "No security clearance is required.",
                                  "You will protect secrets and rotate credentials. Experience required."])
def test_clearance_that_is_not_required_is_ignored(prof, text):
    prof["background"]["not_held"] = ["security clearance"]
    assert check(job(text), prof)["status"] == "pass"


@pytest.mark.parametrize("auth,status", [
    ("US citizen", "pass"), ("Permanent resident (green card)", "fail"), ("needs sponsorship", "fail"),
    (None, "unknown"), ("authorized to work", "unknown"),
])
def test_citizenship_requirement(prof, auth, status):
    if auth:
        prof["user"]["work_authorization"] = auth
    assert check(job("Must be a U.S. citizen."), prof)["status"] == status


def test_citizen_or_green_card_accepts_a_permanent_resident(prof):
    prof["user"]["work_authorization"] = "Permanent resident"
    assert check(job("Must be a US citizen or permanent resident."), prof)["status"] == "pass"


@pytest.mark.parametrize("auth,status", [("needs sponsorship", "fail"), ("US citizen", "pass"),
                                         ("EAD, no sponsorship needed", "pass")])
def test_no_sponsorship(prof, auth, status):
    prof["user"]["work_authorization"] = auth
    assert check(job("We are unable to sponsor visas for this role."), prof)["status"] == status


def test_unlisted_drivers_license_is_a_question_not_a_failure(prof):
    assert check(job("A valid driver's license is required."), prof)["status"] == "unknown"
    prof["background"]["licenses"] = [{"name": "Driver's license", "status": "active"}]
    assert check(job("A valid driver’s license is required."), prof)["status"] == "pass"


def test_drivers_license_confirmed_absent_fails(prof):
    prof["background"]["not_held"] = ["driver's license"]
    assert check(job("Must have a valid driver's license."), prof)["status"] == "fail"


def test_required_certification_in_progress_is_unknown(prof):
    prof["background"]["certifications"] = [{"name": "CompTIA Security+", "status": "in_progress"}]
    assert check(job("Security+ certification is required."), prof)["status"] == "unknown"


def test_certification_obtainable_after_hire_passes(prof):
    prof["background"]["certifications"] = [{"name": "CompTIA Security+", "status": "in_progress"}]
    r = check(job("Security+ required, or ability to obtain within 6 months of hire."), prof)
    assert r["status"] == "pass" and "6 months" in r["notes"][0]


def test_any_listed_certification_satisfies_the_requirement(prof):
    prof["background"]["certifications"] = [{"name": "CompTIA A+", "status": "active"}]
    assert check(job("A+ or Network+ certification required."), prof)["status"] == "pass"


def test_preferred_certification_is_ignored(prof):
    assert check(job("CCNA preferred. Strong communication required."), prof)["status"] == "pass"


@pytest.mark.parametrize("location,status", [
    ("Austin, TX", "fail"), ("Tampa, FL", "unknown"), ("", "unknown"), ("Boca Raton, FL", "pass"),
])
def test_onsite_location(prof, location, status):
    assert check(job(location=location), prof)["status"] == status


def test_remote_closed_to_florida_fails(prof):
    r = check(job("This remote role is open to candidates who reside in Texas only. Must reside in Texas.",
                  location="Remote"), prof)
    assert r["status"] == "fail"


def test_out_of_area_is_not_a_failure_when_willing_to_relocate(prof):
    prof["objectives"]["relocation"] = {"willing": True}
    assert check(job(location="Austin, TX"), prof)["status"] == "pass"


def test_evaluate_reports_eligibility_and_excludes_only_when_enforced(prof):
    prof["background"]["not_held"] = ["security clearance"]
    prof["pipeline"]["enforce_eligibility"] = False
    posting = job("An active Secret clearance is required.")
    result = evaluate(posting, prof)
    assert result["eligibility"]["status"] == "fail" and result["verdict"] != "excluded"
    prof["pipeline"]["enforce_eligibility"] = True
    assert evaluate(posting, prof)["verdict"] == "excluded"


def test_new_profile_keys_validate(prof):
    prof["background"].update(clearances=["Secret"], not_held=["driver's license"])
    prof["pipeline"]["enforce_eligibility"] = True
    assert P.validate(prof) == []


@pytest.mark.parametrize("years", [6, 8, 15])
def test_too_many_years_is_a_penalty_never_zero(prof, years):
    row = next(b for b in evaluate(job(years_required=years), prof)["breakdown"] if b["criterion"] == "seniority")
    assert 0 < row["score"] < 0.5


def test_more_years_over_the_limit_costs_more(prof):
    score = lambda y: next(b for b in evaluate(job(years_required=y), prof)["breakdown"]
                           if b["criterion"] == "seniority")["score"]
    assert score(6) > score(8)


def test_discover_asks_each_eligibility_question_once(prof):
    from jobsearch_agent.cli import _open_questions
    posting = job("An active Secret clearance is required.")
    results = [{"job": posting, "evaluation": evaluate(posting, prof)} for _ in range(2)]
    asked = [q for q in _open_questions(results) if "clearance" in q["question"]]
    assert asked == [{"question": "Do you hold a security clearance?", "count": 2, "examples": asked[0]["examples"]}]


def test_entity_escaped_html_is_cleaned_so_list_items_stay_separate(prof):
    posting = job("&lt;ul&gt;&lt;li&gt;Active Secret clearance required&lt;/li&gt;&lt;li&gt;CCNA preferred&lt;/li&gt;&lt;/ul&gt;")
    assert "<" not in posting["description"] and "&lt;" not in posting["description"]
    assert posting["description"].splitlines() == ["Active Secret clearance required", "CCNA preferred"]
