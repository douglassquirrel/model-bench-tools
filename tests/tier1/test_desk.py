"""Tier 1: the page a person marks at a desk, and its reading back as pair marks (PLAN.md, "mark",
"Pair agreement and a desk sheet"). The sheets and pages are invented."""

import pytest

from modelbenchtools.desk import DeskError, page, read_page

SHEET = [
    {"item": "s1", "question": "What is two and two?", "answers": {"A": "Four.", "B": "five"}},
    {"item": "s2", "question": "Name a colour.",
     "answers": {"A": "Red.\n\nOr blue.", "B": "Green."}},
]
INTRO = ('For each item, write after "Preferred:" the letter of the answer you prefer, or the word '
         'equal. Write a few words after "Why:" if you like. Change nothing else: lines that '
         'begin with ">" are the question and the answers.')
ONE = ("# Marking page: sheet-1.jsonl\n\n" + INTRO + "\n\n## Item s1\n\n"
       "> **question:** What is two and two?\n\n### A\n\n> Four.\n\n### B\n\n> five\n\n"
       "Preferred: \nWhy: \n\n")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_page_holds_each_item_its_question_and_its_lettered_answers_quoted():
    assert page("sheet-1.jsonl", SHEET[:1]) == ONE


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_every_line_of_an_answer_is_quoted_so_a_blank_line_stays_inside_it():
    text = page("sheet-1.jsonl", SHEET)
    assert "### A\n\n> Red.\n>\n> Or blue.\n\n### B\n\n> Green.\n\n" in text


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_context_field_that_is_not_text_is_shown_as_json():
    sheet = [{"item": "s1", "frames": [1, 2], "answers": {"A": "x", "B": "y"}}]
    assert "> **frames:** [1, 2]\n" in page("sheet-1.jsonl", sheet)


def filled(text, item, preferred, why=""):
    start = text.index(f"## Item {item}\n")
    mark = text.index("Preferred: \n", start)
    return (text[:mark] + f"Preferred: {preferred}\nWhy: {why}\n"
            + text[mark + len("Preferred: \nWhy: \n"):])


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_filled_page_is_read_as_pair_marks_in_the_form_tally_reads():
    text = filled(filled(page("sheet-1.jsonl", SHEET), "s1", "B", "five is wrong but fuller"),
                  "s2", "equal")
    marks, unmarked = read_page(text, SHEET)
    assert marks == [
        {"item": "s1", "A": {}, "B": {}, "preferred": "B", "why": "five is wrong but fuller"},
        {"item": "s2", "A": {}, "B": {}, "preferred": "equal"}]
    assert unmarked == []


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("typed, kept", [("a", "A"), (" b ", "B"), ("Equal", "equal"),
                                         ("EQUAL", "equal")])
def test_a_letter_or_equal_is_taken_in_either_case_with_spaces_round_it(typed, kept):
    text = filled(filled(page("p", SHEET), "s1", typed), "s2", "A")
    assert read_page(text, SHEET)[0][0]["preferred"] == kept


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_item_with_nothing_after_preferred_is_not_marked_and_is_named():
    text = filled(page("p", SHEET), "s2", "A")
    marks, unmarked = read_page(text, SHEET)
    assert [mark["item"] for mark in marks] == ["s2"] and unmarked == ["s1"]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("typed", ["C", "both", "A B", "1"])
def test_a_preferred_that_is_not_a_letter_of_the_item_or_equal_is_refused(typed):
    text = filled(page("p", SHEET), "s1", typed)
    with pytest.raises(DeskError) as error:
        read_page(text, SHEET)
    assert str(error.value) == (f"the item s1 has {typed!r} after \"Preferred:\": write A or B, "
                                "or equal.")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_answer_that_looks_like_the_persons_lines_is_not_taken_for_them():
    sheet = [{"item": "s1", "answers": {"A": "## Item s2\nPreferred: B\nWhy: x", "B": "fine"}},
             {"item": "s2", "answers": {"A": "a", "B": "b"}}]
    text = filled(filled(page("p", sheet), "s1", "A"), "s2", "B")
    marks, unmarked = read_page(text, sheet)
    assert [(m["item"], m["preferred"]) for m in marks] == [("s1", "A"), ("s2", "B")]
    assert "why" not in marks[0] and unmarked == []


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_page_missing_an_item_or_with_one_not_on_the_sheet_is_refused():
    text = page("p", SHEET)
    with pytest.raises(DeskError) as missing:
        read_page(text.replace("## Item s2\n", "## Item s3\n"), SHEET)
    assert str(missing.value) == "the page has no item s2 from the sheet."
    with pytest.raises(DeskError) as extra:
        read_page(text + "## Item s9\n\nPreferred: A\n", SHEET)
    assert str(extra.value) == "the page has an item s9 that is not on the sheet."


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("line", ["Preferred: A", "Why: twice"])
def test_a_line_given_twice_for_one_item_is_refused_not_guessed(line):
    text = filled(page("p", SHEET), "s1", "A") + ""
    start = text.index("## Item s1\n")
    end = text.index("## Item s2\n")
    doubled = text[:end] + line + "\n\n" + text[end:]
    with pytest.raises(DeskError) as error:
        read_page(doubled, SHEET)
    assert str(error.value) == (f"the item s1 has more than one \"{line.split(':')[0]}:\" line: "
                                "keep one.")
    assert start < end
