"""Reading a test folder's exam.conf: KEY=value lines, read and never run."""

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
    "PYTHON",
    "TOOLS_FOLDER",
    "TIME_LIMIT",
    "GIVEN_SUITE",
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
    python: str
    tools_folder: str
    time_limit: int
    given_suite: str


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
    for key in ("STAND_INS", "ALLOWED_TOOLS", "ATTEMPT_EXECUTABLES"):
        if not all(_is_file_name(name) for name in values[key].split()):
            _refuse(path, f"{key} must name programs, with no folder")
    if not values["PYTHON"].startswith("/"):
        _refuse(path, "PYTHON must be an absolute path, such as /usr/bin/python3")
    limit = values["TIME_LIMIT"]
    if not limit.isdigit() or int(limit) < 1:
        _refuse(path, "TIME_LIMIT must be a whole number of seconds, at least 1")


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
    return Settings(
        program=values["PROGRAM"],
        program_variable=values["PROGRAM_VARIABLE"],
        kept_back_tests=values["KEPT_BACK_TESTS"].split(),
        stand_ins_folder=values["STAND_INS_FOLDER"],
        stand_ins=values["STAND_INS"].split(),
        allowed_tools=values["ALLOWED_TOOLS"].split(),
        attempt_executables=values["ATTEMPT_EXECUTABLES"].split(),
        python=values["PYTHON"],
        tools_folder=os.path.expanduser(values["TOOLS_FOLDER"]),
        time_limit=int(values["TIME_LIMIT"]),
        given_suite=values["GIVEN_SUITE"],
    )
