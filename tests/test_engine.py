import datetime as dt
import json

import pytest

from conftest import EXAMPLES, FIXTURES, install_example, run_cli
from jobsearch_agent import discover, jobs, paths, profile as P
from jobsearch_agent.draftcheck import check
from jobsearch_agent.evaluate import evaluate as evaluate_job
from jobsearch_agent.links import search_links
from jobsearch_agent.report import followups, pipeline_report
from jobsearch_agent.schedule import TASKS, render
from jobsearch_agent.tracker import Tracker, norm_url


# ---------- parsing ----------
@pytest.mark.parametrize("text,lo,hi,period", [
    ("$120,000 - $150,000", 120000, 150000, "year"),
    ("$120K–$150K per year", 120000, 150000, "year"),
    ("$41 - $46 per hour", 41, 46, "hour"),
    ("Pay: $95,000", 95000, 95000, "year"),
])
def test_parse_pay(text, lo, hi, period):
    p = jobs.parse_pay(text)
    assert (p["pay_min"], p["pay_max"], p["pay_period"]) == (lo, hi, period)


def test_parse_years_travel_arrangement():
    d = "We need 5+ years of experience in sales. Travel up to 40% of the time. This is a hybrid role."
    assert jobs.parse_years(d) == 5
    assert jobs.parse_travel(d) == 40
    assert jobs.detect_arrangement(None, None, d) == "hybrid"
    assert jobs.detect_arrangement("Remote (US)") == "remote"
    assert jobs.parse_years("Founded 25 years ago.") is None


# ---------- tracker ----------
def test_tracker_dedupes_and_saves_atomically(tmp_path, mock_jobs):
    t = Tracker(tmp_path / "tracker.csv")
    row, created = t.add(mock_jobs["j01"])
    assert created
    t.save()
    twin = dict(mock_jobs["j01"], url=mock_jobs["j01"]["url"] + "?utm_source=x&gh_src=abc")
    assert t.add(twin)[1] is False                       # same URL minus tracking params
    renamed = dict(mock_jobs["j01"], url="", company="Paystream, Inc.")
    assert t.add(renamed)[1] is False                    # same company+title
    t.save()
    t2 = Tracker(tmp_path / "tracker.csv")
    assert len(t2.rows) == 1
    assert list((tmp_path / "backups").glob("tracker-*.csv"))


def test_norm_url_keeps_real_ids():
    assert norm_url("https://www.x.com/jobs?gh_jid=12&utm_source=li") == "https://x.com/jobs?gh_jid=12"


def test_tracker_status_rules(tmp_path, mock_jobs):
    t = Tracker(tmp_path / "t.csv")
    row, _ = t.add(mock_jobs["j03"])
    with pytest.raises(ValueError):
        t.update(row["id"], status="applied, waiting")   # status must be a clean word
    t.update(row["id"], status="applied", note="submitted via site")
    assert row["status"] == "applied" and row["status_date"] == dt.date.today().isoformat()
    assert "submitted via site" in row["notes"]


def test_extra_tracker_fields(tmp_path, mock_jobs):
    t = Tracker(tmp_path / "t.csv", ["license_required"])
    row, _ = t.add(mock_jobs["j07"])
    assert row["license_required"] == "RN"


# ---------- follow-ups & reports ----------
def test_followups_and_report(tmp_path, mock_jobs):
    prof = P.load(EXAMPLES / "new-grad-marketing.yaml")
    t = Tracker(tmp_path / "t.csv")
    old = (dt.date.today() - dt.timedelta(days=9)).isoformat()
    r1, _ = t.add(mock_jobs["j03"]); t.update(r1["id"], status="applied", status_date=old)
    r2, _ = t.add(mock_jobs["j04"]); t.update(r2["id"], deadline=(dt.date.today() + dt.timedelta(days=2)).isoformat())
    r3, _ = t.add(mock_jobs["j01"]); t.update(r3["id"], status="applied")
    due = {d["id"]: d["why"] for d in followups(t, prof)}
    assert "applied 9 days ago" in due[r1["id"]]
    assert "deadline" in due[r2["id"]]
    assert r3["id"] not in due
    md = pipeline_report(t, prof)
    assert "Pipeline by status" in md and "Follow-ups and deadlines" in md and "Jordan" in md


# ---------- draft check (never invent) ----------
def test_draft_check_catches_invented_claims():
    prof = P.load(EXAMPLES / "healthcare-admin.yaml")
    honest = "I manage a 32-bed unit with 55 staff and a $6.1M budget, and cut overtime 22%."
    assert check(honest, prof)["ok"]
    padded = "I manage a 40-bed unit with 55 staff, cut overtime 35%, and hold a PMP."
    issues = {i["value"] for i in check(padded, prof)["issues"]}
    assert {"40", "35%", "PMP"} <= issues
    leaky = "Honestly I'm considering leaving nursing entirely."
    assert any(i["type"] == "private_topic" for i in check(leaky, prof)["issues"])


def test_draft_check_flags_unverified_facts():
    prof = P.load(EXAMPLES / "new-grad-marketing.yaml")
    prof["background"]["facts"].append({"id": "f9", "text": "Ran a campaign with 12 influencers", "source": "inferred", "verified": False})
    res = check("I ran a campaign with 12 influencers.", prof)
    assert any(i["problem"] == "uses an UNVERIFIED fact" for i in res["issues"])


def test_draft_check_allows_numbers_from_the_posting():
    prof = P.load(EXAMPLES / "construction-pm.yaml")
    job_text = "Projects over $50M across 14 hospitals"
    assert check("I'd love to help deliver your 14 hospitals.", prof, job_text)["ok"]


# ---------- links & schedules ----------
def test_search_links_never_automate_linkedin():
    prof = P.load(EXAMPLES / "software-engineer-remote.yaml")
    links = search_links(prof)
    assert {l["board"] for l in links} == {"linkedin", "builtin", "wellfound"}
    li = next(l for l in links if l["board"] == "linkedin")
    assert li["url"].startswith("https://www.linkedin.com/jobs/search/?keywords=") and "f_WT=2" in li["url"]


@pytest.mark.parametrize("task", list(TASKS))
def test_schedule_prompts_are_self_contained_and_safe(task, home):
    uid = install_example("new-grad-marketing")
    text = render(task, uid)
    assert "must NOT submit applications" in text
    assert "jsa.py" in text and f"--user {uid}" in text
    assert "profile.yaml" in text
    if task == "inbox-check":
        assert "ONLY read/search tools" in text and "FULL body" in text


# ---------- discovery adapters (mocked network) ----------
def test_adapters_normalize(monkeypatch):
    payloads = {
        "greenhouse": {"jobs": [{"title": "Planner", "location": {"name": "Austin, TX"}, "absolute_url": "https://g/1",
                                 "updated_at": "2026-01-02T00:00:00Z", "content": "&lt;p&gt;3+ years of experience. $90,000 - $110,000&lt;/p&gt;"}]},
        "lever": [{"text": "Planner", "categories": {"location": "Remote", "commitment": "Full-time"}, "hostedUrl": "https://l/1",
                   "createdAt": 1767312000000, "descriptionPlain": "2 years of experience", "lists": [],
                   "workplaceType": "remote", "salaryRange": {"min": 80000, "max": 95000, "currency": "USD", "interval": "per-year-salary"}}],
        "ashby": {"jobs": [{"title": "Planner", "location": "Denver", "jobUrl": "https://a/1", "publishedAt": "2026-01-03",
                            "descriptionPlain": "Hybrid role", "workplaceType": "Hybrid",
                            "compensation": {"compensationTierSummary": "$100K – $120K"}}]},
        "smartrecruiters": {"content": [{"id": "77", "name": "Planner", "location": {"city": "Boston", "region": "MA", "country": "us", "remote": False},
                                         "releasedDate": "2026-01-04T00:00:00Z", "ref": "https://api/77"}]},
    }
    current = {}
    monkeypatch.setattr(discover, "_get_json", lambda url: current["p"])
    for typ, payload in payloads.items():
        current["p"] = payload
        out = discover.ADAPTERS[typ]("acme", "Acme")
        assert len(out) == 1
        j = out[0]
        assert j["title"] == "Planner" and j["company"] == "Acme" and j["verified"] is True
        assert j["source"] == f"{typ}:acme"
    current["p"] = payloads["greenhouse"]
    gh = discover.greenhouse("acme")[0]
    assert (gh["pay_min"], gh["pay_max"], gh["years_required"]) == (90000, 110000, 3)
    current["p"] = payloads["lever"]
    assert discover.lever("acme")[0]["work_arrangement"] == "remote"
    current["p"] = payloads["ashby"]
    assert discover.ashby("acme")[0]["pay_max"] == 120000


def test_discover_command_end_to_end(home, monkeypatch, capsys):
    uid = install_example("construction-pm")
    raw = json.loads((FIXTURES / "jobs.json").read_text())
    monkeypatch.setattr(discover, "fetch_source", lambda src: ([jobs.normalize(j, "greenhouse:mock") for j in raw], None))
    prof_path = paths.profile_path(uid)
    prof = P.load(prof_path)
    prof["search"]["sources"] = [{"type": "greenhouse", "id": "mock"}]
    P.save(prof, prof_path)
    run_cli("--user", uid, "discover", "--add")
    out = json.loads(capsys.readouterr().out)
    assert out["added_to_tracker"] == 1 and out["top"][0]["title"].startswith("Project Manager")
    run_cli("--user", uid, "discover", "--add")            # second run: everything is a duplicate
    out2 = json.loads(capsys.readouterr().out)
    assert out2["added_to_tracker"] == 0 and out2["duplicates_skipped"] >= 1
    hist = [json.loads(l) for l in paths.history_path(uid).read_text().splitlines()]
    assert len(hist) == 2 and hist[0]["event"] == "discover"


def test_discover_refuses_draft_profile(home):
    uid = install_example("construction-pm")
    P.mark_changed(paths.profile_path(uid), "edit")
    with pytest.raises(SystemExit, match="draft"):
        run_cli("--user", uid, "discover")


def test_track_and_evaluate_cli(home, tmp_path, capsys):
    uid = install_example("healthcare-admin")
    job_file = tmp_path / "job.json"
    job_file.write_text(json.dumps(json.loads((FIXTURES / "jobs.json").read_text())[6]))
    run_cli("--user", uid, "evaluate", "--job-file", str(job_file))
    ev = json.loads(capsys.readouterr().out)
    assert ev["verdict"] == "strong"
    run_cli("--user", uid, "track", "add", "--job-file", str(job_file), "--fit-score", "9", "--why", "dream unit")
    added = json.loads(capsys.readouterr().out)[0]
    assert added["created"]
    run_cli("--user", uid, "track", "add", "--job-file", str(job_file))
    assert json.loads(capsys.readouterr().out)[0]["duplicate_of_existing"]
    run_cli("--user", uid, "track", "update", added["id"], "--status", "interviewing", "--note", "phone screen Tue")
    row = json.loads(capsys.readouterr().out)
    assert row["status"] == "interviewing" and row["fit_score"] == "9.0"


# ---------- regressions found by the skill acceptance test ----------
def test_cli_track_add_sets_status_and_update_accepts_why(home, tmp_path, capsys):
    uid = install_example("construction-pm")
    job_file = tmp_path / "job.json"
    job_file.write_text(json.dumps(json.loads((FIXTURES / "jobs.json").read_text())[4]))
    run_cli("--user", uid, "track", "add", "--job-file", str(job_file))
    rid = json.loads(capsys.readouterr().out)[0]["id"]
    run_cli("--user", uid, "track", "list", "--json")
    assert json.loads(capsys.readouterr().out)[0]["status"] == "new"
    run_cli("--user", uid, "track", "update", rid, "--why", "ground-up healthcare", "--fit-score", "8.5")
    row = json.loads(capsys.readouterr().out)
    assert row["why_fit"] == "ground-up healthcare" and row["fit_score"] == "8.5"


def test_empty_tracker_list_says_so(home, capsys):
    uid = install_example("construction-pm")
    run_cli("--user", uid, "track", "list")
    assert "No jobs tracked yet" in capsys.readouterr().out


def test_draft_check_catches_inflated_years_and_unearned_credentials():
    prof = P.load(EXAMPLES / "construction-pm.yaml")            # 6 years; PMP in progress
    issues = {i["type"] for i in check("I bring 9 years of experience and I am PMP certified.", prof)["issues"]}
    assert {"years", "credential_status"} <= issues
    assert check("I have 6 years of experience and I'm a PMP candidate.", prof)["ok"]


def test_unknowns_reported_even_without_matching_criterion(mock_jobs):
    prof = P.load(EXAMPLES / "construction-pm.yaml")            # restricts arrangements; no arrangement criterion
    job = dict(mock_jobs["j05"], work_arrangement="unknown")
    ev = evaluate_job(job, prof)
    assert any("remote/onsite" in u for u in ev["unknowns"])
    assert ev["weighted_score"] >= ev["rule_score"]



# ---------- regressions found by the onboarding acceptance test ----------
def test_cli_accepts_user_after_subcommand(home, capsys):
    run_cli("init", "--user", "zed", "--name", "Zed Q")
    assert paths.profile_path("zed").exists()


def test_pay_floor_rules_use_normalized_pay(mock_jobs):
    prof = P.load(EXAMPLES / "licensed-electrician.yaml")
    prof["evaluation"]["hard_filters"].append({"field": "pay_max_annual", "op": "lt", "value": 60000, "reason": "floor"})
    assert evaluate_job(mock_jobs["j11"], prof)["verdict"] != "excluded"    # $46/hr = ~$95,680/yr
    assert evaluate_job(mock_jobs["j08"], prof)["excluded_because"]          # $25/hr = $52,000/yr


def test_years_parse_takes_the_main_requirement():
    assert jobs.parse_years("3+ years of experience required, with at least 2 years in management experience.") == 3


def test_phone_extraction_keeps_area_code_parenthesis():
    from jobsearch_agent.extract import contact_hints
    assert contact_hints("Riley | (555) 014-7781 | x")["phone"] == "(555) 014-7781"


def test_yaml_errors_are_reported_not_crashed(home, capsys):
    uid = install_example("construction-pm")
    paths.profile_path(uid).write_text("user: {id: sam\n  broken", encoding="utf-8")
    with pytest.raises(SystemExit):
        run_cli("--user", uid, "profile", "validate")
    out = json.loads(capsys.readouterr().out)
    assert out["valid"] is False and "line" in out["errors"][0]


def test_summary_lists_facts_for_confirmation():
    md = P.summary_markdown(P.load(EXAMPLES / "new-grad-marketing.yaml"))
    assert "✓ Grew Instagram followers 35%" in md and "? May have helped plan" in md
