"""Tier 1: a program that is asked to end, by Ctrl-C, by a signal or by its terminal closing, and what it started (PLAN.md, "asked to end")."""

import os
import signal
import subprocess
import threading
import time

import pytest

pytestmark = pytest.mark.xfail(strict=True, reason="waiting for the code")

ALL = [(signal.SIGINT, 130), (signal.SIGTERM, 143), (signal.SIGHUP, 129)]


def ask(number):
    os.kill(os.getpid(), number)


@pytest.mark.parametrize("number, code", ALL)
def test_each_way_of_being_asked_raises_stopped_and_the_handlers_are_put_back(number, code):
    from modelbenchtools.stopping import Stopped, stoppable

    earlier = signal.getsignal(number)
    with pytest.raises(Stopped) as stopped, stoppable():
        ask(number)
    assert stopped.value.code == code
    assert signal.getsignal(number) == earlier


@pytest.mark.parametrize("number", [number for number, _code in ALL])
def test_a_signal_that_was_to_be_ignored_still_is(number):
    from modelbenchtools.stopping import stoppable, unstoppable

    earlier = signal.signal(number, signal.SIG_IGN)
    try:
        with stoppable(), unstoppable():
            ask(number)
        assert signal.getsignal(number) == signal.SIG_IGN
    finally:
        signal.signal(number, earlier)


def test_asked_again_while_it_clears_up_it_goes_on_clearing_up():
    from modelbenchtools.stopping import Stopped, stoppable, unstoppable

    cleared = []
    with pytest.raises(Stopped) as stopped, stoppable():
        try:
            ask(signal.SIGTERM)
        finally:
            ask(signal.SIGINT)
            with unstoppable():
                ask(signal.SIGHUP)
            cleared.append(True)
    assert stopped.value.code == 143 and cleared == [True]


def test_asked_in_the_middle_of_what_must_not_be_cut_it_ends_after_that():
    from modelbenchtools.stopping import Stopped, stoppable, unstoppable

    done = []
    with pytest.raises(Stopped) as stopped, stoppable():
        with unstoppable():
            ask(signal.SIGHUP)
            done.append("this")
        done.append("not this")
    assert stopped.value.code == 129 and done == ["this"]


def test_another_thread_which_hears_no_signals_may_use_both():
    from modelbenchtools.stopping import stoppable, unstoppable

    done = []

    def work():
        with stoppable(), unstoppable():
            done.append(True)

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    assert done == [True]


def stubborn(tmp_path, on_term=""):
    """A program that does not end when asked to, nor does its child; on_term: what it does then."""
    process = subprocess.Popen(["/bin/sh", "-c", (f"trap '{on_term or ':'}' TERM; (trap '' TERM; exec /bin/sleep 30) & echo $! > child; "
                                "while :; do /bin/sleep 0.05; done")], cwd=tmp_path, start_new_session=True)
    while not (tmp_path / "child").exists() or not (tmp_path / "child").read_text().strip():
        time.sleep(0.01)
    return process


def is_gone(pid):
    for _ in range(200):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.01)
    return False


def test_a_second_ctrl_c_while_a_program_is_being_ended_does_not_stop_the_ending(tmp_path, monkeypatch):
    from modelbenchtools import stopping

    monkeypatch.setattr(stopping, "GRACE", 0.5)
    process = stubborn(tmp_path, f"kill -INT {os.getpid()}")
    with pytest.raises(stopping.Stopped), stopping.stoppable():
        stopping.end(process)
    assert process.poll() == -signal.SIGKILL
    assert is_gone(int((tmp_path / "child").read_text()))


def test_what_a_program_that_has_ended_left_running_is_ended_too(tmp_path):
    from modelbenchtools import stopping

    process = subprocess.Popen(["/bin/sh", "-c", "/bin/sleep 30 & echo $! > child"], cwd=tmp_path, start_new_session=True)
    process.wait()
    stopping.end(process)
    assert is_gone(int((tmp_path / "child").read_text()))


def test_a_terminal_that_has_closed_takes_our_words_without_an_error():
    from modelbenchtools.stopping import quiet_if_gone

    ours, terminal = os.openpty()
    os.close(ours)
    with pytest.raises(OSError):
        os.write(terminal, b"x")
    quiet_if_gone([terminal])
    assert os.write(terminal, b"x") == 1
    # What we start says its words there too.
    assert subprocess.run(["/bin/sh", "-c", "echo hello"], stdout=terminal, check=False).returncode == 0
    os.close(terminal)


def test_a_terminal_that_is_there_and_a_file_still_get_our_words(tmp_path):
    from modelbenchtools.stopping import quiet_if_gone

    ours, terminal = os.openpty()
    with open(tmp_path / "said", "wb", buffering=0) as said:
        quiet_if_gone([terminal, said.fileno(), 987654])
        os.write(terminal, b"still here\n")
        said.write(b"still here\n")
    assert b"still here" in os.read(ours, 100)
    assert (tmp_path / "said").read_bytes() == b"still here\n"
    os.close(ours)
    os.close(terminal)
