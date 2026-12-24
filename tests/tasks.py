"""An invented task on an invented repository, for exam's tests of a task on a tree (PLAN.md, "exam for a task on
a tree, with pytest"). Nothing here comes from a real repository (CLAUDE.md, rule L1)."""

import os
import shlex
import sys

CONF = """\
# An invented task: jars of jam
MAY_CHANGE=jam/spread.py jam/extra.py
TEST_COMMAND={compiled}JAM_LEVEL=2 python3 -B -m pytest -q -p no:cacheprovider -o addopts=
GIVEN_TESTS=tests/test_jars.py
KEPT_BACK_TESTS={kept_back}
PYTHON={python}
TOOLS_FOLDER=/nowhere/bin
TIME_LIMIT=30
"""

# Apple's Python keeps its compiled files under HOME, which exam makes anew for each run: told where they are, a pytest
# starts in 0.2 s and not 0.75 s. Read only, since exam sets PYTHONDONTWRITEBYTECODE.
COMPILED = f"PYTHONPYCACHEPREFIX={shlex.quote(sys.pycache_prefix)} " if sys.pycache_prefix else ""

BEFORE = """\
def slices(loaves):
    return loaves * 10


def label(name):
    return "jam: " + name
"""

GOOD = """\
def slices(loaves):
    return loaves * 10


def label(name):
    return "jam: " + name.strip()


def jars(grams):
    return (grams + 299) // 300
"""

JARS = """\
import pytest

from jam import spread


@pytest.mark.parametrize("grams, wanted", [(100, 1), (500, 2)])
def test_jars(grams, wanted):
    assert spread.jars(grams) == wanted


def test_label_is_trimmed():
    assert spread.label(" fig ") == "jam: fig"


def test_label_plain():
    assert spread.label("fig") == "jam: fig"
"""

SLICES = """\
import os

from jam import spread


def test_slices():
    assert spread.slices(2) == 20


def test_the_commands_variable_is_set():
    assert os.environ["JAM_LEVEL"] == "2"
"""

HIDDEN = """\
from jam import spread


def test_no_jam_needs_no_jar():
    assert spread.jars(0) == 0
"""

TREE = {"jam/__init__.py": "", "jam/spread.py": BEFORE, "tests/test_jars.py": JARS,
        "tests/test_slices.py": SLICES}


def write(folder, files):
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def make_task(folder, kept_back=False, tree=None, good=GOOD, hidden=HIDDEN):
    """A task folder: the jam repository, its good change and, if asked for, one kept-back test."""
    folder.mkdir(parents=True)
    names = "tests/test_hidden.py" if kept_back else ""
    (folder / "task.conf").write_text(CONF.format(
        python=sys.executable, kept_back=names, compiled=COMPILED), encoding="utf-8")
    write(folder / "tree", {**TREE, **(tree or {})})
    write(folder / "good", {"jam/spread.py": good})
    if kept_back:
        write(folder / "kept-back", {"tests/test_hidden.py": hidden})
    return folder


def set_key(folder, key, value):
    path = folder / "task.conf"
    lines = [f"{key}={value}" if line.startswith(key + "=") else line
             for line in path.read_text(encoding="utf-8").splitlines()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# The same task for the stand-in for pytest (tests/stubs/pytest-said): the changed file says each test's outcome.
SAID_BEFORE = """\
suite() {
    failed 'tests/test_jars.py::test_jars[100-1]' 'tests/test_jars.py:8: no jars'
    failed 'tests/test_jars.py::test_jars[500-2]' 'tests/test_jars.py:8: no jars'
    failed tests/test_jars.py::test_label_is_trimmed
    passed tests/test_jars.py::test_label_plain tests/test_slices.py::test_slices
}
kept() {
    failed tests/test_hidden.py::test_no_jam_needs_no_jar
    failed tests/test_hidden.py::test_a_lot_of_jam
}
"""
SAID_GOOD = SAID_BEFORE.replace("failed", "passed").replace(" 'tests/test_jars.py:8: no jars'", "")


def make_said(folder, kept_back=False, good=SAID_GOOD, before=SAID_BEFORE):
    """make_task's folder, its tests run by the stand-in: for what exam does with outcomes, not pytest itself."""
    make_task(folder, kept_back=kept_back, good=good, tree={"jam/spread.py": before})
    set_key(folder, "PYTHON", os.path.join(os.path.dirname(os.path.abspath(__file__)), "stubs", "pytest-said"))
    return folder
