"""Respecting rate limits, caching, suspension, and the guarantee that tests stay offline. All HTTP is mocked."""
import json
import socket
import threading
import time
from email.utils import formatdate

import httpx
import pytest

from conftest import run_cli
from jobsearch_agent import discover, net, paths, resolve

BODY = {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "help desk"}
OK = {"total": 0, "jobPostings": []}


def url(tenant="acme"):
    return f"https://{tenant}.wd1.myworkdayjobs.com/wday/cxs/{tenant}/Jobs/jobs"


class Clock:
    def __init__(self):
        self.t, self.sleeps = 1_000_000.0, []

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(round(seconds, 2))
        self.t += seconds


def make(replies, clock=None, **kw):
    clock = clock or Clock()
    seen = []

    def handler(request):
        seen.append(request)
        item = replies[min(len(seen), len(replies)) - 1]
        return httpx.Response(200, json=OK) if item == 200 else item
    c = net.Client(transport=httpx.MockTransport(handler), sleep=clock.sleep, clock=clock, now=clock, **kw)
    return c, seen, clock


def limited(after=None):
    return httpx.Response(429, headers={"Retry-After": str(after)} if after is not None else {})


def test_only_one_workday_request_is_ever_in_flight(monkeypatch):
    monkeypatch.setattr(net, "WORKDAY_INTERVAL", 0.01)
    live, peak, guard = [0], [0], threading.Lock()

    def slow(request):
        with guard:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.15)
        with guard:
            live[0] -= 1
        return httpx.Response(200, json=OK)
    c = net.Client(transport=httpx.MockTransport(slow))
    threads = [threading.Thread(target=c.post_json, args=(url(f"t{n}"), BODY)) for n in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert peak[0] == 1


def test_spacing_is_conservative_and_counts_from_the_end_of_a_request():
    clock = Clock()

    def slow(request):
        clock.t += 3
        return httpx.Response(200, json=OK)
    c = net.Client(transport=httpx.MockTransport(slow), sleep=clock.sleep, clock=clock, now=clock)
    c.post_json(url("a"), BODY)
    c.post_json(url("b"), BODY)
    assert clock.sleeps == [net.WORKDAY_INTERVAL] and net.WORKDAY_INTERVAL >= 5


@pytest.mark.parametrize("header,wait", [("20", 20), (None, None)])
def test_a_short_retry_after_is_honoured_exactly(header, wait):
    c, seen, clock = make([limited(header), 200])
    c.post_json(url(), BODY)
    assert len(seen) == 2 and (wait or net.RATE_LIMIT_DELAY) in clock.sleeps and net.RATE_LIMIT_DELAY >= 30


def test_retry_after_as_a_date_is_honoured():
    clock = Clock()
    c, _, _ = make([limited(formatdate(clock.t + 40, usegmt=True)), 200], clock)
    c.post_json(url(), BODY)
    assert any(38 <= s <= 41 for s in clock.sleeps)


def test_a_long_retry_after_is_never_cut_short():
    c, seen, clock = make([limited(7200), 200])
    with pytest.raises(net.StatusError):
        c.post_json(url(), BODY)
    assert len(seen) == 1 and clock.sleeps == []
    clock.t += 7199
    with pytest.raises(net.Suspended):
        c.post_json(url(), BODY)
    assert len(seen) == 1
    clock.t += 2
    c.post_json(url(), BODY)
    assert len(seen) == 2


def test_repeated_limits_suspend_every_workday_tenant_without_requests():
    c, seen, _ = make([limited()])
    with pytest.raises(net.StatusError):
        c.post_json(url("a"), BODY)
    with pytest.raises(net.Suspended, match="suspended until"):
        c.post_json(url("b"), BODY)
    assert len(seen) == net.RATE_LIMIT_ATTEMPTS == 2


def test_suspension_survives_a_new_run_and_grows(tmp_path):
    clock = Clock()
    first, seen, _ = make([limited()], clock, state_dir=tmp_path)
    with pytest.raises(net.StatusError):
        first.post_json(url(), BODY)
    second, again, _ = make([200], clock, state_dir=tmp_path)
    with pytest.raises(net.Suspended):
        second.post_json(url(), BODY)
    assert again == []
    clock.t += net.SUSPEND_BASE + 1
    third, _, _ = make([limited()], clock, state_dir=tmp_path)
    with pytest.raises(net.StatusError):
        third.post_json(url(), BODY)
    clock.t += net.SUSPEND_BASE + 1                       # the second suspension is longer
    with pytest.raises(net.Suspended):
        make([200], clock, state_dir=tmp_path)[0].post_json(url(), BODY)


def test_success_after_a_suspension_resets_it(tmp_path):
    clock = Clock()
    with pytest.raises(net.StatusError):
        make([limited()], clock, state_dir=tmp_path)[0].post_json(url(), BODY)
    clock.t += net.SUSPEND_BASE + 1
    make([200], clock, state_dir=tmp_path)[0].post_json(url("b"), BODY)
    assert json.loads((tmp_path / "net-state.json").read_text()) == {}


def test_job_board_apis_are_suspended_too():
    c, seen, _ = make([limited(9000)])
    with pytest.raises(net.StatusError):
        c.get_json("https://api.lever.co/v0/postings/acme")
    with pytest.raises(net.Suspended):
        c.get_json("https://api.lever.co/v0/postings/other")
    assert len(seen) == 1


def test_successful_listings_are_cached_across_runs(tmp_path):
    clock = Clock()
    first, seen, _ = make([200], clock, state_dir=tmp_path)
    first.post_json(url(), BODY)
    second, again, _ = make([limited()], clock, state_dir=tmp_path)
    assert second.post_json(url(), BODY) == OK and again == []
    clock.t += net.CACHE_TTL + 1
    with pytest.raises(net.StatusError):
        second.post_json(url(), BODY)
    assert len(again) == 2


def test_cached_answers_are_served_while_suspended(tmp_path):
    clock = Clock()
    make([200], clock, state_dir=tmp_path)[0].post_json(url(), BODY)
    with pytest.raises(net.StatusError):
        make([limited()], clock, state_dir=tmp_path)[0].post_json(url("b"), BODY)
    c, seen, _ = make([200], clock, state_dir=tmp_path)
    assert c.post_json(url(), BODY) == OK and seen == []


def test_failures_are_not_cached():
    c, seen, _ = make([httpx.Response(404), 200])
    with pytest.raises(net.StatusError):
        c.post_json(url(), BODY)
    c.post_json(url(), BODY)
    assert len(seen) == 2


def test_each_run_has_a_workday_request_budget():
    c, seen, _ = make([200])
    for n in range(net.WORKDAY_REQUEST_BUDGET):
        c.post_json(url(f"t{n}"), BODY)
    with pytest.raises(net.Deferred, match="next run"):
        c.post_json(url("extra"), BODY)
    assert len(seen) == net.WORKDAY_REQUEST_BUDGET
    assert c.post_json(url("t0"), BODY) == OK                 # cached answers don't count


def test_workday_sources_are_read_one_at_a_time_while_others_continue(monkeypatch):
    live, peak, guard = [0], [0], threading.Lock()

    def fake(source):
        if source["type"] == "workday":
            with guard:
                live[0] += 1
                peak[0] = max(peak[0], live[0])
            time.sleep(0.05)
            with guard:
                live[0] -= 1
        return [source["id"]], None
    monkeypatch.setattr(discover, "fetch_source", fake)
    sources = [{"type": t, "id": str(n)} for n, t in enumerate(["workday", "lever", "workday", "ashby", "workday"])]
    results = discover.fetch_all(sources)
    assert peak[0] == 1 and [r[0]["id"] for r in results] == ["0", "1", "2", "3", "4"]
    assert [r[1] for r in results] == [["0"], ["1"], ["2"], ["3"], ["4"]]


@pytest.mark.parametrize("error,phrase", [
    (net.Suspended("workday is suspended until 15:00 after rate limiting"), "suspended until"),
    (net.Deferred("deferred to the next run"), "next run"),
])
def test_held_sources_are_explained(monkeypatch, error, phrase):
    def held(u, b):
        raise error
    monkeypatch.setattr(discover, "_post_json", held)
    assert phrase in discover.fetch_source({"type": "workday", "id": "acme.wd1/Jobs"})[1]


def test_least_recently_read_workday_boards_go_first(home, monkeypatch, capsys):
    from jobsearch_agent import profile as P
    from jobsearch_agent.registry import Registry
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    run_cli("--user", "me", "profile", "approve")
    reg = Registry(paths.companies_path("me"))
    for name, checked in (("a", "2026-01-03T00:00:00"), ("b", None), ("c", "2026-01-01T00:00:00")):
        reg.record(name, "workday", f"{name}.wd1/Jobs", origin="seed")["last_checked"] = checked
    reg.save()
    order = []
    monkeypatch.setattr(discover, "fetch_source", lambda s: order.append(s["name"]) or ([], None))
    run_cli("--user", "me", "discover")
    assert order == ["b", "c", "a"]


# ---- logs ----
def test_run_log_names_no_hosts_or_files(home, tmp_path, capsys, monkeypatch):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    run_cli("--user", "me", "profile", "approve")
    queue = paths.review_queue_path("me")
    queue.parent.mkdir(parents=True)
    queue.write_text(json.dumps({"key": "a", "url": "https://secretive-employer.example/j", "kind": "other",
                                 "link_status": "ok", "resolution": "unresolved", "reason": "x"}) + "\n")
    monkeypatch.setattr(resolve, "system_resolver", lambda host: ["93.184.216.34"])
    monkeypatch.setattr(resolve, "default_transport",
                        lambda: httpx.MockTransport(lambda r: httpx.Response(200)))
    run_cli("--user", "me", "review", "resolve")

    from jobsearch_agent import alerts

    def unreadable(path):
        raise PermissionError("denied")
    (tmp_path / "Your application to Secretive Employer.eml").write_text("x")
    monkeypatch.setattr(alerts, "parse", unreadable)
    capsys.readouterr()
    run_cli("--user", "me", "alerts", "import", str(tmp_path))
    assert "Secretive" in capsys.readouterr().out                     # you still see which file failed
    logged = paths.history_path("me").read_text(encoding="utf-8")
    assert "secretive" not in logged.lower() and '"validation_failures": 1' in logged


# ---- tests stay offline ----
def test_the_suite_blocks_and_records_live_connections(offline_guard):
    with pytest.raises(OSError):
        socket.getaddrinfo("boards-api.greenhouse.io", 443)
    with pytest.raises(OSError):
        socket.socket().connect(("93.184.216.34", 443))
    assert len(offline_guard) == 2
    offline_guard.clear()                                 # deliberate here; otherwise the test would fail
