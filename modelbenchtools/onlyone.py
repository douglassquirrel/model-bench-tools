"""A folder or a file that one run at a time may work with: for round, replay, yardstick and claude-relay (PLAN.md, "One relay at a time for Claude's attempt")."""

import contextlib
import fcntl
import os


@contextlib.contextmanager
def only_one(path, busy):
    """path, which must be there, held for as long as the block lasts; busy raised where another run holds it. Nothing is written. The system lets
    go of it when the run ends, however it ends, and what the run started does not hold it."""
    held = os.open(path, os.O_RDONLY)
    try:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise busy from None
        yield
    finally:
        os.close(held)
