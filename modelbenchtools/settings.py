"""Reading a test folder's exam.conf: KEY=value lines, read and never run."""

import ast
import os
import re
from dataclasses import dataclass

from modelbenchtools.errors import ExamError

KEYS = (
    "PROGRAM",
    "PROGRAM_VARIABLE",
    "KEPT_BACK_TESTS",
    "STAND_INS_FOLDER",
    "STAND_INS",
    "ALLOWED_TOOLS",
    "ATTEMPT_EXECUTABLES",
    "REFUSED_PROGRAMS",
    "PYTHON",
    "TOOLS_FOLDER",
    "TIME_LIMIT",
    "GIVEN_SUITE",
    "EMPTY_MAY_PASS",
)

_NAME = re.compile(r"[A-Za-z0-9_.+-]+")
_VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_MODULE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*")


@dataclass
class Settings:
    program: str
    program_variable: str
    kept_back_tests: list[str]
    stand_ins_folder: str
    stand_ins: list[str]
    allowed_tools: list[str]
    attempt_executables: list[str]
    refused_programs: list[str]
    python: str
    tools_folder: str
    time_limit: int
    given_suite: str
    empty_may_pass: list[str]


def _refuse(path, problem):
    raise ExamError(f"{path}: {problem}; fix the settings file and run again.", 2)


def _unquote(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _parse(path, text):
    values = {}
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            _refuse(path, f"line {number} has no = (each line is KEY=value)")
        key, _, value = line.partition("=")
        key = key.strip()
        if key in values:
            _refuse(path, f"{key} is given twice")
        values[key] = _unquote(value.strip())
    return values


def _is_file_name(value):
    return bool(_NAME.fullmatch(value)) and value not in (".", "..")


def _is_inside(value):
    """A relative folder that stays inside the test folder."""
    parts = value.split("/")
    return not value.startswith("/") and ".." not in parts and all(parts)


def _check(path, values):
    if not _is_file_name(values["PROGRAM"]):
        _refuse(path, "PROGRAM must be a file name, with no folder")
    if not _VARIABLE.fullmatch(values["PROGRAM_VARIABLE"]):
        _refuse(path, "PROGRAM_VARIABLE must be an environment variable's name")
    modules = values["KEPT_BACK_TESTS"].split()
    if not modules or not all(_MODULE.fullmatch(m) for m in modules):
        _refuse(path, "KEPT_BACK_TESTS must name one or more test modules, such as test_cli")
    if not _is_inside(values["STAND_INS_FOLDER"]):
        _refuse(path, "STAND_INS_FOLDER must be a folder inside the test folder")
    if values["GIVEN_SUITE"] and not _is_inside(values["GIVEN_SUITE"]):
        _refuse(path, "GIVEN_SUITE must be empty or a folder inside the test folder")
    for key in ("STAND_INS", "ALLOWED_TOOLS", "ATTEMPT_EXECUTABLES", "REFUSED_PROGRAMS"):
        if not all(_is_file_name(name) for name in values[key].split()):
            _refuse(path, f"{key} must name programs, with no folder")
    both = sorted(set(values["REFUSED_PROGRAMS"].split()) & set(values["ALLOWED_TOOLS"].split()))
    if both:
        _refuse(path, f"{', '.join(both)} is both in REFUSED_PROGRAMS and in ALLOWED_TOOLS")
    if not values["PYTHON"].startswith("/"):
        _refuse(path, "PYTHON must be an absolute path, such as /usr/bin/python3")
    limit = values["TIME_LIMIT"]
    if not limit.isdigit() or int(limit) < 1:
        _refuse(path, "TIME_LIMIT must be a whole number of seconds, at least 1")


def _check_empty_may_pass(path, names, modules):
    """Each name must be a test defined in a kept-back module: read with ast, never imported."""
    kept_back = os.path.join(os.path.dirname(os.path.abspath(path)), "kept-back")
    trees = {}
    for name in names:
        parts = name.split(".")
        if len(parts) < 3 or not all(_VARIABLE.fullmatch(part) for part in parts):
            _refuse(path, f"EMPTY_MAY_PASS must name tests as module.Class.test, not {name!r}")
        module, class_name, method = ".".join(parts[:-2]), parts[-2], parts[-1]
        if module not in modules:
            _refuse(path, f"EMPTY_MAY_PASS names {name}, but {module} is not in KEPT_BACK_TESTS")
        if module not in trees:
            source = os.path.join(kept_back, *module.split(".")) + ".py"
            shown = "kept-back/" + module.replace(".", "/") + ".py"
            try:
                with open(source, encoding="utf-8") as handle:
                    trees[module] = ast.parse(handle.read())
            except FileNotFoundError:
                _refuse(path, f"EMPTY_MAY_PASS names {name}, but {shown} is not there")
            except (SyntaxError, ValueError):
                _refuse(path, f"EMPTY_MAY_PASS names {name}, but {shown} does not parse")
        defined = any(isinstance(node, ast.ClassDef) and node.name == class_name and any(
            isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == method
            for item in node.body) for node in trees[module].body)
        if not defined:
            _refuse(path, f"EMPTY_MAY_PASS: {name} is not a kept-back test (no such class and "
                    "method in its module)")


def read_settings(path):
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        raise ExamError(
            f"no settings file at {path}; every test folder needs an exam.conf "
            "(see the README, 'Settings').",
            2,
        ) from None
    except UnicodeDecodeError:
        _refuse(path, "the file is not UTF-8 text")
    values = _parse(path, text)
    unknown = [key for key in values if key not in KEYS]
    if unknown:
        _refuse(path, "unknown setting " + ", ".join(unknown))
    missing = [key for key in KEYS if key not in values]
    if missing:
        _refuse(path, "missing setting " + ", ".join(missing))
    _check(path, values)
    _check_empty_may_pass(path, values["EMPTY_MAY_PASS"].split(), values["KEPT_BACK_TESTS"].split())
    return Settings(
        program=values["PROGRAM"],
        program_variable=values["PROGRAM_VARIABLE"],
        kept_back_tests=values["KEPT_BACK_TESTS"].split(),
        stand_ins_folder=values["STAND_INS_FOLDER"],
        stand_ins=values["STAND_INS"].split(),
        allowed_tools=values["ALLOWED_TOOLS"].split(),
        attempt_executables=values["ATTEMPT_EXECUTABLES"].split(),
        refused_programs=values["REFUSED_PROGRAMS"].split(),
        python=values["PYTHON"],
        tools_folder=os.path.expanduser(values["TOOLS_FOLDER"]),
        time_limit=int(values["TIME_LIMIT"]),
        given_suite=values["GIVEN_SUITE"],
        empty_may_pass=values["EMPTY_MAY_PASS"].split(),
    )
