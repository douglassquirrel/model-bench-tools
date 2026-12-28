"""What a replay stands on, asked before any maker is: the server's exam, the coders' services, and which release of each
program will make and mark the answers (PLAN.md, "replay"). The server is reached only through server-tools."""

from __future__ import annotations

import json
import os
import subprocess

from modelbenchtools.about import TASK_CODE, code_sum
from modelbenchtools.errors import ExamError
from modelbenchtools.replayconf import CLAUDE, CODER

# This checkout's files that have a say in a replay's answers and marks: its release is their sum, so that a commit to
# anything else, its README say, does not stop a replay half-way.
CODE = (*TASK_CODE, "replay", *(f"modelbenchtools/{name}.py" for name in (
    "cli", "headless", "onserver", "replay", "replayclaude", "replaycoder", "replaycommands", "replayconf", "replaycopy", "replayfolder", "replaymark",
    "replaymoney", "replayrun", "replayserver", "replaysteps", "roundconf", "stopping", "taskserver")))


class EveryTask:
    """All the tasks at once, as onserver's check sees a test folder: one question to the server, not one a task."""

    sum_key, code = "task_code", TASK_CODE

    def __init__(self, tasks):
        self.used = {words[0] for past in tasks for words in (past.task.lint, past.task.fix) if words}

    def checkers(self, _verb, said):
        return {name: version for name, version in said.items() if name in self.used}


def _said(*line):
    """What a program printed, or None if it could not be run or failed."""
    try:
        done = subprocess.run(line, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                              encoding="utf-8", errors="replace", check=False)
    except OSError:
        return None
    return None if done.returncode else done.stdout


def _in_house_tools(program, profiles):
    if not os.path.isfile(program) or not os.access(program, os.X_OK):
        raise ExamError(f"no lmt-code at {program}: clone in-house-tools, and set LMT_CODE to its lmt-code.", 20)
    if not os.path.isfile(profiles):
        raise ExamError(f"no profiles file at {profiles}: set LMT_PROFILES to the one lmt-code is used with.", 20)
    folder = os.path.dirname(os.path.realpath(program))
    # Told to take no lock, git writes nothing in that checkout.
    git = ("git", "--no-optional-locks", "-C", folder)
    commit = _said(*git, "rev-parse", "HEAD")
    changed = _said(*git, "status", "--porcelain", "-z", "--untracked-files=no")
    if not commit or changed is None:
        raise ExamError(f"the commit of in-house-tools could not be told (git failed in {folder}): replay records which "
                        "release made each answer, so LMT_CODE must be in a git checkout.", 20)
    return commit.strip()[:12] + (" with uncommitted changes" if changed else "")


def _claude_code(program):
    said = _said(program, "--version")
    if not said:
        raise ExamError(f"{program} --version could not be run: install Claude Code, or set CLAUDE to its program.", 20)
    return said.strip()


def releases(conf):
    """{what: which release of it}, for each program that makes or marks this replay's answers."""
    found = {"this checkout": code_sum(names=CODE)[:12]}
    if conf.of_kind(CODER):
        found["in-house-tools"] = _in_house_tools(conf.lmt_code, conf.lmt_profiles)
    if conf.of_kind(CLAUDE):
        found["Claude Code"] = _claude_code(conf.claude)
    return found


def _services(server):
    """({a usable service's name}, {an unusable one's name: why}) from the card."""
    code, said = server.call("server-card", "services", "--json", run_as=False)
    if code in (140, 141, 142):
        raise ExamError(f"server-tools refused the server or its settings (server-card exit {code}): see its message above, "
                        f"and check {server.machine.server_settings} and SERVER.", 22)
    if code == 143:
        raise ExamError(f"the server cannot be reached (server-card exit {code}): it may be stopped, or its address in "
                        f"{server.machine.server_settings} out of date; replay never starts a server.", 23)
    # 129 with a list printed: some other service file cannot be used (server-tools, cardservices).
    if code and not (code == 129 and said.strip()):
        raise ExamError(f"server-card services --json failed (exit {code}): see its message above.", 25)
    try:
        found = json.loads(said)
        return {each["name"] for each in found["services"]}, {each["name"]: each["why"] for each in found["unusable"]}
    except (ValueError, KeyError, TypeError):
        raise ExamError("server-card services --json gave no list replay can read: check that server-tools is up to date.",
                        25) from None


# The projects whose releases on the server have a say in a coder's answer: how it is asked, how its model is served, whose turn it is.
HAVE_A_SAY = ("in-house-tools", "model-manager-tools", "server-tools")
# Run there by sh, the folder the releases are in as $1 and the projects after it: "PROJECT releases/RELEASE", a line each that is there.
ASKS_RELEASES = ('cd "$1" || exit; shift; for name in "$@"; do [ -L "$name/current" ] && echo "$name $(readlink "$name/current")"; '
                 'done; :')


def releases_there(server):
    """{project: its release on the server}, or None if the server does not say: a reader is told then that they are not known."""
    code, said = server.call("server-run", "--timeout", "120s", "--args", "sh", "-c", ASKS_RELEASES, "sh", os.path.dirname(server.folder),
                             *HAVE_A_SAY)
    found = dict(line.split(" ", 1) for line in said.splitlines() if " " in line)
    there = {name: os.path.basename(found[name]) for name in HAVE_A_SAY if name in found}
    return there if code == 0 and there else None


def check_server(server, replay):
    """The server marks as this checkout does, and has each chosen coder's service."""
    server.check("run", EveryTask(replay.tasks))
    coders = [maker for maker in replay.makers if maker.kind == CODER]
    if not coders:
        return
    usable, unusable = _services(server)
    for maker in coders:
        if maker.service in usable:
            continue
        if maker.service in unusable:
            problem = f"cannot be used: {unusable[maker.service]}"
        else:
            there = f"there are: {', '.join(sorted(usable))}" if usable else "there are none"
            problem = f"is not a card service on the server ({there})"
        raise ExamError(f"{maker.service} ({maker.name}) {problem}: ask model-manager-tools for its service, or leave that "
                        "maker out.", 25)
