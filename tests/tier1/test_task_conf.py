"""Tier 1: a task folder read and checked, nothing run (PLAN.md, "exam for a task on a tree, with pytest")."""

import os

import pytest
from tasks import JARS, make_task, set_key, write

from modelbenchtools.errors import ExamError


@pytest.fixture
def task(tmp_path):
    return make_task(tmp_path / "it's a \"task\" $HOME é", kept_back=True)


def read(folder):
    from modelbenchtools.task import read_task

    return read_task(str(folder))


def refusal(folder):
    with pytest.raises(ExamError) as caught:
        read(folder)
    assert caught.value.code == 2
    return caught.value.message


def test_a_task_is_read_whole(task):
    found = read(task)
    assert found.may_change == ["jam/spread.py", "jam/extra.py"]
    assert found.variables["JAM_LEVEL"] == "2"
    assert found.command == ["-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts="]
    assert found.given_tests == ["tests/test_jars.py"]
    assert found.kept_back_tests == ["tests/test_hidden.py"]
    assert found.time_limit == 30
    assert found.good == ["jam/spread.py"]


def test_test_names_may_be_quoted_to_hold_spaces(task):
    set_key(task, "GIVEN_TESTS", "'tests/test_jars.py::test_jars[100 g]' tests/test_slices.py")
    assert read(task).given_tests == ["tests/test_jars.py::test_jars[100 g]", "tests/test_slices.py"]


@pytest.mark.parametrize("key, value, words", [
    ("MAY_CHANGE", "", "MAY_CHANGE must name one or more files, by their paths in the tree"),
    ("MAY_CHANGE", "../jam/spread.py", "MAY_CHANGE must name one or more files, by their paths in the tree"),
    ("MAY_CHANGE", "/jam/spread.py", "MAY_CHANGE must name one or more files, by their paths in the tree"),
    ("MAY_CHANGE", "jam", "MAY_CHANGE names jam, which is a folder in the tree"),
    ("GIVEN_TESTS", "", "GIVEN_TESTS must name one or more tests"),
    ("GIVEN_TESTS", "-x", "GIVEN_TESTS must name test files by their paths in the tree, or single tests as FILE::TEST"),
    ("GIVEN_TESTS", "tests/test_none.py", "GIVEN_TESTS names tests/test_none.py, which is not in the tree"),
    ("KEPT_BACK_TESTS", "tests/test_none.py", "KEPT_BACK_TESTS names tests/test_none.py, which is not in kept-back"),
    ("GIVEN_TESTS", "'tests", "GIVEN_TESTS has a quote that is not closed"),
    ("TEST_COMMAND", "", "TEST_COMMAND must be NAME=value words, if any, then python3 with -m pytest"),
    ("TEST_COMMAND", "A=1 pytest -q", "TEST_COMMAND must be NAME=value words, if any, then python3 with -m pytest"),
    ("TEST_COMMAND", "python3 -m unittest", "TEST_COMMAND must be NAME=value words, if any, then python3 with -m pytest"),
    ("PYTHON", "python3", "PYTHON must be an absolute path, such as /usr/bin/python3"),
    ("TIME_LIMIT", "0", "TIME_LIMIT must be a whole number of seconds, at least 1"),
])
def test_a_bad_setting_is_refused(task, key, value, words):
    set_key(task, key, value)
    assert refusal(task) == f"{task}/task.conf: {words}; fix the settings file and run again."


def test_a_missing_and_an_unknown_setting_are_refused(task):
    conf = task / "task.conf"
    text = conf.read_text(encoding="utf-8")
    conf.write_text(text + "COLOUR=red\n", encoding="utf-8")
    assert "unknown setting COLOUR" in refusal(task)
    conf.write_text(text.replace("TIME_LIMIT=30\n", ""), encoding="utf-8")
    assert "missing setting TIME_LIMIT" in refusal(task)


def test_a_folder_with_both_kinds_of_settings_is_refused(task):
    (task / "exam.conf").write_text("", encoding="utf-8")
    assert "holds both an exam.conf and a task.conf" in refusal(task)


def test_a_tree_with_a_git_folder_is_refused(task):
    (task / "tree" / ".git").mkdir()
    assert "the tree holds a .git, whose history may hold the answer" in refusal(task)


def test_no_tree_and_no_good_change_are_refused(task):
    os.rename(task / "good", task / "better")
    assert "no good change in" in refusal(task)
    os.rename(task / "tree", task / "bush")
    assert "no tree in" in refusal(task)


def test_a_good_change_to_a_file_that_may_not_change_is_refused(task):
    write(task / "good", {"tests/test_jars.py": JARS})
    assert "the good change holds tests/test_jars.py, which is not in MAY_CHANGE" in refusal(task)


def test_a_file_that_may_change_must_not_lie_behind_a_link(task):
    os.symlink("jam", task / "tree" / "marmalade")
    set_key(task, "MAY_CHANGE", "jam/spread.py marmalade/spread.py")
    assert "MAY_CHANGE names marmalade/spread.py, but marmalade is a link in the tree" in refusal(task)


def test_a_kept_back_file_in_the_tree_is_refused(task):
    write(task / "tree", {"tests/test_hidden.py": "# seen\n"})
    assert ("the kept-back tests/test_hidden.py is in the tree, where a maker would see it: take it out of the tree"
            in refusal(task))


@pytest.mark.parametrize("name", ["test_label_is_trimmed", "Kept::test_deep"])
def test_a_single_kept_back_test_defined_in_the_trees_file_is_refused(task, name):
    text = JARS + "\n\nclass Kept:\n    def test_deep(self):\n        pass\n"
    write(task / "tree", {"tests/test_jars.py": text})
    write(task / "kept-back", {"tests/test_jars.py": text})
    set_key(task, "KEPT_BACK_TESTS", f"tests/test_jars.py::{name}")
    assert (f"the kept-back tests/test_jars.py::{name} is in the tree, where a maker would see it: take it out of "
            "the tree" in refusal(task))


def test_a_single_kept_back_test_cut_from_the_trees_file_is_taken(task):
    write(task / "kept-back", {"tests/test_jars.py": JARS + "\n\ndef test_more():\n    pass\n"})
    set_key(task, "KEPT_BACK_TESTS", "tests/test_jars.py::test_more")
    assert read(task).kept_back_tests == ["tests/test_jars.py::test_more"]


def test_the_sum_changes_with_the_task_and_not_with_the_machines_settings(task):
    from modelbenchtools.task import task_sum

    first = task_sum(read(task))
    set_key(task, "TOOLS_FOLDER", "/usr/local/bin")
    set_key(task, "PYTHON", "/usr/bin/python3")
    assert task_sum(read(task)) == first
    seen = {first}
    os.chmod(task / "tree" / "jam" / "spread.py", 0o755)
    seen.add(task_sum(read(task)))
    write(task / "kept-back", {"tests/test_hidden.py": "# changed\n"})
    seen.add(task_sum(read(task)))
    write(task / "good", {"jam/extra.py": "MORE = 1\n"})
    seen.add(task_sum(read(task)))
    os.symlink("spread.py", task / "tree" / "jam" / "old.py")
    seen.add(task_sum(read(task)))
    set_key(task, "TIME_LIMIT", "31")
    seen.add(task_sum(read(task)))
    assert len(seen) == 6


def test_a_settings_file_that_is_not_utf8_is_refused(task):
    (task / "task.conf").write_bytes(b"\xff\xfe")
    assert "the file is not UTF-8 text" in refusal(task)


def test_a_link_in_the_good_change_is_refused(task):
    os.symlink("spread.py", task / "good" / "jam" / "extra.py")
    assert "good/jam/extra.py is a link: good may hold only plain files and folders" in refusal(task)


def test_a_trees_test_file_that_is_not_python_defines_no_kept_back_test(task):
    write(task / "tree", {"tests/test_jars.py": "def test_more(:\n"})
    write(task / "kept-back", {"tests/test_jars.py": JARS + "\n\ndef test_more():\n    pass\n"})
    set_key(task, "KEPT_BACK_TESTS", "tests/test_jars.py::test_more")
    assert read(task).kept_back_tests == ["tests/test_jars.py::test_more"]
