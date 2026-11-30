"""Remote eligibility for residents of one state, and local city matching. All postings are synthetic."""
import pytest

from conftest import EXAMPLES
from jobsearch_agent import geo, jobs, profile as P
from jobsearch_agent.evaluate import evaluate


def posting(location="Remote", description="", **kw):
    return jobs.normalize({"title": "IT Support Specialist", "company": "Acme", "location": location,
                           "description": description, **kw})


@pytest.mark.parametrize("value,code", [("FL", "FL"), ("florida", "FL"), ("Florida", "FL"), ("New York", "NY"),
                                        ("ZZ", None), ("Atlantis", None), ("", None), (None, None)])
def test_state_code(value, code):
    assert geo.state_code(value) == code


@pytest.mark.parametrize("location,description", [
    ("Remote - US", ""),
    ("Remote (United States)", ""),
    ("US Remote", ""),
    ("Remote - Florida", ""),
    ("Remote, FL", ""),
    ("Remote - CA, FL, TX", ""),
    ("Remote", "Work from anywhere in the United States."),
    ("Remote", "We hire in all 50 states."),
    ("Remote", "Candidates must reside in Florida or Georgia."),
    ("Remote", "You must live in one of the following states: AL, FL, GA, TX."),
    ("Remote", "This role is only open to candidates located in the U.S."),
    ("Remote - US", "This position is open anywhere in the US except California."),
    ("Remote", "Must be located in the following states:\nFL\nGA\nNC"),
    ("Remote - US", "For candidates located in Colorado, California or New York, the salary range is $50,000."),
    ("Remote - US", "California residents: see our privacy notice for residents of California."),
    ("Remote - US", "Visa sponsorship is not available for this position. Our headquarters is in Austin, TX."),
])
def test_eligible(location, description):
    assert geo.remote_eligibility(posting(location, description), "FL")[0] == "eligible"


@pytest.mark.parametrize("location,description", [
    ("Remote - California", ""),
    ("Remote, TX", ""),
    ("Remote (NY, NJ, CT)", ""),
    ("Remote - Canada", ""),
    ("Remote - India", ""),
    ("Remote", "Candidates must reside in Texas."),
    ("Remote - US", "Applicants must be located in one of the following states: CA, OR, WA."),
    ("Remote", "We are only able to hire in the following states: AZ, CO, UT."),
    ("Remote - US", "We are not able to hire in Florida at this time."),
    ("Remote - US", "This role is open to all US states excluding CA, FL and NY."),
    ("Remote", "Florida residents are not eligible for this role."),
    ("Remote", "You must be based in Canada."),
])
def test_ineligible(location, description):
    status, reason = geo.remote_eligibility(posting(location, description), "FL")
    assert status == "ineligible", reason
    assert reason


@pytest.mark.parametrize("location,description", [
    ("Remote", ""),
    ("Remote", "Join our friendly team and help customers nationwide succeed."),
    ("Austin, TX (Remote)", ""),
    ("Remote", "Candidates must reside in select states."),
    ("Remote", "You must live within 50 miles of our Denver office."),
    ("Remote", "Must be located in the Eastern time zone."),
    ("Remote - US", "Candidates must reside in an approved state."),
])
def test_unknown_is_never_assumed(location, description):
    status, reason = geo.remote_eligibility(posting(location, description), "FL")
    assert status == "unknown", reason


def test_unrecognized_home_state_is_unknown():
    assert geo.remote_eligibility(posting("Remote - US"), None)[0] == "unknown"


@pytest.mark.parametrize("text,name,hit", [
    ("Weston, FL", "Weston", True),
    ("Weston, Florida, United States", "Weston", True),
    ("Weston", "Weston", True),
    ("Weston, MA", "Weston", False),
    ("Hollywood, California", "Hollywood", False),
    ("Miami, OH", "Miami", False),
    ("Wellington, New Zealand", "Wellington", False),
    ("Miami-Dade County, FL", "Miami-Dade", True),
    ("Boston, MA; Davie, FL", "Davie", True),
    ("Daviess County", "Davie", False),
])
def test_mentions_place(text, name, hit):
    assert geo.mentions_place(text, name, "FL") is hit


# ---- through the evaluator ----
def south_florida_profile():
    prof = P.load(EXAMPLES / "software-engineer-remote.yaml")
    ob = prof["objectives"]
    ob["locations"] = [{"name": "Broward", "region": "FL", "priority": "primary", "aliases": ["Davie", "Weston"]},
                       {"name": "Remote", "priority": "primary", "residency": "FL"}]
    ob.pop("companies_avoid", None)
    ob.pop("title_keywords_exclude", None)
    ob.pop("industries_avoid", None)
    prof["evaluation"] = {"criteria": [{"id": "location", "weight": 1}]}
    return prof


def test_ineligible_remote_job_is_excluded():
    ev = evaluate(posting("Remote - California"), south_florida_profile())
    assert ev["verdict"] == "excluded" and "FL" in ev["excluded_because"][0]


def test_unknown_remote_eligibility_is_flagged_not_assumed():
    ev = evaluate(posting("Remote"), south_florida_profile())
    assert ev["verdict"] != "excluded"
    assert ev["rule_score"] == 5.0
    assert any(u.startswith("remote eligibility") for u in ev["unknowns"])


def test_eligible_remote_job_scores_as_in_area():
    ev = evaluate(posting("Remote - US"), south_florida_profile())
    assert ev["rule_score"] == 10.0
    assert not any(u.startswith("remote eligibility") for u in ev["unknowns"])


def test_unknown_is_flagged_even_without_a_location_criterion():
    prof = south_florida_profile()
    prof["evaluation"] = {"criteria": [{"id": "title", "weight": 1}]}
    assert any(u.startswith("remote eligibility") for u in evaluate(posting("Remote"), prof)["unknowns"])


def test_local_job_is_not_excluded_by_remote_rules():
    job = posting("Davie, FL", "Remote work two days. Candidates must reside in Texas.", work_arrangement="remote")
    assert evaluate(job, south_florida_profile())["verdict"] != "excluded"


def test_same_named_city_in_another_state_is_outside_the_area():
    assert evaluate(posting("Weston, MA"), south_florida_profile())["rule_score"] == 0.0


def test_without_residency_remote_scoring_is_unchanged():
    prof = south_florida_profile()
    del prof["objectives"]["locations"][1]["residency"]
    ev = evaluate(posting("Remote - California"), prof)
    assert ev["verdict"] != "excluded" and ev["rule_score"] == 10.0


# ---- wording that appears in real postings and must not be misread ----
@pytest.mark.parametrize("description", [
    "You must live our values every day.",
    "All decisions must be based on data.",
    "Our wellness stipend is not offered to employees in Florida.",
    "Salary bands apply to all employees, except those in California.",
])
def test_unrelated_sentences_do_not_change_a_us_remote_job(description):
    status, reason = geo.remote_eligibility(posting("Remote - US", description), "FL")
    assert status == "eligible", reason


@pytest.mark.parametrize("location", ["Remote - West Coast, US", "Remote (US, Pacific time zone)", "Remote - Midwest US"])
def test_regional_us_remote_is_unknown(location):
    assert geo.remote_eligibility(posting(location), "FL")[0] == "unknown"


@pytest.mark.parametrize("description,status", [
    ("Candidates must be local to the Denver metro.", "unknown"),
    ("You must be a resident of Georgia.", "ineligible"),
    ("Must reside in:\nFlorida\n", "eligible"),
    ("Candidates must be located in South Florida.", "eligible"),
    ("Applicants must be based in the UK.", "ineligible"),
    ("Must reside in the US or Canada.", "eligible"),
])
def test_more_residency_wording(description, status):
    assert geo.remote_eligibility(posting("Remote", description), "FL")[0] == status


def test_exclusion_reason_quotes_the_posting():
    _, reason = geo.remote_eligibility(posting("Remote - US", "We cannot hire in Florida."), "FL")
    assert "cannot hire in Florida" in reason
