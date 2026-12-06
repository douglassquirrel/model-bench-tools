"""Running one test suite twice, in a scratch folder, inside the sandbox (PLAN.md, "How a test
suite is run"). Shared by exam prove and exam run."""

import json
import os
import shutil
import signal
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from modelbenchtools.errors import ExamError
from modelbenchtools.outcomes import combine, count

# All network denied; writing allowed only in the scratch folder (given as a parameter, never
# pasted into this text) and to the terminal devices. The last matching rule wins.
PROFILE = """\
(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write*
    (subpath (param "SCRATCH"))
    (literal "/dev/null")
    (literal "/dev/tty")
    (literal "/dev/dtracehelper"))
"""

SYSTEM_PATH = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")

SHIM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runner_shim.py")


@dataclass
class Suite:
    """kind: kept-back, own or given. The program is copied in beside the tests (program_inside)
    or into a folder of its own; modules None means the tests are found by discovery."""

    kind: str
    tests_folder: str
    program: str
    modules: Optional[List[str]] = None
    program_inside: bool = False


@dataclass
class SuiteResult:
    runs: List[str] = field(default_factory=list)
    outcomes: Dict[str, str] = field(default_factory=dict)
    counts: Dict[str, int] = field(default_factory=dict)
    names: Dict[str, List[str]] = field(default_factory=dict)
    problem: str = ""


def check_can_run(settings, test_folder, sandbox_exec):
    """Everything a run needs, checked before anything runs."""
    if not os.access(sandbox_exec, os.X_OK):
        raise ExamError(f"no sandbox at {sandbox_exec}: exam runs a model's code only inside "
                        "macOS's sandbox-exec, so this verb runs only on the Mac.", 5)
    if not os.access(settings.python, os.X_OK):
        raise ExamError(f"PYTHON {settings.python} is not there; fix exam.conf.", 5)
    for name in settings.stand_ins:
        if not os.path.isfile(os.path.join(test_folder, settings.stand_ins_folder, name)):
            raise ExamError(f"stand-in {name} is not in {settings.stand_ins_folder}; fix the "
                            "test folder or STAND_INS.", 2)
    for name in settings.allowed_tools:
        if not _system_program(name):
            raise ExamError(f"allowed tool {name} is not in {':'.join(SYSTEM_PATH)}; fix "
                            "ALLOWED_TOOLS.", 2)


def _system_program(name):
    for folder in SYSTEM_PATH:
        path = os.path.join(folder, name)
        if os.access(path, os.X_OK) and not os.path.isdir(path):
            return path
    return None


def _copy_folder(source, target):
    """Contents only, never modes: received folders are read-only, the copy must not be."""
    for top, folders, names in os.walk(source):
        here = os.path.join(target, os.path.relpath(top, source))
        os.makedirs(here, exist_ok=True)
        for name in names:
            shutil.copyfile(os.path.join(top, name), os.path.join(here, name))


def _make_bin(scratch, settings, test_folder):
    folder = os.path.join(scratch, "bin")
    os.mkdir(folder)
    for name in settings.stand_ins:
        target = os.path.join(folder, name)
        shutil.copyfile(os.path.join(test_folder, settings.stand_ins_folder, name), target)
        os.chmod(target, 0o755)
    os.symlink(settings.python, os.path.join(folder, "python3"))
    for name in settings.allowed_tools:
        os.symlink(_system_program(name), os.path.join(folder, name))
    return folder


def _place_program(scratch, suite, work, settings):
    if suite.program_inside:
        path = os.path.join(work, settings.program)
    else:
        os.mkdir(os.path.join(scratch, "program"))
        path = os.path.join(scratch, "program", settings.program)
        if os.path.isfile(suite.program):
            shutil.copyfile(suite.program, path)
    if os.path.isfile(path):
        os.chmod(path, 0o755)
    return path


def _remove(scratch):
    def writable_then_retry(function, path, _error):
        os.chmod(os.path.dirname(path), 0o755)
        os.chmod(path, 0o755)
        function(path)

    shutil.rmtree(scratch, onerror=writable_then_retry)


def run_once(suite, settings, test_folder, sandbox_exec, raw_path):
    """One run: ("finished", outcomes), ("hung", None) or ("did not finish", None)."""
    scratch = os.path.realpath(tempfile.mkdtemp(prefix="exam-"))
    try:
        work = os.path.join(scratch, "work")
        _copy_folder(suite.tests_folder, work)
        program = _place_program(scratch, suite, work, settings)
        for name in ("home", "tmp"):
            os.mkdir(os.path.join(scratch, name))
        shim = os.path.join(scratch, "exam-runner.py")
        shutil.copyfile(SHIM, shim)
        outcomes = os.path.join(scratch, "outcomes.json")
        environment = {
            "PATH": _make_bin(scratch, settings, test_folder),
            "HOME": os.path.join(scratch, "home"),
            "TMPDIR": os.path.join(scratch, "tmp"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
            settings.program_variable: program,
        }
        command = [sandbox_exec, "-p", PROFILE, "-D", "SCRATCH=" + scratch,
                   settings.python, shim, "--out", outcomes]
        command += ["--modules", *suite.modules] if suite.modules else ["--discover"]
        with open(raw_path, "x", encoding="utf-8") as raw:
            process = subprocess.Popen(command, cwd=work, env=environment, stdout=raw,
                                       stderr=subprocess.STDOUT, start_new_session=True)
            try:
                process.wait(timeout=settings.time_limit)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                return "hung", None
        try:
            with open(outcomes, encoding="utf-8") as handle:
                return "finished", json.load(handle)
        except (OSError, ValueError):
            return "did not finish", None
    finally:
        _remove(scratch)


def run_suite(suite, settings, test_folder, sandbox_exec, results):
    """Two runs of the suite; raw output kept in results as <kind>-1.txt and <kind>-2.txt."""
    result = SuiteResult()
    found = []
    for number in (1, 2):
        raw_name = f"{suite.kind}-{number}.txt"
        status, outcomes = run_once(suite, settings, test_folder, sandbox_exec,
                                    os.path.join(results, raw_name))
        result.runs.append(status)
        found.append(outcomes)
        if status == "hung" and not result.problem:
            result.problem = f"hung in run {number} (over {settings.time_limit} seconds)"
        elif status == "did not finish" and not result.problem:
            result.problem = f"did not finish run {number}: no outcomes recorded (see {raw_name})"
    if not result.problem:
        result.outcomes = combine(found[0], found[1])
        result.counts, result.names = count(result.outcomes)
    return result
