"""Where a result was made, for its summary.json: marks made on two systems, or under two Pythons,
may differ, and the reader must be able to tell (PLAN.md, "exam on Linux in bubblewrap, and marked
on a server", step 2b)."""

import os


def where(sandbox, python, checkers=None):
    """python: its full version, or None if no run got far enough to say. checkers (measure only):
    each checker found, by name, with its version, or None where that could not be read."""
    # os.uname, not the platform module, which starts a program of its own to ask the processor.
    names = os.uname()
    found = {"machine": names.nodename,
             "system": f"{names.sysname} {names.release} {names.machine}",
             "sandbox": sandbox.program, "python": python}
    if checkers is not None:
        found["checkers"] = checkers
    return found
