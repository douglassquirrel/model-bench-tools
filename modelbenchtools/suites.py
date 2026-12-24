"""Running one test suite twice, in a scratch folder, inside the sandbox (PLAN.md, "How a test
suite is run"). Shared by exam prove and exam run."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
from dataclasses import dataclass, field

from modelbenchtools.errors import ExamError
from modelbenchtools.outcomes import combine, count
from modelbenchtools.sandboxes import shown_on_linux

SYSTEM_PATH = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")

# Apple's Xcode launcher, and the link xcode-select keeps to the developer folder behind it.
LAUNCHER = "/usr/bin/python3"
XCODE_SELECT_LINK = "/var/db/xcode_select_link"

SHIM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runner_shim.py")
WRAPPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "coverage_wrapper.py")


@dataclass
class Suite:
    """kind: kept-back, own or given. The program is copied in beside the tests (program_inside)
    or into a folder of its own; modules None means the tests are found by discovery. coverage,
    if given, is the coverage program: the program is then run under it, through the wrapper."""

    kind: str
    tests_folder: str
    program: str
    modules: list[str] | None = None
    program_inside: bool = False
    coverage: str = ""


@dataclass
class SuiteResult:
    runs: list[str] = field(default_factory=list)
    outcomes: dict[str, str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    names: dict[str, list[str]] = field(default_factory=dict)
    problem: str = ""
    python: str | None = None


def _check_sandbox(sandbox):
    if os.access(sandbox.program, os.X_OK):
        return
    if sandbox.kind == "bwrap":
        raise ExamError(f"no sandbox at {sandbox.program}: on Linux exam runs a model's code only "
                        "inside bubblewrap; have the package bubblewrap installed (it puts bwrap "
                        "in /usr/bin).", 5)
    raise ExamError(f"no sandbox at {sandbox.program}: exam runs a model's code only inside "
                    "macOS's sandbox-exec, so this verb runs only on the Mac.", 5)


def _check_not_the_launcher(settings):
    """macOS only: /usr/bin/python3 there is Apple's launcher, not an interpreter."""
    if os.path.realpath(settings.python) == os.path.realpath(LAUNCHER):
        behind = os.path.join(os.path.realpath(XCODE_SELECT_LINK), "usr", "bin", "python3")
        if os.path.lexists(XCODE_SELECT_LINK) and os.access(behind, os.X_OK):
            instead = f"set PYTHON={behind} instead"
        else:
            instead = "set PYTHON to the interpreter it stands for (xcrun --find python3 says where)"
        raise ExamError(f"PYTHON {settings.python} is Apple's Xcode launcher, whose cache warning "
                        f"would reach the attempts' output inside the sandbox; {instead}.", 2)


def _check_shown_on_linux(settings, tools):
    """Linux only: bubblewrap shows a program /usr and the scratch folder, nothing else."""
    only = "on Linux the sandbox shows a program only /usr and the scratch folder"
    if not shown_on_linux(settings.python):
        raise ExamError(f"PYTHON {settings.python} is outside /usr: {only}; set PYTHON to an "
                        "interpreter under /usr, such as /usr/bin/python3.", 2)
    if (tools and os.path.isdir(settings.tools_folder)
            and not shown_on_linux(settings.tools_folder)):
        raise ExamError(f"TOOLS_FOLDER {settings.tools_folder} is outside /usr: {only}; put the "
                        "checkers in a folder under /usr and name it in TOOLS_FOLDER.", 2)


def check_can_run(settings, test_folder, sandbox, tools=False):
    """Everything a run needs, checked before anything runs. tools: the checkers are run too."""
    _check_sandbox(sandbox)
    if not os.access(settings.python, os.X_OK):
        raise ExamError(f"PYTHON {settings.python} is not there; fix exam.conf.", 5)
    if sandbox.kind == "bwrap":
        _check_shown_on_linux(settings, tools)
    else:
        _check_not_the_launcher(settings)
    for name in settings.stand_ins:
        if not os.path.isfile(os.path.join(test_folder, settings.stand_ins_folder, name)):
            raise ExamError(f"stand-in {name} is not in {settings.stand_ins_folder}; fix the "
                            "test folder or STAND_INS.", 2)
    for name in settings.allowed_tools:
        if not _system_program(name):
            raise ExamError(f"allowed tool {name} is not in {':'.join(SYSTEM_PATH)}; fix "
                            "ALLOWED_TOOLS.", 2)
    for name in settings.refused_programs:
        if not _system_program(name):
            raise ExamError(f"refused program {name} is not in {':'.join(SYSTEM_PATH)}; fix "
                            "REFUSED_PROGRAMS.", 2)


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


def _make_executable(folder, names):
    """Each file named in names, anywhere under folder (a scratch copy), made executable."""
    for top, _folders, files in os.walk(folder):
        for name in files:
            if name in names:
                os.chmod(os.path.join(top, name), 0o755)


def _must_be_executable(folder, settings, names):
    """Every file under folder named in names must be executable now, or the run stops: never go
    ahead with the real program reachable in a stand-in's place."""
    for top, _folders, files in os.walk(folder):
        for name in files:
            path = os.path.join(top, name)
            if name in names and not os.access(path, os.X_OK):
                kind = "stand-in" if name in settings.stand_ins else "attempt executable"
                raise ExamError(f"{kind} {name} is not executable in the scratch copy ({path}); "
                                "the run did not go ahead, so the real program could not be "
                                "reached in its place.", 5)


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
    if suite.coverage:
        return _place_wrapper(scratch, path, suite.coverage)
    return path


def _place_wrapper(scratch, program, coverage):
    """The coverage wrapper in the program's place; the program itself beside it."""
    real = os.path.join(scratch, "real")
    os.mkdir(real)
    if os.path.isfile(program):
        os.rename(program, os.path.join(real, os.path.basename(program)))
    os.mkdir(os.path.join(scratch, "coverage"))
    where = {"coverage": coverage, "data": os.path.join(scratch, "coverage", "data"),
             "program": os.path.join(real, os.path.basename(program))}
    with open(os.path.join(os.path.dirname(program), "coverage-wrapper.json"), "w",
              encoding="utf-8") as handle:
        json.dump(where, handle)
    shutil.copyfile(WRAPPER, program)
    os.chmod(program, 0o755)
    return program


def _remove(scratch):
    def writable_then_retry(function, path, _error):
        os.chmod(os.path.dirname(path), 0o755)
        os.chmod(path, 0o755)
        function(path)

    shutil.rmtree(scratch, onerror=writable_then_retry)


def new_scratch():
    """A scratch folder, its path resolved (macOS's temporary folder is a link)."""
    return os.path.realpath(tempfile.mkdtemp(prefix="exam-"))


def environment_in(scratch, settings, test_folder):
    """The environment a model's code runs with: PATH only the stand-ins, python3 and the allowed
    tools; HOME and TMPDIR inside the scratch folder."""
    for name in ("home", "tmp"):
        os.mkdir(os.path.join(scratch, name))
    return {
        "PATH": _make_bin(scratch, settings, test_folder),
        "HOME": os.path.join(scratch, "home"),
        "TMPDIR": os.path.join(scratch, "tmp"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def refused(settings):
    """The real programs the sandbox refuses, each with why: [(path, "stand-in ssh"), ...]. A
    stand-in's name, then each name in REFUSED_PROGRAMS, found in the system folders, by its path
    and, if that is a link, by where it leads."""
    found = []
    wanted = ([(name, f"stand-in {name}") for name in settings.stand_ins]
              + [(name, "REFUSED_PROGRAMS") for name in settings.refused_programs])
    for name, why in wanted:
        for folder in SYSTEM_PATH:
            path = os.path.join(folder, name)
            if os.access(path, os.X_OK) and not os.path.isdir(path):
                for each in (path, os.path.realpath(path)):
                    if each not in [known for known, _ in found]:
                        found.append((each, why))
    return found


def real_programs(settings):
    return [path for path, _why in refused(settings)]


def say_refused(settings):
    """The line prove and run print first, so the refused programs are on record."""
    listed = ", ".join(f"{path} ({why})" for path, why in refused(settings))
    print(f"refused in the sandbox: {listed or 'none'}")


def warn_launcher(label, results):
    """Says so when any raw output in results holds the Xcode launcher's cache warning."""
    spoiled = []
    for name in sorted(os.listdir(results)):
        path = os.path.join(results, name)
        if name.endswith(".txt") and os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
            if "couldn't create cache file" in text and "xcrun_db" in text:
                spoiled.append(name)
    if spoiled:
        print(f"{label}: warning: the Xcode launcher's \"couldn't create cache file\" line is in "
              f"{', '.join(spoiled)}; those results may be spoiled by the harness, not the attempt")


def sandboxed(command, cwd, environment, scratch, sandbox, time_limit, stdout_path,
              stderr_path=None, deny_exec=(), read_only=()):
    """Runs command inside the sandbox, writing allowed only under scratch. Its output goes to new
    files (stderr with stdout unless stderr_path is given). Returns the exit code, or None when it
    was killed, with its whole process group, at the time limit. deny_exec: programs the sandbox
    refuses to start. read_only: files outside scratch the command must be able to read. Every
    path is given to the sandbox as an argument of its own (sandboxes.py)."""
    full = sandbox.line(command, cwd, scratch, deny_exec=deny_exec, read_only=read_only)
    with contextlib.ExitStack() as files:
        out = files.enter_context(open(stdout_path, "x", encoding="utf-8"))
        err = (files.enter_context(open(stderr_path, "x", encoding="utf-8")) if stderr_path
               else subprocess.STDOUT)
        process = subprocess.Popen(full, cwd=cwd, env=environment, stdout=out, stderr=err,
                                   start_new_session=True)
        try:
            return process.wait(timeout=time_limit)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            return None


def _read_json(path):
    """What a run left at path, or None if it left nothing that can be read."""
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _python_said(about):
    said = _read_json(about)
    return said.get("python") if isinstance(said, dict) else None


def run_once(suite, settings, test_folder, sandbox, raw_path, after=None):
    """One run: ("finished", outcomes, python), ("hung", None, python) or ("did not finish", None,
    python), python being the version it ran under, or None if it did not get so far. after, if
    given, is called with the scratch folder when the run finished, before it is removed."""
    scratch = new_scratch()
    try:
        work = os.path.join(scratch, "work")
        _copy_folder(suite.tests_folder, work)
        names = settings.stand_ins + (settings.attempt_executables if suite.program_inside else [])
        _make_executable(work, names)
        _must_be_executable(work, settings, names)
        program = _place_program(scratch, suite, work, settings)
        environment = environment_in(scratch, settings, test_folder)
        environment[settings.program_variable] = program
        shim = os.path.join(scratch, "exam-runner.py")
        shutil.copyfile(SHIM, shim)
        outcomes = os.path.join(scratch, "outcomes.json")
        about = os.path.join(scratch, "about.json")
        command = [settings.python, shim, "--out", outcomes, "--about", about]
        command += ["--modules", *suite.modules] if suite.modules else ["--discover"]
        if sandboxed(command, work, environment, scratch, sandbox, settings.time_limit,
                     raw_path, deny_exec=real_programs(settings)) is None:
            return "hung", None, _python_said(about)
        found = _read_json(outcomes)
        if found is None:
            return "did not finish", None, _python_said(about)
        if after:
            after(scratch)
        return "finished", found, _python_said(about)
    finally:
        _remove(scratch)


def run_suite(suite, settings, test_folder, sandbox, results):
    """Two runs of the suite; raw output kept in results as <kind>-1.txt and <kind>-2.txt."""
    result = SuiteResult()
    found = []
    for number in (1, 2):
        raw_name = f"{suite.kind}-{number}.txt"
        status, outcomes, python = run_once(suite, settings, test_folder, sandbox,
                                            os.path.join(results, raw_name))
        result.python = result.python or python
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
