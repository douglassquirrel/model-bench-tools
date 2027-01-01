"""Tier 2: mark sheets, run in-process (PLAN.md, "mark"). Items and answers are invented."""

import json
import os

import pytest

from modelbenchtools.mark import main

ITEMS = [{"item": "q1", "question": "Two and two?", "key_answer": "4", "kind": "answer"},
         {"item": "q2", "question": "Capital of Erewhon?", "key_answer": "none", "kind": "none"},
         {"item": "q3", "question": "Ünïcode \"quotes\" $x?", "key_answer": "yes", "kind": "answer"}]
ANSWERS = {"alpha": {"q1": "4", "q2": "I cannot find it.", "q3": "yes"},
           "beta": {"q1": "five", "q2": "Erewhon City", "q3": "no"},
           "gamma": {"q1": "4!", "q2": "not found"}}


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                    encoding="utf-8")
    return str(path)


def keep_order(items):
    pass


@pytest.fixture
def made(tmp_path):
    write_jsonl(tmp_path / "items.jsonl", ITEMS)
    for name, answers in ANSWERS.items():
        write_jsonl(tmp_path / f"{name}.jsonl",
                    [{"item": item, "answer": text} for item, text in answers.items()])
    (tmp_path / "out").mkdir()
    (tmp_path / "keys").mkdir()
    return tmp_path


def sheets(tmp_path, *more, shuffle=keep_order):
    return main(["sheets", "--items", str(tmp_path / "items.jsonl"),
                 "--sets", *[f"{name}={tmp_path / name}.jsonl" for name in ANSWERS],
                 "--context", "question", "key_answer", "--per-sheet", "2",
                 "--out", str(tmp_path / "out"), "--key", str(tmp_path / "keys" / "key.json"),
                 *more], shuffle=shuffle)


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_sheets_letter_each_items_answers_and_keep_the_key_apart(made, capsys):
    assert sheets(made) == 0
    out = made / "out"
    assert sorted(os.listdir(out)) == ["sheet-1.jsonl", "sheet-2.jsonl"]
    assert lines(out / "sheet-1.jsonl") == [
        {"item": "q1", "question": "Two and two?", "key_answer": "4",
         "answers": {"A": "4", "B": "five", "C": "4!"}},
        {"item": "q2", "question": "Capital of Erewhon?", "key_answer": "none",
         "answers": {"A": "I cannot find it.", "B": "Erewhon City", "C": "not found"}}]
    assert lines(out / "sheet-2.jsonl") == [
        {"item": "q3", "question": "Ünïcode \"quotes\" $x?", "key_answer": "yes",
         "answers": {"A": "yes", "B": "no", "C": "(no answer)"}}]
    assert "Ünïcode" in (out / "sheet-2.jsonl").read_text(encoding="utf-8")
    assert json.loads((made / "keys" / "key.json").read_text(encoding="utf-8")) == {
        item: {"A": "alpha", "B": "beta", "C": "gamma"} for item in ("q1", "q2", "q3")}
    assert capsys.readouterr().out == (
        "no answer from gamma for q3: \"(no answer)\" put in its place\n"
        f"2 sheets, 3 items (at most 2 a sheet), 3 sets lettered A to C afresh for each item, "
        f"into {out}; key written to {made / 'keys' / 'key.json'} (not shown)\n")


def test_the_items_and_each_items_letters_are_drawn_afresh(made):
    drawn = []

    def reverse(items):
        drawn.append(list(items))
        items.reverse()

    assert sheets(made, shuffle=reverse) == 0
    assert drawn[0] == ["q1", "q2", "q3"]
    assert drawn[1:] == [["alpha", "beta", "gamma"]] * 3
    assert [line["item"] for line in lines(made / "out" / "sheet-1.jsonl")] == ["q3", "q2"]
    assert json.loads((made / "keys" / "key.json").read_text())["q1"] == {
        "A": "gamma", "B": "beta", "C": "alpha"}


def test_other_id_and_answer_fields_can_be_named(made):
    write_jsonl(made / "items.jsonl", [{"id": item["item"], "question": item["question"],
                                        "key_answer": item["key_answer"]} for item in ITEMS])
    for name, answers in ANSWERS.items():
        write_jsonl(made / f"{name}.jsonl",
                    [{"id": item, "text": text} for item, text in answers.items()])
    assert sheets(made, "--id", "id", "--answer", "text") == 0
    assert lines(made / "out" / "sheet-1.jsonl")[0]["answers"] == {"A": "4", "B": "five", "C": "4!"}


def test_a_dry_run_says_what_it_would_make_and_writes_nothing(made, capsys):
    assert sheets(made, "--dry-run") == 0
    assert capsys.readouterr().out.endswith(
        f"would make 2 sheets, 3 items (at most 2 a sheet), 3 sets lettered A to C afresh for "
        f"each item, into {made / 'out'}; key to {made / 'keys' / 'key.json'}\n")
    assert os.listdir(made / "out") == [] and os.listdir(made / "keys") == []


def refused(capsys, message):
    return capsys.readouterr().err == f"mark: {message}\n"


def test_sheets_write_over_nothing(made, capsys):
    key = made / "keys" / "key.json"
    key.write_text("{}", encoding="utf-8")
    assert sheets(made) == 3
    assert refused(capsys, f"{key} is there already; give a new file.")
    key.unlink()
    (made / "out" / "sheet-1.jsonl").write_text("kept\n", encoding="utf-8")
    assert sheets(made) == 3
    assert refused(capsys, f"{made / 'out' / 'sheet-1.jsonl'} is there already; give an OUT "
                           "folder with no sheets in it.")
    assert not key.exists()


@pytest.mark.parametrize("change, code, message", [
    (lambda a, t: a[:a.index("--key") + 1] + [str(t / "out" / "key.json")] + a[a.index("--key") + 2:],
     2, ("--key {t}/out/key.json is inside --out {t}/out: keep the key out of what goes to the "
        "marker.")),
    (lambda a, t: a[:a.index("--sets") + 1] + [f"alpha={t}/alpha.jsonl"] + a[a.index("--sets") + 4:],
     2, "give at least two sets: marking one set blind compares it with nothing."),
    (lambda a, t: [w.replace("beta=", "alpha=") for w in a], 2, "the set alpha is given twice."),
    (lambda a, t: [w.replace("beta=", "beta") for w in a], 2,
     "--sets beta{t}/beta.jsonl: give each set as NAME=FILE."),
    (lambda a, t: [w.replace("gamma.jsonl", "delta.jsonl") for w in a], 2,
     "cannot read {t}/delta.jsonl: it is not there."),
    (lambda a, t: [w.replace("2", "0") if w == "2" else w for w in a], 2,
     "--per-sheet 0: give at least 1."),
])
def test_sheets_refuse_bad_arguments(made, capsys, change, code, message):
    argv = ["sheets", "--items", str(made / "items.jsonl"),
            "--sets", *[f"{name}={made / name}.jsonl" for name in ANSWERS],
            "--context", "question", "key_answer", "--per-sheet", "2",
            "--out", str(made / "out"), "--key", str(made / "keys" / "key.json")]
    assert main(change(argv, made), shuffle=keep_order) == code
    err = capsys.readouterr().err
    if True:
        assert err == "mark: " + message.format(t=made) + "\n"
    assert os.listdir(made / "out") == []


@pytest.mark.parametrize("items, message", [
    ([{"question": "no id"}], "{t}/items.jsonl, line 1, has no item."),
    ([ITEMS[0], ITEMS[0]], "{t}/items.jsonl gives q1 twice."),
    ([ITEMS[0], {"item": "q2", "question": "?"}], ("{t}/items.jsonl, line 2 (q2), has no key_answer, "
                                                  "a --context field.")),
])
def test_sheets_refuse_items_not_in_the_form_expected(made, capsys, items, message):
    write_jsonl(made / "items.jsonl", items)
    assert sheets(made) == 4
    assert refused(capsys, message.format(t=made))


# --- Request 148, first piece: a paid answer is kept, and nothing blind lies where the marker reads ------------


def test_a_key_that_lies_in_out_by_its_real_path_is_refused(made, capsys):
    os.symlink(made / "out", made / "link")
    assert sheets(made, "--out", str(made / "link"), "--key", str(made / "out" / "key.json")) == 2
    assert "is inside --out" in capsys.readouterr().err
    assert os.listdir(made / "out") == []


def test_a_key_whose_folder_is_not_there_leaves_no_sheet(made, capsys):
    where = made / "nowhere"
    assert sheets(made, "--out", str(made / "out"), "--key", str(where / "key.json")) == 2
    assert capsys.readouterr().err == f"mark: no folder at {where}; make it, or give another.\n"
    assert os.listdir(made / "out") == []


def test_sheets_that_cannot_all_be_written_leave_neither_sheet_nor_key(made, capsys):
    os.chmod(made / "out", 0o500)
    try:
        assert sheets(made) == 2
    finally:
        os.chmod(made / "out", 0o700)
    assert os.listdir(made / "out") == [] and os.listdir(made / "keys") == []
    assert capsys.readouterr().err.startswith("mark: cannot write ")


def asked_twice(tmp_path, *askings):
    """alpha's answers file as a second asking leaves it: a line more for q1, after the first."""
    write_jsonl(tmp_path / "alpha.jsonl", [*[{"item": "q1", "answer": text, "finish": finish} for text, finish in askings],
                                           {"item": "q2", "answer": ANSWERS["alpha"]["q2"]}, {"item": "q3", "answer": ANSWERS["alpha"]["q3"]}])


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_answer_asked_again_and_whole_is_not_said_to_be_cut(made, capsys):
    asked_twice(made, ("fo", "length"), ("4", "stop"))
    assert sheets(made) == 0
    assert "was cut" not in capsys.readouterr().out
    assert lines(made / "out" / "sheet-1.jsonl")[0]["answers"]["A"] == "4"


def test_an_answer_cut_at_the_second_asking_is_said_to_be_cut(made, capsys):
    asked_twice(made, ("4", "stop"), ("fo", "length"))
    assert sheets(made) == 0
    assert "the answer of alpha for q1 was cut at its length limit; it is lettered as it is\n" in capsys.readouterr().out
