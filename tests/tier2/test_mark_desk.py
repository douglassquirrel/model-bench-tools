"""Tier 2: mark desk and mark read, run in-process on invented sheets (PLAN.md, "mark", "Pair
agreement and a desk sheet")."""

import json

import pytest

from modelbenchtools.mark import main

SHEET = [
    {"item": "s1", "question": "What is two and two?", "answers": {"A": "Four.", "B": "five"}},
    {"item": "s2", "question": "Name a colour.", "answers": {"A": "Red.", "B": "Green."}},
]


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                    encoding="utf-8")


@pytest.fixture
def sheet(tmp_path):
    write_jsonl(tmp_path / "sheet-1.jsonl", SHEET)
    return tmp_path


def desk(tmp_path, *more):
    return main(["desk", "--sheet", str(tmp_path / "sheet-1.jsonl"), "--out",
                 str(tmp_path / "page.md"), *more])


def read(tmp_path, *more):
    return main(["read", "--page", str(tmp_path / "page.md"), "--sheet",
                 str(tmp_path / "sheet-1.jsonl"), "--out", str(tmp_path / "marks.jsonl"), *more])


def fill(tmp_path, answers):
    text = (tmp_path / "page.md").read_text(encoding="utf-8")
    for item, preferred in answers.items():
        start = text.index(f"## Item {item}\n")
        mark = text.index("Preferred: \n", start)
        text = text[:mark] + f"Preferred: {preferred}\n" + text[mark + len("Preferred: \n"):]
    (tmp_path / "page.md").write_text(text, encoding="utf-8")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_desk_writes_the_page_of_a_sheet_and_says_so(sheet, capsys):
    assert desk(sheet) == 0
    text = (sheet / "page.md").read_text(encoding="utf-8")
    assert text.startswith("# Marking page: sheet-1.jsonl\n\n")
    assert "## Item s1\n\n> **question:** What is two and two?\n\n### A\n\n> Four.\n" in text
    assert capsys.readouterr().out == f"page of 2 items written to {sheet / 'page.md'}\n"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_desk_never_writes_over_a_page(sheet, capsys):
    (sheet / "page.md").write_text("mine\n", encoding="utf-8")
    assert desk(sheet) == 3
    assert capsys.readouterr().err == f"mark: {sheet / 'page.md'} is there already; give a new file.\n"
    assert (sheet / "page.md").read_text(encoding="utf-8") == "mine\n"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("content, code, message", [
    (None, 2, "cannot read {sheet}: it is not there."),
    ('{"item": "s1"}\n', 4, ("{sheet}, line 1, is not a sheet's line: give each line an item and "
                                "its answers by letter.")),
    ("", 4, "{sheet} has no items: give a sheet that mark sheets made."),
])
def test_desk_refuses_a_sheet_that_is_missing_or_not_a_sheet(tmp_path, capsys, content, code,
                                                              message):
    path = tmp_path / "sheet-1.jsonl"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    assert desk(tmp_path) == code
    assert capsys.readouterr().err == f"mark: {message.format(sheet=path)}\n"
    assert not (tmp_path / "page.md").exists()


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_read_writes_the_marks_of_a_filled_page_and_counts_them(sheet, capsys):
    assert desk(sheet) == 0
    fill(sheet, {"s1": "b", "s2": "equal"})
    capsys.readouterr()
    assert read(sheet) == 0
    assert [json.loads(line) for line in (sheet / "marks.jsonl").read_text().splitlines()] == [
        {"item": "s1", "A": {}, "B": {}, "preferred": "B"},
        {"item": "s2", "A": {}, "B": {}, "preferred": "equal"}]
    assert capsys.readouterr().out == f"2 of 2 items marked; marks written to {sheet / 'marks.jsonl'}\n"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_read_names_the_items_not_marked_and_leaves_them_out(sheet, capsys):
    assert desk(sheet) == 0
    fill(sheet, {"s2": "A"})
    capsys.readouterr()
    assert read(sheet) == 0
    captured = capsys.readouterr()
    assert captured.err == "mark: not marked: s1\n"
    assert captured.out == f"1 of 2 items marked; marks written to {sheet / 'marks.jsonl'}\n"
    assert len((sheet / "marks.jsonl").read_text().splitlines()) == 1


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_read_refuses_a_wrong_value_and_writes_nothing(sheet, capsys):
    assert desk(sheet) == 0
    fill(sheet, {"s1": "C", "s2": "A"})
    capsys.readouterr()
    assert read(sheet) == 4
    assert capsys.readouterr().err == (
        "mark: the item s1 has 'C' after \"Preferred:\": write A or B, or equal.\n")
    assert not (sheet / "marks.jsonl").exists()


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_read_never_writes_over_marks_and_needs_the_page(sheet, capsys):
    assert desk(sheet) == 0
    (sheet / "marks.jsonl").write_text("mine\n", encoding="utf-8")
    assert read(sheet) == 3
    assert capsys.readouterr().err == f"mark: {sheet / 'marks.jsonl'} is there already; give a new file.\n"
    (sheet / "marks.jsonl").unlink()
    (sheet / "page.md").unlink()
    assert read(sheet) == 2
    assert capsys.readouterr().err == f"mark: cannot read {sheet / 'page.md'}: it is not there.\n"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_page_holds_no_key_and_no_set_name_and_the_whole_path_tallies(tmp_path, capsys):
    items, key = tmp_path / "items.jsonl", tmp_path / "key.json"
    write_jsonl(items, [{"item": "q1", "question": "Two and two?"},
                        {"item": "q2", "question": "A colour?"}])
    for name, answers in (("zebra-model", {"q1": "4", "q2": "red"}),
                          ("yak-model", {"q1": "five", "q2": "green"})):
        write_jsonl(tmp_path / f"{name}.jsonl",
                    [{"item": i, "answer": a} for i, a in answers.items()])
    (tmp_path / "out").mkdir()
    assert main(["sheets", "--items", str(items), "--sets", f"zebra-model={tmp_path / 'zebra-model.jsonl'}",
                 f"yak-model={tmp_path / 'yak-model.jsonl'}", "--context", "question", "--out",
                 str(tmp_path / "out"), "--key", str(key)], shuffle=lambda names: None) == 0
    page, marks = tmp_path / "page.md", tmp_path / "marks.jsonl"
    assert main(["desk", "--sheet", str(tmp_path / "out" / "sheet-1.jsonl"), "--out", str(page)]) == 0
    text = page.read_text(encoding="utf-8")
    assert "zebra" not in text and "yak" not in text and "key" not in text.replace("keyboard", "")
    page.write_text(text.replace("Preferred: \n", "Preferred: A\n", 1).replace(
        "Preferred: \n", "Preferred: equal\n", 1), encoding="utf-8")
    assert main(["read", "--page", str(page), "--sheet", str(tmp_path / "out" / "sheet-1.jsonl"),
                 "--out", str(marks)]) == 0
    scheme = tmp_path / "scheme.json"
    scheme.write_text(json.dumps({"pairs": True, "preferred": "preferred"}), encoding="utf-8")
    capsys.readouterr()
    assert main(["tally", "--pairs", "--key", str(key), "--marks", str(marks), "--scheme",
                 str(scheme), "--out", str(tmp_path / "tally.md")]) == 0
    assert "2 pairs marked of 2; malformed 0, marked twice 0, missing 0" in capsys.readouterr().out
    assert "Judged equal: 1 of 2 items." in (tmp_path / "tally.md").read_text(encoding="utf-8")
