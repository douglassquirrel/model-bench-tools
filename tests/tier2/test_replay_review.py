"""Tier 2: a written review, then one mend, in replay (PLAN.md, "replay", "A written review, then one mend"). The makers and exam
on-server are stand-ins, as in test_replay_mark.py."""

import json
import os

import pytest
from conftest import fixed_now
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
from tasks import GOOD, write
from test_replay_mark import FIRST_QUESTION, MEND, done, faults, flash, small, steps
from test_replay_table import arrives, as_json, make_work, mark, table
from test_replay_table import ask as asked

RIGHT, FAULTY = {"jam/spread.py": GOOD}, {"jam/spread.py": WRONG}
WORDS = "A jar is not counted when the grams run short.\n\nPlease put that right."
REVIEW = f"<!-- for whoever set the review -->\n\n{WORDS}\n"
LINE = ("You have answered this task once. This is your one mend: there is no further review. Change your files as the review below "
        "asks, and put right anything listed after it.")
SENT = f"{LINE}\n\n# Review\n\n{WORDS}\n"


@pytest.fixture
def bench(tmp_path, monkeypatch):
    made = make_bench(tmp_path, monkeypatch)
    marked_by_content(made, monkeypatch)
    return made


def reviewed(bench, text=REVIEW, task="jam-jars"):
    (bench.folder / "tasks" / task / "review.md").write_text(text, encoding="utf-8")


def stdin(bench, number):
    return (bench.stub / f"stdin-{number}.txt").read_text(encoding="utf-8")


def test_a_review_goes_back_with_the_first_answer_though_that_passed(bench, capsys):
    write_conf(bench.folder, MENDS="1")
    reviewed(bench)
    claude_will(bench, 1, RIGHT)
    claude_will(bench, 2, RIGHT)
    bench.steer("look-2", "")
    assert small(bench) == 0
    assert done(bench) == [("small", number, do, "jam-jars") for number in (0, 1) for do in ("ask", "mark")]
    assert faults(bench, "small", 1) == SENT
    assert stdin(bench, 2) == FIRST_QUESTION + "\n" + SENT
    assert (bench.stub / "saw-2" / "jam" / "spread.py").read_text(encoding="utf-8") == GOOD
    out = capsys.readouterr().out
    assert "small jam-jars: marked: it passes, and goes back with the review\n" in out
    assert "small jam-jars, mend 1: marked: it passes\n" in out


def test_failing_shown_tests_go_with_the_review_and_no_other_mend_follows(bench, capsys):
    write_conf(bench.folder, MENDS="2")
    reviewed(bench)
    claude_will(bench, 1, FAULTY)
    claude_will(bench, 2, FAULTY)
    assert small(bench) == 0
    assert claude_runs(bench) == 2
    assert faults(bench, "small", 1) == f"{SENT}\n{FAULTS}"
    out = capsys.readouterr().out
    assert "small jam-jars: marked: it has faults, and goes back with the review\n" in out
    assert "small jam-jars, mend 1: marked: it has faults\n" in out


def test_a_coder_is_mended_by_lmt_code_with_the_review(bench):
    write_conf(bench.folder, MENDS="1")
    reviewed(bench)
    coder_will(bench, 1)
    coder_will(bench, 2, mended=1)
    assert flash(bench) == 0
    words = (bench.stub / "coder-args-2.log").read_text(encoding="utf-8").splitlines()
    first = (bench.stub / "coder-args-1.log").read_text(encoding="utf-8").splitlines()
    assert words == ["mend", *first[1:], "--faults", f"{bench.work}/faults/flash/jam-jars-1.md"]
    assert faults(bench, "flash", 1) == SENT


def test_with_no_mends_only_a_task_with_a_review_gets_one(bench):
    write_conf(bench.folder, MENDS="0")
    reviewed(bench)
    for number in (1, 2, 3):
        claude_will(bench, number, FAULTY)
    assert small(bench, tasks=("jam-jars", "jam-lids")) == 0
    assert claude_runs(bench) == 3
    assert [(number, task) for _maker, number, do, task in done(bench) if do == "ask"] == [(0, "jam-jars"), (0, "jam-lids"), (1, "jam-jars")]


def test_a_task_without_a_review_is_mended_as_before_beside_one_with(bench):
    write_conf(bench.folder, MENDS="1")
    reviewed(bench)
    for number, files in enumerate((RIGHT, FAULTY, RIGHT, RIGHT), start=1):
        claude_will(bench, number, files)
    assert small(bench, tasks=("jam-jars", "jam-lids")) == 0
    assert faults(bench, "small", 1, "jam-jars") == SENT
    assert faults(bench, "small", 1, "jam-lids") == MEND + FAULTS


def test_an_answer_that_cannot_be_used_still_has_its_one_mend_and_is_told_why(bench):
    write_conf(bench.folder, MENDS="1")
    reviewed(bench)
    claude_will(bench, 1, {})
    claude_will(bench, 2, RIGHT)
    assert small(bench) == 0
    assert done(bench) == [("small", 0, "ask", "jam-jars"), ("small", 1, "ask", "jam-jars"), ("small", 1, "mark", "jam-jars")]
    assert faults(bench, "small", 1) == f"{SENT}\n# What is still wrong\n\nYour last answer could not be used: it changes nothing.\n"


def _folder_instead(path):
    path.mkdir()


@pytest.mark.parametrize("make, problem", [
    (lambda path: path.write_text("", encoding="utf-8"), " is empty."),
    (lambda path: path.write_text("<!-- only a note -->\n", encoding="utf-8"), " is empty."),
    (lambda path: path.write_text("<!-- never closed\nwords\n", encoding="utf-8"),
     " begins with <!--, a note that is never closed: close it with -->, or take it out."),
    (lambda path: path.write_bytes(b"\xff"), " is not UTF-8 text."),
    (lambda path: path.write_text("See tests/test_hidden.py.\n", encoding="utf-8"),
     " names a kept-back test (test_hidden), and makers are sent it: take that out."),
    (_folder_instead, " is not a plain file."),
])
def test_a_review_that_cannot_be_sent_is_refused_before_anything_is_asked(bench, capsys, make, problem):
    _check_refused(bench, capsys, make, problem)


@pytest.mark.parametrize("text", [
    "Put the count right.\n<!-- a note for ourselves -->\n",
    "<!-- the head note -->\nPut the count right. <!-- and this one, never closed\n",
])
def test_a_note_further_down_a_review_is_refused_since_it_would_be_sent(bench, capsys, text):
    _check_refused(bench, capsys, lambda path: path.write_text(text, encoding="utf-8"),
                   " holds <!-- further down, which the makers would be sent: only a note at its very head is taken off. Take it out.")


def _check_refused(bench, capsys, make, problem):
    path = bench.folder / "tasks" / "jam-lids" / "review.md"
    make(path)
    assert bench.replay(now=fixed_now) == 2
    assert capsys.readouterr().err == f"replay: {path}{problem}\n"
    assert (claude_runs(bench), coder_runs(bench)) == (0, 0)


@pytest.mark.parametrize("before, after", [(None, REVIEW), (REVIEW, "Something else.\n"), (REVIEW, None)])
def test_a_review_added_changed_or_taken_away_stops_a_replay_that_has_begun(bench, capsys, before, after):
    write_conf(bench.folder, MENDS="1")
    path = bench.folder / "tasks" / "jam-jars" / "review.md"
    if before:
        reviewed(bench, before)
    claude_will(bench, 1, RIGHT)
    claude_will(bench, 2, RIGHT)
    assert small(bench) == 0
    capsys.readouterr()
    if after:
        reviewed(bench, after)
    else:
        os.remove(path)
    assert small(bench) == 28
    assert "the task jam-jars is not as it was" in capsys.readouterr().err


def test_the_review_is_not_copied_where_the_marking_is_made(bench):
    write_conf(bench.folder, MENDS="1")
    reviewed(bench)
    claude_will(bench, 1, RIGHT)
    claude_will(bench, 2, RIGHT)
    assert small(bench) == 0
    assert (bench.work / "faults" / "small" / "jam-jars-1.md").exists()
    assert not list((bench.work / "marking").rglob("review.md"))


def test_a_review_mend_that_was_not_done_is_asked_again_and_the_first_answer_is_not(bench):
    write_conf(bench.folder, MENDS="1")
    reviewed(bench)
    claude_will(bench, 1, RIGHT)
    claude_will(bench, 2, end=False)
    claude_will(bench, 3, RIGHT)
    assert small(bench) == 26
    assert small(bench) == 0
    assert claude_runs(bench) == 3
    assert [(step["round"], step["do"]) for step in steps(bench)] == [(0, "ask"), (0, "mark"), (1, "ask"), (1, "mark")]
    assert stdin(bench, 3) == FIRST_QUESTION + "\n" + SENT


def test_the_dry_run_says_which_tasks_have_a_review(bench, capsys):
    write_conf(bench.folder, MENDS="0")
    reviewed(bench)
    assert bench.replay("--only", "small", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "with a review: jam-jars (one mend each, whether its tests pass or not, and no other)\n" in out
    assert "no mends but that: at most 3 answers, each marked on the server\n" in out
    assert "Claude: at most 3 calls, USD 1.50 if each spent its whole cap" in out


def reviewed_work(work, steps_):
    make_work(work, steps_, makers="flash small")
    began = json.loads((work / "replay.json").read_text(encoding="utf-8"))
    began["tasks"]["jam-jars"] = {"review": "a sum"}
    write(work, {"replay.json": json.dumps(began)})
    return work


# jam-jars has a review: flash passes both times; small passes at first and is not yet mended. jam-lids has none.
STEPS = [
    asked("flash", 0, "jam-jars"), mark("flash", 0, "jam-jars", True, (1, 1)),
    asked("flash", 1, "jam-jars", letter="B"), mark("flash", 1, "jam-jars", True, (2, 0), letter="B"),
    asked("flash", 0, "jam-lids"), mark("flash", 0, "jam-lids", True),
    asked("small", 0, "jam-jars", letter="D"), mark("small", 0, "jam-jars", True, (0, 2), letter="D"),
]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_table_tells_the_answer_as_first_given_and_after_review(tmp_path, capsys):
    work = reviewed_work(tmp_path / "work", STEPS)
    arrives(work, "jam-jars", "B")
    assert table(work) == 0
    out = capsys.readouterr().out
    assert """\
When the given tests passed, with nothing else broken:
          flash         small
jam-jars  first answer  first answer
jam-lids  first answer  not done

""" in out
    flash_cell = "passes, kept-back 1 of 2 -> passes, kept-back 2 of 2"
    assert ("Tasks with a review, each answer as first given -> after the review:\n"
            f"          {'flash'.ljust(len(flash_cell))}  small\n"
            f"jam-jars  {flash_cell}  passes, kept-back 0 of 2 -> -\n") in out
    assert "tasks in which every kept-back test passes as first given, of those reviewed  0" in out
    said = as_json(work, capsys)
    assert said["reviewed"] == ["jam-jars"]
    assert said["totals"]["flash"]["tasks in which every kept-back test passes as first given, of those reviewed"] == 0
    assert said["totals"]["flash"]["tasks in which every kept-back test passes"] == 2


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_answer_the_review_broke_is_not_passed_by_the_end_but_was_at_first(tmp_path, capsys):
    work = reviewed_work(tmp_path / "work", [
        asked("flash", 0, "jam-jars"), mark("flash", 0, "jam-jars", True), asked("flash", 1, "jam-jars", letter="B"),
        mark("flash", 1, "jam-jars", False, letter="B"),
        asked("small", 0, "jam-jars", letter="D"), mark("small", 0, "jam-jars", False, letter="D"),
        asked("small", 1, "jam-jars", letter="E"), mark("small", 1, "jam-jars", True, letter="E")])
    said = as_json(work, capsys)
    assert (said["tasks"]["jam-jars"]["flash"]["result"], said["tasks"]["jam-jars"]["small"]["result"]) == ("first answer", "after 1 mend")
    difference = said["differences"][0]
    assert difference["at the first answer"] == {"both": 0, "only flash": 1, "only small": 0, "neither": 0}
    assert difference["by the end"] == {"both": 0, "only flash": 0, "only small": 1, "neither": 0}


def test_an_answer_of_a_reviewed_task_that_cannot_be_used_or_is_not_marked_yet_is_said_so(tmp_path, capsys):
    work = reviewed_work(tmp_path / "work", [
        asked("flash", 0, "jam-jars", cannot_be_used="it changes nothing", changed=[]), asked("flash", 1, "jam-jars", letter="B")])
    assert table(work) == 0
    assert "jam-jars  cannot be used -> -  - -> -\n" in capsys.readouterr().out


def test_without_a_review_the_table_says_nothing_of_one(tmp_path, capsys):
    work = make_work(tmp_path / "work", STEPS)
    assert table(work) == 0
    assert "review" not in capsys.readouterr().out
    assert "reviewed" not in as_json(work, capsys)


waiting_for_the_table = pytest.mark.xfail(strict=True, reason="waiting for the code")


@waiting_for_the_table
def test_the_table_says_when_the_given_tests_first_passed_whether_a_review_came_after_or_not(tmp_path, capsys):
    tasks = ("at-once", "by-the-review", "never")
    found = []
    for maker, letters in (("flash", "AB"), ("small", "DE")):
        for task, first, after in (("at-once", True, True), ("by-the-review", False, True), ("never", False, False)):
            found += [asked(maker, 0, task, letter=letters[0]), mark(maker, 0, task, first, letter=letters[0]),
                      asked(maker, 1, task, letter=letters[1]), mark(maker, 1, task, after, letter=letters[1])]
    work = make_work(tmp_path / "work", found, tasks=tasks)
    began = json.loads((work / "replay.json").read_text(encoding="utf-8"))
    began["tasks"] = {task: {"review": "a sum"} for task in tasks}
    write(work, {"replay.json": json.dumps(began)})
    assert table(work) == 0
    out = capsys.readouterr().out
    assert ("When the given tests passed, with nothing else broken:\n"
            "               flash         small\n"
            "at-once        first answer  first answer\n"
            "by-the-review  after 1 mend  after 1 mend\n"
            "never          not           not\n") in out
    assert "by the end both 2, only flash 0, only small 0, neither 1; at the first answer both 1, only flash 0, only small 0, neither 2\n" in out
    said = as_json(work, capsys)
    assert said["totals"]["flash"]["results"] == {"first answer": 1, "after 1 mend": 1, "after 2 mends": 0, "not": 1, "unsteady": 0,
                                                  "not done": 0}


def _how_the_coder_was_asked(tmp_path, capsys, settings=None, **kept):
    work = make_work(tmp_path / "work", [asked("flash", 0, "jam-jars", **kept), mark("flash", 0, "jam-jars", True)])
    began = json.loads((work / "replay.json").read_text(encoding="utf-8"))
    began["settings"].update({"KIND_flash": "coder", "KIND_small": "claude", **(settings or {})})
    write(work, {"replay.json": json.dumps(began)})
    assert table(work) == 0
    out = capsys.readouterr().out
    line = out.split("How the coders were asked:\nflash: one answer after another\n")[1].split("\n")[0]
    return line, as_json(work, capsys)["thinking"]["flash"]


@pytest.mark.parametrize("settings, kept, said, think", [
    pytest.param({}, {"sampling": {"seed": 57, "reasoning_effort": "high"}, "think": False}, "sent reasoning_effort=high",
                 "reasoning_effort=high", marks=waiting_for_the_table),
    pytest.param({}, {"sampling": {"reasoning_effort": "low"}, "think": True}, "with thinking, sent reasoning_effort=low",
                 "on, reasoning_effort=low", marks=waiting_for_the_table),
    pytest.param({}, {"sampling": {"seed": 57}, "think": True}, "with thinking", "on", marks=waiting_for_the_table),
    ({}, {"sampling": {"seed": 57}, "think": False}, "without thinking", "off"),
    ({"THINK_flash": "on"}, {}, "with thinking", "on"),
    pytest.param({}, {}, "thinking not known", "not known", marks=waiting_for_the_table),
])
def test_the_table_says_what_was_sent_of_a_coders_thinking_and_not_known_where_nothing_does(tmp_path, capsys, settings, kept, said, think):
    assert _how_the_coder_was_asked(tmp_path, capsys, settings, **kept) == (f"flash: {said}", think)
