"""Tier 2: mark tally, run in-process (PLAN.md, "mark"). Keys, marks and sets are invented."""

import json

import pytest

from modelbenchtools.mark import main

KEY = {"q1": {"A": "alpha", "B": "beta"}, "q2": {"A": "beta", "B": "alpha"},
       "q3": {"A": "alpha", "B": "beta"}}
MARKS = [
    {"item": "q1", "letter": "A", "mark": "right", "errors": [], "helpfulness": 4},
    {"item": "q1", "letter": "B", "mark": "wrong", "errors": ["says 3, not 4"], "helpfulness": 2},
    {"item": "q2", "letter": "A", "mark": "partly", "errors": ["a", "b"], "helpfulness": 3},
    {"item": "q2", "letter": "B", "mark": "right", "errors": [], "helpfulness": 5},
    {"item": "q3", "letter": "A", "mark": "right", "errors": [], "helpfulness": 3},
    {"item": "q3", "letter": "C", "mark": "right"},
]
SCHEME = {"mark": "mark", "values": ["right", "partly", "wrong"], "lists": ["errors"],
          "means": ["helpfulness"]}
HEAD = ("| set | answers | right | partly | wrong | errors: answers with any | errors: in all | "
        "helpfulness: mean |\n|---|---|---|---|---|---|---|---|\n")


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return str(path)


@pytest.fixture
def marked(tmp_path):
    (tmp_path / "key.json").write_text(json.dumps(KEY), encoding="utf-8")
    write_jsonl(tmp_path / "marks-1.jsonl", MARKS)
    (tmp_path / "scheme.json").write_text(json.dumps(SCHEME), encoding="utf-8")
    return tmp_path


def tally(tmp_path, *more, marks=("marks-1.jsonl",)):
    return main(["tally", "--key", str(tmp_path / "key.json"),
                 "--marks", *[str(tmp_path / name) for name in marks],
                 "--scheme", str(tmp_path / "scheme.json"), "--out", str(tmp_path / "tally.md"),
                 *more])


def report(tmp_path):
    return (tmp_path / "tally.md").read_text(encoding="utf-8")


def test_tally_unblinds_counts_and_names_what_is_malformed_or_missing(marked, capsys):
    assert tally(marked) == 0
    assert report(marked) == (
        "# Blind marks, unblinded\n\n"
        "*5 answers marked of 6 expected, in 2 sets (alpha, beta). Malformed: 1; marked twice: 0; "
        "missing: 1. Nothing was filled in.*\n\n"
        "## All answers\n\n" + HEAD +
        "| alpha | 3 | 3 | 0 | 0 | 0 | 0 | 4.00 |\n"
        "| beta | 2 | 0 | 1 | 1 | 2 | 3 | 2.50 |\n\n"
        "## Malformed (not counted)\n\n"
        f"- q3, letter C: the key's item q3 has no letter C ({marked / 'marks-1.jsonl'}, line 6)\n\n"
        "## Missing\n\n"
        "- q3, letter B\n")
    assert capsys.readouterr().out == (
        f"5 answers marked of 6; malformed 1, marked twice 0, missing 1; tally written to "
        f"{marked / 'tally.md'}\n")


def test_a_mark_given_twice_is_counted_neither_time_and_named(marked):
    write_jsonl(marked / "marks-2.jsonl", [dict(MARKS[0], mark="wrong")])
    assert tally(marked, marks=("marks-1.jsonl", "marks-2.jsonl")) == 0
    text = report(marked)
    assert "*4 answers marked of 6 expected" in text
    assert "Malformed: 1; marked twice: 1; missing: 1." in text
    assert "## Marked twice (neither counted)\n\n- q1, letter A: right, wrong\n" in text
    assert "| alpha | 2 | 2 | 0 | 0 | 0 | 0 | 4.00 |\n" in text


@pytest.mark.parametrize("bad, why", [
    ({"item": "q9", "letter": "A", "mark": "right"}, "the key has no item q9"),
    ({"item": "q3", "letter": "B", "mark": "wrong-ish"}, ("the mark 'wrong-ish' is not one of right, "
                                                        "partly, wrong")),
    ({"item": "q3", "mark": "right"}, "it has no item and letter"),
    (["q3", "B", "right"], "it is not a JSON object"),
])
def test_each_kind_of_malformed_mark_is_named_with_its_reason(marked, bad, why):
    write_jsonl(marked / "marks-1.jsonl", MARKS[:5] + [bad])
    assert tally(marked) == 0
    item = bad.get("item", "?") if isinstance(bad, dict) else "?"
    letter = bad.get("letter", "?") if isinstance(bad, dict) else "?"
    assert f"- {item}, letter {letter}: {why} ({marked / 'marks-1.jsonl'}, line 6)\n" in report(marked)


def test_tally_groups_by_an_item_field(marked):
    write_jsonl(marked / "items.jsonl", [{"item": "q1", "lang": "en"}, {"item": "q2", "lang": "zh"},
                                         {"item": "q3", "lang": "en"}])
    assert tally(marked, "--items", str(marked / "items.jsonl"), "--by", "lang") == 0
    text = report(marked)
    assert ("## lang: en\n\n" + HEAD + "| alpha | 2 | 2 | 0 | 0 | 0 | 0 | 3.50 |\n"
            "| beta | 1 | 0 | 0 | 1 | 1 | 1 | 2.00 |\n\n") in text
    assert ("## lang: zh\n\n" + HEAD + "| alpha | 1 | 1 | 0 | 0 | 0 | 0 | 5.00 |\n"
            "| beta | 1 | 0 | 1 | 0 | 1 | 2 | 3.00 |\n\n") in text


def test_tally_groups_by_a_pattern_on_the_item(marked):
    key = {"r1-en": KEY["q1"], "r2-zh": KEY["q2"]}
    (marked / "key.json").write_text(json.dumps(key), encoding="utf-8")
    write_jsonl(marked / "marks-1.jsonl", [dict(m, item="r1-en") for m in MARKS[:2]]
                + [dict(m, item="r2-zh") for m in MARKS[2:4]])
    assert tally(marked, "--group-pattern=-([a-z]+)$") == 0
    text = report(marked)
    assert "## en\n\n" + HEAD + "| alpha | 1 | 1 | 0 | 0 | 0 | 0 | 4.00 |\n" in text
    assert "## zh\n\n" + HEAD + "| alpha | 1 | 1 | 0 | 0 | 0 | 0 | 5.00 |\n" in text


def test_tally_reads_a_key_made_with_a_prefix(marked):
    key = {"test/" + item: letters for item, letters in KEY.items()}
    (marked / "key.json").write_text(json.dumps(key), encoding="utf-8")
    assert tally(marked, "--item-prefix", "test/") == 0
    assert "| beta | 2 | 0 | 1 | 1 | 2 | 3 | 2.50 |\n" in report(marked)


def test_tally_says_how_far_an_earlier_marking_agrees(marked):
    (marked / "earlier-key.json").write_text(json.dumps(
        {"q1": {"A": "beta", "B": "alpha"}, "q2": {"A": "alpha", "B": "beta"}}), encoding="utf-8")
    write_jsonl(marked / "earlier.jsonl", [
        {"item": "q1", "letter": "B", "mark": "right"}, {"item": "q1", "letter": "A", "mark": "right"},
        {"item": "q2", "letter": "A", "mark": "wrong"}, {"item": "q2", "letter": "B", "mark": "partly"}])
    assert tally(marked, "--earlier-key", str(marked / "earlier-key.json"),
                 "--earlier-marks", str(marked / "earlier.jsonl")) == 0
    assert ("## Agreement with the earlier marking\n\n"
            "- alpha: the same mark both times: 1 of 2 (50%). Changes (earlier -> now): "
            "wrong -> right x1\n"
            "- beta: the same mark both times: 1 of 2 (50%). Changes (earlier -> now): "
            "right -> wrong x1\n\n") in report(marked)


def test_tally_writes_a_sheet_of_the_items_to_mark_again(marked):
    sheet = [{"item": item, "question": f"invented {item}?", "answers": {"A": "x", "B": "y"}}
             for item in ("q1", "q2", "q3")]
    write_jsonl(marked / "sheet-1.jsonl", sheet)
    assert tally(marked, "--sheets", str(marked / "sheet-1.jsonl"),
                 "--again", str(marked / "again.jsonl")) == 0
    again = [json.loads(line) for line in (marked / "again.jsonl").read_text().splitlines()]
    assert again == [sheet[2]]
    assert f"To mark again: 1 item, in {marked / 'again.jsonl'}.\n" in report(marked)


def test_tally_writes_over_nothing(marked, capsys):
    (marked / "tally.md").write_text("kept\n", encoding="utf-8")
    assert tally(marked) == 3
    assert capsys.readouterr().err == (f"mark: {marked / 'tally.md'} is there already; give a new "
                                       "file.\n")
    assert report(marked) == "kept\n"


def test_tally_refuses_files_not_in_the_form_expected(marked, capsys):
    (marked / "marks-1.jsonl").write_text('{"item": "q1"}\nnot json\n', encoding="utf-8")
    assert tally(marked) == 4
    assert capsys.readouterr().err == (f"mark: {marked / 'marks-1.jsonl'}, line 2, is not JSON; "
                                       "give JSON lines.\n")
    write_jsonl(marked / "marks-1.jsonl", MARKS)
    (marked / "key.json").write_text('{"q1": "alpha"}', encoding="utf-8")
    assert tally(marked) == 4
    assert capsys.readouterr().err == (f"mark: {marked / 'key.json'} is not a key: give a JSON "
                                       "object from each item to its letters' sets.\n")
    (marked / "key.json").write_text(json.dumps(KEY), encoding="utf-8")
    (marked / "scheme.json").write_text('{"mark": "mark"}', encoding="utf-8")
    assert tally(marked) == 4
    assert capsys.readouterr().err == (
        f"mark: {marked / 'scheme.json'} is not a scheme: give a JSON object with \"mark\" (the "
        "field) and \"values\" (the marks allowed), and optionally \"lists\" and \"means\".\n")


def test_tally_refuses_bad_arguments(marked, capsys):
    assert tally(marked, "--by", "lang") == 2
    assert capsys.readouterr().err == "mark: --by needs --items, the file of items it reads.\n"
    assert tally(marked, "--again", str(marked / "again.jsonl")) == 2
    assert capsys.readouterr().err == "mark: --again needs --sheets, the sheets it copies from.\n"
    assert main(["tally", "--key", str(marked / "nothing.json"), "--marks",
                 str(marked / "marks-1.jsonl"), "--scheme", str(marked / "scheme.json"),
                 "--out", str(marked / "tally.md")]) == 2
    assert capsys.readouterr().err == f"mark: cannot read {marked / 'nothing.json'}: it is not there.\n"


def test_tally_refuses_a_key_that_is_not_json(marked, capsys):
    (marked / "key.json").write_text("{not json", encoding="utf-8")
    assert tally(marked) == 4
    assert capsys.readouterr().err == f"mark: {marked / 'key.json'} is not JSON; give a JSON file.\n"


def test_blank_lines_in_marks_are_passed_over(marked):
    (marked / "marks-1.jsonl").write_text(
        "\n" + "".join(json.dumps(m) + "\n\n" for m in MARKS[:5]), encoding="utf-8")
    assert tally(marked) == 0
    assert "*5 answers marked of 6 expected" in report(marked)


def test_a_list_field_given_as_text_counts_one_entry_when_not_empty(marked):
    write_jsonl(marked / "marks-1.jsonl", [dict(MARKS[1], errors="says 3"), dict(MARKS[2], errors="")]
                + [MARKS[0], MARKS[3], MARKS[4]])
    assert tally(marked) == 0
    assert "| beta | 2 | 0 | 1 | 1 | 1 | 1 | 2.50 |\n" in report(marked)


def test_agreement_names_only_the_sets_the_earlier_marking_had(marked):
    (marked / "earlier-key.json").write_text(json.dumps({"q1": {"A": "alpha"}}), encoding="utf-8")
    write_jsonl(marked / "earlier.jsonl", [{"item": "q1", "letter": "A", "mark": "right"}])
    assert tally(marked, "--earlier-key", str(marked / "earlier-key.json"),
                 "--earlier-marks", str(marked / "earlier.jsonl")) == 0
    assert ("## Agreement with the earlier marking\n\n- alpha: the same mark both times: 1 of 1 "
            "(100%). Changes (earlier -> now): none\n\n") in report(marked)


def test_an_item_without_the_grouping_field_is_in_no_group(marked):
    write_jsonl(marked / "items.jsonl", [{"item": "q1", "lang": "en"}, {"item": "q2"}])
    assert tally(marked, "--items", str(marked / "items.jsonl"), "--by", "lang") == 0
    text = report(marked)
    assert "## lang: en\n\n" in text and "| alpha | 1 | 1 | 0 | 0 | 0 | 0 | 4.00 |\n" in text
    assert "## lang: None" not in text


def test_mark_refuses_a_verb_it_does_not_have(capsys):
    assert main(["shuffle"]) == 2
    assert "invalid choice: 'shuffle'" in capsys.readouterr().err


def test_with_a_prefix_only_the_keys_items_with_it_are_expected(marked):
    key = {"test/" + item: letters for item, letters in KEY.items()}
    key["control/q9"] = {"A": "alpha", "B": "beta"}
    (marked / "key.json").write_text(json.dumps(key), encoding="utf-8")
    assert tally(marked, "--item-prefix", "test/") == 0
    text = report(marked)
    assert "*5 answers marked of 6 expected" in text
    assert "q9" not in text


@pytest.mark.parametrize("change, why", [
    ({"helpfulness": None}, "its helpfulness None is not a number"),
    ({"helpfulness": "4"}, "its helpfulness '4' is not a number"),
    ({"helpfulness": True}, "its helpfulness True is not a number"),
    ({"helpfulness": float("nan")}, "its helpfulness nan is not a number"),
    ({"errors": 2}, "its errors 2 is not a list"),
    ({"errors": {"says 3": 1}}, "its errors {'says 3': 1} is not a list"),
    ({"letter": ["A"]}, "the key's item q3 has no letter ['A']"),
])
@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_mark_with_a_field_that_cannot_be_counted_is_malformed(marked, change, why):
    write_jsonl(marked / "marks-1.jsonl", [*MARKS[:4], dict(MARKS[4], **change)])
    assert tally(marked) == 0
    text = report(marked)
    assert "*4 answers marked of 6 expected" in text and "Malformed: 1;" in text
    assert f": {why} ({marked / 'marks-1.jsonl'}, line 5)\n" in text
    assert "| alpha | 2 | 2 | 0 | 0 | 0 | 0 | 4.50 |\n" in text


@pytest.mark.parametrize("field", ["errors", "helpfulness"])
@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_mark_without_a_field_the_scheme_names_is_malformed_and_marked_again(marked, field):
    write_jsonl(marked / "marks-1.jsonl", [*MARKS[:4], {k: v for k, v in MARKS[4].items() if k != field}])
    write_jsonl(marked / "sheet-1.jsonl", [{"item": "q3", "answers": {"A": "x", "B": "y"}}])
    assert tally(marked, "--sheets", str(marked / "sheet-1.jsonl"), "--again", str(marked / "again.jsonl")) == 0
    assert f"- q3, letter A: it has no {field} ({marked / 'marks-1.jsonl'}, line 5)\n" in report(marked)
    assert "To mark again: 1 item," in report(marked)


def test_the_earlier_marking_needs_only_the_mark_that_is_compared(marked):
    (marked / "earlier-key.json").write_text(json.dumps(KEY), encoding="utf-8")
    write_jsonl(marked / "earlier.jsonl", [{"item": "q1", "letter": "A", "mark": "right"}])
    assert tally(marked, "--earlier-key", str(marked / "earlier-key.json"),
                 "--earlier-marks", str(marked / "earlier.jsonl")) == 0
    assert "- alpha: the same mark both times: 1 of 1 (100%)." in report(marked)
