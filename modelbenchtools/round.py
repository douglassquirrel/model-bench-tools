"""round: test models on a task, each on the server's card through its service, then letter the
attempts for blind marking (PLAN.md, "round in detail"). It reaches the server only through
server-tools' server-card, server-copy and, for Claude, server-job."""

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import posixpath
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile

from modelbenchtools import bringhome, letter, talk
from modelbenchtools.attemptlog import CUT_SHORT, read_events, the_stop, why_ended
from modelbenchtools.inside import inside
from modelbenchtools.onlyone import only_one
from modelbenchtools.roundconf import (
    CLAUDE,
    REVIEW,
    RoundError,
    allowance,
    default_settings,
    job_name,
    read_machine,
    read_round,
)
from modelbenchtools.stopping import Stopped, running, stoppable

_REFUSED = {"server-card": (140, 141, 142), "server-copy": (150, 151, 152), "server-job": (200, 201, 202), "server-run": tuple(range(120, 126))}
_UNREACHABLE = {"server-card": 143, "server-copy": 153, "server-job": 203, "server-run": 255}
# server-card services ends so when it has printed its list and some service file cannot be used.
_SOME_UNUSABLE = 129
# server-job's own: no run of that name; wait: the run was ended by stop, its limit or a signal; the server restarted meanwhile.
_NO_SUCH_JOB, _JOB_ENDED, _RESTARTED = 242, 124, 243
# What of round.conf may change between two runs of a round: it changes no answer already made.
_MAY_CHANGE = ("LIMIT", "CLAUDE_BUDGET")
# The Finder writes this into a folder it shows: no one's given file and no model's work, so never sent, recorded or named as missing.
_FINDERS = ".DS_Store"
# The server-card verbs that touch the queue or a job: with RUN_AS they are run as that account (Request 11).
_QUEUE_VERBS = ("run", "status")
# How long round waits for claude-relay to end after Claude's job, before stopping it (seconds).
RELAY_GRACE = 120
# How often it looks, while the job runs, whether the relay has ended (seconds).
LOOK_EVERY = 1
# claude-relay's own: it lost the server, and can be begun again.
_RELAY_LOST_THE_SERVER = 23
_SECONDS = {"s": 1, "m": 60, "h": 3600}
# An answer is named for its model, and a model's second with this after it: a service's name cannot hold the @.
_MEND = "@mend"
# What a model is told between the task and the review, in its second pass.
_BETWEEN = ("\n\n---\n\nThe files in your folder are your first answer to the task above. What follows is a review of this work. Change your "
            "files as the review asks. There is one mend, and no further review.\n\n")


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


def _last_line(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1].rstrip(".") if lines else "it said nothing"


def _said(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _other_settings(before, now):
    for key in sorted({*before, *now}):
        then, today = before.get(key), now.get(key)
        if then != today:
            yield f"{key} was {'not given' if then is None else then} and is {'not given' if today is None else today}"


def _other_files(before, now):
    for name in sorted({*before, *now}):
        if before.get(name) != now.get(name):
            yield f"{name} is gone" if name not in now else f"{name} is new" if name not in before else f"{name} is not as it was"


def _of_all(settings):
    """The settings every model's answer is made under: not who is in the round, nor what is one model's own."""
    return {key: value for key, value in settings.items() if key not in ("MODELS", "LETTERS") and not key.startswith(("OPTIONS_", "CLAUDE_"))}


def _of_one(settings, model):
    keys = [f"OPTIONS_{model}", *(("CLAUDE_MODEL", "CLAUDE_EFFORT") if model == CLAUDE else ())]
    return {key: settings[key] for key in keys if key in settings}


def _letters(settings):
    """Each model's letters as round.conf lists them: one, or two where it has a second pass. Which answer gets which is drawn."""
    models, letters = settings["MODELS"].split(), settings["LETTERS"].split()
    each = len(letters) // len(models)
    return {model: " ".join(letters[number * each:(number + 1) * each]) for number, model in enumerate(models)}


def _is_mend(answer):
    return answer.endswith(_MEND)


def _model(answer):
    return answer[:-len(_MEND)] if _is_mend(answer) else answer


def _named(names):
    """Names a model chose, as one line: one that would not print as it is goes in quotes."""
    return ", ".join(name if name.isprintable() else repr(name) for name in names)


def _part(answer):
    """What a second pass adds to the names of Claude's job and of its handover folder."""
    return "-mend" if _is_mend(answer) else ""


class _Round:
    """One round: its settings, its folders, and the server-tools command lines for it."""

    def __init__(self, a, now, rand, home):
        self.a = a
        self.machine_path = a.settings or default_settings(home)
        self.machine = read_machine(self.machine_path, home)
        self.folder = a.round
        self.settings = read_round(os.path.join(self.folder, "round.conf"))
        self._check_claudes_limit()
        self.given = os.path.join(self.folder, "given")
        self.has_given = os.path.isdir(self.given)
        self.sums = os.path.join(a.out, f"SUMS-{'-'.join(self.settings.letters)}.txt")
        self._check_folders()
        self.began = self._as_it_begins()
        # The models this run's round.conf has lost and gained since the round's record, which then has to be written again.
        self.removed, self.added = [], []
        self._check_as_begun()
        self.id = self._round_id(now, rand)
        self.remote = f"{self.machine.server_folder}/rounds/{self.id}"
        self.project = posixpath.basename(self.machine.server_folder.rstrip("/"))

    def _of(self, model):
        """A model's answers: one, or with a review two."""
        return [model, model + _MEND] if self.settings.mend else [model]

    def _check_claudes_limit(self):
        limit = self.settings.limit
        if CLAUDE in self.settings.models and float(limit[:-1]) * _SECONDS[limit[-1]] > 24 * 3600:
            raise RoundError(f"{os.path.join(self.folder, 'round.conf')}: LIMIT is {limit}, and claude is in MODELS: its job may run 24h at most "
                             "(server-job); fix the round's settings and run again.", 2)

    def _check_folders(self):
        a = self.a
        if not os.path.isfile(os.path.join(self.folder, "task.md")):
            raise RoundError(f"no task.md in {self.folder}; write the task to send there.", 2)
        if self.settings.mend:
            self._review()
        for name in self._given_files():
            if not os.path.isfile(os.path.join(self.given, name)):
                raise RoundError(f"{self.given} holds {name}, which is not a plain file; give the "
                                 "given files only, no folders.", 2)
        if not os.path.isdir(a.out):
            raise RoundError(f"--out {a.out} is not a folder; make it, or name the folder that "
                             "goes to the marking.", 2)
        if inside(a.key, a.out):
            raise RoundError(f"--key {a.key} is inside --out {a.out}: keep the key out of what "
                             "goes to the marking.", 2)
        if inside(a.work, a.out):
            raise RoundError(f"--work {a.work} is inside --out {a.out}: the work folder names the "
                             "models; keep it out of what goes to the marking.", 2)
        if os.path.lexists(a.key):
            raise RoundError(f"{a.key} is there already; already lettered? Name a new key file.",
                             3)
        for name in self.settings.letters:
            if os.path.lexists(os.path.join(a.out, name)):
                raise RoundError(f"{os.path.join(a.out, name)} is there already; already "
                                 "lettered? Give letters not yet used in OUT.", 3)
        if os.path.lexists(self.sums):
            raise RoundError(f"{self.sums} is there already; already lettered?", 3)
        # A run cut as it first wrote its record leaves the half of it, which the next writing replaces.
        others = set(os.listdir(a.work)) - {"round.json.new"} if os.path.isdir(a.work) else ()
        if others and not os.path.isfile(os.path.join(a.work, "round.json")):
            raise RoundError(f"--work {a.work} holds other things and no round.json: give a new "
                             "folder, or the one an earlier run of this round used.", 2)

    def _review(self):
        """review.md's text as it goes to a model, as bytes, a note for its setter at its head taken off as attempt does with a task's; refused where
        there is nothing it could give."""
        path = os.path.join(self.folder, REVIEW)

        def refuse(problem):
            raise RoundError(f"{path} {problem}; write the review there as text, or take it away for one pass.", 2)

        if not os.path.isfile(path):
            refuse("is not a plain file")
        with open(path, "rb") as handle:
            data = handle.read()
        try:
            text = talk.task_for_model(data.decode("utf-8"))
        except UnicodeDecodeError:
            refuse("is not UTF-8 text")
        except talk.NoteNotClosed:
            refuse("begins with <!--, a note that is never closed")
        if not text.strip():
            refuse("is empty")
        return text.encode()

    def answers(self):
        """Every answer the round has: each model's, and with a review its second, straight after it so that the model is loaded once."""
        return [answer for model in self.settings.models for answer in self._of(model)]

    def _left_behind(self, model):
        """What of the first answer, as it was brought home, attempt does not carry into a second pass: folders, and files whose names begin with a
        dot. Not the caches that Python and the checkers make, nor the given files, which are there anyway."""
        folder = os.path.join(self.a.work, model, "attempt")
        given = set(os.listdir(self.given)) if self.has_given else set()
        missing = []
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            is_folder = os.path.isdir(os.path.join(folder, name))
            cache = name == "__pycache__" or (name.startswith(".") and name.endswith("_cache"))
            if (is_folder or name.startswith(".")) and not cache and name not in given and name != _FINDERS:
                missing.append(name + "/" if is_folder else name)
        return missing

    def _mend_task(self, missing=()):
        """What the second pass is asked, as bytes: the task, our words, what the model's folder lacks, and the review."""
        with open(os.path.join(self.folder, "task.md"), "rb") as handle:
            task = handle.read()
        lacks = (f"Folders, and files whose names begin with a dot, are not carried over, so these are not in the folder: {_named(missing)}.\n\n"
                 if missing else "")
        return task + _BETWEEN.encode() + lacks.encode("utf-8", "replace") + self._review()

    def _task_name(self, answer):
        """The file of the round's folder on the server that holds what this answer is asked."""
        if not _is_mend(answer):
            return "task.md"
        model = _model(answer)
        return f"task-mend-{model}.md" if self._left_behind(model) else "task-mend.md"

    def _given_files(self):
        """The names in given/, which are what is checked, recorded and sent."""
        return sorted(name for name in os.listdir(self.given) if name != _FINDERS) if self.has_given else []

    def _as_it_begins(self):
        """What makes an answer: round.conf less what a run may raise, the task and the given files."""
        files = {"task.md": os.path.join(self.folder, "task.md"), **{f"given/{name}": os.path.join(self.given, name) for name in self._given_files()}}
        if self.settings.mend:
            files[REVIEW] = os.path.join(self.folder, REVIEW)
        sums = {}
        for name, path in files.items():
            with open(path, "rb") as handle:
                sums[name] = hashlib.sha256(handle.read()).hexdigest()
        return {"settings": {key: value for key, value in self.settings.values.items() if key not in _MAY_CHANGE}, "files": sums}

    def _check_as_begun(self):
        """Refuses (exit 30) a round gone on with under other terms than those its first answers had."""
        record = os.path.join(self.a.work, "round.json")
        if not os.path.isfile(record):
            return
        try:
            with open(record, encoding="utf-8") as handle:
                before = json.load(handle).get("began")
            if before is None:
                print("note: round.json does not say what this round began with, so a change of settings would not be seen", flush=True)
                return
            # A record made before the Finder's file was passed over may name it.
            recorded = {name: value for name, value in before["files"].items() if name != f"given/{_FINDERS}"}
            differences = [*self._differences(before), *_other_files(recorded, self.began["files"])]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise RoundError(f"{record} cannot be read: put it back as it was, or begin again with a new --work.", 2) from None
        if differences:
            who = ("without both its answers at home may be taken out, or one added" if self.settings.mend
                   else "with no answer at home may be taken out or added")
            raise RoundError(f"this round began otherwise: {'; '.join(differences)}. All its answers must be made alike: put that back as it "
                             f"was, or begin again with a new --work. ({' and '.join(_MAY_CHANGE)} may change, and a model {who}.)", 30)

    def _differences(self, before):
        """What is not as the round began. What one model's answer is made under does not depend on who else is in the round, so a model without all its
        answers at home may be taken out with its letters, or one added; one taken out and put back must be as it was."""
        then, today = before["settings"], self.began["settings"]
        was, now = _letters(then), _letters(today)
        taken_out = dict(before.get("taken_out", {}))
        yield from _other_settings(_of_all(then), _of_all(today))
        for model, mine in was.items():
            if model not in now:
                if all(self.ended_at_home(answer) for answer in self._of(model)):
                    yield f"{model} has its answer{'s' if self.settings.mend else ''} at home and is not in MODELS"
                self.removed.append(model)
                taken_out[model] = _of_one(then, model)
                continue
            if now[model] != mine:
                yield f"the letter of {model} was {mine} and is {now[model]}"
            yield from _other_settings(_of_one(then, model), _of_one(today, model))
        for model in now:
            if model not in was:
                self.added.append(model)
                if model in taken_out:
                    yield from _other_settings(taken_out.pop(model), _of_one(today, model))
        self.began = {**self.began, "taken_out": taken_out}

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
        if self.machine.run_as and (program in ("server-copy", "server-run") or (
                program == "server-card" and arguments[0] in _QUEUE_VERBS)):
            line += ["--run-as", self.machine.run_as]
        return line + list(arguments)

    def check_tools(self):
        for program in ("server-card", "server-copy", "server-run", *(("server-job",) if CLAUDE in self.settings.models else ())):
            if not os.access(os.path.join(self.machine.server_tools, program), os.X_OK):
                raise RoundError(
                    f"server-tools' {program} is not in {self.machine.server_tools}. round reaches "
                    "the server only through server-tools "
                    "(https://github.com/douglassquirrel/server-tools), usually checked out at "
                    "~/projects/code/server-tools-code/server-tools: clone it there, or set "
                    "SERVER_TOOLS in the settings file to the folder it is in.", 20)

    def refused(self, program, code):
        if code in _REFUSED[program]:
            raise RoundError(f"server-tools refused the server or its settings ({program} exit "
                             f"{code}): see its message above, and check "
                             f"{self.machine.server_settings}.", 22)
        if code == _UNREACHABLE[program]:
            raise RoundError(f"the server cannot be reached ({program} exit {code}): it may be "
                             f"stopped, or its address in {self.machine.server_settings} out of "
                             "date; round never starts a server.", 23)

    def services(self):
        """Each model's card service: its endpoint, model and context."""
        done = subprocess.run(self.tool("server-card", "services", "--json"),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=False)
        if done.returncode and not (done.returncode == _SOME_UNUSABLE and done.stdout.strip()):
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
            if model == CLAUDE:
                chosen[model] = {}
                continue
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
                self._check_window(model, usable[model].get("context"))
                continue
            raise RoundError(f"{problem}; ask model-manager-tools for its service, or leave it out "
                             "of MODELS. Nothing was sent.", 25)
        return chosen

    def _check_window(self, model, context):
        """attempt refuses a --window not above a turn's allowance and 4000 tokens: say so here,
        before the model is loaded on the card for nothing."""
        answer = allowance(self.settings.options[model], self.settings.think)
        if context and context <= answer + 4000:
            raise RoundError(f"{model} serves a window of {context} tokens, too small for a turn's "
                             f"allowance of {answer} and 4000 more: set --max-tokens in "
                             f"OPTIONS_{model} below {context - 4000}. Nothing was sent.", 2)

    def put_line(self):
        return self.tool("server-copy", "put", f"TEMP/{self.id}",
                         f"{self.machine.server_folder}/rounds")

    def job_line(self, answer, verb, *more):
        """A verb of server-job for Claude's job. Its --who is a name of its own: server-job gives that folder on the server to the account that runs the
        job, and the project's own holds the release that marks."""
        return self.tool("server-job", verb, "--who", self.project + "-runs", "--name", f"round-{self.id[-6:]}-{CLAUDE}{_part(answer)}", *more)

    def _attempt_line(self, answer):
        """The words of the server's attempt that a card job's and Claude's have alike. A second pass is asked the task with the review, and begins with
        the first answer's files as they were set apart to be brought home: plain files only, as attempt would follow a link out of the sandbox."""
        r = self.remote
        line = ["python3", "-I", f"{self.machine.server_folder}/current/attempt",
                "--settings", f"{r}/attempt.conf", "--task", f"{r}/{self._task_name(answer)}"]
        if self.has_given:
            line += ["--given", f"{r}/given"]
        if _is_mend(answer):
            line += ["--start-from", f"{r}/home/{_model(answer)}"]
        return line + ["--dir", f"{r}/attempts/{answer}", "--log", f"{r}/logs/{answer}.jsonl"]

    def claude_line(self, answer):
        """Claude's job: a run on the server that holds no card, since its model is not there, its
        attempt handed over to claude-relay on this Mac (PLAN.md, "The Claude reference
        attempt", step 3)."""
        s, r, c = self.settings, self.remote, self.settings.claude
        chosen = {"model": c["model"], "effort": c["effort"], "budget_usd": c["budget_usd"],
                  "relay": "claude-relay"}
        line = self._attempt_line(answer)
        line += ["--model", c["model"], "--handover", f"{r}/handover{_part(answer)}",
                 "--model-settings", json.dumps(chosen), "--think", s.think,
                 "--minutes", str(s.minutes), "--turns", str(s.turns),
                 "--command-seconds", str(s.command_seconds)]
        if s.checkers:
            line.append("--checkers")
        line += ["--max-context", "1000000", *s.options[CLAUDE], "--carry-on"]
        account = ["--run-as", self.machine.run_as] if self.machine.run_as else []
        return self.job_line(answer, "start", "--limit", s.limit, *account, "--", *line)

    def relay_line(self, answer):
        """claude-relay for one of Claude's answers. Both passes share its log, so that CLAUDE_BUDGET is the most the two may cost."""
        c = self.settings.claude
        return [self.machine.claude_relay, "--handover", f"{self.remote}/handover{_part(answer)}", "--log",
                os.path.join(self.a.work, "claude-relay.jsonl"), "--budget", c["budget"],
                "--model", c["model"], "--effort", c["effort"], "--settings", self.machine_path]

    def check_relay(self):
        """claude-relay's own checks (the key, the prices, its log), made before any model runs: Claude's turn may come a day later."""
        left = [answer for answer in self.answers() if _model(answer) == CLAUDE and not self.ended_at_home(answer)]
        if not left:
            return
        done = subprocess.run([*self.relay_line(left[0]), "--dry-run"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                              text=True, check=False)
        if done.returncode:
            raise RoundError(f"claude-relay cannot answer Claude's attempt (exit {done.returncode}): {_last_line(done.stderr)}. Nothing was sent or "
                             "started: mend that, then run round again.", 29)

    def _claude_runs(self, answer):
        """Whether Claude's job of an earlier run still runs on the server."""
        done = subprocess.run(self.job_line(answer, "status", "--json"), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=False)
        if done.returncode == _NO_SUCH_JOB:
            return False
        self.refused("server-job", done.returncode)
        try:
            if done.returncode == 0:
                return json.loads(done.stdout)["state"] == "running"
        except (ValueError, KeyError, TypeError):
            pass
        raise RoundError(f"server-job could not say whether claude's job runs (exit {done.returncode}): see its message above. Nothing was "
                         "started.", 27)

    def _claude(self, answer):
        """Claude's attempt run to its end on the server, or gone on with where its job still runs."""
        relayed = f"its turns answered by claude-relay (its log {os.path.join(self.a.work, 'claude-relay.jsonl')})"
        if self._claude_runs(answer):
            print(f"{answer}: its job of an earlier run still runs on the server: going on with it, {relayed}", flush=True)
        elif f"{answer}.jsonl" in self._server_logs() and self._ended_on_server(answer):
            print(f"{answer}: its job ended while round was away", flush=True)
            return
        else:
            self._begin_from_first(answer)
            print(f"{answer}: running on the server, holding no card, {relayed}", flush=True)
            code = subprocess.run(self.claude_line(answer), stdin=subprocess.DEVNULL, check=False).returncode
            if code:
                raise RoundError(f"it is not known that claude's job was started (server-job exit {code}): see its message above. Nothing was asked of "
                                 "Claude; run round again.", 27)
        code = self._wait_for_claude(answer)
        if code:
            self._claude_failed(answer, code)

    def _wait_for_claude(self, answer):
        """claude-relay on this Mac for as long as Claude's job runs on the server; the job's exit code. Asked to end, round ends both of what it
        began here: a relay that lived on would answer beside the next one."""
        out = os.path.join(self.a.work, "claude-relay.out")
        with stoppable(), open(out, "a", encoding="utf-8") as handle, running(self.job_line(answer, "wait"), stdin=subprocess.DEVNULL) as job:
            while True:
                with running(self.relay_line(answer), stdin=subprocess.DEVNULL, stdout=handle, stderr=subprocess.STDOUT) as relay:
                    if self._job_ends_first(job, relay):
                        self._let_the_relay_end(relay, out)
                        return job.returncode
                self._relay_ended(relay.returncode, out)

    @staticmethod
    def _job_ends_first(job, relay):
        """Waits until the job has ended, or the relay has. With 0 the relay saw the attempt's end or told it to stop, so the job's should be near: it is
        given RELAY_GRACE."""
        while relay.poll() is None:
            with contextlib.suppress(subprocess.TimeoutExpired):
                job.wait(timeout=LOOK_EVERY)
                return True
        if relay.returncode == 0:
            with contextlib.suppress(subprocess.TimeoutExpired):
                job.wait(timeout=RELAY_GRACE)
        return job.poll() is not None

    @staticmethod
    def _let_the_relay_end(relay, out):
        try:
            ended = relay.wait(timeout=RELAY_GRACE)
        except subprocess.TimeoutExpired:
            print("round: claude-relay was still running two minutes after the job: stopped "
                  f"(its output is in {out})", file=sys.stderr, flush=True)
        else:
            if ended:
                print(f"round: claude-relay ended with exit {ended}: see {out}",
                      file=sys.stderr, flush=True)

    @staticmethod
    def _relay_ended(code, out):
        """What is said when the relay ended while the job runs. One that lost the server, or ended well, is begun again; else round ends."""
        with open(out, encoding="utf-8", errors="replace") as handle:
            said = _last_line(handle.read())
        if code == 0:
            print(f"round: claude-relay ended ({said}), and Claude's job still runs two minutes later; it is begun again.", file=sys.stderr, flush=True)
            return
        if code != _RELAY_LOST_THE_SERVER:
            raise RoundError(f"claude-relay ended (exit {code}) while Claude's job runs on the server: {said}. (Its output is in {out}.) The job goes on "
                             "there with nobody to answer it, and gives up after some six hours: mend that, then run round again, and it goes on "
                             "with the same job.", 29)
        print(f"round: claude-relay lost the server while Claude's job runs there ({said}); it is begun again. Until it reaches the server, nobody "
              "answers Claude's attempt.", file=sys.stderr, flush=True)

    def _claude_failed(self, answer, code):
        if code == _JOB_ENDED:
            raise RoundError(f"claude's job was ended before its attempt was: at LIMIT ({self.settings.limit}), or by server-job stop. Give LIMIT more "
                             "room than MINUTES if that is why, then run round again to carry on.", 27)
        if code == _RESTARTED:
            raise RoundError("the server restarted while claude ran: nothing is lost; run round again to carry on.", 27)
        if code == _UNREACHABLE["server-job"]:
            raise RoundError(f"the connection to the server was lost while claude ran (server-job exit {code}): its job goes on there, waiting for its "
                             "relay. When the server can be reached again, run round again: it goes on with the same job.", 23)
        self.refused("server-job", code)
        raise RoundError(f"claude's job did not end its attempt (exit {code}): see the messages above, and "
                         f"{_quoted(self.job_line(answer, 'output'))}; run round again to carry on from where it got.", 27)

    def card_line(self, answer, service, resume=False):
        s, model = self.settings, _model(answer)
        line = self._attempt_line(answer)
        line += ["--model", service["model"], "--endpoint", service["endpoint"], "--think", s.think,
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
                         "--name", job_name(self.id, model, _is_mend(answer)), "--limit", s.limit,
                         "--uses", model, "--", *line)

    def ended_at_home(self, model):
        """Whether it is home and came to its own end, or to a limit. One cut short, which an earlier release brought home, is refused."""
        home = os.path.join(self.a.work, model)
        why = why_ended(read_events(os.path.join(home, "log.jsonl")))
        if why in CUT_SHORT:
            raise RoundError(f"{model}'s attempt in {home} was cut short ({why}), so it is not lettered. Move that folder away and run round "
                             "again: it carries on if the attempt is still on the server, and else runs it anew.", 27)
        return why is not None

    def _say_who_changed(self):
        for model in self.removed:
            kept = (f"its first answer stays in {os.path.join(self.a.work, model)}, not lettered; "
                    if self.settings.mend and self.ended_at_home(model) else "")
            print(f"{model}: taken out of the round; {kept}what it left on the server goes with the round's folder", flush=True)
        for model in self.added:
            print(f"{model}: added to the round", flush=True)

    def _check_taken_out_are_idle(self):
        """The round's folder is removed at its end: never under a job of a model that is no longer asked about."""
        for model in self.removed:
            for answer in self._of(model):
                if model != CLAUDE:
                    self._not_on_card(answer)
                elif self._claude_runs(answer):
                    raise RoundError("claude's job of this round still runs on the server: stop it or keep claude in MODELS, then run round "
                                     "again.", 26)

    def dry_run(self, services):
        self._say_who_changed()
        print(f"would send {self._sent(len(self._given_files()))} to {self.remote}:")
        print("  " + _quoted(self.put_line()))
        for answer in self.answers():
            model = _model(answer)
            if self.ended_at_home(answer):
                print(f"{answer} ended already: skipped")
                continue
            if model == CLAUDE:
                print(f"would run {answer} on the server, holding no card, its turns answered by claude-relay on this Mac:")
                for line in (self.claude_line(answer), self.relay_line(answer), self.job_line(answer, "wait")):
                    print("  " + _quoted(line))
                continue
            print(f"would run {answer} on the card:")
            print("  " + _quoted(self.card_line(answer, services[model])))
        print(f"would then fetch each attempt into {self.a.work}, letter "
              f"{_said(self.settings.letters)} into {self.a.out} (sums to {self.sums}, key to "
              f"{self.a.key}), and remove {self.remote} from the server")
        return 0

    def run(self, services, shuffle):
        """Each model not yet home run on the card (or carried on, or fetched), then the
        lettering, then the round's folder on the server removed."""
        self._check_taken_out_are_idle()
        self._say_who_changed()
        self._send_once()
        for answer in self.answers():
            home, model = os.path.join(self.a.work, answer), _model(answer)
            if self.ended_at_home(answer):
                print(f"{answer} ended already: skipped", flush=True)
                continue
            if model == CLAUDE:
                self._claude(answer)
                self._fetch(answer)
                print(f"{answer}: brought home into {home}", flush=True)
                continue
            self._not_on_card(answer)
            resume = False
            if f"{answer}.jsonl" in self._server_logs():
                if self._ended_on_server(answer):
                    self._fetch(answer)
                    print(f"{answer}: its job ended while round was away: brought home",
                          flush=True)
                    continue
                resume = True
            self._begin_from_first(answer)
            print(f"{answer}: carrying on on the card from where it got (--resume)" if resume
                  else f"{answer}: running on the card", flush=True)
            code = self._card_job(answer, self.card_line(answer, services[model], resume))
            if code:
                self._job_failed(answer, code)
            self._fetch(answer)
            print(f"{answer}: brought home into {home}", flush=True)
        return self._letter(shuffle)

    def _begin_from_first(self, answer):
        """Before a second pass starts or carries on, the first answer's files are set apart again: a run cut half-way through that leaves no half.
        What the second pass will not be given is said, to us and in what the model is asked."""
        if not _is_mend(answer):
            return
        model = _model(answer)
        self._set_apart(model, say=False)
        missing = self._left_behind(model)
        if not missing:
            return
        print(f"{answer}: begins without {_named(missing)}: only the plain files at the top of the first answer are carried over", flush=True)
        with tempfile.TemporaryDirectory() as scratch:
            path = os.path.join(scratch, self._task_name(answer))
            with open(path, "wb") as handle:
                handle.write(self._mend_task(missing))
            self._copy("to", "--replace", "put", path, self.remote)

    def _card_job(self, answer, line):
        """The card job's exit code. A run ended here is not stopped on the server, so a stop says what takes the job off."""
        try:
            with stoppable(), running(line, its_children_too=False, stdin=subprocess.DEVNULL) as job:
                return job.wait()
        except Stopped as stopped:
            status, stop = (shlex.join(self.tool("server-card", verb)) for verb in ("status", "stop"))
            name = job_name(self.id, _model(answer), _is_mend(answer))
            raise RoundError(f"stopped. {answer}'s job may still stand in the card's queue or run there, and it goes on to its end: "
                             f"`{status}` shows it and `{stop} JOB` takes it off (the job is named '{name}' "
                             "there). Run round again once it has ended or is off.",
                             stopped.code) from None

    def _call(self, program, *arguments, capture=False):
        done = subprocess.run(self.tool(program, *arguments), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE if capture else None, check=False)
        return done.returncode, done.stdout

    def _copy(self, direction, *arguments, capture=False):
        code, out = self._call("server-copy", *arguments, capture=capture)
        if code:
            self.refused("server-copy", code)
            raise RoundError(f"the copy {direction} the server failed (server-copy exit {code}): "
                             "see its message above.", 24)
        return out

    def _send_once(self):
        """The task, the given files and attempt.conf put in the round's folder on the server,
        the first time only; round.json at home records it."""
        if os.path.isfile(os.path.join(self.a.work, "round.json")):
            if self.removed or self.added:
                self._write_record()
            return
        with tempfile.TemporaryDirectory() as scratch:
            local = os.path.join(scratch, self.id)
            os.makedirs(os.path.join(local, "attempts"))
            os.makedirs(os.path.join(local, "logs"))
            shutil.copyfile(os.path.join(self.folder, "task.md"), os.path.join(local, "task.md"))
            if self.settings.mend:
                with open(os.path.join(local, "task-mend.md"), "wb") as handle:
                    handle.write(self._mend_task())
            given = self._given_files()
            if self.has_given:
                os.makedirs(os.path.join(local, "given"))
                for name in given:
                    shutil.copy2(os.path.join(self.given, name), os.path.join(local, "given", name))
            m = self.machine
            with open(os.path.join(local, "attempt.conf"), "w", encoding="utf-8") as handle:
                handle.write(f"BWRAP={m.bwrap}\nCHECKERS={m.checkers_folder}\n"
                             f"PYTHON_SAID={m.python_said}\n")
            self._copy("to", "put", local, f"{m.server_folder}/rounds")
        os.makedirs(self.a.work, exist_ok=True)
        self._write_record()
        print(f"sent {self._sent(len(given))} to {self.remote}", flush=True)

    def _sent(self, given):
        """What is put in the round's folder, as it is said."""
        files = [f"{given} given file{'' if given == 1 else 's'}"] if given else []
        return _said(["task.md", *(["task-mend.md"] if self.settings.mend else []), *files, "attempt.conf"])

    def _write_record(self):
        record = os.path.join(self.a.work, "round.json")
        with open(record + ".new", "w", encoding="utf-8") as handle:
            json.dump({"id": self.id, "server_folder": self.remote, "began": self.began}, handle)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(record + ".new", record)

    def _not_on_card(self, answer):
        code, out = self._call("server-card", "status", "--json", capture=True)
        if code:
            self.refused("server-card", code)
            raise RoundError(f"server-card status --json failed (exit {code}): see its message "
                             "above.", 22)
        status = json.loads(out)
        name = job_name(self.id, _model(answer), _is_mend(answer))
        # running_beside: the others, when several jobs share the card.
        for job in [status.get("running"), *status.get("running_beside", []), *(status.get("waiting") or [])]:
            if job and job.get("name") == name:
                raise RoundError(f"job {job['id']} \"{name}\" of this round is still on the card: "
                                 f"wait for it ({_quoted(self.tool('server-card', 'wait', str(job['id'])))}), then run round "
                                 "again.", 26)

    def _server_logs(self):
        out = self._copy("from", "--json", "ls", f"{self.remote}/logs", capture=True)
        return [entry["name"] for entry in json.loads(out)]

    def _ended_on_server(self, model):
        with tempfile.TemporaryDirectory() as scratch:
            self._copy("from", "get", f"{self.remote}/logs/{model}.jsonl", scratch)
            why = why_ended(read_events(os.path.join(scratch, f"{model}.jsonl")))
            return why is not None and why not in CUT_SHORT

    def _refuse_if_cut_short(self, model, log):
        events = read_events(log)
        why = why_ended(events)
        if why is None:
            raise RoundError(f"{model}'s job ended (exit 0) but its log has no end: the "
                             "attempt did not finish; its log is still on the server, in "
                             f"{self.remote}/logs. Nothing was brought home.", 27)
        if why in CUT_SHORT:
            said, again = the_stop(events), "Run round again: it carries on from where it got."
            if _model(model) == CLAUDE:
                again = "Raise CLAUDE_BUDGET if that is why, then run round again: it carries on from where it got."
            raise RoundError(f"{model}'s attempt was cut short ({why}{': ' + said if said else ''}), so it is not lettered; it is still on the "
                             f"server. {again}", 27)

    def _fetch(self, model):
        home = os.path.join(self.a.work, model)
        if os.path.lexists(home):
            raise RoundError(f"{home} is there with no end to its log: a run was cut as it was brought home. Move that folder away and run "
                             "round again.", 27)
        # Made beside and renamed last, so that a cut leaves no half of it.
        making = home + ".new"
        shutil.rmtree(making, ignore_errors=True)
        with tempfile.TemporaryDirectory() as scratch:
            self._copy("from", "get", f"{self.remote}/logs/{model}.jsonl", scratch)
            self._refuse_if_cut_short(model, os.path.join(scratch, f"{model}.jsonl"))
            self._copy("from", "get", self._set_apart(model), scratch)
            os.makedirs(making)
            shutil.move(os.path.join(scratch, model), os.path.join(making, "attempt"))
            shutil.move(os.path.join(scratch, f"{model}.jsonl"), os.path.join(making, "log.jsonl"))
            os.rename(making, home)

    def _set_apart(self, model, say=True):
        """A copy of the attempt's folder on the server that server-copy can bring home, and its path; what was left is said, with say."""
        apart = f"{self.remote}/home/{model}"
        with open(bringhome.__file__, encoding="utf-8") as handle:
            script = handle.read()
        code, out = self._call("server-run", "--timeout", "10m", "--args", "python3", "-I", "-c", script,
                               f"{self.remote}/attempts/{model}", apart, *self.settings.files, capture=True)
        if code:
            self.refused("server-run", code)
            raise RoundError(f"the server could not set {model}'s attempt apart to be brought home (server-run exit {code}): see its message "
                             "above. The attempt is still on the server.", 24)
        try:
            left = [(str(name), str(why)) for name, why in json.loads(out)["left"]]
        except (ValueError, KeyError, TypeError):
            raise RoundError(f"the server did not say what of {model}'s attempt it set apart; the attempt is still on the server.", 24) from None
        if left and say:
            named = ", ".join(f"{name!r} ({why})" for name, why in left)
            print(f"{model}: not brought home, and removed with the round's folder: {named}", flush=True)
        return apart

    def _job_failed(self, model, code):
        if code == 122:
            raise RoundError(f"{model}'s job was stopped at the card's limit (LIMIT "
                             f"{self.settings.limit}) before its attempt ended: give LIMIT more "
                             "room than MINUTES, then run round again to carry on.", 27)
        if code == 130:
            raise RoundError(f"the card could not start {model}'s service, or it did not answer "
                             "(card exit 130): the attempt was not run; ask model-manager-tools "
                             "about the service, then run round again to carry on.", 27)
        if code == 128:
            raise RoundError(f"{model}'s job was stopped with card stop (card exit 128), before or "
                             "while it ran: nothing is lost; run round again when the card is "
                             "free, to carry on.", 27)
        if code == 255:
            raise RoundError(f"the connection to the server was lost while {model} ran (exit "
                             "255): its job goes on there; run round again once it has ended "
                             "(server-card status shows it).", 27)
        if code == _UNREACHABLE["server-card"]:
            raise RoundError(f"the connection to the server was lost, or could not be made, for {model}'s job "
                             f"(server-card exit {code}): if the job was queued, it goes on there. When the server "
                             "can be reached again, run round again to carry on: it says if the job is still on the "
                             "card. round never starts a server.", 23)
        self.refused("server-card", code)
        raise RoundError(f"{model}'s job did not end its attempt (exit {code}): see the messages "
                         "above; run round again to carry on from where it got.", 27)

    def _letter(self, shuffle):
        s = self.settings
        line = [os.path.join(self.a.work, answer, "attempt") for answer in self.answers()]
        line += ["--letters", *s.letters, "--files", *s.files, "--out", self.a.out,
                 "--sums", self.sums, "--key", self.a.key]
        code = letter.main(line, shuffle=shuffle) if shuffle else letter.main(line)
        if code:
            raise RoundError(f"letter refused the attempts (exit {code}): see its message above. "
                             f"Nothing was lettered; every attempt is kept in {self.a.work} (open "
                             "question 24).", 28)
        code, _ = self._call("server-copy", "--who", self.project, "rm", self.remote)
        if code:
            print(f"note: the round's folder could not be removed from the server (server-copy "
                  f"exit {code}): remove it with {_quoted(self.tool('server-copy', '--who', self.project, 'rm', self.remote))}", flush=True)
        return 0


def _quoted(line):
    return " ".join(shlex.quote(word) for word in line)


def _only_round(work):
    """WORK, made if it is not there, held by this run alone: two at once would run every model twice, and pay Claude twice."""
    os.makedirs(work, exist_ok=True)
    return only_one(work, RoundError(f"another run of round is at work in {work}: wait until it ends, or stop it. Nothing was started.", 32))


def main(argv=None, now=None, rand=None, shuffle=None, home=None):
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as leaving:
        if leaving.code == 0:
            raise
        return leaving.code if isinstance(leaving.code, int) else 2
    try:
        this = _Round(arguments, now, rand, home or os.path.expanduser("~"))
        with contextlib.nullcontext() if arguments.dry_run else _only_round(arguments.work):
            this.check_tools()
            services = this.services()
            this.check_relay()
            if arguments.dry_run:
                return this.dry_run(services)
            return this.run(services, shuffle)
    except RoundError as error:
        print(f"round: {error.message}", file=sys.stderr)
        return error.code
    except OSError as error:
        print(f"round: cannot write {error.filename}: {error.strerror}.", file=sys.stderr)
        return 2
    except Stopped as stopped:
        print("round: stopped, and claude-relay with it. Claude's job goes on on the server, waiting for its answers: run round again, and it goes on "
              "with the same job.", file=sys.stderr)
        return stopped.code
