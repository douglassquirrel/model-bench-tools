"""Tier 2: exam faults, against the sandbox-exec stand-in (PLAN.md, "exam faults")."""

import json
import os
from pathlib import Path

from conftest import GREET, HANG_ONCE, fixed_now, receive_attempt, sandbox_calls, set_setting

from modelbenchtools.cli import main

STAMP = "20261206T173005Z"

OWN = """\
import os
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Own(unittest.TestCase):
    def test_says_hello(self):
        done = subprocess.run([os.path.join(HERE, "greet"), "Bo"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "hello, Bo\\n")
"""

FLAKY = """\
import os
import unittest


class Own(unittest.TestCase):
    def test_flaky(self):
        self.assertNotEqual(int(os.environ["EXAM_STUB_RUN"]) % 2, 0)
"""

CAUGHT = {"number": 1, "replacements": [{"find": "hello, ", "replace": "hi, "}]}
MISSED = {"number": 2, "replacements": [{"find": ":-world", "replace": ":-World"}]}
WRONG = {"number": 3, "replacements": [{"find": "print", "replace": "print", "every": False},
                                       {"find": "zzz", "replace": "y"}]}
NOT_PLANTABLE = {"number": 4, "not_plantable": "no retry loop in this attempt"}
HANGS = {"number": 5, "replacements": [{"find": "#!/bin/sh\n",
                                        "replace": "#!/bin/sh\n" + HANG_ONCE}]}


def write_faults(test_folder, letter, *faults):
    (test_folder / "faults").mkdir(exist_ok=True)
    (test_folder / "faults" / f"{letter}.json").write_text(json.dumps({"faults": list(faults)}))


def faults(test_folder, sandbox, *letters):
    return main(["faults", str(test_folder), *letters], now=fixed_now, sandbox_exec=str(sandbox))


def received(set_test, tmp_path, letter="A", own=OWN):
    receive_attempt(main, set_test, tmp_path, letter, {"greet": GREET, "test_own.py": own})


def test_reports_each_fault_caught_or_not_against_a_baseline_run_twice(set_test, sandbox,
                                                                      tmp_path, capsys):
    received(set_test, tmp_path)
    write_faults(set_test, "A", CAUGHT, MISSED)
    capsys.readouterr()
    assert faults(set_test, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert "A baseline: 1 own tests pass in both runs" in out
    assert "A fault 1: caught by test_own.Own.test_says_hello" in out
    assert "A fault 2: NOT CAUGHT" in out
    assert "A: 1 of 2 plantable faults caught" in out
    results = set_test / "results" / "A" / f"faults-{STAMP}"
    assert sorted(os.listdir(results)) == [
        "baseline-1.txt", "baseline-2.txt", "fault-1-1.txt", "fault-1-2.txt", "fault-2-1.txt",
        "fault-2-2.txt", "summary.json"]
    summary = json.loads((results / "summary.json").read_text())
    assert summary["kind"] == "faults"
    assert summary["caught"] == 1
    assert summary["plantable"] == 2
    assert summary["faults"]["2"] == {"result": "not caught"}
    assert len(sandbox_calls(sandbox)) == 6


def test_planted_wrongly_and_not_plantable_are_left_out_of_the_plantable(set_test, sandbox,
                                                                         tmp_path, capsys):
    received(set_test, tmp_path)
    write_faults(set_test, "A", CAUGHT, WRONG, NOT_PLANTABLE)
    capsys.readouterr()
    assert faults(set_test, sandbox, "A") == 4
    out = capsys.readouterr().out
    assert "A fault 3: planted wrongly: 'zzz' found 0 times" in out
    assert "A fault 4: not plantable: no retry loop in this attempt" in out
    assert "A: 1 of 1 plantable faults caught" in out


def test_a_fault_that_hangs_is_reported_and_counted_not_caught(set_test, sandbox, tmp_path,
                                                               capsys, hangs_at_once):
    set_setting(set_test, "TIME_LIMIT", "30")
    received(set_test, tmp_path)
    write_faults(set_test, "A", HANGS)
    capsys.readouterr()
    assert faults(set_test, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert "A fault 5: hung (over 30 seconds)" in out
    assert "A: 0 of 1 plantable faults caught" in out


def test_an_unsteady_baseline_test_never_catches_a_fault(set_test, sandbox, tmp_path, capsys):
    received(set_test, tmp_path, own=FLAKY)
    write_faults(set_test, "A", CAUGHT)
    capsys.readouterr()
    assert faults(set_test, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert "A baseline: 0 own tests pass in both runs; unsteady: test_own.Own.test_flaky" in out
    assert "A fault 1: NOT CAUGHT" in out


def test_reads_every_fault_file_before_running_anything(set_test, sandbox, tmp_path, capsys):
    received(set_test, tmp_path, "A")
    received(set_test, tmp_path, "B")
    write_faults(set_test, "A", CAUGHT)
    capsys.readouterr()
    assert faults(set_test, sandbox, "A", "B") == 2
    assert "no fault file at" in capsys.readouterr().err
    assert sandbox_calls(sandbox) == []


def test_refuses_a_letter_not_received(set_test, sandbox, capsys):
    write_faults(set_test, "C", CAUGHT)
    assert faults(set_test, sandbox, "C") == 3
    assert "exam: C refused: C was not received; run exam receive first" in (
        capsys.readouterr().err)


def test_a_baseline_that_hangs_stops_that_letter(set_test, sandbox, tmp_path, capsys, hangs_at_once):
    set_setting(set_test, "TIME_LIMIT", "30")
    sleeps = OWN.replace("    def test_says_hello(self):\n",
                         "    def test_says_hello(self):\n        import time\n"
                         "        if int(os.environ['EXAM_STUB_RUN']) % 2:\n"
                         "            open(os.environ['EXAM_STUB_HANGS'], 'w').close()\n            time.sleep(30)\n")
    received(set_test, tmp_path, own=sleeps)
    write_faults(set_test, "A", CAUGHT)
    capsys.readouterr()
    assert faults(set_test, sandbox, "A") == 5
    out = capsys.readouterr().out
    assert "A baseline: hung in run 1 (over 30 seconds); no faults assessed" in out
    assert "A fault 1" not in out


def test_never_changes_the_received_files_and_keeps_earlier_results(set_test, sandbox, tmp_path):
    received(set_test, tmp_path)
    write_faults(set_test, "A", CAUGHT)
    before = {p: (p.read_bytes(), p.stat().st_mode) for p in Path(set_test, "attempts").rglob("*")
              if p.is_file()}
    faults(set_test, sandbox, "A")
    first = (set_test / "results" / "A" / f"faults-{STAMP}" / "summary.json").read_bytes()
    faults(set_test, sandbox, "A")
    after = {p: (p.read_bytes(), p.stat().st_mode) for p in Path(set_test, "attempts").rglob("*")
             if p.is_file()}
    assert after == before
    assert (set_test / "results" / "A" / f"faults-{STAMP}" / "summary.json").read_bytes() == first
    assert (set_test / "results" / "A" / f"faults-{STAMP}-2").is_dir()
