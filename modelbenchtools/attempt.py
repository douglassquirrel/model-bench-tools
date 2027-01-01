"""attempt: one model works on one task by itself, turn by turn, its commands run only in the
sandbox (PLAN.md, "Step 2", attempt). Its log keeps the events and fields of the harness it
replaces exactly."""

import argparse
import difflib
import errno
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

from modelbenchtools import scratch, talk
from modelbenchtools.attemptlog import GAVE_UP, STOPPED
from modelbenchtools.blocks import read_blocks
from modelbenchtools.errors import ExamError as AttemptError
from modelbenchtools.inside import inside
from modelbenchtools.linelog import Lines
from modelbenchtools.printed import run_reading
from modelbenchtools.settings import _parse
from modelbenchtools.sums import sum_of

KEYS = ("BWRAP", "CHECKERS", "PYTHON_SAID")
_ERRORS_BEFORE_GIVING_UP = 5
_EMPTY_BEFORE_STUCK = 8
_NO_TEXT = "(This answer held no text.)"
_CUT = ("[Your answer was cut off at the length limit: what came after the last block above was not carried out. Send it again, in shorter "
        "answers.]")
_SAMPLING = ("top_p", "top_k", "min_p", "presence_penalty")
_REQUEST = re.compile(r"request-(\d+)\.json")
_NOT_THE_FORM = ("is not an answer the relay writes ({\"text\": ...}, {\"error\": ...} or "
                 "{\"stop\": ...})")


class _RelayError(Exception):
    """The relay gave no usable answer: logged and asked again, as an HTTP failure is."""


class _Stopped(Exception):
    """The relay said to stop (its budget reached): the attempt ends cleanly, to be resumed."""


class _Handover:
    """Each turn handed over in files (PLAN.md, "The Claude reference attempt", step 2a): the
    request written whole to FOLDER/request-K.json, the relay's answer read from answer-K.json."""

    def __init__(self, folder, sleep, clock, seconds):
        self.folder, self.sleep, self.clock, self.seconds = folder, sleep, clock, seconds
        # Of the last asking, the seconds in which nobody was at work on the answer: the relay was away, or on its way.
        self.unanswered = 0.0

    def ask(self, _endpoint, body):
        self.unanswered = 0.0
        os.makedirs(self.folder, exist_ok=True)
        k = 1 + max((int(found.group(1)) for found in map(_REQUEST.fullmatch,
                                                           os.listdir(self.folder)) if found),
                    default=0)
        request = os.path.join(self.folder, f"request-{k}.json")
        with open(request + ".tmp", "w", encoding="utf-8") as handle:
            json.dump(body, handle, ensure_ascii=False)
        os.replace(request + ".tmp", request)
        answer, start = os.path.join(self.folder, f"answer-{k}.json"), self.clock()
        while not os.path.exists(answer):
            self.unanswered = self.clock() - start
            if self.unanswered >= self.seconds:
                raise _RelayError(f"no answer from the relay in {self.seconds} s ({answer})")
            self.sleep(1)
        self.unanswered = waited = self.clock() - start
        try:
            with open(answer, encoding="utf-8") as handle:
                said = json.load(handle)
        except ValueError:
            said = None
        if isinstance(said, dict) and isinstance(said.get("stop"), str):
            raise _Stopped(said["stop"])
        # An earlier relay does not say how long Claude took: then none of the wait is known to be nobody's.
        took = said.get("seconds") if isinstance(said, dict) else None
        self.unanswered = max(0.0, waited - took) if isinstance(took, (int, float)) else 0.0
        if isinstance(said, dict) and isinstance(said.get("error"), str):
            raise _RelayError("the relay: " + said["error"])
        if not (isinstance(said, dict) and isinstance(said.get("text"), str) and "finish" in said):
            raise _RelayError(f"{answer} {_NOT_THE_FORM}")
        return said["text"], said.get("reasoning") or "", said.get("usage") or {}, said["finish"]


def _parser():
    parser = argparse.ArgumentParser(
        prog="attempt",
        description="One model works on one task by itself, turn by turn: each answer's write, "
        "edit and run blocks are carried out, its commands only in the sandbox, and every turn "
        "is logged.")
    parser.add_argument("--settings", metavar="FILE", required=True,
                        help="KEY=value lines: BWRAP, CHECKERS, PYTHON_SAID")
    parser.add_argument("--task", metavar="FILE", required=True, help="the task, as sent")
    parser.add_argument("--dir", metavar="FOLDER", required=True,
                        help="the attempt's folder, new or empty (unless --resume)")
    parser.add_argument("--log", metavar="FILE", required=True, help="the log, JSON lines")
    parser.add_argument("--model", metavar="NAME", required=True)
    parser.add_argument("--endpoint", metavar="URL",
                        help="the model's chat completions address, the only one reached")
    parser.add_argument("--handover", metavar="FOLDER",
                        help="in place of --endpoint: each turn handed over in files there, for "
                        "a relay to answer (claude-relay)")
    parser.add_argument("--handover-seconds", type=int, default=3600, metavar="N",
                        help="the longest wait for the relay's answer to one turn (3600)")
    parser.add_argument("--model-settings", metavar="JSON",
                        help="a JSON object recorded in the start event: the settings a relay "
                        "sends for the model")
    parser.add_argument("--think", choices=("on", "off"), required=True)
    parser.add_argument("--minutes", type=float, default=120, help="0: no limit (120)")
    parser.add_argument("--turns", type=int, default=200, help="answers; 0: no limit (200)")
    parser.add_argument("--command-seconds", type=int, default=120)
    parser.add_argument("--max-context", type=int, default=90000)
    parser.add_argument("--temperature", type=float, default=0.6, help="(0.6)")
    parser.add_argument("--top-p", type=float, help="sent only when given; also --top-k, --min-p, "
                        "--presence-penalty")
    parser.add_argument("--top-k", type=int)
    parser.add_argument("--min-p", type=float)
    parser.add_argument("--presence-penalty", type=float)
    parser.add_argument("--reasoning-effort", metavar="LEVEL",
                        help="added to the chat template's options as reasoning_effort")
    parser.add_argument("--window", type=int, metavar="N",
                        help="the served window: the talk is trimmed by the server's own count")
    parser.add_argument("--keep-reasoning", action="store_true",
                        help="send each earlier answer's reasoning back, and log it whole")
    parser.add_argument("--max-tokens", type=int, metavar="N",
                        help="a turn's allowance (30000 with thinking, 16000 without)")
    parser.add_argument("--given", metavar="FOLDER",
                        help="files put in the folder at the start, read-only to the model")
    parser.add_argument("--start-from", metavar="FOLDER",
                        help="an earlier attempt's files: the folder starts with them")
    parser.add_argument("--dry-run", action="store_true",
                        help="make every check and say what would run; ask and run nothing")
    parser.add_argument("--resume", action="store_true",
                        help="carry on from the log, in the folder as it was left")
    parser.add_argument("--carry-on", action="store_true",
                        help="--resume when the log is there, else start: for a job its queue may "
                        "start again from the beginning")
    parser.add_argument("--checkers", action="store_true",
                        help="put the settings' CHECKERS folder first on the sandbox's PATH")
    return parser


def _read_settings(path):
    try:
        with open(path, encoding="utf-8") as handle:
            values = _parse(path, handle.read())
    except FileNotFoundError:
        raise AttemptError(f"no settings file at {path}; give one with BWRAP, CHECKERS and "
                           "PYTHON_SAID (see the README).", 2) from None
    except UnicodeDecodeError:
        raise AttemptError(f"{path}: the file is not UTF-8 text; fix the settings file and run again.", 2) from None
    unknown = [key for key in values if key not in KEYS]
    if unknown:
        raise AttemptError(f"{path}: unknown setting {', '.join(unknown)}; fix the settings file "
                           "and run again.", 2)
    missing = [key for key in KEYS if key not in values]
    if missing:
        raise AttemptError(f"{path}: missing setting {', '.join(missing)}; fix the settings file "
                           "and run again.", 2)
    return values


def _check(a, settings):
    """Every refusal, before anything is written or asked."""
    for option, value, least in (("--minutes", a.minutes, 0), ("--turns", a.turns, 0),
                                 ("--command-seconds", a.command_seconds, 1),
                                 ("--max-context", a.max_context, 1)):
        if value < least:
            raise AttemptError(f"{option} {value}: give a number of at least {least}.", 2)
    if a.window is not None:
        answer = a.max_tokens or (30000 if a.think == "on" else 16000)
        if a.window <= answer + 4000:
            raise AttemptError(f"--window {a.window}: give the served window, more than "
                               f"--max-tokens ({answer}) and 4000 tokens.", 2)
    if a.endpoint and a.handover:
        raise AttemptError("give --endpoint or --handover, not both.", 2)
    if not (a.endpoint or a.handover):
        raise AttemptError("give the model's address with --endpoint URL, or a folder to hand each "
                           "turn over in with --handover FOLDER.", 2)
    if a.endpoint and not a.endpoint.startswith(("http://", "https://")):
        raise AttemptError(f"--endpoint {a.endpoint}: give the model's http:// or https:// "
                           "address.", 2)
    if a.handover:
        if a.window is not None:
            raise AttemptError("--window counts the talk at the endpoint's /tokenize, so it is not "
                               "given with --handover; give --max-context instead.", 2)
        if inside(a.handover, a.dir):
            raise AttemptError(f"--handover {a.handover} is inside --dir {a.dir}, which the model's "
                               "commands can read; give a folder outside it.", 2)
    if a.model_settings is not None:
        given = a.model_settings
        try:
            a.model_settings = json.loads(given)
        except ValueError:
            a.model_settings = None
        if not isinstance(a.model_settings, dict):
            raise AttemptError(f"--model-settings {given}: give a JSON object, such as "
                               "'{\"effort\": \"high\"}'.", 2)
    if not os.path.isfile(a.task):
        raise AttemptError(f"no task file at {a.task}; give the task to send.", 2)
    try:
        with open(a.task, encoding="utf-8") as handle:
            talk.task_for_model(handle.read())
    except UnicodeDecodeError:
        raise AttemptError(f"{a.task} is not UTF-8 text; give the task as UTF-8.", 2) from None
    except talk.NoteNotClosed:
        raise AttemptError(f"{a.task} begins with <!--, a note that is never closed: close it with -->, or take it out.", 2) from None
    for option, folder in (("--given", a.given), ("--start-from", a.start_from)):
        if folder is None:
            continue
        if not os.path.isdir(folder):
            raise AttemptError(f"{option} {folder}: not a folder; give the folder of files.", 2)
    for name in sorted(os.listdir(a.given)) if a.given else []:
        if not os.path.isfile(os.path.join(a.given, name)):
            raise AttemptError(f"--given {a.given}: holds {name}, which is not a plain file; "
                               "give a folder of files only.", 2)
    bwrap = settings["BWRAP"]
    if not (os.path.isfile(bwrap) and os.access(bwrap, os.X_OK)):
        raise AttemptError(f"BWRAP {bwrap} is not a program that can be run; on the server it is "
                           "/usr/bin/bwrap (bubblewrap).", 5)
    if a.resume:
        if not os.path.isfile(a.log):
            raise AttemptError(f"no log at {a.log} to resume from; run without --resume to "
                               "start.", 3)
        return
    if os.path.exists(a.log):
        raise AttemptError(f"{a.log} is there already; give a new log, or --resume to carry on "
                           "from it.", 3)
    if a.handover and os.path.isdir(a.handover) and any(
            _REQUEST.fullmatch(name) for name in os.listdir(a.handover)):
        raise AttemptError(f"{a.handover} holds the requests of an earlier attempt; give a new "
                           "folder, or --resume to carry on.", 3)
    if os.path.isdir(a.dir) and os.listdir(a.dir):
        raise AttemptError(f"{a.dir} is not empty; give a new folder, or --resume to carry on.",
                           3)


class _Run:
    """One attempt: the folder, the talk with the model, and the log."""

    def __init__(self, arguments, settings, ask, clock, count=None, handover=None):
        self.a, self.settings, self.ask, self.clock = arguments, settings, ask, clock
        self.handover = handover
        self.count = count
        self.folder = os.path.abspath(arguments.dir)
        self.think = arguments.think == "on"
        self.log_file = None
        self.given = sorted(os.listdir(arguments.given)) if arguments.given else []
        self.at_start = {}
        self.start = clock()

    def leave_out_unanswered(self):
        """The time of the last asking in which nobody answered, taken off the clock, for the log; nothing with an endpoint."""
        if self.handover is None:
            return {}
        self.start += self.handover.unanswered
        return {"unanswered": round(self.handover.unanswered, 1)}

    def prepare(self):
        """The folder as the model first sees it: an earlier attempt's files, if any, then the
        given files, which replace any of the same name. On --resume the folder is left as it
        is, and only what the end's checks compare with is read."""
        os.makedirs(self.folder, exist_ok=True)
        os.chmod(self.folder, 0o777)
        if self.a.start_from:
            for name in sorted(os.listdir(self.a.start_from)):
                source = os.path.join(self.a.start_from, name)
                if not os.path.isfile(source) or name in self.given or name.startswith("."):
                    continue
                with open(source, "rb") as handle:
                    self.at_start[name] = handle.read()
                if self.a.resume:
                    continue
                with open(os.path.join(self.folder, name), "wb") as handle:
                    handle.write(self.at_start[name])
                os.chmod(os.path.join(self.folder, name), 0o777)
        self.given_sums = {name: sum_of(os.path.join(self.a.given, name)) for name in self.given}
        for name in [] if self.a.resume else self.given:
            source, copy = os.path.join(self.a.given, name), os.path.join(self.folder, name)
            shutil.copyfile(source, copy)
            os.chmod(copy, 0o755 if os.access(source, os.X_OK) else 0o644)

    def check_at_end(self):
        # A model can close its own folder (chmod), and then every file in it would look gone or changed.
        os.chmod(self.folder, 0o777)
        if self.given:
            changed = [name for name in self.given
                       if not os.path.exists(os.path.join(self.folder, name))
                       or sum_of(os.path.join(self.folder, name)) != self.given_sums[name]]
            self.log(event="given-check", unchanged=not changed, changed=changed)
        if self.a.start_from:
            self.log(event="changed-from-start", files=self._changes(),
                     new_files=sorted(name for name in os.listdir(self.folder)
                                      if os.path.isfile(os.path.join(self.folder, name))
                                      and name not in self.at_start and name not in self.given
                                      and not name.startswith(".")))

    def _changes(self):
        def lines(data):
            return data.decode("utf-8", "replace").splitlines()

        changes = {}
        for name, was in self.at_start.items():
            path = os.path.join(self.folder, name)
            if not os.path.lexists(path):
                changes[name] = "gone"
                continue
            if os.path.islink(path) or not os.path.isfile(path):
                changes[name] = "not an ordinary file"
                continue
            now = scratch.read_left(path)
            if now is None:
                changes[name] = "too big to compare, or closed to reading"
                continue
            if now == was:
                changes[name] = "unchanged"
                continue
            diff = [line for line in difflib.unified_diff(lines(was), lines(now), lineterm="", n=0)
                    if not line.startswith(("+++", "---", "@@"))]
            changes[name] = {"lines_added": sum(line.startswith("+") for line in diff),
                             "lines_removed": sum(line.startswith("-") for line in diff),
                             "lines_before": len(lines(was)), "lines_after": len(lines(now))}
        return changes

    def log(self, **fields):
        line = dict(t=round(self.clock() - self.start, 1), **fields)
        self.log_file.write(json.dumps(line, ensure_ascii=False) + "\n")
        self.log_file.flush()

    def safe(self, path):
        """The real path of a file the model may write or edit. We do that ourselves, outside the sandbox, so a link the model has made, to a file
        or to a folder on the way, must not lead out of its folder or to a given file."""
        own = os.path.realpath(self.folder)
        full = os.path.normpath(os.path.join(self.folder, path))
        if not full.startswith(self.folder + "/") or os.path.islink(full):
            raise ValueError("outside the folder: " + path)
        real = os.path.join(os.path.realpath(os.path.dirname(full)), os.path.basename(full))
        if not real.startswith(own + "/"):
            raise ValueError("outside the folder: " + path)
        if os.path.relpath(real, own) in self.given:
            raise ValueError(path + " was given and cannot be changed")
        # A named pipe would hold us, and the card, until the job's limit.
        if os.path.lexists(real) and not os.path.isfile(real):
            raise ValueError(path + " is there and is not an ordinary file: remove it, or use another name")
        return real

    def sandbox_line(self, command, folder, given):
        path = (self.settings["CHECKERS"] + ":" if self.a.checkers else "") + "/usr/bin:/bin"
        line = [self.settings["BWRAP"], "--unshare-all", "--die-with-parent", "--new-session",
                "--uid", "65534", "--gid", "65534", "--ro-bind", "/usr", "/usr",
                "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
                "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/sbin", "/sbin",
                "--ro-bind", "/etc/alternatives", "/etc/alternatives",
                "--ro-bind", "/etc/passwd", "/etc/passwd", "--proc", "/proc", "--dev", "/dev",
                "--tmpfs", "/tmp", "--bind", folder, "/work",
                *[word for name in given for word in (
                    "--ro-bind", os.path.join(folder, name), "/work/" + name)],
                "--chdir", "/work",
                "--clearenv", "--setenv", "PATH", path, "--setenv", "HOME", "/tmp",
                "--setenv", "LANG", "C.UTF-8", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
                "bash", "-c", "ulimit -v 4000000; ulimit -u 400 2>/dev/null; " + command]
        return line

    def check_sandbox(self):
        """Once, before the first turn: a sandbox that cannot be made would look to the model like its own command's failure."""
        with tempfile.TemporaryDirectory() as empty:
            try:
                done = subprocess.run(self.sandbox_line("true", empty, ()), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, timeout=60, check=False)
                code, said = done.returncode, done.stdout.decode("utf-8", "replace").strip()[-300:]
            except subprocess.TimeoutExpired:
                code, said = 124, "nothing came in 60 seconds"
        if code:
            raise AttemptError(f"the sandbox cannot be made: {self.settings['BWRAP']} ran nothing (exit {code}: {said}). Nothing was "
                               "asked of the model: mend bubblewrap on this server, then run again.", 5)

    def sandbox(self, command):
        line = self.sandbox_line(command, self.folder, self.given)
        seconds, output = self.a.command_seconds, talk.Output()
        code = run_reading(line, seconds, output.take, stdin=subprocess.DEVNULL)
        if code is None:
            code = 124
            output.take(b"\n[stopped after %d s]" % seconds)
        return f"exit {code}\n{output.told()}"

    def act(self, acts):
        out = []
        for act in acts:
            try:
                if act[0] == "write":
                    _, name, text = act
                    path = self.safe(name)
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, "w", encoding="utf-8") as handle:
                        handle.write(text + "\n")
                    os.chmod(path, 0o777)
                    out.append(f"[wrote {name}: {len(text)} characters]")
                elif act[0] == "edit":
                    _, name, old, new = act
                    path = self.safe(name)
                    data = scratch.read_left(path)
                    if data is None and os.path.exists(path):
                        out.append(f"[edit of {name} not done: it cannot be read: over {scratch.MOST_READ} bytes, or closed to reading]")
                        continue
                    if data is None:
                        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), path)
                    # Read as open() reads text: every kind of line end as one.
                    text = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8").read()
                    if text.count(old) != 1:
                        out.append(f"[edit of {name} not done: the old text is there "
                                   f"{text.count(old)} times]")
                    else:
                        with open(path, "w", encoding="utf-8") as handle:
                            handle.write(text.replace(old, new))
                        out.append(f"[edited {name}]")
                elif not act[1].strip():
                    out.append("[nothing was run: no command was found in your run block. "
                               "Write it as <run>the command</run>.]")
                else:
                    out.append(f"[ran: {act[1].strip()[:300]}]\n{self.sandbox(act[1])}")
            except (OSError, ValueError, UnicodeDecodeError) as error:
                out.append(f"[error: {error}]")
        return out

    def tokenize_url(self):
        parts = urllib.parse.urlsplit(self.a.endpoint)
        return f"{parts.scheme}://{parts.netloc}/tokenize"

    def shorten(self, messages):
        """The talk made to fit: by the server's own count with --window, else by the estimate."""
        if not self.a.window:
            return talk.shorten_talk(messages, self.a.max_context)
        options = self.template_options()

        def count(talk_now):
            return self.count(self.tokenize_url(), {
                "model": self.a.model, "messages": talk_now, "add_generation_prompt": True,
                "chat_template_kwargs": options})

        try:
            trimmed = talk.shorten_by_count(messages, self.a.window - self.max_tokens() - 4000,
                                            count)
        except Exception as error:  # noqa: BLE001 - any failure to count falls back alike
            self.log(event="trim-error", error=str(error)[:300])
            return talk.shorten_talk(messages, self.a.max_context)
        if trimmed:
            self.log(event="trim", **trimmed)
        return messages

    def assistant(self, text, reasoning):
        """An answer as it goes back into the talk: with its reasoning, with --keep-reasoning. One with no text goes back as words that say
        so, since Claude's API is believed to refuse a talk that holds an empty message, and each later turn with it."""
        message = {"role": "assistant", "content": text if text.strip() else _NO_TEXT}
        if self.a.keep_reasoning and reasoning:
            message["reasoning"] = reasoning
        return message

    def max_tokens(self):
        return self.a.max_tokens or (30000 if self.think else 16000)

    def template_options(self):
        options = {"enable_thinking": self.think}
        if self.a.keep_reasoning:
            options["preserve_thinking"] = True
        if self.a.reasoning_effort:
            options["reasoning_effort"] = self.a.reasoning_effort
        return options

    def settings_logged(self):
        return {"temperature": self.a.temperature, **{field: getattr(self.a, field)
                                                      for field in _SAMPLING},
                "max_tokens": self.max_tokens(), "chat_template_kwargs": self.template_options(),
                "keep_reasoning": self.a.keep_reasoning, "window": self.a.window,
                **({"model_settings": self.a.model_settings}
                   if self.a.model_settings is not None else {})}

    def body(self, messages):
        body = {"model": self.a.model, "messages": messages, "max_tokens": self.max_tokens(),
                "temperature": self.a.temperature, "seed": 11,
                "chat_template_kwargs": self.template_options()}
        body.update({field: getattr(self.a, field) for field in _SAMPLING
                     if getattr(self.a, field) is not None})
        return body

    def resume(self, messages):
        """The talk rebuilt from the log, the time already used counted (not the pause); an
        answer cut off by the pause is asked for again. Returns the last turn logged."""
        turn, used = 0, 0.0
        events = []
        log = Lines(self.a.log, events.append, lambda number: AttemptError(
            f"{self.a.log}, line {number}, cannot be read, so this attempt cannot be carried on: put the log back as it was, or "
            "begin again with a new --dir and --log.", 4))
        for event in events:
            if event["event"] == "answer":
                messages.append(self.assistant(event["text"], event.get("reasoning", "")))
                turn, used = event["turn"], max(used, event["t"])
            elif event["event"] == "results":
                # The same words as before the pause: a relay may have kept the answer to them, already paid for.
                messages.append({"role": "user", "content": event["text"] + (f"\n\n{event['left']}" if "left" in event else "")})
                used = max(used, event["t"])
        log.mend()
        if messages[-1]["role"] == "assistant":
            messages.append({"role": "user", "content": "(The run was paused here and goes on "
                             "now; your last blocks were not carried out: send them again.)"})
        self.start = self.clock() - used
        return turn

    def run(self, sleep):
        a = self.a
        with open(a.task, encoding="utf-8") as handle:
            task = talk.task_for_model(handle.read())
        rules = talk.rules_text(self.settings["PYTHON_SAID"], a.command_seconds,
                                bool(a.start_from), bool(a.given), a.turns, a.minutes)
        messages = [{"role": "system", "content": rules}, {"role": "user", "content": task}]
        self.check_sandbox()
        self.prepare()
        turn = 0
        if a.resume:
            turn = self.resume(messages)
            if a.handover and os.path.exists(os.path.join(a.handover, "ended")):
                os.remove(os.path.join(a.handover, "ended"))
        with open(a.log, "a", encoding="utf-8") as self.log_file:
            return self._carry_on(messages, turn, sleep)

    def _carry_on(self, messages, turn, sleep):
        """The turns, from the first or the one after the last logged, to the end."""
        a = self.a
        empty = 0
        if a.resume:
            self.log(event="resume", turn=turn, tells_of_a_cut=True,
                     used_minutes=round((self.clock() - self.start) / 60, 1))
        else:
            self.log(event="start", model=a.model, think=self.think,
                     command_seconds=a.command_seconds, tells_of_a_cut=True, settings=self.settings_logged())
        why, stopped, failures = "", None, 0
        while ((not a.turns or turn < a.turns)
               and (not a.minutes or self.clock() - self.start < a.minutes * 60)):
            turn += 1
            messages = self.shorten(messages)
            try:
                text, reasoning, usage, finish = self.ask(a.endpoint, self.body(messages))
            except _Stopped as stop:
                turn -= 1
                stopped = str(stop)
                self.log(event=STOPPED, turn=turn, why=stopped, **self.leave_out_unanswered())
                why = STOPPED
                break
            except Exception as error:  # noqa: BLE001 - any failure to answer is logged alike
                self.log(event="error", turn=turn, error=str(error)[:300], **self.leave_out_unanswered())
                sleep(5)
                failures += 1
                if failures > _ERRORS_BEFORE_GIVING_UP:
                    why = GAVE_UP
                    break
                continue
            failures = 0
            # Claude's reasoning never comes back, so through the relay its absence is no sign that a cut fell in it.
            clean, _cut = talk.clean_answer(text, reasoning, self.think and not a.handover, finish)
            self.log(event="answer", turn=turn, usage=usage, finish=finish,
                     reasoning_chars=len(reasoning) or max(0, len(text) - len(clean)),
                     text=clean,
                     reasoning=reasoning if a.keep_reasoning else reasoning[-20000:], **self.leave_out_unanswered())
            messages.append(self.assistant(clean, reasoning))
            out = self.act(read_blocks(clean))
            if talk.said_done(clean) and not out:
                self.log(event="done", turn=turn)
                why = "done"
                break
            results = "\n\n".join([*out, _CUT] if out and finish == "length" else out)
            if out:
                empty = 0
            else:
                results = ("Nothing was carried out: no complete block was found in your answer. "
                           "Use exactly the blocks described at the start, for example "
                           "<run>ls -la</run>" + (" (it was cut off at the length limit: use "
                                                  "shorter answers)" if finish == "length" else "")
                           + ".")
                empty += 1
            if empty > _EMPTY_BEFORE_STUCK:
                self.log(event="stuck", turn=turn)
                why = "stuck"
                break
            if a.turns and a.minutes:
                minutes_left = max(0, int(a.minutes - (self.clock() - self.start) / 60))
                left = f"(answers left: {a.turns - turn}; minutes left: {minutes_left})"
            else:
                left = f"(answers so far: {turn}; no limit)"
            self.log(event="results", turn=turn, text=results, left=left)  # every word sent: a resume asks the same
            messages.append({"role": "user", "content": results + "\n\n" + left})
        self.check_at_end()
        minutes = round((self.clock() - self.start) / 60, 1)
        # A limit reached while the model was gone: the failed askings used up what was left.
        why = why or (GAVE_UP if failures else "turns" if a.turns and turn >= a.turns else "minutes")
        self.log(event="end", why=why, turn=turn, minutes=minutes)
        print(f"ended after {turn} answers, {minutes} min")
        if a.handover:
            os.makedirs(a.handover, exist_ok=True)
            with open(os.path.join(a.handover, "ended"), "w", encoding="utf-8"):
                pass
        if stopped:
            print(f"stopped: {stopped}; run again with --resume to carry on")
        times = ("six times in a row" if failures > _ERRORS_BEFORE_GIVING_UP else
                 f"the last {failures} time{'s' if failures != 1 else ''} it was asked, and a limit was reached,")
        if why == GAVE_UP and a.handover:
            raise AttemptError(f"the relay did not answer {times} in {a.handover}; the "
                               f"attempt ended (see the errors in {a.log}). Check that claude-relay "
                               "is running, then run again with --resume.", 6)
        if why == GAVE_UP:
            raise AttemptError(f"the model did not answer {times} at {a.endpoint}; "
                               f"the attempt ended (see the errors in {a.log}). Check that the "
                               "model is being served, then run again with --resume.", 6)
        return 0


# The model is on this machine or on a server of ours: a proxy the account has set would be handed the whole talk, even
# for 127.0.0.1.
_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _ask_over_http(endpoint, body):
    """The model's answer, reasoning, usage and finish, from its chat completions address."""
    request = urllib.request.Request(endpoint, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    with _NO_PROXY.open(request, timeout=3000) as answer:
        reply = json.load(answer)
    message = reply["choices"][0]["message"]
    return (message.get("content") or "", message.get("reasoning_content")
            or message.get("reasoning") or "", reply["usage"], reply["choices"][0]["finish_reason"])


def _count_over_http(url, body):
    """The prompt's size in tokens, counted by the model server itself (vLLM's /tokenize)."""
    request = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    with _NO_PROXY.open(request, timeout=600) as answer:
        return json.load(answer)["count"]


def _say_dry_run(a):
    limits = (f"{a.turns} answers" if a.turns else "no answer limit") + ", " + (
        f"{a.minutes:g} minutes" if a.minutes else "no time limit")
    print(f"would run {a.model} (reasoning {a.think}) on {a.task} in {a.dir}, logging to "
          f"{a.log}; limits: {limits}, {a.command_seconds} s a command; "
          + (f"turns handed over in {a.handover}" if a.handover else f"endpoint {a.endpoint}"))
    return 0


def main(argv=None, ask=_ask_over_http, clock=time.monotonic, sleep=time.sleep,
         count=_count_over_http):
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as leaving:
        return leaving.code if isinstance(leaving.code, int) else 2
    try:
        if arguments.carry_on:
            arguments.resume = os.path.isfile(arguments.log)
        settings = _read_settings(arguments.settings)
        _check(arguments, settings)
        if arguments.dry_run:
            return _say_dry_run(arguments)
        handover = None
        if arguments.handover:
            handover = _Handover(arguments.handover, sleep, clock, arguments.handover_seconds)
            ask = handover.ask
        return _Run(arguments, settings, ask, clock, count, handover).run(sleep)
    except AttemptError as error:
        print(f"attempt: {error.message}", file=sys.stderr)
        return error.code
