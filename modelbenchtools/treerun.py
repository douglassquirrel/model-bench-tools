"""One run of a task's tests: pytest, in exam's sandbox, on a copy of the tree that is read-only to it (PLAN.md, "exam for
a task on a tree, with pytest"). Shared by prove and run."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import stat
from dataclasses import dataclass, field
from types import SimpleNamespace

from modelbenchtools.errors import ExamError
from modelbenchtools.outcomes import combine
from modelbenchtools.scratch import new_scratch, remove, sandboxed
from modelbenchtools.suites import check_can_run
from modelbenchtools.task import LEFT_OVERS

RECORDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exam_recorder.py")


@dataclass
class Ran:
    """outcomes: each test's, by its name here (read_run). why: each failure's own words. not_collected: files pytest could not
    read, each with why. problem and detail: said when the run, whose output is in raw, did not come to its end; the
    rest is then not to be used. files: those it was held to; none is the whole suite. first_try: what became of the run
    before it, if that did not come to its end (run_to_its_end)."""

    outcomes: dict[str, str] = field(default_factory=dict)
    why: dict[str, str] = field(default_factory=dict)
    not_collected: dict[str, str] = field(default_factory=dict)
    python: str | None = None
    pytest: str | None = None
    problem: str = ""
    detail: str = ""
    raw: str = ""
    files: tuple[str, ...] = ()
    first_try: str = ""

    def said(self):
        """What became of a run that did not come to its end, and where its output is; nothing of one that did."""
        return f"{self.problem} ({self.detail}; see {self.raw})" if self.problem else ""


def check_task_can_run(task, sandbox):
    settings = SimpleNamespace(python=task.python, tools_folder=task.tools_folder, stand_ins=[], allowed_tools=[],
                               refused_programs=[])
    check_can_run(settings, task.folder, sandbox)


def _lay_over(source, names, tree):
    """Each file laid over the tree's, which keeps its mode; a new one is a plain file."""
    for name in names:
        target = os.path.join(tree, name)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        mode = stat.S_IMODE(os.stat(target).st_mode) if os.path.exists(target) else 0o644
        with contextlib.suppress(FileNotFoundError):
            os.remove(target)
        shutil.copyfile(os.path.join(source, name), target)
        os.chmod(target, mode)


@contextlib.contextmanager
def tree_with(task, *layers):
    """A copy of the task's tree with each layer, (folder, names), laid over it, in a folder of its own, outside any
    run's scratch folder: the sandbox lets a program write only in that."""
    base = new_scratch()
    try:
        tree = os.path.join(base, "tree")
        shutil.copytree(task.tree, tree, symlinks=True, ignore=shutil.ignore_patterns(*LEFT_OVERS))
        for folder, names in layers:
            _lay_over(folder, names, tree)
        yield tree
    finally:
        remove(base)


def places(task, scratch, *folders):
    """A run's own HOME, TMPDIR and python3 in scratch, and the environment that names them. folders: on PATH too."""
    for name in ("home", "tmp", "bin"):
        os.mkdir(os.path.join(scratch, name))
    os.symlink(task.python, os.path.join(scratch, "bin", "python3"))
    return {"LANG": "C.UTF-8", "COLUMNS": "200", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
            "PATH": os.pathsep.join([os.path.join(scratch, "bin"), *folders, "/usr/bin", "/bin"]),
            "HOME": os.path.join(scratch, "home"), "TMPDIR": os.path.join(scratch, "tmp")}


def _environment(task, scratch, outcomes):
    own = places(task, scratch)
    os.mkdir(os.path.join(scratch, "recorder"))
    shutil.copyfile(RECORDER, os.path.join(scratch, "recorder", "exam_recorder.py"))
    paths = [os.path.join(scratch, "recorder")] + [task.variables[name] for name in ("PYTHONPATH",) if name in task.variables]
    return {**own, **task.variables, **{name: own[name] for name in ("PATH", "HOME", "TMPDIR")},
            "PYTHONPATH": os.pathsep.join(paths), "EXAM_OUTCOMES": outcomes}


def _records(path):
    """The recorder's lines; one cut short, by a run killed as it wrote, is left out."""
    records = []
    with contextlib.suppress(FileNotFoundError), open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            with contextlib.suppress(ValueError):
                found = json.loads(line)
                if isinstance(found, dict):
                    records.append(found)
    return records


def _outcome(phases):
    """One outcome from a test's setup, call and teardown. An expected failure is reported as skipped by pytest."""
    if phases.get("call") == "failed":
        return "failed"
    if "failed" in phases.values():
        return "error"
    if "skipped" in phases.values():
        return "skipped"
    return "passed" if phases.get("call") == "passed" else "error"


def own_folders(tree, scratch="", round_folder=""):
    """(path, word) for each folder that is this run's own, a folder after those inside it. pytest puts a parameter's
    text in a test's name, so a path of the run's own would give the same test another name in the next run. A word
    for each: tests that differ in nothing but which folder they name must stay apart."""
    named = ((tree, "<tree>"), (os.path.dirname(tree), "<tree>/.."), (scratch, "<scratch>"), (round_folder, "<round>"))
    return [(path, word) for path, word in named if path]


def _name(test, folders):
    for path, word in folders:
        test = test.replace(path, word)
    return test


def _names(records, folders):
    """What each test of the run is called here, by pytest's name for it."""
    names, taken = {}, {}
    for test in dict.fromkeys(record["test"] for record in records if "test" in record):
        names[test] = _name(test, folders)
        other = taken.setdefault(names[test], test)
        if other != test:
            raise ExamError(f"two tests of one run cannot be told apart: {other} and {test} are both {names[test]} once the "
                            "run's own folders are taken out of their names. Give one of them another id, or leave their "
                            "file out of TEST_COMMAND.", 5)
    return names


def read_run(records, tree, scratch="", round_folder=""):
    """(what the recorder's lines say, pytest's own exit code or None). Paths in the tree are said from its top, and the
    run's own folders in a test's name as words (own_folders)."""
    ran, phases, end = Ran(), {}, None
    names = _names(records, own_folders(tree, scratch, round_folder))
    for record in records:
        why = str(record.get("why", "")).replace(tree + "/", "")
        if "test" in record:
            test = names[record["test"]]
            phases.setdefault(test, {})[record["when"]] = record["outcome"]
            if why:
                ran.why.setdefault(test, why)
        elif "not_collected" in record:
            ran.not_collected[record["not_collected"]] = why
        elif "end" in record:
            end = record["end"]
        elif "pytest" in record:
            ran.python, ran.pytest = record["python"], record["pytest"]
    ran.outcomes = {test: _outcome(each) for test, each in phases.items()}
    return ran, end


def run_tree(task, tree, sandbox, raw_path, files=()):
    """pytest once on tree: the task's whole suite, or only the files named."""
    scratch = new_scratch()
    try:
        outcomes = os.path.join(scratch, "outcomes.jsonl")
        command = [task.python, *task.command, "-p", "exam_recorder", f"--rootdir={tree}",
                   "--continue-on-collection-errors", *files]
        code = sandboxed(command, tree, _environment(task, scratch, outcomes), scratch, sandbox, task.time_limit,
                         raw_path, read_only=[tree])
        round_folder = os.environ.get("EXAM_ROUND", "")  # set by on-server; the temporary folder of a Mac is no run's own
        ran, end = read_run(_records(outcomes), tree, scratch, round_folder and os.path.realpath(round_folder))
    finally:
        remove(scratch)
    ran.raw, ran.files = os.path.basename(raw_path), tuple(files)
    if code is None:
        ran.problem, ran.detail = "hung", f"over {task.time_limit} seconds"
    elif end is None:
        ran.problem, ran.detail = "did not finish", f"it stopped with exit {code} before pytest's end"
    elif end not in (0, 1, 5):
        ran.problem, ran.detail = "did not finish", f"pytest ended with exit {end}"
    return ran


def run_to_its_end(task, tree, sandbox, raw_path, files=()):
    """run_tree, and once more, its output in NAME-again.txt, if that run did not come to its end: a busy machine can cut one off that would have."""
    first = run_tree(task, tree, sandbox, raw_path, files)
    if not first.problem:
        return first
    start, ending = os.path.splitext(raw_path)
    again = run_tree(task, tree, sandbox, f"{start}-again{ending}", files)
    again.first_try = first.said()
    return again


def twice(task, tree, sandbox, results, name, files=(), run=run_tree):
    """Two runs, kept as NAME-1.txt and NAME-2.txt, put together: two different outcomes are unsteady. run: how each is made."""
    first = run(task, tree, sandbox, os.path.join(results, f"{name}-1.txt"), files)
    if first.problem:
        return first
    second = run(task, tree, sandbox, os.path.join(results, f"{name}-2.txt"), files)
    if second.problem:
        return second
    first.outcomes = combine(first.outcomes, second.outcomes)
    first.why = {**second.why, **first.why}
    first.not_collected = {**second.not_collected, **first.not_collected}
    first.first_try = first.first_try or second.first_try
    return first


def must_finish(what, ran, results, ending):
    if ran.problem:
        raise ExamError(f"{what} {ran.problem} ({ran.detail}; see {ran.raw} in {results}); {ending}.", 5)
