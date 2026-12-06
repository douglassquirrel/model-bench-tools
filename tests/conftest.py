"""Shared fixtures: an invented test folder and invented attempts. Nothing here comes from
model-bench's test bank (CLAUDE.md, rule L1)."""

import hashlib
import os
from datetime import datetime, timezone

import pytest

SETTINGS = """\
# An invented test: a program that greets someone
PROGRAM=greet
PROGRAM_VARIABLE=GREET
KEPT_BACK_TESTS=test_greet
STAND_INS_FOLDER=stand-ins
STAND_INS=mailer
ALLOWED_TOOLS=
PYTHON={python}
TOOLS_FOLDER=/nowhere/bin
TIME_LIMIT={time_limit}
GIVEN_SUITE=
"""

FIXED_TIME = datetime(2026, 12, 6, 17, 30, 5, tzinfo=timezone.utc)


def fixed_now():
    return FIXED_TIME


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


@pytest.fixture
def test_folder(tmp_path):
    folder = tmp_path / "bench" / "greet-test"
    folder.mkdir(parents=True)
    (folder / "exam.conf").write_text(
        SETTINGS.format(python="/usr/bin/python3", time_limit=20), encoding="utf-8"
    )
    return folder


def make_arrival(root, files):
    """Write files ({"A/greet": "text"}) under root, and a sums list beside them."""
    root.mkdir(parents=True, exist_ok=True)
    lines = []
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.chmod(path, 0o755)
        lines.append(f"{sha256(path)}  {name}")
    sums = root.parent / (root.name + "-sums.txt")
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sums
