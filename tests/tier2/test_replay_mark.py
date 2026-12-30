"""Tier 2: replay marking its answers, asking for mends, and carrying on after a cut (PLAN.md, "replay", step 4; CLAUDE.md, rule L1). The
makers are stand-ins; so is exam on-server (replays.marked_by_content), but for the one test that runs the real one on a stand-in server."""

import ast
import contextlib
import json
import os
import shutil
import time

import pytest
from conftest import STUBS, fixed_now
from replays import (
    FAULTS,
    WRONG,
    claude_runs,
    claude_will,
    coder_runs,
    coder_will,
    make_bench,
    marked_by_content,
    write_conf,
)
from tasks import BEFORE, GOOD, SAID_BEFORE, SAID_GOOD, make_said, set_key, write

RIGHT, FAULTY = {"jam/spread.py": GOOD}, {"jam/spread.py": WRONG}
FIRST_QUESTION = """\
Change the files you are asked to.

Add jars(grams) to jam/spread.py.

The files you may change:
- jam/spread.py

Other files that belong to the task:
- tests/test_jars.py
- jam/__init__.py
"""
MEND = "This is still wrong.\n\n"


@pytest.fixture
def bench(tmp_path, monkeypatch):
    made = make_bench(tmp_path, monkeypatch)
    marked_by_content(made, monkeypatch)
    return made


def small(bench, *arguments, tasks=("jam-jars",)):
    return bench.replay("--only", "small", "--tasks", *tasks, *arguments, now=fixed_now)


def flash(bench, *arguments):
    return bench.replay("--only", "flash", "--tasks", "jam-jars", *arguments, now=fixed_now)


def steps(bench):
    path = bench.work / "steps.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def done(bench):
    return [(step["maker"], step["round"], step["do"], step["task"]) for step in steps(bench)]


def faults(bench, maker, number, task="jam-jars"):
    return (bench.work / "faults" / maker / f"{task}-{number}.md").read_text(encoding="utf-8")


def stdin(bench, number):
    return (bench.stub / f"stdin-{number}.txt").read_text(encoding="utf-8")


def test_every_answer_is_marked_and_one_that_passes_gets_no_mend(bench, capsys):
    for number in (1, 2):
        coder_will(bench, number)
        claude_will(bench, number, RIGHT)
    assert bench.replay(now=fixed_now) == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert done(bench) == [(maker, 0, do, task) for maker in ("flash", "small") for do in ("ask", "mark") for task in ("jam-jars", "jam-lids")]
    # A kept-back test fails in each: that is no reason for a mend, which would tell the maker there is one.
    assert all(step["kept_back"]["fail"] == 1 for step in steps(bench) if step["do"] == "mark")
    assert bench.marked == [("jam-jars", "A"), ("jam-lids", "A"), ("jam-jars", "D"), ("jam-lids", "D")]
    assert "small jam-jars: marking\nD: received 1 files\nD: marked by the stand-in\nsmall jam-jars: marked: it passes\n" in out
    assert out.endswith("4 answers asked for and 4 marked, nothing left to do; USD 0.04 spent in this replay, of at most 5.00; 168 seconds of "
                        "the card, of at most 3600\n")
    assert bench.replay(now=fixed_now) == 0
    assert (coder_runs(bench), claude_runs(bench), len(bench.marked)) == (2, 2, 4)
    assert "nothing left to do: every answer is in and marked; USD 0.04" in capsys.readouterr().out


def test_an_answer_with_faults_is_mended_at_most_twice(bench, capsys):
    for number in (1, 2, 3):
        claude_will(bench, number, FAULTY)
    assert small(bench) == 0
    assert done(bench) == [("small", number, do, "jam-jars") for number in (0, 1, 2) for do in ("ask", "mark")]
    assert [step["letter"] for step in steps(bench)] == ["D", "D", "E", "E", "F", "F"]
    out = capsys.readouterr().out
    assert "small jam-jars: marked: it has faults, and goes back for a mend\n" in out
    assert "small jam-jars, mend 1: asking\n" in out and "small jam-jars, mend 2: marking\n" in out
    assert "small jam-jars, mend 2: marked: it has faults\n" in out
    assert "3 answers asked for and 3 marked, nothing left to do" in out


def test_an_answer_mended_right_is_not_mended_again(bench):
    claude_will(bench, 1, FAULTY)
    claude_will(bench, 2, RIGHT)
    assert small(bench) == 0
    assert claude_runs(bench) == 2
    assert [step["passes"] for step in steps(bench) if step["do"] == "mark"] == [False, True]


def test_first_answers_are_all_marked_before_any_mend(bench):
    for number, files in enumerate((FAULTY, FAULTY, RIGHT, RIGHT), start=1):
        claude_will(bench, number, files)
    assert small(bench, tasks=("jam-jars", "jam-lids")) == 0
    assert [(number, do, task) for _maker, number, do, task in done(bench)] == [
        (number, do, task) for number in (0, 1) for do in ("ask", "mark") for task in ("jam-jars", "jam-lids")]


def test_with_no_mends_an_answer_is_marked_and_that_is_all(bench, capsys):
    write_conf(bench.folder, MENDS="0")
    claude_will(bench, 1, FAULTY)
    assert small(bench) == 0
    assert claude_runs(bench) == 1 and len(bench.marked) == 1
    assert "small jam-jars: marked: it has faults\n" in capsys.readouterr().out


def test_a_claude_mends_its_own_last_answer_and_is_sent_exactly_this(bench):
    claude_will(bench, 1, FAULTY)
    claude_will(bench, 2, RIGHT)
    bench.steer("look-2", "")
    assert small(bench) == 0
    assert faults(bench, "small", 1) == MEND + FAULTS
    assert stdin(bench, 1) == FIRST_QUESTION
    assert stdin(bench, 2) == FIRST_QUESTION + "\n" + MEND + FAULTS
    saw = bench.stub / "saw-2"
    assert (saw / "jam" / "spread.py").read_text(encoding="utf-8") == WRONG
    assert sorted(str(path.relative_to(saw)) for path in saw.rglob("*") if path.is_file()) == [
        "jam/__init__.py", "jam/spread.py", "tests/test_jars.py", "tests/test_slices.py"]
    assert steps(bench)[2]["record"] == "answers/small/jam-jars/1-call-1.jsonl"


@pytest.mark.parametrize("files, why", [
    ({}, "it changes nothing."),
    ({"jam/spread.py": WRONG, "jam/other.py": "x = 1\n"},
     "it changes jam/other.py, which it may not. What you changed in the files you may change is still there; everything else is as it was."),
])
def test_an_answer_that_cannot_be_used_is_not_marked_and_goes_back_with_the_reason(bench, files, why):
    claude_will(bench, 1, files)
    claude_will(bench, 2, RIGHT)
    bench.steer("look-2", "")
    assert small(bench) == 0
    assert done(bench) == [("small", 0, "ask", "jam-jars"), ("small", 1, "ask", "jam-jars"), ("small", 1, "mark", "jam-jars")]
    assert faults(bench, "small", 1) == f"{MEND}# What is still wrong\n\nYour last answer could not be used: {why}\n"
    saw = bench.stub / "saw-2" / "jam"
    assert (saw / "spread.py").read_text(encoding="utf-8") == files.get("jam/spread.py", BEFORE)
    assert not (saw / "other.py").exists()


def test_a_second_mend_is_of_the_first_ones_answer_and_faults(bench):
    for number in (1, 2):
        claude_will(bench, number, {"jam/spread.py": f"{WRONG}# try {number}\n"})
    claude_will(bench, 3, RIGHT)
    bench.steer("look-3", "")
    assert small(bench) == 0
    assert (bench.stub / "saw-3" / "jam" / "spread.py").read_text(encoding="utf-8") == f"{WRONG}# try 2\n"
    assert faults(bench, "small", 2) == f"{MEND}{FAULTS}# try 2\n"


def test_a_second_mend_of_an_answer_that_could_not_be_used_says_why_that_one_could_not(bench):
    claude_will(bench, 1, {"jam/other.py": "x = 1\n"})
    claude_will(bench, 2, {})
    claude_will(bench, 3, RIGHT)
    assert small(bench) == 0
    assert "it changes jam/other.py" in faults(bench, "small", 1)
    assert "it changes nothing" in faults(bench, "small", 2)


def rounds(bench, number):
    return (bench.stub / f"coder-rounds-{number}.log").read_text(encoding="utf-8").split()


def coder_round(bench, number):
    return (bench.work / "answers" / "flash" / "jam-jars" / f"round-{number}" / "spread.py").read_text(encoding="utf-8")


def test_the_coder_mends_by_lmt_code_from_its_last_round(bench):
    coder_will(bench, 1, module=WRONG)
    coder_will(bench, 2, mended=1)
    assert flash(bench) == 0
    words = (bench.stub / "coder-args-2.log").read_text(encoding="utf-8").splitlines()
    first = (bench.stub / "coder-args-1.log").read_text(encoding="utf-8").splitlines()
    path = f"{bench.work}/faults/flash/jam-jars-1.md"
    assert words == ["mend", *first[1:], "--faults", path]
    assert faults(bench, "flash", 1) == MEND + FAULTS
    assert rounds(bench, 2) == ["round-1"] and coder_round(bench, 1) == WRONG
    assert (bench.work / "arrived/jam-jars/B/jam/spread.py").read_text(encoding="utf-8") == GOOD
    assert [step["passes"] for step in steps(bench) if step["do"] == "mark"] == [False, True]
    assert (bench.work / "answers/flash/jam-jars-1-call-1.txt").exists()


def test_a_coder_whose_answer_could_not_be_used_mends_from_the_trees_module(bench):
    why = "lmt-code could not use it, asked twice: it has no marks"
    coder_will(bench, 1, module=None, exit_code=20, usable=False, parses=None, unusable="it has no marks")
    coder_will(bench, 2, mended=1)
    assert flash(bench) == 0
    assert faults(bench, "flash", 1) == (f"{MEND}# What is still wrong\n\nYour last answer could not be used: {why}. The module is as it was "
                                         "before that answer.\n")
    assert rounds(bench, 2) == ["round-1"] and coder_round(bench, 1) == BEFORE
    assert [step["do"] for step in steps(bench)] == ["ask", "ask", "mark"]


def test_a_coder_whose_module_does_not_parse_mends_from_the_one_before_it(bench):
    coder_will(bench, 1, module=WRONG)
    coder_will(bench, 2, module="def (:\n", exit_code=21, parses=False, mended=1)
    coder_will(bench, 3, mended=2)
    assert flash(bench) == 0
    assert faults(bench, "flash", 2) == (f"{MEND}Your last answer does not parse as Python, so the module is as it was before that answer.\n\n"
                                         + FAULTS)
    assert rounds(bench, 3) == ["round-1", "round-2"] and coder_round(bench, 2) == WRONG
    # What it answered is kept, and was marked.
    assert (bench.work / "arrived/jam-jars/B/jam/spread.py").read_text(encoding="utf-8") == "def (:\n"
    assert len(bench.marked) == 3


def test_a_coder_that_gave_the_module_back_as_it_was_mends_that_and_not_its_answer_before(bench):
    coder_will(bench, 1, module=WRONG)
    coder_will(bench, 2, module=BEFORE, mended=1)
    coder_will(bench, 3, mended=2)
    assert flash(bench) == 0
    assert faults(bench, "flash", 2) == f"{MEND}# What is still wrong\n\nYour last answer could not be used: it changes nothing.\n"
    assert coder_round(bench, 2) == BEFORE


def test_a_round_a_cut_run_left_is_not_mended_in_its_turn(bench):
    coder_will(bench, 1, module=WRONG)
    coder_will(bench, 2, module=None, exit_code=17, record=False)
    assert flash(bench) == 26
    write(bench.work / "answers/flash/jam-jars", {"round-2/spread.py": "x = 2\n"})
    coder_will(bench, 3, mended=1)
    assert flash(bench) == 0
    assert rounds(bench, 3) == ["round-1"]


def test_a_coder_that_says_it_answered_and_left_no_module_is_not_done(bench, capsys):
    coder_will(bench, 1, module=None, exit_code=0)
    assert flash(bench) == 26
    assert "flash jam-jars: not done: it left no changed module (lmt-code exit 0)\n" in capsys.readouterr().out
    assert steps(bench) == []


def test_what_is_kept_of_a_marking(bench):
    claude_will(bench, 1, FAULTY)
    claude_will(bench, 2, RIGHT)
    assert small(bench) == 0
    found = steps(bench)[1]
    seconds = [found.pop(name) for name in ("seconds", "seconds_to_take_in")]
    assert all(isinstance(value, float) and 0 <= value < 30 for value in seconds)
    assert found == {
        "maker": "small", "round": 0, "do": "mark", "task": "jam-jars", "letter": "D", "start": "2026-12-06T17:30:05Z", "exit": 0,
        "results": "marking/jam-jars/results/D/20261206T173005Z", "passes": False, "problem": "", "given": {"pass": 2, "fail": 1, "unsteady": 0},
        "broken": 0, "kept_back": {"problem": "", "pass": 0, "fail": 1, "unsteady": 0}, "form": None,
        "run_again": [], "faults": "marking/jam-jars/results/D/20261206T173005Z/faults-for-the-maker.md"}
    assert (bench.work / found["faults"]).read_text(encoding="utf-8") == FAULTS
    assert steps(bench)[3]["faults"] is None


def test_a_run_of_its_tests_that_does_not_finish_is_a_marking(bench):
    claude_will(bench, 1, FAULTY)
    claude_will(bench, 2, RIGHT)
    bench.exam_ends[1] = 5
    assert small(bench) == 0
    assert steps(bench)[1]["exit"] == 5 and claude_runs(bench) == 2


def test_a_given_test_that_is_only_unsteady_is_no_reason_for_a_mend(bench, monkeypatch, capsys):
    from modelbenchtools import replaymark

    real = replaymark.exam

    def unsteady(words, now, home):
        code = real(words, now, home)
        if words[0] == "on-server":
            path, = (bench.work / "marking/jam-jars/results/D").glob("*/summary.json")
            path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "passes": None}), encoding="utf-8")
        return code

    monkeypatch.setattr(replaymark, "exam", unsteady)
    claude_will(bench, 1, RIGHT)
    assert small(bench) == 0
    assert claude_runs(bench) == 1
    assert "small jam-jars: marked: no fault, but a given test is unsteady\n" in capsys.readouterr().out


@pytest.mark.parametrize("code", [2, 3, 4, 20, 22, 23, 24, 25, 26])
def test_a_marking_that_ends_badly_is_not_done_and_done_by_the_next_run(bench, capsys, code):
    claude_will(bench, 1, FAULTY)
    claude_will(bench, 2, RIGHT)
    claude_will(bench, 3, RIGHT)
    bench.exam_ends[1] = code
    assert small(bench, tasks=("jam-jars", "jam-lids")) == 26
    out, err = capsys.readouterr()
    assert f"small jam-jars: not marked: exam on-server ended with exit {code} (see its message above)\n" in out
    assert err == ("replay: 1 step is not done (small jam-jars, its marking), and is held against no maker: run the same command again to go "
                   "on.\n")
    assert done(bench) == [("small", 0, "ask", "jam-jars"), ("small", 0, "ask", "jam-lids"), ("small", 0, "mark", "jam-lids")]
    assert small(bench, tasks=("jam-jars", "jam-lids")) == 0
    assert claude_runs(bench) == 3
    assert done(bench)[3:] == [("small", 0, "mark", "jam-jars"), ("small", 1, "ask", "jam-jars"), ("small", 1, "mark", "jam-jars")]


def test_two_markings_in_a_row_that_end_badly_stop_the_replay(bench, capsys):
    write_conf(bench.folder, MAKERS="flash small big", KIND_big="claude", MODEL_big="claude-invented-2", EFFORT_big="high", CALL_USD_big="0.25")
    claude_will(bench, 1, RIGHT)
    claude_will(bench, 2, RIGHT)
    bench.exam_ends = {1: 23, 2: 23}
    assert bench.replay("--only", "small", "big", now=fixed_now) == 26
    assert claude_runs(bench) == 2
    assert capsys.readouterr().err == ("replay: two markings in a row ended badly, so nothing more was begun: see exam's messages above, then "
                                       "run the same command again.\n")


def test_a_copy_left_on_the_server_stops_the_replay_at_once(bench, capsys):
    for number in (1, 2):
        claude_will(bench, number, RIGHT)
    bench.exam_ends[1] = 27
    assert small(bench, tasks=("jam-jars", "jam-lids")) == 27
    assert len(bench.marked) == 1
    assert capsys.readouterr().err == (
        "replay: small jam-jars: the copy it was marked in, with the kept-back tests, may still be on the server (exam's message above says "
        "where). Once the server can be reached, run the same command again: it removes that copy before it marks.\n")
    assert small(bench, tasks=("jam-jars", "jam-lids")) == 0


@pytest.mark.parametrize("code", [130, 143, 129])
def test_a_marking_that_is_stopped_stops_the_replay(bench, capsys, code):
    claude_will(bench, 1, RIGHT)
    bench.exam_ends[1] = code
    assert small(bench) == code
    assert capsys.readouterr().err == ("replay: stopped; what was done is kept, and a call that was cut counts at its cap: run the same command "
                                       "again to carry on.\n")
    assert small(bench) == 0
    assert claude_runs(bench) == 1


def test_a_marking_with_no_results_is_not_done(bench, monkeypatch, capsys):
    from modelbenchtools import replaymark

    real = replaymark.exam
    monkeypatch.setattr(replaymark, "exam", lambda words, now, home: 0 if words[0] == "on-server" else real(words, now, home))
    claude_will(bench, 1, RIGHT)
    assert small(bench) == 26
    assert "small jam-jars: not marked: exam on-server brought no results home\n" in capsys.readouterr().out


def test_an_answer_exam_will_not_take_is_not_marked(bench, capsys):
    claude_will(bench, 1, RIGHT, end=True)
    bench.exam_ends[1] = 23
    assert small(bench) == 26
    (bench.work / "arrived" / "jam-jars" / "D" / "jam" / "spread.py").write_text("changed since\n", encoding="utf-8")
    capsys.readouterr()
    assert small(bench) == 26
    out, err = capsys.readouterr()
    assert "exam: D refused: D/jam/spread.py does not match its sum\n" in err
    assert "small jam-jars: not marked: exam receive ended with exit 3 (see its message above)\n" in out


def test_what_a_cut_run_left_of_an_answers_marking_is_taken_out_first(bench):
    claude_will(bench, 1, RIGHT)
    bench.exam_ends[1] = 23
    assert small(bench) == 26
    attempts = bench.work / "marking" / "jam-jars" / "attempts"
    assert (attempts / "D").is_dir() and (attempts / "D.received.txt").exists()
    (attempts / "D.received.txt").unlink()
    (attempts / ".D.incoming").mkdir()
    (bench.work / "marking" / "jam-lids.new").mkdir()
    assert small(bench) == 0
    assert sorted(os.listdir(attempts)) == ["D", "D.received.txt"]


def test_the_marking_folder_is_the_task_with_its_proof_and_the_replays_own_folder_is_not_touched(bench):
    task = bench.folder / "tasks" / "jam-jars"
    write(task, {"results/A/20261201T000000Z/summary.json": "{}", "notes.md": "ours\n", "tree/__pycache__/x.pyc": "x"})
    os.symlink("spread.py", task / "tree" / "jam" / "linked.py")
    from replays import prove

    prove(task)
    before = {str(path): path.lstat().st_mtime_ns for path in bench.folder.rglob("*")}
    claude_will(bench, 1, RIGHT)
    assert small(bench) == 0
    marking = bench.work / "marking" / "jam-jars"
    assert sorted(str(path.relative_to(marking)) for path in marking.rglob("*") if not path.is_dir()) == [
        "attempts/D.received.txt", "attempts/D/jam/spread.py", "good/jam/spread.py", "kept-back/tests/test_hidden.py",
        "results/D/20261206T173005Z/summary.json", "results/prove/20261224T120000Z/summary.json", "task.conf", "tree/jam/__init__.py",
        "tree/jam/linked.py", "tree/jam/spread.py", "tree/tests/test_jars.py", "tree/tests/test_slices.py"]
    assert (marking / "tree" / "jam" / "linked.py").is_symlink()
    assert {str(path): path.lstat().st_mtime_ns for path in bench.folder.rglob("*")} == before


def test_a_marking_folder_that_a_cut_run_left_half_made_is_made_anew(bench):
    write(bench.work / "marking" / "jam-jars.new", {"tree/jam/spread.py": "half"})
    (bench.work / "marking").rename(bench.stub / "left")
    claude_will(bench, 1, RIGHT, exit_code=1, start=False, message=False, end=False)
    assert small(bench) == 26
    (bench.stub / "left").rename(bench.work / "marking")
    claude_will(bench, 2, RIGHT)
    assert small(bench) == 0
    assert os.listdir(bench.work / "marking") == ["jam-jars"]


def test_an_answer_not_done_keeps_its_marking_and_mends_waiting(bench):
    claude_will(bench, 1, exit_code=1, start=False, message=False, end=False)
    assert small(bench) == 26
    assert steps(bench) == [] and bench.marked == []


def test_the_money_is_looked_at_before_each_mend(bench, capsys):
    write_conf(bench.folder, USD_CEILING="1")
    claude_will(bench, 1, FAULTY, usd=0.5)
    claude_will(bench, 2, RIGHT)
    assert small(bench) == 29
    assert claude_runs(bench) == 1 and len(bench.marked) == 1
    assert small(bench, "--past-half") == 0
    assert claude_runs(bench) == 2


class Cut(BaseException):
    """The Mac going off: nothing catches it."""


class Coder:
    """lmt-code as far as a replay leans on it: it mends the newest round there is, and asks nothing whose answer is home."""

    def __init__(self, modules):
        self.modules, self.asked = modules, []

    def run(self, line, _copy, said):
        out = line[line.index("--out") + 1]
        task = os.path.basename(out)
        there = [int(name[6:]) for name in os.listdir(out) if name.startswith("round-")] if os.path.isdir(out) else []
        number = 1
        if line[1] == "mend":
            with open(os.path.join(out, f"round-{max(there)}", "spread.py"), encoding="utf-8") as handle:
                ast.parse(handle.read())
            number = max(there) + 1
        home = os.path.join(out, "answers", f"{number}")
        if not os.path.exists(home):
            os.makedirs(home)
            self.asked.append((task, number))
        with open(said, "x", encoding="utf-8"):
            module = self.modules[task][number - 1]
        if module is None:
            return 20
        write_in(os.path.join(out, f"round-{number}", "spread.py"), module)
        return 0


class Claude:
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def ask(self, _line, copy, kept, words, _cap, _limit):
        from modelbenchtools.replayclaude import Ended

        task, number = os.path.basename(os.path.dirname(kept)), int(os.path.basename(kept)[0])
        assert ("This is still wrong." in words) == (number > 0)
        self.asked.append((task, number))
        for name, text in self.answers[task][number].items():
            write_in(os.path.join(copy, name), text)
        return Ended(result={"subtype": "success", "total_cost_usd": 0.02})


def write_in(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def what_there_is(work):
    """The steps, and what makers answered and were sent, less what differs from run to run."""
    with open(work / "steps.jsonl", encoding="utf-8") as handle:
        found = [json.loads(line) for line in handle]
    kept = [tuple(step.get(key) for key in ("maker", "round", "do", "task", "letter", "cannot_be_used", "passes")) for step in found]
    return kept, {str(path.relative_to(work)): path.read_text(encoding="utf-8")
                  for part in ("arrived", "faults") for path in sorted((work / part).rglob("*")) if path.is_file()}


def test_a_replay_cut_anywhere_ends_as_one_that_was_never_cut(bench, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from modelbenchtools import (
        replayclaude,
        replaycoder,
        replaymark,
        replayrun,
        replayserver,
        replaysteps,
    )
    from modelbenchtools.replayfolder import read_replay
    from modelbenchtools.roundconf import read_machine

    replay = read_replay(str(bench.folder), str(bench.home))
    server = SimpleNamespace(machine=read_machine(replay.conf.settings, str(bench.home)))
    coder = Coder({"jam-jars": [None, WRONG, GOOD], "jam-lids": [GOOD]})
    claude = Claude({"jam-jars": [FAULTY, {**FAULTY, "jam/other.py": "x"}, RIGHT], "jam-lids": [RIGHT]})
    moments = {"left": None, "seen": 0}

    def moment():
        moments["seen"] += 1
        if moments["left"] is not None:
            moments["left"] -= 1
            if moments["left"] == 0:
                raise Cut

    def may_be_cut(call):
        def around(*arguments, **keywords):
            moment()
            found = call(*arguments, **keywords)
            moment()
            return found
        return around

    @contextlib.contextmanager
    def begun(line, copy, said):
        code = may_be_cut(coder.run)(line, copy, said)
        yield may_be_cut(lambda: (code, time.monotonic()))

    monkeypatch.setattr(replayrun, "pause", lambda _seconds: None, raising=False)
    monkeypatch.setattr(replayserver, "releases_there", lambda _server: None)
    monkeypatch.setattr(replaycoder, "make_checkout", lambda copy: None)
    monkeypatch.setattr(os, "fsync", lambda handle: None)
    monkeypatch.setattr(replaycoder, "_begun", begun)
    monkeypatch.setattr(replayclaude, "ask", may_be_cut(claude.ask))
    monkeypatch.setattr(replaymark, "exam", may_be_cut(replaymark.exam))
    monkeypatch.setattr(replaysteps.Lines, "add", may_be_cut(replaysteps.Lines.add))

    def go(work, cut_at=None):
        moments["left"], moments["seen"] = cut_at, 0
        coder.asked, claude.asked = [], []
        work.mkdir(exist_ok=True)
        with pytest.raises(Cut) if cut_at else contextlib.nullcontext():
            replayrun.run(replay, server, str(work), str(bench.home), fixed_now, False, 5)
        return coder.asked, claude.asked

    coders, claudes = go(tmp_path / "whole")
    wanted, count = what_there_is(tmp_path / "whole"), moments["seen"]
    assert coders == [("jam-jars", 1), ("jam-lids", 1), ("jam-jars", 2), ("jam-jars", 3)]
    assert claudes == [("jam-jars", 0), ("jam-lids", 0), ("jam-jars", 1), ("jam-jars", 2)]
    assert [(step[0], step[1], step[2]) for step in wanted[0] if step[3] == "jam-jars"] == [
        ("flash", 0, "ask"), ("flash", 1, "ask"), ("flash", 1, "mark"), ("flash", 2, "ask"), ("flash", 2, "mark"),
        ("small", 0, "ask"), ("small", 0, "mark"), ("small", 1, "ask"), ("small", 2, "ask"), ("small", 2, "mark")]
    assert count > 60
    for number in range(1, count + 1):
        work = tmp_path / f"cut-{number}"
        before = go(work, cut_at=number)
        after = go(work)
        assert what_there_is(work) == wanted, number
        assert sorted(before[0] + after[0]) == sorted(coders), number
        assert len(claudes) <= len(before[1] + after[1]) <= len(claudes) + 1, number


def test_the_real_exam_marks_on_the_server_and_no_kept_back_name_reaches_a_maker(tmp_path, monkeypatch, capsys):
    from modelbenchtools.cli import main

    bench = make_bench(tmp_path, monkeypatch)
    shutil.rmtree(bench.folder / "tasks")
    # The invented module says its tests' outcomes itself (tests/stubs/pytest-said); the kept-back file's name is cut in two, as no
    # tree may name one.
    before, good = (text.replace("test_hidden.py", "test_hid''den.py") for text in (SAID_BEFORE, SAID_GOOD))
    task = make_said(bench.folder / "tasks" / "jam-jars", kept_back=True, good=good, before=before)
    set_key(task, "MAY_CHANGE", "jam/spread.py")
    write(task, {"task.md": "Add jars(grams).\n", "shown": ""})
    os.symlink(os.path.join(STUBS, "sandbox-exec"), bench.stub / "sandbox-exec")
    assert main(["prove", str(task)], now=fixed_now, sandbox_exec=str(bench.stub / "sandbox-exec")) == 0
    (bench.stub / "server/data/work/model-bench-tools/rounds").mkdir()
    os.symlink(os.path.join(STUBS, "bwrap-exam"), bench.stub / "bwrap")
    shutil.copy(os.path.join(STUBS, "pytest-said"), bench.stub / "python3")
    with open(bench.home / ".model-bench-tools.conf", "a", encoding="utf-8") as handle:
        handle.write(f"SERVER_PYTHON={os.path.realpath(bench.stub)}/python3\n")
    claude_will(bench, 1, {"jam/spread.py": before + "# tried\n"})
    # Its given tests pass, and a kept-back one still does not: no second mend.
    claude_will(bench, 2, {"jam/spread.py": good.replace("passed tests/test_hid''den.py::test_a_lot", "failed tests/test_hid''den.py::test_a_lot")})
    capsys.readouterr()
    assert bench.replay("--only", "small", now=fixed_now) == 0
    assert capsys.readouterr().err == ""
    marks = [step for step in steps(bench) if step["do"] == "mark"]
    assert [(step["passes"], step["given"], step["kept_back"]["pass"], step["kept_back"]["fail"]) for step in marks] == [
        (False, {"pass": 0, "fail": 3, "unsteady": 0}, 0, 2), (True, {"pass": 3, "fail": 0, "unsteady": 0}, 1, 1)]
    assert claude_runs(bench) == 2
    sent = stdin(bench, 2)
    assert "tests/test_jars.py::test_label_is_trimmed" in sent
    for word in ("hidden", "no_jam", "a_lot", "kept", "proof", "good", "server", "/data/"):
        assert word not in sent and word not in faults(bench, "small", 1)
    assert os.listdir(bench.stub / "server/data/work/model-bench-tools/rounds") == []


def test_exam_is_run_by_its_own_command_line(tmp_path, capsys):
    from modelbenchtools.replaymark import exam

    assert exam(["receive", str(tmp_path / "nowhere"), "A", "--from", "x", "--sums", "y"], fixed_now, str(tmp_path)) == 2
    assert capsys.readouterr().err.startswith("exam: no test folder at ")


def test_a_task_in_blocks_is_asked_so_at_the_answer_and_each_mend_also_after_a_cut(bench, capsys):
    write(bench.folder / "tasks" / "jam-jars", {"coder-format": "blocks\n"})
    coder_will(bench, 1, module=WRONG)
    coder_will(bench, 2, module=None, mended=1, exit_code=17, record=False)
    assert flash(bench) == 26
    coder_will(bench, 3, module=WRONG + "# try 2\n", mended=1)
    coder_will(bench, 4, module=GOOD, mended=2)
    assert flash(bench) == 0
    for number in (1, 2, 3, 4):
        words = (bench.stub / f"coder-args-{number}.log").read_text(encoding="utf-8").splitlines()
        assert words[words.index("--format") + 1] == "blocks", number
    assert [step["asked_in"] for step in steps(bench) if step["do"] == "ask"] == ["blocks"] * 3
    coder_will(bench, 5)
    assert bench.replay("--only", "flash", "--tasks", "jam-lids", now=fixed_now) == 0
    assert "--format" not in (bench.stub / "coder-args-5.log").read_text(encoding="utf-8").splitlines()
    assert steps(bench)[-2]["asked_in"] == "marks"
    capsys.readouterr()
    assert bench_table(bench) == 0
    assert "Asked in blocks, of the coders: jam-jars\n" in capsys.readouterr().out
    # The form is part of the task: another one now is another replay.
    write(bench.folder / "tasks" / "jam-jars", {"coder-format": "marks\n"})
    assert flash(bench) == 28
    assert "the task jam-jars is not as it was" in capsys.readouterr().err


def bench_table(bench):
    from modelbenchtools.replay import main

    return main(["table", str(bench.work)])


def test_a_marking_that_was_home_when_it_was_stopped_is_on_record(bench, monkeypatch):
    from modelbenchtools import replaymark

    marks = replaymark.exam

    def stopped_after(words, now, home):
        code = marks(words, now, home)
        return 130 if words[0] == "on-server" and len(bench.marked) == 1 else code

    monkeypatch.setattr(replaymark, "exam", stopped_after)
    claude_will(bench, 1, RIGHT)
    assert small(bench) == 130
    assert done(bench) == [("small", 0, "ask", "jam-jars"), ("small", 0, "mark", "jam-jars")]
    assert steps(bench)[1]["passes"] is True and steps(bench)[1]["exit"] == 130
    assert small(bench) == 0
    assert claude_runs(bench) == 1 and len(bench.marked) == 1


def test_an_answer_the_server_could_not_mark_is_held_against_no_maker_and_marked_by_the_next_run(bench, capsys):
    claude_will(bench, 1, FAULTY)
    claude_will(bench, 2, RIGHT)
    bench.exam_ends[1] = 6
    assert small(bench) == 26
    out, err = capsys.readouterr()
    assert ("small jam-jars: not marked: the tests did not come to their end on the server, with the task's known good change neither (see exam's "
            "message above)\n") in out
    assert "held against no maker" in err
    assert done(bench) == [("small", 0, "ask", "jam-jars")] and claude_runs(bench) == 1
    assert small(bench) == 0
    assert done(bench)[1:] == [("small", 0, "mark", "jam-jars"), ("small", 1, "ask", "jam-jars"), ("small", 1, "mark", "jam-jars")]


def test_stopped_when_all_that_came_home_is_of_an_answer_that_could_not_be_marked_it_is_only_stopped(bench, monkeypatch, capsys):
    from modelbenchtools import replaymark
    from modelbenchtools.run import new_results_folder

    real = replaymark.exam

    def not_marked_then_stopped(words, now, home):
        if words[0] == "receive":
            return real(words, now, home)
        new_results_folder(words[2], words[3], now)
        return 130

    claude_will(bench, 1, RIGHT)
    monkeypatch.setattr(replaymark, "exam", not_marked_then_stopped)
    assert small(bench) == 130
    assert capsys.readouterr().err.startswith("replay: stopped; what was done is kept")
    assert done(bench) == [("small", 0, "ask", "jam-jars")]
    monkeypatch.setattr(replaymark, "exam", real)
    assert small(bench) == 0
    assert done(bench)[1:] == [("small", 0, "mark", "jam-jars")] and claude_runs(bench) == 1


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_marking_that_left_a_scratch_folder_is_a_marking_like_any_other(bench, monkeypatch, capsys):
    real = replaymark.exam

    def left(words, now, home):
        code = real(words, now, home)
        return 7 if code == 0 and words[0] == "on-server" else code

    monkeypatch.setattr(replaymark, "exam", left)
    claude_will(bench, 1, RIGHT)
    assert small(bench) == 0
    assert "not marked" not in capsys.readouterr().out
    assert done(bench)[-1] == ("small", 0, "mark", "jam-jars")
