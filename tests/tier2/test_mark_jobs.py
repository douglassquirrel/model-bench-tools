"""Tier 2: mark jobs writes a sheet's marking as questions in lmt-batch's jobs form, run in-process on
invented sheets (PLAN.md, "mark", "A local marker through lmt-batch")."""

import json
import os

import pytest

from modelbenchtools.mark import main

pytestmark = pytest.mark.xfail(strict=True, reason="waiting for the code")

BRIEF = "Mark each lettered answer right, partly or wrong.\nOne JSON line each: item, letter, mark.\n"
SHEET_1 = [
    {"item": "q1", "question": "What is 2 + 2? \"Say\" it, $HOME.", "answers": {"A": "Four.", "B": "Fünf."}},
    {"item": "q2", "question": "Name a colour.", "answers": {"A": "Red.", "B": "Blue."}},
]
SHEET_2 = [{"item": "q3", "question": "Name a month.", "answers": {"A": "May.", "B": "Lune."}}]
PNG = b"\x89PNG\r\n\x1a\n" + b"invented strip A"
JPEG = b"\xff\xd8\xff" + b"invented strip B"


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


@pytest.fixture
def sheets(tmp_path):
    (tmp_path / "brief.md").write_text(BRIEF, encoding="utf-8")
    (tmp_path / "sheets").mkdir()
    write_jsonl(tmp_path / "sheets" / "sheet-1.jsonl", SHEET_1)
    write_jsonl(tmp_path / "sheets" / "sheet-2.jsonl", SHEET_2)
    return tmp_path


def jobs(tmp_path, *more, sheets=("sheet-1.jsonl", "sheet-2.jsonl"), out="jobs.jsonl"):
    return main(["jobs", "--brief", str(tmp_path / "brief.md"), "--sheet",
                 *[str(tmp_path / "sheets" / name) for name in sheets], "--out", str(tmp_path / out), *more])


def read_jobs(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_jobs_writes_one_question_a_sheet_holding_the_brief_and_the_sheet_and_nothing_else(sheets, capsys):
    # Rule L1: the local marker is told exactly what mark run tells Claude, and nothing else.
    assert jobs(sheets) == 0
    text_1 = (sheets / "sheets" / "sheet-1.jsonl").read_text(encoding="utf-8")
    text_2 = (sheets / "sheets" / "sheet-2.jsonl").read_text(encoding="utf-8")
    assert read_jobs(sheets / "jobs.jsonl") == [
        {"id": "sheet-1", "messages": [{"role": "user", "content": BRIEF + "\n" + text_1}]},
        {"id": "sheet-2", "messages": [{"role": "user", "content": BRIEF + "\n" + text_2}]},
    ]
    assert capsys.readouterr().out == f"2 questions (2 sheets, 3 items) written to {sheets / 'jobs.jsonl'}\n"


def test_jobs_keeps_quotes_dollars_newlines_and_non_ascii_as_data(sheets):
    assert jobs(sheets, sheets=("sheet-1.jsonl",)) == 0
    content = read_jobs(sheets / "jobs.jsonl")[0]["messages"][0]["content"]
    assert '\\"Say\\" it, $HOME.' in content and "Fünf." in content and content.startswith(BRIEF + "\n")


def test_jobs_writes_max_tokens_on_each_question_when_given(sheets):
    assert jobs(sheets, "--max-tokens", "32000") == 0
    assert [job["max_tokens"] for job in read_jobs(sheets / "jobs.jsonl")] == [32000, 32000]


@pytest.mark.parametrize("value", ["0", "-3"])
def test_jobs_refuses_max_tokens_under_one(sheets, value, capsys):
    assert jobs(sheets, "--max-tokens", value) == 2
    assert capsys.readouterr().err == f"mark: --max-tokens {value}: give at least 1.\n"
    assert not (sheets / "jobs.jsonl").exists()


def test_jobs_puts_each_picture_after_a_line_naming_it_with_its_path_from_the_jobs_folder(sheets):
    (sheets / "pictures").mkdir()
    (sheets / "pictures" / "A.png").write_bytes(PNG)
    (sheets / "pictures" / "B.jpg").write_bytes(JPEG)
    (sheets / "out").mkdir()
    assert jobs(sheets, "--images", str(sheets / "pictures" / "A.png"), str(sheets / "pictures" / "B.jpg"),
                sheets=("sheet-1.jsonl",), out=os.path.join("out", "jobs.jsonl")) == 0
    text_1 = (sheets / "sheets" / "sheet-1.jsonl").read_text(encoding="utf-8")
    assert read_jobs(sheets / "out" / "jobs.jsonl") == [{"id": "sheet-1", "messages": [{"role": "user", "content": [
        {"type": "text", "text": BRIEF + "\n" + text_1},
        {"type": "text", "text": "Picture A.png:"}, {"type": "image", "path": "../pictures/A.png"},
        {"type": "text", "text": "Picture B.jpg:"}, {"type": "image", "path": "../pictures/B.jpg"},
    ]}]}]


def test_jobs_refuses_pictures_with_more_than_one_sheet(sheets, capsys):
    (sheets / "A.png").write_bytes(PNG)
    assert jobs(sheets, "--images", str(sheets / "A.png")) == 2
    assert capsys.readouterr().err == ("mark: --images goes with one sheet only: the pictures belong to "
                                       "one sheet's answers.\n")
    assert not (sheets / "jobs.jsonl").exists()


def test_jobs_refuses_a_file_that_is_not_a_picture(sheets, capsys):
    (sheets / "notes.png").write_text("not a picture", encoding="utf-8")
    assert jobs(sheets, "--images", str(sheets / "notes.png"), sheets=("sheet-1.jsonl",)) == 2
    assert capsys.readouterr().err == (f"mark: {sheets / 'notes.png'} is not a PNG, JPEG, GIF or WebP picture; "
                                       "give pictures only.\n")


def test_jobs_refuses_a_picture_that_is_not_there(sheets, capsys):
    assert jobs(sheets, "--images", str(sheets / "gone.png"), sheets=("sheet-1.jsonl",)) == 2
    assert capsys.readouterr().err == f"mark: cannot read {sheets / 'gone.png'}: it is not there.\n"


def test_jobs_refuses_a_picture_over_five_megabytes(sheets, capsys):
    (sheets / "big.png").write_bytes(PNG + b"x" * (5 * 1024 * 1024))
    assert jobs(sheets, "--images", str(sheets / "big.png"), sheets=("sheet-1.jsonl",)) == 2
    assert "over the 5 MB a picture may be; make it smaller." in capsys.readouterr().err


def test_jobs_refuses_two_sheets_with_the_same_name(sheets, capsys):
    (sheets / "other").mkdir()
    write_jsonl(sheets / "other" / "sheet-1.jsonl", SHEET_2)
    assert main(["jobs", "--brief", str(sheets / "brief.md"), "--sheet", str(sheets / "sheets" / "sheet-1.jsonl"),
                 str(sheets / "other" / "sheet-1.jsonl"), "--out", str(sheets / "jobs.jsonl")]) == 2
    assert capsys.readouterr().err == ("mark: two sheets are named sheet-1: each question's id is its sheet's "
                                       "name, so give sheets with different names.\n")
    assert not (sheets / "jobs.jsonl").exists()


def test_jobs_refuses_a_file_that_is_not_a_sheet(sheets, capsys):
    write_jsonl(sheets / "sheets" / "sheet-2.jsonl", [{"item": "q3"}])
    assert jobs(sheets) == 4
    assert "sheet-2.jsonl, line 1, is not a sheet's line" in capsys.readouterr().err
    assert not (sheets / "jobs.jsonl").exists()


def test_jobs_never_writes_over_a_jobs_file(sheets, capsys):
    (sheets / "jobs.jsonl").write_text("mine\n", encoding="utf-8")
    assert jobs(sheets) == 3
    assert capsys.readouterr().err == f"mark: {sheets / 'jobs.jsonl'} is there already; give a new file.\n"
    assert (sheets / "jobs.jsonl").read_text(encoding="utf-8") == "mine\n"


def test_jobs_refuses_a_brief_that_is_not_there(sheets, capsys):
    (sheets / "brief.md").unlink()
    assert jobs(sheets) == 2
    assert capsys.readouterr().err == f"mark: cannot read {sheets / 'brief.md'}: it is not there.\n"


def test_jobs_leaves_the_brief_and_sheets_as_they_were(sheets):
    before = {name: (sheets / "sheets" / name).read_bytes() for name in ("sheet-1.jsonl", "sheet-2.jsonl")}
    assert jobs(sheets) == 0
    assert {name: (sheets / "sheets" / name).read_bytes() for name in before} == before
    assert (sheets / "brief.md").read_text(encoding="utf-8") == BRIEF


@pytest.mark.parametrize("argv, shortened", [
    (["jobs", "--brief", "b.md", "--sheet", "s.jsonl", "--ou", "j.jsonl"], "--ou"),
    (["jobs", "--brief", "b.md", "--sheet", "s.jsonl", "--out", "j.jsonl", "--max-tok", "9"], "--max-tok"),
])
def test_jobs_refuses_a_shortened_flag(argv, shortened, capsys):
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert shortened in err and "invalid choice" not in err and "Traceback" not in err
