"""Tier 2: pairs marked as one object, in mark tally and mark run (PLAN.md, "mark", "Pairs and
pictures"). Keys, sets, sheets and replies are invented."""

import json
import os

import pytest
from conftest import claude_stream, say_where_the_claude_stand_in_keeps

from modelbenchtools.mark import main

STUBS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stubs")
KEY = {"s1": {"A": "miao", "B": "claude"}, "s2": {"A": "claude", "B": "miao"},
       "s3": {"A": "miao", "B": "claude"}}
PAIRS = [
    {"item": "s1", "A": {"accuracy": 4, "errors": ["x"], "usefulness": 3},
     "B": {"accuracy": 5, "errors": [], "usefulness": 4}, "preferred": "B", "why": "fuller"},
    {"item": "s2", "A": {"accuracy": 3, "errors": ["y", "z"], "usefulness": 2},
     "B": {"accuracy": 4, "errors": [], "usefulness": 5}, "preferred": "equal"},
    {"item": "s3", "A": {"accuracy": 5, "errors": [], "usefulness": 3}, "preferred": "A"},
]
SCHEME = {"pairs": True, "sums": ["accuracy"], "means": ["usefulness"], "lists": ["errors"],
          "preferred": "preferred"}
HEAD = ("| set | answers | accuracy: total | usefulness: mean | errors: answers with any | "
        "errors: in all | preferred |\n|---|---|---|---|---|---|---|\n")


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


@pytest.fixture
def paired(tmp_path):
    (tmp_path / "key.json").write_text(json.dumps(KEY), encoding="utf-8")
    write_jsonl(tmp_path / "marks.jsonl", PAIRS)
    (tmp_path / "scheme.json").write_text(json.dumps(SCHEME), encoding="utf-8")
    return tmp_path


def tally(tmp_path, *more, marks=("marks.jsonl",)):
    return main(["tally", "--pairs", "--key", str(tmp_path / "key.json"),
                 "--marks", *[str(tmp_path / name) for name in marks],
                 "--scheme", str(tmp_path / "scheme.json"), "--out", str(tmp_path / "tally.md"),
                 *more])


def report(tmp_path):
    return (tmp_path / "tally.md").read_text(encoding="utf-8")


def test_pairs_are_unblinded_and_counted_for_each_set(paired, capsys):
    assert tally(paired) == 0
    assert report(paired) == (
        "# Blind marks, unblinded\n\n"
        "*2 pairs marked of 3 expected, in 2 sets (claude, miao). Malformed: 1; marked twice: 0; "
        "missing: 1. Nothing was filled in.*\n\n"
        "## All answers\n\n" + HEAD +
        "| claude | 2 | 8 | 3.00 | 1 | 2 | 1 |\n"
        "| miao | 2 | 8 | 4.00 | 1 | 1 | 0 |\n\n"
        "Judged equal: 1 of 2 items.\n\n"
        "## Malformed (not counted)\n\n"
        f"- s3: it has no object for letter B ({paired / 'marks.jsonl'}, line 3)\n\n"
        "## Missing\n\n"
        "- s3\n")
    assert capsys.readouterr().out == (
        f"2 pairs marked of 3; malformed 1, marked twice 0, missing 1; tally written to "
        f"{paired / 'tally.md'}\n")


@pytest.mark.parametrize("bad, why", [
    (dict(PAIRS[2], B={"accuracy": 1}, preferred="C"), "the preferred 'C' is not one of A, B or equal"),
    ({"item": "s9", "A": {}, "B": {}, "preferred": "A"}, "the key has no item s9"),
    ({"A": {}, "B": {}, "preferred": "A"}, "it has no item"),
    (["s3"], "it is not a JSON object"),
])
def test_each_kind_of_malformed_pair_is_named(paired, bad, why):
    write_jsonl(paired / "marks.jsonl", PAIRS[:2] + [bad])
    assert tally(paired) == 0
    item = bad.get("item", "?") if isinstance(bad, dict) else "?"
    assert f"- {item}: {why} ({paired / 'marks.jsonl'}, line 3)\n" in report(paired)


def test_an_item_marked_twice_is_counted_neither_time(paired):
    write_jsonl(paired / "more.jsonl", [PAIRS[0]])
    assert tally(paired, marks=("marks.jsonl", "more.jsonl")) == 0
    text = report(paired)
    assert "## Marked twice (neither counted)\n\n- s1: marked 2 times\n" in text
    assert "| claude | 1 | 3 | 2.00 | 1 | 2 | 0 |\n" in text


def test_files_of_one_object_each_take_their_item_from_their_name(paired):
    (paired / "key.json").write_text(json.dumps({"1": KEY["s1"], "2": KEY["s2"]}), encoding="utf-8")
    for number, pair in ((1, PAIRS[0]), (2, PAIRS[1])):
        body = {k: v for k, v in pair.items() if k != "item"}
        (paired / f"marks-0{number}.json").write_text(json.dumps(body, indent=1), encoding="utf-8")
    assert tally(paired, "--item-from-name", r"marks-0*([0-9]+)\.json",
                 marks=("marks-01.json", "marks-02.json")) == 0
    text = report(paired)
    assert "*2 pairs marked of 2 expected" in text
    assert "| claude | 2 | 8 | 3.00 | 1 | 2 | 1 |\n" in text


def test_pairs_refuse_a_scheme_with_nothing_to_count(paired, capsys):
    (paired / "scheme.json").write_text('{"pairs": true}', encoding="utf-8")
    assert tally(paired) == 4
    assert capsys.readouterr().err == (
        f"mark: {paired / 'scheme.json'} is not a pairs scheme: give a JSON object with \"pairs\": "
        "true and one or more of \"sums\", \"means\", \"lists\" and \"preferred\".\n")


@pytest.fixture
def marker(tmp_path, monkeypatch):
    stub = tmp_path / "stub"
    stub.mkdir()
    say_where_the_claude_stand_in_keeps(stub, monkeypatch)
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir()
    os.symlink(os.path.join(STUBS, "claude"), bin_folder / "claude")
    monkeypatch.setenv("PATH", f"{bin_folder}:/usr/bin:/bin")
    (tmp_path / "brief.md").write_text("Compare A and B; one JSON object.\n", encoding="utf-8")
    return tmp_path


def reply(tmp_path, text):
    (tmp_path / "stub" / "reply.json").write_text(claude_stream(
        text, total_cost_usd=0.2, duration_ms=9000), encoding="utf-8")


def sheet(tmp_path, items):
    (tmp_path / "sheet.jsonl").write_text("".join(
        json.dumps({"item": item, "answers": {"A": "a", "B": "b"}}) + "\n" for item in items),
        encoding="utf-8")


def run(tmp_path, *more):
    return main(["run", "--pairs", "--brief", str(tmp_path / "brief.md"),
                 "--sheet", str(tmp_path / "sheet.jsonl"), "--out", str(tmp_path / "marks.jsonl"),
                 *more])


def test_run_keeps_one_pair_object_for_each_item_even_over_several_lines(marker, capsys):
    sheet(marker, ["s1", "s2"])
    reply(marker, "My judgement:\n" + json.dumps(PAIRS[0], indent=2) + "\nand\n"
          + json.dumps(PAIRS[1]) + "\n")
    assert run(marker) == 0
    kept = [json.loads(line) for line in (marker / "marks.jsonl").read_text().splitlines()]
    assert kept == PAIRS[:2]
    assert capsys.readouterr().out == (
        f"{marker / 'marks.jsonl'}: 2 pair marks of 2 expected; missing 0; cost USD 0.2, 9 s\n")


def test_run_gives_a_one_item_sheets_object_its_item_and_names_what_is_missing(marker, capsys):
    sheet(marker, ["s1"])
    body = {k: v for k, v in PAIRS[0].items() if k != "item"}
    reply(marker, json.dumps(body, indent=1))
    assert run(marker) == 0
    kept = json.loads((marker / "marks.jsonl").read_text())
    assert kept == dict(body, item="s1")
    sheet(marker, ["s1", "s2"])
    reply(marker, json.dumps(PAIRS[0]) + "\n{not json\n" + json.dumps({"item": "s2"}))
    (marker / "marks.jsonl").unlink()
    (marker / "marks.jsonl.raw.json").unlink()
    capsys.readouterr()
    assert run(marker) == 0
    assert capsys.readouterr().out.startswith(
        f"{marker / 'marks.jsonl'}: 1 pair marks of 2 expected; missing 1: s2;")


def test_a_pairs_scheme_without_a_preference_counts_no_preference(paired):
    (paired / "scheme.json").write_text(json.dumps({"pairs": True, "sums": ["accuracy"]}),
                                        encoding="utf-8")
    assert tally(paired) == 0
    text = report(paired)
    assert "| set | answers | accuracy: total |\n|---|---|---|\n| claude | 2 | 8 |\n" in text
    assert "Judged equal" not in text


def test_pairs_write_the_items_to_mark_again(paired):
    (paired / "sheet.jsonl").write_text("".join(
        json.dumps({"item": item, "answers": {"A": "a", "B": "b"}}) + "\n"
        for item in ("s1", "s2", "s3")), encoding="utf-8")
    assert tally(paired, "--sheets", str(paired / "sheet.jsonl"),
                 "--again", str(paired / "again.jsonl")) == 0
    assert [json.loads(line)["item"] for line in (paired / "again.jsonl").read_text().splitlines()] \
        == ["s3"]


def test_a_file_whose_name_gives_no_item_is_malformed(paired):
    body = {k: v for k, v in PAIRS[0].items() if k != "item"}
    (paired / "other.json").write_text(json.dumps(body), encoding="utf-8")
    assert tally(paired, "--item-from-name", r"marks-0*([0-9]+)\.json", marks=("other.json",)) == 0
    assert f"- ?: it has no item ({paired / 'other.json'}, line 1)\n" in report(paired)


EARLIER_KEY = {"s1": {"A": "claude", "B": "miao"}, "s2": {"A": "miao", "B": "claude"},
               "s3": {"A": "miao", "B": "claude"}}
EARLIER = [{"item": "s1", "A": {}, "B": {}, "preferred": "A"},
           {"item": "s2", "A": {}, "B": {}, "preferred": "B"},
           {"item": "s3", "A": {}, "B": {}, "preferred": "B"}]
# The later marking with its third pair whole: the shared PAIRS leaves B out of it, so it is not counted.
WHOLE = PAIRS[:2] + [dict(PAIRS[2], B={"accuracy": 1, "errors": [], "usefulness": 1})]


@pytest.fixture
def earlier(paired):
    write_jsonl(paired / "marks.jsonl", WHOLE)
    (paired / "earlier-key.json").write_text(json.dumps(EARLIER_KEY), encoding="utf-8")
    write_jsonl(paired / "earlier.jsonl", EARLIER)
    return ("--earlier-key", str(paired / "earlier-key.json"), "--earlier-marks",
            str(paired / "earlier.jsonl"))


def test_pair_agreement_compares_what_was_preferred_through_each_markings_own_key(
        paired, earlier, capsys):
    assert tally(paired, *earlier) == 0
    text = report(paired)
    assert ("## Agreement with the earlier marking\n\n"
            "- Same preference both times: 1 of 3 items (33%).\n"
            "- s2: earlier claude, now equal\n"
            "- s3: earlier claude, now miao\n"
            "- claude: preferred both times 1, in the earlier only 2, in the later only 0\n"
            "- miao: preferred both times 0, in the earlier only 0, in the later only 1\n") in text
    assert "Not compared" not in text
    assert capsys.readouterr().out.endswith(f"tally written to {paired / 'tally.md'}\n")


def test_an_item_counted_in_only_one_marking_is_named_and_not_compared(paired, earlier):
    write_jsonl(paired / "earlier.jsonl", EARLIER[:2] + [dict(EARLIER[2], preferred="C")])
    assert tally(paired, *earlier) == 0
    text = report(paired)
    assert "- Same preference both times: 1 of 2 items (50%).\n" in text
    assert "- Not compared (counted in only one of the two markings): s3\n" in text


def test_two_markings_that_agree_throughout_agree_on_every_item(paired):
    (paired / "earlier-key.json").write_text(json.dumps(KEY), encoding="utf-8")
    write_jsonl(paired / "earlier.jsonl", WHOLE)
    write_jsonl(paired / "marks.jsonl", WHOLE)
    assert tally(paired, "--earlier-key", str(paired / "earlier-key.json"),
                 "--earlier-marks", str(paired / "earlier.jsonl")) == 0
    assert "- Same preference both times: 3 of 3 items (100%).\n" in report(paired)
    assert "earlier miao" not in report(paired) and "earlier claude" not in report(paired)


@pytest.mark.parametrize("which", [1, 3])
def test_one_of_the_two_earlier_options_alone_is_refused_with_pairs(paired, earlier, capsys,
                                                                    which):
    assert tally(paired, earlier[which - 1], earlier[which]) == 2
    assert capsys.readouterr().err == "mark: --earlier-key and --earlier-marks go together.\n"
    assert not (paired / "tally.md").exists()


def test_pair_agreement_needs_a_preferred_field_in_the_scheme(paired, earlier, capsys):
    (paired / "scheme.json").write_text(json.dumps({"pairs": True, "sums": ["accuracy"]}),
                                        encoding="utf-8")
    assert tally(paired, *earlier) == 2
    assert capsys.readouterr().err == (
        "mark: --earlier-key with --pairs compares what was preferred: give a \"preferred\" field "
        "in the scheme.\n")
    assert not (paired / "tally.md").exists()


def test_agreement_with_nothing_counted_in_both_markings_says_so_without_a_percentage(
        paired, earlier):
    write_jsonl(paired / "earlier.jsonl", [dict(row, preferred="C") for row in EARLIER])
    assert tally(paired, *earlier) == 0
    text = report(paired)
    assert "- Same preference both times: 0 of 0 items.\n" in text
    assert "- Not compared (counted in only one of the two markings): s1, s2, s3\n" in text


@pytest.mark.parametrize("change, why", [
    ({"accuracy": "5"}, "letter B's accuracy '5' is not a number"),
    ({"usefulness": None}, "letter B's usefulness None is not a number"),
    ({"errors": 2}, "letter B's errors 2 is not a list"),
])
@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_pair_with_a_field_that_cannot_be_counted_is_malformed(paired, change, why):
    write_jsonl(paired / "marks.jsonl", [dict(PAIRS[0], B=dict(PAIRS[0]["B"], **change)), PAIRS[1]])
    assert tally(paired) == 0
    assert "*1 pairs marked of 3 expected" in report(paired)
    assert f"- s1: {why} ({paired / 'marks.jsonl'}, line 1)\n" in report(paired)
    assert "| claude | 1 | 3 | 2.00 | 1 | 2 | 0 |\n" in report(paired)


@pytest.mark.parametrize("field", ["accuracy", "usefulness", "errors"])
@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_pair_without_a_field_the_scheme_names_is_malformed(paired, field):
    short = {k: v for k, v in PAIRS[0]["A"].items() if k != field}
    write_jsonl(paired / "marks.jsonl", [dict(PAIRS[0], A=short), PAIRS[1]])
    assert tally(paired) == 0
    assert f"- s1: letter A has no {field} ({paired / 'marks.jsonl'}, line 1)\n" in report(paired)
