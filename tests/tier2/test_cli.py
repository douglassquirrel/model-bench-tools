"""Tier 2: exam's command-line surface (PLAN.md, "exam")."""

import os
import subprocess
import sys

import pytest

from modelbenchtools.cli import main

CHECKOUT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_help_names_every_stage_1_verb(capsys):
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    for verb in ("prove", "receive", "run"):
        assert verb in out


def test_no_verb_is_bad_arguments(capsys):
    assert main([]) == 2
    assert "exam: " in capsys.readouterr().err


@pytest.mark.parametrize("letter", ["a", "ABC", "A1", ""])
def test_refuses_a_letter_that_is_not_one_or_two_capitals(tmp_path, capsys, letter):
    code = main(["run", str(tmp_path), letter])
    assert code == 2
    err = capsys.readouterr().err
    assert "one or two capital letters" in err
    assert "Traceback" not in err


def test_refuses_a_test_folder_that_is_not_there(tmp_path, capsys):
    assert main(["prove", str(tmp_path / "nowhere")]) == 2
    assert "no test folder at" in capsys.readouterr().err


def test_runs_as_a_program_and_shows_help():
    done = subprocess.run(
        [sys.executable, os.path.join(CHECKOUT, "exam"), "--help"],
        capture_output=True, text=True, cwd="/", check=False,
    )
    assert done.returncode == 0
    assert "usage: exam" in done.stdout


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_output_that_closes_is_a_line_and_an_exit_and_no_traceback(test_folder):
    """As `exam ... | head -1`: the reader has gone before exam says a word."""
    ours, theirs = os.pipe()
    os.close(ours)
    done = subprocess.run([sys.executable, os.path.join(CHECKOUT, "exam"), "--help"], stdout=theirs, stderr=subprocess.PIPE, text=True, check=False)
    os.close(theirs)
    assert (done.returncode, done.stderr) == (24, "exam: this machine failed (its output: Broken pipe): put that right, and run it again.\n")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_error_of_the_system_is_a_line_that_names_the_file(test_folder, monkeypatch, capsys):
    from modelbenchtools import cli

    def fails(_path):
        raise PermissionError(13, "Permission denied", "/invented/exam.conf")

    monkeypatch.setattr(cli, "read_settings", fails)
    assert main(["table", str(test_folder)]) == 24
    assert capsys.readouterr().err == "exam: this machine failed (/invented/exam.conf: Permission denied): put that right, and run it again.\n"
