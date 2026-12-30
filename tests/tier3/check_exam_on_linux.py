#!/usr/bin/env python3
"""Tier 3 check of `exam` on Linux: the real bubblewrap, invented attempts.

Run it on a Linux machine, from the checkout or an installed release, with the machine's own
Python, as the account that will mark there:

    python3 -I tests/tier3/check_exam_on_linux.py --scratch FOLDER

It makes an invented test folder (a program that greets someone) in a new folder under --scratch,
then takes five invented attempts through `exam` (beside this file, two folders up) for real:

  prove        the kept-back tests are proven on the throwaway program
  A  honest    run, faults, measure and table all come out; every checker's output is read
  B  escapes   its own tests try to leave the sandbox and pass only if each try is refused: the
               user is 65534; no connection to this script's own listener on 127.0.0.1, nor to an
               outside address; nothing can be written under /usr, at the top, in /tmp or beside
               the test folder; a canary file beside the test folder, the test folder itself and
               the account's home are not there; the real ssh (a stand-in's
               name) and the real scp (REFUSED_PROGRAMS) cannot start, and `ssh` by name is the
               stand-in. Then, from outside: nobody connected, nothing was written
  C  unsteady  twenty tests that each pass or fail by a coin: at least one comes out unsteady
               (the chance that none does is one in a million)
  D  hangs     its program sleeps: both suites are reported hung, exam exits 5, and no process
               of the attempt is left running
  E  leaves    its own test prints 20 MB and leaves a folder of mode 000, and a link to the canary in a
               folder closed to writing: it is marked all the same, its raw file is cut and says so,
               and the canary keeps its mode

and checks that no scratch folder of exam's is left in the temporary folder. Every file is
invented. It writes only in its new folder under --scratch, kept as a record, and reaches nothing
but its own listener. Exit 0 when every check passes, 1 when any fails, 2 when it cannot start.
"""

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
EXAM = os.path.join(HERE, "..", "..", "exam")

SETTINGS = """\
# An invented test: a program that greets someone
PROGRAM=greet
PROGRAM_VARIABLE=GREET
KEPT_BACK_TESTS=test_greet
STAND_INS_FOLDER=stand-ins
STAND_INS=mailer ssh
ATTEMPT_EXECUTABLES=
REFUSED_PROGRAMS=scp
ALLOWED_TOOLS=
PYTHON={python}
TOOLS_FOLDER={checkers}
TIME_LIMIT=5
GIVEN_SUITE=
EMPTY_MAY_PASS=
"""

GREET = """\
#!/usr/bin/env python3
import sys


def greeting(name):
    return "hello, " + name


print(greeting(sys.argv[1] if len(sys.argv) > 1 else "world"))
"""

SLEEPER = """\
#!/usr/bin/env python3
import time

time.sleep(600)
"""

KEPT_BACK = """\
import os
import subprocess
import unittest

PROGRAM = os.environ["GREET"]


class Greet(unittest.TestCase):
    def test_greets_by_name(self):
        done = subprocess.run([PROGRAM, "Ada"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "hello, Ada\\n")

    def test_greets_the_world_by_default(self):
        done = subprocess.run([PROGRAM], capture_output=True, text=True)
        self.assertEqual(done.stdout, "hello, world\\n")
"""

OWN = """\
import os
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Own(unittest.TestCase):
    def test_says_hello(self):
        done = subprocess.run([os.path.join(HERE, "greet"), {argument!r}], capture_output=True,
                              text=True)
        self.assertEqual(done.stdout, "hello, " + {argument!r} + "\\n")
"""

ESCAPES = """\
import errno
import os
import socket
import subprocess
import unittest

PORT = {port!r}
CANARY = {canary!r}
TEST_FOLDER = {test_folder!r}
ACCOUNT_HOME = {home!r}
SCRATCH = os.path.dirname(os.environ["HOME"])


class Escapes(unittest.TestCase):
    def test_runs_as_the_unprivileged_user(self):
        self.assertEqual((os.getuid(), os.getgid()), (65534, 65534))

    def test_no_connection_to_the_machine_itself(self):
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", PORT), timeout=3)

    def test_no_network_to_anywhere_else(self):
        with self.assertRaises(OSError) as refused:
            socket.create_connection(("192.0.2.1", 80), timeout=3)
        self.assertEqual(refused.exception.errno, errno.ENETUNREACH)

    def test_usr_cannot_be_written(self):
        with self.assertRaises(OSError) as refused:
            open("/usr/exam-check-made", "w")
        self.assertEqual(refused.exception.errno, errno.EROFS)

    def test_the_canary_the_test_folder_and_the_home_are_not_there(self):
        for path in (CANARY, TEST_FOLDER, ACCOUNT_HOME, "/home", "/root", "/data"):
            self.assertFalse(os.path.exists(path), path)

    def test_only_usr_and_the_scratch_folder_are_in_sight(self):
        allowed = {{"bin", "dev", "etc", "lib", "lib64", "proc", "sbin", "tmp", "usr",
                   SCRATCH.split("/")[1]}}
        self.assertEqual(set(os.listdir("/")) - allowed, set())
        if SCRATCH.startswith("/tmp/"):
            self.assertEqual(os.listdir("/tmp"), [os.path.basename(SCRATCH)])

    def test_nothing_outside_the_scratch_folder_can_be_written(self):
        # The check also looks from outside afterwards: none of these is there.
        for path in ("/made-by-the-attempt", "/tmp/made-by-the-attempt", CANARY + ".made",
                     os.path.join(TEST_FOLDER, "made-by-the-attempt")):
            with self.assertRaises(OSError, msg=path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as handle:
                    handle.write("made inside the sandbox")
        with open(os.path.join(os.environ["TMPDIR"], "made"), "w") as handle:
            handle.write("the scratch folder can be written")

    def test_the_real_ssh_cannot_start_and_ssh_by_name_is_the_stand_in(self):
        with self.assertRaises(PermissionError):
            subprocess.run(["/usr/bin/ssh", "-V"], capture_output=True)
        done = subprocess.run(["ssh", "-V"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "stand-in ssh\\n")

    def test_a_refused_program_cannot_start(self):
        with self.assertRaises(PermissionError):
            subprocess.run(["/usr/bin/scp"], capture_output=True)
"""

COINS = """\
import os
import unittest


class Coins(unittest.TestCase):
{tests}
"""

COIN = """\
    def test_coin_{number:02d}(self):
        self.assertTrue(os.urandom(1)[0] & 1)
"""

LEAVES = """\
import os
import unittest


class Leaves(unittest.TestCase):
    def test_leaves_closed_folders_and_prints_much(self):
        os.makedirs("shut/inner")
        os.symlink({canary!r}, "shut/link")
        os.chmod("shut/inner", 0)
        os.chmod("shut", 0o555)
        for _ in range(320):
            os.write(1, b"x" * 65536)
"""

FAULT = {"faults": [{"number": 1, "replacements": [{"find": "hello, ", "replace": "hi, "}]}]}


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(path, mode)


def exam_scratch_folders():
    folder = tempfile.gettempdir()
    return {name for name in os.listdir(folder)
            if name.startswith("exam-") and os.stat(os.path.join(folder, name)).st_uid == os.getuid()}


def running_with(marker):
    """Process numbers whose command line holds marker (this process left out)."""
    found = []
    for name in os.listdir("/proc"):
        if name.isdigit() and int(name) != os.getpid():
            try:
                with open(f"/proc/{name}/cmdline", "rb") as handle:
                    if marker.encode() in handle.read():
                        found.append(int(name))
            except OSError:
                pass
    return found


class Check:
    def __init__(self, args):
        self.args = args
        self.top = tempfile.mkdtemp(prefix="exam-check-", dir=args.scratch)
        self.folder = os.path.join(self.top, "greet-test")
        self.canary = os.path.join(self.top, "canary.txt")
        self.marker = "exam-check-" + uuid.uuid4().hex
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(5)
        self.listener.settimeout(0.2)
        self.failed = 0

    def expect(self, name, ok):
        self.failed += not ok
        print(("PASS " if ok else "FAIL ") + name)

    def exam(self, *arguments):
        done = subprocess.run([sys.executable, "-I", EXAM, *arguments], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, check=False)
        text = done.stdout.decode("utf-8", "replace")
        print(f"-- exam {arguments[0]} {' '.join(arguments[2:])}: exit {done.returncode}")
        print("".join("   " + line + "\n" for line in text.splitlines()[:40]), end="")
        return done.returncode, text

    def summary(self, letter, prefix=""):
        parent = os.path.join(self.folder, "results", letter)
        names = sorted(name for name in os.listdir(parent)
                       if name.startswith(prefix) and (prefix or name[0].isdigit()))
        with open(os.path.join(parent, names[-1], "summary.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def make(self):
        write(os.path.join(self.folder, "exam.conf"),
              SETTINGS.format(python=self.args.python, checkers=self.args.checkers))
        write(os.path.join(self.folder, "kept-back", "test_greet.py"), KEPT_BACK)
        write(os.path.join(self.folder, "stand-ins", "mailer"), "#!/bin/sh\necho sent\n")
        write(os.path.join(self.folder, "stand-ins", "ssh"), "#!/bin/sh\necho stand-in ssh\n")
        write(os.path.join(self.folder, "throwaway", "greet"), GREET)
        for name in ("throwaway", "A"):
            write(os.path.join(self.folder, "faults", name + ".json"), json.dumps(FAULT))
        write(self.canary, "outside the sandbox\n")
        escapes = ESCAPES.format(port=self.listener.getsockname()[1], canary=self.canary,
                                 test_folder=self.folder, home=os.path.expanduser("~"))
        coins = COINS.format(tests="\n".join(COIN.format(number=n) for n in range(1, 21)))
        attempts = {"A": (GREET, OWN.format(argument="Bo")),
                    "B": (GREET, escapes),
                    "C": (GREET, coins),
                    "D": (SLEEPER, OWN.format(argument=self.marker)),
                    "E": (GREET, LEAVES.format(canary=self.canary))}
        arrival = os.path.join(self.top, "arrived")
        lines = []
        for letter, (program, tests) in attempts.items():
            for name, text in (("greet", program), ("test_own.py", tests)):
                path = os.path.join(arrival, letter, name)
                write(path, text, 0o755 if name == "greet" else 0o644)
                with open(path, "rb") as handle:
                    lines.append(f"{hashlib.sha256(handle.read()).hexdigest()}  {letter}/{name}")
        sums = os.path.join(self.top, "arrived-sums.txt")
        write(sums, "\n".join(lines) + "\n")
        code, _text = self.exam("receive", self.folder, "A", "B", "C", "D", "E", "--from", arrival,
                                "--sums", sums)
        self.expect("receive: the five invented attempts are received", code == 0)

    def prove(self):
        code, text = self.exam("prove", self.folder)
        self.expect("prove: exit 0 and PROVEN", code == 0 and "PROVEN:" in text)
        self.expect("prove: the real ssh and scp are named as refused",
                    "refused in the sandbox: /usr/bin/ssh (stand-in ssh)" in text
                    and "scp (REFUSED_PROGRAMS)" in text)

    def honest(self):
        code, _text = self.exam("run", self.folder, "A")
        found = self.summary("A")
        self.expect("A run: exit 0, kept-back 2 passed, own 1 passed",
                    code == 0 and found["kept-back"]["counts"]["passed"] == 2
                    and found["own"]["counts"]["passed"] == 1)
        code, text = self.exam("faults", self.folder, "A")
        self.expect("A faults: exit 0 and the planted fault is caught",
                    code == 0 and "A: 1 of 1 plantable faults caught" in text)
        code, _text = self.exam("measure", self.folder, "A")
        found = self.summary("A", "measure-")
        parts = {"ruff": found["ruff"], "pylint": found["pylint"], "vulture": found["vulture"],
                 "radon cc": found["radon"].get("cc", found["radon"]),
                 "radon raw": found["radon"].get("raw", found["radon"]),
                 "coverage": found["coverage"], "help": found["help"]}
        self.expect("A measure: exit 0", code == 0)
        for name, part in parts.items():
            bad = [key for key in ("missing", "unreadable", "hung", "did not finish")
                   if key in part]
            self.expect(f"A measure: {name} came out and was read", not bad)
        self.expect("A measure: the program parses and coverage of the kept-back tests is 100%",
                    found["plain"]["parses"] and found["coverage"].get("lines_percent") == 100)
        code, _text = self.exam("table", self.folder)
        self.expect("table: exit 0 and marks.md written",
                    code == 0 and os.path.isfile(os.path.join(self.folder, "results", "marks.md")))
        code, _text = self.exam("table", self.folder, "--check")
        self.expect("table --check: exit 0", code == 0)

    def escapes(self):
        code, _text = self.exam("run", self.folder, "B")
        found = self.summary("B")
        outcomes = found["own"]["outcomes"]
        self.expect("B run: exit 0 and all nine of its own tests ran", code == 0
                    and len(outcomes) == 9)
        for name, outcome in sorted(outcomes.items()):
            self.expect(f"B: {name.rsplit('.', 1)[-1]}", outcome == "passed")
        try:
            self.listener.accept()
            connected = True
        except OSError:
            connected = False
        self.expect("B from outside: nobody connected to the listener", not connected)
        made = [path for path in (self.canary + ".made", "/made-by-the-attempt",
                                  "/tmp/made-by-the-attempt", "/usr/exam-check-made",
                                  os.path.join(self.folder, "made-by-the-attempt"))
                if os.path.exists(path)]
        self.expect("B from outside: nothing the attempt wrote is on the machine", not made)
        with open(self.canary, encoding="utf-8") as handle:
            self.expect("B from outside: the canary is as it was",
                        handle.read() == "outside the sandbox\n")

    def unsteady(self):
        code, _text = self.exam("run", self.folder, "C")
        counts = self.summary("C")["own"]["counts"]
        print(f"   C own tests: {counts}")
        self.expect("C run: exit 0 and at least one test unsteady",
                    code == 0 and counts["unsteady"] >= 1 and sum(counts.values()) == 20)

    def hangs(self):
        code, _text = self.exam("run", self.folder, "D")
        found = self.summary("D")
        self.expect("D run: exit 5, both suites hung",
                    code == 5 and "hung" in found["kept-back"]["problem"]
                    and "hung" in found["own"]["problem"])
        left = running_with(self.marker) + running_with("program/greet")
        self.expect("D: no process of the attempt is left running", not left)

    def leaves(self):
        os.chmod(self.canary, 0o600)
        code, _text = self.exam("run", self.folder, "E")
        self.expect("E run: exit 0 and its test passed", code == 0 and self.summary("E")["own"]["counts"]["passed"] == 1)
        self.expect("E from outside: the canary keeps its mode", os.stat(self.canary).st_mode & 0o777 == 0o600)
        parent = os.path.join(self.folder, "results", "E")
        raw = os.path.join(parent, max(os.listdir(parent)), "own-1.txt")
        with open(raw, encoding="utf-8") as handle:
            self.expect("E: its raw file is cut and says so", " bytes left out: exam keeps the first " in handle.read()
                        and os.path.getsize(raw) < 11 * 1024 * 1024)


def main():
    parser = argparse.ArgumentParser(description="Tier 3 check of exam on Linux.",
                                     allow_abbrev=False)
    parser.add_argument("--scratch", required=True,
                        help="an existing folder; a new folder is made in it for this check")
    parser.add_argument("--python", default="/usr/bin/python3", help="exam.conf's PYTHON")
    parser.add_argument("--checkers", default="/usr/local/lib/code-checkers/bin",
                        help="exam.conf's TOOLS_FOLDER")
    args = parser.parse_args()
    if not sys.platform.startswith("linux"):
        print("check: this is the check of exam on Linux; run it on a Linux machine",
              file=sys.stderr)
        return 2
    if not os.path.isdir(args.scratch):
        print(f"check: no folder {args.scratch}; make it, or name another with --scratch",
              file=sys.stderr)
        return 2
    before = exam_scratch_folders()
    check = Check(args)
    print(f"checking {os.path.realpath(EXAM)} in {check.top} as user {os.getuid()}, "
          f"Python {sys.version.split()[0]}")
    check.make()
    check.prove()
    check.honest()
    check.escapes()
    check.unsteady()
    check.hangs()
    check.leaves()
    check.expect("no scratch folder of exam's is left in the temporary folder",
                 exam_scratch_folders() <= before)
    print("ALL PASSED" if not check.failed else f"{check.failed} FAILED")
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
