"""replay: past coding tasks through several makers, each answer marked on a server and mended at most twice (PLAN.md,
"replay")."""

import argparse
import os
import shlex
import sys
from collections import Counter
from datetime import datetime, timezone

from modelbenchtools.errors import ExamError
from modelbenchtools.inside import inside
from modelbenchtools.onserver import _Server
from modelbenchtools.replaycommands import OWN_CLAUDE_MD, Answers
from modelbenchtools.replayconf import CLAUDE, CODER
from modelbenchtools.replaydiffs import diffs
from modelbenchtools.replayfolder import (
    BLOCKS,
    CODER_FORMAT,
    MARKS,
    as_begun,
    names_nothing,
    read_replay,
)
from modelbenchtools.replaymoney import Money, card_seconds
from modelbenchtools.replayrun import CALL_SECONDS, only_run, run, steps_of
from modelbenchtools.replayserver import check_server, releases
from modelbenchtools.replaysteps import BEGAN, LOCK, Record, begin, check_same, has_begun
from modelbenchtools.replaytable import table
from modelbenchtools.replaytask import make_tasks
from modelbenchtools.stopping import Stopped, stoppable

# The longest limit that card counts as a short job, unless its settings say another (SHORT in card.conf, server-tools' README).
SHORT_JOB_SECONDS = 1800

# What may stand in FOLDER's place, and then takes only a WORK.
READERS = ("table", "diffs")
# And this one, which makes a replay's tasks and has no WORK.
MAKES_TASKS = "task"


def _parser():
    parser = argparse.ArgumentParser(
        prog="replay", allow_abbrev=False,
        description="Put past coding tasks to several makers (in-house-tools' coder, or a headless Claude held to one folder), "
        "mark every answer on a server with exam, and give the faults back for at most two mends. Run again, "
        "it carries on.",
        epilog="replay table WORK [--json] prints what became of each task with each maker; replay diffs WORK writes each maker's last answer "
        "as a diff, for letter; replay task DESCRIPTION... --into FOLDER makes task folders from a repository's history. Each has its own --help.")
    parser.add_argument("folder", metavar="FOLDER", help="replay.conf, tasks/, wrapper.md and mend.md (only read)")
    parser.add_argument("--work", metavar="WORK", required=True,
                        help="the replay's own folder: new, or as an earlier run left it. It names the makers")
    parser.add_argument("--only", metavar="MAKER", nargs="+", help="only these makers (all in MAKERS)")
    parser.add_argument("--tasks", metavar="TASK", nargs="+", help="only these tasks (all in tasks/)")
    parser.add_argument("--past-half", action="store_true",
                        help="go on although half of USD_CEILING is spent, or of CARD_SECONDS_CEILING used, where it otherwise stops")
    parser.add_argument("--dry-run", action="store_true",
                        help="make every check, ask the server what it is, show every command for the first task; ask no "
                        "maker, send and write nothing")
    return parser


def _reader_parser(verb):
    parser = argparse.ArgumentParser(prog=f"replay {verb}", allow_abbrev=False, description={
        "table": "Print what became of each task with each maker, the totals, and the differences between makers as counts. It reads WORK "
        "and nothing else, also while a run goes on.",
        "diffs": "Write each maker's last marked answer as WORK/diffs/TASK/MAKER/answer.diff, made anew each time. The diffs name no maker; the "
        "folders do: give letter the folders and a reader what letter makes of them."}[verb])
    parser.add_argument("work", metavar="WORK", help="the folder a replay was given as --work")
    if verb == "table":
        parser.add_argument("--json", action="store_true", help="as JSON, with every step's line as it was kept")
    return parser


def _read(verb, words):
    arguments = _reader_parser(verb).parse_args(words)
    work = os.path.abspath(arguments.work)
    if verb == "table":
        return table(work, arguments.json)
    try:
        return diffs(work)
    except OSError as error:
        raise ExamError(f"cannot write {error.filename}: {error.strerror}.", 2) from None


def _check_work(work, folder):
    if inside(work, folder):
        raise ExamError(f"--work {work} is inside {folder}, which is only read: give a folder outside it.", 2)
    if inside(folder, work):
        raise ExamError(f"--work {work} holds {folder}, which is only read: give a folder of its own.", 2)
    if os.path.lexists(work) and not os.path.isdir(work):
        raise ExamError(f"--work {work} is a file: give a folder.", 2)
    # A run cut as it began leaves these.
    others = set(os.listdir(work)) - {LOCK, BEGAN + ".new"} if os.path.isdir(work) else ()
    if others and not has_begun(work):
        raise ExamError(f"--work {work} holds other things and no replay.json: give a new folder, or the one an earlier run "
                        "of this replay used.", 2)


def _count(number, one):
    return f"{number} {one}{'' if number == 1 else 's'}"


def _described(maker):
    if maker.kind == CODER:
        return f"{maker.name} (coder on {maker.service}, at most {maker.limit} a job)"
    return f"{maker.name} (claude, {maker.model} at {maker.effort} effort, at most USD {maker.call_usd} a call)"


def _say_done(replay, work):
    names = [maker.name for maker in replay.makers]
    steps = steps_of(replay, names)
    done = Record(work).done
    counts = Counter(step.maker for step in steps if step in done)
    if counts:
        each = ", ".join(f"{name}: {counts[name]}" for name in names if counts[name])
        print(f"done already: {_count(sum(counts.values()), 'step')} of at most {len(steps)} ({each})")
    else:
        print("done already: nothing")
    money = Money(work)
    if money.calls:
        print(f"spent so far: USD {money.spent:.2f} in {_count(money.calls, 'call')}")
    card = card_seconds(work)
    if card.calls:
        print(f"the card so far: {_count(int(card.spent), 'second')} in {_count(card.calls, 'call')}")


def _say_how_a_coder_is_asked(maker, at_once):
    long = "; over 30 minutes is a long job where card's settings are the usual ones, and every short one goes before it"
    print(f"{maker.name}: the answers of a round are asked for together, at most {_count(at_once, 'job')} at once in the card's queue, each of at "
          f"most {maker.limit}" + (long if maker.limit_seconds > SHORT_JOB_SECONDS else ""))


def _say_what_there_is(replay, found, work):
    conf, makers, tasks = replay.conf, replay.makers, replay.tasks
    print(f"{_count(len(tasks), 'task')}, {'each ' if len(tasks) > 1 else ''}proven: "
          + ", ".join(past.name for past in tasks))
    print(f"{_count(len(makers), 'maker')}{', one after the other' if len(makers) > 1 else ''}: "
          + ", ".join(_described(maker) for maker in makers))
    each = sum(past.mends(conf.mends) + 1 for past in tasks)
    mends = f"at most {_count(conf.mends, 'mend')}" if conf.mends else "no mends"
    reviewed = [past.name for past in tasks if past.review]
    if reviewed:
        print(f"with a review: {', '.join(reviewed)} (one mend each, whether its tests pass or not, and no other)")
        mends += "" if conf.mends else " but that"
    print(f"{mends}: at most {_count(each * len(makers), 'answer')}, each marked on the server")
    claudes = [maker for maker in makers if maker.kind == CLAUDE]
    if claudes:
        most = sum(each * float(maker.call_usd) for maker in claudes)
        print(f"Claude: at most {_count(each * len(claudes), 'call')}, USD {most:.2f} if each spent its whole cap; the ceiling "
              f"is USD {conf.usd_ceiling:.2f}")
    if len(claudes) < len(makers):
        print(f"the card: the ceiling is {_count(conf.card_seconds_ceiling, 'second')}")
        for maker in makers:
            if maker.kind == CODER:
                _say_how_a_coder_is_asked(maker, min(len(tasks), conf.card_seconds_ceiling // maker.limit_seconds))
    print("releases: " + ", ".join(f"{name} {release}" for name, release in found.items()))
    _say_done(replay, work)


def _show(what, line):
    print(f"  {what}: {shlex.join(line)}")


def _show_maker(answers):
    """Each command for this maker's first answer to the task, and for its first mend."""
    coder, mends = answers.maker.kind == CODER, answers.past.mends(answers.conf.mends)
    has_own = os.path.isfile(os.path.join(answers.past.task.tree, "CLAUDE.md"))
    own = OWN_CLAUDE_MD if has_own else ""
    print(f"{answers.maker.name}:")
    _show("ask, in COPY", answers.coder(0) if coder else answers.claude(own))
    if not coder:
        print("  on its standard input: wrapper.md, the task's task.md, and the list in shown")
    _show("take in", answers.take_in(0))
    _show("mark", answers.mark(0))
    if mends and coder:
        _show("mend 1, in COPY", answers.coder(1))
    elif mends:
        _show("mend 1, in COPY with its own last answer", answers.claude(own))
        print(f"  on its standard input: the same, then {answers.faults(1)}")


def _dry_run(replay, found, work, machine):
    _say_what_there_is(replay, found, work)
    first, *others = replay.tasks
    print(f"\nthe first task, {first.name}. COPY stands for a fresh copy of its tree in the temporary folder"
          + ("; a mend is taken in and marked as the first answer is, under the next letter" if first.mends(replay.conf.mends) else ""))
    for maker in replay.makers:
        _show_maker(Answers(replay.conf, machine, work, maker, first))
    if any(maker.kind == CODER for maker in replay.makers):
        print("CARD_SECONDS_CEILING counts each job at one LIMIT, and lmt-code may ask once more by itself: it can be passed by up "
              "to one LIMIT for each job begun.")
    if others:
        print(f"the same for {_count(len(others), 'more task')}: {', '.join(past.name for past in others)}")
    print("nothing was asked, sent or written (a dry run)")


def _run(replay, found, work, server, home, arguments, now, call_seconds):
    try:
        with only_run(work):
            begin(work, as_begun(replay, found), now().strftime("%Y-%m-%dT%H:%M:%SZ"))
            run(replay, server, work, home, now, arguments.past_half, call_seconds)
    except OSError as error:
        raise ExamError(f"cannot write {error.filename}: {error.strerror}.", 2) from None


def _say_what_marks_cannot_do(replay):
    if not any(maker.kind == CODER for maker in replay.makers):
        return
    for past in replay.tasks:
        if past.coder_format == MARKS and names_nothing(past):
            print(f"{past.name}: {past.task.may_change[0]} names nothing yet, so a coder asked in {MARKS} can put nothing in it: put the word "
                  f"{BLOCKS} in the task's {CODER_FORMAT}")


def _replay(arguments, home, now, call_seconds):
    folder, work = os.path.abspath(arguments.folder), os.path.abspath(arguments.work)
    replay = read_replay(folder, home, arguments.only, arguments.tasks)
    _check_work(work, folder)
    found = releases(replay.conf)
    if has_begun(work):
        check_same(work, as_begun(replay, found))
    server = _Server(replay.conf.settings, home)
    check_server(server, replay)
    _say_what_marks_cannot_do(replay)
    if arguments.dry_run:
        _dry_run(replay, found, work, server.machine)
    else:
        _run(replay, found, work, server, home, arguments, now, call_seconds)
    return 0


def _utc_now():
    return datetime.now(timezone.utc)


def main(argv=None, home=None, now=_utc_now, call_seconds=CALL_SECONDS):
    """home, now, call_seconds: the home folder, the clock, and the longest a Claude may take, for the tests."""
    words = sys.argv[1:] if argv is None else argv
    stopped_says = "no maker was asked anything."
    try:
        with stoppable():
            if words and words[0] in READERS:
                return _read(words[0], words[1:])
            if words and words[0] == MAKES_TASKS:
                stopped_says = "every task folder that is there is whole, and nothing is left of any other."
                return make_tasks(words[1:])
            arguments = _parser().parse_args(words)
            return _replay(arguments, home or os.path.expanduser("~"), now, call_seconds)
    except SystemExit as leaving:
        return leaving.code if isinstance(leaving.code, int) else 2
    except Stopped as stopped:
        print(f"replay: stopped; {stopped_says}", file=sys.stderr)
        return stopped.code
    except ExamError as error:
        print(f"replay: {error.message}", file=sys.stderr)
        return error.code
    except OSError as error:
        print(f"replay: cannot read {error.filename}: {error.strerror}.", file=sys.stderr)
        return 2
