"""Tier 1: a folder a model's code wrote in is removed, and nothing outside it is touched (PLAN.md, "Request 147")."""

import os
import stat

import pytest

WAITING = pytest.mark.xfail(strict=True, reason="waiting for the code")


def remove(path):
    from modelbenchtools import scratch

    scratch.remove(str(path))


def mode(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


@pytest.fixture
def left(tmp_path):
    folder = tmp_path / "scratch"
    (folder / "work").mkdir(parents=True)
    return folder


@pytest.fixture
def outside(tmp_path):
    folder = tmp_path / "outside"
    folder.mkdir()
    (folder / "key.txt").write_text("invented\n")
    os.chmod(folder / "key.txt", 0o600)
    os.chmod(folder, 0o500)
    yield folder
    os.chmod(folder, 0o700)


@WAITING
@pytest.mark.parametrize("closed", [0o000, 0o500, 0o555])
def test_a_link_in_a_closed_folder_goes_and_what_it_leads_to_is_as_it_was(left, outside, closed):
    shut = left / "work" / "shut"
    shut.mkdir()
    (shut / "to-a-file").symlink_to(outside / "key.txt")
    (shut / "to-a-folder").symlink_to(outside)
    (shut / "to-nothing").symlink_to("/nowhere/at/all")
    os.chmod(shut, closed)
    remove(left)
    assert not os.path.lexists(left)
    assert (mode(outside / "key.txt"), mode(outside)) == (0o600, 0o500)
    assert (outside / "key.txt").read_text() == "invented\n"


@WAITING
def test_closed_folders_inside_one_another_go(left):
    inner = left / "work" / "one" / "two"
    inner.mkdir(parents=True)
    (inner / "kept.txt").write_text("x")
    for folder in (inner, inner.parent, left / "work"):
        os.chmod(folder, 0o000)
    remove(left)
    assert not os.path.lexists(left)


@WAITING
def test_the_scratch_folder_itself_may_have_been_closed(left):
    os.chmod(left, 0o000)
    remove(left)
    assert not os.path.lexists(left)


@WAITING
def test_a_file_that_has_another_name_outside_keeps_its_mode(left, outside):
    os.chmod(outside / "key.txt", 0o400)
    os.link(outside / "key.txt", left / "work" / "same-file")
    remove(left)
    assert not os.path.lexists(left)
    assert mode(outside / "key.txt") == 0o400


@WAITING
def test_a_file_or_a_link_alone_is_removed_and_not_what_it_leads_to(tmp_path, outside):
    (tmp_path / "a-file").write_text("x")
    (tmp_path / "a-link").symlink_to(outside)
    remove(tmp_path / "a-file")
    remove(tmp_path / "a-link")
    assert os.listdir(tmp_path) == ["outside"] and mode(outside) == 0o500
