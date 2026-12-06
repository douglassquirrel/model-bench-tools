"""Tier 1: reading a SHA-256 list in shasum -a 256 form (PLAN.md, "exam receive")."""

import pytest

from modelbenchtools.errors import ExamError
from modelbenchtools.sums import read_sums

A = "a" * 64
B = "b" * 64


def write(tmp_path, text):
    path = tmp_path / "sums.txt"
    path.write_text(text, encoding="utf-8")
    return path


def test_reads_text_and_binary_forms_and_names_with_spaces(tmp_path):
    text = f"{A}  A/greet\n{B} *A/my tests/test greet.py\n\n"
    assert read_sums(write(tmp_path, text)) == {
        "A/greet": A,
        "A/my tests/test greet.py": B,
    }


def test_upper_case_sums_are_read_as_lower_case(tmp_path):
    assert read_sums(write(tmp_path, f"{A.upper()}  A/greet\n")) == {"A/greet": A}


@pytest.mark.parametrize(
    "line, words",
    [
        ("nonsense", "line 1 is not"),
        (f"{A[:-1]}  A/greet", "line 1 is not"),
        (f"{A}  /etc/passwd", "line 1 names a path outside"),
        (f"{A}  A/../B/greet", "line 1 names a path outside"),
        (f"{A}  A/greet\n{B}  A/greet", "A/greet is listed twice"),
    ],
)
def test_refuses_a_bad_line(tmp_path, line, words):
    with pytest.raises(ExamError) as caught:
        read_sums(write(tmp_path, line + "\n"))
    assert caught.value.code == 2
    assert words in caught.value.message


def test_a_missing_sums_file_is_a_plain_error(tmp_path):
    with pytest.raises(ExamError) as caught:
        read_sums(tmp_path / "nothing.txt")
    assert caught.value.code == 2
    assert "no sums file" in caught.value.message


def test_a_sums_file_that_is_not_utf8_is_a_plain_error(tmp_path):
    path = tmp_path / "sums.txt"
    path.write_bytes(b"\xff\n")
    with pytest.raises(ExamError) as caught:
        read_sums(path)
    assert caught.value.code == 2
    assert "not UTF-8 text" in caught.value.message
