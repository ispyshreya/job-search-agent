"""Bounded responses, timeouts, connection-level destination checks and Workday description reads.
All HTTP is mocked; nothing here touches the network."""
import httpx
import pytest

from jobsearch_agent import discover, jobs, net

WD = "https://acme.wd1.myworkdayjobs.com"
GOOD = f"{WD}/wday/cxs/acme/Careers/job/Miami-FL/Help-Desk-Technician_JR100"
SR = "https://api.smartrecruiters.com/v1/companies/acme/postings/7"


def client(handler, **kw):
    sleeps = []
    kw.setdefault("min_interval", 0)
    return net.Client(transport=httpx.MockTransport(handler), sleep=sleeps.append, **kw), sleeps


# ---- the shape of a detail request ----

@pytest.mark.parametrize("url", [GOOD, SR])
def test_the_two_detail_shapes_are_allowed(url):
    assert net.check_detail(url)


@pytest.mark.parametrize("url", [
    GOOD.replace("https", "http"),
    GOOD + "?q=1",
    GOOD + "#x",
    GOOD.replace("acme.wd1", "evil.example/acme.wd1"),
    GOOD.replace("/cxs/acme/", "/cxs/other/"),                       # tenant must match the host
    GOOD.replace("/job/Miami-FL", "/job/../Miami-FL"),
    GOOD.replace("/job/Miami-FL", "/job/%2e%2e/Miami-FL"),
    GOOD.replace("/job/", "/jobs/"),
    GOOD.replace(".com/", ".com:8443/"),
    GOOD.replace("https://", "https://user:pw@"),
    f"{WD}/Careers/job/Miami-FL/Help_JR100",                          # a public page, not the detail endpoint
    "https://api.smartrecruiters.com/v1/companies/acme/postings/7/../8",
    "https://api.smartrecruiters.com/v1/companies/acme/postings?limit=100",
    "https://boards-api.greenhouse.io/v1/boards/acme/jobs/1",
    "https://169.254.169.254/latest/meta-data",
])
def test_everything_else_is_refused_before_any_request(url):
    with pytest.raises(net.BlockedURL):
        net.check_detail(url)


# ---- bounded responses and time ----

def test_an_oversized_declared_body_is_refused_unread():
    c, _ = client(lambda r: httpx.Response(200, headers={"content-length": "999999999"}, content=b"{}"))
    with pytest.raises(net.TooLarge):
        c.get_json("https://boards-api.greenhouse.io/v1/boards/acme/jobs")


def test_an_oversized_streamed_body_is_cut_off():
    c, _ = client(lambda r: httpx.Response(200, content=b"x" * (net.MAX_BYTES + 10)))
    with pytest.raises(net.TooLarge):
        c.get_json("https://boards-api.greenhouse.io/v1/boards/acme/jobs")


def test_a_detail_has_a_smaller_limit_than_a_listing():
    body = b'{"x": "' + b"a" * (net.DETAIL_MAX_BYTES + 1) + b'"}'
    c, _ = client(lambda r: httpx.Response(200, content=body))
    with pytest.raises(net.TooLarge):
        c.get_detail(SR)
    assert len(body) < net.MAX_BYTES


def test_a_decompressed_body_is_what_counts():
    import gzip
    packed = gzip.compress(b'{"x": "' + b"a" * (net.DETAIL_MAX_BYTES * 2) + b'"}')
    assert len(packed) < net.DETAIL_MAX_BYTES
    c, _ = client(lambda r: httpx.Response(200, headers={"content-encoding": "gzip"}, content=packed))
    with pytest.raises(net.TooLarge):
        c.get_detail(SR)


def test_the_connection_timeouts_are_bounded():
    t = net.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))._http.timeout
    assert all(v is not None and v <= 20 for v in (t.connect, t.read, t.write, t.pool))


def test_a_slow_trickle_is_stopped_by_the_overall_deadline():
    now = [0.0]

    def body():
        for _ in range(50):
            now[0] += 5.0
            yield b" "
    c, _ = client(lambda r: httpx.Response(200, content=body()), clock=lambda: now[0])
    with pytest.raises(net.TimedOut):
        c.get_json("https://boards-api.greenhouse.io/v1/boards/acme/jobs")


# ---- the destination is checked on the connection itself ----

class Recorder:
    def __init__(self):
        self.connected = []

    def connect_tcp(self, host, port, **kw):
        self.connected.append(host)
        return "stream"


def test_a_name_that_resolves_to_a_private_address_is_never_connected():
    rec = Recorder()
    backend = net.GuardedBackend(resolver=lambda h: ["10.0.0.7"], inner=rec)
    with pytest.raises(net.BlockedURL):
        backend.connect_tcp("api.smartrecruiters.com", 443)
    assert rec.connected == []


def test_one_private_answer_among_public_ones_blocks_the_connection():
    rec = Recorder()
    backend = net.GuardedBackend(resolver=lambda h: ["93.184.216.34", "127.0.0.1"], inner=rec)
    with pytest.raises(net.BlockedURL):
        backend.connect_tcp("api.smartrecruiters.com", 443)
    assert rec.connected == []


def test_the_connection_goes_to_the_address_that_was_checked():
    rec = Recorder()
    backend = net.GuardedBackend(resolver=lambda h: ["93.184.216.34"], inner=rec)
    backend.connect_tcp("api.smartrecruiters.com", 443)
    assert rec.connected == ["93.184.216.34"]


@pytest.mark.parametrize("literal", ["127.0.0.1", "169.254.169.254", "::1", "192.168.1.5"])
def test_a_literal_private_address_is_refused(literal):
    rec = Recorder()
    with pytest.raises(net.BlockedURL):
        net.GuardedBackend(resolver=lambda h: [], inner=rec).connect_tcp(literal, 443)
    assert rec.connected == []


def test_the_real_client_uses_the_guarded_backend_and_ignores_proxy_settings():
    c = net.Client()
    assert isinstance(c._http._transport._pool._network_backend, net.GuardedBackend)
    assert c._http._trust_env is False


# ---- Workday description reads ----

def job(path="/job/Miami-FL/Help-Desk-Technician_JR100", tenant="acme", site="Careers"):
    return jobs.normalize({"title": "Help Desk Technician", "company": "Acme", "location": "Miami, FL",
                           "url": f"https://{tenant}.wd1.myworkdayjobs.com/{site}{path}", "description": ""},
                          source=f"workday:{tenant}.wd1/{site}")


DETAIL = {"jobPostingInfo": {"jobDescription": "<p>Support users.</p><ul><li>1 year of help desk</li></ul>"}}


def serve(monkeypatch, handler, **kw):
    seen = []

    def wrapped(request):
        seen.append(str(request.url))
        return handler(request)
    c, sleeps = client(wrapped, **kw)
    monkeypatch.setattr(net, "_default", c)
    return seen, sleeps


def test_a_workday_description_is_read_from_the_detail_endpoint(monkeypatch):
    seen, sleeps = serve(monkeypatch, lambda r: httpx.Response(200, json=DETAIL))
    j = job()
    assert discover.enrich_workday([j])["read"] == 1
    assert "Support users." in j["description"] and "1 year of help desk" in j["description"]
    assert seen == [GOOD]


def test_workday_reads_keep_the_existing_pacing_and_share_the_run_budget(monkeypatch):
    monkeypatch.setattr(net, "WORKDAY_REQUEST_BUDGET", 3)
    seen, sleeps = serve(monkeypatch, lambda r: httpx.Response(200, json=DETAIL))
    items = [job(f"/job/Miami-FL/Help-Desk_JR{i}") for i in range(6)]
    result = discover.enrich_workday(items, budget=10)
    assert result["read"] == 3 and result["stopped"] and result["left_for_next_run"] == 3 and len(seen) == 3


def test_workday_reads_are_cached(monkeypatch):
    seen, _ = serve(monkeypatch, lambda r: httpx.Response(200, json=DETAIL))
    discover.enrich_workday([job()])
    discover.enrich_workday([job()])
    assert len(seen) == 1


def test_workday_detail_budget_is_separate_from_the_run_budget(monkeypatch):
    seen, _ = serve(monkeypatch, lambda r: httpx.Response(200, json=DETAIL))
    items = [job(f"/job/Miami-FL/Help-Desk_JR{i}") for i in range(6)]
    result = discover.enrich_workday(items, budget=2)
    assert result["read"] == 2 and result["left_for_next_run"] == 4 and len(seen) == 2


@pytest.mark.parametrize("response", [
    httpx.Response(401), httpx.Response(403),
    httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>Please sign in</html>"),
])
def test_a_sign_in_or_challenge_response_stops_reads_from_that_host(monkeypatch, response):
    seen, _ = serve(monkeypatch, lambda r: response)
    items = [job(f"/job/Miami-FL/Help-Desk_JR{i}") for i in range(4)]
    result = discover.enrich_workday(items)
    assert result["read"] == 0 and result["stopped"] and len(seen) == 1


def test_a_redirect_is_not_followed(monkeypatch):
    seen, _ = serve(monkeypatch, lambda r: httpx.Response(302, headers={"Location": "https://evil.example/x"}))
    result = discover.enrich_workday([job()])
    assert result["read"] == 0 and seen == [GOOD]


def test_odd_paths_and_other_hosts_are_never_requested(monkeypatch):
    seen, _ = serve(monkeypatch, lambda r: httpx.Response(200, json=DETAIL))
    odd = [job("/job/../../admin"), job("/job/x?next=https://evil.example"), job("/other/path"),
           jobs.normalize({"title": "T", "company": "C", "url": "https://evil.example/Careers/job/x/y_JR1",
                           "description": ""}, source="workday:acme.wd1/Careers")]
    assert discover.enrich_workday(odd)["read"] == 0 and seen == []


def test_a_rate_limit_suspends_instead_of_retrying_forever(monkeypatch):
    seen, _ = serve(monkeypatch, lambda r: httpx.Response(429, headers={"Retry-After": "7200"}))
    result = discover.enrich_workday([job(f"/job/Miami-FL/Help-Desk_JR{i}") for i in range(4)])
    assert result["stopped"] and len(seen) == 1
