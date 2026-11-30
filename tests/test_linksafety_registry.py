"""Link safety (offline) and the company registry."""
import json

import pytest

from conftest import run_cli
from jobsearch_agent import discover, jobs, linksafety, paths, profile as P
from jobsearch_agent.registry import Registry
from jobsearch_agent.tracker import Tracker


@pytest.mark.parametrize("url", [
    "http://acme.example/jobs", "ftp://acme.example/x", "javascript:alert(1)", "data:text/html,hi",
    "https://localhost/x", "https://127.0.0.1/", "https://10.1.2.3/", "https://192.168.0.1/",
    "https://169.254.169.254/", "https://[::1]/", "https://[fd00::1]/", "https://8.8.8.8/",
    "https://2130706433/", "https://0x7f000001/", "https://127.1/", "https://intranet/", "https://printer.local/",
    "https://host.internal/", "https://user:pw@acme.example/", "https://acme.example:8080/", "https:///nohost",
    "https://[broken/",
])
def test_blocked_links(url):
    link = linksafety.check(url)
    assert link.status == "blocked" and link.reason


@pytest.mark.parametrize("url", [
    "https://linkedin-jobs.com/view", "https://www.linkedln.com/jobs", "https://indeed.com.apply-now.example/x",
    "https://greenhouse-careers.example/acme", "https://xn--lnkedin-9za.com/", "https://linkedın.com/",
    "https://myworkdayjobs.co/acme",
])
def test_lookalike_domains_are_suspicious(url):
    assert linksafety.check(url).status == "suspicious", linksafety.check(url)


@pytest.mark.parametrize("url", [
    "https://www.linkedin.com/comm/jobs/view/123?trk=x", "https://click.indeed.com/x", "https://www.ziprecruiter.com/k/a",
    "https://www.dice.com/job-detail/abc",
])
def test_job_board_links_are_recognised(url):
    link = linksafety.check(url)
    assert (link.status, link.kind) == ("ok", "board")


@pytest.mark.parametrize("url,ats,board", [
    ("https://boards.greenhouse.io/acme/jobs/1", "greenhouse", "acme"),
    ("https://job-boards.greenhouse.io/acme", "greenhouse", "acme"),
    ("https://boards.greenhouse.io/embed/job_app?for=acme&token=9", "greenhouse", "acme"),
    ("https://jobs.lever.co/acme/abc", "lever", "acme"),
    ("https://jobs.ashbyhq.com/acme", "ashby", "acme"),
    ("https://jobs.smartrecruiters.com/Acme1/7", "smartrecruiters", "Acme1"),
    ("https://acme.wd5.myworkdayjobs.com/en-US/External/job/x", "workday", "acme.wd5/External"),
])
def test_employer_ats_links(url, ats, board):
    link = linksafety.check(url)
    assert (link.status, link.kind, link.ats, link.board_id) == ("ok", "ats", ats, board)


@pytest.mark.parametrize("url", ["https://careers.acme.example/openings", "https://www.clever.com/jobs",
                                 "https://nice.com/careers"])
def test_ordinary_employer_links(url):
    link = linksafety.check(url)
    assert (link.status, link.kind) == ("ok", "other")


@pytest.mark.parametrize("url", ["https://jobs.lever.co/", "https://jobs.lever.co/..%2F..%2Fx"])
def test_unusable_board_ids_are_not_reported(url):
    assert linksafety.check(url).board_id is None


# ---- registry ----
def test_registry_records_once_and_persists(tmp_path):
    r = Registry(tmp_path / "companies.json")
    r.record("Acme", "greenhouse", "acme", "https://boards.greenhouse.io/acme")
    r.record("ACME", "greenhouse", "Acme")
    r.checked("greenhouse", "acme", 4)
    r.save()
    entry, = Registry(tmp_path / "companies.json").companies
    assert entry["name"] == "Acme" and entry["jobs_found"] == 4 and entry["last_checked"]


def test_registry_boards_only_include_supported_systems(tmp_path):
    r = Registry(tmp_path / "c.json")
    r.record("A", "greenhouse", "a")
    r.record("W", "workday", "w.wd1/External")
    r.record("I", "icims", "i")
    r.record("N", None, None, "https://n.example/careers")
    assert [b["id"] for b in r.boards()] == ["a", "w.wd1/External"]


def test_summary_counts_applications_and_interviews(tmp_path):
    r = Registry(tmp_path / "c.json")
    r.record("Acme, Inc.", "greenhouse", "acme")
    t = Tracker(tmp_path / "t.csv")
    for n, status in enumerate(["new", "applied", "interviewing"]):
        t.add({"company": "Acme", "title": f"T{n}", "url": f"https://a.example/{n}"}, status=status)
    entry, = r.summary(t)
    assert (entry["applications"], entry["interviews"]) == (2, 1)


TEMPLATE = "it-security-south-florida"


def test_discover_uses_and_updates_the_registry(home, capsys, monkeypatch):
    run_cli("init", "--user", "me", "--name", "Test", "--template", TEMPLATE)
    prof_path = paths.profile_path("me")
    prof = P.load(prof_path)
    prof["search"]["sources"] = [{"type": "greenhouse", "id": "alpha", "name": "Alpha"},
                                 {"type": "lever", "id": "off", "enabled": False}]
    P.save(prof, prof_path)
    run_cli("--user", "me", "profile", "approve")
    reg = Registry(paths.companies_path("me"))
    reg.record("Beta", "ashby", "beta")
    reg.record("Off", "lever", "off")
    reg.save()
    asked = []

    def fetch(src):
        asked.append((src["type"], src["id"]))
        found = jobs.normalize({"title": "Help Desk", "company": src["id"], "location": "Davie, FL",
                                "url": f"https://x.example/{src['id']}"})
        return [found], None
    monkeypatch.setattr(discover, "fetch_source", fetch)
    capsys.readouterr()
    run_cli("--user", "me", "discover")
    out = json.loads(capsys.readouterr().out)
    assert sorted(asked) == [("ashby", "beta"), ("greenhouse", "alpha")]      # disabled source stays off
    assert out["registry_boards_added"] == 1
    seen = {c["board_id"]: c for c in Registry(paths.companies_path("me")).companies}
    assert seen["alpha"]["jobs_found"] == 1 and seen["beta"]["last_checked"]

    asked.clear()
    run_cli("--user", "me", "discover", "--source", "greenhouse:alpha")       # ad-hoc: just that one
    assert asked == [("greenhouse", "alpha")]


def test_failed_board_keeps_the_run_going_and_is_reported(home, capsys, monkeypatch):
    run_cli("init", "--user", "me", "--name", "Test", "--template", TEMPLATE)
    prof_path = paths.profile_path("me")
    prof = P.load(prof_path)
    prof["search"]["sources"] = [{"type": "greenhouse", "id": "broken"}, {"type": "greenhouse", "id": "fine"}]
    P.save(prof, prof_path)
    run_cli("--user", "me", "profile", "approve")

    def api(url):
        if "broken" in url:
            raise RuntimeError("forced failure")
        return {"jobs": [{"id": 1, "title": "Help Desk Technician", "absolute_url": "https://x.example/1",
                          "location": {"name": "Davie, FL"}}]}
    monkeypatch.setattr(discover, "_get_json", api)
    capsys.readouterr()
    run_cli("--user", "me", "discover")
    out = json.loads(capsys.readouterr().out)
    assert out["stages"]["candidates"] == 1 and len(out["errors"]) == 1 and "broken" in out["errors"][0]
    checked = {c["board_id"]: c["last_checked"] for c in Registry(paths.companies_path("me")).companies}
    assert checked["fine"] and not checked["broken"]


def test_same_posting_from_two_sources_is_counted_once(home, capsys, monkeypatch):
    run_cli("init", "--user", "me", "--name", "Test", "--template", TEMPLATE)
    prof_path = paths.profile_path("me")
    prof = P.load(prof_path)
    prof["search"]["sources"] = [{"type": "greenhouse", "id": "a"}, {"type": "greenhouse", "id": "b"}]
    P.save(prof, prof_path)
    run_cli("--user", "me", "profile", "approve")
    same = jobs.normalize({"title": "Help Desk", "company": "Acme", "location": "Davie, FL",
                           "url": "https://x.example/1"})
    monkeypatch.setattr(discover, "fetch_source", lambda src: ([dict(same)], None))
    capsys.readouterr()
    run_cli("--user", "me", "discover", "--add")
    out = json.loads(capsys.readouterr().out)
    assert (out["stages"]["candidates"], out["stages"]["duplicates"]) == (1, 1)


def test_removing_a_profile_source_really_removes_it(tmp_path):
    r = Registry(tmp_path / "c.json")
    r.record("Alpha", "greenhouse", "alpha", origin="profile")
    assert r.boards() == []                      # the profile controls its own sources
    r.record("alpha", "greenhouse", "alpha")     # also seen in an alert: now tracked in its own right
    assert [b["id"] for b in r.boards()] == ["alpha"]
    r.record("Alpha", "greenhouse", "alpha", origin="profile")
    assert [b["id"] for b in r.boards()] == ["alpha"]
