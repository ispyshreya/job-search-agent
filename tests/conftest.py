import json
import os
import shutil
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

EXAMPLES = ROOT / "examples" / "hypothetical-profiles"
FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Isolated data home + skills dir for every test (never touches the real ~/.claude)."""
    data = tmp_path / "jsa-home"
    skills = tmp_path / "claude-skills"
    monkeypatch.setenv("JSA_HOME", str(data))
    monkeypatch.setenv("JSA_SKILLS_DIR", str(skills))
    monkeypatch.delenv("JSA_USER", raising=False)
    return data


@pytest.fixture
def mock_jobs():
    from jobsearch_agent import jobs
    return {j["id"]: jobs.normalize(j) for j in json.loads((FIXTURES / "jobs.json").read_text())}


def install_example(name: str) -> str:
    """Copy an example profile into the current JSA_HOME; returns the user id."""
    from jobsearch_agent import paths, profile
    prof = profile.load(EXAMPLES / f"{name}.yaml")
    uid = prof["user"]["id"]
    dest = paths.profile_path(uid)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(EXAMPLES / f"{name}.yaml", dest)
    return uid


def run_cli(*argv):
    from jobsearch_agent.cli import main
    main(list(argv))


_THIS_MACHINE = {"127.0.0.1", "::1", "localhost", "", None}


@pytest.fixture(autouse=True)
def offline_guard(monkeypatch):
    """No test may contact a live endpoint. Attempts are refused and fail the test even if the code under test
    swallows the error. Only the opt-in live tests (JSA_LIVE=1) are exempt."""
    attempts: list[str] = []
    if os.environ.get("JSA_LIVE") == "1":
        yield attempts
        return

    def check(host):
        if host not in _THIS_MACHINE:
            attempts.append(str(host))
            raise OSError(f"tests are offline: blocked {host}")
    connect, connect_ex, lookup = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def guarded(original):
        def call(sock, address):
            if isinstance(address, tuple):
                check(address[0])
            return original(sock, address)
        return call

    def guarded_lookup(host, *args, **kwargs):
        check(host.decode() if isinstance(host, bytes) else host)
        return lookup(host, *args, **kwargs)
    monkeypatch.setattr(socket.socket, "connect", guarded(connect))
    monkeypatch.setattr(socket.socket, "connect_ex", guarded(connect_ex))
    monkeypatch.setattr(socket, "getaddrinfo", guarded_lookup)
    yield attempts
    assert not attempts, f"this test tried to reach the network: {sorted(set(attempts))}"


@pytest.fixture(autouse=True)
def no_real_credential_store(monkeypatch):
    """Tests never read or write the operating system's credential store."""
    from jobsearch_agent import emailconfig
    if hasattr(emailconfig, "_keyring"):
        monkeypatch.setattr(emailconfig, "_keyring", lambda: None)
