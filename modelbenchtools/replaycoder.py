"""One question to the coder, through in-house-tools' lmt-code (PLAN.md, "replay", step 3; CLAUDE.md, rule L1): the checkout it needs, how
it ended, and what its own record says of the job."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field

from modelbenchtools.errors import ExamError
from modelbenchtools.replaycopy import remove
from modelbenchtools.stopping import running

GIT = "git"
# lmt-code's exits, from its README. Those that wrote a changed module: what is wrong with it is for the marking to say.
ANSWERED = (0, 21, 27)
CANNOT_BE_USED, CUT_OR_FAILED = 20, 3
# Those whose module lmt-code can mend: one that does not parse (21) it cannot.
CAN_BE_MENDED = (0, 27)
# Those with no answer, which are no maker's failure: why, and whether a job may have run on the card.
NOT_DONE = {
    2: ("it did not take the command", False),
    10: ("its profiles file or its service is not right", False),
    11: ("a file it was given is not right", False),
    12: ("the server's settings are not right", False),
    13: ("the server cannot be reached", False),
    14: ("copying to the server failed", False),
    15: ("the job on the card did not end well", True),
    16: ("copying the answer home failed", True),
    17: ("the connection was lost while the job ran", True),
    26: ("it has had its two mends", False),
    130: ("it was interrupted", True),
}
UNKNOWN = ("it ended with an exit replay does not know", True)
_AT = "2000-01-01T00:00:00Z"
_ROUND = re.compile(r"round-([0-9]+)")


@dataclass
class Ended:
    """How a call went. problem: why it gave no answer, if so. unusable: why its answer cannot be used, the maker's own doing. card:
    the seconds the card ran for it. kept: for the step's line. at: when its process ended, by time.monotonic."""

    problem: str = ""
    unusable: str | None = None
    card: float = 0
    kept: dict = field(default_factory=dict)
    at: float = 0


def make_checkout(copy):
    """The copy made a git checkout with one invented commit, since lmt-code asks git that its files are committed as they are.
    Nothing of this machine's git goes into it: no settings, hooks or names."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
    for who in ("AUTHOR", "COMMITTER"):
        environment.update({f"GIT_{who}_NAME": "replay", f"GIT_{who}_EMAIL": "replay@localhost", f"GIT_{who}_DATE": _AT})
    for words in (["init", "-q", "--template="], ["add", "--all", "--force"],
                  ["commit", "-q", "--no-verify", "-m", "The repository as it was"]):
        try:
            code = subprocess.run([GIT, *words], cwd=copy, env=environment, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode
        except OSError:
            code = None
        if code != 0:
            raise ExamError(f"its copy could not be made a git checkout, which lmt-code needs (git {words[0]} failed). Nothing was "
                            "asked.", 20)


def can_be_mended(asked):
    """Whether lmt-code can mend this answer. asked: what was kept of asking for it."""
    return asked["exit"] in CAN_BE_MENDED


def _module_to_mend(answers, number, asked):
    """The path of the maker's last answer before this mend that can be mended, or of the tree's own module. asked: what was kept of each
    answer before it, the first one first."""
    module = answers.past.task.may_change[0]
    for earlier in reversed(range(number)):
        if can_be_mended(asked[earlier]):
            if asked[earlier]["changed"]:
                return os.path.join(answers.work, "arrived", answers.past.name, answers.letter(earlier), module)
            break
    return os.path.join(answers.past.task.tree, module)


def prepare_mend(answers, number, asked):
    """lmt-code mends the newest round in its --out: made the one before this mend, with the module to be mended in it. A later one is what a run
    that was cut left; its answer is at home still, and is not asked for twice."""
    out = answers.coder_out
    for name in os.listdir(out) if os.path.isdir(out) else []:
        found = _ROUND.fullmatch(name)
        if found and int(found.group(1)) > number:
            remove(os.path.join(out, name))
    target = os.path.join(out, f"round-{number}", os.path.basename(answers.past.task.may_change[0]))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(_module_to_mend(answers, number, asked), target)


@contextlib.contextmanager
def _begun(line, copy, said):
    """lmt-code begun; gives what waits for its exit. Its words go to the file said. Left before it has ended, it is stopped; a job it has begun goes
    on on the server."""
    with open(said, "xb") as handle, running(line, its_children_too=False, cwd=copy, stdin=subprocess.DEVNULL, stdout=handle,
                                             stderr=subprocess.STDOUT) as process:
        ended = []
        watch = threading.Thread(target=_note_the_end, args=(process, ended), daemon=True)
        watch.start()

        def wait():
            code = process.wait()
            watch.join()
            return code, ended[0]

        yield wait


def _note_the_end(process, ended):
    """When the process ended, added to ended: jobs begun together are waited for in turn, and each one's time is its own."""
    while process.poll() is None:
        time.sleep(0.05)
    ended.append(time.monotonic())


def _lines(path):
    """lmt-code's record: a JSON object a line; what cannot be read is passed over."""
    if not os.path.isfile(path):
        return []
    found = []
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            with contextlib.suppress(ValueError):
                found.append(json.loads(line))
    return [each for each in found if isinstance(each, dict)]


def _sum(lines, key):
    """The numbers of key added up, or None where no line has one."""
    found = [each[key] for each in lines if isinstance(each.get(key), (int, float))]
    return round(sum(found), 1) if found else None


def _of_the_record(lines, code):
    """What the step keeps, from the record's lines for this round: one, or two when lmt-code asked again by itself."""
    last = lines[-1] if lines else {}
    return {**{key: last.get(key) for key in ("model", "service", "sampling", "think", "format")}, "exit": code,
            "parses": last.get("parses"), "undefined": last.get("undefined"),
            "asked_again_by_lmt_code": any(each.get("again") for each in lines),
            "waited": _sum(lines, "waited_s"), "ran": _sum(lines, "ran_s"), "answered_in": _sum(lines, "answer_s"),
            "tokens": {"input": _sum(lines, "tokens_in"), "output": _sum(lines, "tokens_out")}}


def _may_have_run(code, last):
    """Whether a job may have run on the card, though lmt-code ended with no answer to take. last: the record's last line for this round."""
    has_answer = code in (*ANSWERED, CANNOT_BE_USED) or (code == CUT_OR_FAILED and last.get("cut"))
    return not has_answer and NOT_DONE.get(code, UNKNOWN)[1]


def _never_ran(line):
    """The card gave this job no number, and there is no answer: it was refused before it was queued."""
    return "card_job" in line and line["card_job"] is None and not line.get("answer_s")


def _is_unknown(line):
    """What the card ran for this job is not known: lmt-code did not see it begin or end."""
    return line.get("ran_s") is None and not _never_ran(line)


def _card(new, code, may_have_run, limit):
    """(the card's seconds in this call, how many of its jobs count their whole limit since what the card ran for them is not known): too much
    rather than too little. new: the record's lines of this call, one an asking, the last with lmt-code's own exit, code; if that has another, the last
    asking, which lmt-code may have made by itself, ended before it had a line. This relies on lmt-code writing a line for each asking, with that
    asking's own exit."""
    has_no_line = not new or new[-1].get("exit") != code
    unknown = sum(map(_is_unknown, new)) + (has_no_line and may_have_run)
    return round(sum(each.get("ran_s") or 0 for each in new) + unknown * limit, 1), unknown


def _last_words(said):
    with open(said, encoding="utf-8", errors="replace") as handle:
        found = handle.read().strip().splitlines()
    return f": {found[-1][:300]}" if found else ""


def _record(answers):
    return _lines(os.path.join(answers.coder_out, "record.jsonl"))


@contextlib.contextmanager
def asking(answers, number, copy, said):
    """The first answer (number 0) or a mend asked for, in copy, which is a checkout already; gives what waits for it, puts the changed module in
    copy and says how it Ended. said: the file lmt-code's words go to."""
    before = len(_record(answers))
    with _begun(answers.coder(number), copy, said) as wait:
        def taken():
            code, at = wait()
            ended = _ended(answers, number, copy, said, before, code)
            ended.at = at
            return ended

        yield taken


def _ended(answers, number, copy, said, before, code):
    """before: how many lines lmt-code's record had when it was begun; code: its exit."""
    out, module, every = answers.coder_out, answers.past.task.may_change[0], _record(answers)
    new, asked = every[before:], [each for each in every if each.get("round") == number + 1 and each.get("step") in ("write", "mend")]
    limit = answers.maker.limit_seconds
    last = asked[-1] if asked else {}
    seconds, unknown = _card(new, code, _may_have_run(code, last), limit)
    ended = Ended(card=seconds, kept={**_of_the_record(asked, code), "counted_at_limit": bool(unknown)})
    if code in ANSWERED:
        changed = os.path.join(out, f"round-{number + 1}", os.path.basename(module))
        if os.path.isfile(changed):
            shutil.copyfile(changed, os.path.join(copy, module))
        else:
            ended.problem = f"it left no changed module (lmt-code exit {code}{_last_words(said)})"
    elif code == CANNOT_BE_USED:
        ended.unusable = f"lmt-code could not use it, asked twice: {last.get('unusable') or 'see its words'}"
    elif code == CUT_OR_FAILED and last.get("cut"):
        ended.unusable = "it was cut at the room lmt-code gives an answer"
    elif code == CUT_OR_FAILED:
        ended.problem = f"the question failed on the card (lmt-code exit {code}{_last_words(said)})"
    else:
        ended.problem = f"{NOT_DONE.get(code, UNKNOWN)[0]} (lmt-code exit {code}{_last_words(said)})"
    if ended.problem and unknown:
        ended.problem += f"; a whole limit is counted, {unknown * limit} seconds, since what the card ran is not known"
    return ended
