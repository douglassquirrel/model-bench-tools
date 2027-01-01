"""A diff a reader can trust: lines end at a line feed alone, as patch sees them, and a last line with no line end says so."""

from __future__ import annotations

import difflib
import os


def lines(text):
    *whole, last = text.split("\n")
    return [line + "\n" for line in whole] + ([last] if last else [])


def read(path):
    """A file's text as it is; empty if it is not there."""
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
        return handle.read()


def unified(old, new, old_label, new_label):
    found = difflib.unified_diff(lines(old), lines(new), old_label, new_label)
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in found)
