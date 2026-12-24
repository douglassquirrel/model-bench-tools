"""Tier 2: CLAUDE.md rule L1, pinned. exam itself opens no network connection, and every program
it starts is the sandbox command."""

import socket
import subprocess

import pytest
from conftest import GREET, OWN_TESTS, fixed_now, receive_attempt

from modelbenchtools.cli import main


def test_exam_opens_no_network_connection(set_test, sandbox, tmp_path, monkeypatch):
    def refuse(*_arguments, **_keywords):
        raise AssertionError("exam tried to open a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN_TESTS})
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0


def test_every_program_exam_starts_is_the_sandbox_command(set_test, sandbox, tmp_path,
                                                          monkeypatch):
    started = []
    real_popen = subprocess.Popen

    def recording_popen(command, *arguments, **keywords):
        started.append(command[0])
        return real_popen(command, *arguments, **keywords)

    monkeypatch.setattr(subprocess, "Popen", recording_popen)
    monkeypatch.setattr(subprocess, "run", None)
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_own.py": OWN_TESTS})
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert started == [str(sandbox)] * 4


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_every_program_exam_measure_starts_is_the_sandbox_command(set_test, sandbox, tmp_path,
                                                                  monkeypatch):
    import os

    from conftest import STUBS, set_setting

    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("ruff", "pylint", "vulture", "radon", "coverage"):
        os.symlink(os.path.join(STUBS, "tools", name), tools / name)
    set_setting(set_test, "TOOLS_FOLDER", str(tools))
    started = []
    real_popen = subprocess.Popen

    def recording_popen(command, *arguments, **keywords):
        started.append(command[0])
        return real_popen(command, *arguments, **keywords)

    monkeypatch.setattr(subprocess, "Popen", recording_popen)
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    assert main(["measure", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert started == [str(sandbox)] * 15
