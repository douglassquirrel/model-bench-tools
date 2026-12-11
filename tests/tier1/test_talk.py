"""Tier 1: the pure parts of a turn with the model (PLAN.md, "Step 2", attempt), as
the harness attempt replaces does them."""

import pytest

from modelbenchtools import talk


def test_reasoning_in_think_tags_is_taken_out():
    assert talk.clean_answer("<think>plan</think>\n<run>ls</run>", "", think=True) == (
        "\n<run>ls</run>", False)


def test_with_separate_reasoning_the_text_is_kept():
    assert talk.clean_answer("<run>ls</run>", "a plan", think=True) == ("<run>ls</run>", False)


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_answer_cut_off_in_its_reasoning_is_carried_out_not_at_all():
    assert talk.clean_answer("I think <run>rm x</run> and", "", think=True, finish="length") == (
        "", True)


def test_without_thinking_an_answer_is_never_taken_as_cut_off():
    assert talk.clean_answer("<run>ls</run>", "", think=False) == ("<run>ls</run>", False)


def test_only_what_follows_the_last_closing_think_tag_is_kept():
    assert talk.clean_answer("half a plan</think>\n<done/>", "", think=True) == ("\n<done/>", False)


def test_done_is_a_line_of_its_own():
    assert talk.said_done("All finished.\n<done/>\n")
    assert talk.said_done("  <done/>  ")
    assert not talk.said_done("I will write <done/> when finished.")


def test_output_up_to_8000_characters_is_kept_whole():
    assert talk.shorten_output("x" * 8000) == "x" * 8000


def test_longer_output_keeps_its_start_and_end():
    text = "a" * 3000 + "b" * 2001 + "c" * 5000
    assert talk.shorten_output(text) == (
        "a" * 3000 + "\n[... 2001 characters left out ...]\n" + "c" * 5000)


def _talk(n, size):
    return [{"role": "system", "content": "rules"}, {"role": "user", "content": "task"}] + [
        {"role": "user" if i % 2 else "assistant", "content": str(i) * size} for i in range(n)]


def test_talk_within_the_limit_is_left_as_it_is():
    messages = _talk(10, 600)
    assert talk.shorten_talk(messages, max_context=10000) == _talk(10, 600)


def test_older_talk_is_shortened_first_and_the_last_six_never():
    messages = talk.shorten_talk(_talk(12, 3000), max_context=5000)
    assert messages[:2] == _talk(12, 3000)[:2]
    assert messages[2]["content"] == (
        "0" * 200 + "\n[... older text left out to save room ...]\n" + "0" * 150)
    assert messages[-6:] == _talk(12, 3000)[-6:]


def test_the_rules_say_how_to_act_and_what_python_is():
    text = talk.rules_text(python_said="3.14", command_seconds=300, start_from=False,
                           given=False, turns=200, minutes=120)
    assert "<run>a shell command, run with bash in your folder, at most 300 seconds</run>" in text
    assert "python3 is 3.14." in text
    assert "a folder that starts empty" in text
    assert "all your tests pass" in text
    assert text.endswith("You have at most 200 answers and 120 minutes; when they are used up, "
                         "the files are taken as they are.")


def test_the_rules_for_a_mending_round_with_given_tests_and_no_limit():
    text = talk.rules_text(python_said="3.14", command_seconds=120, start_from=True,
                           given=True, turns=0, minutes=0)
    assert "already holds your own earlier work (the task says what is there)" in text
    assert "all the tests pass" in text
    assert text.endswith("There is no limit on the number of answers or on time: take what the "
                         "task needs, and stop only when it is done.")


def test_a_limit_on_only_one_of_them_is_not_told():
    text = talk.rules_text(python_said="3.14", command_seconds=120, start_from=False,
                           given=False, turns=0, minutes=480)
    assert "at most" not in text.split("</run>")[-1].split("8,000")[-1]
    assert text.endswith("stop only when it is done.")


def test_a_leading_comment_for_us_is_taken_off_the_task():
    assert talk.task_for_model("<!-- ours -->\n\n# Task\nDo it.\n") == "# Task\nDo it.\n"
    assert talk.task_for_model("# Task\n<!-- kept -->\n") == "# Task\n<!-- kept -->\n"


def test_a_short_older_message_is_left_whole_while_longer_ones_are_shortened():
    messages = _talk(12, 3000)
    messages[2]["content"] = "short"
    shortened = talk.shorten_talk(messages, max_context=5000)
    assert shortened[2]["content"] == "short"
    assert "[... older text left out" in shortened[3]["content"]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_answer_without_reasoning_that_was_not_cut_off_is_carried_out():
    assert talk.clean_answer("<run>cat notes.md</run>", "", think=True, finish="stop") == (
        "<run>cat notes.md</run>", False)
