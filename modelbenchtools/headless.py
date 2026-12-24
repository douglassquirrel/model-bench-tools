"""A headless Claude that must not run for ever, for mark run, yardstick and replay: the one time limit, and how it is stopped with all it started
(PLAN.md, "a time limit on each headless Claude call")."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess

# The longest a Claude may take over one answer, in seconds: a call whose connection has died never ends by itself.
CALL_SECONDS = 1800


class TookTooLong(Exception):
    """A Claude that gave no answer in its time."""

    def __init__(self, limit):
        super().__init__(f"claude gave no answer in {limit:g} seconds, and was stopped")


def stop(process):
    """The program ended, with all it started, whether they heed being asked or not. It must have been begun in a session of its own."""
    if process.poll() is None:
        with contextlib.suppress(OSError):
            os.killpg(process.pid, signal.SIGTERM)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=10)
    # Nobody of that group left is an error, and just what is wanted.
    with contextlib.suppress(OSError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _leave(number, _frame):
    raise SystemExit(128 + number)


@contextlib.contextmanager
def _heeding():
    """Asked to end, we end by way of stop: a program in a session of its own hears neither Ctrl-C nor the terminal's closing. A signal that
    was to be ignored, as under nohup, still is."""
    earlier = {number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGHUP)}
    changed = [number for number, handler in earlier.items() if handler != signal.SIG_IGN]
    for number in changed:
        signal.signal(number, _leave)
    try:
        yield
    finally:
        for number in changed:
            signal.signal(number, earlier[number])


def run_headless(line, given, folder, limit):
    """line run once in folder, with given on its standard input: how it ended and what it printed. TookTooLong after limit seconds."""
    with _heeding():
        process = subprocess.Popen(line, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   encoding="utf-8", start_new_session=True)
        try:
            printed, complaint = process.communicate(given, timeout=limit)
        except subprocess.TimeoutExpired:
            raise TookTooLong(limit) from None
        finally:
            stop(process)
            for pipe in (process.stdin, process.stdout, process.stderr):
                with contextlib.suppress(OSError):
                    pipe.close()
    return subprocess.CompletedProcess(line, process.returncode, printed, complaint)
