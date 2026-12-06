"""Tier 2: exam receive (PLAN.md, "exam receive")."""

import os
import stat
from pathlib import Path

from conftest import fixed_now, make_arrival, sha256

from modelbenchtools.cli import main

GREET = "#!/usr/bin/env python3\nprint('hello')\n"
OWN_TEST = "import unittest\n"


def receive(test_folder, arrival, sums, *letters):
    return main(
        ["receive", str(test_folder), *letters, "--from", str(arrival), "--sums", str(sums)],
        now=fixed_now,
    )


def test_receives_a_letter_read_only_with_no_execute_bits_and_a_record(test_folder, tmp_path,
                                                                     capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET, "A/tests/test_greet.py": OWN_TEST})
    assert receive(test_folder, arrival, sums, "A") == 0
    copy = test_folder / "attempts" / "A"
    assert (copy / "greet").read_text() == GREET
    assert (copy / "tests" / "test_greet.py").read_text() == OWN_TEST
    for path in (copy / "greet", copy / "tests" / "test_greet.py"):
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o444
    for path in (copy, copy / "tests"):
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o555
    record = (test_folder / "attempts" / "A.received.txt").read_text()
    assert "received: 2026-12-06T17:30:05Z" in record
    assert f"from: {os.path.realpath(arrival)}" in record
    assert f"sums: {os.path.realpath(sums)}" in record
    assert f"{sha256(arrival / 'A' / 'greet')}  A/greet" in record
    assert "A: received 2 files" in capsys.readouterr().out


def snapshot(folder):
    """Every name, mode, time and content under folder, to show nothing changed."""
    seen = {}
    for top, folders, names in os.walk(folder):
        for name in folders + names:
            path = os.path.join(top, name)
            info = os.lstat(path)
            content = Path(path).read_bytes() if stat.S_ISREG(info.st_mode) else b""
            seen[os.path.relpath(path, folder)] = (info.st_mode, info.st_mtime_ns, content)
    return seen


def nothing_left_for(test_folder, letter):
    attempts = test_folder / "attempts"
    names = os.listdir(attempts) if attempts.exists() else []
    return not [name for name in names if letter in name]


def test_refuses_a_letter_whose_file_does_not_match_and_receives_the_others(test_folder,
                                                                           tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET, "B/greet": GREET})
    (arrival / "A" / "greet").write_text(GREET + "# changed\n")
    assert receive(test_folder, arrival, sums, "A", "B") == 3
    captured = capsys.readouterr()
    assert "A refused: A/greet does not match its sum" in captured.err
    assert "B: received 1 files" in captured.out
    assert nothing_left_for(test_folder, "A")
    assert (test_folder / "attempts" / "B" / "greet").exists()


def test_refuses_a_letter_with_a_file_not_in_the_list(test_folder, tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET})
    (arrival / "A" / "extra.py").write_text("x = 1\n")
    assert receive(test_folder, arrival, sums, "A") == 3
    assert "A refused: A/extra.py is not in the sums list" in capsys.readouterr().err
    assert nothing_left_for(test_folder, "A")


def test_refuses_a_letter_with_a_listed_file_missing(test_folder, tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET, "A/notes.txt": "n\n"})
    os.remove(arrival / "A" / "notes.txt")
    assert receive(test_folder, arrival, sums, "A") == 3
    assert "A refused: A/notes.txt is listed but did not arrive" in capsys.readouterr().err


def test_refuses_a_letter_with_no_folder(test_folder, tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET})
    assert receive(test_folder, arrival, sums, "C") == 3
    assert "C refused: no folder C in" in capsys.readouterr().err
    assert nothing_left_for(test_folder, "C")


def test_refuses_a_letter_holding_a_link(test_folder, tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET})
    os.symlink("/etc/hosts", arrival / "A" / "hosts")
    assert receive(test_folder, arrival, sums, "A") == 3
    assert "A refused: A/hosts is a link" in capsys.readouterr().err
    assert nothing_left_for(test_folder, "A")


def test_refuses_a_letter_already_received_and_leaves_it_as_it_was(test_folder, tmp_path,
                                                                  capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET})
    assert receive(test_folder, arrival, sums, "A") == 0
    before = snapshot(test_folder / "attempts")
    assert receive(test_folder, arrival, sums, "A") == 3
    assert "A refused: A was received already" in capsys.readouterr().err
    assert snapshot(test_folder / "attempts") == before


def test_never_writes_in_the_folder_attempts_came_from_or_the_sums_list(test_folder, tmp_path):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET, "B/greet": GREET})
    (arrival / "B" / "greet").write_text("changed\n")
    before, sums_before = snapshot(arrival), (sums.read_bytes(), os.stat(sums).st_mtime_ns)
    receive(test_folder, arrival, sums, "A", "B")
    assert snapshot(arrival) == before
    assert (sums.read_bytes(), os.stat(sums).st_mtime_ns) == sums_before


def test_receives_names_with_spaces_and_accents_listed_in_another_unicode_form(test_folder,
                                                                             tmp_path, capsys):
    arrival = tmp_path / "arrived"
    nfd = "A/my tests/test_café.py"
    sums = make_arrival(arrival, {nfd: OWN_TEST})
    nfc_list = sums.read_text(encoding="utf-8").replace("café", "café")
    sums.write_text(nfc_list, encoding="utf-8")
    assert receive(test_folder, arrival, sums, "A") == 0
    assert "A: received 1 files" in capsys.readouterr().out
    assert len(os.listdir(test_folder / "attempts" / "A" / "my tests")) == 1


def test_a_missing_arrival_folder_is_a_plain_error(test_folder, tmp_path, capsys):
    sums = make_arrival(tmp_path / "arrived", {"A/greet": GREET})
    assert receive(test_folder, tmp_path / "nowhere", sums, "A") == 2
    assert "no folder at" in capsys.readouterr().err


def test_refuses_a_letter_holding_something_that_is_not_a_file_or_folder(test_folder, tmp_path,
                                                                        capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET})
    os.mkfifo(arrival / "A" / "pipe")
    assert receive(test_folder, arrival, sums, "A") == 3
    assert "A refused: A/pipe is not a plain file or folder" in capsys.readouterr().err


def test_refuses_when_a_half_copy_is_left_from_an_earlier_run(test_folder, tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET})
    (test_folder / "attempts" / ".A.incoming").mkdir(parents=True)
    assert receive(test_folder, arrival, sums, "A") == 3
    assert "is left from an earlier run" in capsys.readouterr().err
    assert not (test_folder / "attempts" / "A").exists()


def test_refuses_a_file_that_changes_while_it_is_copied_and_leaves_no_half_copy(
        test_folder, tmp_path, capsys, monkeypatch):
    import shutil

    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET})
    real_copy = shutil.copyfile

    def copy_then_change(source, target):
        real_copy(source, target)
        with open(target, "a") as handle:
            handle.write("# changed on the way\n")

    monkeypatch.setattr(shutil, "copyfile", copy_then_change)
    assert receive(test_folder, arrival, sums, "A") == 3
    assert "A refused: A/greet changed while it was copied" in capsys.readouterr().err
    assert nothing_left_for(test_folder, "A")


def test_dry_run_checks_every_letter_and_writes_nothing(test_folder, tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": GREET, "B/greet": GREET})
    (arrival / "B" / "greet").write_text("changed\n")
    code = main(["receive", str(test_folder), "A", "B", "--from", str(arrival), "--sums",
                 str(sums), "--dry-run"], now=fixed_now)
    assert code == 3
    captured = capsys.readouterr()
    assert "A: would receive 1 files (dry run: nothing copied)" in captured.out
    assert "B refused: B/greet does not match its sum" in captured.err
    assert sorted(os.listdir(test_folder)) == ["exam.conf"]
