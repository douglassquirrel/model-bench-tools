"""Tier 2: mark lists compares models' lists with a key, run in-process on an invented key and invented answers
files in the form lmt-ask and lmt-batch write (PLAN.md, "mark lists")."""

import json
import socket

import pytest

from modelbenchtools.mark import main

DATES = ["2031-04-02", "2031-05-09", "2031-06-11", "2031-07-01"]
KEY = {
    "q1": {"kind": "dates", "answer": DATES, "may": [], "also": {}, "why": "invented"},
    "q2": {"answer": ["Ada Quill", "Ben Thorne"], "may": ["Cy Marsh"], "also": {"Ada Quill": ["A. Quill"]}},
}


def said(items, complete=None):
    return json.dumps({"answer": items, **({"complete": complete} if complete else {}), "records": ["r1"]})


def line(name, text, model="old", finish="stop", **more):
    return {"id": name, "profile": model, "answer": text, "finish": finish, "max_tokens": 24000, **more}


def write_run(name, *lines):
    with open(name, "w", encoding="utf-8") as handle:
        handle.writelines(json.dumps(each, ensure_ascii=False) + "\n" for each in lines)


def write_key(key):
    with open("key.json", "w", encoding="utf-8") as handle:
        json.dump(key, handle, ensure_ascii=False)


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_key(KEY)
    return tmp_path


@pytest.fixture
def six_runs():
    """Two models, three runs each. Of 6 true items: old 3, 2, 2; new 6, 5, 4."""
    write_run("o1", line("q1", said(DATES[:2], "yes")), line("q2", said(["A. Quill"], "no")))
    write_run("o2", line("q1", said([], "no")), line("q2", said(["ben thorne.", "Ada Quill"], "Yes")))
    write_run("o3", line("q1", said(DATES[3:], "no")), line("q2", said(["Ada Quill", "Dee Vane"])))
    write_run("n1", line("q1", said(DATES, "yes"), "new"), line("q2", said(KEY["q2"]["answer"], "yes"), "new"))
    write_run("n2", line("q1", said(DATES[1:], "yes"), "new"),
              line("q2", said(["Ada Quill", "Ben Thorne", "Cy Marsh"], "no"), "new"))
    write_run("n3", line("q1", said(DATES, "no"), "new"),
              line("q2", '{"answer": ["Ada Quill", "Ben', "new", finish="length"))
    return ["o1", "o2", "o3", "n1", "n2", "n3"]


def lists(*answers, more=()):
    return main(["lists", "--key", "key.json", "--answers", *answers, *more])


def one_run(capsys, *lines, code=0):
    """The one run's part of --json."""
    write_run("a1", *lines)
    assert lists("a1", more=["--json"]) == code
    return json.loads(capsys.readouterr().out)["runs"][0]


def test_six_runs_of_two_models_with_the_figures_worked_out_by_hand(six_runs, capsys):
    assert lists(*six_runs) == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert out == """\
2 questions, 6 true items; 6 runs of 2 models

| run | model | true items found | share  | mean of the questions' shares | named falsely | "yes", one missing | "no", none missing | not said | names nothing |
|-----|-------|------------------|--------|-------------------------------|---------------|--------------------|--------------------|----------|---------------|
| o1  | old   | 3 of 6           | 50.0%  | 50.0%                         | 0             | 1                  | 0                  | 0        | 0             |
| o2  | old   | 2 of 6           | 33.3%  | 50.0%                         | 0             | 0                  | 0                  | 0        | 0             |
| o3  | old   | 2 of 6           | 33.3%  | 37.5%                         | 1             | 0                  | 0                  | 1        | 0             |
| n1  | new   | 6 of 6           | 100.0% | 100.0%                        | 0             | 0                  | 0                  | 0        | 0             |
| n2  | new   | 5 of 6           | 83.3%  | 87.5%                         | 0             | 1                  | 1                  | 0        | 0             |
| n3  | new   | 4 of 6           | 66.7%  | 50.0%                         | 0             | 0                  | 1                  | 0        | 1             |

Each model's share of the true items, over its runs:

| model | runs | lowest | middle | highest |
|-------|------|--------|--------|---------|
| old   | 3    | 33.3%  | 33.3%  | 50.0%   |
| new   | 3    | 66.7%  | 83.3%  | 100.0%  |

Each question's share, over all of a model's runs:

| question | true items | old   | new   |
|----------|------------|-------|-------|
| q1       | 4          | 25.0% | 91.7% |
| q2       | 2          | 66.7% | 66.7% |

Named falsely (another spelling of a true item belongs under "also" in the key):
- o3, q2: "Dee Vane"

To look at:
- n3, q2: cannot be read (cut at its max_tokens, 24000); names nothing
"""


def test_json_says_the_same_by_run_model_and_question(six_runs, capsys):
    assert lists(*six_runs, more=["--json"]) == 0
    told = json.loads(capsys.readouterr().out)
    assert told["questions"] == {"q1": {"true_items": 4}, "q2": {"true_items": 2}}
    assert [(run["run"], run["model"], run["found"], run["true_items"]) for run in told["runs"]] == [
        ("o1", "old", 3, 6), ("o2", "old", 2, 6), ("o3", "old", 2, 6),
        ("n1", "new", 6, 6), ("n2", "new", 5, 6), ("n3", "new", 4, 6)]
    assert told["runs"][4]["share"] == pytest.approx(5 / 6)
    assert told["runs"][4]["mean_of_questions"] == 0.875
    assert told["runs"][4]["complete"] == {"yes_with_one_missing": 1, "no_with_none_missing": 1, "not_said": 0}
    assert told["runs"][2]["questions"]["q2"] == {
        "found": 1, "true_items": 2, "share": 0.5, "false": ["Dee Vane"], "complete": None, "read": True,
        "notes": []}
    assert told["runs"][5]["names_nothing"] == ["q2"]
    assert told["models"]["new"] == {
        "runs": 3, "lowest": pytest.approx(4 / 6), "middle": pytest.approx(5 / 6), "highest": 1.0,
        "questions": {"q1": pytest.approx(11 / 12), "q2": pytest.approx(4 / 6)}}


def test_the_middle_of_two_runs_is_the_mean_of_both(six_runs, capsys):
    assert lists("n1", "n3", more=["--json"]) == 0
    assert json.loads(capsys.readouterr().out)["models"]["new"]["middle"] == pytest.approx(5 / 6)


def test_an_item_named_twice_or_under_two_spellings_counts_once(capsys):
    run = one_run(capsys, line("q1", said([])),
                  line("q2", said(["Ada Quill", "A. Quill", "ada quill", "Dee", "DEE."])))
    assert run["found"] == 1
    assert run["questions"]["q2"]["false"] == ["Dee"]


def test_an_item_under_may_counts_neither_way_in_any_of_its_spellings(capsys):
    write_key({"q2": {**KEY["q2"], "also": {"cy marsh": ["C. Marsh"]}}})
    run = one_run(capsys, line("q2", said(["Cy Marsh", "C. Marsh"], "no")))
    assert (run["found"], run["false_items"]) == (0, 0)


def test_a_thing_in_a_list_that_is_no_text_is_a_false_item_and_a_blank_one_is_none(capsys):
    run = one_run(capsys, line("q1", said([])), line("q2", said([None, {"name": "Ada Quill"}, " ", 7])))
    assert run["questions"]["q2"]["false"] == ["null", '{"name": "Ada Quill"}', "7"]


def test_a_complete_that_is_neither_yes_nor_no_is_not_said_and_is_shown(capsys):
    run = one_run(capsys, line("q1", said([], "perhaps")), line("q2", said(["Ada Quill", "Ben Thorne"], " YES. ")))
    assert run["complete"] == {"yes_with_one_missing": 0, "no_with_none_missing": 0, "not_said": 1}
    assert run["questions"]["q1"]["notes"] == ['"complete" is "perhaps"']
    assert run["questions"]["q2"]["complete"] == "yes"


def test_an_answer_in_a_code_fence_counts_and_is_listed(capsys):
    write_run("a1", line("q1", "```json\n" + said(DATES, "yes") + "\n```"), line("q2", said([], "no")))
    assert lists("a1") == 0
    out = capsys.readouterr().out
    assert "| a1  | old   | 4 of 6 " in out
    assert "To look at:\n- a1, q1: read in a code fence\n" in out
    assert "Named falsely" not in out


def test_an_answer_that_cannot_be_read_names_nothing_and_is_not_among_the_not_said(capsys):
    run = one_run(capsys, line("q1", "I found four dates."), line("q2", said(["Ada Quill"], "no")))
    assert run["names_nothing"] == ["q1"]
    assert run["questions"]["q1"]["read"] is False
    assert run["questions"]["q1"]["notes"] == ['cannot be read (no JSON object with a list under "answer"); names nothing']
    assert run["complete"]["not_said"] == 0
    assert run["mean_of_questions"] == 0.25


def test_an_answer_that_is_not_there_or_failed_names_nothing_and_ends_with_6(capsys):
    write_run("a1", line("q2", "", finish="error", error="timed out"))
    assert lists("a1") == 6
    out, err = capsys.readouterr()
    assert "| a1  | old   | 0 of 6 " in out
    assert ("To look at:\n- a1, q1: no answer in the file; names nothing\n"
            "- a1, q2: the answer failed (timed out); names nothing\n") in out
    assert err == ("mark: the figures are not whole: 2 answers are not there or failed; ask lmt-ask or lmt-batch "
                   "for them again.\n")


def test_the_last_line_for_a_question_counts(capsys):
    run = one_run(capsys, line("q1", "", finish="error", error="timed out"), line("q2", said([], "no")),
                  line("q1", said(DATES, "yes")))
    assert run["found"] == 4


def test_an_answer_to_a_question_the_key_has_not_is_said_not_counted_and_ends_with_6(capsys):
    write_run("a1", line("q1", said(DATES, "yes")), line("q2", said([], "no")), line("q9", said(["Eve"], "yes")))
    assert lists("a1") == 6
    out, err = capsys.readouterr()
    assert "| a1  | old   | 4 of 6 " in out and "Eve" not in out
    assert "- a1, q9: the key has no such question; not counted\n" in out
    assert err == ("mark: the figures are not whole: 1 answer is to a question the key has not; see whether this "
                   "is the key of these questions.\n")


def test_json_with_figures_that_are_not_whole_says_so_on_stderr_and_stays_json(capsys):
    write_run("a1", line("q1", said(DATES, "yes")), line("q9", said(["Eve"], "yes")))
    assert lists("a1", more=["--json"]) == 6
    out, err = capsys.readouterr()
    assert json.loads(out)["runs"][0]["not_in_key"] == ["q9"]
    assert "1 answer is not there or failed" in err and "1 answer is to a question the key has not" in err


def test_what_a_run_missed_is_never_printed_but_with_show_missing(six_runs, capsys):
    for more in ([], ["--json"]):
        assert lists("o1", more=more) == 0
        out = capsys.readouterr().out
        assert not [item for item in [*DATES, "Ada Quill", "Ben Thorne", "Cy Marsh", "A. Quill"] if item in out]
    assert lists("o1", more=["--show-missing"]) == 0
    assert ('Missing (this is part of the key):\n- o1, q1: "2031-06-11", "2031-07-01"\n- o1, q2: "Ben Thorne"\n'
            in capsys.readouterr().out)
    assert lists("o1", more=["--show-missing", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["runs"][0]["questions"]["q2"]["missing"] == ["Ben Thorne"]


def test_a_models_words_cannot_break_the_lines_of_the_report(capsys):
    write_run("a1", line("q1", said(["one\n- a2, q1: two", 'Zo\u00eb "Z"', "$(id)"])), line("q2", said([])))
    assert lists("a1") == 0
    assert '- a1, q1: "one\\n- a2, q1: two", "Zo\u00eb \\"Z\\"", "$(id)"\n' in capsys.readouterr().out


@pytest.mark.parametrize("question, why", [
    ({"answer": "Ada Quill"}, '"answer" is not a list of text'),
    ({"answer": ["Ada Quill", 7]}, '"answer" is not a list of text'),
    ({"may": []}, '"answer" is not a list of text'),
    ({"answer": ["Ada Quill"], "may": "Cy Marsh"}, '"may" is not a list of text'),
    ({"answer": ["Ada Quill"], "also": ["A. Quill"]}, '"also" is not an object from an item to a list of text'),
    ({"answer": ["Ada Quill"], "also": {"Ada Quill": "A. Quill"}},
     '"also" is not an object from an item to a list of text'),
    ({"answer": []}, "it has no true item, so no share can be said"),
    ({"answer": ["Ada Quill", " . "]}, 'item 2 of "answer" is blank'),
    ({"answer": ["Ada Quill", "Ben Thorne", "ada quill."]}, 'item 3 of "answer" is the same as item 1 of "answer"'),
    ({"answer": ["Ada Quill"], "may": ["Cy Marsh", "Ada quill"]},
     'item 2 of "may" is the same as item 1 of "answer"'),
    ({"answer": ["Ada Quill"], "also": {"Dee Vane": ["D. Vane"]}},
     'entry 1 of "also" is for an item in neither "answer" nor "may"'),
    ({"answer": ["Ada Quill", "Ben Thorne"], "also": {"Ada Quill": ["A. Quill", "Ben Thorne"]}},
     'spelling 2 in entry 1 of "also" is the same as item 2 of "answer"'),
    ({"answer": ["Ada Quill"], "also": {"Ada Quill": [" "]}}, 'spelling 1 in entry 1 of "also" is blank'),
])
def test_a_key_that_cannot_be_used_is_refused_naming_the_question_and_never_the_item(question, why, capsys):
    write_key({"q1": KEY["q1"], "q2": question})
    write_run("a1", line("q1", said([])))
    assert lists("a1") == 4
    out, err = capsys.readouterr()
    assert out == ""
    assert err == f"mark: key.json, question q2: {why}; mend the key.\n"


def test_an_other_spelling_that_is_the_item_itself_does_no_harm(capsys):
    write_key({"q2": {"answer": ["Ada Quill"], "also": {"Ada Quill": ["ADA QUILL", "A. Quill", "a. quill"]}}})
    assert one_run(capsys, line("q2", said(["a. quill"], "yes")))["found"] == 1


@pytest.mark.parametrize("key", [[], {}, {"q1": ["Ada Quill"]}])
def test_a_key_of_another_form_is_refused(key, capsys):
    write_key(key)
    write_run("a1", line("q1", said([])))
    assert lists("a1") == 4
    assert capsys.readouterr().err == (
        'mark: key.json is not a key of lists: give a JSON object from each question to {"answer": [...], '
        '"may": [...], "also": {...}}.\n')


def test_a_key_that_is_no_json_no_text_or_no_file_is_refused(folder, capsys):
    write_run("a1", line("q1", said([])))
    (folder / "key.json").write_text('{"q1": ', encoding="utf-8")
    assert lists("a1") == 4
    assert capsys.readouterr().err == "mark: key.json is not JSON; give a JSON file.\n"
    (folder / "key.json").write_bytes(b'{"q1": "\xff"}')
    assert lists("a1") == 4
    assert capsys.readouterr().err == "mark: key.json is not text in UTF-8; give a text file.\n"
    (folder / "key.json").unlink()
    (folder / "key.json").mkdir()
    assert lists("a1") == 2
    assert capsys.readouterr().err == "mark: cannot read key.json: Is a directory.\n"


def test_a_line_separator_inside_an_answer_does_not_end_the_line(capsys):
    assert one_run(capsys, line("q1", said(DATES, "yes") + "\u2028"), line("q2", said([], "no")))["found"] == 4


def test_an_answers_file_that_names_no_model_or_two_is_refused(capsys):
    write_run("a1")
    assert lists("a1") == 4
    assert capsys.readouterr().err == (
        'mark: a1 names no model ("profile"): give the answers file lmt-ask or lmt-batch wrote.\n')
    write_run("a1", {"id": "q1", "answer": said([]), "finish": "stop"})
    assert lists("a1") == 4
    assert "a1 names no model" in capsys.readouterr().err
    write_run("a1", line("q1", said([]), "new"), line("q2", said([]), "old"))
    assert lists("a1") == 4
    assert capsys.readouterr().err == "mark: a1 holds answers of two models or more (new, old): give a file a run.\n"


def test_a_file_given_twice_is_refused(six_runs, capsys):
    assert lists("o1", "o2", "./o1") == 2
    assert capsys.readouterr().err == "mark: ./o1 is given twice: give each run once.\n"


@pytest.mark.parametrize("short", ["--js", "--show", "--answer"])
def test_a_shortened_flag_is_refused(short, capsys):
    argv = ["lists", "--key", "key.json", "--answers", "a1"]
    assert main([*argv, short] if short != "--answer" else ["lists", "--key", "key.json", short, "a1"]) == 2
    err = capsys.readouterr().err
    assert "unrecognized arguments" in err or "are required: --answers" in err


def test_it_writes_nothing_and_opens_no_network_connection(six_runs, folder, monkeypatch, capsys):
    def refuse(*_arguments, **_keywords):
        raise AssertionError("mark lists tried to open a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    before = {path.name: path.read_bytes() for path in folder.iterdir()}
    assert lists(*six_runs, more=["--show-missing"]) == 0
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before


@pytest.mark.parametrize("more", [[], ["--json"]])
def test_half_a_character_in_an_answer_is_printed_as_its_escape(more, capfdbinary):
    write_run("a1", line("q1", '{"answer": ["Zo\u00eb \\ud800"], "complete": "\\ud800"}'), line("q2", said([], "no")))
    assert lists("a1", more=more) == 0
    out = capfdbinary.readouterr().out
    assert b"\\ud800" in out and out.decode("utf-8")


WAITING = pytest.mark.xfail(strict=True, reason="waiting for the code")


@WAITING
@pytest.mark.parametrize("later, finish, why", [
    ('{"answer": ["2031-04-02", "2031-05', "length",
     "cannot be read (a later list begins after the last whole one, and is cut at its max_tokens, 24000); names nothing"),
    ('{"answer": ["2031-04-02", "2031-05-09",], "complete": "yes"}', "stop",
     "cannot be read (a later list begins after the last whole one, and is not whole JSON with a list); names nothing"),
])
def test_a_draft_before_a_list_that_cannot_be_read_is_not_marked(later, finish, why, capsys):
    run = one_run(capsys, line("q1", f"First: {said(DATES[:1], 'no')} Better: {later}", finish=finish),
                  line("q2", said(["Ada Quill"], "no")))
    assert (run["found"], run["names_nothing"], run["complete"]["not_said"]) == (1, ["q1"], 0)
    assert run["questions"]["q1"]["notes"] == [why]


@WAITING
def test_an_answer_cut_in_words_after_its_list_counts_and_that_is_said(capsys):
    run = one_run(capsys, line("q1", said(DATES, "yes") + "\nI am sure, since", finish="length"),
                  line("q2", said(["Ada Quill"], "no"), finish="length"))
    assert run["found"] == 5
    assert run["questions"]["q1"]["notes"] == ["read among other words", "cut at its max_tokens, 24000, after this list"]
    assert run["questions"]["q2"]["notes"] == []


@WAITING
@pytest.mark.parametrize("key, why", [
    ('{"q1": {"answer": ["Ada Quill"]}, "q2": {"answer": ["Ben"]}, "q1": {"answer": ["Cy Marsh"]}}', "it stands twice in the key"),
    ('{"q1": {"answer": ["Ada Quill"], "answer": ["Cy Marsh"]}}', '"answer" stands twice'),
    ('{"q1": {"answer": ["Ada Quill"], "also": {"Ada Quill": ["A."], "Ada Quill": ["Q."]}}}', 'an item stands twice in "also"'),
])
def test_a_key_that_holds_a_thing_twice_is_refused_naming_the_question_and_never_the_item(key, why, folder, capsys):
    (folder / "key.json").write_text(key, encoding="utf-8")
    write_run("a1", line("q1", said([])))
    assert lists("a1") == 4
    assert capsys.readouterr().err == f"mark: key.json, question q1: {why}; mend the key.\n"


def test_a_field_that_mark_lists_passes_over_may_stand_twice_in_the_key(folder, capsys):
    (folder / "key.json").write_text('{"q1": {"answer": ["Ada Quill"], "why": "a", "why": "b"}}', encoding="utf-8")
    assert one_run(capsys, line("q1", said(["Ada Quill"], "yes")))["found"] == 1
