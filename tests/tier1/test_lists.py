"""Tier 1: how mark lists compares two items, and finds the list in a model's answer (PLAN.md, "mark lists")."""

import pytest


def compared(entry):
    from modelbenchtools import lists
    return lists.compared(entry)


def list_in(text):
    from modelbenchtools import lists
    return lists.list_in(text)


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("named", ["Ada Quill", "ADA QUILL", "  ada quill ", "Ada Quill.", "Ada Quill. "])
def test_capitals_blanks_at_the_ends_and_a_last_full_stop_are_put_aside(named):
    assert compared(named) == compared("Ada Quill")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("named", ["Ada Quil", "Ada  Quill", "AdaQuill", "A. Quill", "Ada Quill..", "Ada Quill,"])
def test_a_near_spelling_is_another_item(named):
    assert compared(named) != compared("Ada Quill")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_letter_with_an_accent_is_the_same_however_it_is_stored():
    assert compared("Ren\u00e9") == compared("Rene\u0301")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_number_is_compared_as_its_text():
    assert compared(11) == compared("11")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_answer_that_is_only_the_object_is_read_with_nothing_to_say():
    assert list_in(' {"answer": ["a", "b"], "complete": "yes", "records": ["r1"]}\n') == (["a", "b"], "yes", None)


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_answer_with_no_complete_is_read():
    assert list_in('{"answer": []}') == ([], None, None)


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_object_in_a_code_fence_is_read_and_said():
    assert list_in('```json\n{"answer": ["a"], "complete": "no"}\n```') == (["a"], "no", "read in a code fence")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_object_after_some_words_is_read_and_said():
    assert list_in('I found {one}: {"answer": ["a"], "complete": "no"} Done.') == (
        ["a"], "no", "read among other words")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_of_several_objects_the_last_counts_and_that_is_said():
    assert list_in('{"answer": ["a"]}\nNo, better:\n{"answer": ["b"]}') == (
        ["b"], None, "read among other words, the last of 2 lists")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("text", [
    "", "I could not find it.", '{"answer": ["a", "b"', '["a", "b"]', '{"answer": "a"}', '{"list": ["a"]}', "null",
    '{"answer": ' + "[" * 100_000,
])
def test_an_answer_with_no_whole_object_holding_a_list_cannot_be_read(text):
    assert list_in(text) is None
