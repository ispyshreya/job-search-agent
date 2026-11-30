"""Workday public listings (read-only POST) and seeding the company registry. All HTTP is mocked."""
import datetime as dt
import json

import httpx
import pytest

from conftest import run_cli
from jobsearch_agent import discover, net, paths, profile as P
from jobsearch_agent.registry import Registry, load_seed

URL = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs"
BODY = {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "help desk"}


def client(handler):
    return net.Client(transport=httpx.MockTransport(handler), min_interval=0, sleep=lambda s: None)


def recorder(*responses):
    seen = []

    def handler(request):
        seen.append(request)
        return responses[min(len(seen), len(responses)) - 1]
    return handler, seen


def test_posts_only_paging_and_search_filters():
    handler, seen = recorder(httpx.Response(200, json={"total": 0, "jobPostings": []}))
    assert client(handler).post_json(URL, BODY)["total"] == 0
    request, = seen
    assert request.method == "POST" and json.loads(request.content) == BODY
    assert "cookie" not in request.headers and "authorization" not in request.headers


@pytest.mark.parametrize("url", [
    "https://api.lever.co/v0/postings/acme",
    "http://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs",
    "https://acme.wd5.myworkdayjobs.com/wday/cxs/other/External/jobs",
    "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/apply",
    "https://acme.wd5.myworkdayjobs.com/External/login",
    "https://acme.wd5.myworkdayjobs.com.evil.example/wday/cxs/acme/External/jobs",
    "https://evil.example/wday/cxs/acme/External/jobs",
    "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs?x=1",
])
def test_post_is_limited_to_the_listing_endpoint(url):
    handler, seen = recorder(httpx.Response(200, json={}))
    with pytest.raises(net.BlockedURL):
        client(handler).post_json(url, BODY)
    assert seen == []


@pytest.mark.parametrize("body", [
    {**BODY, "email": "a@b.example"},
    {**BODY, "searchText": "me@mail.example"},
    {**BODY, "appliedFacets": {"name": ["x"]}},
    {**BODY, "searchText": "x" * 101},
    {**BODY, "limit": "20"},
    {"searchText": "x"},
])
def test_post_body_cannot_carry_anything_else(body):
    handler, seen = recorder(httpx.Response(200, json={}))
    with pytest.raises(net.BlockedURL):
        client(handler).post_json(URL, body)
    assert seen == []


def test_post_does_not_follow_redirects():
    handler, seen = recorder(httpx.Response(302, headers={"Location": "https://evil.example/"}))
    with pytest.raises(net.BlockedURL):
        client(handler).post_json(URL, BODY)
    assert len(seen) == 1


def test_get_is_still_refused_for_workday():
    handler, seen = recorder(httpx.Response(200, json={}))
    with pytest.raises(net.BlockedURL):
        client(handler).get_json(URL)
    assert seen == []


def posting(n, **kw):
    return {"title": f"Help Desk Technician {n}", "externalPath": f"/job/Fort-Lauderdale-FL/Help-Desk_R-{n:04d}",
            "locationsText": "Fort Lauderdale, FL", "postedOn": "Posted Today", "bulletFields": [f"R-{n:04d}"], **kw}


def test_adapter_pages_searches_and_normalizes(monkeypatch):
    asked = []

    def post(url, body):
        asked.append((url, body["searchText"], body["offset"]))
        if body["searchText"] == "help desk":
            items = [posting(n) for n in range(body["offset"], min(body["offset"] + 20, 25))]
            return {"total": 25 if body["offset"] == 0 else 0, "jobPostings": items}
        return {"total": 1, "jobPostings": [posting(1)]}               # overlaps the first search
    monkeypatch.setattr(discover, "_post_json", post)
    found = discover.workday("acme.wd5/External", "Acme", queries=["help desk", "desktop support"])
    assert [a[1:] for a in asked] == [("help desk", 0), ("help desk", 20), ("desktop support", 0)]
    assert asked[0][0] == URL and len(found) == 25
    job = found[1]
    assert job["company"] == "Acme" and job["location"] == "Fort Lauderdale, FL"
    assert job["url"] == "https://acme.wd5.myworkdayjobs.com/External/job/Fort-Lauderdale-FL/Help-Desk_R-0001"
    assert job["posting_id"] == "workday:acme.wd5/External:Help-Desk_R-0001" and job["requisition_id"] == "R-0001"
    assert job["posted_date"] == dt.date.today().isoformat()
    assert job["verified"] is False and job["description"] == ""    # only the listing was read


def test_adapter_stops_after_two_pages(monkeypatch):
    offsets = []

    def post(url, body):
        offsets.append(body["offset"])
        return {"total": 5000, "jobPostings": [posting(body["offset"] + n) for n in range(20)]}
    monkeypatch.setattr(discover, "_post_json", post)
    discover.workday("acme.wd5/External", queries=["it"])
    assert offsets == [0, 20]


@pytest.mark.parametrize("text,path,expected", [
    ("2 Locations", "/job/Miami-FL/X_1", "Miami, FL"),
    ("Medical Campus", "/job/Miami-FL/X_1", "Medical Campus; Miami, FL"),
    ("Coral Gables, FL", "/job/Coral-Gables-FL/X_1", "Coral Gables, FL"),
    ("Remote", "/job/X_1", "Remote"),
])
def test_workday_locations(monkeypatch, text, path, expected):
    monkeypatch.setattr(discover, "_post_json", lambda u, b: {"total": 1, "jobPostings": [
        posting(1, locationsText=text, externalPath=path)]})
    assert discover.workday("acme.wd5/External")[0]["location"] == expected


@pytest.mark.parametrize("text,days", [("Posted Today", 0), ("Posted Yesterday", 1), ("Posted 5 Days Ago", 5),
                                       ("Posted 30+ Days Ago", 31), ("", None), ("Soon", None)])
def test_workday_posted_dates(text, days):
    expected = None if days is None else (dt.date.today() - dt.timedelta(days=days)).isoformat()
    assert discover.workday_date(text) == expected


@pytest.mark.parametrize("board", ["acme", "acme/External", "acme.wd5/", "a b.wd5/x", "acme.wd5/x/../y", "evil.example/x"])
def test_invalid_workday_ids_are_reported_without_a_request(monkeypatch, board):
    monkeypatch.setattr(discover, "_post_json", lambda u, b: pytest.fail("requested"))
    found, err = discover.fetch_source({"type": "workday", "id": board})
    assert found == [] and "board id" in err


def test_profile_accepts_a_workday_source(home):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    prof = P.load(paths.profile_path("me"))
    prof["search"]["sources"] = [{"type": "workday", "id": "acme.wd5/External"}]
    assert P.validate(prof) == []


def test_discover_searches_workday_with_profile_queries(home, monkeypatch, capsys):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    path = paths.profile_path("me")
    prof = P.load(path)
    prof["search"].update(sources=[{"type": "workday", "id": "acme.wd5/External"}], queries=["noc technician"])
    P.save(prof, path)
    run_cli("--user", "me", "profile", "approve")
    asked = []
    monkeypatch.setattr(discover, "_post_json",
                        lambda u, b: asked.append(b["searchText"]) or {"total": 0, "jobPostings": []})
    run_cli("--user", "me", "discover")
    assert asked == ["noc technician"]


# ---- seed list ----
def test_the_shipped_seed_list_is_well_formed():
    entries = load_seed()
    assert len(entries) >= 10
    keys = [(e["ats"], e["id"].lower()) for e in entries]
    assert len(set(keys)) == len(keys)
    for e in entries:
        assert e["ats"] in discover.ADAPTERS and discover.valid_board_id(e["ats"], e["id"])
        assert e["name"] and e["verified_on"] and e["evidence"].startswith("https://")


def test_seeding_fills_the_registry_once(home, capsys, tmp_path):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    seed = tmp_path / "seed.yaml"
    seed.write_text("boards:\n- {name: Acme, ats: greenhouse, id: acme, verified_on: '2026-11-30', "
                    "evidence: 'https://acme.example/careers'}\n", encoding="utf-8")
    capsys.readouterr()
    run_cli("--user", "me", "companies", "seed", "--file", str(seed))
    run_cli("--user", "me", "companies", "seed", "--file", str(seed))
    assert "1 added" in capsys.readouterr().out
    assert Registry(paths.companies_path("me")).boards() == [{"type": "greenhouse", "id": "acme", "name": "Acme"}]


@pytest.mark.parametrize("entry", [
    "{name: A, ats: icims, id: a}", "{name: A, ats: greenhouse, id: '../a'}", "{ats: greenhouse, id: a}",
])
def test_bad_seed_entries_are_refused(tmp_path, entry):
    seed = tmp_path / "seed.yaml"
    seed.write_text(f"boards:\n- {entry}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_seed(seed)


# ---- Workday rate limits every tenant together ----
def clocked(handler, **kw):
    now, sleeps = [100.0], []

    def sleep(seconds):
        sleeps.append(round(seconds, 2))
        now[0] += seconds
    return net.Client(transport=httpx.MockTransport(handler), sleep=sleep, clock=lambda: now[0], **kw), sleeps


def test_workday_tenants_share_one_slower_queue():
    handler, _ = recorder(httpx.Response(200, json={}))
    c, sleeps = clocked(handler)
    c.post_json(URL, BODY)
    c.post_json("https://other.wd1.myworkdayjobs.com/wday/cxs/other/Jobs/jobs", BODY)
    assert sleeps == [net.WORKDAY_INTERVAL] and net.WORKDAY_INTERVAL >= 2


def test_rate_limiting_waits_longer_before_retrying():
    handler, _ = recorder(httpx.Response(429), httpx.Response(429), httpx.Response(200, json={}))
    c, sleeps = clocked(handler, min_interval=0)
    c.post_json(URL, BODY)
    assert [s for s in sleeps if s >= 5] == [5, 10]


def test_rate_limit_error_is_named_as_such(monkeypatch):
    def limited(url, body):
        raise net.StatusError(429, url)
    monkeypatch.setattr(discover, "_post_json", limited)
    _, err = discover.fetch_source({"type": "workday", "id": "acme.wd5/External"})
    assert "rate limited" in err and "board id" not in err


@pytest.mark.parametrize("code,phrase", [(404, "wrong board id"), (503, "HTTP 503")])
def test_other_errors_keep_their_meaning(monkeypatch, code, phrase):
    def fail(url):
        raise net.StatusError(code, url)
    monkeypatch.setattr(discover, "_get_json", fail)
    assert phrase in discover.fetch_source({"type": "greenhouse", "id": "acme"})[1]


def test_a_rate_limited_search_keeps_what_was_already_found(monkeypatch):
    def post(url, body):
        if body["searchText"] == "second":
            raise net.StatusError(429, url)
        return {"total": 1, "jobPostings": [posting(1)]}
    monkeypatch.setattr(discover, "_post_json", post)
    found, err = discover.fetch_source({"type": "workday", "id": "acme.wd5/External", "queries": ["first", "second"]})
    assert len(found) == 1 and "rate limited" in err and "incomplete" in err


def test_persistent_rate_limiting_stops_further_workday_requests():
    handler, seen = recorder(httpx.Response(429))
    c = client(handler)
    for _ in range(2):
        with pytest.raises(net.StatusError):
            c.post_json(URL, BODY)
    assert len(seen) == net.ATTEMPTS
