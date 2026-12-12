"""The scoring harness: hand labels against the engine, with reasons for each disagreement. Synthetic postings."""
import json

import pytest
import yaml

from jobsearch_agent import paths, profile as P
from jobsearch_agent.evalharness import run

from conftest import ROOT, run_cli


@pytest.fixture
def prof():
    return P.load(ROOT / "configuration" / "starter-it-security-south-florida.yaml")


GOOD = {"title": "Help Desk Technician", "company": "Acme", "location": "Miami, FL",
        "description": "Entry level troubleshooting, ticketing and Active Directory. Onsite."}
BAD = {"title": "Senior Security Architect", "company": "Acme", "location": "Austin, TX", "description": "Onsite."}


def labels(*items):
    return [{"label": l, "job": j, **extra} for l, j, extra in items]


def test_agreement_is_counted(prof):
    r = run(labels(("apply", GOOD, {}), ("skip", BAD, {})), prof)
    assert (r["labeled"], r["label_agreement"], r["disagreements"]) == (2, "2/2", [])


def test_disagreement_is_listed_with_reasons(prof):
    [d] = run(labels(("apply", BAD, {})), prof)["disagreements"]
    assert (d["you"], d["engine"], d["title"]) == ("apply", "skip", "Senior Security Architect")
    assert any("excluded word" in w for w in d["reasons"])


def test_eligibility_is_compared_separately(prof):
    posting = {**GOOD, "description": "An active Secret clearance is required."}
    r = run(labels(("skip", posting, {"eligibility": "fail"})), prof)
    assert r["eligibility_agreement"] == "0/1"
    [d] = [x for x in r["disagreements"] if x["about"] == "eligibility"]
    assert (d["you"], d["engine"]) == ("fail", "unknown") and "clearance" in d["reasons"][0]


@pytest.mark.parametrize("item,message", [
    ({"label": "yes", "job": GOOD}, "label"), ({"label": "apply"}, "job"),
    ({"label": "apply", "job": GOOD, "eligibility": "ok"}, "eligibility"),
])
def test_bad_label_entries_are_named(prof, item, message):
    with pytest.raises(ValueError, match=f"entry 1.*{message}"):
        run([item], prof)


def test_command_reads_the_private_label_file(home, tmp_path, capsys):
    run_cli("init", "--user", "me", "--name", "Test Person", "--template", "it-security-south-florida")
    folder = paths.profile_path("me").parent / "eval"
    folder.mkdir()
    (folder / "posting.txt").write_text("Troubleshooting and ticketing.", encoding="utf-8")
    entry = {"label": "apply", "job": {**GOOD, "description": None}, "description_file": "posting.txt"}
    (folder / "labels.yaml").write_text(yaml.safe_dump([entry]), encoding="utf-8")
    capsys.readouterr()
    run_cli("--user", "me", "eval")
    assert json.loads(capsys.readouterr().out)["labeled"] == 1


def test_command_explains_a_missing_label_file(home):
    run_cli("init", "--user", "me", "--name", "Test Person", "--template", "it-security-south-florida")
    with pytest.raises(SystemExit, match="labels.yaml"):
        run_cli("--user", "me", "eval")
