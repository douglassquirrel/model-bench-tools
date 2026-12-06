"""Tier 2: stand-ins stay executable in scratch copies, and the real programs they replace are never
run (PLAN.md, request 03)."""

import os
import stat

import pytest
from conftest import GREET, MAILER, fixed_now, receive_attempt, set_setting

from modelbenchtools.cli import main

# A test written the way model-bench's are: it links the stand-in that sits beside it into a folder
# of its own under the real program's name, and finds the program on a PATH with that folder first,
# then a "system" folder.
LINKS = """\
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SYSTEM = {system!r}


class Links(unittest.TestCase):
    def test_finds_the_stand_in_first(self):
        folder = tempfile.mkdtemp()
        os.symlink(os.path.join(HERE, "mailer"), os.path.join(folder, "mailer"))
        found = shutil.which("mailer", path=folder + ":" + SYSTEM)
        done = subprocess.run([found], capture_output=True, text=True)
        self.assertEqual(done.stdout, "sent\\n")
"""

REAL = "#!/bin/sh\necho ran >> \"${0%/*}/real-mailer-ran.log\"\necho REAL\n"


@pytest.fixture
def system(tmp_path):
    """An invented "real" mailer that leaves a mark when it runs."""
    folder = tmp_path / "system"
    folder.mkdir()
    (folder / "mailer").write_text(REAL)
    os.chmod(folder / "mailer", 0o755)
    return folder


def real_ran(system):
    return (system / "real-mailer-ran.log").exists()


def test_a_kept_back_stand_in_is_executable_in_the_copy_and_the_real_program_never_runs(
        set_test, sandbox, system, tmp_path, capsys):
    (set_test / "kept-back" / "mailer").write_text(MAILER)
    (set_test / "kept-back" / "test_links.py").write_text(LINKS.format(system=str(system)))
    set_setting(set_test, "KEPT_BACK_TESTS", "test_greet test_links")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert "A kept-back tests: 3 passed, 0 failed" in capsys.readouterr().out
    assert not real_ran(system)
    assert not os.access(set_test / "kept-back" / "mailer", os.X_OK)


def test_an_attempts_own_stand_in_works_and_the_received_copy_stays_without_execute_bits(
        set_test, sandbox, system, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {
        "greet": GREET, "mailer": MAILER, "test_links.py": LINKS.format(system=str(system))})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert "A own tests: 1 passed, 0 failed" in capsys.readouterr().out
    assert not real_ran(system)
    received = set_test / "attempts" / "A" / "mailer"
    assert stat.S_IMODE(os.stat(received).st_mode) == 0o444


CHECKS_HELPER = """\
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Helper(unittest.TestCase):
    def test_the_helper_is_executable(self):
        self.assertTrue(os.access(os.path.join(HERE, "helper"), os.X_OK))
"""


def test_attempt_executables_are_made_executable_in_the_copy_only(set_test, sandbox, tmp_path,
                                                                 capsys):
    set_setting(set_test, "ATTEMPT_EXECUTABLES", "helper")
    receive_attempt(main, set_test, tmp_path, "A", {
        "greet": GREET, "helper": "#!/bin/sh\n", "test_helper.py": CHECKS_HELPER})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert "A own tests: 1 passed, 0 failed" in capsys.readouterr().out
    assert stat.S_IMODE(os.stat(set_test / "attempts" / "A" / "helper").st_mode) == 0o444


def test_a_file_not_listed_is_not_made_executable(set_test, sandbox, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {
        "greet": GREET, "helper": "#!/bin/sh\n", "test_helper.py": CHECKS_HELPER})
    capsys.readouterr()
    main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox))
    assert "A own tests: 0 passed, 1 failed" in capsys.readouterr().out


def test_a_stand_in_that_cannot_be_made_executable_stops_the_run(set_test, sandbox, tmp_path,
                                                                capsys, monkeypatch):
    from modelbenchtools import suites

    (set_test / "kept-back" / "mailer").write_text(MAILER)
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    real_chmod = os.chmod

    def chmod_except_mailer(path, mode):
        if os.path.basename(path) != "mailer" or "/work/" not in str(path):
            real_chmod(path, mode)

    monkeypatch.setattr(suites.os, "chmod", chmod_except_mailer)
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 5
    err = capsys.readouterr().err
    assert "stand-in mailer is not executable in the scratch copy" in err
    assert "the run did not go ahead" in err


def test_an_attempt_executable_that_cannot_be_made_executable_stops_the_run(
        set_test, sandbox, tmp_path, capsys, monkeypatch):
    from modelbenchtools import suites

    set_setting(set_test, "ATTEMPT_EXECUTABLES", "helper")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET, "helper": "#!/bin/sh\n"})
    real_chmod = os.chmod
    monkeypatch.setattr(suites.os, "chmod", lambda path, mode: None if os.path.basename(
        path) == "helper" else real_chmod(path, mode))
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 5
    assert "attempt executable helper is not executable in the scratch copy" in (
        capsys.readouterr().err)


def test_the_sandbox_is_told_to_refuse_the_real_program_each_stand_in_replaces(
        set_test, sandbox, tmp_path):
    from conftest import sandbox_calls

    (set_test / "stand-ins" / "ssh").write_text("#!/bin/sh\necho stand-in ssh\n")
    set_setting(set_test, "STAND_INS", "mailer ssh")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox))
    for call in sandbox_calls(sandbox):
        profile = "\n".join(call[1:call.index("-D")])
        assert '(deny process-exec (literal (param "REAL_1")))' in profile
        assert "/usr/bin/ssh" not in profile
        assert "REAL_1=/usr/bin/ssh" in call
        assert not any(part.startswith("REAL_") and "mailer" in part for part in call)


def test_refuses_a_refused_program_that_is_not_on_the_system(set_test, sandbox, capsys):
    from conftest import sandbox_calls

    set_setting(set_test, "REFUSED_PROGRAMS", "no-such-program-anywhere")
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 2
    assert "refused program no-such-program-anywhere is not in" in capsys.readouterr().err
    assert sandbox_calls(sandbox) == []


def test_refused_programs_are_given_to_the_sandbox_and_named_once_before_running(
        set_test, sandbox, tmp_path, capsys):
    from conftest import sandbox_calls

    (set_test / "stand-ins" / "ssh").write_text("#!/bin/sh\necho stand-in ssh\n")
    set_setting(set_test, "STAND_INS", "mailer ssh")
    set_setting(set_test, "REFUSED_PROGRAMS", "ls")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": GREET})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    out = capsys.readouterr().out
    assert out.count("refused in the sandbox:") == 1
    assert out.startswith("refused in the sandbox: /usr/bin/ssh (stand-in ssh), /bin/ls "
                          "(REFUSED_PROGRAMS)\n")
    for call in sandbox_calls(sandbox):
        assert "REAL_1=/usr/bin/ssh" in call
        assert "REAL_2=/bin/ls" in call


def test_prove_names_the_refused_programs_too_and_none_when_there_are_none(set_test, sandbox,
                                                                          capsys):
    import json

    (set_test / "faults").mkdir()
    (set_test / "faults" / "throwaway.json").write_text(json.dumps({"faults": [
        {"number": 1, "replacements": [{"find": '"hello, "', "replace": '"hi, "'}]}]}))
    assert main(["prove", str(set_test)], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert capsys.readouterr().out.startswith("refused in the sandbox: none\n")
