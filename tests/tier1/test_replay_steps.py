"""Tier 1: a replay's steps, their order and their record (PLAN.md, "replay")."""

import json

import pytest

from modelbenchtools.errors import ExamError


def steps():
    from modelbenchtools import replaysteps

    return replaysteps


def test_one_maker_after_the_other_and_all_answers_before_their_marks():
    found = [" ".join(map(str, step)) for step in steps().in_order(["b", "a"], 1, ["x", "y"])]
    assert found == [
        "b 0 ask x", "b 0 ask y", "b 0 mark x", "b 0 mark y", "b 1 ask x", "b 1 ask y", "b 1 mark x", "b 1 mark y",
        "a 0 ask x", "a 0 ask y", "a 0 mark x", "a 0 mark y", "a 1 ask x", "a 1 ask y", "a 1 mark x", "a 1 mark y"]


def test_an_answers_letter_says_its_maker_and_round():
    letter = steps().letter_of
    assert [letter(0, 0), letter(0, 1), letter(0, 2), letter(1, 0), letter(8, 1)] == ["A", "B", "C", "D", "Z"]
    assert [letter(8, 2), letter(9, 0), letter(17, 1)] == ["AA", "AB", "BA"]


def test_a_step_is_on_record_once_it_has_been_added_and_only_then(tmp_path):
    Step, Record = steps().Step, steps().Record
    ask, mark = Step("flash", 0, "ask", "é \"x\""), Step("flash", 0, "mark", "é \"x\"")
    record = Record(str(tmp_path))
    assert record.done == {}
    record.add(ask, {"seconds": 3.5})
    assert record.done == {ask: {"seconds": 3.5}}
    again = Record(str(tmp_path))
    assert again.done == {ask: {"seconds": 3.5}} and mark not in again.done
    line, = (tmp_path / "steps.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(line) == {"maker": "flash", "round": 0, "do": "ask", "task": "é \"x\"", "seconds": 3.5}


def test_a_step_is_never_recorded_twice(tmp_path):
    record, step = steps().Record(str(tmp_path)), steps().Step("flash", 0, "ask", "x")
    record.add(step, {})
    with pytest.raises(ValueError):
        record.add(step, {})
    assert len((tmp_path / "steps.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_a_last_line_cut_short_is_no_step_and_is_gone_once_the_next_is_written(tmp_path):
    Step, Record = steps().Step, steps().Record
    first, second = Step("flash", 0, "ask", "x"), Step("flash", 0, "ask", "y")
    Record(str(tmp_path)).add(first, {})
    path = tmp_path / "steps.jsonl"
    whole = path.read_bytes()
    cut = json.dumps({"maker": "flash", "round": 0, "do": "ask", "task": "é"}, ensure_ascii=False).encode()
    for short in (cut[:9], cut[:-3], cut, cut + b"x" * 200):
        path.write_bytes(whole + short)
        record = Record(str(tmp_path))
        assert list(record.done) == [first]
        assert path.read_bytes() == whole + short
        record.add(second, {})
        assert list(Record(str(tmp_path)).done) == [first, second]
        assert path.read_bytes().endswith(b"}\n") and path.read_bytes().count(b"\n") == 2


@pytest.mark.parametrize("line", ["not json", "[1]", '{"maker": "flash"}',
                                  '{"maker": "flash", "round": 0, "do": "guess", "task": "x"}'])
def test_a_whole_line_that_cannot_be_read_is_refused_naming_it(tmp_path, line):
    path = tmp_path / "steps.jsonl"
    path.write_text('{"maker": "flash", "round": 0, "do": "ask", "task": "x"}\n' + line + "\n", encoding="utf-8")
    with pytest.raises(ExamError) as raised:
        steps().Record(str(tmp_path))
    assert raised.value.code == 2
    assert raised.value.message == (f"{path}, line 2, is not a step replay wrote: put the file back as it was, or begin "
                                    "again with a new --work.")


BEGAN = {"settings": {"MENDS": "2", "USD_CEILING": "5"}, "tasks": {"jam-jars": {"task": "aa", "text": "bb"}},
         "texts": {"wrapper.md": "cc", "mend.md": "dd"}, "releases": {"in-house-tools": "f00", "Claude Code": "2.1"}}


def other(part, **changes):
    return {**BEGAN, part: {**BEGAN[part], **changes}}


def test_a_replay_that_goes_on_unchanged_is_let_on_and_its_start_is_kept(tmp_path):
    work = tmp_path / "work"
    steps().begin(str(work), BEGAN, "2026-12-24T12:00:00Z")
    before = (work / "replay.json").read_bytes()
    assert json.loads(before) == {**BEGAN, "began": "2026-12-24T12:00:00Z"}
    steps().begin(str(work), BEGAN, "2026-12-25T12:00:00Z")
    assert (work / "replay.json").read_bytes() == before
    steps().check_same(str(work), BEGAN)


def test_a_ceiling_or_a_path_may_change_in_the_middle(tmp_path):
    steps().begin(str(tmp_path), BEGAN, "2026-12-24T12:00:00Z")
    steps().check_same(str(tmp_path), other("settings", USD_CEILING="9", CARD_SECONDS_CEILING="7", SETTINGS="x",
                                            LMT_CODE="x", LMT_PROFILES="x", CLAUDE="x"))


@pytest.mark.parametrize("part, changes, said", [
    ("releases", {"in-house-tools": "f01"}, "in-house-tools was f00 and is f01"),
    ("releases", {"Claude Code": "2.2", "in-house-tools": "f01"},
     "Claude Code was 2.1 and is 2.2; in-house-tools was f00 and is f01"),
    ("settings", {"MENDS": "1"}, "MENDS was 2 and is 1"),
    ("settings", {"SAMPLING_flash": "a=1"}, "SAMPLING_flash was not given and is a=1"),
    ("tasks", {"jam-jars": {"task": "ab", "text": "bb"}}, "the task jam-jars is not as it was"),
    ("tasks", {"jam-lids": {"task": "ab", "text": "bb"}}, "the task jam-lids is new"),
    ("texts", {"mend.md": "de"}, "mend.md is not as it was"),
])
def test_what_changed_in_the_middle_of_a_replay_is_refused_and_named(tmp_path, part, changes, said):
    steps().begin(str(tmp_path), BEGAN, "2026-12-24T12:00:00Z")
    with pytest.raises(ExamError) as raised:
        steps().check_same(str(tmp_path), other(part, **changes))
    assert raised.value.code == 28
    assert raised.value.message == (f"this replay began otherwise: {said}. All its answers must be made alike: put that "
                                    "back as it was, or begin again with a new --work.")


def test_a_task_taken_away_is_named(tmp_path):
    steps().begin(str(tmp_path), BEGAN, "2026-12-24T12:00:00Z")
    with pytest.raises(ExamError) as raised:
        steps().check_same(str(tmp_path), {**BEGAN, "tasks": {}})
    assert "the task jam-jars is gone" in raised.value.message


def test_a_start_that_cannot_be_read_is_refused(tmp_path):
    (tmp_path / "replay.json").write_text("{", encoding="utf-8")
    with pytest.raises(ExamError) as raised:
        steps().check_same(str(tmp_path), BEGAN)
    assert raised.value.code == 2 and f"{tmp_path}/replay.json cannot be read" in raised.value.message


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_calls_cap_may_change_in_the_middle(tmp_path):
    steps().begin(str(tmp_path), BEGAN, "2026-12-24T12:00:00Z")
    steps().check_same(str(tmp_path), other("settings", CALL_USD_small="0.75"))
