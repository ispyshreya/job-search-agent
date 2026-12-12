"""Evaluation quality beyond overall accuracy, and a holdout set kept apart from tuning. Synthetic postings."""
import json

import pytest
import yaml

from jobsearch_agent import jobs, labeling, paths, profile as P
from jobsearch_agent.evalharness import run

from conftest import ROOT, run_cli


@pytest.fixture
def prof():
    return P.load(ROOT / "configuration" / "starter-it-security-south-florida.yaml")


GOOD = {"title": "Help Desk Technician", "company": "Acme", "location": "Miami, FL",
        "description": "Entry level troubleshooting, ticketing and Active Directory. Onsite."}
BAD = {"title": "Senior Security Architect", "company": "Acme", "location": "Austin, TX", "description": "Onsite."}


def entry(label, job, n, bucket=None):
    return {"id": f"e{n}", "label": label, "job": job, **({"bucket": bucket} if bucket else {})}


@pytest.fixture
def report(prof):
    items = [entry("apply", GOOD, 1), entry("skip", GOOD, 2), entry("apply", BAD, 3), entry("skip", BAD, 4),
             entry("unsure", GOOD, 5), entry("maybe", GOOD, 6)]
    return run(items, prof, buckets={"e1": "promising", "e2": "promising", "e3": "failure", "e4": "failure",
                                     "e5": "unknown", "e6": "borderline"})


def test_apply_recall_and_precision_show_raw_counts(report):
    m = report["metrics"]
    assert m["apply_recall"] == "1/2 (50%)" and m["recommendation_precision"] == "1/3 (33%)"


def test_apply_skip_disagreements_are_split_by_direction(report):
    m = report["metrics"]
    assert (m["you_apply_engine_skip"], m["you_skip_engine_apply"]) == (1, 1)


def test_false_exclusions_are_applies_or_maybes_the_engine_excluded(report):
    m = report["metrics"]
    assert m["false_exclusions"] == 1 and [d["title"] for d in report["false_exclusion_list"]] == [BAD["title"]]


def test_unsure_is_reported_and_left_out_of_the_denominators(report):
    assert report["unsure"] == 1 and report["labeled"] == 6 and report["label_agreement"] == "2/5"


def test_each_category_reports_its_own_counts(report):
    cats = report["per_category"]
    assert cats["promising"] == {"labeled": 2, "agreed": 1, "you": {"apply": 1, "maybe": 0, "skip": 1},
                                 "engine": {"apply": 2, "maybe": 0, "skip": 0}}
    assert cats["failure"]["agreed"] == 1 and cats["unknown"]["labeled"] == 0 and cats["borderline"]["labeled"] == 1


def test_empty_denominators_are_not_a_division_error(prof):
    m = run([entry("skip", BAD, 1)], prof)["metrics"]
    assert m["apply_recall"] == "0/0 (n/a)" and m["recommendation_precision"] == "0/0 (n/a)"


# ---- holdout ----

def pool():
    out = []
    for n in range(40):
        out.append(jobs.normalize({**GOOD, "company": f"Co {n}", "url": f"https://example.com/a{n}"}))
        out.append(jobs.normalize({**BAD, "company": f"Co {n}", "url": f"https://example.com/b{n}"}))
    return out


def test_holdout_sample_shares_nothing_with_the_tuning_sample(tmp_path, prof):
    dev = labeling.sample(pool(), prof, seed=1)
    (tmp_path / "session.json").write_text(json.dumps(dev))
    held = labeling.sample(pool(), prof, seed=2, exclude={i["id"] for i in dev})
    assert held and not {i["id"] for i in held} & {i["id"] for i in dev}


def test_holdout_has_its_own_files_and_resumes_separately(tmp_path, prof):
    answers = iter(["a", "q"])
    labeling.label(tmp_path, pool(), prof, ask=lambda _: next(answers), say=lambda _: None, seed=1)
    answers = iter(["s", "q"])
    labeling.label(tmp_path, pool(), prof, ask=lambda _: next(answers), say=lambda _: None, seed=2, name="holdout")
    assert (tmp_path / "labels.yaml").exists() and (tmp_path / "holdout-labels.yaml").exists()
    assert len(yaml.safe_load((tmp_path / "holdout-labels.yaml").read_text())) == 1
    dev = {i["id"] for i in labeling.load_session(tmp_path)}
    assert not dev & {i["id"] for i in labeling.load_session(tmp_path, "holdout")}


def test_holdout_report_withholds_item_detail_and_counts_each_run(home, capsys):
    run_cli("init", "--user", "me", "--name", "Test Person", "--template", "it-security-south-florida")
    folder = paths.profile_path("me").parent / "eval"
    folder.mkdir()
    (folder / "holdout-labels.yaml").write_text(yaml.safe_dump([entry("apply", BAD, 1)]))
    capsys.readouterr()
    for expected in (1, 2):
        run_cli("--user", "me", "eval", "--set", "holdout")
        out = json.loads(capsys.readouterr().out)
        assert out["times_evaluated"] == expected and "disagreements" not in out and out["disagreement_count"] == 1
        assert "do not tune" in out["warning"].lower()
