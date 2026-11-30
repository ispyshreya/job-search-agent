"""docs/safety.md, "Following links". DNS and HTTP are mocked; nothing leaves the machine."""
import json

import httpx
import pytest

from conftest import run_cli
from jobsearch_agent import alerts, linksafety, paths, profile as P, resolve
from jobsearch_agent.registry import Registry

PUBLIC = "93.184.216.34"


def dns(table=None):
    asked = []

    def lookup(host):
        asked.append(host)
        return (table or {}).get(host, [PUBLIC])
    return lookup, asked


def web(routes):
    seen = []

    def handler(request):
        seen.append(request)
        item = routes[request.headers["host"] + request.url.path]
        if isinstance(item, str):
            return httpx.Response(302, headers={"Location": item, "Set-Cookie": "id=1"})
        return httpx.Response(item)
    return httpx.MockTransport(handler), seen


def go(url, routes=None, table=None):
    lookup, asked = dns(table)
    transport, seen = web(routes or {})
    result = resolve.resolve(url, resolver=lookup, transport=transport)
    return result, seen, asked


def test_redirect_to_an_employer_job_board_resolves_without_requesting_it():
    result, seen, _ = go("https://t.acme.example/a",
                         {"t.acme.example/a": "https://boards.greenhouse.io/acme/jobs/7"})
    assert (result.status, result.ats, result.board_id) == ("employer_posting", "greenhouse", "acme")
    assert result.url == "https://boards.greenhouse.io/acme/jobs/7" and len(seen) == 1


def test_connects_to_the_checked_address_and_keeps_the_host_name():
    _, seen, asked = go("https://careers.acme.example/job", {"careers.acme.example/job": 200})
    request, = seen
    assert request.url.host == PUBLIC and request.headers["host"] == "careers.acme.example"
    assert request.extensions["sni_hostname"] == "careers.acme.example"
    assert asked == ["careers.acme.example"]                      # resolved once, then that address is used


def test_ipv6_addresses_can_be_pinned():
    address = "2606:2800:220:1:248:1893:25c8:1946"
    _, seen, _ = go("https://a.example/x", {"a.example/x": 200}, {"a.example": [address]})
    assert seen[0].url.host == address


def test_sends_no_cookies_or_credentials():
    _, seen, _ = go("https://a.example/1", {"a.example/1": "https://a.example/2", "a.example/2": 200})
    for request in seen:
        assert request.method == "GET"
        assert not {"cookie", "authorization", "referer"} & set(request.headers)


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.64.0.1",
                                     "0.0.0.0", "224.0.0.1", "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1",
                                     "64:ff9b::7f00:1", "2002:7f00:1::"])
def test_a_public_name_pointing_at_a_private_address_is_refused(address):
    result, seen, _ = go("https://sneaky.example/x", table={"sneaky.example": [address]})
    assert result.status == "unresolved" and "private or local" in result.reason and seen == []


def test_one_private_address_among_public_ones_is_enough_to_refuse():
    result, seen, _ = go("https://mixed.example/x", table={"mixed.example": [PUBLIC, "10.0.0.1"]})
    assert result.status == "unresolved" and seen == []


def test_a_name_that_does_not_resolve():
    result, seen, _ = go("https://gone.example/x", table={"gone.example": []})
    assert "did not resolve" in result.reason and seen == []


@pytest.mark.parametrize("target", [
    "http://acme.example/plain", "https://127.0.0.1/", "https://localhost/", "https://linkedin-jobs.example/x",
    "https://user:pw@acme.example/", "file:///etc/passwd",
])
def test_every_redirect_hop_is_checked(target):
    result, seen, _ = go("https://t.example/a", {"t.example/a": target})
    assert result.status == "unresolved" and len(seen) == 1


@pytest.mark.parametrize("target", [
    "https://www.linkedin.com/jobs/view/1", "https://lnkd.in/abc", "https://click.indeed.com/rc",
    "https://indeedemail.com/x", "https://www.ziprecruiter.com/k", "https://www.dice.com/job-detail/1",
])
def test_job_boards_are_never_requested(target):
    first, seen, asked = go(target)
    assert first.status == "unresolved" and "job board" in first.reason and seen == [] and asked == []
    via, seen, asked = go("https://t.example/a", {"t.example/a": target})
    assert "job board" in via.reason and len(seen) == 1 and asked == ["t.example"]


def test_tracking_parameters_and_addresses_are_removed_first():
    _, seen, _ = go("https://a.example/j?utm_source=x&gh_jid=5&email=me%40mail.example&u=me@mail.example&mc_eid=9",
                    {"a.example/j": 200})
    assert str(seen[0].url.query, "ascii") == "gh_jid=5"


@pytest.mark.parametrize("path", ["/confirm?t=1", "/account/verify/abc", "/email/opt-out", "/invite/accept",
                                  "/alerts/delete", "/unsubscribe/1", "/login?next=job"])
def test_links_that_would_perform_an_action_are_not_requested(path):
    result, seen, _ = go("https://a.example" + path)
    assert result.status == "unresolved" and "not requested" in result.reason and seen == []


def test_an_ordinary_page_stays_unresolved_with_its_address():
    result, _, _ = go("https://careers.acme.example/job/apply", {"careers.acme.example/job/apply": 200})
    assert result.status == "unresolved" and result.url == "https://careers.acme.example/job/apply"
    assert "no recognised job board" in result.reason


@pytest.mark.parametrize("code", [404, 500])
def test_error_pages(code):
    result, _, _ = go("https://a.example/x", {"a.example/x": code})
    assert result.status == "unresolved" and str(code) in result.reason


def test_redirect_loops_end():
    result, seen, _ = go("https://a.example/x", {"a.example/x": "https://a.example/x"})
    assert "too many redirects" in result.reason and len(seen) == resolve.MAX_HOPS


def test_network_failure_is_contained():
    def boom(request):
        raise httpx.ConnectError("down")
    result = resolve.resolve("https://a.example/x", resolver=lambda h: [PUBLIC], transport=httpx.MockTransport(boom))
    assert result.status == "unresolved" and "request failed" in result.reason


@pytest.mark.parametrize("url", ["https://lnkd.in/x", "https://media.licdn.com/x", "https://indeedmail.com/x"])
def test_board_owned_domains_are_recognised(url):
    assert linksafety.check(url).kind == "board"


# ---- through the review queue ----
def queued(path, url, kind="other", status="ok", key="k"):
    return {"key": key, "url": url, "kind": kind, "link_status": status, "resolution": "unresolved",
            "reason": "not resolved yet", "title": "Job"}


def test_review_resolve_updates_the_queue_without_discarding_anything(home, capsys, monkeypatch):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    run_cli("--user", "me", "profile", "approve")
    path = paths.review_queue_path("me")
    path.parent.mkdir(parents=True)
    entries = [queued(path, "https://t.example/good?token=SECRET", key="a"),
               queued(path, "https://t.example/bad", key="b"),
               queued(path, "https://www.linkedin.com/jobs/view/1", kind="board", key="c"),
               queued(path, "https://10.0.0.1/", status="blocked", key="d")]
    path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
    transport, seen = web({"t.example/good": "https://jobs.lever.co/acme/1", "t.example/bad": 404})
    monkeypatch.setattr(resolve, "system_resolver", lambda host: [PUBLIC])
    monkeypatch.setattr(resolve, "default_transport", lambda: transport)
    capsys.readouterr()
    run_cli("--user", "me", "review", "resolve")
    out = json.loads(capsys.readouterr().out)
    assert out["stages"] == {"queued": 4, "eligible": 2, "attempted": 2, "employer_postings": 1, "still_unresolved": 1}
    after = {e["key"]: e for e in alerts.load_queue(path)}
    assert len(after) == 4 and after["a"]["resolution"] == "employer_posting"
    assert after["a"]["resolved_url"] == "https://jobs.lever.co/acme/1" and after["b"]["attempted"]
    assert [c["board_id"] for c in Registry(paths.companies_path("me")).companies] == ["acme"]
    assert "SECRET" not in paths.history_path("me").read_text(encoding="utf-8")
    run_cli("--user", "me", "review", "resolve")                     # nothing is retried automatically
    assert len(seen) == 2


def test_review_resolve_needs_an_approved_profile(home):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    with pytest.raises(SystemExit, match="draft"):
        run_cli("--user", "me", "review", "resolve")
