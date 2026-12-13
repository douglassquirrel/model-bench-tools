"""Tier 2: mark tally --id, and no silent gaps with --by (PLAN.md, "mark tally reads the items' id by
name"; model-bench's Request 09, Settled 28). Run in-process; keys, marks and items are invented."""

import json

import pytest

from modelbenchtools.mark import main

KEY = {"q1": {"A": "alpha", "B": "beta"}, "q2": {"A": "beta", "B": "alpha"},
       "q3": {"A": "alpha", "B": "beta"}}
MARKS = [
    {"item": "q1", "letter": "A", "mark": "right"}, {"item": "q1", "letter": "B", "mark": "wrong"},
    {"item": "q2", "letter": "A", "mark": "right"}, {"item": "q2", "letter": "B", "mark": "right"},
    {"item": "q3", "letter": "A", "mark": "wrong"}, {"item": "q3", "letter": "B", "mark": "wrong"},
]
SCHEME = {"mark": "mark", "values": ["right", "wrong"]}
HEAD = "| set | answers | right | wrong |\n|---|---|---|---|\n"
PICTURE = {"q1": "picture", "q2": "text", "q3": "picture"}


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return str(path)


@pytest.fixture
def marked(tmp_path):
    (tmp_path / "key.json").write_text(json.dumps(KEY), encoding="utf-8")
    write_jsonl(tmp_path / "marks.jsonl", MARKS)
    (tmp_path / "scheme.json").write_text(json.dumps(SCHEME), encoding="utf-8")
    write_jsonl(tmp_path / "items.jsonl", [{"id": item, "kind": kind}
                                           for item, kind in PICTURE.items()])
    return tmp_path


def tally(tmp_path, *more):
    return main(["tally", "--key", str(tmp_path / "key.json"), "--marks",
                 str(tmp_path / "marks.jsonl"), "--scheme", str(tmp_path / "scheme.json"),
                 "--out", str(tmp_path / "tally.md"), "--items", str(tmp_path / "items.jsonl"),
                 "--by", "kind", *more])


def report(tmp_path):
    return (tmp_path / "tally.md").read_text(encoding="utf-8")


PICTURE_SECTION = "## kind: picture\n\n" + HEAD + "| alpha | 2 | 1 | 1 |\n| beta | 2 | 0 | 2 |\n"
TEXT_SECTION = "## kind: text\n\n" + HEAD + "| alpha | 1 | 1 | 0 |\n| beta | 1 | 1 | 0 |\n"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_tally_groups_by_a_field_of_items_whose_id_is_named_by_id(marked, capsys):
    assert tally(marked, "--id", "id") == 0
    text = report(marked)
    assert PICTURE_SECTION in text and TEXT_SECTION in text
    assert capsys.readouterr().err == ""


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_groups_are_those_a_pattern_on_the_ids_gives(marked, capsys):
    key = {f"{item}-{kind}": KEY[item] for item, kind in PICTURE.items()}
    (marked / "key.json").write_text(json.dumps(key), encoding="utf-8")
    write_jsonl(marked / "marks.jsonl",
                [dict(mark, item=f"{mark['item']}-{PICTURE[mark['item']]}") for mark in MARKS])
    write_jsonl(marked / "items.jsonl", [{"id": f"{item}-{kind}", "kind": kind}
                                         for item, kind in PICTURE.items()])
    assert tally(marked, "--id", "id") == 0
    by_field = report(marked)
    (marked / "tally.md").unlink()
    assert main(["tally", "--key", str(marked / "key.json"), "--marks",
                 str(marked / "marks.jsonl"), "--scheme", str(marked / "scheme.json"),
                 "--out", str(marked / "tally.md"), "--group-pattern=-([a-z]+)$"]) == 0
    by_pattern = report(marked)
    for kind in ("picture", "text"):
        table = by_pattern.split(f"## {kind}\n\n")[1].split("\n\n")[0]
        assert f"## kind: {kind}\n\n{table}\n" in by_field


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_without_id_the_items_give_no_group_and_it_is_refused_writing_nothing(marked, capsys):
    write_jsonl(marked / "sheet.jsonl", [{"item": "q1", "answers": {"A": "x", "B": "y"}}])
    assert tally(marked, "--sheets", str(marked / "sheet.jsonl"),
                 "--again", str(marked / "again.jsonl")) == 2
    assert capsys.readouterr().err == (
        f"mark: --by kind found no group: no line of {marked / 'items.jsonl'} has both the id "
        "field item and kind; if the items name their id otherwise, give --id FIELD.\n")
    assert not (marked / "tally.md").exists()
    assert not (marked / "again.jsonl").exists()


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_item_lacking_the_by_field_is_named_and_the_rest_still_tallied(marked, capsys):
    write_jsonl(marked / "items.jsonl", [{"id": "q1", "kind": "picture"}, {"id": "q2"},
                                         {"id": "q3", "kind": "picture"}])
    assert tally(marked, "--id", "id") == 0
    text = report(marked)
    assert PICTURE_SECTION in text and "## kind: text" not in text
    assert capsys.readouterr().err == (
        f"mark: {marked / 'items.jsonl'}: 1 item with no kind field (q2), in no group.\n"
        "mark: 1 marked item in no kind group (q2): counted under All answers only.\n")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_lines_lacking_the_id_field_are_named_by_line_number(marked, capsys):
    write_jsonl(marked / "items.jsonl", [{"id": "q1", "kind": "picture"}, {"kind": "text"},
                                         {"id": "q3", "kind": "picture"}, {"kind": "text"}])
    assert tally(marked, "--id", "id") == 0
    assert capsys.readouterr().err == (
        f"mark: {marked / 'items.jsonl'}: 2 lines with no id field (lines 2, 4), in no group.\n"
        "mark: 1 marked item in no kind group (q2): counted under All answers only.\n")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_marked_item_not_in_the_items_at_all_is_named_as_in_no_group(marked, capsys):
    write_jsonl(marked / "items.jsonl", [{"id": "q1", "kind": "picture"},
                                         {"id": "q2", "kind": "text"}])
    assert tally(marked, "--id", "id") == 0
    assert capsys.readouterr().err == (
        "mark: 1 marked item in no kind group (q3): counted under All answers only.\n")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_only_the_first_five_are_named(marked, capsys):
    key = {f"q{n}": {"A": "alpha", "B": "beta"} for n in range(1, 9)}
    (marked / "key.json").write_text(json.dumps(key), encoding="utf-8")
    write_jsonl(marked / "marks.jsonl", [{"item": f"q{n}", "letter": letter, "mark": "right"}
                                         for n in range(1, 9) for letter in "AB"])
    write_jsonl(marked / "items.jsonl", [{"id": "q1", "kind": "text"}]
                + [{"id": f"q{n}"} for n in range(2, 9)])
    assert tally(marked, "--id", "id") == 0
    assert capsys.readouterr().err == (
        f"mark: {marked / 'items.jsonl'}: 7 items with no kind field (q2, q3, q4, q5, q6, …), "
        "in no group.\n"
        "mark: 7 marked items in no kind group (q2, q3, q4, q5, q6, …): counted under All "
        "answers only.\n")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_item_prefix_is_put_before_the_id_read_from_the_field_named(marked, capsys):
    key = {"test/" + item: letters for item, letters in KEY.items()}
    (marked / "key.json").write_text(json.dumps(key), encoding="utf-8")
    assert tally(marked, "--id", "id", "--item-prefix", "test/") == 0
    text = report(marked)
    assert PICTURE_SECTION in text and TEXT_SECTION in text
    assert capsys.readouterr().err == ""
