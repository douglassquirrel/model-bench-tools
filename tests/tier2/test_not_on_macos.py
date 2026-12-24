"""Tier 2: a model's code is never tested on the Mac, so on macOS run, faults and measure refuse a received
attempt and name exam on-server; prove, which runs only our own throwaway program, still runs there (PLAN.md,
"exam on Linux in bubblewrap, and marked on a server", step 4)."""

import json
import shlex
import subprocess

import pytest
from conftest import GREET, fixed_now, receive_attempt, sandbox_calls

from modelbenchtools import sandboxes
from modelbenchtools.cli import main


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("verb", ["run", "faults", "measure"])
def test_on_macos_a_received_attempt_is_refused_and_the_server_way_named(
        set_test, sandbox, tmp_path, monkeypatch, capsys, verb):
    monkeypatch.setattr(sandboxes, "SANDBOX_EXEC", str(sandbox))
    monkeypatch.setattr(subprocess, "Popen", None)
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    receive_attempt(main, set_test, tmp_path, "B", {"greet": GREET})
    capsys.readouterr()
    assert main([verb, str(set_test), "A", "B"], now=fixed_now, platform="darwin") == 5
    out, err = capsys.readouterr()
    assert out == ""
    assert err == (
        f"exam: {verb} does not run on macOS: it runs an attempt's code, and a model's code is never tested on "
        f"the Mac. Mark it on a server: exam on-server {verb} {shlex.quote(str(set_test))} A B (README, \"exam on-server\"), or "
        "run exam on a Linux machine.\n")
    assert not (set_test / "results").exists()
    assert sandbox_calls(sandbox) == []


def test_on_macos_prove_still_runs_our_own_throwaway_program(set_test, sandbox, monkeypatch, capsys):
    monkeypatch.setattr(sandboxes, "SANDBOX_EXEC", str(sandbox))
    (set_test / "faults").mkdir()
    (set_test / "faults" / "throwaway.json").write_text(json.dumps({"faults": [
        {"number": 1, "replacements": [{"find": "hello, ", "replace": "hi, "}]}]}))
    assert main(["prove", str(set_test)], now=fixed_now, platform="darwin") == 0
    assert "PROVEN:" in capsys.readouterr().out
