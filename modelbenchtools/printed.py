"""What a command prints, read as it comes and never held whole: a model's command can print without end (PLAN.md, "Request 147")."""

from __future__ import annotations

import os
import selectors
import signal
import subprocess
import time
from collections import deque

_BLOCK = 65536
# How often, in seconds, it is looked at whether a command has ended, while something it left running holds its output open.
_LOOK_AGAIN = 0.1


class Kept:
    """The first and the last of what comes in pieces, all text or all bytes, and how much there was between."""

    def __init__(self, first, last):
        self.room, self.last = first, last
        self.pieces, self.held, self.dropped = deque(), 0, 0

    def add(self, piece):
        """Takes a piece; the part of it that belongs to the first is given back, and is the caller's to keep."""
        first, rest = piece[:self.room], piece[self.room:]
        self.room -= len(first)
        if rest:
            self.pieces.append(rest)
            self.held += len(rest)
        while self.pieces and self.held - len(self.pieces[0]) >= self.last:
            gone = len(self.pieces.popleft())
            self.held -= gone
            self.dropped += gone
        return first

    def end(self):
        """(how much was left out, the last)."""
        if not self.pieces:
            return 0, ""
        rest = self.pieces[0][:0].join(self.pieces)
        over = max(0, len(rest) - self.last)
        return self.dropped + over, rest[over:]


def _left(deadline):
    return deadline - time.monotonic()


def _read(process, takers, deadline):
    """Gives each block printed to its pipe's taker, until every pipe is closed, the time is up, or the command has ended and what
    it printed is read: something it left running may hold a pipe open."""
    with selectors.DefaultSelector() as pipes:
        for pipe, take in takers:
            pipes.register(pipe, selectors.EVENT_READ, take)
        while pipes.get_map() and _left(deadline) > 0:
            ended = process.poll() is not None  # asked first: all it printed is then in the pipes
            ready = pipes.select(0 if ended else _LOOK_AGAIN)
            if ended and not ready:
                return
            for key, _events in ready:
                block = os.read(key.fd, _BLOCK)
                if block:
                    key.data(block)
                else:
                    pipes.unregister(key.fileobj)
        # The time is up, but a program that has ended may have left the end of its output in the pipes: one block holds it.
        if process.poll() is not None:
            for key, _events in pipes.select(0):
                block = os.read(key.fd, _BLOCK)
                if block:
                    key.data(block)


def run_reading(line, seconds, take, take_errors=None, **how):
    """Runs a command and gives take each block of bytes it prints, its errors too unless take_errors is given. Its exit code, or
    None when it was killed at the time limit, with its whole process group if how starts a session of its own for it. It is killed
    too when a taker fails or we are stopped."""
    process = subprocess.Popen(line, stdout=subprocess.PIPE, stderr=subprocess.PIPE if take_errors else subprocess.STDOUT, **how)
    deadline = time.monotonic() + seconds
    takers = [(process.stdout, take)] + ([(process.stderr, take_errors)] if take_errors else [])
    try:
        _read(process, takers, deadline)
        return process.wait(timeout=max(0, _left(deadline)))
    except subprocess.TimeoutExpired:
        return None
    finally:
        if process.poll() is None:
            if how.get("start_new_session"):
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.wait()
        for pipe, _take in takers:
            pipe.close()
