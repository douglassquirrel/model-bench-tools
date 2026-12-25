"""Tier 1: reading a fault file and planting a fault (PLAN.md, "The fault file")."""

import json

import pytest

from modelbenchtools.errors import ExamError
from modelbenchtools.faults import Fault, PlantedWrongly, Replacement, assess, plant, read_faults
from modelbenchtools.suites import SuiteResult


def write(tmp_path, data):
    path = tmp_path / "faults.json"
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def test_reads_replacements_and_not_plantable_faults_in_order(tmp_path):
    faults = read_faults(write(tmp_path, {"faults": [
        {"number": 2, "replacements": [{"find": "a", "replace": "b"},
                                       {"find": "c", "replace": "", "every": True}]},
        {"number": 1, "not_plantable": "no such branch"},
    ]}))
    assert [(f.number, f.not_plantable) for f in faults] == [(2, ""), (1, "no such branch")]
    assert [(r.find, r.replace, r.every) for r in faults[0].replacements] == [
        ("a", "b", False), ("c", "", True)]


@pytest.mark.parametrize("data, words", [
    ("{not json", "is not JSON"),
    ([], 'must be {"faults": [...]}'),
    ({"faults": {}}, 'must be {"faults": [...]}'),
    ({"faults": [{"number": 1}]}, "fault 1 needs replacements or not_plantable"),
    ({"faults": [{"number": 1, "not_plantable": "x", "replacements": [{"find": "a",
                                                                       "replace": "b"}]}]},
     "fault 1 needs replacements or not_plantable"),
    ({"faults": [{"number": "1", "not_plantable": "x"}]}, "fault number must be a whole number"),
    ({"faults": [{"number": 0, "not_plantable": "x"}]}, "fault number must be a whole number"),
    ({"faults": [{"number": 1, "not_plantable": "x"}, {"number": 1, "not_plantable": "y"}]},
     "fault 1 is given twice"),
    ({"faults": [{"number": 1, "not_plantable": ""}]}, "fault 1 needs replacements or"),
    ({"faults": [{"number": 1, "replacements": []}]}, "fault 1 needs replacements or"),
    ({"faults": [{"number": 1, "replacements": [{"find": "", "replace": "b"}]}]},
     "fault 1: each replacement needs a find"),
    ({"faults": [{"number": 1, "replacements": ["a"]}]}, "fault 1: each replacement needs a find"),
    ({"faults": [{"number": 1, "replacements": [{"find": "a"}]}]},
     "fault 1: each replacement needs a find"),
    ({"faults": [{"number": 1, "replacements": [{"find": "a", "replace": "b", "every": "yes"}]}]},
     "fault 1: every must be true or false"),
    ({"faults": [{"number": 1, "replacements": [{"find": "a", "replace": "b", "all": True}]}]},
     "fault 1: unknown key all"),
    ({"faults": [{"number": 1, "not_plantable": "x", "why": "y"}]}, "fault 1: unknown key why"),
])
def test_refuses_a_malformed_fault_file(tmp_path, data, words):
    with pytest.raises(ExamError) as caught:
        read_faults(write(tmp_path, data))
    assert caught.value.code == 2
    assert words in caught.value.message


def test_a_missing_fault_file_is_a_plain_error(tmp_path):
    with pytest.raises(ExamError) as caught:
        read_faults(tmp_path / "nothing.json")
    assert caught.value.code == 2
    assert "no fault file at" in caught.value.message


def one(find, replace, every=False):
    return Fault(1, [Replacement(find, replace, every)])


def test_plants_a_replacement_found_exactly_once():
    assert plant("x = 1\ny = 2\n", one("y = 2", "y = 3")) == "x = 1\ny = 3\n"


def test_plants_every_occurrence_when_marked_every():
    assert plant("a a a", one("a", "b", every=True)) == "b b b"


def test_a_replacement_found_twice_is_planted_wrongly():
    with pytest.raises(PlantedWrongly) as caught:
        plant("a a", one("a", "b"))
    assert str(caught.value) == "'a' found 2 times"


def test_a_replacement_not_found_is_planted_wrongly_even_when_marked_every():
    with pytest.raises(PlantedWrongly) as caught:
        plant("abc", one("zz", "b", every=True))
    assert str(caught.value) == "'zz' found 0 times"


def test_replacements_apply_in_order_to_the_text_so_far():
    fault = Fault(1, [Replacement("one", "two"), Replacement("two two", "three")])
    assert plant("one two", fault) == "three"


def assessed(outcomes=None, problem=""):
    return assess(one("a", "b"), "a", ["t.A.one", "t.A.two"], lambda _text: SuiteResult(outcomes=outcomes or {}, problem=problem), 30)


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_test_that_did_not_run_on_the_planted_program_caught_the_fault():
    assert assessed({"unittest.loader._FailedTest.t": "error"}) == (
        {"result": "caught", "by": ["t.A.one", "t.A.two"], "did_not_run": ["t.A.one", "t.A.two"]},
        "caught by t.A.one (did not run), t.A.two (did not run)")
    assert assessed({"t.A.one": "failed"}) == (
        {"result": "caught", "by": ["t.A.one", "t.A.two"], "did_not_run": ["t.A.two"]}, "caught by t.A.one, t.A.two (did not run)")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_planted_run_that_did_not_finish_is_not_said_to_hang():
    problem = "did not finish run 1: no outcomes recorded (see fault-1-1.txt)"
    assert assessed(problem=problem) == ({"result": "did not finish", "reason": problem}, problem)
    assert assessed(problem="hung in run 1 (over 30 seconds)")[1] == "hung (over 30 seconds)"
