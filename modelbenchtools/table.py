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
    hung = f" ({faults['hung']} hung)" if faults.get("hung") else ""
    return f"{faults['caught']}/{faults['plantable']}{hung}"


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
    """The name of each kind's latest result folder in results/LETTER: {"run": "...", ...}."""
    found = {}
    for name in os.listdir(folder):
        match = _RESULT.fullmatch(name)
        if match and os.path.isfile(os.path.join(folder, name, "summary.json")):
            kind = KINDS[match.group(1) or ""]
            order = (match.group(2), int(match.group(3) or 1))
            if kind not in found or order > found[kind][0]:
                found[kind] = (order, name)
    return {kind: name for kind, (_order, name) in found.items()}


def _cells(folder, names):
    """A column's cells, made from the result folders named."""
    summaries = {}
    for kind, name in names.items():
        with open(os.path.join(folder, name, "summary.json"), encoding="utf-8") as handle:
            summaries[kind] = json.load(handle)
    return [pick(summaries["run"], summaries["faults"], summaries["measure"])
            for _label, pick in ROWS]


def _write(path, text):
    temporary = path + ".new"
    with open(temporary, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(temporary, path)


_BAR = re.compile(r"(?<!\\)\|")
JUDGEMENTS = ("safe", "code quality", "writing about the code", "diary")


def _split(line):
    """A table line's cells, split only on unescaped bars, each as written between them."""
    return [cell[1:-1] if cell.startswith(" ") and cell.endswith(" ") else cell.strip()
            for cell in _BAR.split(line)[1:-1]]


def _check(results, letters, lines, sources):
    """Every figure of every letter in the table, against the results its column came from."""
    unrecorded = [letter for letter in letters if letter not in sources]
    if unrecorded:
        raise ExamError(f"there is no record of which results the columns {', '.join(unrecorded)} "
                        f"came from (results/marks-sources.json), so their figures cannot be "
                        "checked; move results/marks.md aside and run exam table again.", 2)
    rows = [_split(line) for line in lines[2:]]
    differences = []
    for column, letter in enumerate(letters, start=1):
        folder = os.path.join(results, letter)
        for name in sources[letter].values():
            if not os.path.isfile(os.path.join(folder, name, "summary.json")):
                raise ExamError(f"{letter}'s column came from results/{letter}/{name}, which is "
                                "missing; put it back, or move results/marks.md aside and run "
                                "exam table again.", 2)
        expected = _cells(folder, sources[letter])
        for (label, _pick), row, want in zip(ROWS, rows, expected):
            if label in JUDGEMENTS:
                continue
            have = row[column] if column < len(row) else ""
            if have != _cell(want)[1:-2]:
                differences.append(f"{letter}, {label}: the table says {have}, the raw results "
                                   f"give {want}")
    return differences


def _read_table(path):
    """The letters already in the table, and its lines; refuses a table changed by hand."""
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    header = [cell.strip() for cell in _split(lines[0])] if lines else []
    labels = [_split(line)[0].strip() if _split(line) else "" for line in lines[2:]]
    if (len(lines) != 2 + len(ROWS) or not header or header[0] != ""
            or labels != [label for label, _ in ROWS]):
        raise ExamError(f"the rows of {path} were changed by hand, so new columns cannot be "
                        "added safely; put them back as exam wrote them, or move the file aside.",
                        2)
    return header[1:], lines


def table(test_folder, check=False):
    results = os.path.join(test_folder, "results")
    path = os.path.join(results, "marks.md")
    sources_path = os.path.join(results, "marks-sources.json")
    letters, lines = _read_table(path) if os.path.exists(path) else ([], [])
    sources = {}
    if os.path.exists(sources_path):
        with open(sources_path, encoding="utf-8") as handle:
            sources = json.load(handle)
    differences = _check(results, letters, lines, sources)
    if differences:
        raise ExamError(f"{path} differs from the raw results its columns came from, so nothing "
                        "was written; put these back as exam wrote them:\n  "
                        + "\n  ".join(differences), 2)
    found = sorted(name for name in os.listdir(results)
                   if _LETTER.fullmatch(name)) if os.path.isdir(results) else []
    if check:
        if not letters:
            print(f"no table yet at {path}: nothing to check")
        else:
            print(f"every figure of {', '.join(letters)} matches its raw results")
        for letter in found:
            if letter not in letters:
                print(f"{letter} is not in the table yet")
        return 0
    adding = []
    for letter in found:
        if letter in letters:
            continue
        latest = _latest(os.path.join(results, letter))
        lacking = [kind for kind in ("run", "faults", "measure") if kind not in latest]
        if lacking:
            print(f"{letter} not added yet: no {' or '.join(lacking)} results")
            continue
        adding.append((letter, latest, _cells(os.path.join(results, letter), latest)))
    if not adding:
        print(f"nothing to add; {path} unchanged")
        return 0
    if not lines:
        lines = ["|  |", "|---|"] + [f"| {label} |" for label, _ in ROWS]
    lines[0] += "".join(_cell(letter) for letter, _, _ in adding)
    lines[1] += "---|" * len(adding)
    for row in range(len(ROWS)):
        lines[2 + row] += "".join(_cell(cells[row]) for _, _, cells in adding)
    for letter, names, _ in adding:
        sources[letter] = {kind: names[kind] for kind in ("run", "faults", "measure")}
    _write(sources_path, json.dumps(sources, indent=1, sort_keys=True) + "\n")
    _write(path, "\n".join(lines) + "\n")
    print(f"added {', '.join(letter for letter, _, _ in adding)} to {path}")
    sys.stdout.flush()
    return 0
