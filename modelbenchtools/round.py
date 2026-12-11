"""round: test models on a task, each on the server's card through its service, then letter the
attempts for blind marking (PLAN.md, "round in detail"). It reaches the server only through
server-tools' server-card and server-copy."""

import argparse
import datetime
import json
import os
import posixpath
import secrets
import shlex
import subprocess
import sys

from modelbenchtools.roundconf import RoundError, job_name, read_machine, read_round

_REFUSED = (140, 141, 142)
_UNREACHABLE = 143


def _parser():
    parser = argparse.ArgumentParser(
        prog="round",
        description="Test models on a task: each model works on it in the sandbox on the server's "
        "card, through its card service, its attempt is brought home, and the attempts are "
        "lettered for blind marking. Run again to carry on: only what is missing is done.")
    parser.add_argument("round", metavar="ROUND-FOLDER",
                        help="round.conf, task.md and given/ (read only; nothing else is sent)")
    parser.add_argument("--work", metavar="FOLDER", required=True,
                        help="the round's own folder at home: new, or as an earlier run left it")
    parser.add_argument("--out", metavar="FOLDER", required=True,
                        help="the folder that goes to the marking (as letter's)")
    parser.add_argument("--key", metavar="FILE", required=True,
                        help="a new file for the key, outside OUT (as letter's)")
    parser.add_argument("--settings", metavar="FILE",
                        help="this machine's settings (default ~/.model-bench-tools.conf)")
    parser.add_argument("--dry-run", action="store_true",
                        help="make every check, read the services, and say what would run")
    return parser


def _inside(path, folder):
    path, folder = os.path.abspath(path), os.path.abspath(folder)
    return os.path.commonpath([path, folder]) == folder


def _said(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


class _Round:
    """One round: its settings, its folders, and the server-tools command lines for it."""

    def __init__(self, a, now, rand, home):
        self.a = a
        self.machine = read_machine(a.settings or os.path.join(home, ".model-bench-tools.conf"),
                                    home)
        self.folder = a.round
        self.settings = read_round(os.path.join(self.folder, "round.conf"))
        self.given = os.path.join(self.folder, "given")
        self.has_given = os.path.isdir(self.given)
        self.sums = os.path.join(a.out, f"SUMS-{'-'.join(self.settings.letters)}.txt")
        self._check_folders()
        self.id = self._round_id(now, rand)
        self.remote = f"{self.machine.server_folder}/rounds/{self.id}"
        self.project = posixpath.basename(self.machine.server_folder.rstrip("/"))

    def _check_folders(self):
        a = self.a
        if not os.path.isfile(os.path.join(self.folder, "task.md")):
            raise RoundError(f"no task.md in {self.folder}; write the task to send there.", 2)
        for name in sorted(os.listdir(self.given)) if self.has_given else []:
            if not os.path.isfile(os.path.join(self.given, name)):
                raise RoundError(f"{self.given} holds {name}, which is not a plain file; give the "
                                 "given files only, no folders.", 2)
        if not os.path.isdir(a.out):
            raise RoundError(f"--out {a.out} is not a folder; make it, or name the folder that "
                             "goes to the marking.", 2)
        if _inside(a.key, a.out):
            raise RoundError(f"--key {a.key} is inside --out {a.out}: keep the key out of what "
                             "goes to the marking.", 2)
        if _inside(a.work, a.out):
            raise RoundError(f"--work {a.work} is inside --out {a.out}: the work folder names the "
                             "models; keep it out of what goes to the marking.", 2)
        if os.path.lexists(a.key):
            raise RoundError(f"{a.key} is there already; already lettered? Name a new key file.",
                             3)
        for letter in self.settings.letters:
            if os.path.lexists(os.path.join(a.out, letter)):
                raise RoundError(f"{os.path.join(a.out, letter)} is there already; already "
                                 "lettered? Give letters not yet used in OUT.", 3)
        if os.path.lexists(self.sums):
            raise RoundError(f"{self.sums} is there already; already lettered?", 3)
        if (os.path.isdir(a.work) and os.listdir(a.work)
                and not os.path.isfile(os.path.join(a.work, "round.json"))):
            raise RoundError(f"--work {a.work} holds other things and no round.json: give a new "
                             "folder, or the one an earlier run of this round used.", 2)

    def _round_id(self, now, rand):
        record = os.path.join(self.a.work, "round.json")
        if os.path.isfile(record):
            with open(record, encoding="utf-8") as handle:
                return json.load(handle)["id"]
        when = (now or (lambda: datetime.datetime.now(datetime.timezone.utc)))()
        figures = (rand or (lambda: secrets.randbits(24)))() & 0xFFFFFF
        return f"{when.astimezone(datetime.timezone.utc):%Y%m%d-%H%M%S}-{figures:06x}"

    def tool(self, program, *arguments):
        line = [os.path.join(self.machine.server_tools, program),
                "--settings", self.machine.server_settings]
        if self.machine.server:
            line += ["--server", self.machine.server]
        return line + list(arguments)

    def check_tools(self):
        for program in ("server-card", "server-copy"):
            if not os.access(os.path.join(self.machine.server_tools, program), os.X_OK):
                raise RoundError(
                    f"server-tools' {program} is not in {self.machine.server_tools}. round reaches "
                    "the server only through server-tools "
                    "(https://github.com/douglassquirrel/server-tools), usually checked out at "
                    "~/projects/code/server-tools-code/server-tools: clone it there, or set "
                    "SERVER_TOOLS in the settings file to the folder it is in.", 20)

    def refused(self, program, code):
        if code in _REFUSED:
            raise RoundError(f"server-tools refused the server or its settings ({program} exit "
                             f"{code}): see its message above, and check "
                             f"{self.machine.server_settings}.", 22)
        if code == _UNREACHABLE:
            raise RoundError(f"the server cannot be reached ({program} exit {code}): it may be "
                             f"stopped, or its address in {self.machine.server_settings} out of "
                             "date; round never starts a server.", 23)

    def services(self):
        """Each model's card service: its endpoint, model and context."""
        done = subprocess.run(self.tool("server-card", "services", "--json"),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=False)
        if done.returncode:
            self.refused("server-card", done.returncode)
            raise RoundError(f"server-card services --json failed (exit {done.returncode}): see "
                             "its message above.", 25)
        try:
            found = json.loads(done.stdout)
            usable = {service["name"]: service for service in found["services"]}
            unusable = {service["name"]: service["why"] for service in found["unusable"]}
        except (ValueError, KeyError, TypeError):
            raise RoundError("server-card services --json gave no list of services that round "
                             "can read; check server-tools' version.", 25) from None
        chosen = {}
        for model in self.settings.models:
            if model in unusable:
                problem = f"{model} cannot be used: {unusable[model]}"
            elif model not in usable:
                there = f"there are: {', '.join(sorted(usable))}" if usable else "there are none"
                problem = f"{model} is not a card service on the server ({there})"
            elif not usable[model].get("endpoint"):
                problem = f"{model}'s service file gives no ENDPOINT"
            elif not usable[model].get("model"):
                problem = f"{model}'s service file gives no MODEL"
            else:
                chosen[model] = usable[model]
                continue
            raise RoundError(f"{problem}; ask model-manager-tools for its service, or leave it out "
                             "of MODELS. Nothing was sent.", 25)
        return chosen

    def put_line(self):
        return self.tool("server-copy", "put", f"TEMP/{self.id}",
                         f"{self.machine.server_folder}/rounds")

    def card_line(self, model, service, resume=False):
        s, r = self.settings, self.remote
        line = ["python3", "-I", f"{self.machine.server_folder}/current/attempt",
                "--settings", f"{r}/attempt.conf", "--task", f"{r}/task.md"]
        if self.has_given:
            line += ["--given", f"{r}/given"]
        line += ["--dir", f"{r}/attempts/{model}", "--log", f"{r}/logs/{model}.jsonl",
                 "--model", service["model"], "--endpoint", service["endpoint"], "--think", s.think,
                 "--minutes", str(s.minutes), "--turns", str(s.turns),
                 "--command-seconds", str(s.command_seconds)]
        if s.checkers:
            line.append("--checkers")
        if service.get("context"):
            line += ["--window", str(service["context"])]
        line += s.options[model]
        if resume:
            line.append("--resume")
        return self.tool("server-card", "run", "--who", self.project,
                         "--name", job_name(self.id, model), "--limit", s.limit,
                         "--uses", model, "--", *line)

    def ended_at_home(self, model):
        return _ended(os.path.join(self.a.work, model, "log.jsonl"))

    def dry_run(self, services):
        given = len(os.listdir(self.given)) if self.has_given else 0
        parts = (f"task.md, {given} given file{'' if given == 1 else 's'} and attempt.conf"
                 if given else "task.md and attempt.conf")
        print(f"would send {parts} to {self.remote}:")
        print("  " + _quoted(self.put_line()))
        for model in self.settings.models:
            if self.ended_at_home(model):
                print(f"{model} ended already: skipped")
                continue
            print(f"would run {model} on the card:")
            print("  " + _quoted(self.card_line(model, services[model])))
        print(f"would then fetch each attempt into {self.a.work}, letter "
              f"{_said(self.settings.letters)} into {self.a.out} (sums to {self.sums}, key to "
              f"{self.a.key}), and remove {self.remote} from the server")
        return 0


def _quoted(line):
    return " ".join(shlex.quote(word) for word in line)


def _ended(log):
    """Whether an attempt's log holds its end event."""
    try:
        with open(log, encoding="utf-8") as handle:
            return any(json.loads(line).get("event") == "end" for line in handle if line.strip())
    except (OSError, ValueError):
        return False


def main(argv=None, now=None, rand=None, shuffle=None, home=None):
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as leaving:
        if leaving.code == 0:
            raise
        return leaving.code if isinstance(leaving.code, int) else 2
    try:
        this = _Round(arguments, now, rand, home or os.path.expanduser("~"))
        this.check_tools()
        services = this.services()
        if arguments.dry_run:
            return this.dry_run(services)
        return 1
    except RoundError as error:
        print(f"round: {error.message}", file=sys.stderr)
        return error.code
