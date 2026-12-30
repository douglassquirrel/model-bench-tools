"""Tier 1: a folder a model's code wrote in is removed, and nothing outside it is touched (PLAN.md, "Request 147")."""

import os
import signal
import stat

import pytest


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


def test_closed_folders_inside_one_another_go(left):
    inner = left / "work" / "one" / "two"
    inner.mkdir(parents=True)
    (inner / "kept.txt").write_text("x")
    for folder in (inner, inner.parent, left / "work"):
        os.chmod(folder, 0o000)
    remove(left)
    assert not os.path.lexists(left)


def test_the_scratch_folder_itself_may_have_been_closed(left):
    os.chmod(left, 0o000)
    remove(left)
    assert not os.path.lexists(left)


def test_a_file_that_has_another_name_outside_keeps_its_mode(left, outside):
    os.chmod(outside / "key.txt", 0o400)
    os.link(outside / "key.txt", left / "work" / "same-file")
    remove(left)
    assert not os.path.lexists(left)
    assert mode(outside / "key.txt") == 0o400


def test_a_file_or_a_link_alone_is_removed_and_not_what_it_leads_to(tmp_path, outside):
    (tmp_path / "a-file").write_text("x")
    (tmp_path / "a-link").symlink_to(outside)
    remove(tmp_path / "a-file")
    remove(tmp_path / "a-link")
    assert os.listdir(tmp_path) == ["outside"] and mode(outside) == 0o500


# --- a removal that fails costs no run (gardener on 856fb69, mend 1; improve 1) ---



@pytest.fixture
def kept_apart(tmp_path, monkeypatch):
    """Scratch folders made under tmp_path, the waits between tries not waited, and nothing remembered from another test."""
    import tempfile

    from modelbenchtools import scratch

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(scratch, "_pause", lambda _seconds: None, raising=False)
    monkeypatch.setattr(scratch, "left", [], raising=False)
    return scratch


@pytest.mark.parametrize("error", [OSError(66, "Directory not empty"), RecursionError("too deep")])
def test_a_folder_that_will_not_go_is_said_and_remembered_and_what_was_done_in_it_stands(kept_apart, monkeypatch, capsys, error):
    def refuses(_path):
        raise error

    monkeypatch.setattr(kept_apart.shutil, "rmtree", refuses)
    with kept_apart.scratch_folder() as folder:
        done = "finished"
    assert done == "finished" and kept_apart.left == [folder] and os.path.isdir(folder)
    said = capsys.readouterr().err
    assert said.startswith(f"exam: a scratch folder could not be removed and is LEFT at {folder} (")
    assert "kept-back tests" in said and said.count("\n") == 1


def test_a_removal_is_tried_again_before_anything_is_said(kept_apart, monkeypatch, capsys):
    real, tries = kept_apart.shutil.rmtree, []

    def once(path):
        tries.append(path)
        if len(tries) == 1:
            raise OSError(66, "Directory not empty")
        real(path)

    monkeypatch.setattr(kept_apart.shutil, "rmtree", once)
    with kept_apart.scratch_folder() as folder:
        pass
    assert len(tries) == 2 and not os.path.lexists(folder) and kept_apart.left == []
    assert capsys.readouterr().err == ""


def test_an_error_inside_is_not_hidden_by_a_folder_that_will_not_go(kept_apart, monkeypatch):
    def refuses(_path):
        raise OSError(66, "Directory not empty")

    monkeypatch.setattr(kept_apart.shutil, "rmtree", refuses)
    with pytest.raises(KeyError), kept_apart.scratch_folder():
        raise KeyError("the run's own")


def test_a_folder_changed_for_a_link_after_the_look_opens_nothing(left, outside, monkeypatch):
    from modelbenchtools import scratch

    shut = left / "work" / "shut"
    shut.mkdir()
    os.chmod(shut, 0o500)
    real = os.lstat

    def swapped(path, *args, **kwargs):
        found = real(path, *args, **kwargs)
        if os.fspath(path) == str(shut) and stat.S_ISDIR(found.st_mode):  # os.path.islink would ask lstat, which is this
            os.chmod(shut, 0o700)
            os.rmdir(shut)
            os.symlink(outside, shut)
        return found

    monkeypatch.setattr(scratch.os, "lstat", swapped)
    scratch._open_folders(str(left))
    assert mode(outside) == 0o500


# --- what a run left is looked at before it is read (gardener on 856fb69, mend 2) ---

@pytest.fixture
def never_waits():
    """A read that would wait on a named pipe fails the test, and does not hold it."""
    def held(_number, _frame):
        raise AssertionError("held by a named pipe")

    before = signal.signal(signal.SIGALRM, held)
    signal.setitimer(signal.ITIMER_REAL, 2)
    yield
    signal.setitimer(signal.ITIMER_REAL, 0)
    signal.signal(signal.SIGALRM, before)


def not_to_be_read(folder, what):
    """A path in folder that is no ordinary file we should read."""
    path = folder / "left"
    if what == "pipe":
        os.mkfifo(path)
    elif what == "link":
        (folder / "other").write_text('{"python": "3"}')
        path.symlink_to(folder / "other")
    elif what == "folder":
        path.mkdir()
    elif what == "closed":
        path.write_text("{}")
        os.chmod(path, 0)
    return str(path)


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("what", ["pipe", "link", "folder", "closed", "nothing"])
def test_only_an_ordinary_file_is_read(tmp_path, never_waits, what):
    from modelbenchtools.scratch import read_left

    assert read_left(not_to_be_read(tmp_path, what)) is None


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_file_over_the_bound_is_not_read(tmp_path, monkeypatch):
    from modelbenchtools import scratch

    monkeypatch.setattr(scratch, "MOST_READ", 10)
    (tmp_path / "ten").write_bytes(b"0123456789")
    (tmp_path / "more").write_bytes(b"0123456789x")
    assert scratch.read_left(str(tmp_path / "ten")) == b"0123456789"
    assert scratch.read_left(str(tmp_path / "more")) is None


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("what", ["pipe", "link"])
def test_the_files_a_run_leaves_are_not_read_through_a_link_or_a_pipe(tmp_path, never_waits, what):
    from modelbenchtools import suites, treerun

    path = not_to_be_read(tmp_path, what)
    assert suites._read_json(path) is None
    assert treerun._records(path) == []
