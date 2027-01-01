"""Tier 2: the rest of gardener's Requests 148 and 147: what is cut, odd or left out. All invented."""

import json
import os
import shlex
import signal

import pytest
from conftest import fixed_now, make_arrival, receive_attempt, sha256
from test_faults_verb import CAUGHT, faults, write_faults
from test_letter import arguments as letter_arguments
from test_letter import reverse
from test_letter import round_ as letter_round  # noqa: F401 (a fixture)
from test_mark_sheets import ANSWERS, sheets
from test_mark_sheets import made as made_sheets  # noqa: F401 (a fixture)
from test_mark_take import MARKS_1, SHEET_1, answer, take
from test_mark_tally import marked as tally_marked  # noqa: F401 (a fixture)
from test_mark_tally import tally
from test_on_server import bench as server_bench  # noqa: F401 (a fixture)
from test_receive import GREET as ARRIVED
from test_receive import receive
from test_round import bench as round_bench  # noqa: F401 (a fixture)
from test_round import run as run_round
from test_yardstick import ask, runs, stream
from test_yardstick import yard as yard_folder  # noqa: F401 (a fixture)

from modelbenchtools import stopping
from modelbenchtools.cli import main
from modelbenchtools.letter import main as letter_main

pytestmark = pytest.mark.xfail(strict=True, reason="waiting for the code")
ODD = "one\u2028two\x85three"


# --- yardstick's answers file ---

def test_yardstick_goes_on_after_half_a_line(yard_folder, capsys):  # noqa: F811
    assert ask(yard_folder) == 0
    answers = yard_folder / "answers" / "checks.jsonl"
    whole = answers.read_bytes()
    answers.write_bytes(whole[:-40])
    before = runs(yard_folder / "stub")
    assert ask(yard_folder) == 0
    assert runs(yard_folder / "stub") == before + 1
    assert [json.loads(line)["id"] for line in answers.read_bytes().split(b"\n")[:-1]] == [
        json.loads(line)["id"] for line in whole.split(b"\n")[:-1]]


def test_yardstick_reads_back_an_answer_with_a_line_separator_in_it(yard_folder):  # noqa: F811
    (yard_folder / "stub" / "reply.json").write_text(stream(ODD), encoding="utf-8")
    assert ask(yard_folder) == 0
    before = runs(yard_folder / "stub")
    assert ask(yard_folder) == 0
    assert runs(yard_folder / "stub") == before


def test_a_markers_line_with_a_line_separator_in_it_is_one_mark(tmp_path):
    (tmp_path / "sheet-1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in SHEET_1), encoding="utf-8")
    text = MARKS_1.replace('"right"}', '"right", "note": "a' + "\u2028" + 'b"}', 1)
    (tmp_path / "answers.jsonl").write_text(json.dumps(answer("sheet-1", text), ensure_ascii=False) + "\n", encoding="utf-8")
    assert take(tmp_path, sheets=("sheet-1.jsonl",)) == 0
    assert len((tmp_path / "marks.jsonl").read_bytes().split(b"\n")) == 5


# --- exam faults and a program that is not UTF-8, or is not there ---

def test_a_program_that_is_not_utf_8_has_its_faults_planted_all_the_same(set_test, sandbox, tmp_path, capsys):
    arrival = tmp_path / "arrived-A"
    (arrival / "A").mkdir(parents=True)
    (arrival / "A" / "greet").write_bytes(b"#!/bin/sh\n# caf\xe9\necho \"hello, ${1:-world}\"\n")
    os.chmod(arrival / "A" / "greet", 0o755)
    (arrival / "A" / "test_own.py").write_text(OWN_HELLO, encoding="utf-8")
    sums = tmp_path / "sums.txt"
    sums.write_text("".join(f"{sha256(arrival / name)}  {name}\n" for name in ("A/greet", "A/test_own.py")), encoding="utf-8")
    assert main(["receive", str(set_test), "A", "--from", str(arrival), "--sums", str(sums)], now=fixed_now) == 0
    write_faults(set_test, "A", CAUGHT)
    assert faults(set_test, sandbox, "A") == 0
    assert "A: 1 of 1 plantable faults caught\n" in capsys.readouterr().out


def test_an_attempt_with_no_program_is_said_and_passed_over(set_test, sandbox, tmp_path, capsys):
    receive_attempt(main, set_test, tmp_path, "A", {"test_own.py": OWN_HELLO})
    write_faults(set_test, "A", CAUGHT)
    assert faults(set_test, sandbox, "A") == 0
    assert "A: no greet in attempts/A; nothing to plant a fault in\n" in capsys.readouterr().out


OWN_HELLO = ("import os\nimport subprocess\nimport unittest\n\nHERE = os.path.dirname(os.path.abspath(__file__))\n\n\n"
             "class Own(unittest.TestCase):\n    def test_says_hello(self):\n"
             "        done = subprocess.run([os.path.join(HERE, 'greet'), 'Bo'], capture_output=True, text=True)\n"
             "        self.assertEqual(done.stdout, 'hello, Bo\\n')\n")


# --- diffs ---

def test_a_diff_says_that_a_last_line_has_no_line_end():
    from modelbenchtools import diffs
    assert diffs.unified("a\nlast", "a\nlast\nmore\n", "old", "new") == (
        "--- old\n+++ new\n@@ -1,2 +1,3 @@\n a\n-last\n\\ No newline at end of file\n+last\n+more\n")


def test_a_diff_cuts_lines_at_line_feeds_alone():
    from modelbenchtools import diffs
    assert diffs.unified("a\u2028b\n", "a\u2028c\n", "old", "new") == "--- old\n+++ new\n@@ -1 +1 @@\n-a\u2028b\n+a\u2028c\n"


def test_letters_diffs_are_made_the_same_way(tmp_path):
    from types import SimpleNamespace

    from modelbenchtools import letter
    for name, data in (("G", b"a\nlast"), ("H", b"a\nlast\nmore\n")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "prog").write_bytes(data)
    letter._write_diff(SimpleNamespace(out=str(tmp_path), diffs=str(tmp_path)), "G", "H", "prog")
    assert (tmp_path / "G-to-H-prog.diff").read_text(encoding="utf-8") == (
        "--- G/prog\n+++ H/prog\n@@ -1,2 +1,3 @@\n a\n-last\n\\ No newline at end of file\n+last\n+more\n")


# --- mark ---

@pytest.mark.parametrize("flags", [["--earlier-key", "x.json"], ["--earlier-marks", "y.jsonl"]])
def test_half_an_agreement_asked_for_is_refused(tally_marked, capsys, flags):  # noqa: F811
    assert tally(tally_marked, *flags) == 2
    assert "--earlier-key and --earlier-marks go together" in capsys.readouterr().err


def test_mark_sheets_says_when_it_letters_an_answer_that_was_cut(made_sheets, capsys):  # noqa: F811
    name = min(ANSWERS)
    path = made_sheets / f"{name}.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    rows[0]["finish"] = "length"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    assert sheets(made_sheets) == 0
    assert f"the answer of {name} for q1 was cut at its length limit; it is lettered as it is\n" in capsys.readouterr().out


# --- asked to end ---

def test_ctrl_backslash_asks_us_to_end_too():
    assert signal.SIGQUIT in stopping.ASKED


def test_exam_asked_to_end_says_so_in_a_line(set_test, sandbox, tmp_path, capsys, monkeypatch, request):
    receive_attempt(main, set_test, tmp_path, "A", {"greet": "#!/bin/sh\necho hi\n"})
    # Ours until exam heeds for itself: without that the signal would end the test run.
    monkeypatch.setattr("modelbenchtools.cli.run", lambda *_: signal.raise_signal(signal.SIGTERM) or 0)
    earlier = signal.signal(signal.SIGTERM, lambda *_: None)
    request.addfinalizer(lambda: signal.signal(signal.SIGTERM, earlier))
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 128 + signal.SIGTERM
    assert capsys.readouterr().err == "exam: asked to end; what was finished is kept: run the same command again.\n"


# --- two steps cut between ---

def test_a_letter_taken_in_but_not_recorded_is_recorded_at_the_next_receive(test_folder, tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": ARRIVED})
    assert receive(test_folder, arrival, sums, "A") == 0
    record = test_folder / "attempts" / "A.received.txt"
    first = record.read_text(encoding="utf-8")
    record.unlink()
    assert receive(test_folder, arrival, sums, "A") == 0
    assert record.read_text(encoding="utf-8") == first


def test_a_letter_taken_in_and_not_recorded_whose_files_differ_is_refused(test_folder, tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/greet": ARRIVED})
    assert receive(test_folder, arrival, sums, "A") == 0
    (test_folder / "attempts" / "A.received.txt").unlink()
    os.chmod(test_folder / "attempts" / "A" / "greet", 0o644)
    (test_folder / "attempts" / "A" / "greet").write_text("changed\n", encoding="utf-8")
    assert receive(test_folder, arrival, sums, "A") == 3
    assert "A was received already, and attempts/A is not as the list has it" in capsys.readouterr().err
    assert (test_folder / "attempts" / "A" / "greet").read_text(encoding="utf-8") == "changed\n"


def test_letter_stopped_half_way_leaves_no_letters(letter_round, monkeypatch):  # noqa: F811
    tmp_path, sources = letter_round

    def stopped(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr("modelbenchtools.letter.sum_of", stopped)
    with pytest.raises(KeyboardInterrupt):
        letter_main(letter_arguments(tmp_path, sources), shuffle=reverse)
    assert os.listdir(tmp_path / "out") == [] and os.listdir(tmp_path / "keys") == []


def test_round_cut_while_bringing_an_attempt_home_goes_on_at_the_next_run(round_bench, monkeypatch, capsys):  # noqa: F811
    from modelbenchtools import round as round_module
    real, moves = round_module.shutil.move, []

    def fail_once(source, target):
        moves.append(source)
        if len(moves) == 2:
            raise OSError(28, "No space left on device")
        return real(source, target)

    monkeypatch.setattr(round_module.shutil, "move", fail_once)
    assert run_round(round_bench) != 0
    capsys.readouterr()
    assert run_round(round_bench) == 0


# --- lines given to be typed ---

def test_a_line_given_to_be_typed_says_which_server(round_bench, capsys):  # noqa: F811
    job = {"id": 9, "who": "model-bench-tools", "name": "round a1b2c3 alpha-7b", "command": []}
    status = {"reservation": None, "running": job, "waiting": [], "ended": []}
    (round_bench / "stub" / "status.json").write_text(json.dumps(status), encoding="utf-8")
    assert run_round(round_bench) == 26
    err = capsys.readouterr().err
    typed = err.split("wait for it (")[1].split("), then")[0]
    assert shlex.split(typed)[1:] == ["--settings", "/invented/servers.conf", "wait", "9"]


@pytest.mark.parametrize("left", ["", '{"server": "inv'])
def test_an_on_server_record_cut_as_it_was_written_does_not_stop_clean(server_bench, capsys, left):  # noqa: F811
    folder = server_bench.test / ".on-server"
    folder.mkdir()
    (folder / "cut.json").write_text(left, encoding="utf-8")
    assert server_bench.exam("clean") == 0
    assert "removed the record of a run that was cut before it sent anything (cut.json)" in capsys.readouterr().out
    assert not (folder / "cut.json").exists()
