"""`jsa eval label`: a blind, resumable sample of cached postings. Synthetic postings."""
import pytest
import yaml

from jobsearch_agent import jobs, labeling, profile as P
from jobsearch_agent.evalharness import run

from conftest import ROOT


@pytest.fixture
def prof():
    return P.load(ROOT / "configuration" / "starter-it-security-south-florida.yaml")


def make(n, title, location="Miami, FL", text="Onsite.", **kw):
    return [jobs.normalize({"title": title, "company": f"{title[:4]} Co {i}", "location": location,
                            "url": f"https://example.com/{title}/{location}/{i}".replace(" ", "-"),
                            "description": f"Requirements\n- {text}", **kw}) for i in range(n)]


@pytest.fixture
def pool():
    return (make(10, "Help Desk Technician", text="Troubleshooting and ticketing with Active Directory. Onsite.")
            + make(10, "Support Coordinator", text="10 years of experience. Onsite.") + make(10, "Pastry Chef")
            + make(10, "Help Desk Technician II", "Austin, TX") + make(10, "Desktop Support", "Tampa, FL"))


def test_sample_follows_the_quotas(prof, pool):
    items = labeling.sample(pool, prof, seed=1)
    counts = {b: sum(i["bucket"] == b for i in items) for b in labeling.QUOTAS}
    assert len(items) == 25 and counts == labeling.QUOTAS
    assert len({i["id"] for i in items}) == 25


def test_sample_is_shuffled_and_fills_shortfalls(prof, pool):
    items = labeling.sample(pool, prof, seed=1)
    assert [i["bucket"] for i in items] != sorted(i["bucket"] for i in items)
    assert len(labeling.sample(pool[:12], prof, seed=1)) == 12


def test_postings_without_a_description_are_left_out(prof):
    assert labeling.sample([jobs.normalize({"title": "Help Desk", "company": "A"})], prof) == []


def test_screen_shows_the_posting_and_nothing_the_engine_decided(prof, pool):
    job = labeling.sample(pool, prof, seed=1)[0]["job"]
    job.update(description="What you'll do\n- Answer calls\x1b[31m\nRequirements\n- Windows", pay_text="$20/hr")
    shown = labeling.render(job, 1, 25)
    for expected in (job["title"], job["company"], job["location"], "$20/hr", "Answer calls", "Windows"):
        assert expected in shown
    assert "\x1b" not in shown
    assert not any(w in shown.lower() for w in ("score", "verdict", "eligib", "tier", "bucket", "recommend"))


def session(tmp_path, prof, pool, keys):
    answers, out = iter(keys), []
    result = labeling.label(tmp_path, pool, prof, ask=lambda _: next(answers), say=out.append, seed=1)
    return result, "\n".join(out)


def saved(tmp_path):
    return yaml.safe_load((tmp_path / "labels.yaml").read_text(encoding="utf-8"))


def test_answers_are_saved_one_by_one_and_resumed(tmp_path, prof, pool):
    first, _ = session(tmp_path, prof, pool, ["a", "M", "x", "s", "q"])
    assert first == {"labeled": 3, "remaining": 22}
    assert [e["label"] for e in saved(tmp_path)] == ["apply", "maybe", "skip"]
    second, shown = session(tmp_path, prof, pool[:1], ["u", "q"])  # the sample is frozen, not redrawn
    assert second == {"labeled": 4, "remaining": 21} and "4 of 25" in shown
    assert saved(tmp_path)[-1]["label"] == "unsure"


def test_closing_the_input_keeps_progress(tmp_path, prof, pool):
    def ask(_):
        raise EOFError
    assert labeling.label(tmp_path, pool, prof, ask=ask, say=lambda _: None)["remaining"] == 25


def test_hand_written_labels_are_not_overwritten(tmp_path, prof, pool):
    (tmp_path / "labels.yaml").write_text(yaml.safe_dump([{"label": "skip", "job": {"title": "Mine"}}]))
    session(tmp_path, prof, pool, ["a", "q"])
    assert saved(tmp_path)[0]["job"]["title"] == "Mine" and len(saved(tmp_path)) == 2


def test_unsure_answers_are_not_counted_for_or_against(prof):
    r = run([{"label": "unsure", "job": {"title": "Help Desk Technician", "description": "Onsite."}}], prof)
    assert (r["label_agreement"], r["unsure"], r["disagreements"]) == ("0/0", 1, [])


def test_failure_sample_quotes_the_reason_and_hides_unlabeled_sample_items(tmp_path, prof, pool):
    session(tmp_path, prof, pool, ["q"])
    report = labeling.failures(tmp_path, pool, prof, limit=3)
    assert report["failed"] > 0
    hidden = {i["id"] for i in labeling.load_session(tmp_path)}
    assert all(labeling.item_id(e) not in hidden and e["reasons"] for e in report["examples"])
    assert report["examples"][0]["location"] == "Austin, TX"
