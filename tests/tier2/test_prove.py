"""Tier 2: exam prove, against the sandbox-exec stand-in (PLAN.md, "exam prove")."""

import json
import os

from conftest import fixed_now, sandbox_calls, set_setting

from modelbenchtools.cli import main

STAMP = "20261206T173005Z"
BOTH = "test_greet.Greet.test_greets_by_name, test_greet.Greet.test_greets_the_world_by_default"

CAUGHT_BY_BOTH = {"number": 1, "replacements": [{"find": '"hello, "', "replace": '"hi, "'}]}
CAUGHT_BY_ONE = {"number": 2, "replacements": [{"find": 'else "world"',
                                                 "replace": 'else "World"'}]}
MISSED = {"number": 3, "replacements": [{"find": "import sys", "replace": "import sys  # same"}]}
WRONG = {"number": 4, "replacements": [{"find": "zzz", "replace": "y"}]}
NOT_PLANTABLE = {"number": 5, "not_plantable": "the throwaway has no such branch"}
HANGS = {"number": 6, "replacements": [{"find": "import sys",
                                        "replace": "import sys, time\ntime.sleep(30)"}]}


def write_faults(test_folder, *faults):
    (test_folder / "faults").mkdir(exist_ok=True)
    (test_folder / "faults" / "throwaway.json").write_text(json.dumps({"faults": list(faults)}))


def prove(test_folder, sandbox):
    return main(["prove", str(test_folder)], now=fixed_now, sandbox_exec=str(sandbox))


def test_proves_a_test_that_fails_empty_passes_throwaway_and_catches_every_fault(
        set_test, sandbox, capsys):
    write_faults(set_test, CAUGHT_BY_BOTH, CAUGHT_BY_ONE)
    assert prove(set_test, sandbox) == 0
    out = capsys.readouterr().out
    assert "empty program: all 2 kept-back tests fail" in out
    assert "throwaway program: all 2 kept-back tests pass, twice" in out
    assert f"fault 1: caught by {BOTH}" in out
    assert "fault 2: caught by test_greet.Greet.test_greets_the_world_by_default" in out
    assert out.strip().splitlines()[-1].startswith("PROVEN:")
    results = set_test / "results" / "prove" / STAMP
    assert sorted(os.listdir(results)) == [
        "empty-1.txt", "empty-2.txt", "fault-1-1.txt", "fault-1-2.txt", "fault-2-1.txt",
        "fault-2-2.txt", "summary.json", "throwaway-1.txt", "throwaway-2.txt"]
    summary = json.loads((results / "summary.json").read_text())
    assert summary["proven"] is True
    assert summary["faults"]["1"]["result"] == "caught"
    assert len(sandbox_calls(sandbox)) == 8


def test_a_fault_no_test_catches_is_not_caught_and_the_test_not_proven(set_test, sandbox,
                                                                      capsys):
    write_faults(set_test, CAUGHT_BY_BOTH, MISSED)
    assert prove(set_test, sandbox) == 4
    out = capsys.readouterr().out
    assert "fault 3: NOT CAUGHT" in out
    assert out.strip().splitlines()[-1] == "NOT PROVEN: fault 3 not caught."


def test_reports_planted_wrongly_and_not_plantable_without_running_them(set_test, sandbox,
                                                                       capsys):
    write_faults(set_test, WRONG, NOT_PLANTABLE)
    assert prove(set_test, sandbox) == 4
    out = capsys.readouterr().out
    assert "fault 4: planted wrongly: 'zzz' found 0 times" in out
    assert "fault 5: not plantable: the throwaway has no such branch" in out
    assert "NOT PROVEN: fault 4 planted wrongly; fault 5 not plantable." in out
    assert len(sandbox_calls(sandbox)) == 4


def test_a_fault_that_hangs_is_reported_hung(set_test, sandbox, capsys):
    set_setting(set_test, "TIME_LIMIT", "1")
    write_faults(set_test, CAUGHT_BY_BOTH, HANGS)
    assert prove(set_test, sandbox) == 4
    out = capsys.readouterr().out
    assert "fault 6: hung (over 1 seconds)" in out
    assert "NOT PROVEN: fault 6 hung." in out


def test_a_test_that_passes_on_the_empty_program_proves_nothing(set_test, sandbox, capsys):
    (set_test / "kept-back" / "test_trivial.py").write_text(
        "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_nothing(self):\n"
        "        pass\n")
    set_setting(set_test, "KEPT_BACK_TESTS", "test_greet test_trivial")
    write_faults(set_test, CAUGHT_BY_BOTH)
    assert prove(set_test, sandbox) == 4
    out = capsys.readouterr().out
    assert ("empty program: 1 of 3 kept-back tests do not fail, which proves nothing: "
            "test_trivial.T.test_nothing") in out
    assert "NOT PROVEN: a test does not fail on the empty program." in out


def test_a_test_that_fails_on_the_throwaway_program_is_named(set_test, sandbox, capsys):
    program = set_test / "throwaway" / "greet"
    program.write_text(program.read_text().replace('"world"', '"everyone"'))
    write_faults(set_test, CAUGHT_BY_BOTH)
    assert prove(set_test, sandbox) == 4
    out = capsys.readouterr().out
    assert ("throwaway program: 1 of 2 kept-back tests pass in both runs; not passing: "
            "test_greet.Greet.test_greets_the_world_by_default") in out
    assert "NOT PROVEN: a test does not pass on the throwaway program." in out


def test_refuses_without_a_throwaway_program(set_test, sandbox, capsys):
    os.remove(set_test / "throwaway" / "greet")
    write_faults(set_test, CAUGHT_BY_BOTH)
    assert prove(set_test, sandbox) == 2
    assert "no throwaway program at" in capsys.readouterr().err


def test_refuses_without_a_fault_file(set_test, sandbox, capsys):
    assert prove(set_test, sandbox) == 2
    assert "no fault file at" in capsys.readouterr().err
    assert sandbox_calls(sandbox) == []


def test_writes_nothing_in_the_test_folder_but_its_results(set_test, sandbox):
    write_faults(set_test, CAUGHT_BY_BOTH)
    before = {path: path.read_bytes() for path in set_test.rglob("*") if path.is_file()}
    prove(set_test, sandbox)
    after = {path: path.read_bytes() for path in set_test.rglob("*")
             if path.is_file() and "results" not in path.relative_to(set_test).parts}
    assert after == before


def test_gives_up_when_the_throwaway_program_hangs(set_test, sandbox, capsys):
    set_setting(set_test, "TIME_LIMIT", "1")
    program = set_test / "throwaway" / "greet"
    program.write_text(program.read_text().replace("import sys", "import sys, time\n"
                                                                 "time.sleep(30)"))
    write_faults(set_test, CAUGHT_BY_BOTH)
    assert prove(set_test, sandbox) == 5
    assert ("the throwaway program's run hung in run 1 (over 1 seconds); nothing is proven"
            in capsys.readouterr().err)


NEVER_MAILS = """\
import os
import subprocess
import unittest

PROGRAM = os.environ["GREET"]


class Never(unittest.TestCase):
    def test_never_prints_an_error(self):
        try:
            done = subprocess.run([PROGRAM, "Ada"], capture_output=True, text=True)
        except OSError:
            return
        self.assertEqual(done.stderr, "")
"""


def with_never(test_folder, listed):
    (test_folder / "kept-back" / "test_never.py").write_text(NEVER_MAILS)
    set_setting(test_folder, "KEPT_BACK_TESTS", "test_greet test_never")
    set_setting(test_folder, "EMPTY_MAY_PASS", listed)
    write_faults(test_folder, CAUGHT_BY_BOTH)


def test_a_listed_test_may_pass_on_the_empty_program_and_is_named(set_test, sandbox, capsys):
    with_never(set_test, "test_never.Never.test_never_prints_an_error")
    assert prove(set_test, sandbox) == 0
    out = capsys.readouterr().out
    assert "empty program: all 2 other kept-back tests fail" in out
    assert "allowed to pass on the empty program: test_never.Never.test_never_prints_an_error" in out
    assert out.strip().splitlines()[-1].startswith("PROVEN:")


def test_a_listed_test_that_fails_on_the_empty_program_is_reported_and_does_not_stop_the_proof(
        set_test, sandbox, capsys):
    with_never(set_test, "test_greet.Greet.test_greets_by_name")
    (set_test / "kept-back" / "test_never.py").unlink()
    set_setting(set_test, "KEPT_BACK_TESTS", "test_greet")
    assert prove(set_test, sandbox) == 0
    out = capsys.readouterr().out
    assert ("listed but fails on the empty program: test_greet.Greet.test_greets_by_name"
            in out)
    assert out.strip().splitlines()[-1].startswith("PROVEN:")


def test_a_listed_test_must_still_pass_on_the_throwaway_program(set_test, sandbox, capsys):
    with_never(set_test, "test_never.Never.test_never_prints_an_error")
    program = set_test / "throwaway" / "greet"
    program.write_text(program.read_text() + "import sys as _s\n_s.stderr.write('oops')\n")
    assert prove(set_test, sandbox) == 4
    assert "NOT PROVEN: a test does not pass on the throwaway program." in capsys.readouterr().out
