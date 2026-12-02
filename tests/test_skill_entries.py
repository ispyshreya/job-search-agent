"""The internal skill record: context and proficiency stay internal; unconfirmed skills can't be claimed."""
import pytest

from conftest import EXAMPLES, ROOT
from jobsearch_agent import profile as P
from jobsearch_agent.draftcheck import check


def prof(*entries):
    p = P.load(EXAMPLES / "new-grad-marketing.yaml")
    p["background"]["facts"].append({"id": "k1", "text": "Used Linux in a course", "source": "user", "verified": True})
    p["background"]["skill_entries"] = list(entries)
    return p


def entry(skill, verified=True, context=("academic",), level="developing", **kw):
    return {"skill": skill, "verified": verified, "context": list(context), "level": level, **kw}


def test_entries_validate_with_context_level_and_evidence():
    p = prof(entry("Linux", evidence=["k1"]), entry("JavaScript", context=["professional", "project"],
                                                    level="independent"),
             entry("SQL", verified=False, context=[], level="developing", note="lower confidence"),
             entry("Excel", context=["professional"], level="assisted"))
    assert P.validate(p) == []


@pytest.mark.parametrize("bad,message", [
    (entry("Linux", context=[]), "where it was used"),
    (entry("Linux", evidence=["nope"]), "unknown fact"),
    (entry("Linux", level="expert"), "level"),
    (entry("Linux", context=["hobbyist"]), "context"),
    ({"skill": "Linux"}, "verified"),
])
def test_bad_entries_are_reported(bad, message):
    assert any(message in e for e in P.validate(prof(bad)))


def test_the_same_skill_cannot_be_recorded_twice():
    assert any("twice" in e for e in P.validate(prof(entry("Linux"), entry("linux"))))


@pytest.mark.parametrize("level", ["developing", "assisted", "unrated"])
def test_a_used_skill_may_be_listed_whatever_the_level(level):
    result = check("Skills: Linux, Wireshark", prof(entry("Linux", level=level), entry("Wireshark", level=level)))
    assert result["ok"], result


@pytest.mark.parametrize("draft,skill", [
    ("Skills: Linux, Excel", "Linux"),
    ("Configured DNS\nand DHCP.", "Networking"),
    ("Built a REST API service.", "REST APIs"),
    ("Wrote c/c++ tools.", "C/C++"),
])
def test_unconfirmed_skills_cannot_be_claimed(draft, skill):
    p = prof(entry("Linux", verified=False, context=[]),
             entry("Networking", verified=False, context=[], aliases=["TCP/IP", "DNS", "DHCP"]),
             entry("REST APIs", verified=False, context=[], aliases=["REST API"]),
             entry("C/C++", verified=False, context=[]))
    found = [i for i in check(draft, p)["issues"] if i["type"] == "unconfirmed_skill"]
    assert [i["value"] for i in found] == [skill]


def test_digits_in_a_confirmed_skill_name_are_not_unsupported_numbers():
    ok = check("Skills: Microsoft 365, Windows", prof(entry("Microsoft 365", context=["professional"]),
                                                      entry("Windows", context=["professional"])))
    assert ok["ok"], ok
    assert not check("Skills: Microsoft 365", prof(entry("Microsoft 365", verified=False, context=[])))["ok"]


def test_similar_words_are_not_flagged():
    p = prof(entry("Git", verified=False, context=[]), entry("Java", verified=False, context=[]))
    assert check("Used GitHub and JavaScript.", p)["ok"]


def test_the_record_is_shown_to_the_user_as_internal():
    text = P.summary_markdown(prof(entry("Linux"), entry("SQL", verified=False, context=[])))
    assert "Skill record (internal; levels never go on a resume)" in text
    assert "Linux: academic, developing" in text and "SQL: not yet confirmed" in text


@pytest.mark.parametrize("workflow,phrases", [
    ("resume-tailoring.md", ["Never label a skill", "skill bars", "academic", "do_not_claim"]),
    ("evaluation.md", ["basic familiarity", "working knowledge", "independent proficiency", "production experience",
                       "trainable"]),
    ("interview-prep.md", ["preparation checklist", "lab the user hasn't completed"]),
])
def test_playbooks_carry_the_rules(workflow, phrases):
    text = " ".join((ROOT / "workflows" / workflow).read_text(encoding="utf-8").split()).lower()
    assert [p for p in phrases if p.lower() not in text] == []


@pytest.mark.parametrize("draft", [
    "Austin | someone@docker.example | github.com/example-user",
    "Portfolio: https://linux.example/portfolio and www.excel.example",
])
def test_links_and_addresses_are_not_skill_claims(draft):
    p = prof(*(entry(s, verified=False, context=[]) for s in ("GitHub", "Docker", "Linux", "Excel")))
    assert check(draft, p)["ok"]


def test_a_skill_beside_a_link_is_still_flagged():
    p = prof(entry("GitHub", verified=False, context=[]))
    assert not check("Used GitHub daily: github.com/example-user", p)["ok"]
