"""Reading each measuring tool's output (PLAN.md, "exam measure"). Output in any other form is
Unreadable, and exam measure records it as such rather than guessing."""

import json
import re
from collections import Counter


class Unreadable(Exception):
    pass


def _json(text):
    try:
        return json.loads(text)
    except ValueError:
        raise Unreadable("not JSON") from None


def ruff_counts(text):
    findings = _json(text)
    if not isinstance(findings, list) or not all(
            isinstance(f, dict) and "code" in f for f in findings):
        raise Unreadable("ruff's JSON is not a list of findings with codes")
    counts = Counter(str(f["code"]) for f in findings)
    return {"total": len(findings), "by_rule": dict(sorted(counts.items()))}


def pylint_report(text):
    report = _json(text)
    try:
        messages = report["messages"]
        score = report["statistics"]["score"]
        counts = Counter(str(m["symbol"]) for m in messages)
    except (TypeError, KeyError):
        raise Unreadable("pylint's JSON has no messages and score") from None
    return {"score": score, "total": len(messages), "by_message": dict(sorted(counts.items()))}


_VULTURE = re.compile(r".*?:(\d+: .+ \(\d+% confidence\))")


# Its exit when it finds nothing, and when it does. 1 is a file it cannot read, 2 bad arguments (vulture 2.16, its utils.py).
VULTURE_ENDS = (0, 3)


def vulture_findings(text):
    found = [_VULTURE.fullmatch(line) for line in text.splitlines()]
    if not all(found):
        raise Unreadable("a line of vulture's output is not a finding")
    return {"total": len(found), "findings": [match.group(1) for match in found]}


def _one_file(report, tool):
    if not isinstance(report, dict) or len(report) != 1:
        raise Unreadable(f"{tool}'s JSON is not one file's results")
    return next(iter(report.values()))


def radon_cc(text):
    report = _json(text)
    # A program with no function or class gives {}, not the file with an empty list.
    blocks = [] if report == {} else _one_file(report, "radon cc")
    try:
        complexities = [block["complexity"] for block in blocks]
        worse = []
        for block in blocks:
            if block["rank"] not in ("A", "B"):
                name = block["name"]
                if block.get("classname") and block["type"] == "method":
                    name = f"{block['classname']}.{name}"
                worse.append(f"{name} ({block['rank']}, {block['complexity']})")
    except (TypeError, KeyError):
        raise Unreadable("radon cc's blocks have no complexity and rank") from None
    average = sum(complexities) / len(complexities) if complexities else None
    return {"average": average, "blocks": len(complexities), "c_or_worse": worse}


def radon_raw(text):
    counts = _one_file(_json(text), "radon raw")
    if not isinstance(counts, dict):
        raise Unreadable("radon raw's result is not a set of counts")
    return counts


def _percent(part, whole):
    return round(100.0 * part / whole, 1) if whole else None


def coverage_totals(text):
    try:
        totals = _json(text)["totals"]
        lines, covered = totals["num_statements"], totals["covered_lines"]
        branches, covered_branches = totals["num_branches"], totals["covered_branches"]
    except (TypeError, KeyError):
        raise Unreadable("coverage's JSON has no totals for lines and branches") from None
    return {"lines_covered": covered, "lines": lines, "lines_percent": _percent(covered, lines),
            "branches_covered": covered_branches, "branches": branches,
            "branches_percent": _percent(covered_branches, branches)}


def help_summary(exit_code, text):
    lines = text.splitlines()
    return {"exit": exit_code, "lines": len(lines), "first_line": lines[0] if lines else ""}
