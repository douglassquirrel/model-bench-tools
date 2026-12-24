"""Tier 1: whether a task is proven, from its tests' outcomes before and with the good change."""

import pytest

F = "tests/test_a.py"


def judge(names, before, after):
    from modelbenchtools.taskproof import judge as real

    return real(names, before, after)


def test_a_sound_task():
    found = judge([F], {f"{F}::new": "failed", f"{F}::old": "passed", "tests/b.py::x": "passed"},
                  {f"{F}::new": "passed", f"{F}::old": "passed", "tests/b.py::x": "passed"})
    assert found.reasons == []
    assert found.given == [f"{F}::new"]
    assert found.rest == ["tests/b.py::x", f"{F}::old"]
    assert found.left_out == []


def test_a_test_that_could_not_be_collected_before_failed_before():
    found = judge([F], {}, {f"{F}::new": "passed"})
    assert (found.reasons, found.given) == ([], [f"{F}::new"])


@pytest.mark.parametrize("names, before, after, reason", [
    ([F], {f"{F}::a": "passed"}, {f"{F}::a": "passed"}, f"no test in {F} fails before the change"),
    ([F], {}, {"tests/b.py::x": "passed"}, f"{F} finds no test"),
    ([f"{F}::a"], {f"{F}::a": "passed"}, {f"{F}::a": "passed"},
     f"{F}::a does not fail before the change (passed)"),
    ([f"{F}::a"], {f"{F}::a": "skipped"}, {f"{F}::a": "passed"},
     f"{F}::a does not fail before the change (skipped)"),
    ([f"{F}::a"], {f"{F}::a[1]": "failed", f"{F}::a[2]": "passed"},
     {f"{F}::a[1]": "passed", f"{F}::a[2]": "passed"}, f"{F}::a[2] does not fail before the change (passed)"),
    ([F], {f"{F}::a": "failed"}, {f"{F}::a": "skipped"},
     f"{F}::a does not pass with the good change (skipped)"),
    ([F], {f"{F}::a": "failed", "t::b": "passed"}, {f"{F}::a": "passed", "t::b": "failed"},
     "t::b passed before and does not with the good change (failed)"),
    ([F], {f"{F}::a": "failed", "t::b": "passed"}, {f"{F}::a": "passed"},
     "t::b passed before and does not with the good change (not run)"),
])
def test_a_task_that_is_not_sound(names, before, after, reason):
    assert judge(names, before, after).reasons == [reason]


def test_a_name_is_a_whole_name():
    found = judge([f"{F}::a"], {f"{F}::a": "failed", f"{F}::ab": "failed"},
                  {f"{F}::a": "passed", f"{F}::ab": "passed"})
    assert found.given == [f"{F}::a"]


def test_tests_that_never_pass_steadily_are_left_out_and_are_no_reason():
    found = judge([F], {f"{F}::a": "failed", "t::b": "failed", "t::c": "unsteady", "t::d": "passed", "t::e": "failed"},
                  {f"{F}::a": "passed", "t::b": "failed", "t::c": "passed", "t::d": "unsteady", "t::e": "passed"})
    assert found.reasons == []
    assert found.left_out == ["t::b", "t::c", "t::d", "t::e"]
    assert found.rest == []


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_tests_that_are_skipped_are_kept_apart_from_those_that_do_not_pass_steadily():
    found = judge([F], {f"{F}::a": "failed", "t::b": "skipped", "t::c": "unsteady", "t::d": "skipped", "t::e": "failed"},
                  {f"{F}::a": "passed", "t::b": "skipped", "t::c": "passed", "t::d": "passed", "t::e": "skipped", "t::new": "skipped"})
    assert found.reasons == []
    assert found.skipped == ["t::b", "t::new"]
    assert found.left_out == ["t::c", "t::d", "t::e"]
