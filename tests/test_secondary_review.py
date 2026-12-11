"""A title floor keeps weakly titled postings for secondary review instead of discarding them. Synthetic data."""
import json

import pytest

from conftest import ROOT, run_cli
from jobsearch_agent import discover, jobs, paths, profile as P
from jobsearch_agent.evaluate import evaluate


@pytest.fixture
def prof():
    p = P.load(ROOT / "configuration" / "starter-it-security-south-florida.yaml")
    p["evaluation"]["criteria"] = [{"id": "location", "weight": 1}]  # scores well whatever the title is
    return p


def listing(title, **kw):
    return jobs.normalize({"title": title, "company": "Acme", "location": "Miami, FL", "work_arrangement": "onsite",
                           "description": "Requirements\n- Communication skills", **kw})


def test_a_capped_posting_is_marked_for_secondary_review_not_discarded(prof):
    prof["evaluation"]["min_title_match"] = 0.5
    r = evaluate(listing("Operations Coordinator"), prof)
    assert r["verdict"] == "weak" and r["verdict"] != "excluded"
    assert r["secondary_review"] is True


@pytest.mark.parametrize("title,floor", [("Help Desk Technician", 0.5), ("Operations Coordinator", None)])
def test_only_floor_capped_postings_are_secondary(prof, title, floor):
    prof["evaluation"].pop("min_title_match", None)
    if floor is not None:
        prof["evaluation"]["min_title_match"] = floor
    assert evaluate(listing(title), prof)["secondary_review"] is False


def test_a_posting_that_would_not_have_qualified_anyway_is_not_secondary(prof):
    prof["evaluation"]["min_title_match"] = 0.5
    prof["evaluation"]["criteria"] = [{"id": "title", "weight": 1}]
    assert evaluate(listing("Legal Counsel"), prof)["secondary_review"] is False


# ---- the discover report keeps the two lists apart ----

def test_discover_lists_secondary_postings_separately_even_with_a_minimum_score(home, monkeypatch, capsys):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    path = paths.profile_path("me")
    p = P.load(path)
    p["evaluation"]["criteria"] = [{"id": "location", "weight": 1}]
    p["evaluation"]["min_title_match"] = 0.5
    p["search"]["sources"] = [{"type": "greenhouse", "id": "a"}]
    P.save(p, path)
    run_cli("--user", "me", "profile", "approve")
    monkeypatch.setattr(discover, "fetch_source", lambda s: ([
        listing("Help Desk Technician", url="https://x.example/1"),
        listing("Operations Coordinator", url="https://x.example/2")], None))
    capsys.readouterr()
    run_cli("--user", "me", "discover", "--days", "0", "--min-score", "6")
    out = json.loads(capsys.readouterr().out)
    assert [t["title"] for t in out["top"]] == ["Help Desk Technician"]
    assert [t["title"] for t in out["secondary_review"]] == ["Operations Coordinator"]
    assert out["stages"]["secondary_review"] == 1 and out["stages"]["below_min_score"] == 0


# ---- a posting with no description can't be recommended blind ----

def test_a_posting_without_a_description_is_held_for_reading_not_recommended(prof):
    prof["evaluation"]["require_description"] = True
    r = evaluate(listing("Help Desk Technician", description=""), prof)
    assert r["needs_description"] is True
    assert r["verdict"] == "weak" and r["rule_score"] < prof["evaluation"]["recommend_threshold"]
    assert any("no description" in n for n in r["adjustments_and_caps"])


def test_the_hold_is_off_unless_set(prof):
    r = evaluate(listing("Help Desk Technician", description=""), prof)
    assert r["needs_description"] is False and r["verdict"] in ("recommend", "strong")


def test_a_posting_with_a_description_is_unaffected(prof):
    prof["evaluation"]["require_description"] = True
    assert evaluate(listing("Help Desk Technician"), prof)["needs_description"] is False


def test_a_poor_posting_without_a_description_is_not_flagged(prof):
    prof["evaluation"]["require_description"] = True
    prof["evaluation"]["criteria"] = [{"id": "title", "weight": 1}]
    assert evaluate(listing("Legal Counsel", description=""), prof)["needs_description"] is False


def test_discover_lists_descriptionless_postings_apart_from_the_shortlist(home, monkeypatch, capsys):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    path = paths.profile_path("me")
    p = P.load(path)
    p["evaluation"]["criteria"] = [{"id": "location", "weight": 1}]
    p["evaluation"]["require_description"] = True
    p["search"]["sources"] = [{"type": "greenhouse", "id": "a"}]
    P.save(p, path)
    run_cli("--user", "me", "profile", "approve")
    monkeypatch.setattr(discover, "fetch_source", lambda s: ([
        listing("Help Desk Technician", url="https://x.example/1"),
        listing("Service Desk Analyst", url="https://x.example/2", description="")], None))
    capsys.readouterr()
    run_cli("--user", "me", "discover", "--days", "0")
    out = json.loads(capsys.readouterr().out)
    assert [t["title"] for t in out["top"] if t["verdict"] in ("strong", "recommend")] == ["Help Desk Technician"]
    assert [t["title"] for t in out["needs_description"]] == ["Service Desk Analyst"]
    assert out["stages"]["needs_description"] == 1
