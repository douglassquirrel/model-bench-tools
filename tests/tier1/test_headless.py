"""Tier 1: a program that must not run for ever, and what it started (PLAN.md, "a time limit on each headless Claude call"). The program is
/bin/sh, in place of Claude Code."""

import os
import signal
import subprocess
import time

import pytest
from conftest import HANDED_ON, handed_on, set_the_accounts_variables


def gone(pid):
    """Whether the process ends within two seconds: one that was killed is a moment on its way."""
    for _ in range(200):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.01)
    return False


def run(tmp_path, script, given="", limit=20):
    from modelbenchtools.headless import run_headless

    return run_headless(["/bin/sh", "-c", script], given, str(tmp_path), limit)


def test_a_program_that_ends_in_time_gives_its_exit_and_what_it_printed(tmp_path):
    done = run(tmp_path, "cat; pwd >&2; exit 3", given="é, all of it\n")
    assert (done.returncode, done.stdout, done.stderr.strip()) == (3, "é, all of it\n", os.path.realpath(tmp_path))


def test_one_that_does_not_is_stopped_with_all_it_started_though_that_will_not_listen(tmp_path):
    from modelbenchtools.headless import TookTooLong

    # The program ends when asked to; what it started does not heed that.
    script = "(trap '' TERM; exec /bin/sleep 30) & echo $! > child; echo begun; wait"
    with pytest.raises(TookTooLong) as late:
        run(tmp_path, script, limit=0.5)
    assert str(late.value) == "claude gave no answer in 0.5 seconds, and was stopped"
    assert gone(int((tmp_path / "child").read_text()))


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_asked_to_end_we_stop_it_too(tmp_path, number):
    from modelbenchtools.stopping import Stopped

    with pytest.raises(Stopped) as stopped:
        run(tmp_path, f"echo $$ > pid; kill -{int(number)} {os.getpid()}; exec /bin/sleep 30")
    assert stopped.value.code == 128 + number
    assert gone(int((tmp_path / "pid").read_text()))


def test_the_limit_is_one_number_for_all_three():
    from modelbenchtools import headless, replayrun

    assert headless.CALL_SECONDS == replayrun.CALL_SECONDS == 1800


def test_a_hang_up_that_was_to_be_ignored_still_is(tmp_path):
    # As under nohup.
    earlier = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        assert run(tmp_path, f"kill -HUP {os.getpid()}; echo done").stdout == "done\n"
    finally:
        signal.signal(signal.SIGHUP, earlier)


def test_it_is_given_a_short_list_of_the_accounts_variables(tmp_path, monkeypatch):
    set_the_accounts_variables(monkeypatch)
    monkeypatch.delenv("LC_ALL")
    assert handed_on(run(tmp_path, "env | cut -d= -f1").stdout) == HANDED_ON - {"LC_ALL"}
    assert run(tmp_path, 'printf "%s" "$USER"').stdout == "C"


def by_headless(line, folder):
    from modelbenchtools.headless import run_headless

    run_headless(line, "", folder, 20)


def by_replays_claude(line, folder):
    from modelbenchtools.replayclaude import ask

    ask(line, folder, os.path.join(folder, "kept"), "words", "1", 20)


def by_replays_coder(line, folder):
    from modelbenchtools.replaycoder import _run

    _run(line, folder, os.path.join(folder, "said"))


def by_on_server(line, folder):
    from modelbenchtools.onserver import _Server

    server = _Server.__new__(_Server)
    server._line = lambda *_arguments: line
    server.call("server-run")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("start", [by_headless, by_replays_claude, by_replays_coder, by_on_server])
def test_asked_to_end_in_the_moment_it_starts_we_stop_it_too(tmp_path, monkeypatch, start):
    from modelbenchtools.stopping import Stopped, stoppable

    begun, real = [], subprocess.Popen

    def asked_as_it_starts(*arguments, **keywords):
        begun.append(real(*arguments, **keywords))
        os.kill(os.getpid(), signal.SIGTERM)  # before whoever starts it has it in hand
        return begun[0]

    monkeypatch.setattr(subprocess, "Popen", asked_as_it_starts)
    try:
        with pytest.raises(Stopped), stoppable():
            start(["/bin/sleep", "30"], str(tmp_path))
        assert begun[0].poll() is not None
    finally:
        begun[0].kill()
        begun[0].wait()
