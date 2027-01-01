"""Tier 2: yardstick against the stand-in claude (tests/stubs/claude), run in-process, and once as a
program (PLAN.md, "yardstick"; CLAUDE.md rule L1, Settled 27: each fresh Claude is sent only one job's
words and pictures, and its system message as the system prompt). Jobs, pictures and replies are
invented; the pictures are invented bytes with a picture's first bytes."""

import base64
import contextlib
import fcntl
import itertools
import json
import os
import subprocess
import sys

import pytest
from conftest import (
    HANDED_ON,
    NO_TOOLS,
    NOT_HELD,
    OWN_PLUGINS,
    claude_stream,
    handed_on,
    say_where_the_claude_stand_in_keeps,
    set_the_accounts_variables,
)

from modelbenchtools import yardstick
from modelbenchtools.mark import main as mark_main
from modelbenchtools.yardstick import main

STUBS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stubs")
CHECKOUT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PNG = b"\x89PNG\r\n\x1a\n" + b"an invented red square"
JPEG = b"\xff\xd8\xff\xe0" + b"an invented blue circle"
ODD = 'Ünïcode "quotes" \\back\\slash $HOME `x` </script>\nsecond line'
JOBS = [
    {"id": "q01", "max_tokens": 4000, "messages": [{"role": "user", "content": [
        {"type": "image", "path": "pictures/red.png"},
        {"type": "text", "text": "What colour is the square? Answer with JSON only."}]}]},
    {"id": "q02", "messages": [{"role": "user", "content": "Two and two?"}]},
    {"id": 3, "messages": [
        {"role": "system", "content": "Answer in one word."},
        {"role": "user", "content": [
            {"type": "text", "text": "The first is the reference."},
            {"type": "image", "path": "pictures/red.png"},
            {"type": "image", "path": "pictures/blue.jpg"},
            {"type": "text", "text": ODD}]}]},
]
LINE = ["-p", "--model", "claude-opus-5-5", *NO_TOOLS, "--system-prompt", "",
        "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        "--no-session-persistence", "--max-budget-usd", "1"]
USAGE = {"input_tokens": 12, "output_tokens": 34}
OURS = "claude-opus-5-5"


def stream(text, stop_reason="end_turn", subtype="success", is_error=False, cost=0.03):
    lines = [{"type": "system", "subtype": "init", "model": "claude-opus-5-5", "tools": [], "mcp_servers": [], "plugins": OWN_PLUGINS},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}},
             {"type": "result", "subtype": subtype, "is_error": is_error, "result": text,
              "stop_reason": stop_reason, "usage": USAGE, "total_cost_usd": cost,
              "duration_ms": 4000}]
    return "".join(json.dumps(line) + "\n" for line in lines)


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                    encoding="utf-8")
    return str(path)


def image(data, media):
    return {"type": "image", "source": {"type": "base64", "media_type": media,
                                        "data": base64.b64encode(data).decode("ascii")}}


def sent(stub, n):
    text = (stub / f"stdin-{n}.txt").read_text(encoding="utf-8")
    assert text.endswith("\n") and text.count("\n") == 1
    return json.loads(text)


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def runs(stub):
    count = stub / "count"
    return int(count.read_text()) if count.exists() else 0


@pytest.fixture
def yard(tmp_path, monkeypatch):
    stub = tmp_path / "stub"
    stub.mkdir()
    say_where_the_claude_stand_in_keeps(stub, monkeypatch)
    (stub / "reply.json").write_text(stream('{"colour": "red"}'), encoding="utf-8")
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir()
    os.symlink(os.path.join(STUBS, "claude"), bin_folder / "claude")
    monkeypatch.setenv("PATH", f"{bin_folder}:/usr/bin:/bin")
    work = tmp_path / "set"
    (work / "pictures").mkdir(parents=True)
    (work / "pictures" / "red.png").write_bytes(PNG)
    (work / "pictures" / "blue.jpg").write_bytes(JPEG)
    write_jsonl(work / "checks.jsonl", JOBS)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    return tmp_path


def ask(tmp_path, *extra, jobs=("checks.jsonl",), **keywords):
    ticks = itertools.count(0.0, 4.0)
    return main([*[str(tmp_path / "set" / name) for name in jobs], "--out",
                 str(tmp_path / "answers"), *extra], clock=lambda: next(ticks), **keywords)


# --- what each Claude is sent (rule L1) ---

def test_each_question_goes_to_a_fresh_claude_with_only_its_words_and_pictures(yard):
    assert ask(yard) == 0
    stub = yard / "stub"
    assert runs(stub) == 3
    assert (stub / "args-1.log").read_text(encoding="utf-8").splitlines() == LINE
    assert (stub / "args-2.log").read_text(encoding="utf-8").splitlines() == LINE
    assert sent(stub, 1) == {"type": "user", "message": {"role": "user", "content": [
        image(PNG, "image/png"),
        {"type": "text", "text": "What colour is the square? Answer with JSON only."}]}}
    assert sent(stub, 2) == {"type": "user", "message": {"role": "user", "content": [
        {"type": "text", "text": "Two and two?"}]}}
    folders = set()
    for n in (1, 2, 3):
        assert (stub / f"listing-{n}.log").read_text(encoding="utf-8") == ""
        folder = (stub / f"cwd-{n}.log").read_text(encoding="utf-8").strip()
        assert os.path.basename(folder).startswith("yardstick-")
        assert not folder.startswith(os.path.realpath(str(yard)))
        assert not os.path.exists(folder)
        folders.add(folder)
    assert len(folders) == 3


def test_a_jobs_system_message_becomes_the_system_prompt_and_the_parts_keep_their_order(yard):
    assert ask(yard) == 0
    stub = yard / "stub"
    expected = list(LINE)
    expected[expected.index("--system-prompt") + 1] = "Answer in one word."
    assert (stub / "args-3.log").read_text(encoding="utf-8").splitlines() == expected
    assert sent(stub, 3) == {"type": "user", "message": {"role": "user", "content": [
        {"type": "text", "text": "The first is the reference."},
        image(PNG, "image/png"), image(JPEG, "image/jpeg"),
        {"type": "text", "text": ODD}]}}


def test_the_model_and_budget_given_are_passed_and_recorded(yard):
    assert ask(yard, "--model", "claude-sonnet-5-5", "--budget", "0.25") == 0
    args = (yard / "stub" / "args-1.log").read_text(encoding="utf-8").splitlines()
    assert args[args.index("--model") + 1] == "claude-sonnet-5-5"
    assert args[args.index("--max-budget-usd") + 1] == "0.25"
    assert {line["model"] for line in lines(yard / "answers" / "checks.jsonl")} == {
        "claude-sonnet-5-5"}


def test_yardstick_itself_opens_no_network_connection(yard, monkeypatch):
    import socket

    def refuse(*_arguments, **_keywords):
        raise AssertionError("yardstick tried to open a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    assert ask(yard) == 0


# --- what it writes ---

def test_answers_are_written_in_lmt_batchs_form(yard, capsys):
    assert ask(yard) == 0
    got = lines(yard / "answers" / "checks.jsonl")
    assert got[0] == {"id": "q01", "model": "claude-opus-5-5", "answer": '{"colour": "red"}',
                      "raw": '{"colour": "red"}', "finish": "stop", "max_tokens": 4000,
                      "usage": USAGE, "seconds": 4.0, "cost_usd": 0.03, "plugins": [each["name"] for each in OWN_PLUGINS]}
    assert [line["id"] for line in got] == ["q01", "q02", 3]
    assert got[1]["max_tokens"] is None
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == ("yardstick: 3 answered, 0 failed, 0 cut at the length limit, "
                                    "of 3 questions.")


def test_max_tokens_is_recorded_but_never_passed_to_claude(yard):
    assert ask(yard) == 0
    args = (yard / "stub" / "args-1.log").read_text(encoding="utf-8")
    assert "4000" not in args and "max-tokens" not in args and "max_tokens" not in args


def test_a_reply_cut_at_the_length_limit_is_recorded_as_length_not_dropped(yard, capsys):
    (yard / "stub" / "reply-2.json").write_text(stream("Two and", stop_reason="max_tokens"),
                                                encoding="utf-8")
    assert ask(yard) == 0
    got = lines(yard / "answers" / "checks.jsonl")
    assert got[1]["finish"] == "length" and got[1]["answer"] == "Two and"
    assert capsys.readouterr().out.splitlines()[-1] == (
        "yardstick: 2 answered, 0 failed, 1 cut at the length limit, of 3 questions.")


def test_each_jobs_file_gets_its_own_answers_file_in_a_folder_made_for_them(yard):
    write_jsonl(yard / "set" / "more.jsonl", [JOBS[1]])
    assert not (yard / "answers").exists()
    assert ask(yard, jobs=("checks.jsonl", "more.jsonl")) == 0
    assert [line["id"] for line in lines(yard / "answers" / "more.jsonl")] == ["q02"]
    assert len(lines(yard / "answers" / "checks.jsonl")) == 3


def test_odd_characters_go_through_as_data(yard):
    assert ask(yard) == 0
    assert sent(yard / "stub", 3)["message"]["content"][3]["text"] == ODD


# --- running again ---

def test_a_second_run_asks_only_what_failed_or_was_not_asked_and_adds_lines(yard, capsys):
    (yard / "answers").mkdir()
    write_jsonl(yard / "answers" / "checks.jsonl", [
        {"id": "q01", "model": OURS, "finish": "stop", "answer": "red"},
        {"id": "q02", "model": OURS, "finish": "stop", "answer": "4"},
        {"id": "q02", "model": OURS, "finish": "error", "answer": None, "error": "an earlier failure"}])
    kept = (yard / "answers" / "checks.jsonl").read_bytes()
    assert ask(yard) == 0
    stub = yard / "stub"
    assert runs(stub) == 2
    assert sent(stub, 1)["message"]["content"] == [{"type": "text", "text": "Two and two?"}]
    after = (yard / "answers" / "checks.jsonl").read_bytes()
    assert after.startswith(kept)
    assert [line["id"] for line in lines(yard / "answers" / "checks.jsonl")][3:] == ["q02", 3]
    assert "1 already answered" in capsys.readouterr().out


def test_when_every_question_is_answered_it_says_so_and_starts_nothing(yard, capsys):
    (yard / "answers").mkdir()
    write_jsonl(yard / "answers" / "checks.jsonl", [
        {"id": "q01", "model": OURS, "finish": "stop"}, {"id": "q02", "model": OURS, "finish": "length"},
        {"id": 3, "model": OURS, "finish": "stop"}])
    assert ask(yard) == 0
    assert runs(yard / "stub") == 0
    assert capsys.readouterr().out == (
        "yardstick: every question is answered already (3 of 3); nothing asked.\n")


# --- failures ---

def test_a_failed_claude_is_recorded_and_the_rest_are_still_asked(yard, capsys):
    (yard / "stub" / "exit-1").write_text("1")
    (yard / "stub" / "reply-1.json").write_text('{"type": "system", "subtype": "init", "tools": [], "plugins": []}\n',
                                                encoding="utf-8")
    assert ask(yard) == 6
    got = lines(yard / "answers" / "checks.jsonl")
    assert got[0]["finish"] == "error" and got[0]["answer"] is None
    assert got[0]["error"] == "claude ended with exit 1: claude: the stand-in was told to fail"
    assert [line["finish"] for line in got[1:]] == ["stop", "stop"]
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == (
        "yardstick: 2 answered, 1 failed, 0 cut at the length limit, of 3 questions.")
    assert captured.err == "yardstick: 1 question failed (q01); run the same command again to " \
                           "ask it again.\n"


def test_a_reply_with_no_result_line_is_a_failure(yard):
    (yard / "stub" / "reply-2.json").write_text('{"type": "system", "subtype": "init", "tools": [], "plugins": []}\nnot json\n',
                                                encoding="utf-8")
    assert ask(yard) == 6
    got = lines(yard / "answers" / "checks.jsonl")[1]
    assert got["finish"] == "error"
    assert got["error"] == "claude's reply has no result line"


def test_a_result_that_is_an_error_is_a_failure_naming_its_kind(yard):
    (yard / "stub" / "reply-2.json").write_text(
        stream("", subtype="error_max_budget_usd", is_error=True, cost=1.0), encoding="utf-8")
    assert ask(yard) == 6
    got = lines(yard / "answers" / "checks.jsonl")[1]
    assert got["finish"] == "error" and got["answer"] is None
    assert got["error"] == "claude's result is an error: error_max_budget_usd"
    assert got["cost_usd"] == 1.0


def test_says_plainly_when_claude_is_not_there(yard, monkeypatch, capsys):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert ask(yard, "--claude", "no-such-claude") == 5
    assert capsys.readouterr().err == ("yardstick: no-such-claude is not a program that can be "
                                       "run; install Claude Code, or give --claude PROGRAM.\n")
    assert not (yard / "answers").exists()


# --- refusals, before anything is sent ---

def refused(yard, capsys, code):
    assert ask(yard) == code
    assert runs(yard / "stub") == 0
    assert not (yard / "answers").exists()
    return capsys.readouterr().err


def test_refuses_a_missing_picture_before_sending_anything(yard, capsys):
    os.remove(yard / "set" / "pictures" / "blue.jpg")
    picture = yard / "set" / "pictures" / "blue.jpg"
    assert refused(yard, capsys, 2) == (
        f"yardstick: {yard / 'set' / 'checks.jsonl'}, line 3 (3): cannot read the picture "
        f"{picture}: it is not there.\n")


def test_refuses_a_file_that_is_not_a_picture(yard, capsys):
    (yard / "set" / "pictures" / "blue.jpg").write_bytes(b"plain text, not a picture")
    assert refused(yard, capsys, 2).endswith(
        "is not a PNG, JPEG, GIF or WebP picture; give pictures only.\n")


def test_refuses_a_picture_over_5_mb(yard, capsys):
    (yard / "set" / "pictures" / "red.png").write_bytes(PNG + b"\0" * (5 * 1024 * 1024))
    assert "over the 5 MB a picture may be; make it smaller.\n" in refused(yard, capsys, 2)


@pytest.mark.parametrize("job, why", [
    ({"messages": [{"role": "user", "content": "x"}]}, "has no id"),
    ({"id": "", "messages": [{"role": "user", "content": "x"}]}, "has no id"),
    ({"id": "q01", "messages": [{"role": "user", "content": "x"}]}, "gives the id q01 twice"),
    ({"id": "q9", "messages": []}, "needs one user message, after at most one system message"),
    ({"id": "q9", "messages": [{"role": "user", "content": "x"},
                               {"role": "assistant", "content": "y"}]},
     "needs one user message, after at most one system message"),
    ({"id": "q9", "messages": [{"role": "user", "content": "x"},
                               {"role": "system", "content": "y"}]},
     "needs one user message, after at most one system message"),
    ({"id": "q9", "messages": [{"role": "system", "content": [{"type": "text", "text": "y"}]},
                               {"role": "user", "content": "x"}]},
     "its system message must be text"),
    ({"id": "q9", "messages": [{"role": "user", "content": [
        {"type": "audio", "path": "pictures/red.png"}]}]},
     "a part of type audio: only text and image parts go to Claude"),
    ({"id": "q9", "messages": [{"role": "user", "content": [{"type": "text"}]}]},
     "a text part with no text"),
    ({"id": "q9", "messages": [{"role": "user", "content": [{"type": "image"}]}]},
     "an image part with no path"),
    ({"id": "q9", "max_tokens": "lots", "messages": [{"role": "user", "content": "x"}]},
     "max_tokens must be a whole number"),
])
def test_refuses_a_job_not_in_the_form(yard, capsys, job, why):
    write_jsonl(yard / "set" / "checks.jsonl", JOBS + [job])
    err = refused(yard, capsys, 4)
    assert err.startswith(f"yardstick: {yard / 'set' / 'checks.jsonl'}, line 4")
    assert err.endswith(f"{why}.\n")


def test_refuses_a_jobs_file_that_is_not_json_lines(yard, capsys):
    (yard / "set" / "checks.jsonl").write_text('{"id": "q01"\n', encoding="utf-8")
    assert refused(yard, capsys, 4) == (
        f"yardstick: {yard / 'set' / 'checks.jsonl'}, line 1, is not a JSON object.\n")


def test_refuses_a_jobs_file_that_is_not_there(yard, capsys):
    assert ask(yard, jobs=("none.jsonl",)) == 2
    assert capsys.readouterr().err == (
        f"yardstick: cannot read {yard / 'set' / 'none.jsonl'}: it is not there.\n")


def test_checks_every_jobs_file_before_sending_anything(yard, capsys):
    write_jsonl(yard / "set" / "more.jsonl", [{"messages": []}])
    assert ask(yard, jobs=("checks.jsonl", "more.jsonl")) == 4
    assert runs(yard / "stub") == 0
    assert not (yard / "answers").exists()


def test_refuses_two_jobs_files_of_one_name(yard, capsys):
    (yard / "set" / "again").mkdir()
    write_jsonl(yard / "set" / "again" / "checks.jsonl", [JOBS[1]])
    assert ask(yard, jobs=("checks.jsonl", "again/checks.jsonl")) == 2
    assert "both write" in capsys.readouterr().err
    assert runs(yard / "stub") == 0


def test_refuses_an_answers_file_already_there_that_is_not_in_the_form(yard, capsys):
    (yard / "answers").mkdir()
    (yard / "answers" / "checks.jsonl").write_text('{"finish": "stop"}\n', encoding="utf-8")
    assert ask(yard) == 4
    assert capsys.readouterr().err == (
        f"yardstick: {yard / 'answers' / 'checks.jsonl'}, line 1, is not an answer with an id; "
        "it was not written by yardstick or lmt-batch: give another --out.\n")
    assert runs(yard / "stub") == 0


def test_refuses_an_out_that_is_a_file(yard, capsys):
    (yard / "answers").write_text("a file", encoding="utf-8")
    assert ask(yard) == 2
    assert capsys.readouterr().err == (
        f"yardstick: --out {yard / 'answers'} is not a folder; give a folder for the answers.\n")


def test_refuses_a_budget_that_is_not_a_number(yard, capsys):
    assert ask(yard, "--budget", "lots") == 2
    assert capsys.readouterr().err == ("yardstick: --budget lots: give the most a question may "
                                       "cost, in US dollars, such as 0.5.\n")


# --- the dry run, the program, --help ---

def test_a_dry_run_checks_everything_and_starts_and_writes_nothing(yard, capsys):
    assert ask(yard, "--dry-run") == 0
    assert runs(yard / "stub") == 0
    assert not (yard / "answers").exists()
    out = capsys.readouterr().out.splitlines()
    program = os.path.join(str(yard / "bin"), "claude")
    assert out == [
        ("yardstick: would ask 3 questions (of 3; 0 already answered here), with 3 pictures, each "
         "to a fresh claude-opus-5-5 at USD 1 at most"),
        (f"yardstick: would run, in a new empty folder each: {program} -p --model claude-opus-5-5 "
         "--restricted --strict-mcp-config --disable-slash-commands --no-chrome --permission-prompts none "
         "--tools '' --system-prompt '' --input-format stream-json --output-format stream-json "
         "--verbose --no-session-persistence --max-budget-usd 1 (a job's system message in place "
         "of '' where it has one)"),
        f"yardstick: would write the answers in {yard / 'answers'}",
        "yardstick: dry run: nothing sent or written."]


def test_a_dry_run_still_refuses_what_it_would_refuse(yard, capsys):
    os.remove(yard / "set" / "pictures" / "red.png")
    assert ask(yard, "--dry-run") == 2


def test_mark_sheets_reads_lmt_batchs_answers_and_the_yardsticks_alike(yard, tmp_path):
    assert ask(yard) == 0
    write_jsonl(tmp_path / "model.jsonl", [
        {"id": "q01", "profile": "q27-fp8+vision", "answer": None, "finish": "error"},
        {"id": "q01", "profile": "q27-fp8+vision", "answer": '{"colour": "crimson"}',
         "finish": "stop"},
        {"id": "q02", "profile": "q27-fp8+vision", "answer": "4", "finish": "stop"}])
    write_jsonl(tmp_path / "items.jsonl", [{"id": "q01"}, {"id": "q02"}, {"id": 3}])
    (tmp_path / "sheets").mkdir()
    assert mark_main(["sheets", "--items", str(tmp_path / "items.jsonl"), "--sets",
                      f"model={tmp_path / 'model.jsonl'}",
                      f"claude={yard / 'answers' / 'checks.jsonl'}",
                      "--out", str(tmp_path / "sheets"), "--key", str(tmp_path / "key.json"),
                      "--id", "id"], shuffle=lambda names: None) == 0
    sheet = {line["item"]: line["answers"] for line in lines(tmp_path / "sheets" / "sheet-1.jsonl")}
    assert sheet["q01"] == {"A": '{"colour": "crimson"}', "B": '{"colour": "red"}'}
    assert sheet["q02"] == {"A": "4", "B": '{"colour": "red"}'}
    assert sheet["3"] == {"A": "(no answer)", "B": '{"colour": "red"}'}


def test_yardstick_runs_as_a_program():
    done = subprocess.run([sys.executable, os.path.join(CHECKOUT, "yardstick"), "--help"],
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0
    assert "--out" in done.stdout and "--dry-run" in done.stdout


def test_help_says_what_yardstick_does(capsys):
    with pytest.raises(SystemExit) as leaving:
        main(["--help"])
    assert leaving.value.code == 0
    assert "fresh Claude" in capsys.readouterr().out


# --- error paths written with the code, each proven by breaking it (DIARY.md, 12 December 2026) ---

def test_refuses_a_jobs_file_that_is_not_utf_8(yard, capsys):
    (yard / "set" / "checks.jsonl").write_bytes(b'{"id": "\xff"}\n')
    err = refused(yard, capsys, 2)
    assert err.startswith(f"yardstick: cannot read {yard / 'set' / 'checks.jsonl'} (")
    assert err.endswith("); give a jobs file, one JSON object a line.\n")


def test_blank_lines_in_a_jobs_file_are_passed_over(yard):
    text = (yard / "set" / "checks.jsonl").read_text(encoding="utf-8")
    (yard / "set" / "checks.jsonl").write_text("\n" + text.replace("\n", "\n  \n"),
                                               encoding="utf-8")
    assert ask(yard) == 0
    assert runs(yard / "stub") == 3


def test_refuses_a_picture_path_that_is_a_folder(yard, capsys):
    os.remove(yard / "set" / "pictures" / "red.png")
    (yard / "set" / "pictures" / "red.png").mkdir()
    err = refused(yard, capsys, 2)
    assert err.startswith(f"yardstick: {yard / 'set' / 'checks.jsonl'}, line 1 (q01): cannot "
                          f"read the picture {yard / 'set' / 'pictures' / 'red.png'} (")


@pytest.mark.parametrize("content", [[], {"type": "text", "text": "x"}, 7])
def test_refuses_a_user_message_that_is_neither_text_nor_a_list_of_parts(yard, capsys, content):
    write_jsonl(yard / "set" / "checks.jsonl",
                [{"id": "q9", "messages": [{"role": "user", "content": content}]}])
    assert refused(yard, capsys, 4) == (
        f"yardstick: {yard / 'set' / 'checks.jsonl'}, line 1 (q9) its user message must be text "
        "or a list of parts.\n")


@pytest.mark.parametrize("budget", ["0", "-1"])
def test_refuses_a_budget_that_is_not_more_than_nothing(yard, capsys, budget):
    assert ask(yard, "--budget", budget) == 2
    assert capsys.readouterr().err == (f"yardstick: --budget {budget}: give the most a question "
                                       "may cost, in US dollars, such as 0.5.\n")


def test_a_missing_out_is_refused_by_the_parser_with_exit_2(yard, capsys):
    assert main([str(yard / "set" / "checks.jsonl")]) == 2
    assert "the following arguments are required: --out" in capsys.readouterr().err
    assert runs(yard / "stub") == 0


def test_one_question_is_counted_as_one_question(yard, capsys):
    write_jsonl(yard / "set" / "checks.jsonl", [JOBS[1]])
    assert ask(yard) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "yardstick: 1 answered, 0 failed, 0 cut at the length limit, of 1 question.")


def test_each_question_gets_a_line_with_its_time_and_cost_to_four_places(yard, capsys):
    (yard / "stub" / "reply-2.json").write_text(stream("4", cost=0.007876000000000001),
                                                encoding="utf-8")
    (yard / "stub" / "exit-3").write_text("1")
    (yard / "stub" / "reply-3.json").write_text('{"type": "system", "subtype": "init", "tools": [], "plugins": []}\n', encoding="utf-8")
    assert ask(yard) == 6
    assert capsys.readouterr().out.splitlines()[1:4] == [
        "q01: stop, 4 s, USD 0.0300", "q02: stop, 4 s, USD 0.0079",
        "3: claude ended with exit 1: claude: the stand-in was told to fail, 4 s, USD ?"]


def test_a_question_that_claude_never_answers_is_an_error_and_the_next_is_asked(yard, capsys):
    write_jsonl(yard / "set" / "checks.jsonl", JOBS[:2])
    (yard / "stub" / "hang-1").touch()
    (yard / "stub" / "reply-1.json").write_text('{"type": "system", "subtype": "init", "tools": [], "plugins": []}\n', encoding="utf-8")
    ticks = itertools.count(0.0, 4.0)
    line = [str(yard / "set" / "checks.jsonl"), "--out", str(yard / "answers")]
    assert main(line, clock=lambda: next(ticks), call_seconds=0.5) == 6
    first, second = lines(yard / "answers" / "checks.jsonl")
    assert (first["id"], first["finish"], first["answer"], first["error"]) == (
        "q01", "error", None, "claude gave no answer in 0.5 seconds, and was stopped")
    assert (second["id"], second["finish"]) == ("q02", "stop")
    assert runs(yard / "stub") == 2
    with pytest.raises(ProcessLookupError):
        os.kill(int((yard / "stub" / "pid-1.log").read_text(encoding="utf-8")), 0)


def test_stopped_it_leaves_no_claude_and_keeps_the_answers_there_are(yard, capsys):
    write_jsonl(yard / "set" / "checks.jsonl", JOBS[:2])
    (yard / "stub" / "stop-me-2").write_text(f"{os.getpid()} HUP\n", encoding="utf-8")
    assert ask(yard) == 129
    assert capsys.readouterr().err == ("yardstick: stopped; the answers written so far are kept: run the same command again to ask the rest.\n")
    assert [line["id"] for line in lines(yard / "answers" / "checks.jsonl")] == ["q01"]
    with pytest.raises(ProcessLookupError):
        os.kill(int((yard / "stub" / "pid-2.log").read_text(encoding="utf-8")), 0)


def test_no_claude_is_given_a_variable_that_could_take_the_questions_elsewhere(yard, monkeypatch):
    set_the_accounts_variables(monkeypatch)
    assert ask(yard) == 0
    for n in (1, 2, 3):
        assert handed_on((yard / "stub" / f"env-{n}.log").read_text(encoding="utf-8")) == HANDED_ON


@pytest.mark.parametrize("has, why", NOT_HELD)
def test_a_claude_that_has_a_tool_or_a_server_ends_the_run_and_its_answer_is_not_kept(yard, capsys, has, why):
    (yard / "stub" / "reply-2.json").write_text(claude_stream("4", **has), encoding="utf-8")
    (yard / "stub" / "hang-2").touch()
    assert ask(yard, call_seconds=5) == 31
    assert capsys.readouterr().err == (f"yardstick: q02: Claude was stopped, since {why}: it may have no tool and no MCP server. Its answer is not kept, and no "
                                       "more are asked; those before it are kept. See whether this Claude Code still takes the limits it is started with.\n")
    assert runs(yard / "stub") == 2
    assert [line["id"] for line in lines(yard / "answers" / "checks.jsonl")] == ["q01"]


@pytest.mark.parametrize("line, whose", [
    ({"id": "q01", "model": "claude-invented-2", "finish": "stop", "answer": "red"}, "claude-invented-2"),
    ({"id": "q01", "model": "claude-invented-2", "finish": "error", "answer": None}, "claude-invented-2"),
    ({"id": "q01", "profile": "q27-fp8", "finish": "stop", "answer": "red"}, "a model it does not name")])
@pytest.mark.parametrize("more", [[], ["--dry-run"]])
def test_an_answers_file_with_another_models_answers_is_refused_before_anything_is_asked(yard, capsys, line, whose, more):
    path = yard / "answers" / "checks.jsonl"
    path.parent.mkdir()
    write_jsonl(path, [{"id": "q02", "model": OURS, "finish": "stop", "answer": "4"}, line])
    kept = path.read_bytes()
    assert ask(yard, *more) == 4
    assert capsys.readouterr().err == (f"yardstick: {path}, line 2, is an answer of {whose}, and this run asks {OURS}: one file holds one model's "
                                       "answers, so give another --out.\n")
    assert runs(yard / "stub") == 0 and path.read_bytes() == kept


# --- Request 148, first piece: a paid answer is kept, and nothing blind lies where the marker reads ------------


def test_an_answer_with_an_exit_other_than_0_beside_it_is_kept_with_its_cost(yard):
    (yard / "stub" / "exit").write_text("1\n", encoding="utf-8")
    assert ask(yard) == 0
    rows = lines(yard / "answers" / "checks.jsonl")
    assert [(row["finish"], row["answer"], row["cost_usd"]) for row in rows] == [("stop", '{"colour": "red"}', 0.03)] * 3


def test_a_call_that_reached_its_cap_keeps_its_cost_and_says_why(yard, capsys):
    (yard / "stub" / "reply.json").write_text(stream("half", subtype="error_max_budget_usd", is_error=True, cost=1.02),
                                              encoding="utf-8")
    (yard / "stub" / "exit").write_text("1\n", encoding="utf-8")
    assert ask(yard) == 6
    rows = lines(yard / "answers" / "checks.jsonl")
    assert [row["cost_usd"] for row in rows] == [1.02] * 3
    assert rows[0]["error"] == "claude's result is an error: error_max_budget_usd"
    assert "USD 1.0200" in capsys.readouterr().out


def test_an_answer_that_came_before_claude_hung_is_kept(yard):
    (yard / "stub" / "hang-1").write_text("", encoding="utf-8")
    assert ask(yard, call_seconds=2) == 0
    assert lines(yard / "answers" / "checks.jsonl")[0]["finish"] == "stop"


def test_an_answer_holding_a_line_separator_is_read(yard):
    said = "one\u2028two\u0085three"
    text = "".join(json.dumps(json.loads(line), ensure_ascii=False) + "\n" for line in stream(said).split("\n") if line)
    (yard / "stub" / "reply.json").write_text(text, encoding="utf-8")
    assert ask(yard) == 0
    assert said in (yard / "answers" / "checks.jsonl").read_text(encoding="utf-8")


def test_a_second_bad_end_in_a_row_stops_the_asking_and_says_how_to_go_on(yard, capsys):
    (yard / "stub" / "exit").write_text("1\n", encoding="utf-8")
    (yard / "stub" / "reply.json").write_text("not json\n", encoding="utf-8")
    assert ask(yard) == 6
    assert runs(yard / "stub") == 2
    assert len(lines(yard / "answers" / "checks.jsonl")) == 2
    assert ("yardstick: two questions in a row ended badly, so no more were asked (a login or an allowance that has run out "
            "ends every one): see the reasons above, then run the same command again.\n") in capsys.readouterr().err


def test_calls_that_reached_their_cap_do_not_stop_the_asking(yard):
    (yard / "stub" / "reply.json").write_text(stream("half", subtype="error_max_budget_usd", is_error=True), encoding="utf-8")
    assert ask(yard) == 6
    assert runs(yard / "stub") == 3


def test_an_answer_between_two_bad_ends_starts_the_count_again(yard):
    for number in (1, 3):
        (yard / "stub" / f"reply-{number}.json").write_text("not json\n", encoding="utf-8")
    assert ask(yard) == 6
    assert runs(yard / "stub") == 3


def test_an_out_that_cannot_be_made_is_one_line(yard, capsys):
    (yard / "a-file").write_text("", encoding="utf-8")
    assert ask(yard, "--out", str(yard / "a-file" / "answers")) == 2
    assert capsys.readouterr().err.startswith("yardstick: cannot write ")


# --- one run at a time for one --out (gardener, 1 January, mend 3) ---

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_second_run_on_the_same_out_is_refused_and_asks_nothing(yard, capsys):
    out = yard / "answers"
    out.mkdir()
    held = os.open(out, os.O_RDONLY)
    try:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert ask(yard) == 32
    finally:
        os.close(held)
    assert runs(yard / "stub") == 0
    assert os.listdir(out) == []
    assert capsys.readouterr().err == (
        f"yardstick: another run of yardstick is at work in {out}: wait until it ends, or stop it. Nothing was asked.\n")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_what_another_run_answered_before_this_one_got_its_turn_is_not_asked_again(yard, monkeypatch):
    real = yardstick.only_one

    @contextlib.contextmanager
    def after_another(path, busy):
        write_jsonl(yard / "answers" / "checks.jsonl", [{"id": "q01", "model": OURS, "finish": "stop", "answer": "red"}])
        with real(path, busy):
            yield

    monkeypatch.setattr(yardstick, "only_one", after_another)
    assert ask(yard) == 0
    assert runs(yard / "stub") == 2
    assert [line["id"] for line in lines(yard / "answers" / "checks.jsonl")] == ["q01", "q02", 3]
