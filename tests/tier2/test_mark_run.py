"""Tier 2: mark run against a stand-in claude (tests/stubs/claude), and mark as a program (PLAN.md,
"mark"; CLAUDE.md rule L1, Settled 22: a marker is sent only the brief and the sheet). Sheets,
briefs and replies are invented."""

import json
import os
import subprocess
import sys

import pytest
from conftest import (
    HANDED_ON,
    NO_TOOLS,
    NOT_HELD,
    claude_stream,
    handed_on,
    say_where_the_claude_stand_in_keeps,
    set_the_accounts_variables,
)

from modelbenchtools.mark import main

STUBS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stubs")
CHECKOUT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHEET = [{"item": "q1", "question": "Two and two?", "answers": {"A": "4", "B": "five"}},
         {"item": "q2", "question": "Ünïcode $x \"y\"?", "answers": {"A": "yes", "B": "no"}}]
BRIEF = "Mark each answer: right or wrong. One JSON object a line.\n"
RESULT = ("Here are the marks.\n```json\n"
          '{"item": "q1", "letter": "A", "mark": "right"},\n'
          '{"item": "q1", "letter": "B", "mark": "wrong", "why": "it is 4"}\n'
          '{"item": "q2", "letter": "A", "mark": "right"}\n'
          '{"item": "q2", "letter": oops}\n'
          "```\n")


NO_RESULT = '{"type": "system", "subtype": "init", "tools": [], "plugins": []}\n'


@pytest.fixture
def marker(tmp_path, monkeypatch):
    stub = tmp_path / "stub"
    stub.mkdir()
    say_where_the_claude_stand_in_keeps(stub, monkeypatch)
    (stub / "reply.json").write_text(claude_stream(
        RESULT, total_cost_usd=0.42, duration_ms=61000),
        encoding="utf-8")
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir()
    os.symlink(os.path.join(STUBS, "claude"), bin_folder / "claude")
    monkeypatch.setenv("PATH", f"{bin_folder}:/usr/bin:/bin")
    (tmp_path / "brief.md").write_text(BRIEF, encoding="utf-8")
    (tmp_path / "sheet.jsonl").write_text(
        "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in SHEET), encoding="utf-8")
    return tmp_path


def run(tmp_path, *more, **keywords):
    return main(["run", "--brief", str(tmp_path / "brief.md"), "--sheet", str(tmp_path / "sheet.jsonl"),
                 "--out", str(tmp_path / "marks.jsonl"), *more], **keywords)


def test_a_marker_is_sent_only_the_brief_and_the_sheet_in_a_new_empty_folder(marker):
    assert run(marker) == 0
    stub = marker / "stub"
    assert (stub / "args.log").read_text(encoding="utf-8").splitlines() == [
        "-p", "--model", "claude-opus-5-5", *NO_TOOLS, "--output-format", "stream-json", "--verbose",
        "--no-session-persistence", "--max-budget-usd", "2"]
    sheet = (marker / "sheet.jsonl").read_text(encoding="utf-8")
    assert (stub / "stdin.txt").read_text(encoding="utf-8") == BRIEF + "\n" + sheet
    folder = (stub / "cwd.log").read_text(encoding="utf-8").strip()
    assert (stub / "listing.log").read_text(encoding="utf-8") == ""
    assert os.path.basename(folder).startswith("mark-")
    assert not folder.startswith(os.path.realpath(str(marker)))
    assert folder != os.path.realpath(os.getcwd())
    assert not os.path.exists(folder)


def test_run_keeps_the_marks_and_the_raw_reply_and_names_what_is_missing(marker, capsys):
    assert run(marker) == 0
    marks = (marker / "marks.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in marks] == [
        {"item": "q1", "letter": "A", "mark": "right"},
        {"item": "q1", "letter": "B", "mark": "wrong", "why": "it is 4"},
        {"item": "q2", "letter": "A", "mark": "right"}]
    raw = json.loads((marker / "marks.jsonl.raw.json").read_text(encoding="utf-8").splitlines()[-1])
    assert raw["result"] == RESULT
    assert capsys.readouterr().out == (
        f"{marker / 'marks.jsonl'}: 3 marks of 4 expected (2 items); missing 1: q2 B; 4 other "
        "lines in the reply (kept in the raw reply); cost USD 0.42, 61 s\n")


def test_run_passes_the_model_and_budget_given(marker):
    assert run(marker, "--model", "claude-fable-5-2", "--budget", "0.5") == 0
    args = (marker / "stub" / "args.log").read_text(encoding="utf-8").splitlines()
    assert args[args.index("--model") + 1] == "claude-fable-5-2"
    assert args[args.index("--max-budget-usd") + 1] == "0.5"


def test_run_says_plainly_when_claude_is_not_there(marker, capsys):
    assert run(marker, "--claude", str(marker / "no-claude")) == 5
    assert capsys.readouterr().err == (
        f"mark: {marker / 'no-claude'} is not a program that can be run; install Claude Code, or "
        "give --claude PROGRAM.\n")
    assert not (marker / "marks.jsonl").exists()


def test_run_says_plainly_when_claude_fails_and_keeps_its_reply(marker, capsys):
    (marker / "stub" / "reply.json").write_text(NO_RESULT, encoding="utf-8")
    (marker / "stub" / "exit").write_text("1\n", encoding="utf-8")
    assert run(marker) == 6
    assert capsys.readouterr().err == (
        "mark: claude ended with exit 1 (claude: the stand-in was told to fail); its reply is kept "
        f"in {marker / 'marks.jsonl.raw.json'}; no marks written.\n")
    assert (marker / "marks.jsonl.raw.json").exists()
    assert not (marker / "marks.jsonl").exists()


def test_run_says_plainly_when_the_reply_cannot_be_read(marker, capsys):
    (marker / "stub" / "reply.json").write_text("not json", encoding="utf-8")
    assert run(marker) == 6
    assert capsys.readouterr().err == (
        "mark: claude's reply has no result line; it is kept in "
        f"{marker / 'marks.jsonl.raw.json'}; no marks written.\n")


def test_run_writes_over_nothing(marker, capsys):
    (marker / "marks.jsonl.raw.json").write_text("kept", encoding="utf-8")
    assert run(marker) == 3
    assert capsys.readouterr().err == (f"mark: {marker / 'marks.jsonl.raw.json'} is there already; "
                                       "give a new file.\n")
    assert not (marker / "stub" / "args.log").exists()


def test_run_refuses_a_sheet_not_in_the_form_expected(marker, capsys):
    (marker / "sheet.jsonl").write_text('{"item": "q1", "question": "no answers"}\n',
                                        encoding="utf-8")
    assert run(marker) == 4
    assert capsys.readouterr().err == (
        f"mark: {marker / 'sheet.jsonl'}, line 1, is not a sheet's line: give each line an item and "
        "its answers by letter.\n")


def test_mark_itself_opens_no_network_connection(marker, monkeypatch):
    import socket

    def refuse(*_arguments, **_keywords):
        raise AssertionError("mark tried to open a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    assert run(marker) == 0


def test_sheets_refuse_an_out_folder_that_is_not_there(tmp_path, capsys):
    for name in ("items", "a", "b"):
        (tmp_path / f"{name}.jsonl").write_text('{"item": "q1", "answer": "x"}\n', encoding="utf-8")
    code = main(["sheets", "--items", str(tmp_path / "items.jsonl"), "--sets",
                 f"a={tmp_path / 'a.jsonl'}", f"b={tmp_path / 'b.jsonl'}",
                 "--out", str(tmp_path / "out"), "--key", str(tmp_path / "key.json")])
    assert code == 2
    assert capsys.readouterr().err == (f"mark: --out {tmp_path / 'out'} is not a folder; make it, "
                                       "or name the folder that goes to the marker.\n")


def test_mark_runs_as_a_program():
    done = subprocess.run([sys.executable, os.path.join(CHECKOUT, "mark"), "--help"],
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0
    assert "sheets" in done.stdout and "tally" in done.stdout and "run" in done.stdout


def test_blank_lines_in_the_reply_are_not_counted_as_other_lines(marker, capsys):
    (marker / "stub" / "reply.json").write_text(claude_stream(
        "\n\n" + RESULT.replace("\n", "\n\n"), total_cost_usd=0.1),
        encoding="utf-8")
    assert run(marker) == 0
    assert "; 4 other lines in the reply" in capsys.readouterr().out


def test_run_refuses_a_reply_whose_result_is_not_text(marker, capsys):
    (marker / "stub" / "reply.json").write_text(claude_stream(["a"]), encoding="utf-8")
    assert run(marker) == 6
    assert "claude's reply is not the JSON expected" in capsys.readouterr().err


def test_help_says_what_mark_does(capsys):
    with pytest.raises(SystemExit) as leaving:
        main(["--help"])
    assert leaving.value.code == 0
    assert "Blind marking of answers" in capsys.readouterr().out


def is_gone(tmp_path, number=1):
    pid = int((tmp_path / "stub" / f"pid-{number}.log").read_text(encoding="utf-8"))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_a_claude_that_never_ends_is_stopped_and_no_marks_are_written(marker, capsys):
    (marker / "stub" / "hang-1").touch()
    (marker / "stub" / "reply-1.json").write_text('{"type": "system", "subtype": "init", "tools": [], "plugins": []}\n', encoding="utf-8")
    line = ["run", "--brief", str(marker / "brief.md"), "--sheet", str(marker / "sheet.jsonl"), "--out", str(marker / "marks.jsonl")]
    assert main(line, call_seconds=0.5) == 6
    assert capsys.readouterr().err == ("mark: claude gave no answer in 0.5 seconds, and was stopped; no marks written. Its connection may have died: "
                                       "run the same command again.\n")
    assert is_gone(marker)
    # Nothing is left that would refuse the same command.
    assert not list(marker.glob("marks.jsonl*"))
    assert main(line, call_seconds=20) == 0


@pytest.mark.parametrize("name, code", [("TERM", 143), ("HUP", 129)])
def test_a_mark_run_that_is_stopped_leaves_no_claude_running(marker, capsys, name, code):
    (marker / "stub" / "stop-me-1").write_text(f"{os.getpid()} {name}\n", encoding="utf-8")
    assert main(["run", "--brief", str(marker / "brief.md"), "--sheet", str(marker / "sheet.jsonl"), "--out", str(marker / "marks.jsonl")], call_seconds=20) == code
    assert capsys.readouterr().err == "mark: stopped; no marks written.\n"
    assert is_gone(marker) and not list(marker.glob("marks.jsonl*"))


def test_a_marker_is_given_no_variable_that_could_take_the_answers_elsewhere(marker, monkeypatch):
    set_the_accounts_variables(monkeypatch)
    assert run(marker) == 0
    assert handed_on((marker / "stub" / "env-1.log").read_text(encoding="utf-8")) == HANDED_ON


@pytest.mark.parametrize("has, why", NOT_HELD)
def test_a_marker_that_has_a_tool_or_a_server_is_stopped_and_no_marks_are_written(marker, capsys, has, why):
    (marker / "stub" / "reply.json").write_text(claude_stream(RESULT, **has), encoding="utf-8")
    (marker / "stub" / "hang-1").touch()
    assert run(marker, call_seconds=5) == 31
    assert capsys.readouterr().err == (f"mark: the marker was stopped, since {why}: it may have no tool and no MCP server. No marks written. See "
                                       "whether this Claude Code still takes the limits it is started with.\n")
    assert is_gone(marker)
    assert not (marker / "marks.jsonl").exists() and not (marker / "marks.jsonl.raw.json").exists()


# --- Request 148, first piece: a paid answer is kept, and nothing blind lies where the marker reads ------------


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_marks_that_came_with_an_exit_other_than_0_are_taken(marker, capsys):
    (marker / "stub" / "exit").write_text("1\n", encoding="utf-8")
    assert run(marker) == 0
    assert (marker / "marks.jsonl").read_text(encoding="utf-8").strip()
    assert "cost USD 0.42" in capsys.readouterr().out


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_marks_that_came_before_the_marker_hung_are_taken(marker):
    (marker / "stub" / "hang-1").write_text("", encoding="utf-8")
    assert run(marker, call_seconds=2) == 0
    assert (marker / "marks.jsonl").read_text(encoding="utf-8").strip()


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_marker_that_reached_its_cap_is_said_with_what_it_cost(marker, capsys):
    (marker / "stub" / "reply.json").write_text(claude_stream(RESULT, subtype="error_max_budget_usd", is_error=True,
                                                              total_cost_usd=2.01), encoding="utf-8")
    (marker / "stub" / "exit").write_text("1\n", encoding="utf-8")
    assert run(marker) == 6
    assert capsys.readouterr().err == ("mark: claude's result is an error: error_max_budget_usd (cost USD 2.01); its reply is "
                                       f"kept in {marker / 'marks.jsonl.raw.json'}; no marks written.\n")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_marker_cut_at_its_length_limit_is_said(marker, capsys):
    (marker / "stub" / "reply.json").write_text(claude_stream(RESULT, stop_reason="max_tokens"), encoding="utf-8")
    assert run(marker) == 6
    assert (marker / "marks.jsonl").read_text(encoding="utf-8").strip()
    assert "mark: the marker was cut at its length limit; its marks are kept" in capsys.readouterr().err


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_out_folder_that_is_not_there_is_refused_before_the_marker_is_started(marker, capsys):
    where = marker / "nowhere"
    assert main(["run", "--brief", str(marker / "brief.md"), "--sheet", str(marker / "sheet.jsonl"),
                 "--out", str(where / "marks.jsonl")]) == 2
    assert capsys.readouterr().err == f"mark: no folder at {where}; make it, or give another.\n"
    assert not (marker / "stub" / "count").exists()


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_write_that_the_system_refuses_is_one_line(marker, capsys):
    assert main(["desk", "--sheet", str(marker / "sheet.jsonl"), "--out", str(marker / "nowhere" / "page.html")]) == 2
    assert capsys.readouterr().err.startswith("mark: cannot write ")
