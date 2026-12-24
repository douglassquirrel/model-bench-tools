"""An invented repository with a history, for replay task's tests (PLAN.md, "replay task"), as the stand-in for git
(tests/stubs/git-history/git) reads it. Nothing here comes from a real repository (CLAUDE.md, rule L1)."""

import hashlib
import os

from tasks import BEFORE, GOOD, SLICES


class Link(str):
    """A symbolic link, by where it leads."""


class Program(str):
    """An executable file, by its text."""


class Submodule(str):
    """Another repository's commit."""


class History:
    """path: the checkout. commit returns the commit's whole name."""

    def __init__(self, path):
        self.path, self.count = path, 0
        self.store = path / ".git" / "invented"
        for name in ("commits", "before", "trees", "blobs"):
            (self.store / name).mkdir(parents=True)

    def _blob(self, data):
        name = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        (self.store / "blobs" / name).write_bytes(b"%s blob %d\n" % (name.encode(), len(data)) + data + b"\n")
        return name

    def commit(self, files, after=()):
        self.count += 1
        commit = hashlib.sha1(b"commit %d" % self.count).hexdigest()
        lines = []
        for name, held in sorted(files.items()):
            mode = {Link: "120000", Program: "100755", Submodule: "160000"}.get(type(held), "100644")
            data = held if isinstance(held, bytes) else held.encode()
            if mode == "160000":
                lines.append(f"{mode} commit {held}\t{name}\0")
            else:
                lines.append(f"{mode} blob {self._blob(data)}\t{name}\0")
        (self.store / "trees" / commit).write_text("".join(lines), encoding="utf-8")
        for name in (commit, commit[:10]):
            (self.store / "commits" / (name + "^{commit}")).write_text(commit + "\n", encoding="utf-8")
        for earlier in (*after, commit):
            (self.store / "before" / f"{earlier}-{commit}").touch()
        return commit

    def calls(self):
        return (self.store / "calls.log").read_text(encoding="utf-8").splitlines()


# The tests as they were committed with the task: two of them are to be held back, one was wrong as asked.
JARS = '''\
"""Jars of jam."""

import math

import pytest

from jam import spread

LOT = 90_000


def _wanted(grams):
    return math.ceil(grams / 300)


@pytest.mark.parametrize("grams, wanted", [(100, 1), (500, 2)])
def test_jars(grams, wanted):
    assert spread.jars(grams) == wanted


@pytest.mark.parametrize("more", [0, 1])
@pytest.mark.parametrize("grams", [
    LOT,
    2 * LOT,
])
def test_a_lot_of_jam(grams, more):
    assert spread.jars(grams + more) == _wanted(grams + more)


def test_label_is_trimmed():
    assert spread.label(" fig ") == "jam: fig"


def test_jars_are_blue():
    assert spread.jars(1) == "blue"


def test_label_plain():
    assert spread.label("fig") == "jam: fig"


def test_no_jam_needs_no_jar():
    assert spread.jars(0) == 0
'''

# What a maker is to see of them.
SEEN = '''\
"""Jars of jam."""

import math

import pytest

from jam import spread

LOT = 90_000


def _wanted(grams):
    return math.ceil(grams / 300)


@pytest.mark.parametrize("grams, wanted", [(100, 1), (500, 2)])
def test_jars(grams, wanted):
    assert spread.jars(grams) == wanted


def test_label_is_trimmed():
    assert spread.label(" fig ") == "jam: fig"


def test_label_plain():
    assert spread.label("fig") == "jam: fig"
'''

ASKED = {"jam/__init__.py": "", "jam/spread.py": BEFORE, "jam/lids.py": "LIDS = 1\n", "README.md": "Jam.\r\nNo end",
         "tests/test_jars.py": JARS, "tests/test_slices.py": SLICES, "bin/jam": Program("#!/bin/sh\necho jam\n"),
         "latest": Link("jam/spread.py"), "picture.png": b"\x89PNG\r\n\x00\xff"}

DESCRIPTION = {
    "MAY_CHANGE": "jam/spread.py", "SHOWN": "tests/test_jars.py jam/__init__.py", "TASK_TEXT": "texts/jars.md",
    "GIVEN_TESTS": "tests/test_jars.py",
    "HOLD_BACK": "tests/test_jars.py::test_no_jam_needs_no_jar tests/test_jars.py::test_a_lot_of_jam",
    "LET_GO": "tests/test_jars.py::test_jars_are_blue",
}
COMMON = {"TEST_COMMAND": "JAM_LEVEL=2 python3 -B -m pytest -q -o addopts=", "PYTHON": "/usr/bin/python3",
          "TOOLS_FOLDER": "/usr/local/lib/code-checkers/bin", "TIME_LIMIT": "300", "LINE_LENGTH": "100"}


def write_values(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Invented\n" + "".join(f"{key}={value}\n" for key, value in values.items() if value is not None),
                    encoding="utf-8")
    return path


class Descriptions:
    """A folder with an awkward name that holds the jam repository, descriptions, common.conf and tasks/, the folder to make tasks in."""

    def __init__(self, folder, extra=None):
        self.folder, self.into = folder, folder / "replay" / "tasks"
        self.into.mkdir(parents=True)
        self.history = History(folder / "jam repo")
        first = self.history.commit({"README.md": "Jam.\n"})
        asked = {**ASKED, **(extra or {})}
        self.asked = self.history.commit(asked, after=[first])
        self.good = self.history.commit({**asked, "jam/spread.py": GOOD, "jam/lids.py": "LIDS = 2\n"}, after=[first, self.asked])
        write_values(folder / "common.conf", {"REPOSITORY": '"jam repo"', **COMMON})
        (folder / "texts").mkdir()
        (folder / "texts" / "jars.md").write_bytes(b"Add jars(grams) to jam/spread.py.\r\n")

    def describe(self, name="jam-jars", **changes):
        values = {"ASKED_AT": self.asked[:10], "GOOD_COMMIT": self.good, **DESCRIPTION, **changes}
        return write_values(self.folder / f"{name}.conf", values)

    def make(self, *names, flags=()):
        from modelbenchtools.replay import main

        return main(["task", *(str(self.folder / f"{name}.conf") for name in names or ["jam-jars"]),
                     "--common", str(self.folder / "common.conf"), "--into", str(self.into), *flags])

    def there(self):
        """What is in tasks/, whatever its name."""
        return sorted(os.listdir(self.into))
