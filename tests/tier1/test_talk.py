"""Tier 1: the pure parts of a turn with the model (PLAN.md, "Step 2", attempt), as
the harness attempt replaces does them."""

import pytest

from modelbenchtools import talk


def test_reasoning_in_think_tags_is_taken_out():
    assert talk.clean_answer("<think>plan</think>\n<run>ls</run>", "", think=True) == (
        "\n<run>ls</run>", False)


def test_with_separate_reasoning_the_text_is_kept():
    assert talk.clean_answer("<run>ls</run>", "a plan", think=True) == ("<run>ls</run>", False)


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


def told(text):
    output = talk.Output()
    for start in range(0, len(text), 700):
        output.take(text[start:start + 700].encode())
    return output.told()


def test_output_up_to_8000_characters_is_kept_whole():
    assert told("x" * 8000) == "x" * 8000


def test_longer_output_keeps_its_start_and_end():
    text = "a" * 3000 + "b" * 2001 + "c" * 5000
    assert told(text) == (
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


def test_an_answer_without_reasoning_that_was_not_cut_off_is_carried_out():
    assert talk.clean_answer("<run>cat notes.md</run>", "", think=True, finish="stop") == (
        "<run>cat notes.md</run>", False)


def _with_reasoning(answers, size=1000, reasoning=1000):
    messages = [{"role": "system", "content": "rules"}, {"role": "user", "content": "task"}]
    for i in range(answers):
        messages.append({"role": "assistant", "content": "a" * size, "reasoning": "r" * reasoning})
        messages.append({"role": "user", "content": "u" * size})
    return messages


class Counter:
    """Counts a prompt as its characters, content and reasoning, and keeps how often it was asked."""

    def __init__(self):
        self.asked = 0

    def __call__(self, messages):
        self.asked += 1
        return sum(len(m["content"]) + len(m.get("reasoning", "")) for m in messages)


def test_a_prompt_within_the_limit_is_left_as_it_is():
    messages, counter = _with_reasoning(3), Counter()
    assert talk.shorten_by_count(messages, 100000, counter) is None
    assert messages == _with_reasoning(3) and counter.asked == 1


def test_older_reasoning_goes_first_keeping_the_last_six_answers():
    # 9 characters of rules and task, ten answers of 1,000 with 1,000 of reasoning, ten results of
    # 1,000: 30,009. Dropping the four oldest answers' reasoning gives 26,009, within 27,000.
    messages = _with_reasoning(10)
    event = talk.shorten_by_count(messages, 27000, Counter())
    assert [i for i, m in enumerate(messages) if "reasoning" in m] == [10, 12, 14, 16, 18, 20]
    assert event == {"tokens_before": 30009, "tokens_after": 26009, "limit": 27000,
                     "reasoning_dropped": 4, "texts_shortened": 0}


def test_then_all_but_the_last_two_answers_reasoning_then_older_texts():
    # Eight answers' reasoning dropped (22,009), then messages 2 to 17 shortened to 394 characters
    # each, the last four kept whole: 9 + 16 * 394 + 6,000 = 12,313, still over, and no more to do.
    messages = _with_reasoning(10)
    event = talk.shorten_by_count(messages, 5000, Counter())
    assert [i for i, m in enumerate(messages) if "reasoning" in m] == [18, 20]
    assert messages[2]["content"] == (
        "a" * 200 + "\n[... older text left out to save room ...]\n" + "a" * 150)
    assert messages[18:] == _with_reasoning(10)[18:]
    assert event == {"tokens_before": 30009, "tokens_after": 12313, "limit": 5000,
                     "reasoning_dropped": 8, "texts_shortened": 16}


def test_counting_shortens_long_older_texts_and_leaves_short_ones():
    messages = _with_reasoning(10)
    messages[3]["content"] = "short"
    talk.shorten_by_count(messages, 5000, Counter())
    assert messages[3]["content"] == "short"
    assert "[... older text left out" in messages[4]["content"]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_output_that_comes_in_very_many_small_pieces_holds_no_empty_ones():
    output = talk.Output()
    output.take(b"x" * 3000)
    for _ in range(1000):
        output.take(b"y")
    assert len(output._first) == 1
