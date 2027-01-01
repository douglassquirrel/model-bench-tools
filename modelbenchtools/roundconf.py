"""Reading a round's round.conf and this machine's settings for round (PLAN.md, "round in detail").
Both are KEY=value lines, read and never run."""

import math
import os
import re
import shlex
from dataclasses import dataclass

from modelbenchtools import attempt

NEEDED = ("MODELS", "LETTERS", "FILES", "THINK", "MINUTES", "TURNS", "COMMAND_SECONDS", "LIMIT",
          "CHECKERS")
# attempt's options a round may set: the maker's settings and the talk's size, nothing that says
# where the model is, what it works on or where anything goes.
ALLOWED = ("--temperature", "--top-p", "--top-k", "--min-p", "--presence-penalty",
           "--reasoning-effort", "--max-tokens", "--max-context", "--keep-reasoning")
_SERVICE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_LETTER = re.compile(r"[A-Z]{1,2}")
_WHOLE = re.compile(r"[0-9]+")
_DURATION = re.compile(r"[0-9]+(\.[0-9]+)?[smh]")
CLAUDE = "claude"
CLAUDE_KEYS = ("CLAUDE_MODEL", "CLAUDE_EFFORT", "CLAUDE_BUDGET")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
_RELAY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "claude-relay")


CHECKERS = ("ruff", "pylint", "vulture", "radon", "coverage")
# With this file in the round folder each model has a second pass, on the task and what the file says.
REVIEW = "review.md"


class RoundError(Exception):
    """A round that cannot go on: a plain message, and the exit code for it."""

    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass
class Round:
    models: list
    letters: list
    files: list
    think: str
    minutes: int
    turns: int
    command_seconds: int
    limit: str
    checkers: bool
    options: dict
    claude: dict = None
    # Every KEY=value of round.conf, as written.
    values: dict = None
    # Whether each model has a second pass: review.md is in the round folder.
    mend: bool = False


@dataclass
class Machine:
    server_tools: str
    server_settings: str
    server: str
    server_folder: str
    bwrap: str
    checkers_folder: str
    python_said: str
    claude_relay: str = ""
    run_as: str = ""
    server_python: str = "/usr/bin/python3"
    checkers_said: dict = None


def _parse(text, refuse, known=None):
    values = {}
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            refuse(f"line {number} has no = (each line is KEY=value)")
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key in values:
            refuse(f"{key} is given twice")
        if known is not None and not known(key):
            refuse(f"{key} is not a key round knows (a typing mistake?)")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def read_round(path):
    """The round's settings from its round.conf; RoundError (exit 2) naming what is wrong."""
    def refuse(problem):
        raise RoundError(f"{path}: {problem}; fix the round's settings and run again.", 2)

    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        raise RoundError(f"no round.conf at {path}; write the round's settings there (README, "
                         "\"round\").", 2) from None
    except UnicodeDecodeError:
        refuse("the file is not UTF-8 text")
    values = _parse(text, refuse, lambda key: key in NEEDED or key in CLAUDE_KEYS
                    or key == "OPTIONS" or key.startswith("OPTIONS_"))
    for key in NEEDED:
        if key not in values:
            refuse(f"{key} is missing")
    models = _names(values["MODELS"], "MODELS", refuse)
    for model in models:
        if not _SERVICE.fullmatch(model):
            refuse(f"MODELS: {model} is not a card service's name (letters, digits, ., _ and -, "
                   "starting with a letter or digit)")
    letters = _names(values["LETTERS"], "LETTERS", refuse)
    for letter in letters:
        if not _LETTER.fullmatch(letter):
            refuse(f"LETTERS: {letter} is not one or two capitals")
    mend = os.path.lexists(os.path.join(os.path.dirname(path), REVIEW))
    if len(letters) != len(models) * (2 if mend else 1):
        given = f"LETTERS gives {len(letters)} letter{'' if len(letters) == 1 else 's'} for {len(models)} models"
        refuse(f"{given}, and with {REVIEW} each model answers twice: give two for each" if mend else f"{given}; give one for each")
    files = _names(values["FILES"], "FILES", refuse)
    for name in files:
        if "/" in name or name in (".", ".."):
            refuse(f"FILES: {name} is not a file name")
    if values["THINK"] not in ("on", "off"):
        refuse(f"THINK is {values['THINK']!r}: give on or off")
    for key in ("MINUTES", "TURNS"):
        if not _WHOLE.fullmatch(values[key]):
            refuse(f"{key} is {values[key]!r}: give a whole number, 0 for no limit")
    if not _WHOLE.fullmatch(values["COMMAND_SECONDS"]) or int(values["COMMAND_SECONDS"]) < 1:
        refuse(f"COMMAND_SECONDS is {values['COMMAND_SECONDS']!r}: give a whole number of "
               "seconds, at least 1")
    if not _DURATION.fullmatch(values["LIMIT"]):
        refuse(f"LIMIT is {values['LIMIT']!r}: give the card's ceiling like 90m or 8h")
    if values["CHECKERS"] not in ("yes", "no"):
        refuse(f"CHECKERS is {values['CHECKERS']!r}: give yes or no")
    common = _options(values.get("OPTIONS", ""), "OPTIONS", refuse)
    options = {model: list(common) for model in models}
    for key in sorted(values):
        if key.startswith("OPTIONS_"):
            model = key[len("OPTIONS_"):]
            if model not in models:
                refuse(f"{key} names {model}, which is not in MODELS")
            options[model] += _options(values[key], key, refuse)
    return Round(models=models, letters=letters, files=files, think=values["THINK"],
                 minutes=int(values["MINUTES"]), turns=int(values["TURNS"]),
                 command_seconds=int(values["COMMAND_SECONDS"]), limit=values["LIMIT"],
                 checkers=values["CHECKERS"] == "yes", options=options,
                 claude=_claude(values, models, refuse), values=values, mend=mend)


def _claude(values, models, refuse):
    """Claude's settings, when claude is in MODELS (PLAN.md, "The Claude reference attempt")."""
    given = [key for key in CLAUDE_KEYS if key in values]
    if CLAUDE not in models:
        if given:
            refuse(f"{given[0]} is given, but claude is not in MODELS")
        return None
    for key in CLAUDE_KEYS:
        if key not in values:
            refuse(f"{key} is missing (claude is in MODELS)")
    if values["CLAUDE_EFFORT"] not in EFFORTS:
        refuse(f"CLAUDE_EFFORT is {values['CLAUDE_EFFORT']!r}: give {', '.join(EFFORTS[:-1])} or "
               f"{EFFORTS[-1]}")
    try:
        budget = float(values["CLAUDE_BUDGET"])
    except ValueError:
        budget = 0
    if not (math.isfinite(budget) and budget > 0):
        refuse(f"CLAUDE_BUDGET is {values['CLAUDE_BUDGET']!r}: give the most the attempt may "
               "cost, in US dollars, more than 0")
    return {"model": values["CLAUDE_MODEL"], "effort": values["CLAUDE_EFFORT"],
            "budget": values["CLAUDE_BUDGET"], "budget_usd": budget}


def _names(value, key, refuse):
    names = value.split()
    if not names:
        refuse(f"{key} is empty")
    for name in names:
        if names.count(name) > 1:
            refuse(f"{key} gives {name} twice")
    return names


class _Refused(Exception):
    pass


def _options(value, key, refuse):
    """attempt's options from one OPTIONS line, each allowed and each taken by attempt's parser."""
    try:
        words = shlex.split(value)
    except ValueError as error:
        refuse(f"{key} cannot be read as words: {error}")
    for word in words:
        if word.startswith("-") and word.partition("=")[0] not in ALLOWED:
            refuse(f"{key}: {word.partition('=')[0]} is not one of the options a round may set "
                   f"({', '.join(ALLOWED)})")
    parser = attempt._parser()

    def error(message):
        raise _Refused(message)

    parser.error = error
    try:
        parser.parse_args(["--settings", "s", "--task", "t", "--dir", "d", "--log", "l",
                           "--model", "m", "--endpoint", "e", "--think", "on", *words])
    except _Refused as refused:
        refuse(f"{key}: attempt does not take {' '.join(words)!r}: {refused}")
    return words


def _checkers_said(value, refuse):
    """{"ruff": "0.17.6", ...} from "ruff 0.17.6 pylint 3.3.9"."""
    words = value.split()
    names, versions = words[::2], words[1::2]
    if (len(names) != len(versions) or not all(name in CHECKERS for name in names)
            or not all(re.fullmatch(r"[0-9][0-9.]*", version) for version in versions)):
        refuse(f"CHECKERS_SAID is {value!r}: give each checker and its version, like ruff 0.17.6 "
               f"pylint 3.3.9 (the checkers are {', '.join(CHECKERS)})")
    return dict(zip(names, versions))


def default_settings(home):
    """Where this machine's settings are looked for when none are named."""
    return os.path.join(home, ".model-bench-tools.conf")


def read_machine(path, home):
    """This machine's settings for round, each missing one its default; the default file may be missing, one that was named may not.
    Keys of other commands are left alone."""
    def refuse(problem):
        raise RoundError(f"{path}: {problem}; fix the settings and run again.", 2)

    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        if path != default_settings(home):
            raise RoundError(f"no settings file at {path}: check the name given with --settings, or leave it out for "
                             "~/.model-bench-tools.conf.", 2) from None
        text = ""
    except UnicodeDecodeError:
        refuse("the file is not UTF-8 text")
    values = {key: home + value[1:] if value.startswith("~/") else value
              for key, value in _parse(text, refuse).items()}
    found = Machine(
        server_tools=values.get("SERVER_TOOLS", f"{home}/projects/code/server-tools-code/server-tools"),
        server_settings=values.get("SERVER_SETTINGS", f"{home}/projects/servers/servers.conf"),
        server=values.get("SERVER", ""),
        server_folder=values.get("SERVER_FOLDER", "/data/work/model-bench-tools"),
        bwrap=values.get("BWRAP", "/usr/bin/bwrap"),
        checkers_folder=values.get("CHECKERS_FOLDER", "/usr/local/lib/code-checkers/bin"),
        python_said=values.get("PYTHON_SAID", "3.14"),
        claude_relay=values.get("CLAUDE_RELAY", _RELAY),
        run_as=values.get("RUN_AS", ""),
        server_python=values.get("SERVER_PYTHON", "/usr/bin/python3"),
        checkers_said=_checkers_said(values.get("CHECKERS_SAID", ""), refuse))
    if found.run_as and not re.fullmatch(r"[a-z_][a-z0-9_-]*", found.run_as):
        refuse(f"RUN_AS is {found.run_as!r}: give the name of an account on the server (lower-case "
               "letters, digits, - and _, beginning with a letter)")
    if not found.server_folder.startswith("/"):
        refuse(f"SERVER_FOLDER is {found.server_folder!r}: give the folder's whole path on the "
               "server, starting /")
    return found


def job_name(round_id, service, mend=False):
    """The card's name for one model's job in this round, or for its second pass: at most 40 characters, as card takes."""
    return f"{'mend' if mend else 'round'} {round_id[-6:]} {service}"[:40]


def allowance(words, think):
    """A turn's allowance in tokens, as attempt will ask it: --max-tokens if the options give it,
    else 30000 with reasoning and 16000 without."""
    given = attempt._parser().parse_args(
        ["--settings", "s", "--task", "t", "--dir", "d", "--log", "l", "--model", "m",
         "--endpoint", "e", "--think", think, *words]).max_tokens
    return given or (30000 if think == "on" else 16000)
