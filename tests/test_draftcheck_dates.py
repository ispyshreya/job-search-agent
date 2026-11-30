"""Regression: a number followed by a newline or tab must still match the same number in the profile."""
import pytest

from conftest import EXAMPLES
from jobsearch_agent import profile as P
from jobsearch_agent.draftcheck import check


def prof(**position):
    p = P.load(EXAMPLES / "new-grad-marketing.yaml")
    p["background"]["positions"] = [{"title": "Coordinator", "employer": "Example Co", "start": "2017-05",
                                     "end": "2021-08-17", **position}]
    p["background"]["education"] = [{"institution": "Example College", "year": "2016-12", "status": "completed"},
                                    {"institution": "Example University", "year": 2018, "status": "completed"}]
    return p


def numbers(draft, profile=None):
    return [i["value"] for i in check(draft, profile or prof())["issues"] if i["type"] == "number"]


@pytest.mark.parametrize("draft", [
    "Example College\tDec 2016\nTraining",
    "Example University 2018\n",
    "Coordinator\tMay 2017 – Aug 2021\nExample Co",
    "Graduated 2016\r\nWorked since 2017\t\tto 2021",
    "Dec 2016\n\nMore text",
    "Ended August 17, 2021.\n",
])
def test_profile_dates_are_not_flagged(draft):
    assert numbers(draft) == []


@pytest.mark.parametrize("draft", ["Hired 2009\n", "2009\tto 2017", "Since\n2009"])
def test_unsupported_years_are_still_flagged_without_whitespace(draft):
    assert numbers(draft) == ["2009"]


def test_unsupported_percentages_and_amounts_are_still_flagged():
    assert numbers("Cut costs 47%\nand managed $900k\n") == ["47%", "900k"]


def test_a_number_wrapped_before_its_unit_is_normalized():
    p = prof()
    p["background"]["facts"] = [{"id": "f1", "text": "Raised $12 million", "source": "user", "verified": True}]
    assert numbers("Raised $12\nmillion for the program", p) == []
