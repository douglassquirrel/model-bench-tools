"""Tier 1: a program that must not run for ever, and what it started (PLAN.md, "a time limit on each headless Claude call"). The program is
/bin/sh, in place of Claude Code."""

import os
import signal
import time

import pytest

pytestmark = pytest.mark.xfail(strict=True, reason="waiting for the code")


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
    from modelbenchtools.headless import run

    return run(["/bin/sh", "-c", script], given, str(tmp_path), limit)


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


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGHUP])
def test_a_signal_to_us_stops_it_too_and_is_heeded(tmp_path, number):
    earlier = signal.getsignal(number)
    with pytest.raises(SystemExit) as leaving:
        run(tmp_path, f"echo $$ > pid; kill -{int(number)} {os.getpid()}; exec /bin/sleep 30")
    assert leaving.value.code == 128 + number
    assert gone(int((tmp_path / "pid").read_text()))
    assert signal.getsignal(number) == earlier


def test_ctrl_c_stops_it_too(tmp_path):
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path, f"echo $$ > pid; kill -INT {os.getpid()}; exec /bin/sleep 30")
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
