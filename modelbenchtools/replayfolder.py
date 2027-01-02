"""A replay's folder: its settings, its tasks and the texts its makers are sent, read and checked before anything is asked
(PLAN.md, "replay"). It is only ever read."""

from __future__ import annotations

import ast
import hashlib
import os
import re
import stat
import sys
from dataclasses import dataclass

from modelbenchtools import talk
from modelbenchtools.errors import ExamError
from modelbenchtools.replayconf import CLAUDE, CODER, Conf, Maker, read_conf
from modelbenchtools.settings import _is_inside
from modelbenchtools.task import LEFT_OVERS, Task, file_of, read_task, task_sum
from modelbenchtools.taskmark import find_proof

# The forms lmt-code can ask a coder for; the first is its own way.
MARKS, BLOCKS = "marks", "blocks"
CODER_FORMAT = "coder-format"
REVIEW = "review.md"


@dataclass
class PastTask:
    """text: the task's own words. shown: the other files a maker is shown, by their paths in the tree. coder_format: marks or blocks, the form a
    coder is asked for an answer in. review: what is sent with the task's one mend, empty if it has none."""

    name: str
    task: Task
    text: str
    shown: list[str]
    coder_format: str
    sums: dict[str, str]
    review: str = ""

    def mends(self, asked_for):
        """How many mends this task has at most, of a replay whose MENDS is asked_for: one with a review has that one and no other."""
        return 1 if self.review else asked_for


@dataclass
class Replay:
    """makers, tasks: those chosen, in their order; every_task: all there are. texts: wrapper.md and mend.md, where needed."""

    folder: str
    conf: Conf
    makers: list[Maker]
    tasks: list[PastTask]
    every_task: list[PastTask]
    texts: dict[str, str]


def _sum(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _text(path):
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            return handle.read()
    except FileNotFoundError:
        raise ExamError(f"no {os.path.basename(path)} at {path}: write it there (README, \"replay\").", 2) from None
    except UnicodeDecodeError:
        raise ExamError(f"{path} is not UTF-8 text.", 2) from None


def _kept_back_words(task):
    """What would give a kept-back test away: its own name; and its file's, when that file is not in the tree."""
    words = set()
    for name in task.kept_back_tests:
        file = file_of(name)
        if "::" in name:
            words.add(name.split("::")[-1].split("[")[0])
        if not os.path.lexists(os.path.join(task.tree, file)):
            words.add(os.path.splitext(os.path.basename(file))[0])
    return sorted(words)


def _tree_files(tree):
    for top, folders, names in os.walk(tree):
        folders[:] = sorted(name for name in folders if name not in LEFT_OVERS)
        for name in sorted(names):
            path = os.path.join(top, name)
            if os.path.islink(path):
                yield os.path.relpath(path, tree), os.fsencode(os.readlink(path))
            else:
                with open(path, "rb") as handle:
                    yield os.path.relpath(path, tree), handle.read()


def _check_tree(task):
    """No file a maker can read gives a kept-back test away. A name the tree has for a test or a module of its own says nothing."""
    words = _kept_back_words(task)
    if not words:
        return
    files = dict(_tree_files(task.tree))
    own = {os.path.splitext(os.path.basename(name))[0] for name in files if name.endswith(".py")}
    for name, data in files.items():
        if name.endswith(".py"):
            own.update(found.decode() for found in re.findall(rb"^[ \t]*(?:async[ \t]+)?def[ \t]+([A-Za-z0-9_]+)", data, re.MULTILINE))
    for word in words:
        look = re.compile(rb"(?<![A-Za-z0-9_])" + re.escape(word.encode()) + rb"(?![A-Za-z0-9_])")
        for name, data in files.items():
            if word not in own and (look.search(os.fsencode(name)) or look.search(data)):
                raise ExamError(f"{name} in the tree names a kept-back test ({word}), and makers can read it: take that out of the "
                                "tree and prove the task again.", 2)


def _sent_text(path, tasks):
    """A text that makers are sent: not empty, and naming no kept-back test of these tasks."""
    text = _text(path)
    return _checked(path, text, tasks)


def _checked(path, text, tasks):
    """text, found at path, which makers are to be sent."""
    if not text.strip():
        raise ExamError(f"{path} is empty.", 2)
    for word in sorted({word for task in tasks for word in _kept_back_words(task)}):
        if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text):
            raise ExamError(f"{path} names a kept-back test ({word}), and makers are sent it: take that out.", 2)
    return text


def _review(folder, task):
    """The words of the task's review.md as a maker is sent them, a note for its setter at their head taken off; empty if there is none."""
    path = os.path.join(folder, REVIEW)
    if not os.path.lexists(path):
        return ""
    if not os.path.isfile(path):
        raise ExamError(f"{path} is not a plain file.", 2)
    try:
        text = talk.task_for_model(_text(path))
    except talk.NoteNotClosed:
        raise ExamError(f"{path} begins with <!--, a note that is never closed: close it with -->, or take it out.", 2) from None
    if "<!--" in text:
        raise ExamError(f"{path} holds <!-- further down, which the makers would be sent: only a note at its very head is taken off. Take it "
                        "out.", 2)
    return _checked(path, text.strip(), [task])


def _is_plain_file(tree, name):
    parts = name.split("/")
    return (_is_inside(name) and os.path.isfile(os.path.join(tree, name))
            and not any(os.path.islink(os.path.join(tree, *parts[:number + 1])) for number in range(len(parts))))


def _shown(path, text, task):
    names = [line.strip() for line in text.splitlines() if line.strip()]
    for name in names:
        problem = None
        if not _is_plain_file(task.tree, name):
            problem = f"names {name}, which is not a plain file in the tree"
        elif names.count(name) > 1:
            problem = f"names {name} twice"
        elif name in task.may_change:
            problem = f"names {name}, which the maker is shown in any case, since it may change it"
        if problem:
            raise ExamError(f"{path} {problem}: fix it and run again.", 2)
    return names


def the_format(where, text):
    """The form that text, found at where, names for a coder's answers."""
    word = text.strip()
    if word not in (MARKS, BLOCKS):
        raise ExamError(f"{where} must hold one word, {MARKS} or {BLOCKS}, and holds {word!r}.", 2)
    return word


def _coder_format(folder):
    path = os.path.join(folder, CODER_FORMAT)
    return the_format(path, _text(path)) if os.path.lexists(path) else MARKS


def names_nothing(past):
    """Whether the module a coder may change holds nothing with a name, after which lmt-code's marks could put something new."""
    with open(os.path.join(past.task.tree, past.task.may_change[0]), "rb") as handle:
        body = ast.parse(handle.read()).body
    named = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Assign, ast.AnnAssign, ast.Import, ast.ImportFrom)
    return not any(isinstance(node, named) for node in body)


def _on_disk(tree):
    """{path: (its mode's kind, its bytes or where it leads)} for all that is in the tree now."""
    found = {}
    for top, folders, names in os.walk(tree):
        links = [name for name in folders if os.path.islink(os.path.join(top, name))]
        for name in names + links:
            path = os.path.join(top, name)
            if os.path.islink(path):
                held = "link", os.fsencode(os.readlink(path))
            else:
                with open(path, "rb") as handle:
                    held = "program" if os.stat(path).st_mode & stat.S_IXUSR else "file", handle.read()
            found[os.path.relpath(path, tree)] = held
    return found


def _check_links(tree, there):
    top = os.path.realpath(tree)
    for name, (kind, target) in sorted(there.items()):
        if kind != "link":
            continue
        target = os.fsdecode(target)
        reads = os.path.normpath(os.path.join(os.path.dirname(name), target))
        leads = os.path.realpath(os.path.join(tree, name))
        if os.path.isabs(target) or reads.split("/")[0] == ".." or os.path.commonpath([top, leads]) != top:
            raise ExamError(f"{name} is a link that leads out of the tree, to {target}: a maker would see what is there.", 2)


def _refuse_note(path):
    """A task that begins with a note for its setter would send the note to the makers: lmt-code reads the file itself."""
    with open(path, "rb") as handle:
        if handle.read(4) == b"<!--":
            raise ExamError(f"{path} begins with <!--, a note for whoever set the task, and the makers would be sent it: take it out.", 2)


def _past_task(folder, name):
    if not os.path.isfile(os.path.join(folder, "task.conf")):
        raise ExamError(f"the task {name}: no task.conf in {folder}: each task is a folder as exam has it for a task on a "
                        "tree.", 2)
    try:
        task = read_task(folder)
        find_proof(task)
        _check_tree(task)
    except ExamError as error:
        raise ExamError(f"the task {name}: {error.message}", error.code) from None
    try:
        if os.path.isfile(os.path.join(folder, "task.md")):
            _refuse_note(os.path.join(folder, "task.md"))
        _check_links(task.tree, _on_disk(task.tree))
    except ExamError as error:
        raise ExamError(f"the task {name}: {error.message}", error.code) from None
    text = _sent_text(os.path.join(folder, "task.md"), [task])
    path = os.path.join(folder, "shown")
    listed = _text(path)
    coder_format = _coder_format(folder)
    review = _review(folder, task)
    sums = {"task": task_sum(task), "text": _sum(text), "shown": _sum(listed), "coder_format": coder_format}
    if review:
        sums["review"] = _sum(review)
    return PastTask(name, task, text, _shown(path, listed, task), coder_format, sums, review)


def _check_for_a_coder(past, coder):
    """in-house-tools' lmt-code changes one module, which it reads with this Python's own parser."""
    def refuse(problem):
        raise ExamError(f"the task {past.name} {problem}: leave the task out, or that maker.", 2)

    names = past.task.may_change
    if len(names) > 1:
        refuse(f"may change {len(names)} files, and a coder ({coder}) changes one module only")
    if not names[0].endswith(".py") or not _is_plain_file(past.task.tree, names[0]):
        refuse(f"changes {names[0]}, and a coder ({coder}) changes one Python module that is in the tree")
    with open(os.path.join(past.task.tree, names[0]), "rb") as handle:
        source = handle.read()
    try:
        ast.parse(source)
    except (SyntaxError, ValueError):
        refuse(f"changes {names[0]}, which does not parse as Python {sys.version_info[0]}.{sys.version_info[1]}, so a "
               f"coder ({coder}) cannot be asked")


def _chosen(flag, names, there, where):
    for name in names or []:
        if name not in there:
            raise ExamError(f"{flag} names {name}, which is not in {where} ({', '.join(there)}).", 2)
    return [name for name in there if not names or name in names]


def _task_names(folder):
    names = os.listdir(folder) if os.path.isdir(folder) else []
    found = sorted(name for name in names if os.path.isdir(os.path.join(folder, name)))
    if not found:
        raise ExamError(f"no tasks in {folder}: put a folder there for each task.", 2)
    return found


def read_replay(folder, home, only=None, some=None):
    """The replay in folder, every part of it checked; only, some: the makers and the tasks chosen, all of them if None."""
    if not os.path.isdir(folder):
        raise ExamError(f"no folder at {folder}: give the folder that holds replay.conf.", 2)
    conf = read_conf(os.path.join(folder, "replay.conf"), home)
    top = os.path.join(folder, "tasks")
    names = _task_names(top)
    makers = _chosen("--only", only, [maker.name for maker in conf.makers], "MAKERS")
    chosen = _chosen("--tasks", some, names, "tasks/")
    every = [_past_task(os.path.join(top, name), name) for name in names]
    needed = ["wrapper.md"] * bool(conf.of_kind(CLAUDE)) + ["mend.md"] * bool(conf.mends)
    texts = {name: _sent_text(os.path.join(folder, name), [past.task for past in every]) for name in needed}
    found = Replay(folder, conf, [maker for maker in conf.makers if maker.name in makers],
                   [past for past in every if past.name in chosen], every, texts)
    coder = next((maker.name for maker in found.makers if maker.kind == CODER), None)
    for past in found.tasks if coder else []:
        _check_for_a_coder(past, coder)
    return found


def as_begun(replay, releases):
    """What must stay the same from a replay's first run to its last (replaysteps.begin)."""
    return {"settings": replay.conf.values, "tasks": {past.name: past.sums for past in replay.every_task},
            "texts": {name: _sum(text) for name, text in replay.texts.items()}, "releases": releases}
