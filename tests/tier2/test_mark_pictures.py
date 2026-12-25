"""Tier 2: pictures in mark run, against the stand-in claude (PLAN.md, "mark", "Pairs and pictures";
rule L1: the marker is sent the brief, the sheet and the named pictures, nothing else). The pictures
are invented bytes with a picture's first bytes."""

import base64
import json
import os

import pytest
from conftest import NO_TOOLS, say_where_the_claude_stand_in_keeps

from modelbenchtools.mark import main

STUBS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stubs")
PNG = b"\x89PNG\r\n\x1a\n" + b"invented strip A"
JPEG = b"\xff\xd8\xff\xe0" + b"invented strip B"
BRIEF = "Which mouth follows the spoken line, A or B? One JSON object a line.\n"
SHEET = {"item": "clip-1", "line": "Good morning", "answers": {"A": "strip A", "B": "strip B"}}
RESULT = '{"item": "clip-1", "letter": "A", "mark": "follows"}\n' \
         '{"item": "clip-1", "letter": "B", "mark": "does not"}\n'
STREAM = [{"type": "system", "subtype": "init", "tools": [], "mcp_servers": []},
          {"type": "assistant", "message": {"content": [{"type": "text", "text": RESULT}]}},
          {"type": "result", "result": RESULT, "total_cost_usd": 0.05, "duration_ms": 4000}]


@pytest.fixture
def pictures(tmp_path, monkeypatch):
    stub = tmp_path / "stub"
    stub.mkdir()
    say_where_the_claude_stand_in_keeps(stub, monkeypatch)
    (stub / "reply.json").write_text("".join(json.dumps(line) + "\n" for line in STREAM),
                                     encoding="utf-8")
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir()
    os.symlink(os.path.join(STUBS, "claude"), bin_folder / "claude")
    monkeypatch.setenv("PATH", f"{bin_folder}:/usr/bin:/bin")
    (tmp_path / "brief.md").write_text(BRIEF, encoding="utf-8")
    (tmp_path / "sheet.jsonl").write_text(json.dumps(SHEET) + "\n", encoding="utf-8")
    (tmp_path / "A.png").write_bytes(PNG)
    (tmp_path / "B.jpg").write_bytes(JPEG)
    return tmp_path


def run(tmp_path, *images):
    return main(["run", "--brief", str(tmp_path / "brief.md"), "--sheet", str(tmp_path / "sheet.jsonl"),
                 "--out", str(tmp_path / "marks.jsonl"), "--images",
                 *[str(tmp_path / name) for name in images or ("A.png", "B.jpg")]])


def image(data, media):
    return {"type": "image", "source": {"type": "base64", "media_type": media,
                                        "data": base64.b64encode(data).decode("ascii")}}


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_pictures_go_to_the_marker_each_after_its_name_and_nothing_else_does(pictures, capsys):
    assert run(pictures) == 0
    stub = pictures / "stub"
    assert (stub / "args.log").read_text(encoding="utf-8").splitlines() == [
        "-p", "--model", "claude-opus-5-5", *NO_TOOLS, "--output-format", "stream-json", "--verbose",
        "--no-session-persistence", "--max-budget-usd", "2", "--input-format", "stream-json"]
    sent = (stub / "stdin.txt").read_text(encoding="utf-8")
    assert sent.endswith("\n") and sent.count("\n") == 1
    sheet = (pictures / "sheet.jsonl").read_text(encoding="utf-8")
    assert json.loads(sent) == {"type": "user", "message": {"role": "user", "content": [
        {"type": "text", "text": BRIEF + "\n" + sheet},
        {"type": "text", "text": "Picture A.png:"}, image(PNG, "image/png"),
        {"type": "text", "text": "Picture B.jpg:"}, image(JPEG, "image/jpeg")]}}
    assert (stub / "listing.log").read_text(encoding="utf-8") == ""
    kept = [json.loads(line) for line in (pictures / "marks.jsonl").read_text().splitlines()]
    assert [mark["mark"] for mark in kept] == ["follows", "does not"]
    assert (pictures / "marks.jsonl.raw.json").read_text(encoding="utf-8") == \
        (stub / "reply.json").read_text(encoding="utf-8")
    assert capsys.readouterr().out == (
        f"{pictures / 'marks.jsonl'}: 2 marks of 2 expected (1 items); missing 0; 0 other lines in "
        "the reply (kept in the raw reply); cost USD 0.05, 4 s\n")


@pytest.mark.parametrize("name, data, media", [
    ("C.gif", b"GIF89a" + b"invented", "image/gif"),
    ("D.webp", b"RIFF\x10\x00\x00\x00WEBP" + b"invented", "image/webp"),
])
def test_gif_and_webp_pictures_are_known_by_their_first_bytes(pictures, name, data, media):
    (pictures / name).write_bytes(data)
    assert run(pictures, name) == 0
    sent = json.loads((pictures / "stub" / "stdin.txt").read_text(encoding="utf-8"))
    assert sent["message"]["content"][2] == image(data, media)


def test_run_refuses_what_is_not_a_picture_and_a_picture_too_big(pictures, capsys):
    (pictures / "notes.png").write_text("not a picture", encoding="utf-8")
    assert run(pictures, "A.png", "notes.png") == 2
    assert capsys.readouterr().err == (f"mark: {pictures / 'notes.png'} is not a PNG, JPEG, GIF or "
                                       "WebP picture; give pictures only.\n")
    (pictures / "big.png").write_bytes(PNG + b"\x00" * (5 * 1024 * 1024))
    assert run(pictures, "big.png") == 2
    size = len(PNG) + 5 * 1024 * 1024
    assert capsys.readouterr().err == (f"mark: {pictures / 'big.png'} is {size} bytes, over the 5 MB "
                                       "a picture may be; make it smaller.\n")
    assert run(pictures, "none.png") == 2
    assert capsys.readouterr().err == f"mark: cannot read {pictures / 'none.png'}: it is not there.\n"
    assert not (pictures / "stub" / "args.log").exists()


def test_run_says_plainly_when_the_stream_has_no_result(pictures, capsys):
    (pictures / "stub" / "reply.json").write_text(json.dumps(STREAM[0]) + "\n", encoding="utf-8")
    assert run(pictures) == 6
    assert capsys.readouterr().err == (
        "mark: claude's reply has no result line; it is kept in "
        f"{pictures / 'marks.jsonl.raw.json'}; no marks written.\n")


def test_lines_of_the_stream_that_are_not_json_are_passed_over(pictures):
    stream = "".join(json.dumps(line) + "\n" for line in STREAM) + "a stray line\n"
    (pictures / "stub" / "reply.json").write_text(stream, encoding="utf-8")
    assert run(pictures) == 0
    assert len((pictures / "marks.jsonl").read_text().splitlines()) == 2
