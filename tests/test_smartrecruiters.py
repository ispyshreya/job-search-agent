"""SmartRecruiters paging and posting details, and open/stale/undated listings. All HTTP is mocked."""
import datetime as dt
import json

import httpx
import pytest

from conftest import ROOT, run_cli
from jobsearch_agent import discover, jobs, net, paths, postings, profile as P
from jobsearch_agent.evaluate import evaluate
from jobsearch_agent.signals import open_status

LIST = "https://api.smartrecruiters.com/v1/companies/acme/postings"


def page(start, count, total):
    return {"totalFound": total, "offset": start, "limit": 100,
            "content": [{"id": str(i), "name": f"Help Desk Technician {i}", "refNumber": f"R{i}",
                         "releasedDate": "2026-12-01T00:00:00Z",
                         "location": {"city": "Davie", "region": "FL", "country": "us"}}
                        for i in range(start, start + count)]}


def serve(monkeypatch, handler, **kw):
    seen = []

    def wrapped(request):
        seen.append(str(request.url))
        return handler(request)
    client = net.Client(transport=httpx.MockTransport(wrapped), min_interval=0, sleep=lambda s: None, **kw)
    monkeypatch.setattr(net, "_default", client)
    return seen


# ---- paging ----

def test_pages_past_the_first_hundred_without_repeats(monkeypatch):
    def handler(request):
        offset = int(request.url.params.get("offset", 0))
        return httpx.Response(200, json=page(offset, 100 if offset < 200 else 50, 250))
    seen = serve(monkeypatch, handler)
    out = discover.smartrecruiters("acme", "Acme")
    assert len(out) == 250 and len({j["posting_id"] for j in out}) == 250
    assert [u.split("offset=")[1] for u in seen] == ["0", "100", "200"]


def test_paging_stops_at_the_page_cap_and_says_the_result_is_incomplete(monkeypatch):
    monkeypatch.setattr(discover, "SR_MAX_PAGES", 2)
    serve(monkeypatch, lambda r: httpx.Response(200, json=page(int(r.url.params.get("offset", 0)), 100, 900)))
    with pytest.raises(discover.Partial) as e:
        discover.smartrecruiters("acme", "Acme")
    assert len(e.value.found) == 200 and "of 900" in str(e.value)


def test_a_failure_on_a_later_page_keeps_what_was_read(monkeypatch):
    def handler(request):
        if int(request.url.params.get("offset", 0)) == 0:
            return httpx.Response(200, json=page(0, 100, 150))
        return httpx.Response(404)
    serve(monkeypatch, handler)
    with pytest.raises(discover.Partial) as e:
        discover.smartrecruiters("acme", "Acme")
    assert len(e.value.found) == 100


# ---- detail pages ----

def posting(i="7", company="acme"):
    return jobs.normalize({"title": "Help Desk Technician", "company": "Acme", "location": "Davie, FL",
                           "url": f"https://jobs.smartrecruiters.com/{company}/{i}", "description": "",
                           "posting_id": f"smartrecruiters:{company}:{i}"}, source=f"smartrecruiters:{company}")


DETAIL = {"jobAd": {"sections": {"jobDescription": {"text": "<p>Support users.</p>"},
                                 "qualifications": {"text": "<ul><li>1 year of help desk</li></ul>"}}}}


def test_details_fill_the_description_from_a_fixed_destination(monkeypatch):
    seen = serve(monkeypatch, lambda r: httpx.Response(200, json=DETAIL))
    job = posting()
    assert discover.enrich_smartrecruiters([job])["read"] == 1
    assert "Support users." in job["description"] and "1 year of help desk" in job["description"]
    assert seen == ["https://api.smartrecruiters.com/v1/companies/acme/postings/7"]


def test_details_respect_the_budget(monkeypatch):
    seen = serve(monkeypatch, lambda r: httpx.Response(200, json=DETAIL))
    items = [posting(str(i)) for i in range(30)]
    result = discover.enrich_smartrecruiters(items, budget=5)
    assert result["read"] == 5 and result["left_for_next_run"] == 25 and len(seen) == 5


def test_details_are_cached_and_deduplicated(monkeypatch):
    seen = serve(monkeypatch, lambda r: httpx.Response(200, json=DETAIL))
    discover.enrich_smartrecruiters([posting(), posting()])
    discover.enrich_smartrecruiters([posting()])
    assert len(seen) == 1


def test_postings_with_odd_ids_or_other_sources_are_never_requested(monkeypatch):
    seen = serve(monkeypatch, lambda r: httpx.Response(200, json=DETAIL))
    odd = posting("7/../../evil")
    other = jobs.normalize({"title": "T", "company": "C", "url": "https://boards.greenhouse.io/x/1",
                            "description": "", "posting_id": "greenhouse:x:1"}, source="greenhouse:x")
    done = posting("8")
    done["description"] = "already read"
    result = discover.enrich_smartrecruiters([odd, other, done])
    assert seen == [] and result["read"] == 0


def test_a_rate_limit_stops_the_detail_reads_without_failing_the_run(monkeypatch):
    seen = serve(monkeypatch, lambda r: httpx.Response(429, headers={"Retry-After": "7200"}))
    result = discover.enrich_smartrecruiters([posting("1"), posting("2"), posting("3")])
    assert result["read"] == 0 and result["stopped"] and len(seen) == 1


def test_response_urls_are_ignored(monkeypatch):
    serve(monkeypatch, lambda r: httpx.Response(200, json={**DETAIL, "postingUrl": "https://evil.example/x",
                                                           "applyUrl": "https://evil.example/apply"}))
    job = posting()
    discover.enrich_smartrecruiters([job])
    assert job["url"] == "https://jobs.smartrecruiters.com/acme/7"


# ---- the discover run reads details only for postings that could matter ----

def test_discover_reads_details_only_for_candidates_and_keeps_them(home, monkeypatch, capsys):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    path = paths.profile_path("me")
    p = P.load(path)
    p["search"]["sources"] = [{"type": "smartrecruiters", "id": "acme"}]
    p["search"]["read_posting_details"] = True
    p["evaluation"]["require_description"] = True
    P.save(p, path)
    run_cli("--user", "me", "profile", "approve")
    today = dt.date.today().isoformat()

    def listing(i, title, location="Davie, FL"):
        j = posting(str(i))
        j.update(title=title, location=location, posted_date=today, work_arrangement="onsite")
        return j
    monkeypatch.setattr(discover, "fetch_source", lambda s: ([
        listing(1, "Help Desk Technician"), listing(2, "Account Executive"),
        listing(3, "IT Support Specialist", "Tokyo, Japan")], None))
    seen = serve(monkeypatch, lambda r: httpx.Response(200, json=DETAIL))
    capsys.readouterr()
    run_cli("--user", "me", "discover", "--days", "0")
    out = json.loads(capsys.readouterr().out)
    assert seen == ["https://api.smartrecruiters.com/v1/companies/acme/postings/1"]   # not sales, not Tokyo
    assert out["details"] == {"read": 1, "failed": 0, "left_for_next_run": 0, "stopped": False}
    cached = postings.load(paths.postings_cache_path("me"))["smartrecruiters:acme"]["jobs"]
    assert any("Support users." in j["description"] for j in cached)
    assert [t["title"] for t in out["top"] if t["verdict"] in ("strong", "recommend")] == ["Help Desk Technician"]


# ---- open, stale and unverified listings ----

@pytest.fixture
def prof():
    p = P.load(ROOT / "configuration" / "starter-it-security-south-florida.yaml")
    p["evaluation"]["stale_days"] = 90
    return p


def aged(days):
    return jobs.normalize({"title": "Help Desk Technician", "company": "Acme", "location": "Davie, FL",
                           "work_arrangement": "onsite", "description": "Requirements\n- Communication skills",
                           "posted_date": (dt.date.today() - dt.timedelta(days=days)).isoformat()})


@pytest.mark.parametrize("days,expected", [(3, "current"), (89, "current"), (91, "stale"), (3000, "stale")])
def test_age_decides_open_status(prof, days, expected):
    assert open_status(aged(days), prof) == expected


def test_an_undated_posting_is_unverified_not_current(prof):
    j = aged(1)
    j["posted_date"] = None
    assert open_status(j, prof) == "undated"


def test_nothing_changes_unless_stale_days_is_set(prof):
    prof["evaluation"].pop("stale_days")
    assert open_status(aged(3000), prof) == "current"


def test_stale_postings_are_listed_apart_and_do_not_count_as_recommendations(home, monkeypatch, capsys):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    path = paths.profile_path("me")
    p = P.load(path)
    p["evaluation"]["stale_days"] = 90
    p["search"]["sources"] = [{"type": "greenhouse", "id": "a"}]
    P.save(p, path)
    run_cli("--user", "me", "profile", "approve")
    fresh, old = aged(2), aged(2000)
    fresh["url"], old["url"] = "https://x.example/1", "https://x.example/2"
    monkeypatch.setattr(discover, "fetch_source", lambda s: ([fresh, old], None))
    capsys.readouterr()
    run_cli("--user", "me", "discover", "--days", "0")
    out = json.loads(capsys.readouterr().out)
    assert [t["url"] for t in out["top"]] == ["https://x.example/1"]
    assert [t["url"] for t in out["stale_or_unverified"]] == ["https://x.example/2"]
    assert evaluate(old, p)["open_status"] == "stale"
