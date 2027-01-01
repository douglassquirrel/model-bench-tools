"""Asked to end, by Ctrl-C, by a signal or by the terminal closing: how replay, exam on-server, mark run and yardstick then clear up, and how what
they started is ended (PLAN.md, "asked to end")."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import threading

ASKED = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)
# How long a program that is asked to end has for it, in seconds, before it is killed.
GRACE = 10


class Stopped(Exception):
    """We were asked to end."""

    def __init__(self, number):
        super().__init__(number)
        self.code = 128 + number


def to_nowhere(descriptor):
    """What is said there from now on, by us or by what we start, goes nowhere."""
    nowhere = os.open(os.devnull, os.O_WRONLY)
    os.dup2(nowhere, descriptor)
    os.close(nowhere)


def quiet_if_gone(descriptors):
    """A terminal that has closed gives an error for every word said to it, by us or by what we start, which would keep us from clearing up. What is
    said there from now on goes nowhere. A terminal that is still there takes a carriage return, which nobody sees."""
    for descriptor in descriptors:
        with contextlib.suppress(OSError):
            if not os.isatty(descriptor):
                continue
            try:
                os.write(descriptor, b"\r")
            except OSError:
                to_nowhere(descriptor)


def _descriptors():
    """Where our words go, and those of what we start."""
    found = {1, 2}
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError, OSError):
            found.add(stream.fileno())
    return found


@contextlib.contextmanager
def _heeding(heard):
    """heard(number) for each signal that asks us to end. One that was to be ignored, as SIGHUP is under nohup, still is. Python gives signals to its
    main thread only: in another nothing changes."""
    def handler(number, _frame):
        if number == signal.SIGHUP:
            quiet_if_gone(_descriptors())
        heard(number)

    earlier = {}
    if threading.current_thread() is threading.main_thread():
        earlier = {number: signal.getsignal(number) for number in ASKED}
    heeded = [number for number, before in earlier.items() if before not in (signal.SIG_IGN, None)]
    for number in heeded:
        signal.signal(number, handler)
    try:
        yield
    finally:
        for number in heeded:
            signal.signal(number, earlier[number])


@contextlib.contextmanager
def stoppable():
    """Asked to end, Stopped is raised, once: asked again while we clear up, we go on clearing up."""
    asked = []

    def heard(number):
        if not asked:
            asked.append(number)
            raise Stopped(number)

    with _heeding(heard):
        yield


@contextlib.contextmanager
def unstoppable():
    """What is done here is done to its end. Asked to end meanwhile, we do so after it."""
    asked = []
    with _heeding(asked.append):
        yield
    if asked:
        signal.raise_signal(asked[0])


def end(process):
    """The program ended, with all it started, whether they heed being asked or not. It must have been begun in a session of its own."""
    with unstoppable():
        if process.poll() is None:
            with contextlib.suppress(OSError):
                os.killpg(process.pid, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=GRACE)
        # Nobody of that group left is an error, and just what is wanted.
        with contextlib.suppress(OSError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()


@contextlib.contextmanager
def running(line, its_children_too=True, **keywords):
    """line begun, in a session of its own, for as long as the block lasts; then it is ended and its pipes closed, however the block is left. Asked to
    end while it starts, we are so once we have it in hand: else it would run on with nobody to end it. its_children_too: what it started is ended also
    when it has ended by itself."""
    process = None
    try:
        with unstoppable():
            process = subprocess.Popen(line, start_new_session=True, **keywords)
        yield process
    finally:
        if process is not None:
            if its_children_too or process.poll() is None:
                end(process)
            for pipe in filter(None, (process.stdin, process.stdout, process.stderr)):
                with contextlib.suppress(OSError):
                    pipe.close()
