"""Excluded roles, offline re-scoring, alert summary, claim limits and salary settings. Synthetic data only."""
import datetime as dt
import json

import pytest

from conftest import run_cli
from jobsearch_agent import alerts, config, discover, jobs, paths, profile as P
from jobsearch_agent.draftcheck import check
from jobsearch_agent.evaluate import evaluate
from jobsearch_agent.tracker import log_history

ROLES = ["Sales Representative", "Sales Development Representative", "Account Executive", "Inside Sales",
         "Collections Specialist", "Debt Collector", "Call Center Representative", "Recruiter",
         "Customer Success Manager"]
KEEP = ["technical support", "technical customer support", "application support", "IT support", "help desk",
        "systems administrator", "system administrator", "systems analyst"]


@pytest.fixture
def me(home):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    return paths.profile_path("me")


def edit(path, change):
    prof = P.load(path)
    change(prof)
    P.save(prof, path)
    assert P.validate(prof) == []
    return prof


def with_roles(path):
    return edit(path, lambda p: p["objectives"].update(role_titles_exclude=ROLES, role_titles_keep=KEEP))


def job(title, **kw):
    return jobs.normalize({"title": title, "company": "Acme", "location": "Davie, FL", **kw})


@pytest.mark.parametrize("title", ROLES + [
    "Account Executive, SMB - Japan", "Bilingual Collections Specialist", "Call-Center Representative",
    "Technical Recruiter", "Outbound Sales Representative (Software)", "INSIDE SALES Specialist",
])
def test_excluded_roles(me, title):
    ev = evaluate(job(title), with_roles(me))
    assert ev["verdict"] == "excluded"
    assert any(r.startswith("title is an excluded role") or "excluded word" in r for r in ev["excluded_because"])


@pytest.mark.parametrize("title", [
    "Salesforce Administrator", "Salesforce Support Specialist", "CRM Support Specialist", "CRM Systems Analyst",
    "Technical Customer Support Representative", "Customer Support Engineer", "Business Applications Support Analyst",
    "Application Support Analyst - Inside Sales Systems", "Inside Sales Systems Administrator",
    "Technical Support Call Center Representative", "Sales Systems Analyst", "Recruiting Systems Technician",
    "Data Collection Technician", "Help Desk Representative",
])
def test_legitimate_it_roles_are_kept(me, title):
    ev = evaluate(job(title), with_roles(me))
    assert ev["verdict"] != "excluded", ev["excluded_because"]


def test_keeping_a_role_does_not_override_other_exclusions(me):
    ev = evaluate(job("Senior Help Desk Technician"), with_roles(me))
    assert ev["verdict"] == "excluded"


def test_profiles_without_role_lists_are_unchanged(me):
    assert evaluate(job("Account Executive"), P.load(me))["verdict"] != "excluded"


def test_config_show_lists_roles_and_salary_settings(me):
    prof = edit(me, lambda p: p["objectives"]["compensation"].update(
        base_min=41000, preferred_min=48000, base_target=59000, strong_offer=70000, aspirational=90000,
        part_time_min_hourly=19, contract_preferred_hourly=27))
    s = {e["key"]: e for e in config.settings(prof)}
    assert s["objectives.role_titles_exclude"]["status"] == "inactive"
    assert s["objectives.compensation.targets"]["status"] == "reserved"
    assert s["objectives.compensation.targets"]["value"]["part_time_min_hourly"] == 19
    s = {e["key"]: e for e in config.settings(with_roles(me))}
    assert s["objectives.role_titles_exclude"]["status"] == s["objectives.role_titles_keep"]["status"] == "enforced"


@pytest.mark.parametrize("text,score_below_neutral", [("Pay: $36,000 per year", True), ("", False)])
def test_pay_only_ranks_and_unstated_pay_never_excludes(me, text, score_below_neutral):
    prof = edit(me, lambda p: p["objectives"]["compensation"].update(base_min=41000, base_target=59000))
    ev = evaluate(job("Help Desk Technician", description=text), prof)
    assert ev["verdict"] != "excluded"
    pay = next(b for b in ev["breakdown"] if b["criterion"] == "compensation")
    assert (pay["score"] == 0) is score_below_neutral


# ---------- claim limits ----------
LIMITS = ["Active Directory", "security clearance", "direct reports", "systems administration"]


@pytest.mark.parametrize("draft,hit", [
    ("Administered Active Directory for users.", "Active Directory"),
    ("Eligible for a Security\nClearance.", "security clearance"),
    ("Managed five direct reports.", "direct reports"),
    ("Three years of SYSTEMS ADMINISTRATION.", "systems administration"),
])
def test_do_not_claim_is_enforced(me, draft, hit):
    prof = edit(me, lambda p: p["background"].update(do_not_claim=LIMITS))
    assert hit in [i["value"] for i in check(draft, prof)["issues"] if i["type"] == "do_not_claim"]


def test_do_not_claim_matches_whole_phrases_only(me):
    prof = edit(me, lambda p: p["background"].update(do_not_claim=LIMITS))
    assert check("Targeting a Junior Systems Administrator role. Active in directory cleanup.", prof)["ok"]
    assert "Never claim: Active Directory" in P.summary_markdown(prof)


# ---------- cached postings ----------
def source_postings(src):
    today = dt.date.today().isoformat()
    old = (dt.date.today() - dt.timedelta(days=40)).isoformat()
    return [job("Help Desk Technician", url=f"https://x.example/{src['id']}/1", posted_date=today),
            job("Account Executive", url=f"https://x.example/{src['id']}/2", posted_date=old)], None


def discover_run(capsys, *extra):
    capsys.readouterr()
    run_cli("--user", "me", "discover", *extra)
    return json.loads(capsys.readouterr().out)


def prepared(me, monkeypatch, sources=("a", "b")):
    edit(me, lambda p: p["search"].update(sources=[{"type": "greenhouse", "id": s} for s in sources]))
    run_cli("--user", "me", "profile", "approve")
    monkeypatch.setattr(discover, "fetch_source", source_postings)


def test_rescoring_cached_postings_needs_no_network(me, monkeypatch, capsys):
    prepared(me, monkeypatch)
    discover_run(capsys)
    monkeypatch.setattr(discover, "fetch_source", lambda s: pytest.fail("fetched"))
    with_roles(me)
    out = discover_run(capsys, "--cached", "--days", "0")
    assert out["stages"] == {"seen": 4, "outside_recency_window": 0, "excluded": 2, "below_min_score": 0,
                             "duplicates": 0, "candidates": 2, "added": 0, "secondary_review": 0, "needs_description": 0}
    assert out["exclusion_reasons"] == {"title is an excluded role": 2}
    assert out["cached"]["sources"] == 2 and out["cached"]["oldest_fetch"]
    assert discover_run(capsys, "--cached")["stages"]["outside_recency_window"] == 2    # profile window still applies


def test_cached_rescoring_works_on_a_draft_profile_but_adding_does_not(me, monkeypatch, capsys):
    prepared(me, monkeypatch, ("a",))
    discover_run(capsys)
    P.mark_changed(me, "edit")
    assert discover_run(capsys, "--cached", "--days", "0")["stages"]["seen"] == 2
    with pytest.raises(SystemExit, match="draft"):
        run_cli("--user", "me", "discover", "--cached", "--add")


def test_a_failed_source_keeps_its_earlier_cache(me, monkeypatch, capsys):
    prepared(me, monkeypatch)
    discover_run(capsys)
    monkeypatch.setattr(discover, "fetch_source",
                        lambda s: ([], "failed") if s["id"] == "a" else source_postings(s))
    discover_run(capsys)
    assert discover_run(capsys, "--cached", "--days", "0")["stages"]["seen"] == 4


def test_a_partial_result_adds_to_the_cache(me, monkeypatch, capsys):
    prepared(me, monkeypatch, ("a",))
    discover_run(capsys)
    extra = job("NOC Technician", url="https://x.example/a/3")
    monkeypatch.setattr(discover, "fetch_source", lambda s: ([extra], "results are incomplete"))
    discover_run(capsys)
    assert discover_run(capsys, "--cached", "--days", "0")["stages"]["seen"] == 3


def test_no_cache_yet(me):
    with pytest.raises(SystemExit, match="No cached postings"):
        run_cli("--user", "me", "discover", "--cached")


# ---------- alert summary ----------
@pytest.mark.parametrize("a,b,same", [
    ("https://www.linkedin.com/comm/jobs/view/123?trackingId=a", "https://linkedin.com/jobs/view/123/?refId=b", True),
    ("https://www.indeed.com/rc/clk?jk=abc&from=x", "https://indeed.com/viewjob?jk=abc", True),
    ("https://www.dice.com/job-detail/ab-12?src=a", "https://dice.com/job-detail/ab-12", True),
    ("https://boards.greenhouse.io/acme/jobs/1?utm_source=x", "https://boards.greenhouse.io/acme/jobs/1", True),
    ("https://www.linkedin.com/jobs/view/123", "https://www.linkedin.com/jobs/view/124", False),
])
def test_the_same_job_is_recognised_across_alerts(a, b, same):
    assert (alerts.posting_key(a) == alerts.posting_key(b)) is same


def entry(key, url, resolution, reason, message="m1", **kw):
    return {"key": key, "message": message, "url": url, "resolution": resolution, "reason": reason, **kw}


def test_review_summary_reports_resolved_unresolved_duplicates_and_errors(me, capsys):
    queue = paths.review_queue_path("me")
    queue.parent.mkdir(parents=True)
    rows = [
        entry("1", "https://boards.greenhouse.io/acme/jobs/1", "employer_posting", "direct greenhouse link"),
        entry("2", "https://boards.greenhouse.io/acme/jobs/1?utm_source=y", "employer_posting", "direct", "m2"),
        entry("3", "https://www.linkedin.com/jobs/view/9", "unresolved", "linkedin link, not fetched; open it"),
        entry("4", "https://a.example/x", "unresolved", "request failed (ConnectError)", "m2"),
        entry("5", "", "unresolved", "no job links found in this message", "m3"),
    ]
    queue.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    log_history(paths.history_path("me"), {"event": "email_fetch_failed", "reason": "login failed"})
    log_history(paths.history_path("me"), {"event": "email_fetch", "validation_failures": 0})
    run_cli("--user", "me", "track", "add", "--job-file", _job_file(queue.parent))
    capsys.readouterr()
    run_cli("--user", "me", "review", "summary")
    out = json.loads(capsys.readouterr().out)
    assert out["mailbox_imports"] == 1 and out["messages"] == 3 and out["job_links"] == 4
    assert out["resolved_employer_postings"] == 1 and out["unresolved"] == 3
    assert out["duplicates"] == {"repeated_across_alerts": 1, "already_tracked": 1}
    assert out["errors"] == {"mailbox_failures": 1, "unreadable_files": 0, "links_that_failed": 1}
    assert out["unresolved_by_reason"]["no job links found in this message"] == 1


def _job_file(folder):
    path = folder / "tracked.json"
    path.write_text(json.dumps({"title": "T", "company": "Acme",
                                "url": "https://boards.greenhouse.io/acme/jobs/1"}), encoding="utf-8")
    return str(path)
