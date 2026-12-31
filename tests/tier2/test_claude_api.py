"""Tier 2: the Claude half sends one turn to Claude's Messages API (PLAN.md, "The Claude reference
attempt", step 1; Settled 29), here to a stand-in API on 127.0.0.1. Pinned: what is sent, headers
included; that nothing but the API's own address is reached; that the key is never in a message.
The key is invented."""

import http.server
import json
import os
import socket
import threading

import pytest

from modelbenchtools import claude

KEY = "sk-invented-key-for-tests"
REPLY = {"type": "message", "stop_reason": "end_turn",
         "content": [{"type": "text", "text": "<done/>"}],
         "usage": {"input_tokens": 10, "output_tokens": 2}}
SENT = {"model": "claude-opus-5-5", "max_tokens": 100, "messages": [{"role": "user", "content": "x"}]}


@pytest.fixture
def api():
    """A stand-in for Claude's API: answers with the status and body set, and keeps each request."""
    got, answer = [], {"status": 200, "body": REPLY}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            got.append((self.path, {name.lower(): value for name, value in self.headers.items()},
                        json.loads(body)))
            reply = json.dumps(answer["body"]).encode()
            self.send_response(answer["status"])
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *_arguments):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", got, answer
    server.shutdown()
    server.server_close()


def test_a_turn_is_posted_to_the_messages_address_with_the_key_and_the_version(api, monkeypatch):
    address, got, _ = api
    reached = []
    real = socket.create_connection

    def recording(where, *more, **keywords):
        reached.append(where)
        return real(where, *more, **keywords)

    monkeypatch.setattr(socket, "create_connection", recording)
    assert claude.ask(address, SENT, KEY) == REPLY
    path, headers, body = got[0]
    assert path == "/v1/messages"
    assert body == SENT
    assert headers["x-api-key"] == KEY
    assert headers["anthropic-version"] == "2026-10-21"
    assert headers["content-type"] == "application/json"
    assert reached == [("127.0.0.1", int(address.rsplit(":", 1)[1]))]


def test_a_refusal_by_the_api_is_a_plain_message_naming_the_status_never_the_key(api):
    address, _, answer = api
    answer.update(status=400, body={"type": "error", "error": {
        "type": "invalid_request_error", "message": "temperature: not supported on this model"}})
    with pytest.raises(claude.ClaudeError) as raised:
        claude.ask(address, SENT, KEY)
    assert str(raised.value) == ("Claude's API refused the turn (HTTP 400, invalid_request_error): "
                                 "temperature: not supported on this model")
    assert KEY not in str(raised.value)


def test_an_error_body_that_is_not_json_is_still_a_plain_message(api, monkeypatch):
    address, _, answer = api
    answer.update(status=529, body="overloaded")
    with pytest.raises(claude.ClaudeError) as raised:
        claude.ask(address, SENT, KEY)
    assert str(raised.value) == "Claude's API refused the turn (HTTP 529): overloaded"


def test_an_api_that_cannot_be_reached_is_a_plain_message():
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    with pytest.raises(claude.ClaudeError) as raised:
        claude.ask(f"http://127.0.0.1:{port}", SENT, KEY)
    assert str(raised.value).startswith(f"Claude's API at http://127.0.0.1:{port} could not be "
                                        "reached (")


def test_the_key_comes_from_the_environment_and_its_absence_says_how_to_give_it(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    assert claude.key_from_environment() == KEY
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(claude.ClaudeError) as raised:
        claude.key_from_environment()
    assert str(raised.value) == (
        "ANTHROPIC_API_KEY is not set: run the command through the key's secret set, "
        "secrets run anthropic --need ANTHROPIC_API_KEY -- COMMAND ...")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    with pytest.raises(claude.ClaudeError):
        claude.key_from_environment()


# --- Request 147, second piece read by gardener: three money mends (31 December 2026) ---------------------


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("key", [KEY + "\r", KEY + "\n", KEY + " ", KEY[:8] + " " + KEY[8:], KEY + "\u00e9", KEY + "\x00"],
                         ids=["cr", "lf", "trailing-space", "space-inside", "not-ascii", "nul"])
def test_a_key_that_no_key_looks_like_is_refused_and_not_shown(monkeypatch, key):
    monkeypatch.setattr(os, "environ", {"ANTHROPIC_API_KEY": key})
    with pytest.raises(claude.ClaudeError) as raised:
        claude.key_from_environment()
    assert str(raised.value) == ("ANTHROPIC_API_KEY holds a space, a line end or another character that no key has, so nothing is "
                                 "asked (the key is not shown here): put it in its secret set again.")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_header_that_cannot_be_sent_is_named_by_its_kind_and_never_shows_the_key():
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        address = f"http://127.0.0.1:{taken.getsockname()[1]}"
        with pytest.raises(claude.ClaudeError) as raised:
            claude.ask(address, SENT, KEY + "\r", timeout=5)
    assert KEY not in str(raised.value)
    assert str(raised.value) == (f"Claude's reply from {address} could not be read (ValueError), though the question may have been "
                                 "answered and billed")


@pytest.mark.parametrize("status", [400, 401, 413, 429, 499, 529])
def test_a_status_that_says_the_question_was_not_taken_is_not_billed(api, status):
    address, _, answer = api
    answer.update(status=status, body="no")
    with pytest.raises(claude.ClaudeError) as raised:
        claude.ask(address, SENT, KEY)
    assert raised.value.not_billed is True


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("status", [500, 502, 504, 520, 524])
def test_a_status_that_only_says_no_answer_came_is_not_taken_for_free(api, status):
    address, _, answer = api
    answer.update(status=status, body="gateway")
    with pytest.raises(claude.ClaudeError) as raised:
        claude.ask(address, SENT, KEY)
    assert raised.value.not_billed is False
    assert str(raised.value) == (f"Claude's API answered HTTP {status}: gateway. That does not say that the question was not "
                                 "taken, so it may be billed")
