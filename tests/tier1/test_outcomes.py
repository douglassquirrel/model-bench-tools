"""Tier 1: combining a suite's two runs, and counting (PLAN.md, "How a test suite is run")."""

from modelbenchtools.outcomes import combine, count


def test_a_test_with_the_same_outcome_twice_keeps_it():
    first = {"t.A.one": "passed", "t.A.two": "failed", "t.A.three": "error", "t.A.four": "skipped"}
    assert combine(first, dict(first)) == first


def test_a_test_whose_outcomes_differ_is_unsteady():
    assert combine({"t.A.one": "passed"}, {"t.A.one": "failed"}) == {"t.A.one": "unsteady"}


def test_a_test_in_one_run_only_is_unsteady():
    combined = combine({"t.A.one": "passed"}, {"t.A.one": "passed", "t.A.two": "passed"})
    assert combined == {"t.A.one": "passed", "t.A.two": "unsteady"}


def test_counts_every_outcome_and_names_all_but_the_passed_in_order():
    combined = {
        "t.B.z": "failed", "t.A.a": "passed", "t.A.b": "error",
        "t.A.c": "skipped", "t.A.d": "unsteady", "t.A.e": "failed",
    }
    counts, names = count(combined)
    assert counts == {"passed": 1, "failed": 2, "error": 1, "skipped": 1, "unsteady": 1}
    assert names == {
        "failed": ["t.A.e", "t.B.z"], "error": ["t.A.b"],
        "skipped": ["t.A.c"], "unsteady": ["t.A.d"],
    }
