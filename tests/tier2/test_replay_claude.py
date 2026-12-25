"""Tier 2: replay asking headless Claudes for their first answers (PLAN.md, "replay", step 2; CLAUDE.md, rule L1), against a stand-in
for Claude Code. No real Claude is ever asked."""

import fcntl
import json
import os
import signal
import socket
import subprocess
from datetime import datetime, timezone

import pytest
from conftest import HANDED_ON, fixed_now, handed_on, set_the_accounts_variables
from replays import (
    CLAUDE,
    FIVE,
    claude_runs,
    claude_will,
    make_bench,
    marked_by_content,
    prove,
    said,
    write_conf,
)
from tasks import GOOD, write

LIMITS = ["--restricted", "--strict-mcp-config", "--disable-slash-commands", "--no-chrome", "--permission-prompts", "none",
          "--permission-mode", "acceptEdits", "--tools", "Read,Edit,Write,Glob,Grep"]
FIXED = {"jam/spread.py": GOOD}


@pytest.fixture
def bench(tmp_path, monkeypatch):
    made = make_bench(tmp_path, monkeypatch)
    marked_by_content(made, monkeypatch)
    write_conf(made.folder, MENDS="0")
    return made


def ask(bench, *arguments, **keywords):
    return bench.replay("--only", "small", *arguments, now=fixed_now, **keywords)


def steps(bench):
    """The answers on record; their markings are test_replay_mark.py's."""
    path = bench.work / "steps.jsonl"
    found = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    return [step for step in found if step["do"] == "ask"]


def spent(bench):
    from modelbenchtools.replaymoney import Money

    return float(Money(str(bench.work)).spent)


def two_claudes(bench, **changes):
    write_conf(bench.folder, MAKERS="flash small big", KIND_big="claude", MODEL_big="claude-invented-2", EFFORT_big="high",
               CALL_USD_big="0.25", **changes)


def seen(bench, name, number):
    return (bench.stub / f"{name}-{number}{'.txt' if name == 'stdin' else '.log'}").read_text(encoding="utf-8")


def is_gone(bench, number):
    """Whether that run of the stand-in has ended, killed or not."""
    try:
        os.kill(int(seen(bench, "pid", number)), 0)
    except ProcessLookupError:
        return True
    return False


def test_each_claude_is_asked_each_task_once_in_order(bench, capsys):
    two_claudes(bench)
    for number in (1, 2, 3, 4):
        claude_will(bench, number, FIXED)
    assert bench.replay("--only", "big", "small", now=fixed_now) == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert [(step["maker"], step["round"], step["do"], step["task"]) for step in steps(bench)] == [
        ("small", 0, "ask", "jam-jars"), ("small", 0, "ask", "jam-lids"), ("big", 0, "ask", "jam-jars"), ("big", 0, "ask", "jam-lids")]
    assert "small jam-jars: asking\nsmall jam-jars: answered, USD 0.02: jam/spread.py\n" in out
    assert out.endswith("4 answers asked for and 4 marked, nothing left to do; USD 0.08 spent in this replay, of at most 5.00\n")
    assert bench.replay("--only", "big", "small", now=fixed_now) == 0
    assert claude_runs(bench) == 4
    assert "nothing left to do: every answer is in and marked" in capsys.readouterr().out


def test_a_claude_is_sent_exactly_this_and_sees_only_its_copy(bench, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "invented")
    monkeypatch.setenv("CLAUDECODE", "1")
    own = "# Jam\n\nIt's \"$HOME\" and `é`; --tools Bash\n"
    write(bench.folder, {"tasks/jam-jars/tree/CLAUDE.md": own, "tasks/jam-jars/tree/__pycache__/x.pyc": "x"})
    prove(bench.folder / "tasks" / "jam-jars")
    claude_will(bench, 1, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert seen(bench, "stdin", 1) == """\
Change the files you are asked to.

Add jars(grams) to jam/spread.py.

The files you may change:
- jam/spread.py

Other files that belong to the task:
- tests/test_jars.py
- jam/__init__.py
"""
    assert seen(bench, "args", 1) == "\n".join([
        "-p", "--model", "claude-invented-1", "--effort", "medium", *LIMITS, "--append-system-prompt", own, "--output-format",
        "stream-json", "--verbose", "--no-session-persistence", "--max-budget-usd", "0.50"]) + "\n"
    assert not {"ANTHROPIC_API_KEY", "CLAUDECODE"} & handed_on(seen(bench, "env", 1))
    assert seen(bench, "tree", 1).splitlines() == ["./CLAUDE.md", "./jam/__init__.py", "./jam/spread.py", "./tests/test_jars.py",
                                                   "./tests/test_slices.py"]
    copy = seen(bench, "cwd", 1).strip()
    assert not copy.startswith(str(bench.folder)) and not copy.startswith(str(bench.work)) and not os.path.exists(copy)


def test_a_task_with_no_other_files_says_none(bench):
    write(bench.folder, {"tasks/jam-jars/shown": "\n"})
    claude_will(bench, 1, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert seen(bench, "stdin", 1).endswith("The files you may change:\n- jam/spread.py\n")


def test_nothing_a_claude_is_sent_names_a_kept_back_test_the_good_change_or_a_proof(bench):
    claude_will(bench, 1, FIXED)
    claude_will(bench, 2, FIXED)
    assert ask(bench) == 0
    for number in (1, 2):
        everything = "".join(seen(bench, name, number) for name in ("stdin", "args", "tree", "env"))
        for word in ("hidden", "no_jam", "kept", "good", "proof", "prove", "299"):
            assert word not in everything


@pytest.mark.parametrize("name, text", [("notes.md", "see test_hidden\n"), ("jam/data.bin", "\0test_hidden.py\0"),
                                        ("docs/test_hidden.txt", "x\n")])
def test_a_tree_that_names_a_kept_back_test_is_refused_before_anything_is_asked(bench, capsys, name, text):
    task = bench.folder / "tasks" / "jam-lids"
    write(task, {f"tree/{name}": text})
    prove(task)
    assert ask(bench) == 2
    assert capsys.readouterr().err == (f"replay: the task jam-lids: {name} in the tree names a kept-back test (test_hidden), and makers "
                                       "can read it: take that out of the tree and prove the task again.\n")
    assert claude_runs(bench) == 0 and not bench.work.exists()


def test_a_kept_back_test_whose_name_the_tree_uses_for_another_test_gives_nothing_away(bench):
    from tasks import set_key

    task = bench.folder / "tasks" / "jam-jars"
    set_key(task, "KEPT_BACK_TESTS", "tests/test_hidden.py::test_no_jam_needs_no_jar")
    write(task, {"tree/tests/test_other.py": "def test_no_jam_needs_no_jar():\n    pass\n"})
    prove(task)
    claude_will(bench, 1, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0


def test_an_answer_is_kept_in_the_form_exam_receives(bench):
    from modelbenchtools.cli import main

    claude_will(bench, 1, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0
    arrived = bench.work / "arrived" / "jam-jars"
    assert (arrived / "D" / "jam" / "spread.py").read_text(encoding="utf-8") == GOOD
    assert main(["receive", str(bench.folder / "tasks" / "jam-jars"), "D", "--from", str(arrived), "--sums",
                 str(arrived / "D.sums"), "--dry-run"], now=fixed_now) == 0


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_what_is_kept_of_an_answer_comes_from_the_claudes_own_record(bench):
    claude_will(bench, 1, FIXED, usd=0.0123, model="claude-invented-1-20261201")
    assert ask(bench, "--tasks", "jam-jars") == 0
    step, = steps(bench)
    seconds = [step.pop(name) for name in ("seconds", "seconds_to_prepare", "seconds_to_take_in")]
    assert all(isinstance(value, float) and 0 <= value < 30 for value in seconds)
    sent = step.pop("sent")
    assert sent[:6] == [CLAUDE, "-p", "--model", "claude-invented-1", "--effort", "medium"] and sent[6:16] == LIMITS
    assert step == {
        "maker": "small", "round": 0, "do": "ask", "task": "jam-jars", "letter": "D", "start": "2026-12-06T17:30:05Z", "asked": 1,
        "record": "answers/small/jam-jars/0-call-1.jsonl", "model": "claude-invented-1-20261201", "tools": FIVE,
        "plugins": ["cc-plugin-agents-md", "cc-plugin-telemetry"], "claude_code": "2.1.332", "usd": 0.0123, "turns": 3, "refused_calls": 1,
        "tokens": {"input": 46, "cache_written": 9492, "cache_read": 233270, "output": 3796},
        "changed": ["jam/spread.py"], "gone": [], "cannot_be_used": None}
    record = bench.work / step["record"]
    assert record.read_text(encoding="utf-8") == (bench.stub / "reply-1.json").read_text(encoding="utf-8")
    assert spent(bench) == 0.0123


@pytest.mark.parametrize("files, why", [
    ({}, "it changes nothing"),
    ({"jam/spread.py": GOOD, "jam/other.py": "x"}, "it changes jam/other.py, which it may not"),
])
def test_an_answer_that_cannot_be_used_is_the_makers_own_and_is_not_asked_again(bench, capsys, files, why):
    claude_will(bench, 1, files)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert steps(bench)[0]["cannot_be_used"] == why
    assert f"small jam-jars: answered, USD 0.02, and cannot be used: {why}\n" in capsys.readouterr().out
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert claude_runs(bench) == 1


@pytest.mark.parametrize("ends, why, usd", [
    ({"exit_code": 1, "start": False, "message": False, "end": False}, "Claude Code ended with exit 1 and no result (claude: the stand-in was told to fail)", 0.5),
    ({"end": False}, "Claude Code ended with exit 0 and no result", 0.5),
    ({"subtype": "error_during_execution", "usd": 0.01, "exit_code": 1}, "Claude Code's result is an error: error_during_execution",
     0.01),
    ({"subtype": "error_max_budget_usd", "usd": 0.52, "exit_code": 1},
     "it reached its call's cap of USD 0.50: raise CALL_USD_small before asking again", 0.52),
])
def test_a_call_that_ends_badly_is_not_done_and_asked_again_on_the_next_run(bench, capsys, ends, why, usd):
    claude_will(bench, 1, FIXED, **ends)
    claude_will(bench, 2, FIXED)
    assert ask(bench) == 26
    out, err = capsys.readouterr()
    assert f"small jam-jars: not done: {why}\n" in out
    assert err == "replay: 1 step is not done (small jam-jars), and is held against no maker: run the same command again to go on.\n"
    assert [step["task"] for step in steps(bench)] == ["jam-lids"]
    assert spent(bench) == pytest.approx(usd + 0.02)
    assert not (bench.work / "arrived" / "jam-jars").exists()
    claude_will(bench, 3, FIXED)
    assert ask(bench) == 0
    assert claude_runs(bench) == 3
    done = steps(bench)[1]
    assert (done["task"], done["asked"], done["record"]) == ("jam-jars", 2, "answers/small/jam-jars/0-call-2.jsonl")
    assert (bench.work / "answers/small/jam-jars/0-call-1.jsonl").exists()


def test_two_calls_in_a_row_that_end_badly_stop_the_replay(bench, capsys):
    two_claudes(bench)
    claude_will(bench, 1, exit_code=1, start=False, message=False, end=False)
    claude_will(bench, 2, exit_code=1, start=False, message=False, end=False)
    assert bench.replay("--only", "small", "big", now=fixed_now) == 26
    assert claude_runs(bench) == 2
    assert capsys.readouterr().err == (
        "replay: two calls in a row ended badly, so the others were not begun: look at the reasons above (a login or an allowance that "
        "has run out ends every call), then run the same command again.\n")


def test_a_call_that_does_not_end_is_stopped_at_the_limit_and_is_not_done(bench, capsys):
    claude_will(bench, 1, FIXED, end=False)
    bench.steer("hang-1", "")
    assert ask(bench, "--tasks", "jam-jars", call_seconds=0.5) == 26
    assert "small jam-jars: not done: it gave no result in 0.5 seconds, and was stopped\n" in capsys.readouterr().out
    assert steps(bench) == [] and spent(bench) == 0.5
    assert is_gone(bench, 1)


@pytest.mark.parametrize("start, why", [
    ({"tools": [*FIVE, "Bash"]}, "it has the tool Bash"),
    ({"servers": [{"name": "mail"}]}, "it has the MCP server mail"),
    ({"start": False}, "its record does not begin by saying what tools it has"),
])
def test_a_claude_with_other_tools_is_stopped_at_once_and_the_replay_with_it(bench, capsys, start, why):
    claude_will(bench, 1, FIXED, **start)
    bench.steer("hang-1", "")
    assert ask(bench, call_seconds=5) == 31
    assert capsys.readouterr().err == (
        f"replay: small jam-jars: the Claude was stopped, and its answer is not kept: {why}. A maker may have Edit, Glob, Grep, Read and "
        "Write and nothing else: see whether this Claude Code still takes the limits replay gives it (--dry-run shows them).\n")
    assert claude_runs(bench) == 1 and steps(bench) == [] and spent(bench) == 0.5
    assert not (bench.work / "arrived").exists() and is_gone(bench, 1)


def test_at_half_the_ceiling_it_stops_until_it_is_told_to_go_on(bench, capsys):
    write_conf(bench.folder, USD_CEILING="1")
    claude_will(bench, 1, FIXED, usd=0.5)
    claude_will(bench, 2, FIXED, usd=0.1)
    assert ask(bench) == 29
    assert capsys.readouterr().err == ("replay: half of USD_CEILING is spent (USD 0.50 of 1.00), so it stops here and asks: to go on, run the "
                                       "same command with --past-half.\n")
    assert claude_runs(bench) == 1
    assert ask(bench) == 29
    assert claude_runs(bench) == 1
    assert ask(bench, "--past-half") == 0
    assert claude_runs(bench) == 2


def test_no_call_begins_that_could_pass_the_ceiling(bench, capsys):
    write_conf(bench.folder, USD_CEILING="0.90")
    claude_will(bench, 1, FIXED, usd=0.41)
    assert ask(bench, "--past-half") == 30
    assert capsys.readouterr().err == ("replay: USD 0.41 is spent, and the next call may cost 0.50, which would pass USD_CEILING (0.90): "
                                       "raise it to go on.\n")
    assert claude_runs(bench) == 1
    write_conf(bench.folder, USD_CEILING="0.91")
    claude_will(bench, 2, FIXED)
    assert ask(bench, "--past-half") == 0


def test_a_replay_with_nothing_left_to_ask_does_not_stop_at_half(bench):
    write_conf(bench.folder, USD_CEILING="0.60")
    claude_will(bench, 1, FIXED, usd=0.5)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert ask(bench, "--tasks", "jam-jars") == 0


@pytest.mark.parametrize("signal, code", [("INT", 130), ("TERM", 143), ("HUP", 129)])
def test_a_run_that_is_stopped_leaves_no_claude_and_no_copy_and_carries_on(bench, capsys, signal, code):
    claude_will(bench, 1, FIXED)
    claude_will(bench, 2, FIXED)
    bench.steer("stop-me-2", f"{os.getpid()} {signal}\n")
    bench.steer("child-2", "")
    assert ask(bench) == code
    assert capsys.readouterr().err == ("replay: stopped; what was done is kept, and a call that was cut counts at its cap: run the same "
                                       "command again to carry on.\n")
    assert [step["task"] for step in steps(bench)] == ["jam-jars"]
    assert not os.path.exists(seen(bench, "cwd", 2).strip()) and is_gone(bench, 2)
    with pytest.raises(ProcessLookupError):
        os.kill(int(seen(bench, "child", 2)), 0)
    assert spent(bench) == 0.52
    claude_will(bench, 3, FIXED)
    assert ask(bench) == 0
    assert claude_runs(bench) == 3 and [step["task"] for step in steps(bench)] == ["jam-jars", "jam-lids"]


def test_two_replays_never_run_in_one_work_folder_at_once(bench, capsys):
    bench.work.mkdir()
    with open(bench.work / "lock", "w", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        assert ask(bench) == 32
        assert capsys.readouterr().err == f"replay: another run is at work in {bench.work}: wait until it ends, or stop it.\n"
        assert claude_runs(bench) == 0
        assert bench.dry() == 0
    claude_will(bench, 1, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0


def test_a_replay_goes_on_only_as_it_began(bench, capsys):
    claude_will(bench, 1, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0
    write(bench.folder, {"wrapper.md": "Other words.\n"})
    assert ask(bench) == 28
    assert "wrapper.md is not as it was" in capsys.readouterr().err
    assert claude_runs(bench) == 1


def test_a_calls_cap_may_be_raised_in_the_middle(bench):
    claude_will(bench, 1, FIXED)
    claude_will(bench, 2, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0
    write_conf(bench.folder, CALL_USD_small="0.75", MENDS="0")
    assert ask(bench) == 0
    assert seen(bench, "args", 2).endswith("--max-budget-usd\n0.75\n")


def test_a_dry_run_says_what_is_spent(bench, capsys):
    assert bench.dry() == 0
    assert "spent so far" not in capsys.readouterr().out
    claude_will(bench, 1, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0
    capsys.readouterr()
    assert bench.dry() == 0
    assert "\nspent so far: USD 0.02 in 1 call\n" in capsys.readouterr().out
    assert claude_runs(bench) == 1


def test_a_work_folder_that_cannot_be_written_is_said_plainly(bench, capsys):
    bench.work = bench.stub / "shut" / "work"
    bench.work.parent.mkdir()
    os.chmod(bench.work.parent, 0o500)
    assert ask(bench) == 2
    assert capsys.readouterr().err == f"replay: cannot write {bench.work}: Permission denied.\n"


def test_it_starts_only_claude_git_and_server_tools_and_opens_no_connection_itself(bench, monkeypatch):
    started, real = set(), subprocess.Popen

    def noted(command, *arguments, **keywords):
        started.add(os.path.basename(command[0]))
        return real(command, *arguments, **keywords)

    def no_network(*_arguments, **_keywords):
        raise AssertionError("replay opened a connection itself")

    monkeypatch.setattr(subprocess, "Popen", noted)
    monkeypatch.setattr(socket, "socket", no_network)
    claude_will(bench, 1, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert started == {"claude", "git", "server-run"}


def test_an_answer_that_does_not_say_what_it_cost_counts_at_its_cap(bench, capsys):
    claude_will(bench, 1, FIXED, usd=None)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert "small jam-jars: answered, its cost not said, so counted at its cap: jam/spread.py\n" in capsys.readouterr().out
    assert steps(bench)[0]["usd"] is None and spent(bench) == 0.5


def test_calls_that_reach_their_own_cap_do_not_stop_the_others(bench):
    two_claudes(bench)
    for number in (1, 2):
        claude_will(bench, number, FIXED, subtype="error_max_budget_usd", exit_code=1)
    claude_will(bench, 3, FIXED)
    claude_will(bench, 4, FIXED)
    assert bench.replay("--only", "small", "big", now=fixed_now) == 26
    assert [(step["maker"], step["task"]) for step in steps(bench)] == [("big", "jam-jars"), ("big", "jam-lids")]


def test_a_link_in_the_tree_that_leads_to_a_kept_back_name_is_refused_too(bench, capsys):
    task = bench.folder / "tasks" / "jam-jars"
    os.symlink("../test_hidden.py", task / "tree" / "linked")
    prove(task)
    assert ask(bench) == 2
    assert "linked in the tree names a kept-back test (test_hidden)" in capsys.readouterr().err


def test_an_answer_that_takes_a_file_away_cannot_be_used():
    from modelbenchtools.replayrun import _why_not_usable

    assert _why_not_usable(["jam/spread.py"], ["tests/test_jars.py"], ["jam/spread.py"]) == "it takes away tests/test_jars.py"


def test_stopped_among_its_checks_it_says_that_nothing_was_asked(bench, monkeypatch, capsys):
    from modelbenchtools import replay

    monkeypatch.setattr(replay, "releases", lambda conf: os.kill(os.getpid(), signal.SIGINT))
    assert ask(bench) == 130
    assert capsys.readouterr().err == "replay: stopped; no maker was asked anything.\n"
    assert not bench.work.exists()


def test_without_a_clock_given_the_start_is_the_time_now(bench):
    claude_will(bench, 1, FIXED)
    before = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert bench.replay("--only", "small", "--tasks", "jam-jars") == 0
    assert before <= steps(bench)[0]["start"] <= datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_a_claude_that_says_something_plain_in_place_of_its_record_is_not_done(bench, capsys):
    claude_will(bench, 1, exit_code=1)
    bench.steer("reply-1.json", "Not logged in\n")
    assert ask(bench, "--tasks", "jam-jars") == 26
    assert "small jam-jars: not done: Claude Code ended with exit 1 and no result (" in capsys.readouterr().out
    assert steps(bench) == []


def test_a_task_with_no_kept_back_tests_has_nothing_to_give_away(bench):
    from tasks import set_key

    set_key(bench.folder / "tasks" / "jam-jars", "KEPT_BACK_TESTS", "")
    prove(bench.folder / "tasks" / "jam-jars")
    claude_will(bench, 1, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0


NOTICE = "A newer Claude Code is out.\n[\"a line of JSON that is no object\"]\n\n"
NO_START = "its record does not begin by saying what tools it has"
ERROR = json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True}) + "\n"


@pytest.mark.parametrize("what, why", [
    ({"before": NOTICE, "tools": [*FIVE, "Bash"]}, "it has the tool Bash"),
    ({"before": NOTICE, "servers": [{"name": "mail"}]}, "it has the MCP server mail"),
    ({"start": False, "message": False}, NO_START),
    ({"before": NOTICE, "start": False, "message": False}, NO_START),
    ({"before": ERROR}, NO_START),
    ({"before": said(message=False, end=False), "tools": [*FIVE, "Bash"]}, "it has the tool Bash"),
], ids=["a notice, then Bash", "a notice, then a server", "a good result alone", "a notice, then a good result", "an error, then a start", "a second start"])
def test_no_answer_is_kept_of_a_claude_whose_tools_were_not_seen_to_be_the_five(bench, capsys, what, why):
    claude_will(bench, 1, FIXED, **what)
    assert ask(bench) == 31
    assert f"small jam-jars: the Claude was stopped, and its answer is not kept: {why}. " in capsys.readouterr().err
    assert claude_runs(bench) == 1 and steps(bench) == [] and is_gone(bench, 1)
    assert not (bench.work / "arrived").exists()


def test_a_notice_before_a_good_start_is_kept_in_the_record_and_passed_over(bench):
    claude_will(bench, 1, FIXED, before=NOTICE)
    assert ask(bench, "--tasks", "jam-jars") == 0
    step, = steps(bench)
    assert step["model"] == "claude-invented-1" and step["tools"] == FIVE
    assert (bench.work / step["record"]).read_text(encoding="utf-8").startswith(NOTICE)


def test_a_claude_is_given_no_variable_that_could_take_the_task_elsewhere(bench, monkeypatch):
    set_the_accounts_variables(monkeypatch)
    claude_will(bench, 1, FIXED)
    assert ask(bench, "--tasks", "jam-jars") == 0
    assert handed_on(seen(bench, "env", 1)) == HANDED_ON


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_claude_with_a_plugin_that_is_not_claude_codes_own_is_stopped(bench, capsys):
    claude_will(bench, 1, FIXED, plugins=[{"name": "helper", "path": "/Users/x/helper", "source": "helper@a-market"}])
    assert ask(bench, "--tasks", "jam-jars") == 31
    assert "the Claude was stopped, and its answer is not kept: it has the plugin helper." in capsys.readouterr().err
    assert steps(bench) == []
