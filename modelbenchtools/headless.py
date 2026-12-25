"""A headless Claude that must not run for ever, for mark run, yardstick and replay: the one time limit, and a run held to it
(PLAN.md, "a time limit on each headless Claude call")."""

from __future__ import annotations

import contextlib
import os
import subprocess

from modelbenchtools.stopping import end, stoppable

# The longest a Claude may take over one answer, in seconds: a call whose connection has died never ends by itself.
CALL_SECONDS = 1800

# All that Claude Code is given of the account's variables: those it runs by, and USER, by which it finds its login. Any other
# could take what it is asked elsewhere, or charge a key (a changed address, a proxy, telemetry), with no check of ours seeing it.
PASSED_ON = ("PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE")


class TookTooLong(Exception):
    """A Claude that gave no answer in its time."""

    def __init__(self, limit):
        super().__init__(f"claude gave no answer in {limit:g} seconds, and was stopped")


def environment():
    return {name: os.environ[name] for name in PASSED_ON if name in os.environ}


def run_headless(line, given, folder, limit):
    """line run once in folder, with given on its standard input: how it ended and what it printed. TookTooLong after limit seconds."""
    with stoppable():
        process = subprocess.Popen(line, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   encoding="utf-8", env=environment(), start_new_session=True)
        try:
            printed, complaint = process.communicate(given, timeout=limit)
        except subprocess.TimeoutExpired:
            raise TookTooLong(limit) from None
        finally:
            end(process)
            for pipe in (process.stdin, process.stdout, process.stderr):
                with contextlib.suppress(OSError):
                    pipe.close()
    return subprocess.CompletedProcess(line, process.returncode, printed, complaint)
