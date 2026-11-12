import copy

import pytest

from conftest import EXAMPLES
from jobsearch_agent import profile as P

EXAMPLE_FILES = sorted(EXAMPLES.glob("*.yaml")) + [EXAMPLES.parents[1] / "configuration" / "example-profile.yaml"]


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda p: p.stem)
def test_examples_are_valid(path):
    assert P.validate(P.load(path)) == []


def base():
    return P.load(EXAMPLES / "software-engineer-remote.yaml")


def test_locked_approvals_cannot_be_removed():
    prof = base()
    prof["permissions"]["require_approval"].remove("submit_application")
    assert any("require_approval" in e for e in P.validate(prof))


def test_duplicate_fact_ids_rejected():
    prof = base()
    prof["background"]["facts"].append(copy.deepcopy(prof["background"]["facts"][0]))
    assert any("duplicate ids" in e for e in P.validate(prof))


def test_position_must_reference_real_facts():
    prof = base()
    prof["background"]["positions"][0]["fact_ids"].append("nope")
    assert any("unknown fact" in e for e in P.validate(prof))


def test_custom_criterion_needs_signals():
    prof = base()
    prof["evaluation"]["criteria"].append({"id": "vibes", "weight": 1})
    assert any("vibes" in e for e in P.validate(prof))


def test_unknown_fields_rejected():
    prof = base()
    prof["objectives"]["favourite_color"] = "blue"
    assert P.validate(prof)


def test_skeleton_is_valid_draft_but_cannot_be_approved(home):
    from jobsearch_agent import paths
    path = paths.profile_path("newbie")
    P.save(P.new_skeleton("newbie", "New Person"), path)
    assert P.validate(P.load(path)) == []
    with pytest.raises(ValueError, match="blocking gaps"):
        P.approve(path)


def test_approve_then_edit_drops_back_to_draft(home):
    from jobsearch_agent import paths
    prof = base()
    prof["profile_status"], prof["approved_at"] = "draft", None
    path = paths.profile_path(prof["user"]["id"])
    P.save(prof, path)
    approved = P.approve(path)
    assert approved["profile_status"] == "approved" and approved["approved_at"]
    edited = P.mark_changed(path, "added Denver")
    assert edited["profile_status"] == "draft"
    assert edited["changelog"][-1]["change"] == "added Denver"


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda p: p.stem)
def test_summary_has_all_required_sections(path):
    md = P.summary_markdown(P.load(path))
    for heading in ["Professional background", "Career objective", "Qualification framework", "Search strategy",
                    "Search sources", "Application preferences", "Automation and permissions", "Open gaps"]:
        assert heading in md
