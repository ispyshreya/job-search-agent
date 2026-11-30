"""Phase 1 profile keys: optional, validated, and backward compatible."""
import pytest

from conftest import EXAMPLES
from jobsearch_agent import jobs, profile as P


def old_profile():
    return P.load(EXAMPLES / "software-engineer-remote.yaml")


def new_profile():
    prof = old_profile()
    prof["pipeline"] = {"mode": "dry-run", "max_daily_applications": 25, "enforce_employment_types": True}
    ob = prof["objectives"]
    ob["employment_types"] = ["full_time", "contract", "contract_to_hire"]
    ob["title_synonyms"] = {"help_desk": ["help desk", "service desk"]}
    ob["locations"] = [{"name": "Broward", "region": "FL", "search_as": "Broward County, FL", "aliases": ["Davie"]},
                       {"name": "Remote", "residency": "Florida"}]
    prof["evaluation"]["tier_cutoffs"] = {"S": 8.5, "A": 7.5, "B": 6.5, "C": 5}
    return prof


def test_old_and_new_profiles_validate():
    assert P.validate(old_profile()) == []
    assert P.validate(new_profile()) == []


def test_automatic_mode_is_rejected_with_the_reason():
    prof = new_profile()
    prof["pipeline"]["mode"] = "automatic"
    errors = P.validate(prof)
    assert len(errors) == 1 and "automatic" in errors[0] and "safety.md" in errors[0]


def test_assisted_mode_is_accepted():
    prof = new_profile()
    prof["pipeline"]["mode"] = "assisted"
    assert P.validate(prof) == []


@pytest.mark.parametrize("edit", [
    lambda p: p["pipeline"].update(mode="yolo"),
    lambda p: p["pipeline"].update(max_daily_applications=-1),
    lambda p: p["pipeline"].update(unknown_key=1),
    lambda p: p["evaluation"].update(tier_cutoffs={"S": 8, "A": 8, "B": 6, "C": 5}),
    lambda p: p["evaluation"].update(tier_cutoffs={"S": 8, "A": 7}),
    lambda p: p["objectives"]["locations"][1].update(residency="Atlantis"),
    lambda p: p["objectives"]["locations"][0].update(region="ZZ"),
    lambda p: p["objectives"].update(title_synonyms={"help_desk": []}),
])
def test_bad_values_are_reported(edit):
    prof = new_profile()
    edit(prof)
    assert P.validate(prof)


@pytest.mark.parametrize("description", [
    "Provide remote desktop support to staff at our Fort Lauderdale office.",
    "Troubleshoot with remote support tools and remote access software.",
    "Support remote users from our onsite help desk.",
])
def test_it_phrases_do_not_make_a_job_remote(description):
    assert jobs.detect_arrangement("Fort Lauderdale, FL", "IT Technician", description) != "remote"


def test_it_phrases_do_not_make_a_job_hybrid():
    assert jobs.detect_arrangement("Miami, FL", "NOC Technician", "Monitor our hybrid cloud environment.") == "unknown"


@pytest.mark.parametrize("texts,expected", [
    (("Remote", "Help Desk", ""), "remote"),
    (("", "", "This is a remote position providing remote desktop support."), "remote"),
    (("", "", "Hybrid role supporting a hybrid cloud."), "hybrid"),
    (("", "", "Onsite remote support technician."), "onsite"),
])
def test_real_arrangement_statements_still_detected(texts, expected):
    assert jobs.detect_arrangement(*texts) == expected
