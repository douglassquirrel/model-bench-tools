"""exam: set, run and mark coding tests for models (PLAN.md, "exam")."""

import argparse
import contextlib
import os
import re
import shlex
import sys
from datetime import datetime, timezone

from modelbenchtools import scratch
from modelbenchtools.about import about
from modelbenchtools.errors import ExamError
from modelbenchtools.faultsverb import faults
from modelbenchtools.measure import measure
from modelbenchtools.onserver import VERBS, ProgramFolder, on_server
from modelbenchtools.prove import prove
from modelbenchtools.receive import receive
from modelbenchtools.run import run
from modelbenchtools.sandboxes import choose
from modelbenchtools.settings import read_settings
from modelbenchtools.stopping import Stopped, stoppable, to_nowhere
from modelbenchtools.table import table
from modelbenchtools.task import is_task, read_task, receive_task
from modelbenchtools.taskmark import run_task
from modelbenchtools.taskproof import prove_task
from modelbenchtools.taskserver import TaskFolder

_LETTER = re.compile(r"[A-Z]{1,2}")


def _letter(text):
    if not _LETTER.fullmatch(text):
        raise argparse.ArgumentTypeError(
            f"{text!r}: a LETTER is one or two capital letters, such as A or AB"
        )
    return text


def _parser():
    parser = argparse.ArgumentParser(
        prog="exam",
        description="Set, run and mark coding tests for models, one test folder at a time.",
    )
    verbs = parser.add_subparsers(dest="verb", metavar="VERB", required=True)

    prove = verbs.add_parser(
        "prove",
        help="prove the kept-back tests: they fail on an empty program, pass on the "
        "throwaway one and catch each fault planted in it",
    )
    prove.add_argument("test_folder", metavar="TEST-FOLDER")

    receive = verbs.add_parser(
        "receive",
        help="copy attempts in, read-only, checked against their SHA-256 list",
    )
    receive.add_argument("test_folder", metavar="TEST-FOLDER")
    receive.add_argument("letters", metavar="LETTER", nargs="+", type=_letter)
    receive.add_argument("--from", dest="source", metavar="FOLDER", required=True,
                         help="the folder the attempts arrived in, one subfolder per letter")
    receive.add_argument("--sums", metavar="FILE", required=True,
                         help="the SHA-256 list sent with them (shasum -a 256 form)")
    receive.add_argument("--dry-run", action="store_true",
                         help="check every letter as receive would, and copy nothing")

    run = verbs.add_parser(
        "run",
        help="run the kept-back tests and each attempt's own tests, twice, in the sandbox",
    )
    run.add_argument("test_folder", metavar="TEST-FOLDER")
    run.add_argument("letters", metavar="LETTER", nargs="+", type=_letter)
    faults = verbs.add_parser(
        "faults",
        help="plant each fault in a copy of an attempt and see whether its own tests catch it",
    )
    faults.add_argument("test_folder", metavar="TEST-FOLDER")
    faults.add_argument("letters", metavar="LETTER", nargs="+", type=_letter)
    measure = verbs.add_parser(
        "measure",
        help="measure each attempt: plain measures, linters, coverage of the kept-back tests, "
        "--help",
    )
    measure.add_argument("test_folder", metavar="TEST-FOLDER")
    measure.add_argument("letters", metavar="LETTER", nargs="+", type=_letter)
    table = verbs.add_parser(
        "table",
        help="add each fully marked letter's column to results/marks.md, leaving earlier ones",
    )
    table.add_argument("test_folder", metavar="TEST-FOLDER")
    table.add_argument("--check", action="store_true",
                       help="only check every figure against its raw results; write nothing")
    away = verbs.add_parser(
        "on-server", allow_abbrev=False,
        help="run prove, run, faults or measure on a server, on a copy that is removed afterwards",
    )
    away.add_argument("on_server_verb", metavar="VERB", choices=VERBS,
                      help="prove, run, faults, measure, or clean (only remove what an earlier run left there)")
    away.add_argument("test_folder", metavar="TEST-FOLDER")
    away.add_argument("letters", metavar="LETTER", nargs="*", type=_letter)
    away.add_argument("--settings", metavar="FILE",
                      help="this machine's settings (~/.model-bench-tools.conf)")
    away.add_argument("--dry-run", action="store_true",
                      help="make every check, ask the server what it is, and send nothing")
    what = verbs.add_parser(
        "about", allow_abbrev=False,
        help="say, as JSON, what this machine is and the sum of the code that marks (on-server asks it)",
    )
    what.add_argument("--python", metavar="PATH", required=True, help="as exam.conf's PYTHON")
    what.add_argument("--tools-folder", metavar="FOLDER", required=True, help="as exam.conf's TOOLS_FOLDER")
    return parser


def _utc_now():
    return datetime.now(timezone.utc)


def _refuse_an_attempt_on_macos(arguments):
    if arguments.verb in ("run", "faults", "measure"):
        there = " ".join(["exam on-server", arguments.verb, shlex.quote(arguments.test_folder),
                          *arguments.letters])
        raise ExamError(f"{arguments.verb} does not run on macOS: it runs an attempt's code, and a model's "
                        f"code is never tested on the Mac. Mark it on a server: {there} (README, \"exam "
                        "on-server\"), or run exam on a Linux machine.", 5)


def _check_task_takes(verb):
    if verb not in ("prove", "receive", "run", "clean"):
        raise ExamError(f"{verb} does not take a task on a tree (a folder with a task.conf); prove, receive and run "
                        "do.", 2)


def _on_server(arguments, folder, task, home, rand):
    if task:
        _check_task_takes(arguments.on_server_verb)

    def read_folder():
        if task:
            return TaskFolder(read_task(folder))
        return ProgramFolder(folder, read_settings(os.path.join(folder, "exam.conf")))

    return on_server(folder, arguments.on_server_verb, arguments.letters, read_folder, arguments.settings,
                     arguments.dry_run, home or os.path.expanduser("~"), rand)


def _task_verb(arguments, folder, now, sandbox_for):
    """A verb on a task on a tree (task.py), the second kind of test folder."""
    _check_task_takes(arguments.verb)
    task = read_task(folder)
    if arguments.verb == "receive":
        return receive_task(task, arguments.letters, arguments.source, arguments.sums, now, arguments.dry_run)
    if arguments.verb == "run":
        return run_task(task, arguments.letters, now, sandbox_for())
    return prove_task(task, now, sandbox_for())


def _run_verb(arguments, now, sandbox_for, home, rand):
    if arguments.verb == "about":
        return about(arguments.python, arguments.tools_folder, sandbox_for())
    folder = os.path.realpath(arguments.test_folder)
    if not os.path.isdir(folder):
        raise ExamError(f"no test folder at {arguments.test_folder}; give the folder that holds "
                        "exam.conf.", 2)
    task = is_task(folder)
    if arguments.verb == "on-server":
        return _on_server(arguments, folder, task, home, rand)
    if task:
        return _task_verb(arguments, folder, now, sandbox_for)
    settings = read_settings(os.path.join(folder, "exam.conf"))
    if arguments.verb == "table":
        return table(folder, check=arguments.check)
    if arguments.verb == "receive":
        return receive(folder, arguments.letters, arguments.source, arguments.sums, now,
                       dry_run=arguments.dry_run)
    sandbox = sandbox_for()
    if arguments.verb == "run":
        return run(folder, arguments.letters, settings, now, sandbox)
    if arguments.verb == "faults":
        return faults(folder, arguments.letters, settings, now, sandbox)
    if arguments.verb == "measure":
        return measure(folder, arguments.letters, settings, now, sandbox)
    return prove(folder, settings, now, sandbox)


def _machine_failed(error):
    """An error of the system that nobody expected, said in a line: its exit."""
    with contextlib.suppress(OSError):
        print(f"exam: this machine failed ({error.filename or 'its output'}: {error.strerror}): put that right, and run it again.", file=sys.stderr)
    return 24


def _all_said(code):
    """code, once everything said is out. If it cannot be, Python would try again as it ends, and end with an exit of its own."""
    try:
        sys.stdout.flush()
    except OSError as error:
        with contextlib.suppress(OSError, ValueError):
            to_nowhere(sys.stdout.fileno())
        return code or _machine_failed(error)
    return code


def main(argv=None, now=_utc_now, sandbox_exec=None, bwrap=None, platform=None, home=None, rand=None):
    """sandbox_exec, bwrap: a sandbox program to use in place of the system's own (the tests'
    stand-ins); platform: the system, in place of sys.platform; home, rand: the home folder and the
    figures on-server names its copy by."""
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as leaving:
        return _all_said(leaving.code if isinstance(leaving.code, int) else 2)
    system = platform or sys.platform
    try:
        if system == "darwin" and not (sandbox_exec or bwrap):
            _refuse_an_attempt_on_macos(arguments)
        scratch.left.clear()
        # on-server heeds for itself, and clears up what it put on the server.
        with contextlib.nullcontext() if arguments.verb == "on-server" else stoppable():
            code = _run_verb(arguments, now, lambda: choose(system, sandbox_exec, bwrap), home, rand)
        # A folder left behind is told by the exit too, unless the run already has something worse to say.
        return _all_said(code or (scratch.LEFT_BEHIND if scratch.left else 0))
    except ExamError as error:
        print(f"exam: {error.message}", file=sys.stderr)
        return _all_said(error.code)
    except Stopped as stopped:
        print("exam: asked to end; what was finished is kept: run the same command again.", file=sys.stderr)
        return _all_said(stopped.code)
    except OSError as error:
        return _all_said(_machine_failed(error))
