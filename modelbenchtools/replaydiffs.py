"""Each maker's last marked answer as a diff against the tree, for a reader who must not know whose it is (PLAN.md, "replay", step 5)."""

from __future__ import annotations

import difflib
import os

from modelbenchtools.replaycopy import remove
from modelbenchtools.replaytable import Work, same_lines

DIFF = "answer.diff"


def _lines(path):
    """A file's lines, ended by a newline alone, as patch sees them; none if it is not there."""
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
        *whole, last = handle.read().split("\n")
    return [line + "\n" for line in whole] + ([last] if last else [])


def answer_diff(tree, answer, names):
    """The answer's files names against the tree's, as patch -p1 takes them. It names no path but the tree's own."""
    parts = []
    for name in names:
        old = os.path.join(tree, name)
        found = difflib.unified_diff(_lines(old), _lines(os.path.join(answer, name)),
                                     f"a/{name}" if os.path.isfile(old) else os.devnull, f"b/{name}")
        parts += [line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in found]
    return "".join(parts)


def diffs(work):
    """WORK/diffs/ made anew, and what a reader's sheet should know of it said."""
    found = Work(work)
    new, target, count = os.path.join(work, "diffs.new"), os.path.join(work, "diffs"), 0
    if os.path.lexists(new):
        remove(new)
    os.mkdir(new)
    for task in found.tasks:
        for line in same_lines({task: found.same(task)}):
            print(line.replace(": ", ": the same answer, byte for byte: ", 1))
        for maker in found.makers:
            told = found.told[task][maker]
            if told.last_marked is None:
                print(f"{task}: no answer of {maker}'s is marked, so there is no diff")
                continue
            if told.answers[-1]["asked"]["cannot_be_used"]:
                print(f"{task}: {maker}'s last answer could not be used: the diff is of the one before it")
            folder = os.path.join(new, task, maker)
            os.makedirs(folder)
            asked = told.answers[told.last_marked]["asked"]
            with open(os.path.join(folder, DIFF), "x", encoding="utf-8", errors="surrogateescape", newline="") as handle:
                handle.write(answer_diff(os.path.join(work, "marking", task, "tree"), found.answer(task, maker), asked["changed"]))
            count += 1
    if os.path.lexists(target):
        remove(target)
    os.rename(new, target)
    print(f"{count} diff{'' if count == 1 else 's'} written, as {target}/TASK/MAKER/{DIFF}. The folders name the makers: give a reader what letter "
          "makes of them.")
    return 0
