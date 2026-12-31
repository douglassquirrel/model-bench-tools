"""Tier 2: claude-relay, run in-process against stand-ins for server-run (tests/stubs/server-tools/
server-run, its server a folder) and for Claude's API (on 127.0.0.1), and its waiter run by sh
(PLAN.md, "The Claude reference attempt", step 2b; Settled 30). Requests, replies and the key are
invented."""

import fcntl
import http.server
import json
import os
import socket
import subprocess
import sys
import threading

import pytest

from modelbenchtools import relay
from modelbenchtools.relay import main

STUBS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stubs")
CHECKOUT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KEY = "sk-invented-key-for-tests"
REMOTE = "/data/work/model-bench-tools/rounds/r1/handover"
TURN = {"model": "claude-opus-5-5", "max_tokens": 30000, "temperature": 0.6,
        "messages": [{"role": "system", "content": "the rules"},
                     {"role": "user", "content": "the task"}]}
USAGE = {"input_tokens": 1000, "output_tokens": 500, "cache_read_input_tokens": 0,
         "cache_creation_input_tokens": 0}

def reply(text, stop="end_turn", usage=None):
    return {"type": "message", "stop_reason": stop, "content": [{"type": "text", "text": text}],
            "usage": usage or USAGE}

@pytest.fixture
def bench(tmp_path, monkeypatch):
    stub = tmp_path / "stub"
    (stub / f"server{REMOTE}").mkdir(parents=True)
    monkeypatch.setenv("ROUND_STUB", str(stub))
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    tools = tmp_path / "server tools"
    tools.mkdir()
    os.symlink(os.path.join(STUBS, "server-tools", "server-run"), tools / "server-run")
    (tmp_path / "machine.conf").write_text(
        f"SERVER_TOOLS={tools}\nSERVER_SETTINGS=/invented/servers.conf\nSERVER=gex\n",
        encoding="utf-8")
    return tmp_path

def server(tmp_path):
    return tmp_path / "stub" / f"server{REMOTE}"

def put(tmp_path, k, body=TURN):
    (server(tmp_path) / f"request-{k}.json").write_text(json.dumps(body), encoding="utf-8")

@pytest.fixture
def api(bench):
    """A stand-in for Claude's API. Each request it is sent is kept; it answers with the next of
    its replies (an int is an HTTP error status), then does the next of its steps on the server
    folder (another request put, or the attempt ended)."""
    got, replies, steps = [], [], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            answer = replies.pop(0) if replies else reply("<done/>")
            if isinstance(answer, (bytes, tuple)):
                # Sent as it is; a tuple says a length that the body then falls short of.
                raw, length = answer if isinstance(answer, tuple) else (answer, len(answer))
                self.send_response(200)
                self.send_header("Content-Length", str(length))
                self.end_headers()
                self.wfile.write(raw)
                self.close_connection = True
                (steps.pop(0) if steps else ended)(bench)
                return
            status, body =(answer, {"type": "error", "error": {
                "type": "overloaded_error", "message": "Overloaded"}}) if isinstance(answer, int) \
                else (200, answer)
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            (steps.pop(0) if steps else ended)(bench)

        def log_message(self, *_arguments):
            pass

    stand_in = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=stand_in.serve_forever, kwargs={"poll_interval": 0.01},
                              daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{stand_in.server_port}", got, replies, steps
    stand_in.shutdown()
    stand_in.server_close()

def give_up(_seconds):
    raise AssertionError("the relay went on to wait for a request")


def ended(tmp_path):
    (server(tmp_path) / "ended").write_text("", encoding="utf-8")

def then_put(k):
    """The attempt's next turn: the talk has grown, so it is another question."""
    talk = [*TURN["messages"], {"role": "assistant", "content": "an answer"}, {"role": "user", "content": f"what came of turn {k - 1}"}]
    return lambda tmp_path: put(tmp_path, k, {**TURN, "messages": talk})

def arguments(tmp_path, address, *more, budget="20"):
    return ["--handover", REMOTE, "--log", str(tmp_path / "relay.jsonl"), "--budget", budget,
            "--api", address, "--settings", str(tmp_path / "machine.conf"), "--wait-seconds", "0",
            *more]

def log(tmp_path):
    return [json.loads(line) for line in (tmp_path / "relay.jsonl").read_text().splitlines()]

def answer(tmp_path, k):
    return json.loads((server(tmp_path) / f"answer-{k}.json").read_text())

def ticks():
    now = [0.0]

    def clock():
        now[0] += 2.0
        return now[0]
    return clock

def test_each_request_is_asked_of_claude_and_answered_until_the_attempt_ends(bench, api, capsys):
    address, _got, replies, steps = api
    put(bench, 1)
    replies += [reply("<run>ls</run>"), reply("<done/>")]
    steps += [then_put(2), ended]
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert answer(bench, 1) == {"text": "<run>ls</run>", "reasoning": "", "usage": USAGE,
                                "finish": "stop", "seconds": 2.0}
    assert answer(bench, 2)["text"] == "<done/>"
    assert sorted(os.listdir(server(bench))) == ["answer-1.json", "answer-2.json", "ended",
                                                 "request-1.json", "request-2.json"]
    out = capsys.readouterr().out.splitlines()
    assert out[0] == ("claude-relay: claude-opus-5-5 at effort high, budget USD 20 (USD 0.00 spent "
                      f"before); turns handed over in {REMOTE} on the server")
    assert out[1] == "request 1: stop, 1000 in / 500 out, USD 0.0140 (USD 0.01 of 20 spent)"
    assert out[-1] == "claude-relay: the attempt ended; USD 0.03 spent in all"

def test_claude_is_sent_the_turn_as_a_messages_request_with_the_effort_given(bench, api):
    address, got, _, _ = api
    put(bench, 1)
    assert main(arguments(bench, address, "--effort", "xhigh"), clock=ticks(),
                sleep=lambda s: None) == 0
    assert got == [{"model": "claude-opus-5-5", "max_tokens": 30000, "system": "the rules",
                    "messages": [{"role": "user", "content": "the task"}],
                    "thinking": {"type": "adaptive"}, "output_config": {"effort": "xhigh"},
                    "cache_control": {"type": "ephemeral"}}]

def test_the_log_keeps_the_settings_and_each_turns_cost(bench, api):
    address, _, _, _ = api
    put(bench, 1)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    got = log(bench)
    assert got[0] == {"event": "start", "model": "claude-opus-5-5", "effort": "high",
                      "budget_usd": 20.0, "api": address, "handover": REMOTE,
                      "prices": {"input": 4.0, "output": 20.0, "cache_read": 0.2,
                                 "cache_write": 5.0}}
    assert got[2] == {"event": "turn", "request": 1, "finish": "stop", "usage": USAGE,
                      "seconds": 2.0, "cost_usd": 0.014, "spent_usd": 0.014}
    assert got[3] == {"event": "ended", "spent_usd": 0.014}

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_budget_counts_what_the_log_says_was_spent_before(bench, api, capsys):
    address, got, _, _ = api
    (bench / "relay.jsonl").write_text(json.dumps({"event": "turn", "request": 7,
                                                   "cost_usd": 1.5, "spent_usd": 1.5}) + "\n")
    put(bench, 8)
    assert main(arguments(bench, address, budget="1.5"), clock=ticks(),
                sleep=lambda s: None) == 0
    assert got == []
    why = "the budget of USD 1.5 would be passed (USD 1.50 spent, and this turn may cost up to USD 0.60)"
    assert answer(bench, 8) == {"stop": why}
    out = capsys.readouterr().out.splitlines()
    assert out[-2:] == [
        f"request 8: {why}: told the attempt to stop",
        ("claude-relay: the attempt was told to stop at the budget; run the relay again with a "
        "higher --budget before resuming it")]

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_budget_reached_during_the_attempt_stops_it_at_the_next_turn(bench, api):
    address, got, replies, steps = api
    put(bench, 1)
    replies.append(reply("<run>ls</run>", usage={**USAGE, "input_tokens": 0, "output_tokens": 600_000}))
    steps += [then_put(2), ended]
    assert main(arguments(bench, address, budget="10"), clock=ticks(), sleep=lambda s: None) == 0
    assert len(got) == 1
    assert answer(bench, 2) == {"stop": "the budget of USD 10 would be passed (USD 12.00 spent, and this turn may cost up to USD 0.60)"}
    assert log(bench)[-1] == {"event": "stop", "request": 2, "spent_usd": 12.0}

def test_a_claude_error_is_handed_back_as_an_error_and_the_relay_goes_on(bench, api):
    address, _, replies, steps = api
    put(bench, 1)
    replies += [529, reply("<done/>")]
    steps += [then_put(2), ended]
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert answer(bench, 1) == {"error": "Claude's API refused the turn (HTTP 529, "
                                         "overloaded_error): Overloaded", "seconds": 2.0}
    assert answer(bench, 2)["finish"] == "stop"
    assert log(bench)[2] == {"event": "error", "request": 1, "not_billed": True,
                             "error": "Claude's API refused the turn (HTTP 529, overloaded_error): "
                                      "Overloaded"}

def test_a_request_that_is_not_json_is_answered_with_an_error(bench, api):
    address, got, _, _ = api
    (server(bench) / "request-1.json").write_text("{oops", encoding="utf-8")
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        ended(bench)

    assert main(arguments(bench, address), clock=ticks(), sleep=sleep) == 0
    assert got == []
    assert answer(bench, 1) == {"error": "request 1 is not a request the relay can read (JSON "
                                         "with model, max_tokens and messages)"}
    assert slept == [1]

def test_between_looks_that_find_no_request_the_relay_waits_a_second(bench, api):
    address, _, _, _ = api
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        if len(slept) == 2:
            put(bench, 1)

    assert main(arguments(bench, address), clock=ticks(), sleep=sleep) == 0
    assert slept == [1, 1]
    assert answer(bench, 1)["finish"] == "stop"

def test_the_server_unreachable_is_retried_then_a_plain_message(bench, api, capsys):
    address, got, _, _ = api
    (bench / "stub" / "server-run-fails").write_text("6")
    waited = []
    assert main(arguments(bench, address), clock=ticks(), sleep=waited.append) == 23
    assert waited == [30] * 5
    assert capsys.readouterr().err == (
        "claude-relay: server-run failed 6 times in a row (exit 255: ssh: connect to host "
        "203.0.113.7 port 22: Operation timed out); the relay stopped. Run it again when the "
        "server can be reached: the attempt waits, and asks again.\n")
    assert got == []

def test_a_failure_or_two_on_the_way_is_retried(bench, api):
    address, _, _, _ = api
    put(bench, 1)
    (bench / "stub" / "server-run-fails").write_text("2")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert answer(bench, 1)["finish"] == "stop"

def test_only_the_server_tools_and_claudes_api_are_reached(bench, api, monkeypatch):
    address, _, _, _ = api
    put(bench, 1)
    reached = []
    real = socket.create_connection

    def recording(where, *more, **keywords):
        reached.append(where)
        return real(where, *more, **keywords)

    monkeypatch.setattr(socket, "create_connection", recording)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert set(reached) == {("127.0.0.1", int(address.rsplit(":", 1)[1]))}

def test_server_run_is_given_the_waiter_and_the_writer_as_arguments(bench, api):
    address, _, _, _ = api
    put(bench, 1)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    calls = (bench / "stub" / "calls.log").read_text().split("--- server-run\n")[1:]
    first, second = calls[0].splitlines(), calls[1].splitlines()
    assert first[:8] == ["--settings", "/invented/servers.conf", "--server", "gex", "--timeout",
                         "15m", "--args", "sh"]
    assert first[8] == "-c" and first[-3:-1] == ["sh", REMOTE] and first[-1] == "0"
    assert second[:7] == ["--settings", "/invented/servers.conf", "--server", "gex", "--stdin",
                          "--args", "sh"]
    assert second[-3:] == ["sh", f"{REMOTE}/answer-1.json", str((server(bench) / "answer-1.json").stat().st_size)]

def test_without_the_key_nothing_is_run(bench, api, monkeypatch, capsys):
    address, _, _, _ = api
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 5
    assert capsys.readouterr().err.startswith("claude-relay: ANTHROPIC_API_KEY is not set")
    assert not (bench / "stub" / "calls.log").exists()

def test_server_tools_not_there_is_a_plain_message(bench, api, capsys):
    address, _, _, _ = api
    os.remove(bench / "server tools" / "server-run")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 20
    assert capsys.readouterr().err == (
        f"claude-relay: server-tools' server-run is not in {bench / 'server tools'}; clone "
        f"server-tools there, or set SERVER_TOOLS in {bench / 'machine.conf'} to the folder it is "
        "in.\n")

@pytest.mark.parametrize("more, message", [
    (["--budget", "0"], ("--budget 0: give the most the attempt may cost, in US dollars, more than "
                        "0.\n")),
    (["--model", "claude-invented-9"], ("no prices for claude-invented-9: give --prices READ,WRITTEN,"
                                       "CACHE_READ,CACHE_WRITE (USD a million tokens).\n")),
    (["--prices", "4,20"], ("--prices 4,20: give four numbers, READ,WRITTEN,CACHE_READ,CACHE_WRITE "
                           "(USD a million tokens).\n")),
])
def test_refusals(bench, api, capsys, more, message):
    address, _, _, _ = api
    assert main(arguments(bench, address, *more), clock=ticks(), sleep=lambda s: None) == 2
    assert capsys.readouterr().err == "claude-relay: " + message

def test_a_log_that_is_not_the_relays_is_refused(bench, api, capsys):
    address, _, _, _ = api
    (bench / "relay.jsonl").write_text("not json\n")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 4
    assert capsys.readouterr().err == (
        f"claude-relay: {bench / 'relay.jsonl'}, line 1, is not a line of the relay's log; give "
        "its own log, or a new file.\n")

def test_a_model_with_prices_given_is_used(bench, api):
    address, got, _, _ = api
    put(bench, 1)
    assert main(arguments(bench, address, "--model", "claude-invented-9", "--prices",
                          "1,2,0.1,1.25"), clock=ticks(), sleep=lambda s: None) == 0
    assert got[0]["model"] == "claude-invented-9"
    assert log(bench)[2]["cost_usd"] == pytest.approx(0.002)

def test_the_dry_run_says_what_it_would_run_and_runs_nothing(bench, api, capsys):
    address, got, _, _ = api
    assert main(arguments(bench, address, "--dry-run"), clock=ticks(), sleep=lambda s: None) == 0
    out = capsys.readouterr().out
    assert "would wait for each request with:" in out and "would ask claude-opus-5-5" in out
    assert "dry run: nothing asked or written." in out
    assert not (bench / "stub" / "calls.log").exists() and got == []
    assert not (bench / "relay.jsonl").exists()

# --- the waiter, as the server runs it ---

def wait(folder, seconds="0"):
    return subprocess.run(["sh", "-c", relay.WAITER, "sh", str(folder), seconds],
                          capture_output=True, text=True, check=True).stdout

def test_the_waiter_gives_the_newest_request_without_an_answer(tmp_path):
    for k in (1, 2, 10):
        (tmp_path / f"request-{k}.json").write_text(json.dumps({"k": k}))
    (tmp_path / "answer-2.json").write_text("{}")
    (tmp_path / "request-11.json.tmp").write_text("half")
    assert wait(tmp_path) == 'request 10\n{"k": 10}'

def test_the_waiter_says_ended_first_and_waiting_when_there_is_nothing(tmp_path):
    assert wait(tmp_path) == "waiting\n"
    assert wait(tmp_path / "not there yet") == "waiting\n"
    (tmp_path / "request-1.json").write_text("{}")
    (tmp_path / "ended").write_text("")
    assert wait(tmp_path) == "ended\n"

def write(path, sent, length):
    return subprocess.run(["sh", "-c", relay.WRITER, "sh", str(path), str(length)], input=sent.encode(), check=False).returncode

def test_the_writer_puts_the_answer_whole(tmp_path):
    path = tmp_path / "answer-1.json"
    assert write(path, '{"text": "één"}', 17) == 0
    assert path.read_text(encoding="utf-8") == '{"text": "één"}'
    assert os.listdir(tmp_path) == ["answer-1.json"]

@pytest.mark.parametrize("arrived", ["", '{"text": "o'])
def test_the_writer_puts_no_answer_that_was_cut_on_its_way(tmp_path, arrived):
    """A lost connection looks to the far side like the end of what was sent."""
    path = tmp_path / "answer-1.json"
    assert write(path, arrived, 14) != 0
    assert not path.exists()

def test_claude_relay_runs_as_a_program():
    done = subprocess.run([sys.executable, os.path.join(CHECKOUT, "claude-relay"), "--help"],
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0
    assert "--handover" in done.stdout and "--budget" in done.stdout


# --- error paths written with the code, each proven by breaking it (DIARY.md, 13 December 2026) ---

@pytest.mark.parametrize("more, message", [
    (["--budget", "lots"], ("--budget lots: give the most the attempt may cost, in US dollars, "
                           "more than 0.\n")),
    (["--prices", "a,b,c,d"], ("--prices a,b,c,d: give four numbers, READ,WRITTEN,CACHE_READ,"
                              "CACHE_WRITE (USD a million tokens).\n")),
])
def test_refusals_of_words_that_are_not_numbers(bench, api, capsys, more, message):
    address, _, _, _ = api
    assert main(arguments(bench, address, *more), clock=ticks(), sleep=lambda s: None) == 2
    assert capsys.readouterr().err == "claude-relay: " + message


def test_a_log_that_is_a_folder_is_refused(bench, api, capsys):
    address, _, _, _ = api
    (bench / "relay.jsonl").mkdir()
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 2
    assert capsys.readouterr().err == (
        f"claude-relay: --log {bench / 'relay.jsonl'} is a folder; give a file for the relay's log "
        "(JSON lines, only added).\n")


def test_blank_lines_and_lines_without_a_cost_are_passed_over_in_the_log(bench, api, capsys):
    address, _, _, _steps = api
    (bench / "relay.jsonl").write_text(
        '{"event": "turn", "cost_usd": 0.5}\n\n{"event": "start", "model": "x"}\n')
    put(bench, 1)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert "(USD 0.50 spent before)" in capsys.readouterr().out.splitlines()[0]


def test_this_machines_settings_refused_by_round_are_refused_here(bench, api, capsys):
    address, _, _, _ = api
    (bench / "machine.conf").write_text("SERVER_FOLDER=data/work\n", encoding="utf-8")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 2
    assert "SERVER_FOLDER is 'data/work': give the folder's whole path on the server" in \
        capsys.readouterr().err


def test_with_no_server_named_server_run_is_given_none(bench, api):
    address, _, _, _ = api
    (bench / "machine.conf").write_text(
        f"SERVER_TOOLS={bench / 'server tools'}\nSERVER_SETTINGS=/invented/servers.conf\n",
        encoding="utf-8")
    put(bench, 1)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert "--server" not in (bench / "stub" / "calls.log").read_text().splitlines()


def test_a_missing_option_is_refused_by_the_parser_with_exit_2(capsys):
    assert main(["--handover", REMOTE]) == 2
    assert "the following arguments are required" in capsys.readouterr().err


def test_help_says_what_the_relay_does(capsys):
    with pytest.raises(SystemExit) as leaving:
        main(["--help"])
    assert leaving.value.code == 0
    assert "Answer an attempt's turns" in capsys.readouterr().out


def test_an_ended_left_by_an_earlier_stop_does_not_end_a_new_relay(bench, api):
    address, got, _, steps = api
    put(bench, 1)
    (server(bench) / "answer-1.json").write_text('{"stop": "the budget"}', encoding="utf-8")
    ended(bench)

    def sleep(seconds):
        if (server(bench) / "ended").exists():
            os.remove(server(bench) / "ended")
            put(bench, 2)

    steps.append(ended)
    assert main(arguments(bench, address), clock=ticks(), sleep=sleep) == 0
    assert len(got) == 1
    assert answer(bench, 2)["finish"] == "stop"


def test_server_run_is_run_as_the_account_the_settings_name(bench, api):
    address, _, _, _ = api
    with open(bench / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write("RUN_AS=miao\n")
    put(bench, 1)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    calls = (bench / "stub" / "calls.log").read_text().split("--- server-run\n")[1:]
    for call in calls:
        assert call.splitlines()[:5] == ["--settings", "/invented/servers.conf", "--server", "gex",
                                         "--run-as"] and call.splitlines()[5] == "miao"


# --- One relay at a time, and no answer paid for twice (PLAN.md, "One relay at a time for Claude's attempt") ---



def test_what_was_spent_is_every_turns_cost_and_not_the_last_sum(bench, api, capsys):
    """As two relays at once left it, each with a sum of its own."""
    address, _, _, _ = api
    lines = [("turn", 1.5, 1.5), ("turn", 1.25, 1.25), ("turn", 0.5, 2.0)]
    (bench / "relay.jsonl").write_text("".join(
        json.dumps({"event": event, "request": 1, "cost_usd": cost, "spent_usd": spent}) + "\n" for event, cost, spent in lines))
    assert main(arguments(bench, address, "--dry-run"), clock=ticks(), sleep=lambda s: None) == 0
    assert "budget USD 20 (USD 3.25 spent before)" in capsys.readouterr().out


@pytest.mark.parametrize("more", [[], ["--dry-run"]])
def test_a_second_relay_on_the_same_log_is_refused_and_asks_nothing(bench, api, capsys, more):
    address, got, _, _ = api
    put(bench, 1)
    (bench / "relay.jsonl").write_text("")
    with open(bench / "relay.jsonl", encoding="utf-8") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert main(arguments(bench, address, *more), clock=ticks(), sleep=lambda s: None) == 32
    assert capsys.readouterr() == ("", (
        f"claude-relay: another claude-relay is at work with the log {bench / 'relay.jsonl'}: two would ask Claude everything twice, and each turn would "
        "be paid for twice. Wait until it ends, or stop it (pgrep -fl claude-relay shows it).\n"))
    assert got == [] and not (bench / "stub" / "calls.log").exists()


def lose_the_server_on_the_answer(bench, api):
    """A relay that asked Claude and then could not write the answer on the server."""
    address, got, replies, steps = api
    put(bench, 1)
    replies.append(reply("<run>ls</run>"))
    steps.append(lambda tmp_path: (tmp_path / "stub" / "server-run-fails").write_text("6"))
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 23
    assert len(got) == 1 and not (server(bench) / "answer-1.json").exists()


@pytest.mark.parametrize("request_now", [1, 2])
def test_an_answer_that_could_not_be_handed_over_is_kept_and_not_bought_again(bench, api, capsys, request_now):
    """2: the attempt gave up waiting for the first, and asked the same again."""
    lose_the_server_on_the_answer(bench, api)
    address, got, _, _ = api
    if request_now == 2:
        put(bench, 2)
    capsys.readouterr()
    assert main(arguments(bench, address, budget="0.01"), clock=ticks(), sleep=lambda s: ended(bench)) == 0
    assert len(got) == 1
    assert answer(bench, request_now) == {"text": "<run>ls</run>", "reasoning": "", "usage": USAGE, "finish": "stop", "seconds": 2.0}
    assert f"request {request_now}: answered with what Claude had said to the same question; nothing asked\n" in capsys.readouterr().out
    assert [(line["event"], line.get("request")) for line in log(bench) if line["event"] != "start"] == [
        ("asked", 1), ("turn", 1), ("kept answer", request_now), ("ended", None)]


def test_an_answer_that_came_too_late_is_given_to_the_same_question_asked_again(bench, api):
    """The attempt gives up on its request while Claude answers it: the writing goes well, and nobody reads it."""
    address, got, _, steps = api
    put(bench, 1)
    steps.append(lambda tmp_path: put(tmp_path, 2))
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: ended(bench)) == 0
    assert len(got) == 1
    assert answer(bench, 1) == answer(bench, 2)
    assert [line["event"] for line in log(bench)] == ["start", "asked", "turn", "kept answer", "ended"]


@pytest.mark.parametrize("change", [["--effort", "xhigh"], ["--model", "claude-invented-9", "--prices", "1,2,0.1,1.25"],
                                    ["--handover", REMOTE.replace("r1", "r2")]])
def test_a_kept_answer_is_not_given_to_another_model_effort_or_attempt(bench, api, change):
    lose_the_server_on_the_answer(bench, api)
    address, got, _, steps = api
    other = bench / "stub" / f"server{REMOTE.replace('r1', 'r2')}"
    other.mkdir(parents=True)
    (other / "request-1.json").write_text(json.dumps(TURN), encoding="utf-8")

    def end_both(_):
        for folder in (other, server(bench)):
            (folder / "ended").write_text("", encoding="utf-8")

    steps.append(end_both)
    assert main(arguments(bench, address, *change), clock=ticks(), sleep=end_both) == 0
    assert len(got) == 2


def test_a_kept_answer_that_cannot_be_read_is_said_and_the_question_asked(bench, api, capsys):
    address, got, _, _ = api
    put(bench, 1)
    (bench / "relay.jsonl.kept").write_text('{"question": "a', encoding="utf-8")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert len(got) == 1 and answer(bench, 1)["finish"] == "stop"
    assert f"claude-relay: {bench / 'relay.jsonl.kept'} cannot be read, so the answer it kept, if any, is lost" in capsys.readouterr().out


def test_an_answer_that_cannot_be_kept_is_handed_over_all_the_same(bench, api, capsys):
    address, _, _, _ = api
    put(bench, 1)
    (bench / "relay.jsonl.kept").mkdir()
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert answer(bench, 1)["finish"] == "stop"
    assert "request 1: its answer could not be kept here (Is a directory)" in capsys.readouterr().out


def test_a_kept_answer_is_not_given_to_another_question(bench, api):
    lose_the_server_on_the_answer(bench, api)
    address, got, replies, _ = api
    put(bench, 2, {**TURN, "messages": [*TURN["messages"], {"role": "assistant", "content": "x"}, {"role": "user", "content": "go on"}]})
    replies.append(reply("<done/>"))
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert len(got) == 2 and answer(bench, 2)["text"] == "<done/>"


def test_a_log_in_a_folder_that_is_not_there_is_a_plain_message(bench, api, capsys):
    address, got, _, _ = api
    argv = arguments(bench, address)
    argv[argv.index("--log") + 1] = str(bench / "none" / "relay.jsonl")
    assert main(argv, clock=ticks(), sleep=lambda s: None) == 2
    assert capsys.readouterr().err == (f"claude-relay: --log {bench / 'none' / 'relay.jsonl'} cannot be written (No such file or directory): name a file "
                                       "in a folder that is there.\n")
    assert got == []


def test_a_request_the_attempt_gave_up_on_is_never_asked_once_a_newer_one_is_answered(tmp_path):
    """The attempt waits for its newest request alone: an answer to an older one is paid for and read by nobody."""
    for name in ("request-1.json", "request-2.json", "answer-2.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    assert wait(tmp_path) == "waiting\n"


# --- Request 110 (gardener): what mending cannot be waited for, and a usage that cannot be read ----------------


@pytest.mark.parametrize("code", [120, 124, 125, 223])
def test_what_server_run_refuses_ends_the_relay_at_once(bench, api, capsys, code):
    address, got, _, _ = api
    (bench / "stub" / "server-run-exit").write_text(f"{code}\n")
    waited = []
    assert main(arguments(bench, address), clock=ticks(), sleep=waited.append) == 22
    assert waited == [] and got == []
    assert capsys.readouterr().err == (
        f"claude-relay: server-run refused (exit {code}: server-run: the stand-in was told to refuse); waiting does not mend "
        "that, so the relay stopped. Mend what it says, then run it again: the attempt waits, and asks again.\n")


def test_server_runs_own_time_limit_is_tried_again(bench, api):
    address, _, _, _ = api
    (bench / "stub" / "server-run-exit").write_text("126\n")
    waited = []
    assert main(arguments(bench, address), clock=ticks(), sleep=waited.append) == 23
    assert waited == [30] * 5


@pytest.mark.parametrize("usage", [{}, {"input_tokens": 7, "completion_tokens": 3}, {"input_tokens": "7", "output_tokens": 3},
                                   {"input_tokens": True, "output_tokens": 3}])
def test_an_answer_whose_cost_cannot_be_known_stops_the_relay(bench, api, capsys, usage):
    address, got, replies, _ = api
    put(bench, 1)
    replies.append({**reply("<done/>"), "usage": usage})
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 5
    said = capsys.readouterr().err
    assert "input_tokens and output_tokens" in said and json.dumps(usage, sort_keys=True) in said
    assert len(got) == 1


# --- Request 147, second piece: a turn that was cut is in the sum, and a half line is no end of the log -------


def cap_of(sent):
    return round((sent["max_tokens"] * 20.0 + len(json.dumps(sent).encode()) * 5.0) / 1_000_000, 6)


def unanswered(tmp_path, cap, request=1):
    lines = [{"event": "start"}, {"event": "asked", "request": request, "cap_usd": cap}]
    (tmp_path / "relay.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


def test_a_line_with_the_most_a_turn_may_cost_is_written_before_claude_is_asked(bench, api):
    address, got, _, _ = api
    put(bench, 1)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    events = log(bench)
    assert [e["event"] for e in events] == ["start", "asked", "turn", "ended"]
    assert events[1] == {"event": "asked", "request": 1, "cap_usd": cap_of(got[0])}


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_turn_asked_and_never_answered_counts_at_its_cap_and_is_said(bench, api, capsys):
    address, got, _, _ = api
    unanswered(bench, 1.5)
    put(bench, 2)
    assert main(arguments(bench, address, budget="1"), clock=ticks(), sleep=lambda s: None) == 0
    assert got == []
    assert ("claude-relay: 1 turn was asked and never answered: it is counted at the most it may cost, USD 1.50"
            in capsys.readouterr().out)
    assert answer(bench, 2) == {"stop": "the budget of USD 1 would be passed (USD 1.50 spent, and this turn may cost up to USD 0.60)"}


def test_a_refusal_by_claudes_api_costs_nothing(bench, api, capsys):
    address, _, replies, _ = api
    put(bench, 1)
    replies.append(529)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert "USD 0.00 spent in all" in capsys.readouterr().out
    assert log(bench)[2]["not_billed"] is True


@pytest.mark.parametrize("sent", [b"not json", (b'{"type": "message"', 500)], ids=["not-json", "cut-short"])
def test_a_reply_that_cannot_be_read_is_an_error_that_counts_at_its_cap(bench, api, capsys, sent):
    address, got, replies, _ = api
    put(bench, 1)
    replies.append(sent)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert "could not be read" in answer(bench, 1)["error"]
    assert f"USD {cap_of(got[0]):.2f} spent in all" in capsys.readouterr().out
    assert "not_billed" not in log(bench)[2]


def test_an_api_that_cannot_be_reached_costs_nothing(bench, capsys):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{taken.getsockname()[1]}"
    put(bench, 1)
    looked = iter([None, None])

    def sleep(_seconds):
        next(looked)
        ended(bench)

    assert main(arguments(bench, address), clock=ticks(), sleep=sleep) == 0
    assert "USD 0.00 spent in all" in capsys.readouterr().out


def test_a_log_whose_last_line_was_cut_is_read_and_goes_on_from_the_last_whole_one(bench, api, capsys):
    address, _, _, _ = api
    (bench / "relay.jsonl").write_text('{"event": "turn", "cost_usd": 0.5}\n{"event": "tur', encoding="utf-8")
    put(bench, 1)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert "USD 0.50 spent before" in capsys.readouterr().out
    assert [e["event"] for e in log(bench)][:2] == ["turn", "start"]


def test_a_file_of_one_unended_line_that_is_no_log_is_refused_and_left_alone(bench, api):
    address, _, _, _ = api
    (bench / "relay.jsonl").write_text("some notes of mine", encoding="utf-8")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 4
    assert (bench / "relay.jsonl").read_text() == "some notes of mine"


def test_a_named_settings_file_that_is_not_there_is_refused(bench, api, capsys):
    address, got, _, _ = api
    argv = arguments(bench, address)
    argv[argv.index("--settings") + 1] = str(bench / "machin.conf")
    assert main(argv, clock=ticks(), sleep=lambda s: None) == 2
    assert f"no settings file at {bench / 'machin.conf'}" in capsys.readouterr().err
    assert got == []


# --- Request 147, second piece read by gardener: three money mends (31 December 2026) ---------------------


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_turn_that_could_pass_the_budget_is_not_asked(bench, api):
    address, got, _, _ = api
    (bench / "relay.jsonl").write_text(json.dumps({"event": "turn", "request": 1, "cost_usd": 19.5, "spent_usd": 19.5}) + "\n")
    put(bench, 2)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert got == []
    assert answer(bench, 2) == {"stop": "the budget of USD 20 would be passed (USD 19.50 spent, and this turn may cost up to USD 0.60)"}


def test_a_turn_that_fits_in_what_is_left_of_the_budget_is_asked(bench, api):
    address, got, _, _ = api
    put(bench, 1)
    assert main(arguments(bench, address, budget="0.61"), clock=ticks(), sleep=lambda s: None) == 0
    assert len(got) == 1


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_gateway_timeout_counts_at_the_turns_cap(bench, api, capsys):
    address, got, replies, _ = api
    put(bench, 1)
    replies.append(504)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert f"USD {cap_of(got[0]):.2f} spent in all" in capsys.readouterr().out
    assert "not_billed" not in log(bench)[2]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_key_with_a_line_end_stops_the_relay_before_anything_and_is_in_no_message(bench, api, monkeypatch, capsys):
    address, got, _, _ = api
    monkeypatch.setattr(os, "environ", {**os.environ, "ANTHROPIC_API_KEY": KEY + "\r"})
    put(bench, 1)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: ended(bench)) == 5
    said = capsys.readouterr()
    assert KEY not in said.out + said.err
    assert got == []
    assert not (bench / "relay.jsonl").exists()


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("word", ["nan", "inf"])
def test_a_budget_that_is_no_limit_is_refused(bench, api, capsys, word):
    address, got, _, _ = api
    assert main(arguments(bench, address, budget=word), sleep=give_up) == 2
    assert f"--budget {word}: give the most the attempt may cost" in capsys.readouterr().err
    assert got == []


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("prices", ["nan,20,0.2,5", "4,inf,0.2,5"])
def test_a_price_that_is_not_a_number_is_refused(bench, api, capsys, prices):
    address, got, _, _ = api
    assert main(arguments(bench, address, "--prices", prices), sleep=give_up) == 2
    assert f"--prices {prices}: give four numbers" in capsys.readouterr().err
    assert got == []
