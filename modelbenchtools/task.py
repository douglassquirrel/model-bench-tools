"""A task on a tree: a test folder with a task.conf, whose answers are changed files in a copy of a repository, tested
with pytest (PLAN.md, "exam for a task on a tree, with pytest"). Read and checked here; nothing is run."""

from __future__ import annotations

import ast
import hashlib
import os
import re
import shlex
import sys
from dataclasses import dataclass, field

from modelbenchtools.errors import ExamError
from modelbenchtools.receive import Refused, _files_under, receive
from modelbenchtools.settings import _is_inside, _parse, _refuse
from modelbenchtools.sums import sum_of

KEYS = ("MAY_CHANGE", "TEST_COMMAND", "GIVEN_TESTS", "KEPT_BACK_TESTS", "PYTHON", "TOOLS_FOLDER", "TIME_LIMIT")
# The form of an answer: may be left out, and then it is not measured. No part of what a proof proves.
FORM_KEYS = ("LINT_COMMAND", "FIX_COMMAND", "LINE_LENGTH", "FUNCTION_LENGTH")
# The machine's own settings: the same task has others on another machine, so they are not in its sum.
MACHINE_KEYS = ("PYTHON", "TOOLS_FOLDER")
# Never copied from the tree: what running or installing leaves behind.
LEFT_OVERS = ("__pycache__", ".pytest_cache", ".venv")

_VARIABLE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)", re.DOTALL)


@dataclass
class Task:
    """folder: the task folder. command: the test command's words after python3. good: the files of the good change."""

    folder: str
    may_change: list[str]
    variables: dict[str, str]
    command: list[str]
    given_tests: list[str]
    kept_back_tests: list[str]
    python: str
    tools_folder: str
    time_limit: int
    good: list[str] = field(default_factory=list)
    lint: list[str] = field(default_factory=list)
    fix: list[str] = field(default_factory=list)
    line_length: int = 0
    function_length: int = 0
    values: dict[str, str] = field(default_factory=dict)

    @property
    def tree(self):
        return os.path.join(self.folder, "tree")


def is_task(folder):
    task, other = (os.path.lexists(os.path.join(folder, name)) for name in ("task.conf", "exam.conf"))
    if task and other:
        raise ExamError(f"{folder} holds both an exam.conf and a task.conf: a test folder is of one kind; take one out.", 2)
    return task


def file_of(name):
    """The file a test's name begins with: tests/test_a.py::test_b[1] is in tests/test_a.py."""
    return name.split("::")[0]


def _words(path, values, key):
    try:
        return shlex.split(values[key])
    except ValueError:
        _refuse(path, f"{key} has a quote that is not closed")


def _command(path, values):
    """(variables, the words after python3) of TEST_COMMAND, read as words, never by a shell."""
    words, variables = _words(path, values, "TEST_COMMAND"), {}
    while words and _VARIABLE.fullmatch(words[0]):
        name, value = _VARIABLE.fullmatch(words.pop(0)).groups()
        variables[name] = value
    pytest_named = any(pair == ("-m", "pytest") for pair in zip(words, words[1:]))
    if not words or words[0] != "python3" or not pytest_named:
        _refuse(path, "TEST_COMMAND must be NAME=value words, if any, then python3 with -m pytest")
    return variables, words[1:]


def _form(path, values):
    """The form's settings, by their names in Task; those left out as if empty."""
    values = {key: values.get(key, "") for key in FORM_KEYS}
    lint, fix = (_words(path, values, key) for key in ("LINT_COMMAND", "FIX_COMMAND"))
    for key, words in (("LINT_COMMAND", lint), ("FIX_COMMAND", fix)):
        if words and "/" in words[0]:
            _refuse(path, f"{key} must begin with a program's name, with no folder")
    if fix and not lint:
        _refuse(path, "FIX_COMMAND needs a LINT_COMMAND, which says what the fixes leave")
    for key in ("LINE_LENGTH", "FUNCTION_LENGTH"):
        if values[key] and not values[key].isdigit():
            _refuse(path, f"{key} must be a whole number, or empty")
    return {"lint": lint, "fix": fix, "line_length": int(values["LINE_LENGTH"] or 0),
            "function_length": int(values["FUNCTION_LENGTH"] or 0)}


def _check_may_change(path, tree, names):
    if not names or not all(_is_inside(name) for name in names):
        _refuse(path, "MAY_CHANGE must name one or more files, by their paths in the tree")
    for name in names:
        parts = name.split("/")
        for number in range(1, len(parts) + 1):
            part = "/".join(parts[:number])
            if os.path.islink(os.path.join(tree, part)):
                _refuse(path, f"MAY_CHANGE names {name}, but {part} is a link in the tree")
        if os.path.isdir(os.path.join(tree, name)):
            _refuse(path, f"MAY_CHANGE names {name}, which is a folder in the tree")


def _check_tests(path, key, names, folder, shown):
    for name in names:
        file = file_of(name)
        if name.startswith("-") or not file or not _is_inside(file):
            _refuse(path, f"{key} must name test files by their paths in the tree, or single tests as FILE::TEST")
        if not os.path.isfile(os.path.join(folder, file)):
            _refuse(path, f"{key} names {file}, which is not in {shown}")


def _defines(source, parts):
    """Whether source defines the test Class::...::test, its parts; False when it cannot be read as Python."""
    try:
        with open(source, encoding="utf-8") as handle:
            body = ast.parse(handle.read()).body
    except (SyntaxError, ValueError):
        return False
    for number, part in enumerate(parts):
        last = number == len(parts) - 1
        kinds = (ast.FunctionDef, ast.AsyncFunctionDef) if last else (ast.ClassDef,)
        found = [node for node in body if isinstance(node, kinds) and node.name == part]
        if not found:
            return False
        body = found[-1].body
    return True


def _check_not_in_the_tree(tree, names):
    """A kept-back test in the tree is one a maker sees. A single case, FILE::TEST[CASE], is looked for by prove."""
    for name in names:
        source = os.path.join(tree, file_of(name))
        parts = name.split("::")[1:]
        if not os.path.lexists(source) or (parts and ("[" in name or not _defines(source, parts))):
            continue
        raise ExamError(f"the kept-back {name} is in the tree, where a maker would see it: take it out of the tree "
                        "and run again.", 2)


def _files(folder, what):
    try:
        return _files_under(what, folder)
    except Refused as reason:
        raise ExamError(f"{reason}: {what} may hold only plain files and folders.", 2) from None


def read_task(folder):
    path = os.path.join(folder, "task.conf")
    try:
        with open(path, encoding="utf-8") as handle:
            values = _parse(path, handle.read())
    except UnicodeDecodeError:
        _refuse(path, "the file is not UTF-8 text")
    is_task(folder)
    for problem, keys in (("unknown", [key for key in values if key not in KEYS + FORM_KEYS]),
                          ("missing", [key for key in KEYS if key not in values])):
        if keys:
            _refuse(path, f"{problem} setting " + ", ".join(keys))
    tree, good = os.path.join(folder, "tree"), os.path.join(folder, "good")
    if not os.path.isdir(tree):
        raise ExamError(f"no tree in {folder}: put the repository as it was before the change there, with no .git.", 2)
    if os.path.lexists(os.path.join(tree, ".git")):
        raise ExamError("the tree holds a .git, whose history may hold the answer: take it out and run again.", 2)
    if not os.path.isdir(good):
        raise ExamError(f"no good change in {folder}: put the known good change's files there, in good/, at their "
                        "paths in the tree.", 2)
    may_change = _words(path, values, "MAY_CHANGE")
    _check_may_change(path, tree, may_change)
    variables, command = _command(path, values)
    given, kept_back = _words(path, values, "GIVEN_TESTS"), _words(path, values, "KEPT_BACK_TESTS")
    if not given:
        _refuse(path, "GIVEN_TESTS must name one or more tests")
    _check_tests(path, "GIVEN_TESTS", given, tree, "the tree")
    _check_tests(path, "KEPT_BACK_TESTS", kept_back, os.path.join(folder, "kept-back"), "kept-back")
    _check_not_in_the_tree(tree, kept_back)
    if not values["PYTHON"].startswith("/"):
        _refuse(path, "PYTHON must be an absolute path, such as /usr/bin/python3")
    if not values["TIME_LIMIT"].isdigit() or int(values["TIME_LIMIT"]) < 1:
        _refuse(path, "TIME_LIMIT must be a whole number of seconds, at least 1")
    changed = _files(good, "good")
    for name in changed:
        if name not in may_change:
            raise ExamError(f"the good change holds {name}, which is not in MAY_CHANGE: an answer could not make it; "
                            f"fix {path} or good/.", 2)
    return Task(folder=folder, may_change=may_change, variables=variables, command=command, given_tests=given,
                kept_back_tests=kept_back, python=values["PYTHON"], time_limit=int(values["TIME_LIMIT"]),
                tools_folder=os.path.expanduser(values["TOOLS_FOLDER"]), good=changed, values=values,
                **_form(path, values))


def _entries(folder):
    """Each file and link under folder, as one line: its path, kind, and contents' sum or where it leads."""
    for top, folders, names in os.walk(folder):
        folders[:] = sorted(name for name in folders if name not in LEFT_OVERS)
        for name in sorted(names + [name for name in folders if os.path.islink(os.path.join(top, name))]):
            path = os.path.join(top, name)
            shown = os.path.relpath(path, folder)
            if os.path.islink(path):
                yield _line(shown, "link", os.readlink(path))
            else:
                yield _line(shown, "run" if os.stat(path).st_mode & 0o100 else "file", sum_of(path))


def _line(*words):
    return "\0".join(words) + "\n"


def task_sum(task):
    """One sum over all that makes the task: a proof is of this task and no other."""
    total = hashlib.sha256()
    for key in KEYS:
        if key not in MACHINE_KEYS:
            total.update(_line(key, task.values[key]).encode())
    for part in ("tree", "good", "kept-back"):
        total.update(_line(part).encode())
        for line in _entries(os.path.join(task.folder, part)):
            total.update(line.encode("utf-8", "surrogateescape"))
    return total.hexdigest()


def _another_file(task, source, letter):
    """The first file an attempt brings that an answer may not change, or None."""
    origin = os.path.join(source, letter)
    if not os.path.isdir(origin) or os.path.islink(origin):
        return None
    try:
        return next((name for name in _files_under(letter, origin) if name not in task.may_change), None)
    except Refused:
        return None


def receive_task(task, letters, source, sums_path, now, dry_run):
    """receive, for the letters that bring only files an answer may change; what else is wrong receive says."""
    good = []
    for letter in letters:
        other = _another_file(task, source, letter)
        if other is None:
            good.append(letter)
        else:
            print(f"exam: {letter} refused: {letter}/{other} is not a file an answer may change (MAY_CHANGE: "
                  f"{', '.join(task.may_change)})", file=sys.stderr)
    code = receive(task.folder, good, source, sums_path, now, dry_run=dry_run) if good else 0
    return code or (0 if good == letters else 3)
