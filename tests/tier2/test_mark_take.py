"""Tier 2: mark take reads a local marker's answers, from lmt-batch's answers file, back as marks, run
in-process on invented sheets and an invented answers file (PLAN.md, "mark", "A local marker through
lmt-batch")."""

import json

import pytest

from modelbenchtools.mark import main

pytestmark = pytest.mark.xfail(strict=True, reason="waiting for the code")

SHEET_1 = [
    {"item": "q1", "question": "What is 2 + 2?", "answers": {"A": "Four.", "B": "Fünf."}},
    {"item": "q2", "question": "Name a colour.", "answers": {"A": "Red.", "B": "Blue."}},
]
SHEET_2 = [{"item": "q3", "question": "Name a month.", "answers": {"A": "May.", "B": "Lune."}}]
MARKS_1 = ('Here are the marks.\n{"item": "q1", "letter": "A", "mark": "right"}\n'
           '{"item": "q1", "letter": "B", "mark": "wrong", "note": "Fünf is German"}\n'
           '{"item": "q2", "letter": "A", "mark": "right"}\n{"item": "q2", "letter": "B", "mark": "right"}\n')
MARKS_2 = '{"item": "q3", "letter": "A", "mark": "right"}\n{"item": "q3", "letter": "B", "mark": "partly"}'


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def answer(name, text, finish="stop", **more):
    return {"id": name, "profile": "q27-fp8", "answer": text, "raw": "<think>marking</think>" + text,
            "finish": finish, "max_tokens": 16000, "usage": {}, "seconds": 12.5, **more}


@pytest.fixture
def marked(tmp_path):
    write_jsonl(tmp_path / "sheet-1.jsonl", SHEET_1)
    write_jsonl(tmp_path / "sheet-2.jsonl", SHEET_2)
    write_jsonl(tmp_path / "answers.jsonl", [answer("sheet-1", MARKS_1), answer("sheet-2", MARKS_2)])
    return tmp_path


def take(tmp_path, *more, sheets=("sheet-1.jsonl", "sheet-2.jsonl")):
    return main(["take", "--answers", str(tmp_path / "answers.jsonl"), "--sheet",
                 *[str(tmp_path / name) for name in sheets], "--out", str(tmp_path / "marks.jsonl"), *more])


def read_marks(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_take_reads_each_sheets_answer_as_marks_as_mark_run_reads_claudes(marked, capsys):
    assert take(marked) == 0
    assert read_marks(marked / "marks.jsonl") == [
        {"item": "q1", "letter": "A", "mark": "right"},
        {"item": "q1", "letter": "B", "mark": "wrong", "note": "Fünf is German"},
        {"item": "q2", "letter": "A", "mark": "right"}, {"item": "q2", "letter": "B", "mark": "right"},
        {"item": "q3", "letter": "A", "mark": "right"}, {"item": "q3", "letter": "B", "mark": "partly"},
    ]
    assert capsys.readouterr().out == (
        "sheet-1: 4 marks of 4 expected (2 items); missing 0; 1 other line in the answer\n"
        "sheet-2: 2 marks of 2 expected (1 item); missing 0; 0 other lines in the answer\n"
        f"6 marks from 2 sheets written to {marked / 'marks.jsonl'}\n")


def test_take_counts_the_last_answer_for_a_sheet_as_lmt_batch_does(marked):
    write_jsonl(marked / "answers.jsonl", [answer("sheet-1", "", finish="error", error="timed out"),
                                           answer("sheet-1", MARKS_1), answer("sheet-2", MARKS_2)])
    assert take(marked) == 0
    assert len(read_marks(marked / "marks.jsonl")) == 6


def test_take_names_the_marks_missing_from_an_answer(marked, capsys):
    write_jsonl(marked / "answers.jsonl", [answer("sheet-1", MARKS_1.split("\n{\"item\": \"q2\"")[0]),
                                           answer("sheet-2", MARKS_2)])
    assert take(marked) == 0
    assert "sheet-1: 2 marks of 4 expected (2 items); missing 2: q2 A, q2 B; 1 other line" in capsys.readouterr().out


def test_take_reads_only_the_answer_after_the_reasoning(marked):
    write_jsonl(marked / "answers.jsonl", [
        dict(answer("sheet-1", MARKS_1), raw='<think>{"item": "q9", "letter": "A", "mark": "right"}</think>'),
        answer("sheet-2", MARKS_2)])
    assert take(marked) == 0
    assert "q9" not in (marked / "marks.jsonl").read_text(encoding="utf-8")


def test_take_writes_the_marks_of_answered_sheets_and_names_one_with_no_answer(marked, capsys):
    write_jsonl(marked / "answers.jsonl", [answer("sheet-1", MARKS_1)])
    assert take(marked) == 6
    captured = capsys.readouterr()
    assert captured.err == f"mark: sheet-2: no answer in {marked / 'answers.jsonl'}; no marks from it.\n"
    assert f"4 marks from 1 of 2 sheets written to {marked / 'marks.jsonl'}\n" in captured.out
    assert len(read_marks(marked / "marks.jsonl")) == 4


def test_take_names_an_answer_that_failed_with_lmt_batchs_error(marked, capsys):
    write_jsonl(marked / "answers.jsonl", [answer("sheet-1", MARKS_1),
                                           answer("sheet-2", "", finish="error", error="the service did not answer")])
    assert take(marked) == 6
    assert capsys.readouterr().err == ("mark: sheet-2: the answer failed (the service did not answer); no marks "
                                       "from it.\n")
    assert len(read_marks(marked / "marks.jsonl")) == 4


def test_take_keeps_the_marks_of_an_answer_cut_short_and_says_it_was_cut(marked, capsys):
    write_jsonl(marked / "answers.jsonl", [answer("sheet-1", MARKS_1),
                                           answer("sheet-2", MARKS_2.split("\n")[0], finish="length")])
    assert take(marked) == 6
    captured = capsys.readouterr()
    assert captured.err == ("mark: sheet-2: the answer was cut at its max_tokens (16000); its marks are kept, "
                            "and tally lists the rest as missing.\n")
    assert "sheet-2: 1 marks of 2 expected (1 item); missing 1: q3 B;" in captured.out
    assert len(read_marks(marked / "marks.jsonl")) == 5


def test_take_with_pairs_keeps_each_object_holding_a_letter_of_the_sheets_items(marked, capsys):
    write_jsonl(marked / "answers.jsonl", [
        answer("sheet-1", '{"item": "q1", "A": {"accuracy": 4}, "B": {"accuracy": 1}, "preferred": "A"}\n'
                          'and {"item": "q2", "A": {"accuracy": 3}, "B": {"accuracy": 3}, "preferred": "equal"}'),
        answer("sheet-2", '{"A": {"accuracy": 2}, "B": {"accuracy": 5}, "preferred": "B"}')])
    assert take(marked, "--pairs") == 0
    assert read_marks(marked / "marks.jsonl") == [
        {"item": "q1", "A": {"accuracy": 4}, "B": {"accuracy": 1}, "preferred": "A"},
        {"item": "q2", "A": {"accuracy": 3}, "B": {"accuracy": 3}, "preferred": "equal"},
        {"A": {"accuracy": 2}, "B": {"accuracy": 5}, "preferred": "B", "item": "q3"},
    ]
    assert capsys.readouterr().out == (
        "sheet-1: 2 pair marks of 2 expected; missing 0\n"
        "sheet-2: 1 pair marks of 1 expected; missing 0\n"
        f"3 pair marks from 2 sheets written to {marked / 'marks.jsonl'}\n")


def test_take_refuses_an_answers_file_that_is_not_json_lines(marked, capsys):
    (marked / "answers.jsonl").write_text("not json\n", encoding="utf-8")
    assert take(marked) == 4
    assert capsys.readouterr().err == (f"mark: {marked / 'answers.jsonl'}, line 1, is not JSON; give JSON "
                                       "lines.\n")
    assert not (marked / "marks.jsonl").exists()


def test_take_refuses_an_answer_line_with_no_id(marked, capsys):
    write_jsonl(marked / "answers.jsonl", [answer("sheet-1", MARKS_1), {"answer": MARKS_2}])
    assert take(marked) == 4
    assert capsys.readouterr().err == (f"mark: {marked / 'answers.jsonl'}, line 2, has no id: give the answers "
                                       "file lmt-batch wrote.\n")
    assert not (marked / "marks.jsonl").exists()


def test_take_refuses_an_answer_that_is_not_text(marked, capsys):
    write_jsonl(marked / "answers.jsonl", [dict(answer("sheet-1", ""), answer=["a"]), answer("sheet-2", MARKS_2)])
    assert take(marked) == 4
    assert capsys.readouterr().err == (f"mark: {marked / 'answers.jsonl'}, line 1 (sheet-1), has an answer that "
                                       "is not text.\n")
    assert not (marked / "marks.jsonl").exists()


def test_take_refuses_a_file_that_is_not_a_sheet(marked, capsys):
    write_jsonl(marked / "sheet-2.jsonl", [{"item": "q3"}])
    assert take(marked) == 4
    assert "sheet-2.jsonl, line 1, is not a sheet's line" in capsys.readouterr().err
    assert not (marked / "marks.jsonl").exists()


def test_take_never_writes_over_a_marks_file(marked, capsys):
    (marked / "marks.jsonl").write_text("mine\n", encoding="utf-8")
    assert take(marked) == 3
    assert capsys.readouterr().err == f"mark: {marked / 'marks.jsonl'} is there already; give a new file.\n"
    assert (marked / "marks.jsonl").read_text(encoding="utf-8") == "mine\n"


def test_take_leaves_the_answers_and_sheets_as_they_were(marked):
    before = {name: (marked / name).read_bytes() for name in ("answers.jsonl", "sheet-1.jsonl", "sheet-2.jsonl")}
    assert take(marked) == 0
    assert {name: (marked / name).read_bytes() for name in before} == before


def test_jobs_then_take_then_tally_round_trip(marked, capsys):
    (marked / "brief.md").write_text("Mark each answer right, partly or wrong.\n", encoding="utf-8")
    assert main(["jobs", "--brief", str(marked / "brief.md"), "--sheet", str(marked / "sheet-1.jsonl"),
                 str(marked / "sheet-2.jsonl"), "--out", str(marked / "jobs.jsonl")]) == 0
    ids = [json.loads(line)["id"] for line in (marked / "jobs.jsonl").read_text(encoding="utf-8").splitlines()]
    write_jsonl(marked / "answers.jsonl", [answer(ids[0], MARKS_1), answer(ids[1], MARKS_2)])
    assert take(marked) == 0
    (marked / "key.json").write_text(json.dumps({"q1": {"A": "zebra", "B": "yak"}, "q2": {"A": "yak", "B": "zebra"},
                                                 "q3": {"A": "zebra", "B": "yak"}}), encoding="utf-8")
    (marked / "scheme.json").write_text(json.dumps({"mark": "mark", "values": ["right", "partly", "wrong"]}),
                                        encoding="utf-8")
    assert main(["tally", "--key", str(marked / "key.json"), "--marks", str(marked / "marks.jsonl"),
                 "--scheme", str(marked / "scheme.json"), "--out", str(marked / "tally.md")]) == 0
    text = (marked / "tally.md").read_text(encoding="utf-8")
    assert "| yak | 3 | 1 | 1 | 1 |" in text and "| zebra | 3 | 3 | 0 | 0 |" in text


@pytest.mark.parametrize("argv, shortened", [
    (["take", "--answers", "a.jsonl", "--sheet", "s.jsonl", "--ou", "m.jsonl"], "--ou"),
    (["take", "--answers", "a.jsonl", "--sheet", "s.jsonl", "--out", "m.jsonl", "--pair"], "--pair"),
])
def test_take_refuses_a_shortened_flag(argv, shortened, capsys):
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert shortened in err and "invalid choice" not in err and "Traceback" not in err
