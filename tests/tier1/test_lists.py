"""Tier 1: how mark lists compares two items, and finds the list in a model's answer (PLAN.md, "mark lists")."""

import pytest


def compared(entry):
    from modelbenchtools import lists
    return lists.compared(entry)


def list_in(text):
    from modelbenchtools import lists
    return lists.list_in(text)


@pytest.mark.parametrize("named", ["Ada Quill", "ADA QUILL", "  ada quill ", "Ada Quill.", "Ada Quill. "])
def test_capitals_blanks_at_the_ends_and_a_last_full_stop_are_put_aside(named):
    assert compared(named) == compared("Ada Quill")


@pytest.mark.parametrize("named", ["Ada Quil", "Ada  Quill", "AdaQuill", "A. Quill", "Ada Quill..", "Ada Quill,"])
def test_a_near_spelling_is_another_item(named):
    assert compared(named) != compared("Ada Quill")


def test_a_letter_with_an_accent_is_the_same_however_it_is_stored():
    assert compared("Ren\u00e9") == compared("Rene\u0301")


def test_a_number_is_compared_as_its_text():
    assert compared(11) == compared("11")


def test_an_answer_that_is_only_the_object_is_read_with_nothing_to_say():
    assert list_in(' {"answer": ["a", "b"], "complete": "yes", "records": ["r1"]}\n') == (["a", "b"], "yes", None)


def test_an_answer_with_no_complete_is_read():
    assert list_in('{"answer": []}') == ([], None, None)


def test_an_object_in_a_code_fence_is_read_and_said():
    assert list_in('```json\n{"answer": ["a"], "complete": "no"}\n```') == (["a"], "no", "read in a code fence")


def test_an_object_after_some_words_is_read_and_said():
    assert list_in('I found {one}: {"answer": ["a"], "complete": "no"} Done.') == (
        ["a"], "no", "read among other words")


def test_of_several_objects_the_last_counts_and_that_is_said():
    assert list_in('{"answer": ["a"]}\nNo, better:\n{"answer": ["b"]}') == (
        ["b"], None, "read among other words, the last of 2 lists")


@pytest.mark.parametrize("text", [
    "", "I could not find it.", '{"answer": ["a", "b"', '["a", "b"]', '{"answer": "a"}', '{"list": ["a"]}', "null",
    '{"answer": ' + "[" * 100_000,
])
def test_an_answer_with_no_whole_object_holding_a_list_cannot_be_read(text):
    assert list_in(text) is None


DRAFT = 'First: {"answer": ["a"], "complete": "no"} Better: '


def later_list_unread(text, cut=False):
    from modelbenchtools import lists
    return lists.later_list_unread(text, cut)


@pytest.mark.parametrize("later", ['{"answer": ["a", "b", "c', '{"answer": ["a", "b",]}', "{'answer': ['a', 'b']}",
                                   '{"complete": "no", "answer": ["b"}', '{"answer": "a and b"}'])
def test_a_later_list_that_cannot_be_read_is_seen(later):
    assert later_list_unread(DRAFT + later) is True


def test_an_object_begun_after_the_list_is_a_later_list_only_where_the_answer_was_cut():
    assert later_list_unread(DRAFT + '{"ans', cut=True) is True
    assert later_list_unread(DRAFT + "{one} is left out.", cut=False) is False


@pytest.mark.parametrize("text", [
    '{"answer": ["a"]}', '```json\n{"answer": ["a"]}\n```', 'Not {"answer": ["a",]} but {"answer": ["b"]}. Done.',
    "I found nothing."])
def test_with_no_list_begun_after_the_last_whole_one_there_is_no_later_list(text):
    assert later_list_unread(text, cut=True) is False


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_word_answer_in_the_closing_words_is_no_later_list():
    assert later_list_unread(DRAFT + 'I put under "answer" only what the text says.') is False


def test_a_later_list_is_seen_with_blanks_before_its_colon():
    assert later_list_unread(DRAFT + '{"answer" : ["a", "b"') is True
