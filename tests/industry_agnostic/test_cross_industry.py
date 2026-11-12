"""The same engine, with no code changes, must serve very different careers.

Each hypothetical profile is run against the same 12 mock postings. Its ideal
posting must rank first as a strong match, and clear mismatches must be
excluded or score below the recommend threshold.
"""
import pytest

from conftest import EXAMPLES
from jobsearch_agent import profile as P
from jobsearch_agent.evaluate import evaluate

CASES = {
    # profile:                (ideal job, jobs that must NOT be recommended)
    "software-engineer-remote": ("j01", ["j02", "j12", "j03", "j08"]),
    "new-grad-marketing": ("j03", ["j04", "j01", "j07"]),
    "construction-pm": ("j05", ["j06", "j01", "j03"]),
    "healthcare-admin": ("j07", ["j08", "j01", "j11"]),
    "senior-executive": ("j09", ["j10", "j03", "j04"]),
    "licensed-electrician": ("j11", ["j06", "j03", "j08"]),
}


@pytest.mark.parametrize("name", CASES)
def test_ideal_job_ranks_first_and_strong(name, mock_jobs):
    prof = P.load(EXAMPLES / f"{name}.yaml")
    ideal, _ = CASES[name]
    results = {jid: evaluate(job, prof) for jid, job in mock_jobs.items()}
    best = max(results, key=lambda k: results[k]["rule_score"])
    assert best == ideal, {k: v["rule_score"] for k, v in results.items()}
    assert results[ideal]["verdict"] == "strong"
    assert not results[ideal]["excluded_because"]


@pytest.mark.parametrize("name", CASES)
def test_mismatches_not_recommended(name, mock_jobs):
    prof = P.load(EXAMPLES / f"{name}.yaml")
    _, bad = CASES[name]
    for jid in bad:
        ev = evaluate(mock_jobs[jid], prof)
        assert ev["verdict"] in ("excluded", "weak"), (jid, ev["rule_score"], ev["verdict"])


def test_every_evaluation_explains_itself(mock_jobs):
    prof = P.load(EXAMPLES / "construction-pm.yaml")
    ev = evaluate(mock_jobs["j05"], prof)
    assert all(b["why"] for b in ev["breakdown"])
    assert {b["criterion"] for b in ev["breakdown"]} >= {"title", "location", "Project scale/type"}


def test_hourly_profile_compares_hourly_pay(mock_jobs):
    prof = P.load(EXAMPLES / "licensed-electrician.yaml")
    comp = next(b for b in evaluate(mock_jobs["j11"], prof)["breakdown"] if b["criterion"] == "compensation")
    assert comp["score"] == 1.0  # $46/hr top >= $44/hr target


def test_caps_and_hard_filters_are_profile_driven(mock_jobs):
    prof = P.load(EXAMPLES / "construction-pm.yaml")
    job = dict(mock_jobs["j05"], location="Denver, CO")
    ev = evaluate(job, prof)
    assert ev["rule_score"] <= 6 and any("outside DFW" in n for n in ev["adjustments_and_caps"])


def test_unknowns_are_flagged_not_guessed(mock_jobs):
    prof = P.load(EXAMPLES / "software-engineer-remote.yaml")
    job = dict(mock_jobs["j01"], pay_min=None, pay_max=None, pay_text=None)
    job["description"] = job["description"].replace("$", "")
    ev = evaluate(job, prof)
    assert any("pay not posted" in u for u in ev["unknowns"])


def test_avoided_industry_is_excluded(mock_jobs):
    prof = P.load(EXAMPLES / "software-engineer-remote.yaml")
    ev = evaluate(mock_jobs["j12"], prof)
    assert ev["verdict"] == "excluded" and any("crypto" in r for r in ev["excluded_because"])
