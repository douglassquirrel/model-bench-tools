"""Tier 1: what the pytest recorder's lines mean (treerun.py)."""

import pytest

from modelbenchtools.errors import ExamError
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


def named(*tests):
    return [{"test": test, "when": when, "outcome": "passed"} for test in tests for when in ("setup", "call")]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_runs_own_folders_are_words_in_a_tests_name_and_any_other_path_is_left():
    ran, _ = read_run(named("t::a[/r/x-1/t/e-1/tree/b-False]", "t::a[/r/x-1/t/e-1]", "t::a[/r/x-1/t/e-2/tmp/c]", "t::a[/r/x-1/t]",
                            "t::a[/r/x-2/t]"), "/r/x-1/t/e-1/tree", "/r/x-1/t/e-2", "/r/x-1")
    assert set(ran.outcomes) == {"t::a[<tree>/b-False]", "t::a[<tree>/..]", "t::a[<scratch>/tmp/c]", "t::a[<round>/t]", "t::a[/r/x-2/t]"}


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_why_a_test_failed_is_kept_under_the_name_with_the_word():
    ran, _ = read_run([{"test": "t::a[/x/tree/b]", "when": "call", "outcome": "failed", "why": "/x/tree/t.py:1: no"}], "/x/tree")
    assert ran.why == {"t::a[<tree>/b]": "t.py:1: no"}


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_two_tests_that_would_have_one_name_are_refused_not_joined():
    with pytest.raises(ExamError) as refused:
        read_run(named("t::a[/x/tree/b]", "t::a[<tree>/b]"), "/x/tree")
    assert refused.value.code == 5
    assert refused.value.message == (
        "two tests of one run cannot be told apart: t::a[/x/tree/b] and t::a[<tree>/b] are both t::a[<tree>/b] once the run's own "
        "folders are taken out of their names. Give one of them another id, or leave their file out of TEST_COMMAND.")
