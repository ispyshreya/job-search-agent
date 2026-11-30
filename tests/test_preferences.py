"""Employment types, title synonyms and search links driven by the profile."""
import pytest

from conftest import EXAMPLES
from jobsearch_agent import employment, jobs, profile as P
from jobsearch_agent.evaluate import evaluate
from jobsearch_agent.links import search_links


def posting(title="IT Support Specialist", description="", **kw):
    return jobs.normalize({"title": title, "company": "Acme", "location": "Davie, FL", "description": description, **kw})


@pytest.mark.parametrize("job,expected", [
    (posting(employment_type="Full-time"), {"full_time"}),
    (posting(employment_type="FullTime"), {"full_time"}),
    (posting(employment_type="Part-time"), {"part_time"}),
    (posting(employment_type="Contractor"), {"contract"}),
    (posting(employment_type="Contract to Hire"), {"contract_to_hire"}),
    (posting(employment_type="Intern"), {"internship"}),
    (posting(title="Help Desk Technician (Contract)"), {"contract"}),
    (posting(title="Desktop Support - 6 Month Contract"), {"contract"}),
    (posting(title="Help Desk Technician - Contract to Hire"), {"contract_to_hire"}),
    (posting(title="IT Support Intern"), {"internship"}),
    (posting(description="This is a 6-month contract position."), {"contract"}),
    (posting(description="This is a full-time, onsite role."), {"full_time"}),
    (posting(description="Employment Type: Part-Time\nPay weekly."), {"part_time"}),
    (posting(description="C2H opportunity.", employment_type="Contract"), {"contract_to_hire"}),
    (posting(title="IT Specialist", employment_type="Full-time", description="This is a contract role."), {"contract"}),
    (posting(), set()),
    (posting(title="Contract Administrator"), set()),
    (posting(description="Manage vendor contracts and support internal teams. Intern mentoring helps."), set()),
    (posting(employment_type="Regular"), set()),
])
def test_classify(job, expected):
    assert employment.classify(job) == expected


def profile(**pipeline):
    prof = P.load(EXAMPLES / "software-engineer-remote.yaml")
    ob = prof["objectives"]
    for key in ("companies_avoid", "title_keywords_exclude", "industries_avoid"):
        ob.pop(key, None)
    ob["employment_types"] = ["full_time", "contract_to_hire"]
    ob["target_titles"] = ["IT Support Specialist"]
    prof["evaluation"] = {"criteria": [{"id": "title", "weight": 1}]}
    if pipeline:
        prof["pipeline"] = pipeline
    return prof


def test_unaccepted_employment_type_is_excluded_when_enforced():
    ev = evaluate(posting(employment_type="Contract"), profile(enforce_employment_types=True))
    assert ev["verdict"] == "excluded" and "contract" in ev["excluded_because"][0]


def test_accepted_employment_type_passes():
    ev = evaluate(posting(title="IT Support Specialist (Contract to Hire)"), profile(enforce_employment_types=True))
    assert ev["verdict"] != "excluded"


def test_unstated_employment_type_is_flagged_not_excluded():
    ev = evaluate(posting(), profile(enforce_employment_types=True))
    assert ev["verdict"] != "excluded"
    assert any(u.startswith("employment type") for u in ev["unknowns"])


def test_old_profiles_do_not_start_excluding_contracts():
    ev = evaluate(posting(employment_type="Contract"), profile())
    assert ev["verdict"] != "excluded" and not any(u.startswith("employment type") for u in ev["unknowns"])


SYNONYMS = {"help_desk": ["help desk", "helpdesk"], "junior_sysadmin": ["junior systems administrator"],
            "iam": ["identity and access management analyst"], "soc": ["SOC analyst I"]}


@pytest.mark.parametrize("title", [
    "Help-Desk Technician", "Helpdesk Analyst", "Jr. Systems Administrator",
    "Identity & Access Management Analyst", "SOC Analyst I - Nights",
])
def test_synonym_titles_match(title):
    prof = profile()
    assert evaluate(posting(title=title), prof)["rule_score"] < 10
    prof["objectives"]["title_synonyms"] = SYNONYMS
    ev = evaluate(posting(title=title), prof)
    assert ev["rule_score"] == 10, ev["breakdown"]


@pytest.mark.parametrize("title", ["Front Desk Associate", "SOC Analyst III", "Senior Accountant"])
def test_synonyms_do_not_overmatch(title):
    prof = profile()
    prof["objectives"]["title_synonyms"] = SYNONYMS
    assert evaluate(posting(title=title), prof)["rule_score"] < 10


def test_links_use_synonym_groups_when_no_queries_are_set():
    prof = profile()
    prof["search"].update(queries=[], job_boards=["linkedin"])
    prof["objectives"].update(locations=[{"name": "Broward", "search_as": "Broward County, FL"}],
                              title_synonyms={"help_desk": ["help desk"], "it": ["it support specialist"]})
    links = search_links(prof)
    assert [l["query"] for l in links] == ["IT Support Specialist", "help desk"]   # case-insensitive dedup
    assert "location=Broward+County%2C+FL" in links[0]["url"]


def test_explicit_queries_win():
    prof = profile()
    prof["search"]["queries"] = ["noc technician"]
    prof["objectives"]["title_synonyms"] = SYNONYMS
    assert {l["query"] for l in search_links(prof)} == {"noc technician"}
