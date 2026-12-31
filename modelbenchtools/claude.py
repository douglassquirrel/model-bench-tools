"""The Claude half of the reference attempt (PLAN.md, "The Claude reference attempt", step 1; Settled
29): one turn of attempt's request (OpenAI-style) made into a request to Claude's Messages API, the
reply made back into attempt's form, and the turn's cost. Standard library only; the key comes from
the environment (a secret set, through `secrets run`) and is never put in a message."""

import http.client
import json
import os
import urllib.error
import urllib.request

API_VERSION = "2026-10-21"
# USD a million tokens: read, written, read from the cache, written to the cache (five minutes).
PRICES = {"claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.20, "cache_write": 5.0}}
_FINISH = {"end_turn": "stop", "max_tokens": "length", "refusal": "refusal"}


class ClaudeError(Exception):
    """A plain message about Claude's API. not_billed: the question never got there, or was refused, so it cost nothing."""

    def __init__(self, message, not_billed=False):
        super().__init__(message)
        self.not_billed = not_billed


def request(body, model, effort):
    """attempt's turn as a Messages API request. The rules (the first message, a system one) go as
    the system prompt; an answer's reasoning, the card models' sampling and template settings are
    not sent. The talk given is not changed."""
    talk = body["messages"]
    system = None
    if talk and talk[0]["role"] == "system":
        system, talk = talk[0]["content"], talk[1:]
    sent = {"model": model, "max_tokens": body["max_tokens"]}
    if system is not None:
        sent["system"] = system
    sent["messages"] = [{"role": message["role"], "content": message["content"]}
                        for message in talk]
    sent["thinking"] = {"type": "adaptive"}
    sent["output_config"] = {"effort": effort}
    sent["cache_control"] = {"type": "ephemeral"}
    return sent


def answer(reply):
    """(text, reasoning, usage, finish), as attempt reads a card model's answer. Claude returns no
    reasoning, so it is empty."""
    text = "".join(block.get("text", "") for block in reply.get("content", [])
                   if block.get("type") == "text")
    stop = reply.get("stop_reason")
    return text, "", reply.get("usage", {}), _FINISH.get(stop, stop or "unknown")


def most(sent, prices):
    """The most a request may cost in USD: all it may write, and every byte of it read at the dearest input price (a token is
    at least a byte)."""
    read = max(prices["input"], prices["cache_read"], prices["cache_write"])
    return (sent["max_tokens"] * prices["output"] + len(json.dumps(sent).encode()) * read) / 1_000_000


def cost(usage, prices):
    """The turn's cost in USD, from its usage and the model's prices. All four counts must be there; a cache count may be null."""
    def number(name):
        value = usage.get(name)
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    cache = ("cache_read_input_tokens", "cache_creation_input_tokens")
    if not (all(number(name) for name in ("input_tokens", "output_tokens"))
            and all(name in usage and (usage[name] is None or number(name)) for name in cache)):
        raise ClaudeError("the answer's usage does not give input_tokens and output_tokens as numbers, and cache_read_input_tokens "
                          "and cache_creation_input_tokens as numbers or null, so what it cost cannot be known: it gave "
                          f"{json.dumps(usage, sort_keys=True)}")

    def tokens(name):
        return usage[name] or 0

    return (tokens("input_tokens") * prices["input"] + tokens("output_tokens") * prices["output"]
            + tokens("cache_read_input_tokens") * prices["cache_read"]
            + tokens("cache_creation_input_tokens") * prices["cache_write"]) / 1_000_000


def ask(api, body, key, timeout=3000):
    """Claude's reply to one request, from API/v1/messages. A proxy the account has set is heeded, unlike in attempt: the API is
    reached over TLS, so a proxy sees the address and neither the talk nor the key, and on some networks it is the only way
    out."""
    sent = urllib.request.Request(
        api.rstrip("/") + "/v1/messages", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-api-key": key,
                 "anthropic-version": API_VERSION})
    try:
        with urllib.request.urlopen(sent, timeout=timeout) as reply:
            found = json.load(reply)
        if not isinstance(found, dict):
            raise TypeError("not a JSON object")
        return found
    except urllib.error.HTTPError as error:
        said = error.read().decode("utf-8", "replace")
        try:
            detail = json.loads(said)["error"]
            kind, said = f", {detail['type']}", detail["message"]
        except (ValueError, KeyError, TypeError):
            kind, said = "", said.strip().strip('"')[:300]
        # Only these say that the question was not taken; after any other, Claude may have written for minutes.
        not_taken = 400 <= error.code < 500 or error.code == 529
        told = (f"Claude's API refused the turn (HTTP {error.code}{kind}): {said}" if not_taken else
                f"Claude's API answered HTTP {error.code}{kind}: {said}. That does not say that the question was not taken, "
                "so it may be billed")
        raise ClaudeError(told.replace(key, "[key]"), not_billed=not_taken) from None
    except urllib.error.URLError as error:
        # urllib gives this where the question could not be sent.
        raise ClaudeError(f"Claude's API at {api} could not be reached ({error.reason})", not_billed=True) from None
    except (OSError, http.client.HTTPException, ValueError, TypeError) as error:
        # The kind alone: http.client's own words can hold the header it would not send, the key and all.
        raise ClaudeError(f"Claude's reply from {api} could not be read ({type(error).__name__}), though the question may have "
                          "been answered and billed") from None


def key_from_environment():
    """The API key, from ANTHROPIC_API_KEY only."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise ClaudeError("ANTHROPIC_API_KEY is not set: run the command through the key's secret "
                          "set, secrets run anthropic --need ANTHROPIC_API_KEY -- COMMAND ...")
    # A line end from a secret file would stop the request with the key in the complaint.
    if not all("!" <= letter <= "~" for letter in key):
        raise ClaudeError("ANTHROPIC_API_KEY holds a space, a line end or another character that no key has, so nothing is "
                          "asked (the key is not shown here): put it in its secret set again.")
    return key
