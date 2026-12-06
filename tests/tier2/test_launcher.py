"""Tier 2: Apple's Xcode launcher is refused as PYTHON, and runs warn when its line turns up in raw
output (PLAN.md, request 06). The launcher and xcode-select's link are invented here."""

import os

import pytest
from conftest import GREET, fixed_now, receive_attempt, sandbox_calls, set_setting

from modelbenchtools import suites
from modelbenchtools.cli import main


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    """An invented launcher, a link to it, and an invented developer folder behind it."""
    fake = tmp_path / "system" / "python3"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\n")
    os.chmod(fake, 0o755)
    developer = tmp_path / "Xcode.app" / "Contents" / "Developer"
    (developer / "usr" / "bin").mkdir(parents=True)
    (developer / "usr" / "bin" / "python3").write_text("#!/bin/sh\n")
    os.chmod(developer / "usr" / "bin" / "python3", 0o755)
    link = tmp_path / "xcode_select_link"
    os.symlink(developer, link)
    monkeypatch.setattr(suites, "LAUNCHER", os.path.realpath(fake))
    monkeypatch.setattr(suites, "XCODE_SELECT_LINK", str(link))
    return fake, developer, link


def test_refuses_the_launcher_as_python_naming_the_interpreter_to_use(set_test, sandbox,
                                                                     launcher, capsys):
    fake, developer, _link = launcher
    set_setting(set_test, "PYTHON", str(fake))
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 2
    err = capsys.readouterr().err
    assert f"PYTHON {fake} is Apple's Xcode launcher" in err
    assert f"set PYTHON={developer}/usr/bin/python3 instead" in err
    assert sandbox_calls(sandbox) == []


def test_refuses_a_link_to_the_launcher_too(set_test, sandbox, launcher, tmp_path, capsys):
    fake, _developer, _link = launcher
    os.symlink(fake, tmp_path / "python3-link")
    set_setting(set_test, "PYTHON", str(tmp_path / "python3-link"))
    assert main(["prove", str(set_test)], now=fixed_now, sandbox_exec=str(sandbox)) == 2
    assert "is Apple's Xcode launcher" in capsys.readouterr().err


def test_without_xcode_selects_link_says_how_to_find_the_interpreter(set_test, sandbox, launcher,
                                                                    capsys):
    fake, _developer, link = launcher
    os.remove(link)
    set_setting(set_test, "PYTHON", str(fake))
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 2
    assert "xcrun --find python3" in capsys.readouterr().err


def test_a_real_interpreter_is_used_as_it_is(set_test, sandbox, launcher, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert "A kept-back tests: 2 passed" in capsys.readouterr().out


SPOILED = """\
import sys
import unittest


class Spoiled(unittest.TestCase):
    def test_prints_what_the_launcher_would(self):
        sys.stderr.write("python3: error: couldn't create cache file "
                         "'/var/folders/x/T/xcrun_db-abc' (errno=Operation not permitted)\\n")
"""


def test_run_warns_when_the_launchers_line_is_in_raw_output(set_test, sandbox, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": SPOILED})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    out = capsys.readouterr().out
    assert ("A: warning: the Xcode launcher's \"couldn't create cache file\" line is in own-1.txt, "
            "own-2.txt; those results may be spoiled by the harness, not the attempt") in out


def test_faults_and_measure_warn_too_and_a_clean_run_does_not(set_test, sandbox, tmp_path,
                                                             capsys):
    import json

    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": SPOILED})
    receive_attempt(main, set_test, tmp_path, "B", {"greet": GREET})
    (set_test / "faults").mkdir()
    for letter in "AB":
        (set_test / "faults" / f"{letter}.json").write_text(json.dumps({"faults": [
            {"number": 1, "replacements": [{"find": '"hello, "', "replace": '"hi, "'}]}]}))
    capsys.readouterr()
    main(["faults", str(set_test), "A", "B"], now=fixed_now, sandbox_exec=str(sandbox))
    out = capsys.readouterr().out
    assert "A: warning: the Xcode launcher's" in out
    assert "B: warning" not in out
    main(["measure", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox))
    assert "A: warning: the Xcode launcher's" not in capsys.readouterr().out
