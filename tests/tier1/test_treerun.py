"""Tier 1: what the pytest recorder's lines mean (treerun.py)."""

import pytest

from modelbenchtools.treerun import read_run


def outcome(**phases):
    records = [{"test": "t::a", "when": when, "outcome": said, "why": "/x/tree/t.py:1: no"} for when, said in phases.items()]
    ran, end = read_run(records, "/x/tree")
    assert end is None
    assert ran.why["t::a"] == "t.py:1: no"
    return ran.outcomes["t::a"]


@pytest.mark.parametrize("phases, wanted", [
    ({"setup": "passed", "call": "passed", "teardown": "passed"}, "passed"),
    ({"setup": "passed", "call": "failed", "teardown": "passed"}, "failed"),
    ({"setup": "passed", "call": "failed", "teardown": "failed"}, "failed"),
    ({"setup": "failed", "teardown": "passed"}, "error"),
    ({"setup": "passed", "call": "passed", "teardown": "failed"}, "error"),
    ({"setup": "skipped", "teardown": "passed"}, "skipped"),
    ({"setup": "passed", "call": "skipped", "teardown": "passed"}, "skipped"),
    ({"setup": "passed"}, "error"),
])
def test_a_tests_phases_make_one_outcome(phases, wanted):
    assert outcome(**phases) == wanted


def test_the_other_lines_are_read_and_unknown_ones_passed_over():
    ran, end = read_run([{"python": "3.14.4", "pytest": "8.4.2"}, {"colour": "red"},
                         {"not_collected": "t.py", "why": "ImportError: /x/tree/a.py"}, {"end": 1}], "/x/tree")
    assert (ran.python, ran.pytest, ran.not_collected, end) == ("3.14.4", "8.4.2", {"t.py": "ImportError: a.py"}, 1)
