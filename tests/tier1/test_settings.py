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
REFUSED_PROGRAMS=ls scp
ALLOWED_TOOLS=sh cat
PYTHON=/usr/bin/python3
TOOLS_FOLDER=~/tools/bin
TIME_LIMIT=30
GIVEN_SUITE=
EMPTY_MAY_PASS=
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
    assert settings.refused_programs == ["ls", "scp"]
    assert settings.python == "/usr/bin/python3"
    assert settings.tools_folder == "/home/someone/tools/bin"
    assert settings.time_limit == 30
    assert settings.given_suite == ""
    assert settings.empty_may_pass == []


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
        ("REFUSED_PROGRAMS=ls scp", "REFUSED_PROGRAMS=/usr/bin/ssh", "REFUSED_PROGRAMS must name"),
        ("REFUSED_PROGRAMS=ls scp", "REFUSED_PROGRAMS=ls sh",
         "sh is both in REFUSED_PROGRAMS and in ALLOWED_TOOLS"),
        ("ATTEMPT_EXECUTABLES=helper fake-ssh", "ATTEMPT_EXECUTABLES=bin/helper",
         "ATTEMPT_EXECUTABLES must name"),
        ("TIME_LIMIT=30", "TIME_LIMIT 30", "line 12 has no ="),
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


KEPT_BACK = """\
import unittest


class Greet(unittest.TestCase):
    def test_greets(self):
        pass

    def test_never_mails(self):
        pass
"""


def with_kept_back(tmp_path, empty_may_pass):
    (tmp_path / "kept-back").mkdir()
    (tmp_path / "kept-back" / "test_greet.py").write_text(KEPT_BACK)
    return write(tmp_path, VALID.replace("EMPTY_MAY_PASS=", f"EMPTY_MAY_PASS={empty_may_pass}"))


def test_reads_the_tests_allowed_to_pass_on_the_empty_program(tmp_path):
    settings = read_settings(with_kept_back(tmp_path, "test_greet.Greet.test_never_mails"))
    assert settings.empty_may_pass == ["test_greet.Greet.test_never_mails"]


@pytest.mark.parametrize("name, words", [
    ("test_greet.Greet.test_missing", "test_greet.Greet.test_missing is not a kept-back test"),
    ("test_greet.Other.test_greets", "test_greet.Other.test_greets is not a kept-back test"),
    ("test_other.Greet.test_greets", "test_other is not in KEPT_BACK_TESTS"),
    ("test_greets", "EMPTY_MAY_PASS must name tests as module.Class.test"),
])
def test_refuses_a_name_that_is_not_a_kept_back_test(tmp_path, name, words):
    with pytest.raises(ExamError) as caught:
        read_settings(with_kept_back(tmp_path, name))
    assert caught.value.code == 2
    assert words in caught.value.message


def test_refuses_a_name_whose_module_file_is_missing_or_will_not_parse(tmp_path):
    path = with_kept_back(tmp_path, "test_more.More.test_x")
    with pytest.raises(ExamError) as caught:
        read_settings(path)
    assert "kept-back/test_more.py is not there" in caught.value.message
    (tmp_path / "kept-back" / "test_more.py").write_text("def broken(:\n")
    with pytest.raises(ExamError) as caught:
        read_settings(path)
    assert "kept-back/test_more.py does not parse" in caught.value.message


def test_reads_two_listed_tests_from_one_module(tmp_path):
    names = "test_greet.Greet.test_never_mails test_greet.Greet.test_greets"
    assert read_settings(with_kept_back(tmp_path, names)).empty_may_pass == names.split()
