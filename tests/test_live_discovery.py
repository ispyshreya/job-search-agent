"""Optional live checks against real public ATS endpoints. Run with: JSA_LIVE=1 pytest tests/test_live_discovery.py

Board ids are set by env vars so nothing employer-specific is hardcoded:
  JSA_LIVE_GREENHOUSE, JSA_LIVE_LEVER, JSA_LIVE_ASHBY (any public board ids)
"""
import os

import pytest

from jobsearch_agent import discover

pytestmark = pytest.mark.skipif(os.environ.get("JSA_LIVE") != "1", reason="live network tests are opt-in")


@pytest.mark.parametrize("typ,env", [("greenhouse", "JSA_LIVE_GREENHOUSE"), ("lever", "JSA_LIVE_LEVER"), ("ashby", "JSA_LIVE_ASHBY")])
def test_live_board(typ, env):
    board = os.environ.get(env)
    if not board:
        pytest.skip(f"set {env}")
    jobs, err = discover.fetch_source({"type": typ, "id": board})
    assert err is None, err
    assert jobs, "board returned no postings"
    j = jobs[0]
    assert j["title"] and j["url"].startswith("http") and j["verified"] is True
