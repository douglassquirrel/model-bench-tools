"""exam on-server: a verb run on a server, on a copy of what it needs, which is removed whatever happens (PLAN.md,
"exam on Linux in bubblewrap, and marked on a server", step 3). The server is reached only through server-tools'
server-copy and server-run; what runs there is the installed release's own exam."""

import contextlib
import fcntl
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile

from modelbenchtools.about import CODE, TOP, code_sum
from modelbenchtools.errors import ExamError
from modelbenchtools.faults import read_faults
from modelbenchtools.receive import Refused
from modelbenchtools.roundconf import RoundError, default_settings, read_machine
from modelbenchtools.run import find_proven, verify_received
from modelbenchtools.scratch import LEFT_BEHIND, copy_folder
from modelbenchtools.stopping import Stopped, running, stoppable, unstoppable

VERBS = ("prove", "run", "faults", "measure", "clean")

# Run on the server by sh, the copy's folder as $1; nothing is ever pasted into either text.
# START: notes its own process, so that it can be stopped, keeps exam's scratch folders in the copy, names the
# copy's folder (EXAM_ROUND, read by treerun), then
# becomes exam. TIDY: stops that process if it is still this copy's own, and opens folders a model's code may
# have closed, so that the copy can be removed; exit 3 when there is no such folder.
START = 'echo $$ > "$1/pid"; TMPDIR="$1/t"; EXAM_ROUND="$1"; export TMPDIR EXAM_ROUND; shift; exec "$@"'
TIDY = """\
[ -d "$1" ] || exit 3
if [ -f "$1/pid" ]; then
  p=$(cat "$1/pid"); n=0
  if ps -ww -o args= -p "$p" | grep -qF -e "$1"; then
    kill "$p"
    while kill -0 "$p" 2>/dev/null && [ "$n" -lt 50 ]; do sleep 0.1; n=$((n + 1)); done
  fi
fi
chmod -R u+rwX "$1"
"""


def changed_here(top=TOP, names=CODE):
    """The marking files of this checkout that are changed and not committed; None if git cannot say. git is
    told to take no lock, so that it writes nothing in the checkout."""
    try:
        done = subprocess.run(["git", "--no-optional-locks", "-C", top, "status", "--porcelain", "--no-renames",
                               "-z", "--", *names], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", check=False)
    except OSError:
        return None
    return [entry[3:] for entry in done.stdout.split("\0") if entry] if done.returncode == 0 else None


def another_release(there, install, names=CODE):
    """What to say when the marking code on the server is not this checkout's: which differs, and what to do. there: the
    sum of the server's, or None from a release that does not know this kind of folder."""
    changed = changed_here(names=names)
    said = "not known there: it is from before tasks on a tree" if there is None else str(there)[:12]
    if changed is None:
        advice = f"Whether this checkout has uncommitted changes could not be told (git status failed): {install}"
    elif changed:
        advice = (f"This checkout has uncommitted changes to its marking files ({', '.join(changed)}), which may "
                  f"be the cause: finish or undo them, and if it is still refused, {install}")
    else:
        advice = f"This checkout has no uncommitted change to its marking files: {install}"
    return ("the release of model-bench-tools there is not this checkout's (the sum of its marking code is "
            f"{said}, this checkout's {code_sum(names=names)[:12]}). {advice}")


def copy_settings(test_folder, target, name, python, tools_folder):
    """The settings file, naming the server's Python and checkers."""
    with open(os.path.join(test_folder, name), encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    here = {"PYTHON": python, "TOOLS_FOLDER": tools_folder}
    with open(os.path.join(target, name), "w", encoding="utf-8") as handle:
        for line in lines:
            key = line.partition("=")[0].strip()
            handle.write((f"{key}={here[key]}" if key in here else line) + "\n")


def copy_attempt(test_folder, target, letter):
    """An attempt and its sums, without the paths it came from on this machine."""
    copy_folder(os.path.join(test_folder, "attempts", letter), os.path.join(target, "attempts", letter))
    record = os.path.join("attempts", letter + ".received.txt")
    with open(os.path.join(test_folder, record), encoding="utf-8") as handle:
        first, _origin, _sums, *listed = handle.read().splitlines()
    with open(os.path.join(target, record), "w", encoding="utf-8") as handle:
        handle.write("\n".join([first, "from: elsewhere", "sums: elsewhere", *listed]) + "\n")


def fill(target, test_folder, verb, letters, settings, python, tools_folder):
    """The copy that is sent: what the verb needs, no more, with the server's Python and checkers."""
    def folder(name):
        if os.path.isdir(os.path.join(test_folder, name)):
            copy_folder(os.path.join(test_folder, name), os.path.join(target, name))

    def file(name):
        os.makedirs(os.path.dirname(os.path.join(target, name)), exist_ok=True)
        shutil.copyfile(os.path.join(test_folder, name), os.path.join(target, name))

    os.makedirs(os.path.join(target, "results"))
    copy_settings(test_folder, target, "exam.conf", python, tools_folder)
    folder("kept-back")
    folder(settings.stand_ins_folder)
    if verb == "prove":
        folder("throwaway")
        file("faults/throwaway.json")
    for letter in letters:
        copy_attempt(test_folder, target, letter)
        if verb == "faults":
            file(f"faults/{letter}.json")
    proof = find_proven(test_folder)[0] if verb == "run" else None
    if proof:
        file(proof)
    if verb == "run" and settings.given_suite:
        folder(settings.given_suite)
    if verb == "measure":
        for name in ("ruff.toml", ".ruff.toml"):
            if os.path.isfile(os.path.join(test_folder, name)):
                file(name)


def bring_in(came, test_folder):
    """Each result folder moved from came into the test folder's results, never over one there."""
    brought = []
    for name in sorted(os.listdir(came)):
        os.makedirs(os.path.join(test_folder, "results", name), exist_ok=True)
        for stamp in sorted(os.listdir(os.path.join(came, name))):
            number, final = 1, os.path.join("results", name, stamp)
            while os.path.lexists(os.path.join(test_folder, final)):
                number += 1
                final = os.path.join("results", name, f"{stamp}-{number}")
            shutil.move(os.path.join(came, name, stamp), os.path.join(test_folder, final))
            brought.append(final)
    return brought


def _size(folder):
    files = [os.path.join(top, name) for top, _folders, names in os.walk(folder) for name in names]
    return len(files), sum(os.lstat(path).st_size for path in files)


def _in_use(handle):
    """Whether the run that wrote this record still goes on: it holds the file locked as long as it lives."""
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    return False


class _Server:
    """This machine's settings, and server-tools' command lines for them."""

    def __init__(self, path, home):
        try:
            self.machine = read_machine(path or default_settings(home), home)
        except RoundError as error:
            raise ExamError(error.message, error.code) from None
        self.folder = self.machine.server_folder.rstrip("/")
        self.exam = f"{self.folder}/current/exam"
        for program in ("server-run", "server-copy"):
            if not os.access(os.path.join(self.machine.server_tools, program), os.X_OK):
                raise ExamError(
                    f"server-tools' {program} is not in {self.machine.server_tools}. exam on-server reaches a "
                    "server only through server-tools (https://github.com/douglassquirrel/server-tools): clone "
                    "it, and set SERVER_TOOLS in the settings file to the folder it is in.", 20)

    def _line(self, program, arguments, run_as=True):
        machine = self.machine
        line = [os.path.join(machine.server_tools, program), "--settings", machine.server_settings]
        if machine.server:
            line += ["--server", machine.server]
        if machine.run_as and run_as:
            line += ["--run-as", machine.run_as]
        return [*line, *arguments]

    def typed(self, program, *arguments):
        """The line as a person would type it, with these settings, this server and its account."""
        return shlex.join(self._line(program, arguments))

    def call(self, program, *arguments, each_line=None, run_as=True):
        """(exit code, standard output). Its own session, so that Ctrl-C here reaches it only as we say."""
        said = []
        with running(self._line(program, arguments, run_as), its_children_too=False, stdin=subprocess.DEVNULL,
                     stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace") as process:
            for line in process.stdout:
                said.append(line)
                if each_line:
                    each_line(line)
            return process.wait(), "".join(said)

    def refuse_if_not_reached(self, program, code):
        if code == (255 if program == "server-run" else 153):
            raise ExamError(f"the server cannot be reached ({program} exit {code}): it may be stopped, or its "
                            f"address in {self.machine.server_settings} out of date; exam never starts a "
                            "server.", 23)
        if code in (range(120, 126) if program == "server-run" else (150, 151, 152)):
            raise ExamError(f"server-tools refused the server or its settings ({program} exit {code}): see its "
                            f"message above, and check {self.machine.server_settings} and SERVER.", 22)

    def check(self, verb, kind):
        """The server asked what it is; refused, naming what was found, if it would mark differently."""
        machine = self.machine
        code, said = self.call("server-run", "--timeout", "120s", "--args", "python3", "-I", self.exam, "about",
                               f"--python={machine.server_python}",
                               f"--tools-folder={machine.checkers_folder}")
        self.refuse_if_not_reached("server-run", code)
        install = ("have this checkout installed there (server-tools' server-card install --who "
                   f"{os.path.basename(self.folder)} --checkout THIS-CHECKOUT)")
        try:
            found = json.loads(said) if code == 0 else None
            python, there = found["python"], found["checkers"]
            theirs = found["code"] if kind.sum_key == "code" else found.get(kind.sum_key)
        except (ValueError, KeyError, TypeError):
            raise ExamError(f"the exam installed on the server, {self.exam}, cannot say what the server is (exit "
                            f"{code}): see any message above, or {install}. Nothing was sent.", 25) from None
        problems = []
        if theirs != code_sum(names=kind.code):
            problems.append(another_release(theirs, install, kind.code))
        if python is None:
            problems.append("its Python could not be started inside the sandbox")
        elif not (python + ".").startswith(machine.python_said + "."):
            problems.append(f"its Python is {python}, not {machine.python_said} (PYTHON_SAID)")
        for name, wanted in kind.checkers(verb, machine.checkers_said).items():
            if there.get(name) != wanted:
                has = there.get(name, "not there") or "of a version it did not say"
                problems.append(f"{name} is {has}, not {wanted} (CHECKERS_SAID)")
        if problems:
            raise ExamError(f"the server is not as expected: {'; '.join(problems)}. Nothing was sent.", 25)
        print(f"marking on the server: Python {python}, {found['system']}", flush=True)

    def tidy(self, copy):
        return self.call("server-run", "--args", "sh", "-c", TIDY, "sh", copy)[0]

    def remove(self, copy):
        return self.call("server-copy", "--who", os.path.basename(self.folder), "rm", copy)[0]


class _Marking:
    """One verb run on the server on its own copy of the test folder."""

    def __init__(self, server, test_folder, copy):
        self.server, self.test_folder, self.copy = server, test_folder, copy
        self.record = os.path.join(test_folder, ".on-server", copy.rpartition("/")[2] + ".json")
        self.held, self.home = None, False

    def stopped(self, code):
        """What to say when we were asked to end."""
        return ExamError("stopped; the results were home already, so there is nothing to mark again" if self.home else
                         "stopped; nothing was brought home", code)

    def _copy(self, direction, *arguments):
        code, _said = self.server.call("server-copy", *arguments)
        if code:
            raise ExamError(f"the copy {direction} the server failed (server-copy exit {code}): see its message "
                            "above. Nothing was brought home; run it again.", 24)

    def send(self, local):
        os.makedirs(os.path.dirname(self.record), exist_ok=True)
        self.held = open(self.record, "w", encoding="utf-8")  # noqa: SIM115 (held, locked, until the run ends)
        fcntl.flock(self.held, fcntl.LOCK_EX)
        json.dump({"server": self.server.machine.server, "copy": self.copy}, self.held)
        self.held.flush()
        code, _said = self.server.call("server-run", "--args", "mkdir", "-m", "700", self.copy, self.copy + "/t")
        self.server.refuse_if_not_reached("server-run", code)
        if code:
            raise ExamError(f"the folder {self.copy} could not be made on the server (exit {code}): see the "
                            "message above.", 24)
        self._copy("to", "put", local, self.copy)

    def run(self, verb, letters):
        there = self.copy + "/test"

        def show(line):
            print(line.replace(there, self.test_folder), end="", flush=True)

        code, _said = self.server.call("server-run", "--args", "sh", "-c", START, "sh", self.copy, "python3",
                                       "-I", self.server.exam, verb, there, *letters, each_line=show)
        if code == 255:
            raise ExamError(f"the connection to the server was lost while {verb} was going on there; nothing was "
                            "brought home. Run it again.", 26)
        if code not in (0, 2, 3, 4, 5, 6, LEFT_BEHIND):
            raise ExamError(f"{verb} did not end properly on the server (exit {code}): see any message above; "
                            "nothing was brought home.", 26)
        return code

    def fetch(self, not_new):
        """The results brought home, but those named, which were sent from here."""
        with tempfile.TemporaryDirectory() as scratch:
            self._copy("from", "get", self.copy + "/test/results", scratch)
            for name in not_new:
                shutil.rmtree(os.path.join(scratch, "results", name))
            with unstoppable():
                bring_in(os.path.join(scratch, "results"), self.test_folder)
                self.home = True

    def forget(self):
        os.remove(self.record)
        with contextlib.suppress(OSError):
            os.rmdir(os.path.dirname(self.record))

    def clear(self, ended):
        """The copy removed; whether it is gone. ended: the run there ended by itself."""
        with unstoppable():
            tidied = not ended
            if tidied and self.server.tidy(self.copy) == 3:
                self.forget()
                return True
            code = self.server.remove(self.copy)
            if code and not tidied:
                self.server.tidy(self.copy)
                code = self.server.remove(self.copy)
            if code == 0:
                self.forget()
            return code == 0

    def still_there(self):
        return ExamError(f"THE COPY IS STILL ON THE SERVER, in {self.copy}: it could not be removed (see the "
                         "messages above). Once the server can be reached, run exam on-server clean "
                         f"{self.test_folder}", 27)


def _clear_earlier(server, test_folder):
    """What earlier runs left on the server removed; how many copies were gone already."""
    folder = os.path.join(test_folder, ".on-server")
    gone = 0
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        with open(os.path.join(folder, name), encoding="utf-8") as handle:
            in_use = _in_use(handle)
            try:
                left = json.load(handle)
            except ValueError:
                left = None
        if left is None:
            # Cut as it was written, which is before anything was made on the server.
            if not in_use:
                os.remove(os.path.join(folder, name))
                print(f"removed the record of a run that was cut before it sent anything ({name})", flush=True)
            continue
        if in_use:
            print(f"another run is still using {left['copy']}: left alone", flush=True)
            continue
        if left["server"] != server.machine.server:
            raise ExamError(f"an earlier run left {left['copy']} on the server {left['server'] or '(the default)'}"
                            f", and SERVER is now {server.machine.server or 'not set'}: run exam on-server clean "
                            "with a settings file (--settings) that names that server first.", 27)
        marking = _Marking(server, test_folder, left["copy"])
        code = server.tidy(left["copy"])
        if code == 3:
            marking.forget()
            gone += 1
            continue
        server.refuse_if_not_reached("server-run", code)
        if not marking.clear(ended=True):
            raise marking.still_there()
        print(f"removed what an earlier run left on the server ({left['copy']})", flush=True)
    return gone


def _check_here(test_folder, verb, letters, settings):
    """The letters that may be sent, after every check that needs no server."""
    if verb == "prove":
        throwaway = os.path.join(test_folder, "throwaway", settings.program)
        if not os.path.isfile(throwaway):
            raise ExamError(f"no throwaway program at {throwaway}; write it first.", 2)
        read_faults(os.path.join(test_folder, "faults", "throwaway.json"))
    good = []
    for letter in letters:
        if verb == "faults":
            read_faults(os.path.join(test_folder, "faults", letter + ".json"))
        try:
            verify_received(test_folder, letter)
            good.append(letter)
        except Refused as reason:
            print(f"exam: {letter} refused: {reason}", file=sys.stderr)
    return good


class ProgramFolder:
    """A test folder for one program, as on_server sees it. sum_key, code: the sum in exam about that must be this
    checkout's, and the files it is over. taskserver.TaskFolder is the other kind."""

    sum_key, code = "code", CODE

    def __init__(self, test_folder, settings):
        self.test_folder, self.settings = test_folder, settings

    def check_here(self, verb, letters):
        return _check_here(self.test_folder, verb, letters, self.settings)

    def fill(self, target, verb, letters, python, tools_folder):
        fill(target, self.test_folder, verb, letters, self.settings, python, tools_folder)

    def checkers(self, verb, said):
        """Those of the checkers named in CHECKERS_SAID that verb runs."""
        return said if verb == "measure" else {}

    def not_new(self, verb):
        """The results that were sent, and so are not brought home again: the names of the proven tests."""
        return ("prove",) if verb == "run" and find_proven(self.test_folder)[0] else ()


def _say_where_it_is_heard(line):
    """On the standard output, or, if that takes no more, with the errors."""
    try:
        print(line, flush=True)
    except OSError:
        with contextlib.suppress(OSError):
            print(f"exam: {line}", file=sys.stderr, flush=True)


def _mark(server, test_folder, verb, letters, kind, copy, dry_run):
    machine = server.machine
    with tempfile.TemporaryDirectory() as scratch:
        local = os.path.join(scratch, "test")
        kind.fill(local, verb, letters, machine.server_python, machine.checkers_folder)
        if dry_run:
            files, size = _size(local)
            print(f"would copy {files} files, {size} bytes, to {copy} (mode 700), run "
                  f"{' '.join(['exam', verb, *letters])} there, bring its results home and remove the copy\n"
                  "nothing was sent (a dry run)")
            return 0
        marking = _Marking(server, test_folder, copy)
        failed, code, ended, gone = None, 0, False, None
        try:
            try:
                marking.send(local)
                code = marking.run(verb, letters)
                ended = True
                marking.fetch(kind.not_new(verb))
            except ExamError as error:
                failed = error
            except Stopped as stopped:
                failed = marking.stopped(stopped.code)
            except OSError as error:
                failed = ExamError(f"this machine failed ({error.filename or 'its output'}: {error.strerror}); nothing more was brought home. Run it "
                                   "again once that is mended.", 24)
            if failed:
                print(f"exam: {failed.message}", file=sys.stderr, flush=True)
        finally:
            # Whatever went wrong here, a full disk say, the kept-back tests do not stay there.
            try:
                gone = marking.clear(ended)
            except Stopped as stopped:
                # Asked to end while the copy was being removed, which was done first: with the copy goes its record.
                gone, failed = not os.path.lexists(marking.record), marking.stopped(stopped.code)
                print(f"exam: {failed.message}", file=sys.stderr, flush=True)
            if marking.held:
                marking.held.close()
        if not gone:
            raise marking.still_there()
        _say_where_it_is_heard(f"the copy on the server is removed ({copy})")
        return failed.code if failed else code


def on_server(test_folder, verb, letters, read_folder, settings_path, dry_run, home, rand):
    if verb in ("prove", "clean") and letters:
        raise ExamError(f"{verb} takes no LETTER.", 2)
    if verb in ("run", "faults", "measure") and not letters:
        raise ExamError(f"{verb} needs a LETTER or more.", 2)
    good = []
    if verb != "clean":
        kind = read_folder()
        good = kind.check_here(verb, letters)
        if letters and not good:
            return 3
    server = _Server(settings_path, home)
    with stoppable():
        try:
            if verb == "clean":
                if _clear_earlier(server, test_folder) or not os.path.isdir(
                        os.path.join(test_folder, ".on-server")):
                    print("nothing of an earlier run is left on the server")
                return 0
            if not dry_run:
                _clear_earlier(server, test_folder)
            server.check(verb, kind)
            copy = f"{server.folder}/rounds/x-{(rand or (lambda: secrets.randbits(32)))() & 0xFFFFFFFF:08x}"
            code = _mark(server, test_folder, verb, good, kind, copy, dry_run)
        except Stopped as stopped:
            raise ExamError("stopped; anything left on the server is on record, and removed by the next run or "
                            "by exam on-server clean", stopped.code) from None
    return code if code or good == letters else 3

