"""What exam on-server checks, sends and leaves there for a task on a tree (PLAN.md, "exam for a task on a tree, with
pytest", step 3; CLAUDE.md, rule L1). onserver.py does the rest, as for a program's test folder."""

from __future__ import annotations

import os
import shutil
import sys

from modelbenchtools.about import TASK_CODE
from modelbenchtools.onserver import copy_attempt, copy_settings
from modelbenchtools.receive import Refused
from modelbenchtools.suites import _copy_folder
from modelbenchtools.task import LEFT_OVERS
from modelbenchtools.taskmark import check_attempt, find_proof


def fill_task(target, task, verb, letters, python, tools_folder):
    """The copy that is sent: the task, and for run its proof and the answers; the server's Python and checkers named."""
    os.makedirs(os.path.join(target, "results"))
    copy_settings(task.folder, target, "task.conf", python, tools_folder)
    # Links as links and modes kept: they are part of the task, and of its sum.
    shutil.copytree(task.tree, os.path.join(target, "tree"), symlinks=True, copy_function=shutil.copy,
                    ignore=shutil.ignore_patterns(*LEFT_OVERS))
    for name in ("good", "kept-back"):
        if os.path.isdir(os.path.join(task.folder, name)):
            _copy_folder(os.path.join(task.folder, name), os.path.join(target, name))
    if verb == "run":
        proof, _found = find_proof(task)
        os.makedirs(os.path.join(target, proof))
        shutil.copyfile(os.path.join(task.folder, proof, "summary.json"), os.path.join(target, proof, "summary.json"))
    for letter in letters:
        copy_attempt(task.folder, target, letter)


class TaskFolder:
    """A task's folder, as on_server sees it: see onserver.ProgramFolder."""

    sum_key, code = "task_code", TASK_CODE

    def __init__(self, task):
        self.task = task

    def check_here(self, verb, letters):
        if verb == "run":
            find_proof(self.task)
        good = []
        for letter in letters:
            try:
                check_attempt(self.task, letter)
                good.append(letter)
            except Refused as reason:
                print(f"exam: {letter} refused: {reason}", file=sys.stderr)
        return good

    def fill(self, target, verb, letters, python, tools_folder):
        fill_task(target, self.task, verb, letters, python, tools_folder)

    def checkers(self, verb, said):
        used = {words[0] for words in (self.task.lint, self.task.fix) if words and verb == "run"}
        return {name: version for name, version in said.items() if name in used}

    def not_new(self, verb):
        """The results that were sent, and so are not brought home again: the proof."""
        return ("prove",) if verb == "run" else ()
