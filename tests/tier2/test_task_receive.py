"""Tier 2: exam receive for a task on a tree: an attempt is the changed files only."""

import os

from conftest import fixed_now, make_arrival
from tasks import GOOD, JARS, make_task

from modelbenchtools.cli import main


def receive(folder, tmp_path, files, *flags):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, files)
    letters = sorted({name.split("/")[0] for name in files})
    return main(["receive", str(folder), *letters, "--from", str(arrival), "--sums", str(sums), *flags],
                now=fixed_now)


def test_changed_files_that_may_change_are_received(tmp_path, capsys):
    folder = make_task(tmp_path / "task")
    assert receive(folder, tmp_path, {"A/jam/spread.py": GOOD, "B/jam/spread.py": GOOD, "B/jam/extra.py": ""}) == 0
    assert capsys.readouterr().out == "A: received 1 files\nB: received 2 files\n"
    assert (folder / "attempts" / "A" / "jam" / "spread.py").read_text(encoding="utf-8") == GOOD
    assert os.path.exists(folder / "attempts" / "A.received.txt")


def test_an_attempt_that_brings_another_file_is_refused_and_the_others_go_ahead(tmp_path, capsys):
    folder = make_task(tmp_path / "task")
    assert receive(folder, tmp_path, {"A/jam/spread.py": GOOD, "A/tests/test_jars.py": JARS,
                                      "B/jam/spread.py": GOOD}) == 3
    out, err = capsys.readouterr()
    assert err == ("exam: A refused: A/tests/test_jars.py is not a file an answer may change (MAY_CHANGE: "
                   "jam/spread.py, jam/extra.py)\n")
    assert out == "B: received 1 files\n"
    assert sorted(os.listdir(folder / "attempts")) == ["B", "B.received.txt"]


def test_a_dry_run_refuses_the_same_and_copies_nothing(tmp_path, capsys):
    folder = make_task(tmp_path / "task")
    assert receive(folder, tmp_path, {"A/setup.py": "", "B/jam/spread.py": GOOD}, "--dry-run") == 3
    out, err = capsys.readouterr()
    assert "A refused: A/setup.py is not a file an answer may change" in err
    assert out == "B: would receive 1 files (dry run: nothing copied)\n"
    assert not (folder / "attempts").exists()


def test_no_letter_left_receives_nothing(tmp_path, capsys):
    folder = make_task(tmp_path / "task")
    assert receive(folder, tmp_path, {"A/setup.py": ""}) == 3
    assert capsys.readouterr().out == ""


def test_a_folder_to_receive_from_that_is_not_there_is_said(tmp_path, capsys):
    folder = make_task(tmp_path / "task")
    (tmp_path / "sums.txt").write_text("", encoding="utf-8")
    assert main(["receive", str(folder), "A", "--from", str(tmp_path / "none"), "--sums", str(tmp_path / "sums.txt")],
                now=fixed_now) == 2
    assert "no folder at" in capsys.readouterr().err


def test_a_letter_that_receive_itself_refuses_is_said_by_receive(tmp_path, capsys):
    folder = make_task(tmp_path / "task")
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/jam/spread.py": GOOD})
    os.symlink("spread.py", arrival / "A" / "jam" / "extra.py")
    assert main(["receive", str(folder), "A", "B", "--from", str(arrival), "--sums", str(sums)], now=fixed_now) == 3
    err = capsys.readouterr().err
    assert "A refused: A/jam/extra.py is a link" in err and "B refused: no folder B in" in err
