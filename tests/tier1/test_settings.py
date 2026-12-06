"""Tier 1: reading a test folder's exam.conf (PLAN.md, "exam", Settings)."""

import pytest

from modelbenchtools.errors import ExamError
from modelbenchtools.settings import read_settings

VALID = """\
# An invented test's settings
PROGRAM=greet
PROGRAM_VARIABLE=GREET
KEPT_BACK_TESTS=test_greet test_more
STAND_INS_FOLDER=stand-ins
STAND_INS=mailer
ATTEMPT_EXECUTABLES=helper fake-ssh
ALLOWED_TOOLS=sh cat
PYTHON=/usr/bin/python3
TOOLS_FOLDER=~/tools/bin
TIME_LIMIT=30
GIVEN_SUITE=
"""


def write(tmp_path, text):
    path = tmp_path / "exam.conf"
    path.write_text(text, encoding="utf-8")
    return path


def test_reads_every_setting_from_a_valid_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", "/home/someone")
    settings = read_settings(write(tmp_path, VALID))
    assert settings.program == "greet"
    assert settings.program_variable == "GREET"
    assert settings.kept_back_tests == ["test_greet", "test_more"]
    assert settings.stand_ins_folder == "stand-ins"
    assert settings.stand_ins == ["mailer"]
    assert settings.allowed_tools == ["sh", "cat"]
    assert settings.attempt_executables == ["helper", "fake-ssh"]
    assert settings.python == "/usr/bin/python3"
    assert settings.tools_folder == "/home/someone/tools/bin"
    assert settings.time_limit == 30
    assert settings.given_suite == ""


def test_refuses_a_missing_key_naming_it(tmp_path):
    text = VALID.replace("TIME_LIMIT=30\n", "")
    with pytest.raises(ExamError) as caught:
        read_settings(write(tmp_path, text))
    assert caught.value.code == 2
    assert "TIME_LIMIT" in caught.value.message
    assert "missing" in caught.value.message


def test_refuses_an_unknown_key_naming_it(tmp_path):
    with pytest.raises(ExamError) as caught:
        read_settings(write(tmp_path, VALID + "RETRIES=3\n"))
    assert caught.value.code == 2
    assert "unknown setting RETRIES" in caught.value.message


def test_takes_off_matching_quotes_and_keeps_an_equals_sign_in_a_value(tmp_path):
    text = VALID.replace('PYTHON=/usr/bin/python3', 'PYTHON="/opt/py 3.9/bin/python3"')
    text = text.replace("STAND_INS=mailer", "STAND_INS='mailer'")
    text = text.replace("GIVEN_SUITE=", "GIVEN_SUITE=suite=given")
    settings = read_settings(write(tmp_path, text))
    assert settings.python == "/opt/py 3.9/bin/python3"
    assert settings.stand_ins == ["mailer"]
    assert settings.given_suite == "suite=given"


@pytest.mark.parametrize(
    "old, new, words",
    [
        ("TIME_LIMIT=30", "TIME_LIMIT=soon", "TIME_LIMIT must be a whole number of seconds"),
        ("TIME_LIMIT=30", "TIME_LIMIT=0", "TIME_LIMIT must be a whole number of seconds"),
        ("PROGRAM=greet", "PROGRAM=bin/greet", "PROGRAM must be a file name"),
        ("PROGRAM=greet", "PROGRAM=", "PROGRAM must be a file name"),
        ("PROGRAM=greet", "PROGRAM=..", "PROGRAM must be a file name"),
        ("PYTHON=/usr/bin/python3", "PYTHON=python3", "PYTHON must be an absolute path"),
        ("PROGRAM_VARIABLE=GREET", "PROGRAM_VARIABLE=GR EET", "PROGRAM_VARIABLE must be"),
        ("KEPT_BACK_TESTS=test_greet test_more", "KEPT_BACK_TESTS=", "KEPT_BACK_TESTS must name"),
        ("KEPT_BACK_TESTS=test_greet test_more", "KEPT_BACK_TESTS=../x", "KEPT_BACK_TESTS must name"),
        ("STAND_INS_FOLDER=stand-ins", "STAND_INS_FOLDER=/tmp/s", "STAND_INS_FOLDER must be"),
        ("STAND_INS_FOLDER=stand-ins", "STAND_INS_FOLDER=../s", "STAND_INS_FOLDER must be"),
        ("GIVEN_SUITE=", "GIVEN_SUITE=../suite", "GIVEN_SUITE must be"),
        ("STAND_INS=mailer", "STAND_INS=bin/mailer", "STAND_INS must name"),
        ("ALLOWED_TOOLS=sh cat", "ALLOWED_TOOLS=/bin/sh", "ALLOWED_TOOLS must name"),
        ("ATTEMPT_EXECUTABLES=helper fake-ssh", "ATTEMPT_EXECUTABLES=bin/helper",
         "ATTEMPT_EXECUTABLES must name"),
        ("TIME_LIMIT=30", "TIME_LIMIT 30", "line 11 has no ="),
        ("TIME_LIMIT=30", "TIME_LIMIT=30\nTIME_LIMIT=40", "TIME_LIMIT is given twice"),
    ],
)
def test_refuses_a_bad_value_naming_the_setting(tmp_path, old, new, words):
    with pytest.raises(ExamError) as caught:
        read_settings(write(tmp_path, VALID.replace(old, new)))
    assert caught.value.code == 2
    assert words in caught.value.message


def test_a_missing_settings_file_is_a_plain_error(tmp_path):
    with pytest.raises(ExamError) as caught:
        read_settings(tmp_path / "exam.conf")
    assert caught.value.code == 2
    assert "no settings file" in caught.value.message


def test_a_settings_file_that_is_not_utf8_is_a_plain_error(tmp_path):
    path = tmp_path / "exam.conf"
    path.write_bytes(b"PROGRAM=gr\xffet\n")
    with pytest.raises(ExamError) as caught:
        read_settings(path)
    assert caught.value.code == 2
    assert "not UTF-8 text" in caught.value.message
