"""Tier 2: marks that would not be so (gardener's Request 148, piece two): a round that goes on under other settings, a setter's note
sent to a replay's makers, one hang held against a program, a link out of a hand-made task, a marker's looping answer, and an own test
that is expected to fail. All invented."""

import json
import os

import pytest
from conftest import HANG_ONCE, fixed_now, receive_attempt, set_setting
from replays import make_bench, prove
from test_faults_verb import CAUGHT, faults, received, write_faults
from test_mark_take import MARKS_2, SHEET_1, SHEET_2, answer, take
from test_round import bench as round_bench  # noqa: F401 (a fixture)
from test_round import fail_run
from test_round import run as run_round
from test_runner_shim import MIXED, run_shim
from test_table import complete, table

from modelbenchtools.cli import main


@pytest.fixture
def replay(tmp_path, monkeypatch):
    return make_bench(tmp_path, monkeypatch)


# --- a round begun otherwise ---

def change(folder, name, old, new):
    path = folder / "bench" / "round één" / name
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def stop_the_second_model(folder):
    return fail_run(folder, "invented/beta", 6)


@pytest.mark.parametrize("name,old,new,said", [
    ("round.conf", "THINK=on", "THINK=off", "THINK was on and is off"),
    ("round.conf", "MINUTES=480", "MINUTES=60", "MINUTES was 480 and is 60"),
    ("task.md", "Write greet", "Write hail", "task.md is not as it was"),
    ("given/test_given.py", "invented", "another", "given/test_given.py is not as it was"),
])
def test_a_round_is_not_gone_on_with_when_what_makes_an_answer_has_changed(round_bench, capsys, name, old, new, said):  # noqa: F811
    stop = stop_the_second_model(round_bench)
    assert run_round(round_bench) == 27
    stop.unlink()
    change(round_bench, name, old, new)
    capsys.readouterr()
    assert run_round(round_bench) == 30
    err = capsys.readouterr().err
    assert said in err and "this round began otherwise" in err
    assert os.listdir(round_bench / "out") == []


def test_a_round_goes_on_when_only_its_limit_has_changed(round_bench):  # noqa: F811
    stop = stop_the_second_model(round_bench)
    assert run_round(round_bench) == 27
    stop.unlink()
    change(round_bench, "round.conf", "LIMIT=9h", "LIMIT=10h")
    assert run_round(round_bench) == 0
    assert "began" in json.loads((round_bench / "work" / "round.json").read_text(encoding="utf-8"))


def test_an_earlier_round_json_with_no_record_of_its_settings_goes_on_and_says_so(round_bench, capsys):  # noqa: F811
    stop = stop_the_second_model(round_bench)
    assert run_round(round_bench) == 27
    stop.unlink()
    record = round_bench / "work" / "round.json"
    kept = json.loads(record.read_text(encoding="utf-8"))
    kept.pop("began", None)
    record.write_text(json.dumps(kept), encoding="utf-8")
    capsys.readouterr()
    assert run_round(round_bench) == 0
    assert "round.json does not say what this round began with" in capsys.readouterr().out


# --- the setter's note ---

def test_a_replay_refuses_a_task_that_begins_with_a_note_for_its_setter(replay, capsys):
    folder = replay.folder / "tasks" / "jam-jars"
    (folder / "task.md").write_text("<!-- the answer is in jam/lids.py -->\nAdd jars(grams).\n", encoding="utf-8")
    prove(folder)
    assert replay.dry() == 2
    err = capsys.readouterr().err
    assert "jam-jars" in err and "begins with <!--" in err


def test_a_task_note_that_is_never_closed_is_refused_in_words():
    from modelbenchtools import talk
    with pytest.raises(talk.NoteNotClosed):
        talk.task_for_model("<!-- begun\n# Task\n")


# --- one hang ---

OWN_HELLO = ("import os\nimport subprocess\nimport unittest\n\nHERE = os.path.dirname(os.path.abspath(__file__))\n\n\n"
             "class Own(unittest.TestCase):\n    def test_says_hello(self):\n"
             "        done = subprocess.run([os.path.join(HERE, 'greet'), 'Bo'], capture_output=True, text=True)\n"
             "        self.assertEqual(done.stdout, 'hello, Bo\\n')\n")
HANGS_EVERY_TIME = {"number": 5, "replacements": [{"find": "#!/bin/sh\n",
                                                    "replace": "#!/bin/sh\n: > \"$EXAM_STUB_HANGS\"; exec /bin/sleep 30\n"}]}


def test_a_program_that_hangs_once_is_run_again_before_it_counts(set_test, sandbox, tmp_path, capsys, hangs_at_once):
    set_setting(set_test, "TIME_LIMIT", "30")
    program = "#!/bin/sh\n" + HANG_ONCE + 'echo "hello, ${1:-world}"\n'
    receive_attempt(main, set_test, tmp_path, "A", {"greet": program, "test_own.py": OWN_HELLO})
    write_faults(set_test, "A", CAUGHT)
    capsys.readouterr()
    assert faults(set_test, sandbox, "A") == 0
    assert "A: 1 of 1 plantable faults caught\n" in capsys.readouterr().out


def test_a_fault_that_hangs_twice_is_counted_apart_from_one_not_caught(set_test, sandbox, tmp_path, capsys, hangs_at_once):
    set_setting(set_test, "TIME_LIMIT", "30")
    received(set_test, tmp_path)
    write_faults(set_test, "A", HANGS_EVERY_TIME)
    capsys.readouterr()
    assert faults(set_test, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert "A: 0 of 1 plantable faults caught; 1 hung twice, which says nothing of the tests\n" in out
    summary = json.loads(next((set_test / "results" / "A").glob("faults-*/summary.json")).read_text(encoding="utf-8"))
    assert (summary["caught"], summary["plantable"], summary["hung"]) == (0, 1, 1)


def test_the_table_says_how_many_faults_hung(test_folder):
    complete(test_folder, "A", faults={"kind": "faults", "caught": 1, "plantable": 2, "hung": 1})
    assert table(test_folder) == 0
    assert "| faults caught, of those plantable | 1/2 (1 hung) |" in (test_folder / "results" / "marks.md").read_text(encoding="utf-8")


# --- links in a hand-made task ---

def test_a_replay_refuses_a_hand_made_task_with_a_link_out_of_its_tree(replay, capsys):
    folder = replay.folder / "tasks" / "jam-jars"
    os.symlink(str(folder / "good"), folder / "tree" / "elsewhere")
    prove(folder)
    assert replay.dry() == 2
    assert "elsewhere is a link that leads out of the tree" in capsys.readouterr().err


# --- a looping marker ---

def test_one_looping_answer_does_not_lose_the_other_sheets_marks(tmp_path):
    for name, sheet in (("sheet-1", SHEET_1), ("sheet-2", SHEET_2)):
        (tmp_path / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in sheet), encoding="utf-8")
    looping = '{"a":' * 20000
    (tmp_path / "answers.jsonl").write_text("".join(json.dumps(row) + "\n" for row in (
        answer("sheet-1", looping), answer("sheet-2", MARKS_2))), encoding="utf-8")
    take(tmp_path)
    assert '"item": "q3"' in (tmp_path / "marks.jsonl").read_text(encoding="utf-8")


def test_a_looping_answer_about_pairs_is_read_past_too():
    from modelbenchtools.mark import _pairs_in
    assert _pairs_in('{"a":' * 20000, {"q1": ["A"]}) == []


# --- expectedFailure ---

def test_a_test_that_is_expected_to_fail_is_not_said_to_have_passed(tmp_path):
    (tmp_path / "test_mixed.py").write_text(MIXED)
    outcomes, _done = run_shim(tmp_path, "--modules", "test_mixed")
    assert outcomes["test_mixed.Mixed.test_expected_failure"] == "skipped"


# --- a hang that passes on the second try leaves a word (gardener, 1 January, mend 1) ---

HANGS_ONCE_GREET = "#!/bin/sh\n" + HANG_ONCE + 'echo "hello, ${1:-world}"\n'


def again(number, name):
    return f"run {number} hung (over 30 seconds; see {name}.txt); run once more, it came to its end"


def summary_of(set_test, pattern):
    return json.loads(next((set_test / "results").glob(pattern)).read_text(encoding="utf-8"))


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_run_that_hung_and_passed_on_its_second_try_is_said_and_recorded(set_test, sandbox, tmp_path, capsys, hangs_at_once):
    set_setting(set_test, "TIME_LIMIT", "30")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": HANGS_ONCE_GREET, "test_own.py": OWN_HELLO})
    capsys.readouterr()
    assert main(["run", str(set_test), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert f"A kept-back: {again(1, 'kept-back-1')}\n" in capsys.readouterr().out
    summary = summary_of(set_test, "A/*/summary.json")
    assert summary["kept-back"]["run_again"] == [again(1, "kept-back-1"), again(2, "kept-back-2")]
    assert summary["own"]["run_again"] == [again(1, "own-1"), again(2, "own-2")]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_faults_says_and_records_a_hang_that_passed_on_its_second_try(set_test, sandbox, tmp_path, capsys, hangs_at_once):
    set_setting(set_test, "TIME_LIMIT", "30")
    receive_attempt(main, set_test, tmp_path, "A", {"greet": HANGS_ONCE_GREET, "test_own.py": OWN_HELLO})
    write_faults(set_test, "A", CAUGHT)
    capsys.readouterr()
    assert faults(set_test, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert f"A baseline: {again(1, 'baseline-1')}\n" in out
    assert f"A fault 1: {again(1, 'fault-1-1')}\n" in out
    summary = summary_of(set_test, "A/faults-*/summary.json")
    assert summary["baseline_run_again"] == [again(1, "baseline-1"), again(2, "baseline-2")]
    assert summary["faults"]["1"]["run_again"] == [again(1, "fault-1-1"), again(2, "fault-1-2")]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_prove_says_and_records_a_hang_that_passed_on_its_second_try(set_test, sandbox, capsys, hangs_at_once):
    set_setting(set_test, "TIME_LIMIT", "30")
    (set_test / "throwaway" / "greet").write_text(HANGS_ONCE_GREET, encoding="utf-8")
    (set_test / "faults").mkdir()
    (set_test / "faults" / "throwaway.json").write_text(json.dumps({"faults": [CAUGHT]}), encoding="utf-8")
    capsys.readouterr()
    assert main(["prove", str(set_test)], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    out = capsys.readouterr().out
    assert f"throwaway program: {again(1, 'throwaway-1')}\n" in out
    assert f"fault 1: {again(1, 'fault-1-1')}\n" in out
    summary = summary_of(set_test, "prove/*/summary.json")
    assert summary["run_again"] == [f"throwaway program: {again(1, 'throwaway-1')}", f"throwaway program: {again(2, 'throwaway-2')}"]
    assert summary["faults"]["1"]["run_again"] == [again(1, "fault-1-1"), again(2, "fault-1-2")]
