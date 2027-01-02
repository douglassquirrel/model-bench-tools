"""Tier 2: replay's table of results and its diffs for a blind reading (PLAN.md, "replay", step 5), from a WORK folder written here as a run
writes it, and from one real run against the stand-ins."""

import json
import os
import subprocess

import pytest
from conftest import fixed_now
from replays import WRONG, claude_will, coder_will, make_bench, marked_by_content
from tasks import BEFORE, GOOD, write

BLIND = ("flash", "small", "big", "svc", "claude", "invented", "/", "answers")


def ask(maker, number, task, **changes):
    """The step's line of an answer, as replayrun keeps it; a coder's or a Claude's."""
    kept = {"maker": maker, "round": number, "do": "ask", "task": task, "letter": "A", "seconds": 90.0, "seconds_to_prepare": 0.5,
            "seconds_to_take_in": 0.25, "changed": ["jam/spread.py"], "cannot_be_used": None}
    if maker == "flash":
        kept.update({"waited": 60.0, "ran": 25.0, "tokens": {"input": 1000, "output": 200}})
    else:
        kept.update({"tokens": {"input": 10, "cache_written": 100, "cache_read": 1000, "output": 300}})
    return {**kept, **changes}


def mark(maker, number, task, passes, kept_back=(2, 0), **changes):
    faults = None if passes is not False else "marking/x/faults-for-the-maker.md"
    kept = None if kept_back is None else {"problem": "", "pass": kept_back[0], "fail": kept_back[1], "unsteady": 0}
    return {"maker": maker, "round": number, "do": "mark", "task": task, "letter": "A", "passes": passes, "kept_back": kept, "form": None,
            "faults": faults, "seconds": 30.0, "seconds_to_take_in": 0.25, **changes}


def make_work(work, steps, makers="flash small", mends=2, tasks=("jam-jars", "jam-lids")):
    write(work, {"replay.json": json.dumps({
        "began": "2026-12-06T17:30:05Z", "settings": {"MAKERS": makers, "MENDS": str(mends)}, "tasks": {name: {} for name in tasks},
        "texts": {}, "releases": {"this checkout": "abc"}}),
        "steps.jsonl": "".join(json.dumps(step) + "\n" for step in steps)})
    for name in tasks:
        write(work, {f"marking/{name}/tree/jam/spread.py": BEFORE, f"marking/{name}/tree/jam/__init__.py": ""})
    return work


def arrives(work, task, letter, text=GOOD, name="jam/spread.py"):
    write(work, {f"arrived/{task}/{letter}/{name}": text})


# flash: right after one mend; then wrong three times. small: right at once; then never answered.
STEPS = [
    ask("flash", 0, "jam-jars"), mark("flash", 0, "jam-jars", False, (0, 2)), ask("flash", 1, "jam-jars", letter="B"),
    mark("flash", 1, "jam-jars", True, (1, 1), letter="B"),
    ask("flash", 0, "jam-lids"), mark("flash", 0, "jam-lids", False, (0, 2)), ask("flash", 1, "jam-lids", letter="B"),
    mark("flash", 1, "jam-lids", False, (0, 2), letter="B"), ask("flash", 2, "jam-lids", letter="C", cannot_be_used="it changes nothing", changed=[]),
    ask("small", 0, "jam-jars", letter="D"), mark("small", 0, "jam-jars", True, letter="D"),
]


def table(work, *arguments):
    from modelbenchtools.replay import main

    return main(["table", str(work), *arguments])


def as_json(work, capsys):
    assert table(work, "--json") == 0
    return json.loads(capsys.readouterr().out)


def test_the_table_for_a_person(tmp_path, capsys):
    work = make_work(tmp_path / "work", STEPS)
    write(work, {"money.jsonl": '{"call": 1, "maker": "small", "round": 0, "task": "jam-jars", "cap": "0.50"}\n{"call": 1, "usd": "0.02"}\n'
                                '{"call": 2, "maker": "small", "round": 0, "task": "jam-lids", "cap": "0.50"}\n',
                 "card.jsonl": "".join(f'{{"call": {number}, "maker": "flash", "round": 0, "task": "x", "cap": "540"}}\n'
                                       f'{{"call": {number}, "seconds": "25"}}\n' for number in range(1, 6))})
    assert table(work) == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert out == """\
When the given tests passed, with nothing else broken:
          flash         small
jam-jars  after 1 mend  first answer
jam-lids  not           not done

Kept-back tests that pass, in the last answer marked:
          flash   small
jam-jars  1 of 2  2 of 2
jam-lids  0 of 2  -

Totals:
                                            flash  small
first answer                                0      1
after 1 mend                                1      0
after 2 mends                               0      0
not                                         1      0
unsteady                                    0      0
not done                                    0      1
tasks in which every kept-back test passes  0      1
answers that could not be used              1      0
calls that gave no answer                   0      1
seconds to the answers                      450    90
  of them waiting for the card              300    -
seconds of the card                         125    -
US dollars                                  -      0.52
harness: seconds to prepare and take in     5      1
harness: seconds to mark                    120    30
tokens: input                               5000   10
tokens: cache_written                       -      100
tokens: cache_read                          -      1000
tokens: output                              1000   300

Differences, in the tasks that both have finished:
flash and small, 1 task: by the end both 1, only flash 0, only small 0, neither 0; at the first answer both 0, only flash 0, only small 1, neither 0
"""


def test_the_table_as_json_holds_every_step_as_it_was_kept(tmp_path, capsys):
    found = as_json(make_work(tmp_path / "work", STEPS), capsys)
    assert found["releases"] == {"this checkout": "abc"} and found["settings"]["MENDS"] == "2" and found["began"] == "2026-12-06T17:30:05Z"
    jars = found["tasks"]["jam-jars"]["flash"]
    assert jars["result"] == "after 1 mend" and jars["last_marked"] == 1
    assert [each["round"] for each in jars["answers"]] == [0, 1]
    assert jars["answers"][1]["asked"] == {key: value for key, value in STEPS[2].items() if key not in ("maker", "round", "do", "task")}
    assert jars["answers"][1]["marked"]["kept_back"]["pass"] == 1
    lids = found["tasks"]["jam-lids"]
    assert (lids["flash"]["result"], lids["flash"]["last_marked"], lids["flash"]["answers"][2]["marked"]) == ("not", 1, None)
    assert lids["small"] == {"result": "not done", "last_marked": None, "answers": []}
    assert found["totals"]["flash"]["results"]["after 1 mend"] == 1
    assert found["differences"] == [{"makers": ["flash", "small"], "tasks": 1, "by the end": {"both": 1, "only flash": 0, "only small": 0, "neither": 0},
                                     "at the first answer": {"both": 0, "only flash": 0, "only small": 1, "neither": 0}}]


@pytest.mark.parametrize("steps, result", [
    ([], "not done"),
    ([ask("small", 0, "x")], "not done"),
    ([ask("small", 0, "x"), mark("small", 0, "x", True)], "first answer"),
    ([ask("small", 0, "x"), mark("small", 0, "x", None)], "unsteady"),
    ([ask("small", 0, "x"), mark("small", 0, "x", False)], "not done"),
    ([ask("small", 0, "x", cannot_be_used="why")], "not done"),
    ([ask("small", 0, "x", cannot_be_used="why"), ask("small", 1, "x"), mark("small", 1, "x", True)], "after 1 mend"),
    ([ask("small", 0, "x"), mark("small", 0, "x", False), ask("small", 1, "x", cannot_be_used="why"), ask("small", 2, "x"),
      mark("small", 2, "x", True)], "after 2 mends"),
    ([ask("small", 0, "x"), mark("small", 0, "x", False), ask("small", 1, "x"), mark("small", 1, "x", False), ask("small", 2, "x"),
      mark("small", 2, "x", False)], "not"),
    ([ask("small", number, "x", cannot_be_used="why") for number in (0, 1, 2)], "not"),
])
def test_what_became_of_a_task(tmp_path, capsys, steps, result):
    found = as_json(make_work(tmp_path / "work", steps, makers="small", tasks=("x",)), capsys)
    assert found["tasks"]["x"]["small"]["result"] == result
    assert found["totals"]["small"]["results"][result] == 1


def test_with_no_mends_a_first_answer_with_faults_is_the_end(tmp_path, capsys):
    steps = [ask("small", 0, "x"), mark("small", 0, "x", False)]
    assert as_json(make_work(tmp_path / "work", steps, makers="small", mends=0, tasks=("x",)), capsys)["tasks"]["x"]["small"]["result"] == "not"


def test_a_task_that_is_unsteady_for_one_counts_in_no_difference(tmp_path, capsys):
    steps = [ask("small", 0, "x"), mark("small", 0, "x", None), ask("flash", 0, "x"), mark("flash", 0, "x", True)]
    found = as_json(make_work(tmp_path / "work", steps, tasks=("x",)), capsys)
    assert found["differences"][0]["tasks"] == 0


def test_a_task_with_no_kept_back_tests_and_one_whose_run_of_them_did_not_end(tmp_path, capsys):
    steps = [ask("small", 0, "x"), mark("small", 0, "x", True, None), ask("small", 0, "y"),
             mark("small", 0, "y", True)]
    steps[3]["kept_back"] = {"problem": "did not finish", "pass": 0, "fail": 0, "unsteady": 0}
    work = make_work(tmp_path / "work", steps, makers="small", tasks=("x", "y"))
    assert table(work) == 0
    out = capsys.readouterr().out
    assert "\nx  none\ny  did not finish\n" in out
    assert "tasks in which every kept-back test passes  0\n" in out
    assert "Differences" not in out


def test_the_form_is_said_apart_where_a_task_asks_for_it(tmp_path, capsys):
    form = {"lint": None, "fixes": None, "lines": {"limit": 100, "new": [1, 2]}, "functions": None}
    steps = [ask("small", 0, "x"), mark("small", 0, "x", True, form=form)]
    assert table(make_work(tmp_path / "work", steps, makers="small", tasks=("x",))) == 0
    assert "\nForm of the last answer marked:\nx, small: 2 new lines over 100\n" in capsys.readouterr().out


def same(work):
    arrives(work, "jam-jars", "B")
    arrives(work, "jam-jars", "D")
    arrives(work, "jam-lids", "B", WRONG)


def test_answers_that_are_the_same_byte_for_byte_are_said(tmp_path, capsys):
    work = make_work(tmp_path / "work", STEPS)
    same(work)
    assert table(work) == 0
    assert capsys.readouterr().out.endswith("\nThe same answer, byte for byte:\njam-jars: flash, small\n")
    assert as_json(work, capsys)["same"] == {"jam-jars": [["flash", "small"]]}
    arrives(work, "jam-jars", "D", GOOD + "\n")
    assert as_json(work, capsys)["same"] == {}


def diffs(work):
    from modelbenchtools.replay import main

    return main(["diffs", str(work)])


def files(folder):
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())


def test_each_makers_last_marked_answer_is_a_diff_that_names_nobody(tmp_path, capsys):
    work = make_work(tmp_path / "work", STEPS)
    same(work)
    write(work, {"diffs/old-task/flash/answer.diff": "from an earlier time\n", "diffs.new/x": "left by a cut\n"})
    assert diffs(work) == 0
    assert files(work / "diffs") == ["jam-jars/flash/answer.diff", "jam-jars/small/answer.diff", "jam-lids/flash/answer.diff"]
    found = (work / "diffs/jam-lids/flash/answer.diff").read_text(encoding="utf-8")
    assert found.startswith("--- a/jam/spread.py\n+++ b/jam/spread.py\n@@ ")
    assert not any(word in found.replace("a/jam/spread.py", "").replace("b/jam/spread.py", "").replace("//", "") for word in BLIND)
    out, err = capsys.readouterr()
    assert err == ""
    assert out == (f"jam-jars: the same answer, byte for byte: flash, small\njam-lids: flash's last answer could not be used: the diff is of the one "
                   f"before it\njam-lids: no answer of small's is marked, so there is no diff\n3 diffs written, as {work}/diffs/TASK/MAKER/answer.diff. "
                   "The folders name the makers: give a reader what letter makes of them.\n")


def test_a_diff_takes_the_tree_to_the_answer(tmp_path):
    work = make_work(tmp_path / "work", [ask("small", 0, "x", letter="D", changed=["jam/bytes.py", "jam/extra.py", "jam/spread.py"]),
                                         mark("small", 0, "x", True, letter="D")], makers="small", tasks=("x",))
    tree, answer = work / "marking/x/tree", work / "arrived/x/D"
    write(tree, {"jam/spread.py": "one\r\ntwo\nthree"})
    (tree / "jam/bytes.py").write_bytes(b"# \xff\n")
    write(answer, {"jam/spread.py": "one\r\n2\x0c\nthree, with no end", "jam/extra.py": "a = 1\n"})
    (answer / "jam/bytes.py").write_bytes(b"# \xfe\n")
    assert diffs(work) == 0
    path = work / "diffs/x/small/answer.diff"
    assert b"--- /dev/null\n+++ b/jam/extra.py\n" in path.read_bytes()
    done = subprocess.run(["/usr/bin/patch", "-p1", "-s", "-i", str(path)], cwd=tree, capture_output=True, check=False)
    assert done.returncode == 0, done
    for name in ("jam/spread.py", "jam/extra.py", "jam/bytes.py"):
        assert (tree / name).read_bytes() == (answer / name).read_bytes(), name


def test_letter_takes_the_diffs_and_tells_no_one_whose_they_are(tmp_path, capsys):
    from modelbenchtools.letter import main as letter

    work = make_work(tmp_path / "work", STEPS)
    same(work)
    assert diffs(work) == 0
    (tmp_path / "out").mkdir()
    assert letter([str(work / "diffs/jam-jars" / name) for name in ("flash", "small")] + [
        "--letters", "C", "D", "--files", "answer.diff", "--exact", "--out", str(tmp_path / "out"), "--sums", str(tmp_path / "out/SUMS"), "--key",
        str(tmp_path / "key.json")]) == 0
    assert files(tmp_path / "out") == ["C/answer.diff", "D/answer.diff", "SUMS"]


@pytest.mark.parametrize("verb", ["table", "diffs"])
@pytest.mark.parametrize("text, said", [
    (None, "no replay in {work}: give the folder a replay was given as --work.\n"),
    ("not JSON", "{work}/replay.json cannot be read: put it back as it was.\n"),
    ('{"settings": {}}', "{work}/replay.json cannot be read: put it back as it was.\n")])
def test_a_folder_that_holds_no_replay_is_refused(tmp_path, capsys, verb, text, said):
    from modelbenchtools.replay import main

    work = tmp_path / "work"
    write(work, {"replay.json": text} if text else {"other": ""})
    assert main([verb, str(work)]) == 2
    assert capsys.readouterr().err == "replay: " + said.format(work=work)


def test_a_shortened_flag_is_refused(tmp_path, capsys):
    assert table(tmp_path, "--js") == 2
    assert "unrecognized arguments: --js" in capsys.readouterr().err
    assert table(tmp_path, "--json") == 2
    assert "no replay in" in capsys.readouterr().err


def test_a_diffs_folder_that_cannot_be_written_is_said_plainly(tmp_path, capsys):
    work = make_work(tmp_path / "work", STEPS)
    same(work)
    os.chmod(work, 0o500)
    try:
        assert diffs(work) == 2
    finally:
        os.chmod(work, 0o700)
    assert capsys.readouterr().err == f"replay: cannot write {work}/diffs.new: Permission denied.\n"


def test_a_table_and_diffs_of_a_real_run_against_the_stand_ins(tmp_path, monkeypatch, capsys):
    bench = make_bench(tmp_path, monkeypatch)
    marked_by_content(bench, monkeypatch)
    coder_will(bench, 1, module=WRONG)
    coder_will(bench, 2)
    coder_will(bench, 3, mended=1)
    claude_will(bench, 1, {"jam/spread.py": GOOD})
    claude_will(bench, 2, {"jam/spread.py": GOOD})
    assert bench.replay(now=fixed_now) == 0
    before = {str(path): path.stat().st_mtime_ns for path in bench.work.rglob("*")}
    capsys.readouterr()
    assert table(bench.work) == 0
    out = capsys.readouterr().out
    assert "jam-jars  after 1 mend  first answer\njam-lids  first answer  first answer\n" in out
    assert "seconds of the card                         253    -\n" in out and "US dollars                                  -      0.04\n" in out
    assert out.endswith("The same answer, byte for byte:\njam-jars: flash, small\njam-lids: flash, small\n")
    assert {str(path): path.stat().st_mtime_ns for path in bench.work.rglob("*")} == before
    assert diffs(bench.work) == 0
    assert len(files(bench.work / "diffs")) == 4
    # A run that goes on is not troubled by the diffs.
    assert bench.replay(now=fixed_now) == 0


def test_the_tasks_asked_in_blocks_are_named_and_none_when_there_are_none(tmp_path, capsys):
    work = make_work(tmp_path / "work", STEPS)
    assert as_json(work, capsys)["asked in blocks"] == []
    assert table(work) == 0
    assert "Asked in blocks" not in capsys.readouterr().out
    began = json.loads((work / "replay.json").read_text(encoding="utf-8"))
    began["tasks"] = {"jam-jars": {"coder_format": "marks"}, "jam-lids": {"coder_format": "blocks"}}
    write(work, {"replay.json": json.dumps(began)})
    assert as_json(work, capsys)["asked in blocks"] == ["jam-lids"]


def test_each_answer_whose_suite_did_not_end_is_named(tmp_path, capsys):
    hung, stopped = "hung (over 300 seconds; see suite-1-again.txt)", "did not finish (pytest ended with exit 3; see suite-2-again.txt)"
    steps = [ask("small", 0, "x"), mark("small", 0, "x", False, problem=hung), ask("small", 1, "x"), mark("small", 1, "x", True, problem=""),
             ask("flash", 0, "y"), mark("flash", 0, "y", False), ask("flash", 1, "y"), mark("flash", 1, "y", False, problem=stopped)]
    assert table(make_work(tmp_path / "work", steps, tasks=("x", "y"))) == 0
    assert ("\nThe repository's tests did not come to their end with these answers in place:\n"
            f"x, small, first answer: {hung}\ny, flash, mend 1: {stopped}\n\n") in capsys.readouterr().out


def test_nothing_is_said_of_suites_that_ended(tmp_path, capsys):
    assert table(make_work(tmp_path / "work", STEPS)) == 0
    assert "did not come to their end" not in capsys.readouterr().out


@pytest.mark.parametrize("settings, said, think, room", [
    pytest.param({}, "flash: thinking not known\n", "not known", None, marks=pytest.mark.xfail(strict=True, reason="waiting for the code")),
    ({"THINK_flash": "off"}, "flash: without thinking\n", "off", None),
    ({"THINK_flash": "on"}, "flash: with thinking\n", "on", None),
    ({"THINK_flash": "on", "MAX_TOKENS_flash": "32000"}, "flash: with thinking, at most 32000 tokens an answer\n", "on", 32000),
])
def test_the_table_says_how_each_coder_was_asked(tmp_path, capsys, settings, said, think, room):
    work = make_work(tmp_path / "work", STEPS)
    began = json.loads((work / "replay.json").read_text(encoding="utf-8"))
    began["settings"].update({"KIND_flash": "coder", "KIND_small": "claude", **settings})
    (work / "replay.json").write_text(json.dumps(began), encoding="utf-8")
    assert table(work) == 0
    out = capsys.readouterr().out
    assert "How the coders were asked:\nflash: one answer after another\n" + said in out
    assert "small: with" not in out
    found = as_json(work, capsys)
    assert (found["thinking"], found["max tokens"]) == ({"flash": think}, {"flash": room})
