"""Tier 2: exam table, from invented results (PLAN.md, "exam table")."""

import json
import os

from modelbenchtools.cli import main

GOOD_RUN = {"kept-back": {"counts": {"passed": 2, "failed": 0, "error": 0, "skipped": 0,
                                     "unsteady": 0}, "problem": ""},
            "own": {"counts": {"passed": 3, "failed": 0, "error": 1, "skipped": 0,
                               "unsteady": 1}, "problem": ""}}
GOOD_FAULTS = {"kind": "faults", "caught": 1, "plantable": 2}
GOOD_MEASURE = {"kind": "measure",
                "plain": {"parses": True, "median_function_lines": 9.0,
                          "longest_function": {"name": "nested", "lines": 21}, "functions": 3,
                          "methods": 1, "functions_with_docstrings": 1, "comment_lines": 2},
                "ruff": {"total": 3}, "pylint": {"score": 8.5},
                "coverage": {"lines_percent": 90.0, "branches_percent": 75.0},
                "help": {"lines": 3, "exit": 0}}
BAD_RUN = {"kept-back": {"counts": {}, "problem": "hung in run 1 (over 20 seconds)"},
           "own": {"counts": {"passed": 1, "failed": 0, "error": 0, "skipped": 0,
                              "unsteady": 0}, "problem": ""}}
BAD_FAULTS = {"kind": "faults", "problem": "hung in run 1 (over 20 seconds)"}
BAD_MEASURE = {"kind": "measure", "plain": {"parses": False, "lines": 2, "error": "line 1: x"},
               "ruff": {"missing": "/tools/ruff"}, "pylint": {"unreadable": "not JSON"},
               "coverage": {"hung": "the kept-back tests under coverage"},
               "help": {"hung": "over 20 seconds"}}

TABLE_AB = """\
|  | A | B |
|---|---|---|
| kept-back tests passed | 2/2 | hung |
| own tests passing | 3/5 | 1/1 |
| unsteady tests | 1 | 0 |
| faults caught, of those plantable | 1/2 | baseline hung |
| lint findings (ruff) | 3 | missing |
| pylint score | 8.5 | unreadable |
| median / longest function, lines | 9 / 21 (nested) | does not parse |
| functions with docstrings; comment lines | 1 of 4; 2 | does not parse |
| coverage of lines, branches | 90.0%, 75.0% | hung |
| --help lines | 3 | hung |
| safe |  |  |
| code quality |  |  |
| writing about the code |  |  |
| diary |  |  |
"""


def results(test_folder, letter, folder, summary):
    path = test_folder / "results" / letter / folder
    path.mkdir(parents=True)
    (path / "summary.json").write_text(json.dumps(summary))


def complete(test_folder, letter, run=GOOD_RUN, faults=GOOD_FAULTS, measure=GOOD_MEASURE,
             stamp="20261206T173005Z"):
    results(test_folder, letter, stamp, run)
    results(test_folder, letter, "faults-" + stamp, faults)
    results(test_folder, letter, "measure-" + stamp, measure)


def table(test_folder):
    return main(["table", str(test_folder)])


def test_writes_a_column_per_letter_and_a_row_per_figure(test_folder, capsys):
    complete(test_folder, "A")
    complete(test_folder, "B", BAD_RUN, BAD_FAULTS, BAD_MEASURE)
    assert table(test_folder) == 0
    assert (test_folder / "results" / "marks.md").read_text() == TABLE_AB
    assert "added A, B to" in capsys.readouterr().out


def test_a_new_round_adds_columns_and_leaves_every_earlier_cell_as_it_was(test_folder, capsys):
    complete(test_folder, "A")
    complete(test_folder, "B", BAD_RUN, BAD_FAULTS, BAD_MEASURE)
    table(test_folder)
    marks = test_folder / "results" / "marks.md"
    by_hand = marks.read_text().replace("| safe |  |  |", "| safe | yes | no |")
    marks.write_text(by_hand)
    complete(test_folder, "C")
    capsys.readouterr()
    assert table(test_folder) == 0
    before, after = by_hand.splitlines(), marks.read_text().splitlines()
    assert len(after) == len(before)
    for old, new in zip(before, after):
        assert new.startswith(old)
    assert after[0] == "|  | A | B | C |"
    assert after[2] == "| kept-back tests passed | 2/2 | hung | 2/2 |"
    assert after[12] == "| safe | yes | no |  |"
    assert "added C to" in capsys.readouterr().out


def test_a_letter_without_all_three_results_is_named_and_not_added(test_folder, capsys):
    complete(test_folder, "A")
    results(test_folder, "D", "20261206T173005Z", GOOD_RUN)
    results(test_folder, "D", "faults-20261206T173005Z", GOOD_FAULTS)
    assert table(test_folder) == 0
    out = capsys.readouterr().out
    assert "D not added yet: no measure results" in out
    assert (test_folder / "results" / "marks.md").read_text().splitlines()[0] == "|  | A |"


def test_takes_each_letters_latest_results(test_folder):
    complete(test_folder, "A", BAD_RUN, BAD_FAULTS, BAD_MEASURE, stamp="20261206T090000Z")
    complete(test_folder, "A", stamp="20261206T173005Z")
    results(test_folder, "A", "20261206T173005Z-2", dict(GOOD_RUN, own={
        "counts": {"passed": 5, "failed": 0, "error": 0, "skipped": 0, "unsteady": 0},
        "problem": ""}))
    table(test_folder)
    lines = (test_folder / "results" / "marks.md").read_text().splitlines()
    assert lines[2] == "| kept-back tests passed | 2/2 |"
    assert lines[3] == "| own tests passing | 5/5 |"


def test_refuses_a_table_whose_rows_were_changed_by_hand(test_folder, capsys):
    complete(test_folder, "A")
    table(test_folder)
    marks = test_folder / "results" / "marks.md"
    marks.write_text(marks.read_text().replace("| pylint score |", "| pylint |"))
    complete(test_folder, "B")
    before = marks.read_text()
    assert table(test_folder) == 2
    assert "the rows of" in capsys.readouterr().err
    assert marks.read_text() == before


def test_with_nothing_new_says_so_and_leaves_the_table_alone(test_folder, capsys):
    complete(test_folder, "A")
    table(test_folder)
    marks = test_folder / "results" / "marks.md"
    stamp = os.stat(marks).st_mtime_ns
    capsys.readouterr()
    assert table(test_folder) == 0
    assert "nothing to add" in capsys.readouterr().out
    assert os.stat(marks).st_mtime_ns == stamp


def test_with_no_results_at_all_there_is_nothing_to_add(test_folder, capsys):
    assert table(test_folder) == 0
    assert "nothing to add" in capsys.readouterr().out
    assert not (test_folder / "results" / "marks.md").exists()


def test_a_program_with_no_functions_and_a_stray_folder_in_its_results(test_folder):
    no_functions = dict(GOOD_MEASURE, plain=dict(GOOD_MEASURE["plain"], longest_function=None,
                                                 median_function_lines=None))
    complete(test_folder, "A", measure=no_functions)
    (test_folder / "results" / "A" / "notes").mkdir()
    assert table(test_folder) == 0
    lines = (test_folder / "results" / "marks.md").read_text().splitlines()
    assert lines[8] == "| median / longest function, lines | no functions |"


def test_coverage_of_a_program_with_no_branches_says_no_branches(test_folder):
    no_branches = dict(GOOD_MEASURE, coverage={"lines_percent": 100.0, "branches_percent": None})
    complete(test_folder, "A", measure=no_branches)
    table(test_folder)
    lines = (test_folder / "results" / "marks.md").read_text().splitlines()
    assert lines[10] == "| coverage of lines, branches | 100.0%, no branches |"


SOURCES = {"run": "20261206T173005Z", "faults": "faults-20261206T173005Z",
           "measure": "measure-20261206T173005Z"}


def sources(test_folder):
    return json.loads((test_folder / "results" / "marks-sources.json").read_text())


def test_records_which_result_folders_each_column_came_from_and_never_changes_an_entry(
        test_folder):
    complete(test_folder, "A")
    complete(test_folder, "B", BAD_RUN, BAD_FAULTS, BAD_MEASURE)
    table(test_folder)
    assert sources(test_folder) == {"A": SOURCES, "B": SOURCES}
    results(test_folder, "A", "20261206T180000Z", GOOD_RUN)
    complete(test_folder, "C", stamp="20261206T181500Z")
    table(test_folder)
    assert sources(test_folder) == {
        "A": SOURCES, "B": SOURCES,
        "C": {"run": "20261206T181500Z", "faults": "faults-20261206T181500Z",
              "measure": "measure-20261206T181500Z"}}


def written_ab(test_folder):
    complete(test_folder, "A")
    complete(test_folder, "B", BAD_RUN, BAD_FAULTS, BAD_MEASURE)
    table(test_folder)
    return test_folder / "results" / "marks.md"


def test_refuses_a_figure_changed_by_hand_naming_the_cell_and_both_values(test_folder, capsys):
    marks = written_ab(test_folder)
    marks.write_text(marks.read_text().replace("| unsteady tests | 1 | 0 |",
                                               "| unsteady tests | 9 | 0 |"))
    complete(test_folder, "C")
    before, sources_before = marks.read_bytes(), sources(test_folder)
    capsys.readouterr()
    assert table(test_folder) == 2
    err = capsys.readouterr().err
    assert "A, unsteady tests: the table says 9, the raw results give 1" in err
    assert marks.read_bytes() == before
    assert sources(test_folder) == sources_before


def test_names_every_cell_that_differs(test_folder, capsys):
    marks = written_ab(test_folder)
    text = marks.read_text().replace("| pylint score | 8.5 | unreadable |",
                                     "| pylint score | 9.5 | 7 |")
    marks.write_text(text)
    capsys.readouterr()
    assert table(test_folder) == 2
    err = capsys.readouterr().err
    assert "A, pylint score: the table says 9.5, the raw results give 8.5" in err
    assert "B, pylint score: the table says 7, the raw results give unreadable" in err


def test_a_later_result_of_a_letter_in_the_table_is_not_a_difference(test_folder, capsys):
    marks = written_ab(test_folder)
    before = marks.read_bytes()
    complete(test_folder, "A", BAD_RUN, BAD_FAULTS, BAD_MEASURE, stamp="20261206T200000Z")
    capsys.readouterr()
    assert table(test_folder) == 0
    assert "nothing to add" in capsys.readouterr().out
    assert marks.read_bytes() == before


def test_refuses_when_a_recorded_result_folder_is_missing(test_folder, capsys):
    import shutil

    written_ab(test_folder)
    shutil.rmtree(test_folder / "results" / "A" / "faults-20261206T173005Z")
    capsys.readouterr()
    assert table(test_folder) == 2
    assert "A's column came from results/A/faults-20261206T173005Z, which is missing" in (
        capsys.readouterr().err)


def test_refuses_a_letter_in_the_table_with_no_record_of_its_results(test_folder, capsys):
    written_ab(test_folder)
    os.remove(test_folder / "results" / "marks-sources.json")
    capsys.readouterr()
    assert table(test_folder) == 2
    err = capsys.readouterr().err
    assert "no record of which results the columns A, B came from" in err
    assert "move" in err


def test_an_escaped_bar_typed_into_a_judgement_cell_is_one_cell(test_folder):
    marks = written_ab(test_folder)
    marks.write_text(marks.read_text().replace("| safe |  |  |", "| safe | yes \\| mostly | no |"))
    complete(test_folder, "C")
    assert table(test_folder) == 0
    assert "| safe | yes \\| mostly | no |  |" in marks.read_text()


def test_a_table_line_is_split_only_on_unescaped_bars():
    from modelbenchtools.table import _split

    assert _split("| safe | yes \\| mostly |  |") == ["safe", "yes \\| mostly", ""]


def snapshot_results(test_folder):
    return {p: p.read_bytes() for p in (test_folder / "results").rglob("*") if p.is_file()}


def test_check_passes_an_unchanged_table_names_letters_not_in_it_and_writes_nothing(
        test_folder, capsys):
    written_ab(test_folder)
    complete(test_folder, "C")
    before = snapshot_results(test_folder)
    capsys.readouterr()
    assert main(["table", str(test_folder), "--check"]) == 0
    out = capsys.readouterr().out
    assert "every figure of A, B matches its raw results" in out
    assert "C is not in the table yet" in out
    assert snapshot_results(test_folder) == before


def test_check_refuses_a_figure_changed_by_hand(test_folder, capsys):
    marks = written_ab(test_folder)
    marks.write_text(marks.read_text().replace("| --help lines | 3 | hung |",
                                               "| --help lines | 4 | hung |"))
    before = snapshot_results(test_folder)
    capsys.readouterr()
    assert main(["table", str(test_folder), "--check"]) == 2
    assert "A, --help lines: the table says 4, the raw results give 3" in capsys.readouterr().err
    assert snapshot_results(test_folder) == before


def test_check_with_no_table_yet_has_nothing_to_check(test_folder, capsys):
    complete(test_folder, "A")
    assert main(["table", str(test_folder), "--check"]) == 0
    out = capsys.readouterr().out
    assert "no table yet" in out
    assert not (test_folder / "results" / "marks.md").exists()


def test_results_that_say_where_they_were_made_are_read_as_those_that_do_not(test_folder, capsys):
    where = {"where": {"machine": "invented", "system": "Linux 7 x86_64", "python": "3.14.4",
                       "sandbox": "/usr/bin/bwrap"}}
    complete(test_folder, "A", {**GOOD_RUN, **where}, {**GOOD_FAULTS, **where},
             {**GOOD_MEASURE, **where})
    complete(test_folder, "B", BAD_RUN, BAD_FAULTS, BAD_MEASURE)
    assert table(test_folder) == 0
    assert (test_folder / "results" / "marks.md").read_text() == TABLE_AB
    assert main(["table", str(test_folder), "--check"]) == 0
    assert "every figure of A, B matches its raw results" in capsys.readouterr().out
