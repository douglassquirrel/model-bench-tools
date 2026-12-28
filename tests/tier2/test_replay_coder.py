"""Tier 2: replay asking in-house-tools' coder for its first answers (PLAN.md, "replay", step 3; CLAUDE.md, rule L1), against stand-ins
for lmt-code and git. No model is ever asked."""

import json
import os
import time

import pytest
from conftest import fixed_now
from replays import (
    LMT_CODE,
    claude_runs,
    claude_will,
    coder_runs,
    coder_will,
    make_bench,
    marked_by_content,
    write_conf,
)
from tasks import BEFORE, GOOD

FIXED = {"jam/spread.py": GOOD}


@pytest.fixture
def bench(tmp_path, monkeypatch):
    made = make_bench(tmp_path, monkeypatch)
    marked_by_content(made, monkeypatch)
    write_conf(made.folder, MENDS="0")
    return made


def ask(bench, *arguments):
    return bench.replay("--only", "flash", *arguments, now=fixed_now)


def steps(bench):
    """The answers on record; their markings are test_replay_mark.py's."""
    path = bench.work / "steps.jsonl"
    found = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    return [step for step in found if step["do"] == "ask"]


def card(bench):
    from modelbenchtools.replaymoney import card_seconds

    return float(card_seconds(str(bench.work)).spent)


def seen(bench, name, number):
    return (bench.stub / f"coder-{name}-{number}.log").read_text(encoding="utf-8")


def test_a_coder_is_asked_each_task_once_and_the_claudes_after_it(bench, capsys):
    for number in (1, 2):
        coder_will(bench, number)
        claude_will(bench, number, FIXED)
    assert bench.replay(now=fixed_now) == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert [(step["maker"], step["task"], step["letter"]) for step in steps(bench)] == [
        ("flash", "jam-jars", "A"), ("flash", "jam-lids", "A"), ("small", "jam-jars", "D"), ("small", "jam-lids", "D")]
    assert ("flash jam-jars: asking\nflash jam-lids: asking\nflash jam-jars: answered, 84 seconds of the card (61 waiting for it): "
            "jam/spread.py\n") in out
    assert out.endswith("4 answers asked for and 4 marked, nothing left to do; USD 0.04 spent in this replay, of at most 5.00; 168 seconds of "
                        "the card, of at most 3600\n")
    assert bench.replay(now=fixed_now) == 0
    assert (coder_runs(bench), claude_runs(bench)) == (2, 2)


def test_a_coder_is_sent_exactly_this_in_a_checkout_of_the_tree_alone(bench):
    coder_will(bench, 1)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert seen(bench, "args", 1).splitlines() == [
        "write", "--task", f"{bench.folder}/tasks/jam-jars/task.md", "--file", "A file of the repository=tests/test_jars.py", "--file",
        "A file of the repository=jam/__init__.py", "--change", "jam/spread.py", "--who", "jam-bench", "--service", "flash-svc",
        "--limit", "9m", "--settings", f"{bench.home}/projects/servers/servers.conf", "--server", "invented", "--profiles",
        f"{bench.home}/profiles.conf", "--out", f"{bench.work}/answers/flash/jam-jars"]
    assert seen(bench, "tree", 1).splitlines() == ["./jam/__init__.py", "./jam/spread.py", "./tests/test_jars.py",
                                                   "./tests/test_slices.py"]
    copy = seen(bench, "cwd", 1).strip()
    assert not copy.startswith(str(bench.folder)) and not copy.startswith(str(bench.work)) and not os.path.exists(copy)
    everything = "".join(seen(bench, name, 1) for name in ("args", "tree"))
    for word in ("hidden", "no_jam", "kept", "good", "proof"):
        assert word not in everything


def test_the_checkout_is_made_with_nothing_of_this_machines_git(bench, monkeypatch):
    monkeypatch.setenv("GIT_DIR", "/nowhere")
    bench.steer("git-note-env", "")
    coder_will(bench, 1)
    assert ask(bench, "--tasks", "jam-jars") == 0
    calls = (bench.stub / "git-calls.log").read_text(encoding="utf-8").splitlines()
    assert calls[-3:] == ["init -q --template=", "add --all --force", "commit -q --no-verify -m The repository as it was"]
    assert (bench.stub / "git-env.log").read_text(encoding="utf-8").splitlines() == [
        "GIT_AUTHOR_DATE=2000-01-01T00:00:00Z", "GIT_AUTHOR_EMAIL=replay@localhost", "GIT_AUTHOR_NAME=replay",
        "GIT_COMMITTER_DATE=2000-01-01T00:00:00Z", "GIT_COMMITTER_EMAIL=replay@localhost", "GIT_COMMITTER_NAME=replay",
        "GIT_CONFIG_GLOBAL=/dev/null", "GIT_CONFIG_NOSYSTEM=1"]


def test_a_checkout_that_cannot_be_made_is_said_plainly_and_nothing_is_asked(bench, monkeypatch, capsys):
    from modelbenchtools import replaycoder

    monkeypatch.setattr(replaycoder, "GIT", "/nowhere/git")
    assert ask(bench) == 20
    assert capsys.readouterr().err == ("replay: flash jam-jars: its copy could not be made a git checkout, which lmt-code needs (git init "
                                       "failed). Nothing was asked.\n")
    assert coder_runs(bench) == 0 and card(bench) == 0


def test_what_is_kept_of_an_answer_comes_from_lmt_codes_own_record(bench):
    coder_will(bench, 1, undefined=["pots (line 9)"], exit_code=27)
    assert ask(bench, "--tasks", "jam-jars") == 0
    step, = steps(bench)
    seconds = [step.pop(name) for name in ("seconds", "seconds_to_prepare", "seconds_to_take_in")]
    assert all(isinstance(value, float) and 0 <= value < 30 for value in seconds)
    assert step.pop("sent")[:2] == [LMT_CODE, "write"]
    assert step == {
        "maker": "flash", "round": 0, "do": "ask", "task": "jam-jars", "letter": "A", "start": "2026-12-06T17:30:05Z", "asked": 1,
        "record": "answers/flash/jam-jars/record.jsonl", "model": "flash", "service": "flash-svc",
        "sampling": {"seed": 57, "temperature": 0.6}, "think": False, "format": "marks", "exit": 27, "parses": True,
        "undefined": ["pots (line 9)"], "asked_again_by_lmt_code": False, "waited": 61.5, "ran": 84.2, "answered_in": 80.1, "counted_at_limit": False, "asked_in": "marks",
        "together": 1, "server": None,
        "tokens": {"input": 1200, "output": 300}, "changed": ["jam/spread.py"], "gone": [], "cannot_be_used": None}
    assert (bench.work / "arrived/jam-jars/A/jam/spread.py").read_text(encoding="utf-8") == GOOD


def test_two_askings_in_one_call_are_added_up_and_said(bench):
    coder_will(bench, 1, exit_code=0)
    first = {"tool": "lmt-code", "step": "write", "round": 1, "waited_s": 10.0, "ran_s": 20.0, "answer_s": 5.0, "tokens_in": 1, "tokens_out": 2,
             "exit": 20, "unusable": "no marks"}
    last = json.loads((bench.stub / "coder-record-1").read_text(encoding="utf-8"))
    bench.steer("coder-record-1", json.dumps(first) + "\n" + json.dumps({**last, "again": True}) + "\n")
    assert ask(bench, "--tasks", "jam-jars") == 0
    step, = steps(bench)
    assert step["asked_again_by_lmt_code"] is True and step["cannot_be_used"] is None
    assert (step["waited"], step["ran"], step["answered_in"], step["tokens"]) == (71.5, 104.2, 85.1, {"input": 1201, "output": 302})
    assert card(bench) == 104.2


@pytest.mark.parametrize("code", [0, 21, 27])
def test_a_changed_module_is_an_answer_whatever_lmt_code_found_in_it(bench, code):
    coder_will(bench, 1, module="def (:\n", exit_code=code, parses=code != 21)
    assert ask(bench, "--tasks", "jam-jars") == 0
    step, = steps(bench)
    assert (step["exit"], step["parses"], step["cannot_be_used"]) == (code, code != 21, None)
    assert (bench.work / "arrived/jam-jars/A/jam/spread.py").read_text(encoding="utf-8") == "def (:\n"


@pytest.mark.parametrize("code, record, why", [
    (20, {"unusable": "it has no marks"}, "lmt-code could not use it, asked twice: it has no marks"),
    (3, {"unusable": "cut at its room", "cut": 1}, "it was cut at the room lmt-code gives an answer"),
])
def test_an_answer_lmt_code_cannot_use_is_the_makers_own(bench, capsys, code, record, why):
    coder_will(bench, 1, module=None, exit_code=code, usable=False, parses=None, **record)
    assert ask(bench, "--tasks", "jam-jars") == 0
    step, = steps(bench)
    assert (step["cannot_be_used"], step["changed"]) == (why, [])
    assert f"flash jam-jars: answered, 84 seconds of the card (61 waiting for it), and cannot be used: {why}\n" in capsys.readouterr().out
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert coder_runs(bench) == 1


def test_a_module_given_back_as_it_was_changes_nothing(bench):
    coder_will(bench, 1, module=BEFORE)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert steps(bench)[0]["cannot_be_used"] == "it changes nothing"


@pytest.mark.parametrize("code, seconds, words", [
    (2, 0, "it did not take the command"), (10, 0, "its profiles file or its service is not right"),
    (11, 0, "a file it was given is not right"), (12, 0, "the server's settings are not right"),
    (13, 0, "the server cannot be reached"), (14, 0, "copying to the server failed"),
    (15, 540, "the job on the card did not end well"), (16, 540, "copying the answer home failed"),
    (17, 540, "the connection was lost while the job ran"), (26, 0, "it has had its two mends"),
    (130, 540, "it was interrupted"), (99, 540, "it ended with an exit replay does not know"),
])
def test_an_end_that_gives_no_answer_is_not_done_and_asked_again(bench, capsys, code, seconds, words):
    coder_will(bench, 1, module=None, exit_code=code, record=False, said="lmt-batch: first\nlmt-batch: the reason\n")
    coder_will(bench, 2)
    assert ask(bench) == 26
    out, err = capsys.readouterr()
    counted = "; a whole limit is counted, 540 seconds, since what the card ran is not known" if seconds else ""
    assert f"flash jam-jars: not done: {words} (lmt-code exit {code}: lmt-batch: the reason){counted}\n" in out
    assert err.startswith("replay: 1 step is not done (flash jam-jars), and is held against no maker")
    assert [step["task"] for step in steps(bench)] == ["jam-lids"]
    assert card(bench) == pytest.approx(seconds + 84.2)
    assert (bench.work / "answers/flash/jam-jars-0-call-1.txt").read_text(encoding="utf-8").endswith("the reason\n")
    coder_will(bench, 3)
    assert ask(bench) == 0
    assert steps(bench)[1]["asked"] == 2


def test_an_answer_that_failed_on_the_card_is_not_done_though_the_card_ran(bench, capsys):
    coder_will(bench, 1, module=None, exit_code=3, usable=False, unusable="failed: no answer", ran_s=30.0)
    assert ask(bench, "--tasks", "jam-jars") == 26
    assert "flash jam-jars: not done: the question failed on the card (lmt-code exit 3)\n" in capsys.readouterr().out
    assert card(bench) == 30.0


def test_a_job_whose_time_lmt_code_did_not_see_counts_its_whole_limit_and_says_so(bench, capsys):
    coder_will(bench, 1, waited_s=None, ran_s=None)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert ("flash jam-jars: answered, 540 seconds of the card (its whole limit, since what it ran is not known): jam/spread.py\n"
            in capsys.readouterr().out)
    step, = steps(bench)
    assert card(bench) == 540 and step["counted_at_limit"] is True
    assert (step["ran"], step["waited"], step["answered_in"]) == (None, None, 80.1)


@pytest.mark.parametrize("code", [15, 130])
def test_a_job_whose_end_was_not_seen_counts_its_whole_limit_and_the_ceiling_stops_there(bench, capsys, code):
    write_conf(bench.folder, MENDS="0", CARD_SECONDS_CEILING="1080")
    coder_will(bench, 1, module=None, exit_code=code, ran_s=None, answer_s=0.0, usable=False)
    assert ask(bench, "--tasks", "jam-jars") == 26
    assert ask(bench) == 29
    assert card(bench) == 540 and coder_runs(bench) == 1
    assert "half of CARD_SECONDS_CEILING is used (540 seconds of 1080)" in capsys.readouterr().err


def test_each_job_of_a_call_whose_time_is_not_known_counts_its_limit(bench):
    coder_will(bench, 1)
    seen = json.loads((bench.stub / "coder-record-1").read_text(encoding="utf-8"))
    bench.steer("coder-record-1", json.dumps({**seen, "ran_s": None, "answer_s": 0.0}) + "\n" + json.dumps({**seen, "again": True}) + "\n")
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert card(bench) == 540 + 84.2 and steps(bench)[0]["counted_at_limit"] is True


def a_first_asking(bench, exit_code):
    """lmt-code asked once, could not use the answer, asked again by itself, and ended with exit_code before it wrote a line for that."""
    coder_will(bench, 1, module=None, exit_code=exit_code, usable=False, parses=None)
    first = json.loads((bench.stub / "coder-record-1").read_text(encoding="utf-8"))
    bench.steer("coder-record-1", json.dumps({**first, "exit": 20}) + "\n")


@pytest.mark.parametrize("code, words", [(16, "copying the answer home failed"), (17, "the connection was lost while the job ran")])
def test_a_second_asking_that_is_lost_counts_its_limit_on_top_of_the_first(bench, capsys, code, words):
    a_first_asking(bench, code)
    assert ask(bench, "--tasks", "jam-jars") == 26
    assert card(bench) == pytest.approx(84.2 + 540)
    assert (f"flash jam-jars: not done: {words} (lmt-code exit {code}); a whole limit is counted, 540 seconds, since what the card ran is not "
            "known\n") in capsys.readouterr().out


def test_the_ceiling_stops_at_a_second_asking_that_is_lost(bench, capsys):
    write_conf(bench.folder, CARD_SECONDS_CEILING="1164")
    a_first_asking(bench, 17)
    assert ask(bench, "--past-half", "--tasks", "jam-jars") == 26
    assert ask(bench, "--past-half") == 30
    assert "624 seconds of the card are used, and the next job may take 540" in capsys.readouterr().err
    assert coder_runs(bench) == 1


def test_a_second_asking_that_could_not_begin_counts_nothing(bench):
    a_first_asking(bench, 13)
    assert ask(bench, "--tasks", "jam-jars") == 26
    assert card(bench) == 84.2


def test_two_askings_that_each_have_their_line_count_what_they_say(bench):
    a_first_asking(bench, 15)
    first = json.loads((bench.stub / "coder-record-1").read_text(encoding="utf-8"))
    bench.steer("coder-record-1", json.dumps(first) + "\n" + json.dumps({**first, "again": True, "ran_s": 10.0, "exit": 15}) + "\n")
    assert ask(bench, "--tasks", "jam-jars") == 26
    assert card(bench) == pytest.approx(94.2)


def test_a_job_that_the_card_never_took_counts_nothing(bench):
    coder_will(bench, 1, module=None, exit_code=15, card_job=None, waited_s=None, ran_s=None, answer_s=0.0, usable=False)
    assert ask(bench, "--tasks", "jam-jars") == 26
    assert card(bench) == 0


def test_an_answer_that_was_home_already_costs_nothing_more(bench):
    coder_will(bench, 1, module=None, exit_code=17, record=False)
    assert ask(bench, "--tasks", "jam-jars") == 26
    coder_will(bench, 2, record=False)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert card(bench) == 540
    step, = steps(bench)
    assert step["model"] is None and step["cannot_be_used"] is None


def test_two_ends_in_a_row_with_no_answer_stop_the_replay(bench, capsys):
    for number in (1, 2):
        coder_will(bench, number, module=None, exit_code=13, record=False)
    assert bench.replay(now=fixed_now) == 26
    assert "two calls in a row ended badly" in capsys.readouterr().err
    assert claude_runs(bench) == 0


def test_at_half_the_cards_ceiling_it_stops_until_it_is_told_to_go_on(bench, capsys):
    write_conf(bench.folder, CARD_SECONDS_CEILING="1000")
    coder_will(bench, 1, ran_s=500.0)
    coder_will(bench, 2, ran_s=1.0)
    assert ask(bench) == 30
    assert capsys.readouterr().err == ("replay: 500 seconds of the card are used, and the next job may take 540, which would pass "
                                       "CARD_SECONDS_CEILING (1000): raise it to go on.\n")
    write_conf(bench.folder, CARD_SECONDS_CEILING="1040")
    coder_will(bench, 2, ran_s=1.0)
    assert ask(bench) == 0
    assert coder_runs(bench) == 2


def test_at_half_of_a_larger_ceiling_it_asks_first(bench, capsys):
    write_conf(bench.folder, CARD_SECONDS_CEILING="1200")
    coder_will(bench, 1, ran_s=600.0)
    coder_will(bench, 2)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert ask(bench) == 29
    assert capsys.readouterr().err == ("replay: half of CARD_SECONDS_CEILING is used (600 seconds of 1200), so it stops here and asks: to go "
                                       "on, run the same command with --past-half.\n")
    assert ask(bench, "--past-half") == 0


def test_the_claudes_money_does_not_stop_a_coder_nor_the_card_a_claude(bench):
    write_conf(bench.folder, CARD_SECONDS_CEILING="700", USD_CEILING="2")
    coder_will(bench, 1, ran_s=690.0)
    claude_will(bench, 1, FIXED)
    assert bench.replay("--tasks", "jam-jars", now=fixed_now) == 0


@pytest.mark.parametrize("signal, code", [("INT", 130), ("TERM", 143), ("HUP", 129)])
def test_a_run_that_is_stopped_leaves_no_lmt_code_and_no_copy_and_carries_on(bench, capsys, signal, code):
    bench.steer("coder-stop-me-1", f"{os.getpid()} {signal}\n")
    began = time.monotonic()
    assert ask(bench, "--tasks", "jam-jars") == code
    # The stand-in ends by itself after 30 seconds: it was ended before that.
    assert time.monotonic() - began < 15
    assert "replay: stopped; what was done is kept" in capsys.readouterr().err
    assert steps(bench) == [] and card(bench) == 540
    assert not os.path.exists(seen(bench, "cwd", 1).strip())
    with pytest.raises(ProcessLookupError):
        os.kill(int(seen(bench, "pid", 1)), 0)
    coder_will(bench, 2)
    assert ask(bench, "--tasks", "jam-jars") == 0


def test_a_mend_is_asked_with_the_faults_and_read_from_its_own_round(bench):
    from modelbenchtools import replaycoder
    from modelbenchtools.replaycommands import Answers
    from modelbenchtools.replaycopy import fresh_copy
    from modelbenchtools.replayfolder import read_replay
    from modelbenchtools.roundconf import read_machine

    coder_will(bench, 1)
    assert ask(bench, "--tasks", "jam-jars") == 0
    replay = read_replay(str(bench.folder), str(bench.home))
    answers = Answers(replay.conf, read_machine(replay.conf.settings, str(bench.home)), str(bench.work), replay.makers[0],
                      replay.tasks[0])
    coder_will(bench, 2, module="x = 2\n", mended=1, ran_s=10.0)
    with fresh_copy(answers.past.task) as copy, replaycoder.asking(answers, 1, copy, str(bench.work / "said.txt")) as wait:
        ended = wait()
        with open(os.path.join(copy, "jam", "spread.py"), encoding="utf-8") as handle:
            assert handle.read() == "x = 2\n"
    words = seen(bench, "args", 2).splitlines()
    assert words[0] == "mend" and words[-2:] == ["--faults", f"{bench.work}/faults/flash/jam-jars-1.md"]
    assert (ended.problem, ended.unusable, ended.card, ended.kept["ran"]) == ("", None, 10.0, 10.0)


def test_a_limit_over_the_cards_ceiling_is_refused(bench, capsys):
    write_conf(bench.folder, LIMIT_flash="2h")
    assert bench.dry() == 2
    assert "LIMIT_flash is over CARD_SECONDS_CEILING, so no job could begin; fix" in capsys.readouterr().err


def test_a_dry_run_says_what_the_card_has_run(bench, capsys):
    coder_will(bench, 1)
    assert ask(bench, "--tasks", "jam-jars") == 0
    capsys.readouterr()
    assert bench.dry() == 0
    assert "\nthe card so far: 84 seconds in 1 call\n" in capsys.readouterr().out


def test_a_cut_answer_that_was_home_already_costs_nothing_more(bench):
    coder_will(bench, 1, module=None, exit_code=17, record=False)
    assert ask(bench, "--tasks", "jam-jars") == 26
    # The line for it is there from before this call, and this call adds none.
    record = bench.work / "answers" / "flash" / "jam-jars" / "record.jsonl"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"tool": "lmt-code", "step": "write", "round": 1, "cut": 1, "exit": 3}) + "\n", encoding="utf-8")
    coder_will(bench, 2, module=None, exit_code=3, record=False)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert steps(bench)[0]["cannot_be_used"] == "it was cut at the room lmt-code gives an answer"
    assert card(bench) == 540


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_service_file_of_another_model_that_card_cannot_use_stops_no_replay(bench):
    bench.steer("services-true", "")
    coder_will(bench, 1)
    assert ask(bench, "--tasks", "jam-jars") == 0


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_coder_whose_service_file_cannot_be_used_is_refused_with_why(bench, capsys):
    bench.steer("services-true", "")
    bench.steer("services.json", json.dumps({"services": [], "unusable": [{"name": "flash-svc", "why": "its files are gone"}]}))
    assert ask(bench, "--tasks", "jam-jars") == 25
    assert "cannot be used: its files are gone" in capsys.readouterr().err
