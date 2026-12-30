"""Tier 2: exam run, against the sandbox-exec stand-in (PLAN.md, "exam run")."""

import json
import os
from pathlib import Path

import pytest
from conftest import (
    GREET,
    KEPT_BACK,
    OWN_TESTS,
    fixed_now,
    receive_attempt,
    sandbox_calls,
    set_setting,
)

from modelbenchtools.cli import main

STAMP = "20261206T173005Z"


def run(test_folder, sandbox, *letters):
    return main(["run", str(test_folder), *letters], now=fixed_now, sandbox_exec=str(sandbox))


def test_runs_kept_back_and_own_tests_twice_and_keeps_raw_output_and_a_summary(
        set_test, sandbox, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN_TESTS})
    capsys.readouterr()
    assert run(set_test, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert "A kept-back tests: 2 passed, 0 failed, 0 errors, 0 skipped, 0 unsteady" in out
    assert "A own tests: 3 passed, 0 failed, 1 errors, 0 skipped, 0 unsteady" in out
    assert "  error: test_own.Own.test_cannot_reach_a_real_program_left_off_path" in out
    results = set_test / "results" / "A" / STAMP
    assert sorted(os.listdir(results)) == [
        "kept-back-1.txt", "kept-back-2.txt", "own-1.txt", "own-2.txt", "summary.json"]
    assert "test_greets_by_name" in (results / "kept-back-1.txt").read_text()
    summary = json.loads((results / "summary.json").read_text())
    assert summary["letter"] == "A"
    assert summary["time"] == "2026-12-06T17:30:05Z"
    assert summary["kept-back"]["runs"] == ["finished", "finished"]
    assert summary["own"]["counts"]["error"] == 1
    assert summary["own"]["outcomes"]["test_own.Own.test_says_hello"] == "passed"


def test_every_run_goes_through_the_sandbox_with_network_and_outside_writes_denied(
        set_test, sandbox, tmp_path):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN_TESTS})
    run(set_test, sandbox, "A")
    calls = sandbox_calls(sandbox)
    assert len(calls) == 4
    for call in calls:
        assert call[0] == "-p"
        profile = "\n".join(call[1:call.index("-D")])
        assert "(deny network*)" in profile
        assert '(param "SCRATCH")' in profile
        scratch_parameter = call[call.index("-D") + 1]
        assert scratch_parameter.startswith("SCRATCH=/")
        scratch = scratch_parameter[len("SCRATCH="):]
        assert scratch not in profile
        assert scratch == os.path.realpath(scratch)
        assert not os.path.exists(scratch)


def snapshot(folder):
    seen = {}
    for top, folders, names in os.walk(folder):
        for name in folders + names:
            path = os.path.join(top, name)
            info = os.lstat(path)
            content = Path(path).read_bytes() if os.path.isfile(path) else b""
            seen[os.path.relpath(path, folder)] = (info.st_mode, info.st_mtime_ns, content)
    return seen


ONE_TEST = """\
import os
from pathlib import Path
import unittest


class One(unittest.TestCase):
    def test_one(self):
{body}
"""


def own(body):
    return ONE_TEST.format(body="\n".join("        " + line for line in body.splitlines()))


def test_refuses_a_letter_not_received_and_runs_the_others(set_test, sandbox, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "B", {"greet": GREET})
    capsys.readouterr()
    assert run(set_test, sandbox, "A", "B") == 3
    captured = capsys.readouterr()
    assert "exam: A refused: A was not received; run exam receive first" in captured.err
    assert "B kept-back tests: 2 passed" in captured.out


def test_refuses_a_received_file_changed_since(set_test, sandbox, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    program = set_test / "attempts" / "A" / "greet"
    os.chmod(program, 0o644)
    program.write_text(GREET + "# changed\n")
    assert run(set_test, sandbox, "A") == 3
    assert "A refused: attempts/A/greet no longer matches its sum" in capsys.readouterr().err
    assert sandbox_calls(sandbox) == []


def test_refuses_a_file_added_after_receiving(set_test, sandbox, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    folder = set_test / "attempts" / "A"
    os.chmod(folder, 0o755)
    (folder / "extra.py").write_text("x = 1\n")
    assert run(set_test, sandbox, "A") == 3
    assert "A refused: the files in attempts/A are not the ones received" in capsys.readouterr().err


def test_never_changes_the_received_files(set_test, sandbox, tmp_path):
    writes = own("path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'greet')\n"
                 "os.chmod(path, 0o644)\n"
                 "open(path, 'a')"
                 ".write('# written by a test')")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": writes})
    before = snapshot(set_test / "attempts")
    run(set_test, sandbox, "A")
    assert snapshot(set_test / "attempts") == before


def test_a_second_run_keeps_the_first_results_and_adds_a_folder(set_test, sandbox, tmp_path):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    run(set_test, sandbox, "A")
    first = snapshot(set_test / "results" / "A" / STAMP)
    assert run(set_test, sandbox, "A") == 0
    assert sorted(os.listdir(set_test / "results" / "A")) == [STAMP, STAMP + "-2"]
    assert snapshot(set_test / "results" / "A" / STAMP) == first


def test_a_test_that_passes_once_and_fails_once_is_unsteady(set_test, sandbox, tmp_path, capsys):
    flaky = own("self.assertNotEqual(int(os.environ['EXAM_STUB_RUN']) % 2, 0)")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": flaky})
    assert run(set_test, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert "A own tests: 0 passed, 0 failed, 0 errors, 0 skipped, 1 unsteady" in out
    assert "  unsteady: test_own.One.test_one" in out


def test_a_run_over_the_time_limit_is_killed_and_reported_hung(set_test, sandbox, tmp_path,
                                                              capsys):
    set_setting(set_test, "TIME_LIMIT", "3")
    sleeps = own("import time\nif int(os.environ['EXAM_STUB_RUN']) % 2:\n    time.sleep(30)")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": sleeps})
    assert run(set_test, sandbox, "A") == 5
    out = capsys.readouterr().out
    assert "A own tests: hung in run 1 (over 3 seconds)" in out
    assert "A kept-back tests: 2 passed" in out


def test_a_run_that_leaves_no_outcomes_did_not_finish(set_test, sandbox, tmp_path, capsys):
    leaves = own("os._exit(3)")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": leaves})
    assert run(set_test, sandbox, "A") == 5
    assert "A own tests: did not finish run 1: no outcomes recorded (see own-1.txt)" in (
        capsys.readouterr().out)


def test_refuses_to_run_without_the_sandbox(set_test, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    assert run(set_test, tmp_path / "no-sandbox-exec", "A") == 5
    assert "exam runs a model's code only inside macOS's sandbox-exec" in capsys.readouterr().err


def test_refuses_to_run_when_python_is_not_there(set_test, sandbox, tmp_path, capsys):
    set_setting(set_test, "PYTHON", "/nowhere/python3")
    assert run(set_test, sandbox, "A") == 5
    assert "PYTHON /nowhere/python3 is not there" in capsys.readouterr().err


def test_refuses_to_run_when_a_stand_in_is_missing(set_test, sandbox, capsys):
    set_setting(set_test, "STAND_INS", "mailer printer")
    assert run(set_test, sandbox, "A") == 2
    assert "stand-in printer is not in stand-ins" in capsys.readouterr().err


def test_refuses_an_allowed_tool_that_is_not_on_the_system(set_test, sandbox, capsys):
    set_setting(set_test, "ALLOWED_TOOLS", "no-such-tool-anywhere")
    assert run(set_test, sandbox, "A") == 2
    assert "allowed tool no-such-tool-anywhere is not in" in capsys.readouterr().err


def test_an_allowed_tool_is_on_the_path(set_test, sandbox, tmp_path, capsys):
    set_setting(set_test, "ALLOWED_TOOLS", "sh")
    uses_sh = own("import subprocess\n"
                  "done = subprocess.run(['sh', '-c', 'echo ok'], capture_output=True, text=True)\n"
                  "self.assertEqual(done.stdout, 'ok\\n')")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": uses_sh})
    assert run(set_test, sandbox, "A") == 0
    assert "A own tests: 1 passed, 0 failed" in capsys.readouterr().out


def test_runs_the_given_suite_in_place_of_own_tests(set_test, sandbox, tmp_path, capsys):
    set_setting(set_test, "GIVEN_SUITE", "given")
    (set_test / "given").mkdir()
    (set_test / "given" / "test_given.py").write_text(
        own("import subprocess\n"
            "done = subprocess.run([os.environ['GREET'], 'Cy'], capture_output=True, text=True)\n"
            "self.assertEqual(done.stdout, 'hello, Cy\\n')"))
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN_TESTS})
    assert run(set_test, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert "A given suite: 1 passed, 0 failed" in out
    assert "own tests" not in out


def test_an_attempt_with_no_program_errors_its_kept_back_tests(set_test, sandbox, tmp_path,
                                                              capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"notes.txt": "no program\n"})
    assert run(set_test, sandbox, "A") == 0
    assert "A kept-back tests: 0 passed, 0 failed, 2 errors" in capsys.readouterr().out


def test_removes_the_scratch_folder_even_when_a_test_leaves_a_read_only_folder(
        set_test, sandbox, tmp_path):
    locks = own("folder = os.path.join(os.getcwd(), 'locked')\n"
                "os.mkdir(folder)\n"
                "open(os.path.join(folder, 'inside.txt'), 'w').close()\n"
                "os.chmod(folder, 0o555)")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": locks})
    assert run(set_test, sandbox, "A") == 0
    for call in sandbox_calls(sandbox):
        scratch = call[call.index("-D") + 1][len("SCRATCH="):]
        assert not os.path.exists(scratch)


# --- a test that was proven and did not run is counted (Request 58, point 3) ---

AS_IT_LOADS = KEPT_BACK.replace("class Greet(", 'subprocess.run([PROGRAM, "Ada"], check=True)\n\n\nclass Greet(')
STOPS = "#!/bin/sh\nexit 1\n"
LOST = ("A kept-back tests: did not finish: a file of them could not be loaded, and no proof of these tests says which it holds: run exam prove, "
        "then run again\n")


def proven(set_test, sandbox, capsys):
    (set_test / "faults").mkdir(exist_ok=True)
    (set_test / "faults" / "throwaway.json").write_text('{"faults": []}')
    code = main(["prove", str(set_test)], now=fixed_now, sandbox_exec=str(sandbox))
    capsys.readouterr()
    return code


def test_each_proven_test_of_a_file_that_the_attempt_keeps_from_loading_is_an_error(set_test, sandbox, tmp_path, capsys):
    (set_test / "kept-back" / "test_greet.py").write_text(AS_IT_LOADS)
    (set_test / "kept-back" / "test_other.py").write_text("import unittest\n\n\nclass Other(unittest.TestCase):\n    def test_it(self):\n"
                                                          "        import os, subprocess\n        subprocess.run([os.environ['GREET']], check=True)\n")
    set_setting(set_test, "KEPT_BACK_TESTS", "test_greet test_other")
    assert proven(set_test, sandbox, capsys) == 0
    receive_attempt(main, set_test, tmp_path, "A", {"greet": STOPS, "test_own.py": OWN_TESTS})
    capsys.readouterr()
    assert run(set_test, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert ("A kept-back tests: 0 passed, 0 failed, 3 errors, 0 skipped, 0 unsteady\n"
            "  error: test_greet.Greet.test_greets_by_name, test_greet.Greet.test_greets_the_world_by_default, test_other.Other.test_it\n") in out


def test_with_no_proof_of_these_tests_a_file_that_does_not_load_is_not_counted_as_one_error(set_test, sandbox, tmp_path, capsys):
    (set_test / "kept-back" / "test_greet.py").write_text(AS_IT_LOADS)
    assert proven(set_test, sandbox, capsys) == 0
    (set_test / "kept-back" / "test_greet.py").write_text(AS_IT_LOADS + "\n    def test_new_since(self):\n        pass\n")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": STOPS, "test_own.py": OWN_TESTS})
    capsys.readouterr()
    assert run(set_test, sandbox, "A") == 5
    assert LOST in capsys.readouterr().out


def test_an_attempt_that_loads_every_file_needs_no_proof(set_test, sandbox, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN_TESTS})
    capsys.readouterr()
    assert run(set_test, sandbox, "A") == 0
    assert "A kept-back tests: 2 passed, 0 failed, 0 errors, 0 skipped, 0 unsteady\n" in capsys.readouterr().out


# --- what a model's code can reach, and what it prints (Request 147, points 1 and 5) ---

def test_a_link_left_in_a_closed_folder_opens_nothing_outside(set_test, sandbox, tmp_path, capsys):
    theirs = tmp_path / "theirs.txt"
    theirs.write_text("invented\n")
    os.chmod(theirs, 0o600)
    links = own("folder = os.path.join(os.getcwd(), 'shut')\n"
                "os.mkdir(folder)\n"
                f"os.symlink({str(theirs)!r}, os.path.join(folder, 'link'))\n"
                "os.chmod(folder, 0o555)")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": links})
    assert run(set_test, sandbox, "A") == 0
    assert os.stat(theirs).st_mode & 0o777 == 0o600
    assert "A own tests: 1 passed, 0 failed" in capsys.readouterr().out


def test_a_folder_a_test_closed_altogether_costs_nothing_of_the_marking(set_test, sandbox, tmp_path, capsys):
    shuts = own("folder = os.path.join(os.getcwd(), 'shut', 'inner')\n"
                "os.makedirs(folder)\n"
                "os.chmod(folder, 0)\n"
                "os.chmod(os.path.dirname(folder), 0)")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": shuts})
    assert run(set_test, sandbox, "A") == 0
    assert "A own tests: 1 passed, 0 failed" in capsys.readouterr().out
    for call in sandbox_calls(sandbox):
        assert not os.path.lexists(call[call.index("-D") + 1][len("SCRATCH="):])


def test_a_raw_file_keeps_the_two_ends_of_what_was_printed_and_says_so(set_test, sandbox, tmp_path, monkeypatch, capsys):
    from modelbenchtools import scratch

    monkeypatch.setattr(scratch, "RAW_FIRST", 1000)
    monkeypatch.setattr(scratch, "RAW_LAST", 2000)
    prints = own("os.write(1, b'begun ' + b'x' * 300000 + b' ended')")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": prints})
    assert run(set_test, sandbox, "A") == 0
    assert "A own tests: 1 passed, 0 failed" in capsys.readouterr().out
    raw = (set_test / "results" / "A" / STAMP / "own-1.txt").read_text()
    first, said, last = raw.split("\n[... ")[0], raw.split("\n[... ")[1].split(" ...]\n")[0], raw.split(" ...]\n")[1]
    assert "begun xxx" in first and len(first) == 1000
    assert len(last) == 2000 and "x ended" in last and last.endswith("OK\n")
    count = int(said.split()[0])
    assert said == f"{count} bytes left out: exam keeps the first 1000 and the last 2000 bytes of what a command prints"
    assert 297000 < count < 298000


def test_a_program_that_prints_without_end_is_held_to_its_time_and_the_file_to_its_size(set_test, sandbox, tmp_path, monkeypatch, capsys):
    from modelbenchtools import scratch

    monkeypatch.setattr(scratch, "RAW_FIRST", 1000)
    monkeypatch.setattr(scratch, "RAW_LAST", 2000)
    set_setting(set_test, "TIME_LIMIT", "3")
    endless = own("while True:\n    os.write(1, b'x' * 60000)")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": endless})
    assert run(set_test, sandbox, "A") == 5
    assert "A own tests: hung in run 1 (over 3 seconds)" in capsys.readouterr().out
    assert 3000 < os.path.getsize(set_test / "results" / "A" / STAMP / "own-1.txt") < 3200


# --- a scratch folder that will not go costs no result (gardener on 856fb69, mend 1) ---

@pytest.fixture
def will_not_go(tmp_path, monkeypatch):
    """No scratch folder can be removed. They lie under tmp_path."""
    import tempfile

    from modelbenchtools import scratch

    def refuses(_path):
        raise OSError(66, "Directory not empty")

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(scratch.shutil, "rmtree", refuses)
    monkeypatch.setattr(scratch, "_pause", lambda _seconds: None, raising=False)


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_every_letter_is_marked_and_kept_though_no_scratch_folder_will_go(set_test, sandbox, tmp_path, will_not_go, capsys):
    for letter in ("A", "B"):
        receive_attempt(main, set_test, tmp_path, letter, {"greet": GREET, "test_own.py": OWN_TESTS})
    capsys.readouterr()
    assert run(set_test, sandbox, "A", "B") == 7
    out, err = capsys.readouterr()
    for letter in ("A", "B"):
        assert f"{letter} kept-back tests: 2 passed, 0 failed" in out
        assert (set_test / "results" / letter / STAMP / "summary.json").exists()
    assert err.count("is LEFT at") == 8


def test_a_later_command_in_the_same_process_does_not_carry_an_earlier_ones_folders(set_test, sandbox, tmp_path, monkeypatch):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN_TESTS})
    from modelbenchtools import scratch

    monkeypatch.setattr(scratch, "left", ["an earlier one"], raising=False)
    assert run(set_test, sandbox, "A") == 0
