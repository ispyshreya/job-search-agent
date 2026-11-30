"""Resilient, restricted fetching. All HTTP is mocked; nothing here touches the network."""
import httpx
import pytest

from jobsearch_agent import discover, net

URL = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"


def client(handler, **kw):
    sleeps = []
    kw.setdefault("min_interval", 0)
    c = net.Client(transport=httpx.MockTransport(handler), sleep=sleeps.append, **kw)
    return c, sleeps


def scripted(*responses):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        item = responses[min(len(calls), len(responses)) - 1]
        if isinstance(item, Exception):
            raise item
        return item
    return handler, calls


def test_returns_json():
    handler, _ = scripted(httpx.Response(200, json={"jobs": []}))
    assert client(handler)[0].get_json(URL) == {"jobs": []}


@pytest.mark.parametrize("first", [httpx.Response(429), httpx.Response(503), httpx.ConnectError("down")])
def test_retries_transient_failures_with_growing_delays(first):
    handler, calls = scripted(first, first, httpx.Response(200, json=[1]))
    c, sleeps = client(handler)
    assert c.get_json(URL) == [1]
    assert len(calls) == 3 and sleeps == sorted(sleeps) and sleeps[0] > 0


def test_honours_retry_after_up_to_a_cap():
    handler, _ = scripted(httpx.Response(429, headers={"Retry-After": "7"}),
                          httpx.Response(429, headers={"Retry-After": "9999"}), httpx.Response(200, json={}))
    c, sleeps = client(handler)
    c.get_json(URL)
    assert sleeps == [7, 30]


def test_gives_up_after_three_attempts():
    handler, calls = scripted(httpx.Response(500))
    with pytest.raises(net.StatusError) as err:
        client(handler)[0].get_json(URL)
    assert err.value.code == 500 and len(calls) == 3


def test_does_not_retry_a_missing_board():
    handler, calls = scripted(httpx.Response(404))
    with pytest.raises(net.StatusError):
        client(handler)[0].get_json(URL)
    assert len(calls) == 1


def test_spaces_requests_to_the_same_host():
    now = [100.0]
    sleeps = []

    def sleep(s):
        sleeps.append(round(s, 2))
        now[0] += s
    handler, _ = scripted(httpx.Response(200, json={}))
    c = net.Client(transport=httpx.MockTransport(handler), sleep=sleep, clock=lambda: now[0], min_interval=0.5)
    c.get_json(URL)
    c.get_json(URL)
    c.get_json("https://api.lever.co/v0/postings/acme")
    assert sleeps == [0.5]


@pytest.mark.parametrize("url", [
    "http://boards-api.greenhouse.io/v1/boards/acme/jobs",
    "https://127.0.0.1/admin",
    "https://169.254.169.254/latest/meta-data",
    "https://www.linkedin.com/jobs/view/1",
    "https://boards-api.greenhouse.io.evil.example/v1",
    "https://user:pw@api.lever.co/v0/postings/acme",
    "https://api.lever.co:8443/v0/postings/acme",
    "file:///etc/passwd",
])
def test_only_public_job_board_apis_are_requested(url):
    handler, calls = scripted(httpx.Response(200, json={}))
    with pytest.raises(net.BlockedURL):
        client(handler)[0].get_json(url)
    assert calls == []


@pytest.mark.parametrize("target", ["https://192.168.1.1/", "http://api.lever.co/x", "https://evil.example/jobs"])
def test_malicious_redirect_is_not_followed(target):
    handler, calls = scripted(httpx.Response(302, headers={"Location": target}), httpx.Response(200, json={}))
    with pytest.raises(net.BlockedURL):
        client(handler)[0].get_json(URL)
    assert calls == [URL]


def test_redirect_within_the_api_host_is_followed():
    handler, calls = scripted(httpx.Response(301, headers={"Location": "/v1/boards/acme2/jobs"}),
                              httpx.Response(200, json={"ok": 1}))
    assert client(handler)[0].get_json(URL) == {"ok": 1}
    assert calls[1].endswith("/v1/boards/acme2/jobs")


# ---- a failing source never stops the run ----
def fake_api(url):
    if "bad-status" in url:
        raise net.StatusError(404, url)
    if "bad-network" in url:
        raise httpx.ConnectError("down")
    if "bad-shape" in url:
        return ["not", "a", "board"]
    if "bad-bug" in url:
        raise ZeroDivisionError("unexpected")
    return {"jobs": [{"id": 5, "requisition_id": "R-1", "title": "Help Desk", "absolute_url": "https://g/5",
                      "location": {"name": "Davie, FL"}}]}


def test_every_kind_of_failure_is_contained(monkeypatch):
    monkeypatch.setattr(discover, "_get_json", fake_api)
    ids = ["bad-status", "good-one", "bad-network", "bad-shape", "bad-bug", "../escape", "good-two"]
    results = discover.fetch_all([{"type": "greenhouse", "id": i} for i in ids])
    assert [src["id"] for src, _, _ in results] == ids                      # order preserved
    assert [len(found) for _, found, _ in results] == [0, 1, 0, 0, 0, 0, 1]
    errors = {src["id"]: err for src, _, err in results if err}
    assert set(errors) == set(ids) - {"good-one", "good-two"}
    assert "HTTP 404" in errors["bad-status"] and "board id" in errors["../escape"]


@pytest.mark.parametrize("typ,payload,posting,req", [
    ("greenhouse", {"jobs": [{"id": 5, "requisition_id": "R-1", "title": "T"}]}, "greenhouse:acme:5", "R-1"),
    ("lever", [{"id": "ab-1", "text": "T"}], "lever:acme:ab-1", None),
    ("ashby", {"jobs": [{"id": "u-2", "title": "T"}]}, "ashby:acme:u-2", None),
    ("smartrecruiters", {"content": [{"id": "77", "refNumber": "REF9", "name": "T"}]},
     "smartrecruiters:acme:77", "REF9"),
])
def test_adapters_record_posting_and_requisition_ids(monkeypatch, typ, payload, posting, req):
    monkeypatch.setattr(discover, "_get_json", lambda url: payload)
    job = discover.ADAPTERS[typ]("acme")[0]
    assert job.get("posting_id") == posting and job.get("requisition_id") == req
    assert "id" not in job
