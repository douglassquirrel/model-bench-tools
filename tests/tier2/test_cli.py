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
