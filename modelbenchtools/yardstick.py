"""yardstick: the Claude yardstick for a set of questions (PLAN.md, "yardstick"). Each question of a jobs
file in in-house-tools' lmt-batch form goes to a fresh headless Claude with no tools, with only its
words and pictures; the answers are written in lmt-batch's answer form, so that mark reads both."""

import argparse
import json
import os
import shlex
import shutil
import sys
import tempfile
import time

from modelbenchtools import linelog, pictures
from modelbenchtools.headless import (
    CALL_SECONDS,
    NotHeld,
    TookTooLong,
    limits,
    plugin_names,
    run_headless,
)
from modelbenchtools.onlyone import only_one
from modelbenchtools.stopping import Stopped

ANSWERED = ("stop", "length")


class YardstickError(Exception):
    """A plain message, and the exit code to leave with."""

    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def _parser():
    parser = argparse.ArgumentParser(
        prog="yardstick", description="Put each question of a jobs file (lmt-batch's form), with "
        "its pictures, to a fresh Claude with no tools and its own system prompt replaced; "
        "write the answers in lmt-batch's answer form, for mark.")
    parser.add_argument("jobs", metavar="JOBS.jsonl", nargs="+",
                        help="jobs files: one question a line, in lmt-batch's form")
    parser.add_argument("--out", metavar="FOLDER", required=True,
                        help="where the answers go: FOLDER/NAME.jsonl for each NAME.jsonl")
    parser.add_argument("--model", metavar="NAME", default="claude-opus-5-5")
    parser.add_argument("--budget", metavar="USD", default="1",
                        help="the most one question may cost (1)")
    parser.add_argument("--claude", metavar="PROGRAM", default="claude",
                        help="Claude Code's program (claude, found on PATH)")
    parser.add_argument("--dry-run", action="store_true",
                        help="check everything and say what it would do; send and write nothing")
    return parser


def _jsonl(path, what):
    """(line number, value) for each line that is not blank."""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        raise YardstickError(f"cannot read {path}: it is not there.", 2) from None
    except (OSError, UnicodeDecodeError) as error:
        raise YardstickError(f"cannot read {path} ({error}); give {what}.", 2) from None
    found = []
    for number, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise YardstickError(f"{path}, line {number}, is not a JSON object.", 4)
        found.append((number, value))
    return found


def _picture(path):
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except FileNotFoundError:
        raise YardstickError(f"cannot read the picture {path}: it is not there.", 2) from None
    except OSError as error:
        raise YardstickError(f"cannot read the picture {path} ({error}).", 2) from None
    kind = pictures.media(data)
    if not kind:
        raise YardstickError(f"{path} is not a PNG, JPEG, GIF or WebP picture; give pictures "
                             "only.", 2)
    if len(data) > pictures.LARGEST:
        raise YardstickError(f"{path} is {len(data)} bytes, over the 5 MB a picture may be; "
                             "make it smaller.", 2)
    return pictures.block(data, kind)


def _content(content, folder):
    """The job's user content as Claude's content blocks, in their order; pictures read now."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if not isinstance(content, list) or not content:
        raise YardstickError("its user message must be text or a list of parts", 4)
    blocks = []
    for part in content:
        kind = part.get("type") if isinstance(part, dict) else None
        if kind == "text":
            if not isinstance(part.get("text"), str):
                raise YardstickError("a text part with no text", 4)
            blocks.append({"type": "text", "text": part["text"]})
        elif kind == "image":
            if not isinstance(part.get("path"), str) or not part["path"]:
                raise YardstickError("an image part with no path", 4)
            blocks.append(_picture(os.path.join(folder, part["path"])))
        else:
            raise YardstickError(f"a part of type {kind}: only text and image parts go to Claude",
                                 4)
    return blocks


def _question(job, folder):
    """(system prompt, content blocks, number of pictures, max_tokens) for one job."""
    messages = job.get("messages")
    roles = [m.get("role") if isinstance(m, dict) else None for m in messages] \
        if isinstance(messages, list) else None
    if roles not in (["user"], ["system", "user"]):
        raise YardstickError("needs one user message, after at most one system message", 4)
    system = ""
    if roles[0] == "system":
        system = messages[0].get("content")
        if not isinstance(system, str):
            raise YardstickError("its system message must be text", 4)
    tokens = job.get("max_tokens")
    if tokens is not None and (isinstance(tokens, bool) or not isinstance(tokens, int)):
        raise YardstickError("max_tokens must be a whole number", 4)
    blocks = _content(messages[-1].get("content"), folder)
    return system, blocks, sum(block["type"] == "image" for block in blocks), tokens


def _jobs(path):
    """Every question of one jobs file, checked, pictures read: [(id, system, blocks, n, tokens)]."""
    folder = os.path.dirname(os.path.abspath(path))
    questions, seen = [], set()
    for number, job in _jsonl(path, "a jobs file, one JSON object a line"):
        name = job.get("id")
        if isinstance(name, bool) or not isinstance(name, (str, int)) or name == "":
            raise YardstickError(f"{path}, line {number}, has no id.", 4)
        where = f"{path}, line {number} ({name})"
        if str(name) in seen:
            raise YardstickError(f"{where} gives the id {name} twice.", 4)
        seen.add(str(name))
        try:
            questions.append((name, *_question(job, folder)))
        except YardstickError as error:
            sep = ": " if error.code == 2 else " "
            raise YardstickError(f"{where}{sep}{error.message}" + ("" if error.code == 2 else "."),
                                 error.code) from None
    return questions


def _answers(path, read):
    return linelog.Lines(path, read, lambda number: YardstickError(f"{path}, line {number}, is not a JSON object.", 4))


def _done(path, model):
    """The ids whose last line in an answers file already there is answered (stop or length). Every line must be of this model: the questions that one
    left open would be answered by another, and the file lettered as one maker's."""
    if not os.path.lexists(path):
        return set()
    last, count = {}, 0

    def read(line):
        nonlocal count
        count += 1
        if not isinstance(line, dict):
            raise TypeError(line)
        if "id" not in line:
            raise YardstickError(f"{path}, line {count}, is not an answer with an id; it was not "
                                 "written by yardstick or lmt-batch: give another --out.", 4)
        if line.get("model") != model:
            raise YardstickError(f"{path}, line {count}, is an answer of {line.get('model') or 'a model it does not name'}, and this run asks "
                                 f"{model}: one file holds one model's answers, so give another --out.", 4)
        last[str(line["id"])] = line.get("finish")

    # What follows the last line's end was cut as it was written: asked again, and written over.
    _answers(path, read)
    return {name for name, finish in last.items() if finish in ANSWERED}


def _line(program, model, system, budget):
    # Rule L1 (Settled 27): no tools, Claude Code's system prompt replaced by the job's (or by
    # nothing), no session kept; what goes in is only the job's own words and pictures.
    return [program, "-p", "--model", model, *limits(), "--system-prompt", system,
            "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--no-session-persistence", "--max-budget-usd", budget]


def _answer(done):
    """(finish, text, usage, cost, error) of a Claude that ended. A result counts, whatever the exit: it was paid for."""
    result = done.result
    if not result:
        if done.returncode:
            said = (done.stderr.strip().splitlines() or ["no message"])[-1][:300]
            return "error", None, None, None, f"claude ended with exit {done.returncode}: {said}"
        return "error", None, None, None, "claude's reply has no result line"
    usage, cost = result.get("usage"), result.get("total_cost_usd")
    text = result.get("result")
    if result.get("is_error") or result.get("subtype") != "success" or not isinstance(text, str):
        return ("error", None, usage, cost,
                f"claude's result is an error: {result.get('subtype') or 'no subtype'}")
    finish = "length" if result.get("stop_reason") == "max_tokens" else "stop"
    return finish, text, usage, cost, None


def _ask(line, blocks, call_seconds):
    """Claude's answer to one question: (finish, text, usage, cost, error, the plugins it named, whether it reached its cap)."""
    given = json.dumps({"type": "user", "message": {"role": "user", "content": blocks}}) + "\n"
    folder = tempfile.mkdtemp(prefix="yardstick-")
    try:
        done = run_headless(line, given, folder, call_seconds)
    except TookTooLong as late:
        return "error", None, None, None, str(late), None, False
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return (*_answer(done), plugin_names(done.start), done.result.get("subtype") == "error_max_budget_usd")


def _budget(text):
    try:
        if float(text) > 0:
            return text
    except ValueError:
        pass
    raise YardstickError(f"--budget {text}: give the most a question may cost, in US dollars, "
                         "such as 0.5.", 2)


def _plan(a):
    """Everything checked, nothing sent: [(jobs file, answers file, questions left, of how many)]."""
    budget = _budget(a.budget)
    if os.path.lexists(a.out) and not os.path.isdir(a.out):
        raise YardstickError(f"--out {a.out} is not a folder; give a folder for the answers.", 2)
    names = {}
    for path in a.jobs:
        name = os.path.basename(path)
        if name in names:
            raise YardstickError(f"{names[name]} and {path} both write {name} in --out; give "
                                 "jobs files of different names.", 2)
        names[name] = path
    work = []
    for path in a.jobs:
        questions = _jobs(path)
        answers = os.path.join(a.out, os.path.basename(path))
        done = _done(answers, a.model)
        work.append((answers, [q for q in questions if str(q[0]) not in done], len(questions)))
    program = shutil.which(a.claude)
    if not program:
        raise YardstickError(f"{a.claude} is not a program that can be run; install Claude Code, "
                             "or give --claude PROGRAM.", 5)
    return budget, program, work


def _run(a, clock, call_seconds):
    budget, program, work = _plan(a)
    if a.dry_run or not any(questions for _, questions, _ in work):
        return _put(a, budget, program, work, clock, call_seconds)
    os.makedirs(a.out, exist_ok=True)
    busy = YardstickError(f"another run of yardstick is at work in {a.out}: wait until it ends, or stop it. Nothing was asked.", 32)
    # Two runs would each write over the other's paid answers. Planned again once it is ours: a run that has just ended may have answered some.
    with only_one(a.out, busy):
        return _put(a, *_plan(a), clock, call_seconds)


def _put(a, budget, program, work, clock, call_seconds):
    """Says what is left to ask and, but for a dry run, asks it."""
    total = sum(of for _, _, of in work)
    left = [q for _, questions, _ in work for q in questions]
    if not left:
        print(f"yardstick: every question is answered already ({total} of {total}); nothing "
              "asked.")
        return 0
    shown = (f"{len(left)} question{'s' if len(left) != 1 else ''} (of {total}; "
             f"{total - len(left)} already answered here), with {sum(q[3] for q in left)} "
             f"pictures, each to a fresh {a.model} at USD {budget} at most")
    if a.dry_run:
        print(f"yardstick: would ask {shown}")
        print("yardstick: would run, in a new empty folder each: "
              f"{shlex.join(_line(program, a.model, '', budget))} (a job's system message in "
              "place of '' where it has one)")
        print(f"yardstick: would write the answers in {a.out}")
        print("yardstick: dry run: nothing sent or written.")
        return 0
    print(f"yardstick: asking {shown}")
    counts, failed = {"stop": 0, "length": 0, "error": 0}, []
    # Calls that ended badly one after another; one that reached its cap says nothing about the next.
    in_a_row = 0
    for answers, questions, _ in work:
        log = _answers(answers, lambda _line: None)
        for name, system, blocks, _, tokens in questions:
            if in_a_row == 2:
                break
            started = clock()
            try:
                finish, text, usage, cost, error, plugins, at_cap = _ask(_line(program, a.model, system, budget), blocks, call_seconds)
            except NotHeld as more:
                raise YardstickError(f"{name}: Claude was stopped, since {more}: it may have no tool and no MCP server. Its answer is not kept, and "
                                     "no more are asked; those before it are kept. See whether this Claude Code still takes the limits it is "
                                     "started with.", 31) from None
            seconds = round(clock() - started, 1)
            row = {"id": name, "model": a.model, "answer": text, "raw": text, "finish": finish,
                   "max_tokens": tokens, "usage": usage, "seconds": seconds, "cost_usd": cost, "plugins": plugins}
            if error:
                row["error"] = error
                failed.append(str(name))
            log.add(row)
            counts[finish] += 1
            in_a_row = in_a_row + 1 if error and not at_cap else 0
            spent = f"{cost:.4f}" if isinstance(cost, (int, float)) else "?"
            print(f"{name}: {error or finish}, {seconds:.0f} s, USD {spent}")
    print(f"yardstick: {counts['stop']} answered, {counts['error']} failed, {counts['length']} cut "
          f"at the length limit, of {len(left)} question{'s' if len(left) != 1 else ''}.")
    if failed:
        many = len(failed) != 1
        print(f"yardstick: {len(failed)} question{'s' if many else ''} failed ({', '.join(failed)}); "
              f"run the same command again to ask {'them' if many else 'it'} again.",
              file=sys.stderr)
        if in_a_row == 2:
            print("yardstick: two questions in a row ended badly, so no more were asked (a login or an allowance that has run out "
                  "ends every one): see the reasons above, then run the same command again.", file=sys.stderr)
        return 6
    return 0


def main(argv=None, clock=None, call_seconds=CALL_SECONDS):
    """clock, call_seconds: the clock, and the longest a question may take, for the tests."""
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as leaving:
        if leaving.code == 0:
            raise
        return leaving.code if isinstance(leaving.code, int) else 2
    try:
        return _run(arguments, clock or time.monotonic, call_seconds)
    except Stopped as stopped:
        print("yardstick: stopped; the answers written so far are kept: run the same command again to ask the rest.", file=sys.stderr)
        return stopped.code
    except YardstickError as error:
        print(f"yardstick: {error.message}", file=sys.stderr)
        return error.code
    except OSError as error:
        print(f"yardstick: cannot write {error.filename}: {error.strerror}.", file=sys.stderr)
        return 2
