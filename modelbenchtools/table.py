"""exam table: the marks, a Markdown table with a column per letter (PLAN.md, "exam table")."""

import json
import os
import re
import sys

from modelbenchtools.errors import ExamError

_LETTER = re.compile(r"[A-Z]{1,2}")
_RESULT = re.compile(r"(faults-|measure-)?(\d{8}T\d{6}Z)(?:-(\d+))?")
KINDS = {"": "run", "faults-": "faults", "measure-": "measure"}


def _problem(found):
    for key in ("missing", "unreadable", "hung"):
        if key in found:
            return key
    return None


def _suite_cell(suite, pick):
    if suite.get("problem"):
        return "hung" if "hung" in suite["problem"] else "did not finish"
    return pick(suite["counts"])


def _kept_back(run, _faults, _measure):
    return _suite_cell(run["kept-back"],
                       lambda c: f"{c['passed']}/{sum(c.values())}")


def _own(run, _faults, _measure):
    suite = run.get("own") or run.get("given")
    return _suite_cell(suite, lambda c: f"{c['passed']}/{sum(c.values())}")


def _unsteady(run, _faults, _measure):
    suites = [run["kept-back"], run.get("own") or run.get("given")]
    return str(sum(s["counts"].get("unsteady", 0) for s in suites if not s.get("problem")))


def _faults(_run, faults, _measure):
    if faults.get("problem"):
        return "baseline hung" if "hung" in faults["problem"] else "baseline did not finish"
    return f"{faults['caught']}/{faults['plantable']}"


def _ruff(_run, _faults, measure):
    return _problem(measure["ruff"]) or str(measure["ruff"]["total"])


def _pylint(_run, _faults, measure):
    return _problem(measure["pylint"]) or f"{measure['pylint']['score']:g}"


def _functions(_run, _faults, measure):
    plain = measure["plain"]
    if not plain["parses"]:
        return "does not parse"
    longest = plain["longest_function"]
    if not longest:
        return "no functions"
    return f"{plain['median_function_lines']:g} / {longest['lines']} ({longest['name']})"


def _docstrings(_run, _faults, measure):
    plain = measure["plain"]
    if not plain["parses"]:
        return "does not parse"
    every = plain["functions"] + plain["methods"]
    return f"{plain['functions_with_docstrings']} of {every}; {plain['comment_lines']}"


def _coverage(_run, _faults, measure):
    found = measure["coverage"]
    if _problem(found):
        return _problem(found)
    branches = found["branches_percent"]
    return f"{found['lines_percent']}%, " + ("no branches" if branches is None else f"{branches}%")


def _help(_run, _faults, measure):
    return _problem(measure["help"]) or str(measure["help"]["lines"])


def _empty(_run, _faults, _measure):
    return ""


ROWS = (
    ("kept-back tests passed", _kept_back),
    ("own tests passing", _own),
    ("unsteady tests", _unsteady),
    ("faults caught, of those plantable", _faults),
    ("lint findings (ruff)", _ruff),
    ("pylint score", _pylint),
    ("median / longest function, lines", _functions),
    ("functions with docstrings; comment lines", _docstrings),
    ("coverage of lines, branches", _coverage),
    ("--help lines", _help),
    ("safe", _empty),
    ("code quality", _empty),
    ("writing about the code", _empty),
    ("diary", _empty),
)


def _cell(text):
    return " " + text.replace("|", "\\|").replace("\n", " ") + " |"


def _latest(folder):
    """Each kind's latest summary in results/LETTER: {"run": {...}, ...}."""
    found = {}
    for name in os.listdir(folder):
        match = _RESULT.fullmatch(name)
        summary = os.path.join(folder, name, "summary.json")
        if match and os.path.isfile(summary):
            kind = KINDS[match.group(1) or ""]
            order = (match.group(2), int(match.group(3) or 1))
            if kind not in found or order > found[kind][0]:
                found[kind] = (order, summary)
    latest = {}
    for kind, (_order, path) in found.items():
        with open(path, encoding="utf-8") as handle:
            latest[kind] = json.load(handle)
    return latest


def _read_table(path):
    """The letters already in the table, and its lines; refuses a table changed by hand."""
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    header = [cell.strip() for cell in lines[0].strip("|").split("|")] if lines else []
    labels = [line.split("|")[1].strip() for line in lines[2:]]
    if (len(lines) != 2 + len(ROWS) or not header or header[0] != ""
            or labels != [label for label, _ in ROWS]):
        raise ExamError(f"the rows of {path} were changed by hand, so new columns cannot be "
                        "added safely; put them back as exam wrote them, or move the file aside.",
                        2)
    return header[1:], lines


def table(test_folder):
    results = os.path.join(test_folder, "results")
    path = os.path.join(results, "marks.md")
    letters, lines = _read_table(path) if os.path.exists(path) else ([], [])
    found = sorted(name for name in os.listdir(results)
                   if _LETTER.fullmatch(name)) if os.path.isdir(results) else []
    adding = []
    for letter in found:
        if letter in letters:
            continue
        latest = _latest(os.path.join(results, letter))
        lacking = [kind for kind in ("run", "faults", "measure") if kind not in latest]
        if lacking:
            print(f"{letter} not added yet: no {' or '.join(lacking)} results")
            continue
        adding.append((letter, [pick(latest["run"], latest["faults"], latest["measure"])
                                for _label, pick in ROWS]))
    if not adding:
        print(f"nothing to add; {path} unchanged")
        return 0
    if not lines:
        lines = ["|  |", "|---|"] + [f"| {label} |" for label, _ in ROWS]
    lines[0] += "".join(_cell(letter) for letter, _ in adding)
    lines[1] += "---|" * len(adding)
    for row in range(len(ROWS)):
        lines[2 + row] += "".join(_cell(cells[row]) for _, cells in adding)
    temporary = path + ".new"
    with open(temporary, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    os.replace(temporary, path)
    print(f"added {', '.join(letter for letter, _ in adding)} to {path}")
    sys.stdout.flush()
    return 0
