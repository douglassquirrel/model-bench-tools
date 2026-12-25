"""Tier 1: a program that must not run for ever, and what it started (PLAN.md, "a time limit on each headless Claude call"). The program is
/bin/sh, in place of Claude Code."""

import os
import signal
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


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_it_is_given_a_short_list_of_the_accounts_variables(tmp_path, monkeypatch):
    set_the_accounts_variables(monkeypatch)
    monkeypatch.delenv("LC_ALL")
    assert handed_on(run(tmp_path, "env | cut -d= -f1").stdout) == HANDED_ON - {"LC_ALL"}
    assert run(tmp_path, 'printf "%s" "$USER"').stdout == "C"
