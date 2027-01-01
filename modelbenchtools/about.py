"""exam about: what this machine is, as one JSON object, and the sum of the code that makes a mark, so that exam
on-server can refuse a server that would mark differently before it sends anything (PLAN.md, "exam on Linux in
bubblewrap, and marked on a server", step 3)."""

import hashlib
import json
import os
from types import SimpleNamespace

from modelbenchtools.measure import Measuring, checkers, version
from modelbenchtools.scratch import new_scratch, remove
from modelbenchtools.suites import check_can_run
from modelbenchtools.where import where

TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Every file that has a say in a mark. The tools beside exam (mark, round, ...) do not, so a change to one of
# them asks for no new release on the server; nor does the command line (cli.py), whose verbs the server checks.
CODE = ("exam", *(f"modelbenchtools/{name}.py" for name in (
    "astmeasures", "coverage_wrapper", "errors", "faults", "faultsverb", "measure", "outcomes", "printed", "prove", "receive",
    "run", "runner_shim", "sandboxes", "scratch", "settings", "suites", "sums", "toolreports", "where")))

# The same for a task on a tree, a sum of its own: a change to the one kind asks for no new release for the other.
TASK_CODE = ("exam", *(f"modelbenchtools/{name}.py" for name in (
    "errors", "exam_recorder", "outcomes", "printed", "receive", "run", "sandboxes", "scratch", "settings", "suites", "sums", "task",
    "diffs", "taskform", "taskmark", "taskproof", "treerun", "where")))


def code_sum(top=TOP, names=CODE):
    total = hashlib.sha256()
    for name in names:
        with open(os.path.join(top, name), "rb") as handle:
            total.update(f"{hashlib.sha256(handle.read()).hexdigest()}  {name}\n".encode())
    return total.hexdigest()


def about(python, tools_folder, sandbox):
    settings = SimpleNamespace(python=python, tools_folder=tools_folder, time_limit=60, stand_ins=[],
                               allowed_tools=[], refused_programs=[])
    check_can_run(settings, "", sandbox, tools=True)
    scratch, said = new_scratch(), new_scratch()
    try:
        measuring = Measuring("", settings, sandbox, said, scratch)
        found = where(sandbox, version(measuring, python, "python-version.txt"), checkers(measuring))
    finally:
        remove(scratch)
        remove(said)
    print(json.dumps({"code": code_sum(), "task_code": code_sum(names=TASK_CODE), **found}, sort_keys=True))
    return 0
