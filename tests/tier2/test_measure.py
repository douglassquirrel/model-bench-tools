"""Tier 2: exam measure, against stand-ins for sandbox-exec and every measuring tool (PLAN.md,
"exam measure")."""

import json
import os
from pathlib import Path

import pytest
from conftest import GREET_PY as GREET
from conftest import STUBS, fixed_now, receive_attempt, sandbox_calls, set_setting

from modelbenchtools.cli import main

STAMP = "20261206T173005Z"
TOOLS = ("ruff", "pylint", "vulture", "radon", "coverage")


@pytest.fixture
def tools(set_test, tmp_path):
    """A tools folder of links to the stand-ins, with quotes, a space and $ in its name."""
    folder = tmp_path / "it's a \"tools\" $HOME folder"
    folder.mkdir()
    for name in TOOLS:
        os.symlink(os.path.join(STUBS, "tools", name), folder / name)
    set_setting(set_test, "TOOLS_FOLDER", str(folder))
    return folder


def calls(folder, name):
    log = folder / f"{name}.log"
    text = log.read_text() if log.exists() else ""
    return [call.split("\n")[:-1] for call in text.split("--end of call--\n") if call]


def measure(test_folder, sandbox, *letters):
    return main(["measure", str(test_folder), *letters], now=fixed_now,
                sandbox_exec=str(sandbox))


def results(test_folder, letter="A"):
    folder = test_folder / "results" / letter / f"measure-{STAMP}"
    return folder, json.loads((folder / "summary.json").read_text())


def test_measures_a_letter_with_every_tool_and_keeps_raw_output(set_test, sandbox, tools,
                                                                tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert measure(set_test, sandbox, "A") == 0
    folder, summary = results(set_test)
    assert summary["kind"] == "measure"
    assert summary["plain"]["lines"] == 3
    assert summary["ruff"] == {"total": 3, "by_rule": {"E501": 1, "F401": 2}}
    assert summary["pylint"]["score"] == 8.5
    assert summary["vulture"]["total"] == 1
    assert summary["radon"]["cc"]["average"] == 3.0
    assert summary["radon"]["raw"]["loc"] == 3
    assert summary["coverage"]["lines_percent"] == 100.0
    assert summary["coverage"]["branches_percent"] == 50.0
    assert summary["help"] == {"exit": 0, "lines": 1, "first_line": "hello, --help"}
    for name in ("ruff.txt", "pylint.txt", "vulture.txt", "radon-cc.txt", "radon-raw.txt",
                 "coverage-tests.txt", "help.txt"):
        assert (folder / name).exists(), name
    out = capsys.readouterr().out
    assert "A plain: 3 lines, 0 functions, 0 methods, 0 classes" in out
    assert "A ruff: 3 findings" in out
    assert "A pylint: 8.5/10, 1 messages" in out
    assert "A vulture: 1 findings" in out
    assert "A radon: average complexity 3.0, 0 blocks graded C or worse" in out
    assert "A coverage: 100.0% of lines, 50.0% of branches" in out
    assert "A --help: 1 lines, exit 0" in out


def test_runs_each_tool_on_a_py_copy_with_the_settings_asked_for(set_test, sandbox, tools,
                                                                tmp_path):
    os.remove(tools / "coverage")  # this test does not look at coverage: one run saved
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    measure(set_test, sandbox, "A")
    ruff = calls(tools, "ruff")[0]
    assert ruff[:2] == ["check", "--no-cache"]
    assert "--isolated" in ruff
    assert ruff[ruff.index("--select") + 1] == "F,E,W,B,S,BLE,C90,PLR,PLW,SIM,RET,ARG,TRY"
    assert ruff[-1] == "greet.py"
    pylint = calls(tools, "pylint")[0]
    assert "--py-version=3.9" in pylint
    assert "--disable=duplicate-code" in pylint
    assert "--output-format=json2" in pylint
    assert calls(tools, "vulture")[0] == ["--min-confidence", "60", "greet.py"]
    assert [call[:2] for call in calls(tools, "radon")] == [["cc", "-j"], ["raw", "-j"]]


def test_uses_the_test_folders_own_ruff_settings_when_there_are_some(set_test, sandbox, tools,
                                                                    tmp_path):
    os.remove(tools / "coverage")  # this test does not look at coverage: one run saved
    (set_test / "ruff.toml").write_text("line-length = 79\n")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    measure(set_test, sandbox, "A")
    ruff = calls(tools, "ruff")[0]
    assert ruff[ruff.index("--config") + 1] == str(set_test / "ruff.toml")
    assert "--select" not in ruff


def test_coverage_follows_the_kept_back_tests_through_a_wrapper(set_test, sandbox, tools,
                                                               tmp_path):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    measure(set_test, sandbox, "A")
    runs = [call for call in calls(tools, "coverage") if call[0] == "run"]
    assert len(runs) == 2
    for call in runs:
        assert call[1:3] == ["--branch", "--parallel-mode"]
        assert call[3] == "--include=" + call[5]
        assert call[4].startswith("--data-file=")
        assert call[5].endswith("/real/greet")
    assert [call[0] for call in calls(tools, "coverage")][2:] == ["combine", "json"]
    report = calls(tools, "coverage")[3]
    assert "--ignore-errors" in report
    assert "--include=" + runs[0][5] in report


def test_a_missing_tool_is_reported_missing_and_the_rest_still_runs(set_test, sandbox, tools,
                                                                   tmp_path, capsys):
    os.remove(tools / "coverage")  # this test does not look at coverage: one run saved
    os.remove(tools / "pylint")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert measure(set_test, sandbox, "A") == 0
    _folder, summary = results(set_test)
    assert summary["pylint"] == {"missing": str(tools / "pylint")}
    assert summary["ruff"]["total"] == 3
    assert f"A pylint: missing ({tools / 'pylint'})" in capsys.readouterr().out


def test_output_in_another_form_is_recorded_as_unreadable(set_test, sandbox, tools, tmp_path,
                                                         capsys):
    os.remove(tools / "coverage")  # this test does not look at coverage: one run saved
    os.remove(tools / "ruff")
    os.symlink(os.path.join(STUBS, "tools", "garbled"), tools / "ruff")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert measure(set_test, sandbox, "A") == 0
    _folder, summary = results(set_test)
    assert summary["ruff"]["unreadable"] == "not JSON"
    assert "A ruff: output unreadable (not JSON); see ruff.txt" in capsys.readouterr().out


def test_a_program_that_will_not_parse_still_gets_the_other_measures(set_test, sandbox, tools,
                                                                    tmp_path):
    os.remove(tools / "coverage")  # this test does not look at coverage: one run saved
    receive_attempt(main, set_test, tmp_path, "A", {"greet": "def broken(:\n"})
    assert measure(set_test, sandbox, "A") == 0
    _folder, summary = results(set_test)
    assert summary["plain"]["parses"] is False
    assert summary["ruff"]["total"] == 3


def test_refuses_a_letter_not_received(set_test, sandbox, tools, capsys):
    assert measure(set_test, sandbox, "A") == 3
    assert "exam: A refused: A was not received" in capsys.readouterr().err


def test_every_program_goes_through_the_sandbox_and_received_files_are_unchanged(
        set_test, sandbox, tools, tmp_path):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    before = {p: (p.read_bytes(), p.stat().st_mode) for p in Path(set_test, "attempts").rglob("*")
              if p.is_file()}
    measure(set_test, sandbox, "A")
    after = {p: (p.read_bytes(), p.stat().st_mode) for p in Path(set_test, "attempts").rglob("*")
             if p.is_file()}
    assert after == before
    # python --version, ruff, pylint, vulture, radon cc, radon raw, the kept-back tests,
    # coverage combine, coverage json, --help, and the five checkers' --version
    assert len(sandbox_calls(sandbox)) == 15


def swap(tools, name, stand_in):
    os.remove(tools / name)
    os.symlink(os.path.join(STUBS, "tools", stand_in), tools / name)


def test_with_no_tools_every_tool_is_missing_and_help_still_runs(set_test, sandbox, tools,
                                                                tmp_path, capsys):
    for name in TOOLS:
        os.remove(tools / name)
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert measure(set_test, sandbox, "A") == 0
    _folder, summary = results(set_test)
    for name in TOOLS:
        assert summary[name] == {"missing": str(tools / name)}
    assert summary["help"]["exit"] == 0
    out = capsys.readouterr().out
    assert f"A radon: missing ({tools / 'radon'})" in out
    assert f"A coverage: missing ({tools / 'coverage'})" in out


def test_a_tool_or_help_that_hangs_is_reported_hung(set_test, sandbox, tools, tmp_path, capsys, hangs_at_once):
    os.remove(tools / "coverage")  # this test does not look at coverage: one run saved
    set_setting(set_test, "TIME_LIMIT", "30")
    swap(tools, "vulture", "sleeper")
    hangs_on_help = GREET.replace("import sys\n", "import os\nimport sys\nimport time\n"
                                  "if '--help' in sys.argv:\n    open(os.environ['EXAM_STUB_HANGS'], 'w').close()\n    time.sleep(30)\n")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": hangs_on_help})
    capsys.readouterr()
    assert measure(set_test, sandbox, "A") == 0
    _folder, summary = results(set_test)
    assert summary["vulture"] == {"hung": "over 30 seconds"}
    assert summary["help"] == {"hung": "over 30 seconds"}
    out = capsys.readouterr().out
    assert "A vulture: hung (over 30 seconds)" in out
    assert "A --help: hung (over 30 seconds)" in out


def test_radon_or_coverage_output_in_another_form_is_unreadable(set_test, sandbox, tools,
                                                               tmp_path, capsys):
    swap(tools, "radon", "garbled")
    swap(tools, "coverage", "coverage-no-report")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert measure(set_test, sandbox, "A") == 0
    _folder, summary = results(set_test)
    assert summary["radon"]["cc"]["unreadable"] == "not JSON"
    assert summary["coverage"]["raw"] == "coverage-json.txt"
    out = capsys.readouterr().out
    assert "A radon: output unreadable (not JSON); see radon-cc.txt" in out
    assert "A coverage: output unreadable" in out


def test_an_attempt_with_no_program_has_nothing_to_measure(set_test, sandbox, tools, tmp_path,
                                                          capsys):
    os.remove(tools / "coverage")  # this test does not look at coverage: one run saved
    receive_attempt(main, set_test, tmp_path, "A", {"notes.txt": "no program\n"})
    capsys.readouterr()
    assert measure(set_test, sandbox, "A") == 0
    assert "A: no greet in attempts/A; nothing to measure" in capsys.readouterr().out
    assert not (set_test / "results" / "A").exists()


def test_a_program_with_no_branches_says_so_rather_than_a_percentage():
    from modelbenchtools.measure import _describe

    summary = {"plain": {"parses": False, "error": "x"}, "ruff": {"total": 0},
               "pylint": {"missing": "p"}, "vulture": {"missing": "v"}, "radon": {"missing": "r"},
               "coverage": {"lines_percent": 100.0, "branches_percent": None},
               "help": {"lines": 1, "exit": 0}}
    assert "A coverage: 100.0% of lines, no branches" in _describe("A", summary)


def test_a_program_with_no_function_or_class_is_said_so_rather_than_given_an_average():
    from modelbenchtools.measure import _describe

    summary = {"plain": {"parses": False, "error": "x"}, "ruff": {"total": 0},
               "pylint": {"missing": "p"}, "vulture": {"missing": "v"},
               "radon": {"cc": {"average": None, "blocks": 0, "c_or_worse": []}, "raw": {}},
               "coverage": {"missing": "c"}, "help": {"lines": 1, "exit": 0}}
    assert "A radon: no function or class to grade" in _describe("A", summary)


REAL_COVERAGE = os.path.join(os.path.dirname(os.path.abspath(os.sys.executable)), "coverage")

HOOKED = """\
import os
import shutil
import subprocess
import tempfile
import unittest

PROGRAM = os.environ["GREET"]


class Hooked(unittest.TestCase):
    def test_greets_with_a_hook_of_its_own(self):
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "sitecustomize.py"), "w") as handle:
            handle.write("import builtins\\n_print = builtins.print\\n\\n\\n"
                         "def hooked(*arguments, **keywords):\\n"
                         "    return _print(*arguments, **keywords)\\n\\n\\n"
                         "builtins.print = hooked\\n")
        done = subprocess.run([PROGRAM, "Ada"], capture_output=True, text=True,
                              env=dict(os.environ, PYTHONPATH=folder))
        {remove}
        self.assertEqual(done.stdout, "hello, Ada\\n")
"""


@pytest.mark.slow
@pytest.mark.skipif(not os.access(REAL_COVERAGE, os.X_OK), reason="needs coverage in the dev tools")
@pytest.mark.parametrize("remove", ["shutil.rmtree(folder)", "pass"])
def test_real_coverage_counts_only_the_program_whatever_python_files_the_tests_make(
        set_test, sandbox, tmp_path, remove):
    real_tools = tmp_path / "real-tools"
    real_tools.mkdir()
    os.symlink(REAL_COVERAGE, real_tools / "coverage")
    set_setting(set_test, "TOOLS_FOLDER", str(real_tools))
    (set_test / "kept-back" / "test_greet.py").write_text(HOOKED.format(remove=remove))
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    assert measure(set_test, sandbox, "A") == 0
    _folder, summary = results(set_test)
    assert summary["coverage"]["lines"] == 2
    assert summary["coverage"]["lines_percent"] == 100.0


@pytest.mark.parametrize("stand_in, reason", [("cannot-parse", "it ended with exit 1"), ("garbled", "a line of vulture's output is not a finding")])
def test_a_vulture_that_failed_is_not_said_to_have_found_nothing(set_test, sandbox, tools, tmp_path, capsys, stand_in, reason):
    for name in ("coverage", "vulture"):  # one run saved, as above
        os.remove(tools / name)
    os.symlink(os.path.join(STUBS, "tools", stand_in), tools / "vulture")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert measure(set_test, sandbox, "A") == 0
    _folder, summary = results(set_test)
    assert summary["vulture"]["unreadable"] == reason and summary["vulture"]["raw"] == "vulture.txt"
    assert f"A vulture: output unreadable ({reason}); see vulture.txt" in capsys.readouterr().out


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_tools_output_that_was_cut_is_unreadable_and_never_counted(set_test, sandbox, tools, tmp_path, monkeypatch):
    from modelbenchtools import scratch

    monkeypatch.setattr(scratch, "RAW_FIRST", 20)
    monkeypatch.setattr(scratch, "RAW_LAST", 20)
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET.replace("hello, ", "hello, " + "o" * 60)})
    measure(set_test, sandbox, "A")
    summary = results(set_test)[1]
    assert summary["vulture"] == {"unreadable": "it printed more than exam keeps", "exit": 3, "raw": "vulture.txt"}
    assert summary["help"] == {"unreadable": "it printed more than exam keeps", "exit": 0, "raw": "help.txt"}
