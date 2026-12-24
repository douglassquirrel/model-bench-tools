"""Tier 2: exam's run verbs as on Linux, against a stand-in bubblewrap (PLAN.md, "exam on Linux in
bubblewrap, and marked on a server", step 2). The stand-in (tests/stubs/bwrap-exam) records its
arguments and enforces nothing; the real one is checked by hand on a Linux machine."""

import json
import os
import shutil
import subprocess

import pytest
from conftest import (
    GREET,
    GREET_PY,
    OWN_TESTS,
    STUBS,
    bwrap_calls,
    fixed_now,
    make_arrival,
    receive_attempt,
    set_setting,
)

from modelbenchtools.cli import main

FIXED = [
    "--unshare-all", "--die-with-parent", "--new-session", "--uid", "65534", "--gid", "65534",
    "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
    "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/sbin", "/sbin",
    "--ro-bind", "/etc/alternatives", "/etc/alternatives", "--ro-bind", "/etc/passwd", "/etc/passwd",
    "--proc", "/proc", "--dev", "/dev"]

FAULT = {"number": 1, "replacements": [{"find": "hello, ", "replace": "hi, "}]}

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


def exam(verb, test_folder, bwrap, *letters):
    return main([verb, str(test_folder), *letters], now=fixed_now, bwrap=str(bwrap))


def record_started(monkeypatch, forbid_run=True):
    started = []
    real_popen = subprocess.Popen

    def recording_popen(command, *arguments, **keywords):
        started.append(command[0])
        return real_popen(command, *arguments, **keywords)

    monkeypatch.setattr(subprocess, "Popen", recording_popen)
    if forbid_run:
        monkeypatch.setattr(subprocess, "run", None)
    return started


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_on_linux_each_suite_runs_inside_bubblewrap_with_exactly_these_arguments(
        linux_test, bwrap, tmp_path, capsys):
    receive_attempt(main, linux_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN_TESTS})
    capsys.readouterr()
    assert exam("run", linux_test, bwrap, "A") == 0
    out = capsys.readouterr().out
    assert out.startswith("refused in the sandbox: none\n")
    assert "A kept-back tests: 2 passed, 0 failed, 0 errors, 0 skipped, 0 unsteady" in out
    assert "A own tests: 3 passed, 0 failed, 1 errors, 0 skipped, 0 unsteady" in out
    calls = bwrap_calls(bwrap)
    assert len(calls) == 4
    tails = [["--modules", "test_greet"]] * 2 + [["--discover"]] * 2
    for call, tail in zip(calls, tails):
        scratch = call[len(FIXED) + 1]
        assert os.path.basename(scratch).startswith("exam-")
        assert not os.path.exists(scratch)
        assert call == [*FIXED, "--bind", scratch, scratch, "--remount-ro", "/", "--chdir",
                        scratch + "/work",
                        "/usr/bin/python3", scratch + "/exam-runner.py",
                        "--out", scratch + "/outcomes.json", *tail]
    assert len({call[len(FIXED) + 1] for call in calls}) == 4


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_on_linux_each_real_program_is_hidden_behind_an_empty_device_and_named_before_running(
        linux_test, bwrap, tmp_path, capsys):
    (linux_test / "stand-ins" / "ssh").write_text("#!/bin/sh\necho stand-in ssh\n")
    set_setting(linux_test, "STAND_INS", "mailer ssh")
    set_setting(linux_test, "REFUSED_PROGRAMS", "ls")
    receive_attempt(main, linux_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert exam("run", linux_test, bwrap, "A") == 0
    out = capsys.readouterr().out
    assert out.startswith("refused in the sandbox: /usr/bin/ssh (stand-in ssh), ")
    assert "(REFUSED_PROGRAMS)\n" in out.splitlines(keepends=True)[0]
    ssh = os.path.realpath("/usr/bin/ssh")
    ls = os.path.realpath(shutil.which("ls", path="/usr/bin:/bin"))
    calls = bwrap_calls(bwrap)
    assert len(calls) == 4
    for call in calls:
        after_scratch = len(FIXED) + 3
        assert call[after_scratch:after_scratch + 7] == [
            "--ro-bind", "/dev/null", ssh, "--ro-bind", "/dev/null", ls, "--remount-ro"]


def test_on_linux_refuses_with_exit_5_when_bubblewrap_is_not_there(linux_test, tmp_path, capsys):
    receive_attempt(main, linux_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    missing = tmp_path / "no-bwrap"
    assert exam("run", linux_test, missing, "A") == 5
    captured = capsys.readouterr()
    assert captured.err == (
        f"exam: no sandbox at {missing}: on Linux exam runs a model's code only inside "
        "bubblewrap; have the package bubblewrap installed (it puts bwrap in /usr/bin).\n")
    assert captured.out == ""
    assert not (linux_test / "results").exists()


def test_on_linux_refuses_a_python_outside_usr_before_anything_runs(linux_test, bwrap, tmp_path,
                                                                    capsys):
    outside = os.path.join(STUBS, "tools", "ruff")
    set_setting(linux_test, "PYTHON", outside)
    receive_attempt(main, linux_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert exam("run", linux_test, bwrap, "A") == 2
    assert capsys.readouterr().err == (
        f"exam: PYTHON {outside} is outside /usr: on Linux the sandbox shows a program only /usr "
        "and the scratch folder; set PYTHON to an interpreter under /usr, such as "
        "/usr/bin/python3.\n")
    assert bwrap_calls(bwrap) == []


def test_on_linux_measure_refuses_a_tools_folder_outside_usr_before_anything_runs(
        linux_test, bwrap, tmp_path, capsys):
    tools = tmp_path / "tools"
    tools.mkdir()
    set_setting(linux_test, "TOOLS_FOLDER", str(tools))
    receive_attempt(main, linux_test, tmp_path, "A", {"greet": GREET_PY})
    capsys.readouterr()
    assert exam("measure", linux_test, bwrap, "A") == 2
    assert capsys.readouterr().err == (
        f"exam: TOOLS_FOLDER {tools} is outside /usr: on Linux the sandbox shows a program only "
        "/usr and the scratch folder; put the checkers in a folder under /usr and name it in "
        "TOOLS_FOLDER.\n")
    assert bwrap_calls(bwrap) == []


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_on_linux_run_does_not_mind_a_tools_folder_outside_usr(linux_test, bwrap, tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    set_setting(linux_test, "TOOLS_FOLDER", str(tools))
    receive_attempt(main, linux_test, tmp_path, "A", {"greet": GREET})
    assert exam("run", linux_test, bwrap, "A") == 0


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_on_linux_every_program_run_starts_is_bubblewrap(linux_test, bwrap, tmp_path,
                                                         monkeypatch):
    receive_attempt(main, linux_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN_TESTS})
    started = record_started(monkeypatch)
    assert exam("run", linux_test, bwrap, "A") == 0
    assert started == [str(bwrap)] * 4


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_on_linux_every_program_prove_starts_is_bubblewrap(linux_test, bwrap, monkeypatch,
                                                           capsys):
    (linux_test / "faults").mkdir()
    (linux_test / "faults" / "throwaway.json").write_text(json.dumps({"faults": [FAULT]}))
    started = record_started(monkeypatch)
    assert exam("prove", linux_test, bwrap) == 0
    assert capsys.readouterr().out.startswith("refused in the sandbox: none\n")
    assert started and set(started) == {str(bwrap)}
    assert all(call[:len(FIXED)] == FIXED for call in bwrap_calls(bwrap))


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_on_linux_every_program_faults_starts_is_bubblewrap(linux_test, bwrap, tmp_path,
                                                            monkeypatch, capsys):
    receive_attempt(main, linux_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN})
    (linux_test / "faults").mkdir()
    (linux_test / "faults" / "A.json").write_text(json.dumps({"faults": [FAULT]}))
    started = record_started(monkeypatch)
    assert exam("faults", linux_test, bwrap, "A") == 0
    assert "caught" in capsys.readouterr().out
    assert started and set(started) == {str(bwrap)}
    assert all(call[:len(FIXED)] == FIXED for call in bwrap_calls(bwrap))


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_on_linux_every_program_measure_starts_is_bubblewrap_and_ruff_is_shown_its_settings(
        linux_test, bwrap, tmp_path, monkeypatch):
    from modelbenchtools import sandboxes

    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("ruff", "pylint", "vulture", "radon", "coverage"):
        os.symlink(os.path.join(STUBS, "tools", name), tools / name)
    set_setting(linux_test, "TOOLS_FOLDER", str(tools))
    settings_file = linux_test / "ruff.toml"
    settings_file.write_text('select = ["F"]\n')
    monkeypatch.setattr(sandboxes, "LINUX_SHOWN", ("/usr", os.path.realpath(tmp_path)))
    receive_attempt(main, linux_test, tmp_path, "A", {"greet": GREET_PY})
    started = record_started(monkeypatch, forbid_run=False)
    assert exam("measure", linux_test, bwrap, "A") == 0
    assert started == [str(bwrap)] * 10
    shown = ["--ro-bind", str(settings_file), str(settings_file)]
    calls = bwrap_calls(bwrap)
    with_settings = [call for call in calls if "--config" in call]
    assert len(with_settings) == 1
    assert with_settings[0][len(FIXED) + 3:len(FIXED) + 7] == [*shown, "--remount-ro"]
    for call in calls:
        if "--config" not in call:
            assert str(settings_file) not in call


def test_on_a_system_that_is_neither_macos_nor_linux_the_run_verbs_refuse_with_exit_5(
        set_test, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    for verb in (["prove", str(set_test)], ["run", str(set_test), "A"],
                 ["faults", str(set_test), "A"], ["measure", str(set_test), "A"]):
        assert main(verb, now=fixed_now, platform="sunos5") == 5
        assert capsys.readouterr().err == (
            "exam: exam runs a model's code only inside a sandbox: sandbox-exec on macOS, "
            "bubblewrap on Linux. This system (sunos5) has neither, so prove, run, faults and "
            "measure do not run here.\n")
    assert not (set_test / "results").exists()


def test_receive_and_table_run_on_any_system(set_test, tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET})
    assert main(["receive", str(set_test), "A", "--from", str(arrival), "--sums", str(sums)],
                now=fixed_now, platform="sunos5") == 0
    code = main(["table", str(set_test)], now=fixed_now, platform="sunos5")
    assert "sandbox" not in capsys.readouterr().err
    assert code == main(["table", str(set_test)], now=fixed_now)
