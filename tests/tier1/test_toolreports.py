"""Tier 1: reading each measuring tool's output (PLAN.md, "exam measure"). ruff's and coverage's
forms were checked against the real programs; pylint's, vulture's and radon's are beliefs until
they are installed (open question 9)."""

import json

import pytest

from modelbenchtools.toolreports import (
    Unreadable,
    coverage_totals,
    help_summary,
    pylint_report,
    radon_cc,
    radon_raw,
    ruff_counts,
    vulture_findings,
)


def test_counts_ruff_findings_per_rule():
    findings = [{"code": "F401"}, {"code": "ARG001"}, {"code": "F401"}]
    assert ruff_counts(json.dumps(findings)) == {"total": 3, "by_rule": {"ARG001": 1, "F401": 2}}


def test_counts_no_ruff_findings():
    assert ruff_counts("[]") == {"total": 0, "by_rule": {}}


def test_reads_pylints_score_and_counts_per_message():
    report = {"messages": [{"symbol": "unused-import"}, {"symbol": "too-many-branches"},
                           {"symbol": "unused-import"}],
              "statistics": {"score": 7.25}}
    assert pylint_report(json.dumps(report)) == {
        "score": 7.25, "total": 3,
        "by_message": {"too-many-branches": 1, "unused-import": 2}}


def test_reads_vultures_findings_without_the_file_name():
    text = ("/scratch/greet.py:3: unused import 'os' (90% confidence)\n"
            "/scratch/greet.py:12: unused function 'helper' (60% confidence)\n")
    assert vulture_findings(text) == {
        "total": 2,
        "findings": ["3: unused import 'os' (90% confidence)",
                     "12: unused function 'helper' (60% confidence)"]}


def test_reads_radons_complexity_average_and_blocks_graded_c_or_worse():
    blocks = {"/scratch/greet.py": [
        {"type": "function", "name": "main", "complexity": 12, "rank": "C"},
        {"type": "function", "name": "small", "complexity": 2, "rank": "A"},
        {"type": "method", "name": "run", "classname": "Job", "complexity": 25, "rank": "D"},
        {"type": "class", "name": "Job", "complexity": 13, "rank": "C"}]}
    assert radon_cc(json.dumps(blocks)) == {
        "average": 13.0, "blocks": 4,
        "c_or_worse": ["main (C, 12)", "Job.run (D, 25)", "Job (C, 13)"]}


def test_radon_on_a_program_with_no_blocks_has_no_average():
    assert radon_cc(json.dumps({"/scratch/greet.py": []})) == {
        "average": None, "blocks": 0, "c_or_worse": []}


def test_radon_says_an_empty_object_of_a_program_with_no_function_or_class():
    # As radon 6.0.1 cc -j prints it, seen on a Linux server, 24 December 2026.
    assert radon_cc("{}\n") == {"average": None, "blocks": 0, "c_or_worse": []}


def test_reads_radons_raw_counts():
    raw = {"/scratch/greet.py": {"loc": 40, "lloc": 30, "sloc": 32, "comments": 4, "multi": 2,
                                 "blank": 6, "single_comments": 3}}
    assert radon_raw(json.dumps(raw)) == raw["/scratch/greet.py"]


def test_reads_coverages_lines_and_branches():
    report = {"totals": {"covered_lines": 45, "num_statements": 50, "percent_covered": 86.4,
                         "covered_branches": 15, "num_branches": 20}}
    assert coverage_totals(json.dumps(report)) == {
        "lines_covered": 45, "lines": 50, "lines_percent": 90.0,
        "branches_covered": 15, "branches": 20, "branches_percent": 75.0}


def test_coverage_with_no_branches_has_no_branch_percent():
    report = {"totals": {"covered_lines": 2, "num_statements": 2, "covered_branches": 0,
                         "num_branches": 0}}
    assert coverage_totals(json.dumps(report))["branches_percent"] is None


def test_sums_up_help_output():
    assert help_summary(0, "usage: greet [NAME]\n\nSay hello.\n") == {
        "exit": 0, "lines": 3, "first_line": "usage: greet [NAME]"}
    assert help_summary(2, "") == {"exit": 2, "lines": 0, "first_line": ""}


@pytest.mark.parametrize("reader, text", [
    (ruff_counts, "not json"), (ruff_counts, '{"a": 1}'), (ruff_counts, '[{"rule": "x"}]'),
    (pylint_report, "[]"), (pylint_report, '{"messages": []}'),
    (radon_cc, "[]"), (radon_raw, '{"a": 1, "b": 2}'), (coverage_totals, '{"totals": {}}'),
    (radon_cc, '{"f.py": [{"name": "x"}]}'), (radon_raw, '{"f.py": [1]}'),
    pytest.param(vulture_findings, "greet.py:3: unused import 'os' (90% confidence)\nTraceback", marks=pytest.mark.xfail(strict=True, reason="waiting for the code")),
])
def test_output_in_another_form_is_unreadable(reader, text):
    with pytest.raises(Unreadable):
        reader(text)
