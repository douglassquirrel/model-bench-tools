"""Tier 2: every summary.json says where it was made: the machine, the system, the sandbox, the
Python and, for measure, each checker's version (PLAN.md, "exam on Linux in bubblewrap, and marked
on a server", step 2b)."""

import json
import os
import sys

import pytest
from conftest import (
    GREET,
    GREET_PY,
    STUBS,
    fixed_now,
    receive_attempt,
    sandbox_calls,
    set_setting,
)

from modelbenchtools.cli import main

WAITING = pytest.mark.xfail(strict=True, reason="waiting for the code")

STAMP = "20261206T173005Z"
PYTHON = ".".join(str(part) for part in sys.version_info[:3])
FAULT = {"number": 1, "replacements": [{"find": "hello, ", "replace": "hi, "}]}
TOOLS = ("ruff", "pylint", "vulture", "radon", "coverage")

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


def expected(program, python=PYTHON):
    names = os.uname()
    return {"machine": names.nodename,
            "system": f"{names.sysname} {names.release} {names.machine}",
            "sandbox": str(program), "python": python}


def where(test_folder, *folders):
    path = test_folder.joinpath("results", *folders, "summary.json")
    return json.loads(path.read_text(encoding="utf-8"))["where"]


@pytest.fixture
def tools(set_test, tmp_path):
    folder = tmp_path / "tools"
    folder.mkdir()
    for name in TOOLS:
        os.symlink(os.path.join(STUBS, "tools", name), folder / name)
    set_setting(set_test, "TOOLS_FOLDER", str(folder))
    return folder


@WAITING
def test_run_records_where_it_was_made_with_no_further_start(set_test, sandbox, tmp_path):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN})
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert where(set_test, "A", STAMP) == expected(sandbox)
    assert len(sandbox_calls(sandbox)) == 4


@WAITING
def test_prove_and_faults_record_where_they_were_made(set_test, sandbox, tmp_path):
    (set_test / "faults").mkdir()
    for name in ("throwaway", "A"):
        (set_test / "faults" / (name + ".json")).write_text(json.dumps({"faults": [FAULT]}))
    assert main(["prove", str(set_test)], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert where(set_test, "prove", STAMP) == expected(sandbox)
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN})
    assert main(["faults", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert where(set_test, "A", "faults-" + STAMP) == expected(sandbox)


@WAITING
def test_on_linux_the_sandbox_recorded_is_bubblewrap(linux_test, bwrap, tmp_path):
    receive_attempt(main, linux_test, tmp_path, "A", {"greet": GREET})
    assert main(["run", str(linux_test), "A"], now=fixed_now, bwrap=str(bwrap)) == 0
    assert where(linux_test, "A", STAMP)["sandbox"] == str(bwrap)


@WAITING
def test_a_run_that_hung_still_says_which_python(set_test, sandbox, tmp_path):
    set_setting(set_test, "TIME_LIMIT", "1")
    receive_attempt(main, set_test, tmp_path, "A", {
        "greet": GREET, "test_own.py": "import time\n\ntime.sleep(30)\n"})
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 5
    assert where(set_test, "A", STAMP) == expected(sandbox)


@WAITING
def test_measure_records_each_checkers_version_and_keeps_what_each_said(set_test, sandbox, tools,
                                                                       tmp_path):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET_PY})
    assert main(["measure", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert where(set_test, "A", "measure-" + STAMP) == {
        **expected(sandbox),
        "checkers": {"ruff": "0.17.6", "pylint": "3.3.9", "vulture": "2.16", "radon": "6.0.1",
                     "coverage": "7.10.7"}}
    kept = set_test / "results" / "A" / ("measure-" + STAMP) / "pylint-version.txt"
    assert kept.read_text() == "pylint 3.3.9\nastroid 3.3.11\nPython 3.14.4 (main)\n"


@WAITING
def test_measure_leaves_out_a_missing_checker_and_records_null_for_a_version_it_cannot_read(
        set_test, sandbox, tools, tmp_path):
    for name in TOOLS:
        os.remove(tools / name)
    os.symlink(os.path.join(STUBS, "tools", "garbled"), tools / "ruff")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET_PY})
    assert main(["measure", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert where(set_test, "A", "measure-" + STAMP) == {**expected(sandbox),
                                                        "checkers": {"ruff": None}}
