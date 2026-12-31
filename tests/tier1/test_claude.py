"""Tier 1: the Claude half of the reference attempt (PLAN.md, "The Claude reference attempt", step 1;
Settled 29): one turn of attempt's request made into a Messages API request, the reply made back
into attempt's form, and a turn's cost. Pure functions; the talk is invented."""

import pytest

from modelbenchtools import claude

RULES = "You work alone on one task. Use <write>, <edit> and <run> blocks."
TALK = [{"role": "system", "content": RULES},
        {"role": "user", "content": "Write greet.py: it prints Hello."},
        {"role": "assistant", "content": "<write path=\"greet.py\">print('Hello')</write>",
         "reasoning": "a reasoning kept by --keep-reasoning"},
        {"role": "user", "content": "[wrote greet.py]\n\n(answers so far: 1; no limit)"}]
BODY = {"model": "claude", "messages": TALK, "max_tokens": 30000, "temperature": 0.6, "seed": 11,
        "top_p": 0.95, "chat_template_kwargs": {"enable_thinking": True}}


def test_a_turn_becomes_one_messages_request_with_the_rules_as_the_system_prompt():
    talk = [dict(message) for message in TALK]
    assert claude.request(dict(BODY, messages=talk), "claude-opus-5-5", "high") == {
        "model": "claude-opus-5-5",
        "max_tokens": 30000,
        "system": RULES,
        "messages": [{"role": "user", "content": "Write greet.py: it prints Hello."},
                     {"role": "assistant",
                      "content": "<write path=\"greet.py\">print('Hello')</write>"},
                     {"role": "user", "content": "[wrote greet.py]\n\n(answers so far: 1; no limit)"}],
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "high"},
        "cache_control": {"type": "ephemeral"},
    }
    assert talk == TALK


def test_the_card_models_sampling_and_template_settings_are_not_sent():
    sent = claude.request(BODY, "claude-opus-5-5", "high")
    for name in ("temperature", "seed", "top_p", "chat_template_kwargs"):
        assert name not in sent


def test_a_talk_with_no_system_message_is_sent_with_no_system_prompt():
    sent = claude.request(dict(BODY, messages=TALK[1:2]), "claude-opus-5-5", "medium")
    assert "system" not in sent
    assert sent["messages"] == [TALK[1]]
    assert sent["output_config"] == {"effort": "medium"}


def test_the_reply_becomes_attempts_answer_text_no_reasoning_usage_and_finish():
    reply = {"type": "message", "stop_reason": "end_turn",
             "content": [{"type": "thinking", "thinking": "", "signature": "x"},
                         {"type": "text", "text": "<run>python3 greet.py</run>"},
                         {"type": "text", "text": "\n<done/>"}],
             "usage": {"input_tokens": 120, "output_tokens": 40}}
    assert claude.answer(reply) == ("<run>python3 greet.py</run>\n<done/>", "",
                                    {"input_tokens": 120, "output_tokens": 40}, "stop")


@pytest.mark.parametrize("stop, finish", [("end_turn", "stop"), ("max_tokens", "length"),
                                          ("refusal", "refusal"), ("stop_sequence", "stop_sequence"),
                                          (None, "unknown")])
def test_each_stop_reason_has_its_finish(stop, finish):
    reply = {"content": [{"type": "text", "text": "x"}], "stop_reason": stop, "usage": {}}
    assert claude.answer(reply)[3] == finish


def test_a_reply_with_no_text_is_an_empty_answer():
    assert claude.answer({"content": [], "stop_reason": "refusal", "usage": {}})[0] == ""


def test_a_turns_cost_counts_reading_writing_and_the_cache_at_the_models_prices():
    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000,
             "cache_read_input_tokens": 1_000_000, "cache_creation_input_tokens": 1_000_000}
    assert claude.cost(usage, claude.PRICES["claude-opus-5-5"]) == pytest.approx(29.2)
    assert claude.cost({"input_tokens": 2000, "output_tokens": 500, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
                       claude.PRICES["claude-opus-5-5"]) == pytest.approx(0.018)


def test_a_cache_count_that_is_null_costs_nothing():
    assert claude.cost({"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": None, "cache_creation_input_tokens": None},
                       claude.PRICES["claude-opus-5-5"]) == 0


@pytest.mark.parametrize("usage", [{}, {"output_tokens": 3}, {"input_tokens": 7, "output_tokens": None}])
def test_a_usage_without_what_was_read_or_written_is_refused_not_counted_as_nothing(usage):
    with pytest.raises(claude.ClaudeError, match="input_tokens and output_tokens"):
        claude.cost(usage, claude.PRICES["claude-opus-5-5"])


# --- Request 147, second piece: all four counts of a usage -------------------------------------------------


@pytest.mark.parametrize("missing", ["cache_read_input_tokens", "cache_creation_input_tokens"])
def test_a_usage_without_a_cache_count_is_refused_not_counted_as_nothing(missing):
    usage = {"input_tokens": 7, "output_tokens": 3, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    del usage[missing]
    with pytest.raises(claude.ClaudeError, match="cache_read_input_tokens and cache_creation_input_tokens"):
        claude.cost(usage, claude.PRICES["claude-opus-5-5"])
