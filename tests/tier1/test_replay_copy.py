"""Tier 1: the copy a maker works in, and what it changed there (PLAN.md, "replay", step 2)."""

import hashlib
import os
import tempfile
from pathlib import Path

import pytest
from tasks import make_task, write


def copies():
    from modelbenchtools import replaycopy

    return replaycopy


@pytest.fixture
def task(tmp_path):
    from modelbenchtools.task import read_task

    folder = make_task(tmp_path / "jam", kept_back=True)
    write(folder, {"tree/__pycache__/a.pyc": "x", "tree/.venv/lib.py": "x", "tree/run-me": "#!/bin/sh\n"})
    os.chmod(folder / "tree" / "run-me", 0o555)
    os.symlink("run-me", folder / "tree" / "linked")
    os.symlink("tests", folder / "tree" / "more-tests")
    return read_task(str(folder))


def test_the_copy_is_the_tree_alone_may_be_written_and_is_gone_afterwards(task):
    with copies().fresh_copy(task) as copy:
        found = sorted(os.path.relpath(os.path.join(top, name), copy) for top, _folders, names in os.walk(copy) for name in names)
        assert found == ["jam/__init__.py", "jam/spread.py", "linked", "run-me", "tests/test_jars.py", "tests/test_slices.py"]
        assert os.readlink(os.path.join(copy, "linked")) == "run-me" and os.path.islink(os.path.join(copy, "more-tests"))
        assert os.stat(os.path.join(copy, "run-me")).st_mode & 0o777 == 0o755
        assert copy.startswith(os.path.realpath(tempfile.gettempdir()) + "/") and not copy.startswith(task.folder)
        os.chmod(os.path.join(copy, "jam"), 0o500)
    assert not os.path.exists(copy) and not os.path.exists(os.path.dirname(copy))


def test_the_copy_is_gone_after_a_failure_too(task):
    with pytest.raises(KeyError), copies().fresh_copy(task) as copy:
        raise KeyError
    assert not os.path.exists(os.path.dirname(copy))


def test_it_finds_what_is_new_changed_and_gone_and_passes_over_left_overs(task):
    with copies().fresh_copy(task) as copy:
        assert copies().changes(task.tree, copy) == ([], [])
        write(Path(copy), {"jam/spread.py": "x = 1\n", "jam/é new.py": "", "tests/test_jars.py": "",
                                                 "__pycache__/b.pyc": "y"})
        os.remove(os.path.join(copy, "tests", "test_slices.py"))
        os.remove(os.path.join(copy, "linked"))
        os.symlink("jam", os.path.join(copy, "linked"))
        assert copies().changes(task.tree, copy) == (["jam/spread.py", "jam/é new.py", "linked", "tests/test_jars.py"],
                                                     ["tests/test_slices.py"])


def test_a_file_written_again_as_it_was_is_no_change(task):
    with copies().fresh_copy(task) as copy:
        path = os.path.join(copy, "jam", "spread.py")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        os.remove(path)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        assert copies().changes(task.tree, copy) == ([], [])


def test_an_answer_is_put_in_place_whole_with_its_sums_over_one_that_was_cut(task, tmp_path):
    arrived = tmp_path / "arrived"
    write(arrived, {"D/old.py": "left by a run that was cut", "D.sums": "old"})
    with copies().fresh_copy(task) as copy:
        write(Path(copy), {"jam/spread.py": "x = 1\n", "jam/é new.py": ""})
        copies().put_in_place(copy, ["jam/spread.py", "jam/é new.py", "linked"], str(arrived), "D")
    assert sorted(str(path.relative_to(arrived)) for path in arrived.rglob("*") if path.is_file()) == [
        "D.sums", "D/jam/spread.py", "D/jam/é new.py"]
    sums = [hashlib.sha256(text).hexdigest() for text in (b"x = 1\n", b"")]
    assert (arrived / "D.sums").read_text(encoding="utf-8") == f"{sums[0]}  D/jam/spread.py\n{sums[1]}  D/jam/é new.py\n"


def test_what_git_keeps_in_a_coders_copy_is_no_change(task):
    with copies().fresh_copy(task) as copy:
        write(Path(copy), {".git/HEAD": "ref: refs/heads/main\n"})
        assert copies().changes(task.tree, copy) == ([], [])
