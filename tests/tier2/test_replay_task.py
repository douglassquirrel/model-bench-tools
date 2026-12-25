"""Tier 2: replay task, which makes a replay's task folders from a repository's history (PLAN.md, "replay task"), against a stand-in
for git. The refusals of what would give the answer away come first."""

import hashlib
import os
import pathlib
import signal
import socket
import stat
import subprocess
import tempfile

import pytest
from conftest import STUBS
from histories import (
    ASKED,
    COMMON,
    DESCRIPTION,
    JARS,
    SEEN,
    Descriptions,
    Link,
    Program,
    Submodule,
    write_values,
)
from tasks import GOOD


@pytest.fixture(autouse=True)
def git(monkeypatch):
    monkeypatch.setenv("PATH", os.path.join(STUBS, "git-history") + os.pathsep + os.environ["PATH"])


@pytest.fixture
def jam(tmp_path):
    return described(tmp_path)


def described(tmp_path, extra=None, **changes):
    """The invented repository, extra files in it at ASKED_AT, and a description of the task jam-jars."""
    made = Descriptions(tmp_path / "it's \"tasks\" $HOME é", extra)
    made.describe(**changes)
    return made


def refused(jam, capsys, name="jam-jars", flags=()):
    """Why the one description was refused. Nothing may be left of it."""
    before = jam.there()
    assert jam.make(name, flags=flags) == 2
    out, err = capsys.readouterr()
    start = f"replay: {name}: refused: "
    assert err.startswith(start) and err.count("\n") == 1
    assert out == ("0 of 1 can be made, 1 refused (a dry run: nothing was written)\n" if flags else "0 of 1 made, 1 refused\n")
    assert jam.there() == before
    return err[len(start):-1]


def meanwhile(monkeypatch, how):
    """how(tree) happens as soon as the tree is written."""
    from modelbenchtools import replaytask

    real = replaytask.write_tree

    def then(tree, *arguments):
        real(tree, *arguments)
        how(pathlib.Path(tree))

    monkeypatch.setattr(replaytask, "write_tree", then)


def why_not(jam, tmp_path, how):
    """What the check of the tree, read back from the disk, says of one that how(tree) has changed."""
    from modelbenchtools import replaytask
    from modelbenchtools.errors import ExamError

    path = jam.folder / "jam-jars.conf"
    common = replaytask._values(str(jam.folder / "common.conf"))
    past = replaytask._look_up(replaytask._read_description(str(path), "jam-jars", common, "common.conf"))
    tree = tmp_path / "a tree"
    replaytask.write_tree(str(tree), past)
    replaytask._check_as_it_was(replaytask._on_disk(str(tree)), past)
    how(tree)
    with pytest.raises(ExamError) as caught:
        replaytask._check_as_it_was(replaytask._on_disk(str(tree)), past)
    return caught.value.message


# What would give the answer away.

def test_a_held_back_test_left_in_the_tree_is_refused_and_no_folder_is_there(tmp_path, capsys):
    jam = described(tmp_path, {"tests/test_copy.py": JARS})
    assert refused(jam, capsys) == (
        "test_a_lot_of_jam, a held-back test, is named in the tree, in tests/test_copy.py, where a maker would see it: hold back another "
        "test, or, if that file has a test of its own of that name, say so in SAME_NAME_ALLOWED.")


def test_the_right_answer_in_the_tree_is_refused(jam, tmp_path):
    assert why_not(jam, tmp_path, lambda tree: (tree / "jam" / "spread.py").write_text(GOOD, encoding="utf-8")) == (
        "jam/spread.py stands in the tree as it is at GOOD_COMMIT: a maker would be given the answer.")


@pytest.mark.parametrize("how, name", [
    (lambda tree: (tree / "jam" / "lids.py").write_text("LIDS = 2\n", encoding="utf-8"), "jam/lids.py"),
    (lambda tree: (tree / "notes.md").write_text("x", encoding="utf-8"), "notes.md"),
    (lambda tree: (tree / "picture.png").unlink(), "picture.png"),
    (lambda tree: (tree / "bin" / "jam").chmod(0o644), "bin/jam"),
    (lambda tree: ((tree / "latest").unlink(), (tree / "latest").symlink_to("README.md")), "latest"),
    (lambda tree: (tree / "tests" / "test_jars.py").write_text(SEEN + "\n", encoding="utf-8"), "tests/test_jars.py"),
], ids=["another version", "one too many", "one gone", "its mode", "its link", "a cut file"])
def test_a_tree_that_is_not_as_it_was_at_asked_at_is_refused(jam, tmp_path, how, name):
    assert why_not(jam, tmp_path, how) == f"{name} in the tree is not as it is at ASKED_AT, the cuts apart: the tree cannot be trusted."


@pytest.mark.parametrize("name, held", [
    ("README.md", "See test_no_jam_needs_no_jar.\n"),
    ("tests/test_other.py", "def test_other():\n    pass  # as test_no_jam_needs_no_jar\n"),
    ("docs/test_no_jam_needs_no_jar.txt", "x"),
    ("linked", Link("docs/test_no_jam_needs_no_jar")),
    ("data.bin", b"\0\xfftest_no_jam_needs_no_jar\0"),
])
def test_a_held_back_tests_name_anywhere_in_the_tree_is_refused(tmp_path, capsys, name, held):
    jam = described(tmp_path, {name: held})
    assert refused(jam, capsys).startswith(f"test_no_jam_needs_no_jar, a held-back test, is named in the tree, in {name}, where ")


def test_a_longer_name_that_holds_a_held_back_ones_is_another(tmp_path):
    assert described(tmp_path, {"notes.md": "test_no_jam_needs_no_jar_at_all, my_test_no_jam_needs_no_jar"}).make() == 0


def test_a_held_back_tests_name_in_the_tasks_text_is_refused(jam, capsys):
    text = jam.folder / "texts" / "jars.md"
    text.write_text("Make `test_a_lot_of_jam` pass.\n", encoding="utf-8")
    assert refused(jam, capsys) == f"{text} names a kept-back test (test_a_lot_of_jam), and makers are sent it: take that out."


def test_a_file_that_may_change_must_differ_between_the_commits(jam, capsys):
    jam.describe(MAY_CHANGE="jam/spread.py jam/__init__.py")
    assert refused(jam, capsys) == ("jam/__init__.py is the same at ASKED_AT and at GOOD_COMMIT, so the tree would hold the answer: take it out of "
                                    "MAY_CHANGE, or name another commit.")


@pytest.mark.parametrize("target", ["/etc/hosts", "../jam-lids", "jam/../../x", "docs/deep/../../..", "docs/a/b/c/../.."])
def test_a_link_that_leads_out_of_the_tree_is_refused(tmp_path, capsys, target):
    # The last one leads out by way of another link: docs/a/b/c is jam, so it does not read so.
    jam = described(tmp_path, {"out": Link(target), "docs/deep": Link("../jam"), "bin/up": Link("../docs/deep/.."),
                               "docs/a/b/c": Link("../../../jam")})
    assert refused(jam, capsys) == f"out is a link that leads out of the tree, to {target}: a maker would see what is there."


def test_a_git_folder_in_the_commit_is_refused(tmp_path, capsys):
    jam = described(tmp_path, {"old/.Git/config": "x"})
    assert refused(jam, capsys) == "old/.Git/config is in the repository at ASKED_AT: a .git may hold the answer in its history."


# What it makes.

def files(folder):
    return {str(path.relative_to(folder)): path.read_bytes() for path in sorted(folder.rglob("*"))
            if path.is_file() and not path.is_symlink()}


def test_it_makes_a_task_folder(jam):
    (jam.folder / "jam repo" / "untracked.txt").write_text("x", encoding="utf-8")
    assert jam.make() == 0
    assert jam.there() == ["jam-jars"]
    folder = jam.into / "jam-jars"
    assert sorted(path.name for path in folder.iterdir()) == ["good", "kept-back", "shown", "task.conf", "task.md", "tree"]
    whole = {name: held if isinstance(held, bytes) else held.encode() for name, held in ASKED.items() if not isinstance(held, Link)}
    assert files(folder / "tree") == {**whole, "tests/test_jars.py": SEEN.encode()}
    assert os.readlink(folder / "tree" / "latest") == "jam/spread.py"
    modes = {name: stat.S_IMODE(os.stat(folder / "tree" / name).st_mode) for name in ("bin/jam", "jam/spread.py", "tests/test_jars.py")}
    assert modes == {"bin/jam": 0o755, "jam/spread.py": 0o644, "tests/test_jars.py": 0o644}
    # The good commit changes jam/lids.py too.
    assert files(folder / "good") == {"jam/spread.py": GOOD.encode()}
    blue = 'def test_jars_are_blue():\n    assert spread.jars(1) == "blue"\n\n\n'
    assert files(folder / "kept-back") == {"tests/test_jars.py": JARS.replace(blue, "").encode()}
    assert (folder / "task.md").read_bytes() == b"Add jars(grams) to jam/spread.py.\r\n"
    assert (folder / "shown").read_text(encoding="utf-8") == "tests/test_jars.py\njam/__init__.py\n"
    assert (folder / "task.conf").read_text(encoding="utf-8") == (
        f"# Made by replay task: asked at {jam.asked}, the good change at {jam.good}\n"
        "MAY_CHANGE=jam/spread.py\n"
        "TEST_COMMAND=JAM_LEVEL=2 python3 -B -m pytest -q -o addopts=\n"
        "GIVEN_TESTS=tests/test_jars.py\n"
        f"KEPT_BACK_TESTS={DESCRIPTION['HOLD_BACK']}\n"
        "PYTHON=/usr/bin/python3\nTOOLS_FOLDER=/usr/local/lib/code-checkers/bin\nTIME_LIMIT=300\nLINE_LENGTH=100\n")


def test_it_says_each_file_it_cut_and_what_it_left(jam, capsys):
    assert jam.make() == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert out == (
        f"jam-jars: made, {jam.into}/jam-jars (asked at {jam.asked[:12]}, the good change at {jam.good[:12]})\n"
        "  tests/test_jars.py had 6 tests: 2 held back, 1 let go; a maker sees 3\n"
        "  tests/test_jars.py: named by nothing else there now, and left in: LOT, _wanted\n"
        "1 of 1 made\n")


def test_it_says_a_comment_left_right_above_a_cut_test(tmp_path, capsys):
    jam = described(tmp_path, {"tests/test_jars.py": JARS.replace("def test_no_jam", "# None at all\ndef test_no_jam")})
    assert jam.make() == 0
    line = JARS[:JARS.index("def test_no_jam")].count("\n") + 1
    assert (f"  tests/test_jars.py: a comment right above a test that was cut is left in (line {line} at ASKED_AT): see that it does "
            "not give the test away\n") in capsys.readouterr().out


def test_exam_and_replay_can_read_what_it_made(jam):
    from modelbenchtools.replayfolder import _check_tree
    from modelbenchtools.task import read_task

    jam.make()
    task = read_task(str(jam.into / "jam-jars"))
    assert task.kept_back_tests == DESCRIPTION["HOLD_BACK"].split()
    assert (task.time_limit, task.line_length, task.good) == (300, 100, ["jam/spread.py"])
    _check_tree(task)


def test_a_task_with_nothing_held_back_has_no_kept_back_folder(jam, capsys):
    jam.describe(HOLD_BACK="", LET_GO="", SHOWN="")
    assert jam.make() == 0
    folder = jam.into / "jam-jars"
    assert not (folder / "kept-back").exists()
    assert (folder / "shown").read_text(encoding="utf-8") == ""
    assert (folder / "tree" / "tests" / "test_jars.py").read_text(encoding="utf-8") == JARS
    assert capsys.readouterr().out.count("\n") == 2


def test_a_new_file_or_a_program_may_be_what_changes(jam):
    good = jam.history.commit({**ASKED, "jam/pots.py": "POTS = 1\n", "bin/jam": Program("#!/bin/sh\necho more jam\n")}, after=[jam.asked])
    jam.describe(GOOD_COMMIT=good, MAY_CHANGE="jam/pots.py bin/jam")
    assert jam.make() == 0
    folder = jam.into / "jam-jars"
    assert files(folder / "good") == {"bin/jam": b"#!/bin/sh\necho more jam\n", "jam/pots.py": b"POTS = 1\n"}
    assert os.access(folder / "good" / "bin" / "jam", os.X_OK)
    assert not (folder / "tree" / "jam" / "pots.py").exists()


def test_values_with_quotes_are_written_so_that_exam_reads_the_same(jam):
    from modelbenchtools.task import read_task

    jam.describe(GIVEN_TESTS="\"'tests/test_jars.py::test_jars[100-1]' 'tests/test_slices.py'\"")
    assert jam.make() == 0
    assert read_task(str(jam.into / "jam-jars")).given_tests == ["tests/test_jars.py::test_jars[100-1]", "tests/test_slices.py"]


SAME = {"tests/test_other.py": "def test_no_jam_needs_no_jar():\n    pass  # test_no_jam_needs_no_jar, again\n"}


def test_the_same_name_in_another_file_can_be_allowed(tmp_path, capsys):
    from modelbenchtools.replayfolder import _check_tree
    from modelbenchtools.task import read_task

    jam = described(tmp_path, SAME)
    assert "is named in the tree, in tests/test_other.py, where" in refused(jam, capsys)
    jam.describe(SAME_NAME_ALLOWED="tests/test_other.py::test_no_jam_needs_no_jar")
    assert jam.make() == 0
    assert "  allowed: tests/test_other.py has a test_no_jam_needs_no_jar of its own\n" in capsys.readouterr().out
    # replay takes it too.
    _check_tree(read_task(str(jam.into / "jam-jars")))


def test_a_name_is_allowed_in_the_file_named_alone(tmp_path, capsys):
    jam = described(tmp_path, {**SAME, "notes.md": "test_no_jam_needs_no_jar"},
                    SAME_NAME_ALLOWED="tests/test_other.py::test_no_jam_needs_no_jar")
    assert refused(jam, capsys).startswith("test_no_jam_needs_no_jar, a held-back test, is named in the tree, in notes.md, where ")


@pytest.mark.parametrize("value, said", [
    ("tests/test_slices.py::test_no_jam_needs_no_jar", "but the tree has no such file with a test of that name"),
    ("tests/test_gone.py::test_no_jam_needs_no_jar", "but the tree has no such file with a test of that name"),
    ("tests/test_slices.py::test_slices", "which is not FILE::TEST for a test in HOLD_BACK"),
    ("tests/test_slices.py", "which is not FILE::TEST for a test in HOLD_BACK"),
])
def test_only_a_held_back_name_that_another_file_has_can_be_allowed(jam, capsys, value, said):
    jam.describe(SAME_NAME_ALLOWED=value)
    assert refused(jam, capsys) == f"SAME_NAME_ALLOWED names {value}, {said}."


# What it refuses besides.

ONE_CASE = "tests/test_jars.py::test_jars[100-1]"


@pytest.mark.parametrize("changes, said", [
    ({"ASKED_AT": "0123456789"}, "ASKED_AT: no commit 0123456789 in {repo}."),
    ({"GOOD_COMMIT": "main"}, ("GOOD_COMMIT must be a commit's name, 7 or more of 0 to 9 and a to f, not main: a branch may say another commit "
                              "tomorrow.")),
    ({"MAY_CHANGE": "jam/gone.py"}, "MAY_CHANGE names jam/gone.py, which is not a plain file at GOOD_COMMIT."),
    ({"MAY_CHANGE": "latest"}, "MAY_CHANGE names latest, which is not a plain file at GOOD_COMMIT."),
    ({"MAY_CHANGE": ""}, "MAY_CHANGE names no file."),
    ({"MAY_CHANGE": "jam/spread.py jam/spread.py"}, "MAY_CHANGE names jam/spread.py twice."),
    ({"MAY_CHANGE": "'jam/spread.py"}, "MAY_CHANGE has a quote that is not closed."),
    ({"MAY_CHANGE": "tests/test_jars.py"}, "tests/test_jars.py is in MAY_CHANGE, and tests are to be cut from it: an answer would replace it whole."),
    ({"HOLD_BACK": "tests/test_gone.py::test_a"}, "HOLD_BACK names tests/test_gone.py, which is not a plain file at ASKED_AT."),
    ({"HOLD_BACK": "tests/test_jars.py::test_gone"}, ("tests/test_jars.py has no test test_gone: name it as pytest does, FILE::TEST or "
                                                    "FILE::CLASS::TEST.")),
    ({"HOLD_BACK": "tests/test_jars.py"}, "HOLD_BACK names tests/test_jars.py: name single tests, as FILE::TEST."),
    ({"HOLD_BACK": f"'{ONE_CASE}'"}, f"HOLD_BACK names {ONE_CASE}, one case of a test: only a whole test can be cut."),
    ({"HOLD_BACK": "tests/test_jars.py::test_jars tests/test_jars.py::test_jars"}, "HOLD_BACK names tests/test_jars.py::test_jars twice."),
    ({"LET_GO": "tests/test_jars.py::test_a_lot_of_jam"}, "tests/test_jars.py::test_a_lot_of_jam is in HOLD_BACK and in LET_GO."),
    ({"GIVEN_TESTS": "tests/test_jars.py::test_a_lot_of_jam"}, "tests/test_jars.py::test_a_lot_of_jam is in GIVEN_TESTS and in HOLD_BACK."),
    ({"GIVEN_TESTS": f"'{ONE_CASE}'", "LET_GO": "tests/test_jars.py::test_jars"}, f"{ONE_CASE} is in GIVEN_TESTS and in LET_GO."),
    ({"GIVEN_TESTS": "tests/test_jars.py::test_gone"}, "GIVEN_TESTS names tests/test_jars.py::test_gone, which is not there."),
    ({"GIVEN_TESTS": "tests/test_gone.py"}, "GIVEN_TESTS names tests/test_gone.py, which is not in the tree; fix the settings file and run again."),
    ({"SHOWN": "jam/gone.py"}, "SHOWN names jam/gone.py, which is not a plain file in the tree: fix it and run again."),
    ({"SHOWN": "jam/spread.py"}, "SHOWN names jam/spread.py, which the maker is shown in any case, since it may change it: fix it and run again."),
    ({"ASKED_AT": None}, "missing setting ASKED_AT."),
    ({"JAM": "1", "KEPT_BACK_TESTS": ""}, "unknown setting JAM, KEPT_BACK_TESTS."),
    ({"TIME_LIMIT": "9"}, "TIME_LIMIT is given here and in {common}: give it in one of them."),
    ({"TASK_TEXT": "texts/gone.md"}, "cannot read {folder}/texts/gone.md: No such file or directory."),
])
def test_each_thing_that_is_wrong_is_refused_by_name(jam, capsys, changes, said):
    jam.describe(**changes)
    assert refused(jam, capsys) == said.format(repo=jam.folder / "jam repo", common=jam.folder / "common.conf", folder=jam.folder)


def test_a_key_given_twice_in_one_file_is_refused(jam, capsys):
    path = jam.describe()
    path.write_text(path.read_text(encoding="utf-8") + "SHOWN=\n", encoding="utf-8")
    assert refused(jam, capsys) == f"{path}: SHOWN is given twice; fix the settings file and run again."


def test_asked_at_must_come_before_the_good_change(jam, capsys):
    jam.describe(ASKED_AT=jam.good, GOOD_COMMIT=jam.asked)
    assert refused(jam, capsys) == (f"ASKED_AT ({jam.good[:12]}) is not an ancestor of GOOD_COMMIT ({jam.asked[:12]}): the good change must be made "
                                    "on what the task was asked of.")


def test_a_folder_that_is_there_already_is_refused_and_not_touched(jam, capsys):
    assert jam.make() == 0
    capsys.readouterr()
    folder = jam.into / "jam-jars"
    write_values(folder / "results" / "mine", {})
    before = files(folder)
    for flags in ((), ("--dry-run",)):
        assert refused(jam, capsys, flags=flags) == f"{folder} is there already, and replay task never writes over one."
    assert files(folder) == before


def test_an_empty_folder_is_there_already_too(jam, capsys):
    (jam.into / "jam-jars").mkdir()
    assert refused(jam, capsys).endswith("is there already, and replay task never writes over one.")


def test_a_folder_that_comes_while_it_works_is_not_written_over(jam, capsys, monkeypatch):
    meanwhile(monkeypatch, lambda _tree: (jam.into / "jam-jars").mkdir())
    assert jam.make() == 2
    assert "is there already, and replay task never writes over one." in capsys.readouterr().err
    assert os.listdir(jam.into / "jam-jars") == [] and jam.there() == ["jam-jars"]


def test_a_submodule_is_refused(tmp_path, capsys):
    jam = described(tmp_path, {"other": Submodule("a" * 40)})
    assert refused(jam, capsys) == "other is another repository (a submodule) at ASKED_AT, which cannot be copied from this one."


def test_a_file_whose_contents_the_checkout_has_not_got_is_refused(jam, capsys):
    (jam.history.store / "blobs" / hashlib.sha1(b"blob 9\0LIDS = 1\n").hexdigest()).unlink()
    assert refused(jam, capsys) == f"{jam.folder}/jam repo has not got the contents of every file at that commit: is it a partial clone?"


def test_names_that_this_disk_cannot_keep_apart_are_refused(tmp_path, capsys):
    jam = described(tmp_path, {"jam/lids.py/more": "x"})
    assert refused(jam, capsys).startswith("jam/lids.py/more cannot be written beside the tree's other files (")


def test_a_repository_that_is_none_is_refused(jam, capsys):
    write_values(jam.folder / "common.conf", {"REPOSITORY": "~/gone", **COMMON})
    assert refused(jam, capsys) == f"no git repository at {os.path.expanduser('~/gone')} (REPOSITORY)."


def test_what_git_says_when_it_fails_is_passed_on(jam, capsys):
    (jam.history.store / "fails").write_text("error: a line before\nfatal: bad object 0123\n", encoding="utf-8")
    assert refused(jam, capsys) == f"git could not read {jam.folder}/jam repo (REPOSITORY): fatal: bad object 0123"


def test_a_machine_with_no_git_is_told_so(jam, capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert refused(jam, capsys) == "git could not be started: install it, or put it on PATH."


# Several at once, and the dry run.

def test_each_description_is_made_or_refused_by_itself(jam, capsys):
    jam.describe("jam-lids", HOLD_BACK="tests/test_jars.py::test_gone")
    jam.describe("jam-pots", LET_GO="")
    assert jam.make("jam-jars", "jam-lids", "jam-pots") == 2
    out, err = capsys.readouterr()
    assert jam.there() == ["jam-jars", "jam-pots"]
    assert err.startswith("replay: jam-lids: refused: tests/test_jars.py has no test test_gone: ") and err.count("\n") == 1
    assert [line.split(":")[0] for line in out.splitlines() if not line.startswith("  ")] == ["jam-jars", "jam-pots", "2 of 3 made, 1 refused"]


def test_a_description_that_cannot_be_read_does_not_stop_the_others(jam, capsys):
    (jam.folder / "bad.conf").write_bytes(b"\xff\xfe")
    assert jam.make("gone", "bad", "jam-jars") == 2
    out, err = capsys.readouterr()
    assert err.splitlines() == [f"replay: gone: refused: cannot read {jam.folder}/gone.conf: No such file or directory.",
                                f"replay: bad: refused: {jam.folder}/bad.conf is not UTF-8 text."]
    assert out.endswith("1 of 3 made, 2 refused\n") and jam.there() == ["jam-jars"]


def test_a_dry_run_makes_every_check_and_writes_nothing(jam, capsys, tmp_path, monkeypatch):
    spare = tmp_path / "spare"
    spare.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(spare))
    assert jam.make(flags=("--dry-run",)) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"jam-jars: can be made, {jam.into}/jam-jars (asked at ")
    assert out.endswith("\n1 of 1 can be made (a dry run: nothing was written)\n")
    assert jam.there() == [] and os.listdir(spare) == []
    jam.describe(LET_GO="tests/test_jars.py::test_gone")
    refused(jam, capsys, flags=("--dry-run",))
    assert os.listdir(spare) == []


def told(jam, capsys, *words):
    from modelbenchtools.replay import main

    assert main(["task", *map(str, words)]) == 2
    assert jam.there() == []
    return capsys.readouterr().err


def test_what_all_of_them_need_is_checked_before_any_is_made(jam, capsys, tmp_path):
    one, common = jam.folder / "jam-jars.conf", jam.folder / "common.conf"
    assert told(jam, capsys, one, "--common", common, "--into", tmp_path / "gone") == (
        f"replay: no folder at {tmp_path}/gone: make it first, or give another --into.\n")
    assert told(jam, capsys, one, "--common", tmp_path / "gone.conf", "--into", jam.into) == (
        f"replay: cannot read {tmp_path}/gone.conf: No such file or directory.\n")
    other = write_values(tmp_path / "jam-jars.txt", {})
    assert told(jam, capsys, one, other, "--common", common, "--into", jam.into) == (
        "replay: two descriptions are named jam-jars, and a task's folder has its description's name: rename one.\n")
    odd = write_values(tmp_path / "jam jars.conf", {})
    assert told(jam, capsys, odd, "--common", common, "--into", jam.into) == (
        f"replay: a task's folder has its description's name, and {odd} gives none that will do: use letters, digits, '.', '-' and "
        "'_', a letter or a digit first.\n")
    write_values(common, {**COMMON, "JAM": "1"})
    assert told(jam, capsys, one, "--common", common, "--into", jam.into) == f"replay: {common}: unknown setting JAM.\n"


def test_with_no_common_file_a_description_gives_everything(jam):
    from modelbenchtools.replay import main

    path = jam.describe(REPOSITORY=str(jam.folder / "jam repo"), **COMMON)
    assert main(["task", str(path), "--into", str(jam.into)]) == 0


def test_a_folder_inside_the_repository_is_refused(jam, capsys):
    jam.into = jam.folder / "jam repo" / "tasks"
    jam.into.mkdir()
    assert refused(jam, capsys) == f"--into {jam.into} is inside the repository {jam.folder}/jam repo, which is only read: give a folder outside it."


def test_a_shortened_flag_is_refused(jam, capsys):
    assert "unrecognized arguments: --dry" in told(jam, capsys, "a.conf", "--into", jam.into, "--dry")


def test_the_repository_is_only_read_and_nothing_reaches_the_network(jam, monkeypatch):
    monkeypatch.setattr(socket, "socket", None)
    monkeypatch.setenv("GIT_DIR", "/elsewhere")
    started, real = [], subprocess.Popen

    def recording(line, *arguments, **keywords):
        started.append(line[:3])
        return real(line, *arguments, **keywords)

    monkeypatch.setattr(subprocess, "Popen", recording)
    (jam.history.store / "note-env").touch()
    repo = jam.folder / "jam repo"
    before = {name: held for name, held in files(repo).items() if not name.endswith(".log")}
    assert jam.make() == 0
    assert {name: held for name, held in files(repo).items() if not name.endswith(".log")} == before
    assert started == [["git", "-C", str(repo)]] * 7
    assert sorted({call.split()[0] for call in jam.history.calls()}) == ["cat-file", "ls-tree", "merge-base", "rev-parse"]
    # Told to take no lock, to fetch nothing that a partial clone lacks, and to heed nobody's settings or replaced commits.
    assert (jam.history.store / "env.log").read_text(encoding="utf-8").splitlines() == [
        "GIT_ALLOW_PROTOCOL=", "GIT_CONFIG_GLOBAL=/dev/null", "GIT_CONFIG_NOSYSTEM=1", "GIT_NO_LAZY_FETCH=1", "GIT_NO_REPLACE_OBJECTS=1",
        "GIT_OPTIONAL_LOCKS=0"]


def test_nothing_a_maker_sees_names_a_test_that_was_cut(jam):
    assert jam.make() == 0
    folder = jam.into / "jam-jars"
    everything = b"".join([*files(folder / "tree").values(), (folder / "task.md").read_bytes(), (folder / "shown").read_bytes()])
    for word in (b"no_jam", b"a_lot_of", b"are_blue", b"jars.conf"):
        assert word not in everything


def test_stopped_half_way_it_leaves_nothing_of_that_task(jam, monkeypatch, capsys):
    meanwhile(monkeypatch, lambda _tree: os.kill(os.getpid(), signal.SIGTERM))
    assert jam.make() == 128 + signal.SIGTERM
    assert jam.there() == []
    assert capsys.readouterr().err == "replay: stopped; every task folder that is there is whole, and nothing is left of any other.\n"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_form_a_coder_is_asked_in_comes_from_the_description(jam, capsys):
    jam.describe(CODER_FORMAT="blocks")
    assert jam.make() == 0
    assert (jam.into / "jam-jars" / "coder-format").read_text(encoding="utf-8") == "blocks\n"
    jam.describe("jam-lids")
    assert jam.make("jam-lids") == 0
    assert not (jam.into / "jam-lids" / "coder-format").exists()
    capsys.readouterr()
    jam.describe("jam-pots", CODER_FORMAT="block")
    assert refused(jam, capsys, "jam-pots") == "CODER_FORMAT must hold one word, marks or blocks, and holds 'block'."
