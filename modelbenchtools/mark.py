"""mark: blind marking of answers: sheets, a headless marker, and the tally (PLAN.md, "mark").
Every mark is counted against what was expected; nothing malformed, doubled or missing is filled in."""

import argparse
import collections
import json
import os
import re
import sys


class MarkError(Exception):
    """A plain message, and the exit code to leave with."""

    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def _parser():
    parser = argparse.ArgumentParser(prog="mark", description="Blind marking of answers: make "
                                     "lettered sheets, run a headless marker, tally the marks.")
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="VERB")
    tally = verbs.add_parser("tally", help="unblind the marks and count them for each set")
    tally.add_argument("--key", metavar="FILE", required=True, help="{item: {letter: set}}")
    tally.add_argument("--marks", metavar="FILE", nargs="+", required=True,
                       help="the markers' JSON lines")
    tally.add_argument("--scheme", metavar="FILE", required=True,
                       help='{"mark": FIELD, "values": [...], "lists": [...], "means": [...]}')
    tally.add_argument("--out", metavar="FILE", required=True, help="a new Markdown file")
    tally.add_argument("--sheets", metavar="FILE", nargs="+", help="the sheets marked")
    tally.add_argument("--again", metavar="FILE",
                       help="a new sheet of the items to mark again (needs --sheets)")
    tally.add_argument("--items", metavar="FILE", help="JSON lines of items, for --by")
    tally.add_argument("--by", metavar="FIELD", help="tally by this field of each item too")
    tally.add_argument("--group-pattern", metavar="REGEX",
                       help="tally by the first group of this pattern on each item too")
    tally.add_argument("--item-prefix", metavar="TEXT", default="",
                       help="put before each mark's item to find it in the key")
    tally.add_argument("--earlier-key", metavar="FILE", help="the key of an earlier marking")
    tally.add_argument("--earlier-marks", metavar="FILE", nargs="+",
                       help="the earlier marking's marks, for the agreement")
    return parser


def _read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        raise MarkError(f"cannot read {path}: it is not there.", 2) from None


def _json(path):
    try:
        return json.loads(_read(path))
    except ValueError:
        raise MarkError(f"{path} is not JSON; give a JSON file.", 4) from None


def _jsonl(path):
    """(line number, value) for each line that is not blank."""
    found = []
    for number, line in enumerate(_read(path).splitlines(), start=1):
        if not line.strip():
            continue
        try:
            found.append((number, json.loads(line)))
        except ValueError:
            raise MarkError(f"{path}, line {number}, is not JSON; give JSON lines.", 4) from None
    return found


def _key(path):
    key = _json(path)
    if not (isinstance(key, dict) and all(
            isinstance(letters, dict) and all(isinstance(s, str) for s in letters.values())
            for letters in key.values())):
        raise MarkError(f"{path} is not a key: give a JSON object from each item to its letters' "
                        "sets.", 4)
    return key


def _scheme(path):
    scheme = _json(path)
    names = ("values", "lists", "means")
    if not (isinstance(scheme, dict) and isinstance(scheme.get("mark"), str)
            and isinstance(scheme.get("values"), list)
            and all(isinstance(scheme.get(n, []), list)
                    and all(isinstance(v, str) for v in scheme.get(n, [])) for n in names)):
        raise MarkError(f"{path} is not a scheme: give a JSON object with \"mark\" (the field) and "
                        "\"values\" (the marks allowed), and optionally \"lists\" and \"means\".", 4)
    return scheme


def _entries(value):
    if isinstance(value, list):
        return len(value)
    if isinstance(value, str):
        return 1 if value.strip() else 0
    return 0


class _Tally:
    """The marks checked against the key: those counted, and those not, each with its reason."""

    def __init__(self, key, scheme, prefix):
        self.key, self.scheme, self.prefix = key, scheme, prefix
        self.sets = sorted({s for letters in key.values() for s in letters.values()})
        self.malformed, self.twice, self.rows = [], [], []

    def read(self, sources):
        candidates = collections.defaultdict(list)
        for path in sources:
            for number, mark in _jsonl(path):
                where = f"{path}, line {number}"
                why = self._why_malformed(mark)
                if why:
                    shown = mark if isinstance(mark, dict) else {}
                    self.malformed.append((shown.get("item", "?"), shown.get("letter", "?"), why,
                                           where))
                    continue
                candidates[(self.prefix + str(mark["item"]), mark["letter"])].append(mark)
        for (item, letter), marks in candidates.items():
            if len(marks) > 1:
                self.twice.append((item, letter, [m[self.scheme["mark"]] for m in marks]))
            else:
                self.rows.append(dict(marks[0], _item=item, _set=self.key[item][letter]))
        doubled = {(item, letter) for item, letter, _ in self.twice}
        counted = {(row["_item"], row["letter"]) for row in self.rows}
        self.missing = [(item, letter) for item, letters in self.key.items() for letter in letters
                        if (item, letter) not in counted and (item, letter) not in doubled]

    def _why_malformed(self, mark):
        if not isinstance(mark, dict):
            return "it is not a JSON object"
        if "item" not in mark or "letter" not in mark:
            return "it has no item and letter"
        item = self.prefix + str(mark["item"])
        if item not in self.key:
            return f"the key has no item {mark['item']}"
        if mark["letter"] not in self.key[item]:
            return f"the key's item {mark['item']} has no letter {mark['letter']}"
        value = mark.get(self.scheme["mark"])
        if value not in self.scheme["values"]:
            return (f"the mark {value!r} is not one of {', '.join(self.scheme['values'])}")
        return None

    def table(self, rows):
        s = self.scheme
        heads = ["set", "answers", *s["values"]]
        for field in s.get("lists", []):
            heads += [f"{field}: answers with any", f"{field}: in all"]
        heads += [f"{field}: mean" for field in s.get("means", [])]
        lines = ["| " + " | ".join(heads) + " |", "|" + "---|" * len(heads)]
        for name in self.sets:
            mine = [row for row in rows if row["_set"] == name]
            counts = collections.Counter(row[s["mark"]] for row in mine)
            cells = [name, str(len(mine)), *[str(counts[value]) for value in s["values"]]]
            for field in s.get("lists", []):
                entries = [_entries(row.get(field)) for row in mine]
                cells += [str(sum(1 for n in entries if n)), str(sum(entries))]
            for field in s.get("means", []):
                numbers = [row[field] for row in mine if isinstance(row.get(field), (int, float))
                           and not isinstance(row.get(field), bool)]
                cells.append(f"{sum(numbers) / len(numbers):.2f}" if numbers else "-")
            lines.append("| " + " | ".join(cells) + " |")
        return "\n".join(lines) + "\n"

    def shown(self, item):
        return item.removeprefix(self.prefix)


def _agreement(tally, earlier_key_path, earlier_paths):
    earlier = _Tally(_key(earlier_key_path), tally.scheme, tally.prefix)
    earlier.read(earlier_paths)
    before = {(row["_item"], row["_set"]): row[tally.scheme["mark"]] for row in earlier.rows}
    lines = ["## Agreement with the earlier marking", ""]
    for name in tally.sets:
        pairs = [(before[(row["_item"], name)], row[tally.scheme["mark"]]) for row in tally.rows
                 if row["_set"] == name and (row["_item"], name) in before]
        if not pairs:
            continue
        same = sum(1 for a, b in pairs if a == b)
        changes = collections.Counter((a, b) for a, b in pairs if a != b)
        said = ", ".join(f"{a} -> {b} x{n}" for (a, b), n in changes.most_common()) or "none"
        lines.append(f"- {name}: the same mark both times: {same} of {len(pairs)} "
                     f"({same / len(pairs):.0%}). Changes (earlier -> now): {said}")
    return "\n".join(lines) + "\n"


def _groups(tally, a):
    sections = []
    if a.by:
        of = {}
        for _, item in _jsonl(a.items):
            if isinstance(item, dict) and "item" in item and a.by in item:
                of[tally.prefix + str(item["item"])] = str(item[a.by])
        for group in sorted(set(of.values())):
            rows = [row for row in tally.rows if of.get(row["_item"]) == group]
            sections.append(f"## {a.by}: {group}\n\n" + tally.table(rows))
    if a.group_pattern:
        pattern = re.compile(a.group_pattern)

        def group_of(item):
            found = pattern.search(tally.shown(item))
            return found.group(1) if found and found.groups() else None

        for group in sorted({g for g in map(group_of, (r["_item"] for r in tally.rows)) if g}):
            rows = [row for row in tally.rows if group_of(row["_item"]) == group]
            sections.append(f"## {group}\n\n" + tally.table(rows))
    return sections


def _again(tally, a):
    """The sheet lines of the items with a mark missing, malformed or given twice."""
    items = {item for item, _ in tally.missing} | {item for item, _, _ in tally.twice}
    items |= {tally.prefix + str(item) for item, _, _, _ in tally.malformed}
    lines = [line for path in a.sheets for _, line in _jsonl(path)
             if isinstance(line, dict) and tally.prefix + str(line.get("item")) in items]
    with open(a.again, "x", encoding="utf-8") as handle:
        handle.writelines(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)
    count = len(lines)
    return f"To mark again: {count} item{'' if count == 1 else 's'}, in {a.again}.\n"


def _tally(a):
    if a.by and not a.items:
        raise MarkError("--by needs --items, the file of items it reads.", 2)
    if a.again and not a.sheets:
        raise MarkError("--again needs --sheets, the sheets it copies from.", 2)
    for path in (a.out, a.again):
        if path and os.path.lexists(path):
            raise MarkError(f"{path} is there already; give a new file.", 3)
    tally = _Tally(_key(a.key), _scheme(a.scheme), a.item_prefix)
    tally.read(a.marks)
    expected = sum(len(letters) for letters in tally.key.values())
    counts = (len(tally.malformed), len(tally.twice), len(tally.missing))
    sections = ["## All answers\n\n" + tally.table(tally.rows), *_groups(tally, a)]
    if a.earlier_key and a.earlier_marks:
        sections.append(_agreement(tally, a.earlier_key, a.earlier_marks))
    if tally.malformed:
        sections.append("## Malformed (not counted)\n\n" + "".join(
            f"- {item}, letter {letter}: {why} ({where})\n"
            for item, letter, why, where in tally.malformed))
    if tally.twice:
        sections.append("## Marked twice (neither counted)\n\n" + "".join(
            f"- {tally.shown(item)}, letter {letter}: {', '.join(map(str, marks))}\n"
            for item, letter, marks in sorted(tally.twice)))
    if tally.missing:
        sections.append("## Missing\n\n" + "".join(
            f"- {tally.shown(item)}, letter {letter}\n" for item, letter in tally.missing))
    if a.again:
        sections.append(_again(tally, a))
    head = (f"# Blind marks, unblinded\n\n*{len(tally.rows)} answers marked of {expected} "
            f"expected, in {len(tally.sets)} sets ({', '.join(tally.sets)}). Malformed: {counts[0]}; "
            f"marked twice: {counts[1]}; missing: {counts[2]}. Nothing was filled in.*\n")
    with open(a.out, "x", encoding="utf-8") as handle:
        handle.write("\n".join([head, *sections]))
    print(f"{len(tally.rows)} answers marked of {expected}; malformed {counts[0]}, marked twice "
          f"{counts[1]}, missing {counts[2]}; tally written to {a.out}")
    return 0


def main(argv=None, shuffle=None):
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as leaving:
        if leaving.code == 0:
            raise
        return leaving.code if isinstance(leaving.code, int) else 2
    try:
        return _tally(arguments)
    except MarkError as error:
        print(f"mark: {error.message}", file=sys.stderr)
        return error.code
