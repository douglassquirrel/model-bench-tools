"""Tier 2: claude-relay, run in-process against stand-ins for server-run (tests/stubs/server-tools/
server-run, its server a folder) and for Claude's API (on 127.0.0.1), and its waiter run by sh
(PLAN.md, "The Claude reference attempt", step 2b; Settled 30). Requests, replies and the key are
invented."""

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
            status, body = (answer, {"type": "error", "error": {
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

def ended(tmp_path):
    (server(tmp_path) / "ended").write_text("", encoding="utf-8")

def then_put(k):
    return lambda tmp_path: put(tmp_path, k)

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

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_each_request_is_asked_of_claude_and_answered_until_the_attempt_ends(bench, api, capsys):
    address, _got, replies, steps = api
    put(bench, 1)
    replies += [reply("<run>ls</run>"), reply("<done/>")]
    steps += [then_put(2), ended]
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert answer(bench, 1) == {"text": "<run>ls</run>", "reasoning": "", "usage": USAGE,
                                "finish": "stop"}
    assert answer(bench, 2)["text"] == "<done/>"
    assert sorted(os.listdir(server(bench))) == ["answer-1.json", "answer-2.json", "ended",
                                                 "request-1.json", "request-2.json"]
    out = capsys.readouterr().out.splitlines()
    assert out[0] == ("claude-relay: claude-opus-5-5 at effort high, budget USD 20 (USD 0.00 spent "
                      f"before); turns handed over in {REMOTE} on the server")
    assert out[1] == "request 1: stop, 1000 in / 500 out, USD 0.0140 (USD 0.01 of 20 spent)"
    assert out[-1] == "claude-relay: the attempt ended; USD 0.03 spent in all"

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_claude_is_sent_the_turn_as_a_messages_request_with_the_effort_given(bench, api):
    address, got, _, _ = api
    put(bench, 1)
    assert main(arguments(bench, address, "--effort", "xhigh"), clock=ticks(),
                sleep=lambda s: None) == 0
    assert got == [{"model": "claude-opus-5-5", "max_tokens": 30000, "system": "the rules",
                    "messages": [{"role": "user", "content": "the task"}],
                    "thinking": {"type": "adaptive"}, "output_config": {"effort": "xhigh"},
                    "cache_control": {"type": "ephemeral"}}]

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_log_keeps_the_settings_and_each_turns_cost(bench, api):
    address, _, _, _ = api
    put(bench, 1)
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    got = log(bench)
    assert got[0] == {"event": "start", "model": "claude-opus-5-5", "effort": "high",
                      "budget_usd": 20.0, "api": address, "handover": REMOTE,
                      "prices": {"input": 4.0, "output": 20.0, "cache_read": 0.2,
                                 "cache_write": 5.0}}
    assert got[1] == {"event": "turn", "request": 1, "finish": "stop", "usage": USAGE,
                      "seconds": 2.0, "cost_usd": 0.014, "spent_usd": 0.014}
    assert got[2] == {"event": "ended", "spent_usd": 0.014}

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_budget_counts_what_the_log_says_was_spent_before(bench, api, capsys):
    address, got, _, _ = api
    (bench / "relay.jsonl").write_text(json.dumps({"event": "turn", "request": 7,
                                                   "cost_usd": 1.5, "spent_usd": 1.5}) + "\n")
    put(bench, 8)
    assert main(arguments(bench, address, budget="1.5"), clock=ticks(),
                sleep=lambda s: None) == 0
    assert got == []
    assert answer(bench, 8) == {"stop": "the budget of USD 1.5 is reached (USD 1.50 spent)"}
    out = capsys.readouterr().out.splitlines()
    assert out[-2:] == [
        "request 8: the budget of USD 1.5 is reached (USD 1.50 spent): told the attempt to stop",
        ("claude-relay: the attempt was told to stop at the budget; run the relay again with a "
        "higher --budget before resuming it")]

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_budget_reached_during_the_attempt_stops_it_at_the_next_turn(bench, api):
    address, got, replies, steps = api
    put(bench, 1)
    replies.append(reply("<run>ls</run>", usage={"input_tokens": 0, "output_tokens": 600_000}))
    steps += [then_put(2), ended]
    assert main(arguments(bench, address, budget="10"), clock=ticks(), sleep=lambda s: None) == 0
    assert len(got) == 1
    assert answer(bench, 2) == {"stop": "the budget of USD 10 is reached (USD 12.00 spent)"}
    assert log(bench)[-1] == {"event": "stop", "request": 2, "spent_usd": 12.0}

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_claude_error_is_handed_back_as_an_error_and_the_relay_goes_on(bench, api):
    address, _, replies, steps = api
    put(bench, 1)
    replies += [529, reply("<done/>")]
    steps += [then_put(2), ended]
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert answer(bench, 1) == {"error": "Claude's API refused the turn (HTTP 529, "
                                         "overloaded_error): Overloaded"}
    assert answer(bench, 2)["finish"] == "stop"
    assert log(bench)[1] == {"event": "error", "request": 1,
                             "error": "Claude's API refused the turn (HTTP 529, overloaded_error): "
                                      "Overloaded"}

@pytest.mark.xfail(strict=True, reason="waiting for the code")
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

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_with_no_wait_on_the_server_the_relay_waits_a_second_itself_between_looks(bench, api):
    address, _, _, _ = api
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        if len(slept) == 2:
            put(bench, 1)

    assert main(arguments(bench, address), clock=ticks(), sleep=sleep) == 0
    assert slept == [1, 1]
    assert answer(bench, 1)["finish"] == "stop"

@pytest.mark.xfail(strict=True, reason="waiting for the code")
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

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_failure_or_two_on_the_way_is_retried(bench, api):
    address, _, _, _ = api
    put(bench, 1)
    (bench / "stub" / "server-run-fails").write_text("2")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 0
    assert answer(bench, 1)["finish"] == "stop"

@pytest.mark.xfail(strict=True, reason="waiting for the code")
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

@pytest.mark.xfail(strict=True, reason="waiting for the code")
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
    assert second[-2:] == ["sh", f"{REMOTE}/answer-1.json"]

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_without_the_key_nothing_is_run(bench, api, monkeypatch, capsys):
    address, _, _, _ = api
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 5
    assert capsys.readouterr().err.startswith("claude-relay: ANTHROPIC_API_KEY is not set")
    assert not (bench / "stub" / "calls.log").exists()

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_server_tools_not_there_is_a_plain_message(bench, api, capsys):
    address, _, _, _ = api
    os.remove(bench / "server tools" / "server-run")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 20
    assert capsys.readouterr().err == (
        f"claude-relay: server-tools' server-run is not in {bench / 'server tools'}; clone "
        f"server-tools there, or set SERVER_TOOLS in {bench / 'machine.conf'} to the folder it is "
        "in.\n")

@pytest.mark.xfail(strict=True, reason="waiting for the code")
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

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_log_that_is_not_the_relays_is_refused(bench, api, capsys):
    address, _, _, _ = api
    (bench / "relay.jsonl").write_text("not json\n")
    assert main(arguments(bench, address), clock=ticks(), sleep=lambda s: None) == 4
    assert capsys.readouterr().err == (
        f"claude-relay: {bench / 'relay.jsonl'}, line 1, is not a line of the relay's log; give "
        "its own log, or a new file.\n")

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_model_with_prices_given_is_used(bench, api):
    address, got, _, _ = api
    put(bench, 1)
    assert main(arguments(bench, address, "--model", "claude-invented-9", "--prices",
                          "1,2,0.1,1.25"), clock=ticks(), sleep=lambda s: None) == 0
    assert got[0]["model"] == "claude-invented-9"
    assert log(bench)[1]["cost_usd"] == pytest.approx(0.002)

@pytest.mark.xfail(strict=True, reason="waiting for the code")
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

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_waiter_gives_the_newest_request_without_an_answer(tmp_path):
    for k in (1, 2, 10):
        (tmp_path / f"request-{k}.json").write_text(json.dumps({"k": k}))
    (tmp_path / "answer-10.json").write_text("{}")
    (tmp_path / "request-11.json.tmp").write_text("half")
    assert wait(tmp_path) == 'request 2\n{"k": 2}'

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_waiter_says_ended_first_and_waiting_when_there_is_nothing(tmp_path):
    assert wait(tmp_path) == "waiting\n"
    assert wait(tmp_path / "not there yet") == "waiting\n"
    (tmp_path / "request-1.json").write_text("{}")
    (tmp_path / "ended").write_text("")
    assert wait(tmp_path) == "ended\n"

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_writer_puts_the_answer_whole(tmp_path):
    path = tmp_path / "answer-1.json"
    subprocess.run(["sh", "-c", relay.WRITER, "sh", str(path)], input='{"text": "ok"}', text=True,
                   check=True)
    assert path.read_text() == '{"text": "ok"}'
    assert os.listdir(tmp_path) == ["answer-1.json"]

@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_claude_relay_runs_as_a_program():
    done = subprocess.run([sys.executable, os.path.join(CHECKOUT, "claude-relay"), "--help"],
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0
    assert "--handover" in done.stdout and "--budget" in done.stdout
