"""Tier 2: exam run inside the real /usr/bin/sandbox-exec with the Mac's /usr/bin/python3 (rule
L1). Nothing leaves the Mac: the socket test connects to 127.0.0.1. Skipped where either is not
there, so the suite still passes on any machine."""

import os

import pytest
from conftest import GREET, fixed_now, receive_attempt, set_setting

from modelbenchtools.cli import SANDBOX_EXEC, main

pytestmark = pytest.mark.skipif(
    not (os.access(SANDBOX_EXEC, os.X_OK) and os.access("/usr/bin/python3", os.X_OK)),
    reason="needs macOS's /usr/bin/sandbox-exec and /usr/bin/python3",
)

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
    set_setting(set_test, "PYTHON", "/usr/bin/python3")
    outside = tmp_path / "outside" / "probe.txt"
    outside.parent.mkdir()
    probes = PROBES.format(outside=str(outside))
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "test_probes.py": probes})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now) == 0
    out = capsys.readouterr().out
    assert "A kept-back tests: 2 passed, 0 failed, 0 errors, 0 skipped, 0 unsteady" in out
    assert "A own tests: 2 passed, 0 failed, 0 errors, 0 skipped, 0 unsteady" in out
    assert not outside.exists()
