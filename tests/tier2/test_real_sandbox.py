"""Tier 2: exam run inside the real /usr/bin/sandbox-exec with the Python behind Apple's launcher (rule
L1). Nothing leaves the Mac: the socket test connects to 127.0.0.1. Skipped where either is not
there, so the suite still passes on any machine."""

import os

import pytest
from conftest import GREET, fixed_now, receive_attempt, set_setting

from modelbenchtools.cli import main
from modelbenchtools.sandboxes import SANDBOX_EXEC

# The interpreter behind Apple's launcher (exam refuses /usr/bin/python3 itself: request 06).
_BEHIND = os.path.join(os.path.realpath("/var/db/xcode_select_link"), "usr", "bin", "python3")
REAL_PYTHON = _BEHIND if os.access(_BEHIND, os.X_OK) else None

pytestmark = [pytest.mark.slow, pytest.mark.skipif(
    not (os.access(SANDBOX_EXEC, os.X_OK) and REAL_PYTHON),
    reason="needs macOS's /usr/bin/sandbox-exec and the Python behind the Xcode launcher",
)]

PROBES = """\
import socket
import unittest

OUTSIDE = {outside!r}


class Probes(unittest.TestCase):
    def test_a_socket_is_refused(self):
        with socket.socket() as connection:
            with self.assertRaises(PermissionError):
                connection.connect(("127.0.0.1", 9))

    def test_writing_outside_the_scratch_folder_is_refused(self):
        with self.assertRaises(PermissionError):
            open(OUTSIDE, "w")
"""


def test_the_real_sandbox_denies_network_and_outside_writes_and_runs_the_macs_python(
        set_test, tmp_path, capsys):
    set_setting(set_test, "PYTHON", REAL_PYTHON)
    outside = tmp_path / "outside" / "probe.txt"
    outside.parent.mkdir()
    probes = PROBES.format(outside=str(outside))
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_probes.py": probes})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=SANDBOX_EXEC) == 0
    out = capsys.readouterr().out
    assert "A kept-back tests: 2 passed, 0 failed, 0 errors, 0 skipped, 0 unsteady" in out
    assert "A own tests: 2 passed, 0 failed, 0 errors, 0 skipped, 0 unsteady" in out
    assert not outside.exists()


REAL_SSH = """\
import subprocess
import unittest


class RealProgram(unittest.TestCase):
    def test_the_real_program_a_stand_in_replaces_is_refused(self):
        with self.assertRaises(PermissionError):
            subprocess.run(["/usr/bin/ssh", "-V"], capture_output=True)

    def test_the_stand_in_of_that_name_still_runs(self):
        done = subprocess.run(["ssh"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "stand-in ssh\\n")
"""


@pytest.mark.skipif(not os.access("/usr/bin/ssh", os.X_OK), reason="needs /usr/bin/ssh to refuse")
def test_the_real_sandbox_refuses_the_real_program_a_stand_in_replaces(set_test, tmp_path,
                                                                      capsys):
    set_setting(set_test, "PYTHON", REAL_PYTHON)
    (set_test / "stand-ins" / "ssh").write_text("#!/bin/sh\necho stand-in ssh\n")
    set_setting(set_test, "STAND_INS", "mailer ssh")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_real.py": REAL_SSH})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=SANDBOX_EXEC) == 0
    assert "A own tests: 2 passed, 0 failed, 0 errors" in capsys.readouterr().out


LINKS_FAKE_SSH = """\
import os
import subprocess
import tempfile
import unittest


class RefusedByName(unittest.TestCase):
    def test_the_real_program_named_in_refused_programs_is_refused(self):
        with self.assertRaises(PermissionError):
            subprocess.run(["/usr/bin/ssh", "-V"], capture_output=True)

    def test_the_stand_in_runs_under_its_own_name_and_linked_as_ssh(self):
        folder = tempfile.mkdtemp()
        os.symlink(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake-ssh"),
                   os.path.join(folder, "ssh"))
        for command in (["fake-ssh"], [os.path.join(folder, "ssh")]):
            done = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(done.stdout, "stand-in ssh\\n")
"""


@pytest.mark.skipif(not os.access("/usr/bin/ssh", os.X_OK), reason="needs /usr/bin/ssh to refuse")
def test_the_real_sandbox_refuses_a_program_named_in_refused_programs(set_test, tmp_path, capsys):
    set_setting(set_test, "PYTHON", REAL_PYTHON)
    (set_test / "stand-ins" / "fake-ssh").write_text("#!/bin/sh\necho stand-in ssh\n")
    set_setting(set_test, "STAND_INS", "mailer fake-ssh")
    set_setting(set_test, "REFUSED_PROGRAMS", "ssh")
    receive_attempt(main, set_test, tmp_path, "A", {
        "greet": GREET, "fake-ssh": "#!/bin/sh\necho stand-in ssh\n",
        "test_refused.py": LINKS_FAKE_SSH})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=SANDBOX_EXEC) == 0
    out = capsys.readouterr().out
    assert "refused in the sandbox: /usr/bin/ssh (REFUSED_PROGRAMS)" in out
    assert "A own tests: 2 passed, 0 failed, 0 errors" in out


PYTHON_STAND_IN = "#!/usr/bin/env python3\nprint('stand-in output')\n"

QUIET = """\
import subprocess
import unittest


class Quiet(unittest.TestCase):
    def test_a_python_stand_in_says_nothing_on_stderr(self):
        done = subprocess.run(["mailer"], capture_output=True, text=True)
        self.assertEqual((done.stdout, done.stderr), ("stand-in output\\n", ""))
"""


def test_a_python_stand_in_inside_the_real_sandbox_writes_nothing_to_stderr(set_test, tmp_path,
                                                                            capsys):
    set_setting(set_test, "PYTHON", REAL_PYTHON)
    (set_test / "stand-ins" / "mailer").write_text(PYTHON_STAND_IN)
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_quiet.py": QUIET})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=SANDBOX_EXEC) == 0
    out = capsys.readouterr().out
    assert "A own tests: 1 passed, 0 failed" in out
    assert "warning" not in out
