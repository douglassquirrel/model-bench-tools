"""An answer marked in a replay, by exam's own commands, and the words a maker is sent for a mend (PLAN.md, "replay", step 4; CLAUDE.md,
rule L1): of the marking, only the faults file exam makes for the maker."""

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass, field

from modelbenchtools.cli import main
from modelbenchtools.errors import ExamError
from modelbenchtools.replaycoder import can_be_mended
from modelbenchtools.replayconf import CODER
from modelbenchtools.scratch import LEFT_BEHIND, copy_folder, remove
from modelbenchtools.task import LEFT_OVERS
from modelbenchtools.taskmark import FAULTS, NOT_MARKED, find_proof

# exam's exits that brought results home: every run ended, or one of them did not, which the results say.
MARKED = (0, 5, LEFT_BEHIND)
# What a maker is told before a task's review (PLAN.md, "replay", "A written review, then one mend").
REVIEW_LINE = ("You have answered this task once. This is your one mend: there is no further review. Change your files as the review below "
               "asks, and put right anything listed after it.")
STILL_THERE, STOPPED = 27, (129, 130, 143)


def exam(words, now, home):
    """An exam command, in this process: its exit. It says what it finds itself."""
    return main(words, now=now, home=home)


@dataclass
class Marked:
    """How a marking went. problem: why there is none, if so. kept: for the step's line."""

    problem: str = ""
    exit: int = 0
    kept: dict = field(default_factory=dict)


def _make_marking_folder(answers):
    """The task's folder copied into WORK, where exam writes: the task and its proof, none of its other results. Whole, or not there."""
    task, target = answers.past.task, answers.marking
    if os.path.isdir(target):
        return
    new = target + ".new"
    if os.path.lexists(new):
        remove(new)
    os.makedirs(new)
    shutil.copyfile(os.path.join(task.folder, "task.conf"), os.path.join(new, "task.conf"))
    # Links as links and modes kept: they are part of the task's sum, and so of its proof.
    shutil.copytree(task.tree, os.path.join(new, "tree"), symlinks=True, copy_function=shutil.copy,
                    ignore=shutil.ignore_patterns(*LEFT_OVERS))
    for name in ("good", "kept-back"):
        if os.path.isdir(os.path.join(task.folder, name)):
            copy_folder(os.path.join(task.folder, name), os.path.join(new, name))
    proof, _found = find_proof(task)
    os.makedirs(os.path.join(new, proof))
    shutil.copyfile(os.path.join(task.folder, proof, "summary.json"), os.path.join(new, proof, "summary.json"))
    os.rename(new, target)


def _take_out(marking, letter):
    """What a run that was cut left of this letter's attempt: the answer is received afresh."""
    for name in (letter, letter + ".received.txt", f".{letter}.incoming"):
        path = os.path.join(marking, "attempts", name)
        if os.path.lexists(path):
            remove(path)


def _results(marking, letter):
    """The markings of this letter that there are. One the server could not make leaves a folder too, with no summary.json: that is none."""
    folder = os.path.join(marking, "results", letter)
    names = os.listdir(folder) if os.path.isdir(folder) else ()
    return {name for name in names if os.path.isfile(os.path.join(folder, name, "summary.json"))}


def _of_the_summary(work, results):
    """What the step keeps of a marking's summary.json: counts, and where the rest is."""
    with open(os.path.join(work, results, "summary.json"), encoding="utf-8") as handle:
        found = json.load(handle)
    given = found["suite"]["given"]
    return {"results": results, "passes": found["passes"], "problem": found["suite"]["problem"],
            "given": {name: len(given[name]) for name in ("pass", "fail", "unsteady")}, "broken": len(found["suite"]["broken"]),
            "kept_back": found["kept_back"], "form": found["form"], "run_again": found["run_again"],
            "faults": os.path.join(results, FAULTS) if found["faults_for_the_maker"] else None}


def mark(answers, number, now, home):
    """The answer taken in and marked on the server."""
    letter, marking, began = answers.letter(number), answers.marking, time.monotonic()
    _make_marking_folder(answers)
    _take_out(marking, letter)
    code = exam(answers.take_in(number)[1:], now, home)
    if code:
        return Marked(f"exam receive ended with exit {code} (see its message above)", code)
    taken_in, before = time.monotonic(), _results(marking, letter)
    code = exam(answers.mark(number)[1:], now, home)
    new = sorted(_results(marking, letter) - before)
    if code == NOT_MARKED:
        return Marked("the tests did not come to their end on the server, with the task's known good change neither (see exam's message above)", code)
    # Stopped once the results were home, all of them were: it is a marking like any other.
    if code not in MARKED and not (code in STOPPED and new):
        return Marked(f"exam on-server ended with exit {code} (see its message above)", code)
    if not new:
        return Marked("exam on-server brought no results home", code)
    return Marked("", code, {
        "exit": code, "seconds": round(time.monotonic() - taken_in, 3), "seconds_to_take_in": round(taken_in - began, 3),
        **_of_the_summary(answers.work, os.path.join("marking", answers.past.name, "results", letter, new[-1]))})


def refuse_if_still_there(who, code):
    if code == STILL_THERE:
        raise ExamError(f"{who}: the copy it was marked in, with the kept-back tests, may still be on the server (exam's message above says "
                        "where). Once the server can be reached, run the same command again: it removes that copy before it marks.", STILL_THERE)


def _what_is_wrong(answers, asked, marked):
    """The part of a mend's words that is this answer's own. asked, marked: what was kept of asking for the last answer, and of marking it (None if
    it could not be used)."""
    coder = answers.maker.kind == CODER
    if marked is None:
        note = ""
        if coder and not can_be_mended(asked):
            note = " The module is as it was before that answer."
        elif not coder and asked["changed"]:
            note = " What you changed in the files you may change is still there; everything else is as it was."
        return f"# What is still wrong\n\nYour last answer could not be used: {asked['cannot_be_used']}.{note}"
    with open(os.path.join(answers.work, marked["faults"]), encoding="utf-8") as handle:
        faults = handle.read().strip()
    if coder and not can_be_mended(asked):
        return f"Your last answer does not parse as Python, so the module is as it was before that answer.\n\n{faults}"
    return faults


def write_faults(answers, number, mend_words, asked, marked, review=""):
    """All a maker is sent for that mend besides the task: mend.md, or with a review the line before it and the review; then, of the marking of its
    last answer, exam's faults for the maker, or why that answer could not be used, if either. Kept in its file, and given back."""
    wrong = _what_is_wrong(answers, asked, marked) if marked is None or marked["faults"] else ""
    head = [REVIEW_LINE, f"# Review\n\n{review}"] if review else [mend_words.strip()]
    words = "\n\n".join(filter(None, [*head, wrong])) + "\n"
    path = answers.faults(number)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(words)
    return words
