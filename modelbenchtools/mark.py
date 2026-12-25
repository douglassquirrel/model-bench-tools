"""mark: blind marking of answers: sheets, a headless marker, and the tally (PLAN.md, "mark").
Every mark is counted against what was expected; nothing malformed, doubled or missing is filled in."""

import argparse
import collections
import json
import math
import os
import random
import re
import shutil
import sys
import tempfile

from modelbenchtools import desk, pictures
from modelbenchtools.headless import CALL_SECONDS, NotHeld, TookTooLong, limits, run_headless
from modelbenchtools.stopping import Stopped


class MarkError(Exception):
    """A plain message, and the exit code to leave with."""

    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def _parser():
    parser = argparse.ArgumentParser(prog="mark", allow_abbrev=False, description="Blind marking of answers: make "
                                     "lettered sheets, run a headless marker, tally the marks.")
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="VERB")
    sheets = verbs.add_parser("sheets", allow_abbrev=False, help="letter each item's answers afresh into sheets")
    sheets.add_argument("--items", metavar="FILE", required=True,
                        help="JSON lines, one an item: its id and any context fields")
    sheets.add_argument("--sets", metavar="NAME=FILE", nargs="+", required=True,
                        help="each set's answers, JSON lines with the item's id")
    sheets.add_argument("--out", metavar="FOLDER", required=True,
                        help="where the sheets go: the folder sent to the marker")
    sheets.add_argument("--key", metavar="FILE", required=True, help="a new file, outside OUT")
    sheets.add_argument("--context", metavar="FIELD", nargs="*", default=[],
                        help="the items' fields put on the sheet beside the answers")
    sheets.add_argument("--per-sheet", metavar="N", type=int, default=30)
    sheets.add_argument("--id", metavar="FIELD", default="item", help="the id field (item)")
    sheets.add_argument("--answer", metavar="FIELD", default="answer",
                        help="the answer field in each set (answer)")
    sheets.add_argument("--dry-run", action="store_true")
    run = verbs.add_parser("run", allow_abbrev=False, help="one fresh headless marker marks one sheet")
    run.add_argument("--brief", metavar="FILE", required=True, help="what the marker is told")
    run.add_argument("--sheet", metavar="FILE", required=True, help="the sheet it marks")
    run.add_argument("--out", metavar="FILE", required=True,
                     help="a new file for the marks; the raw reply goes beside it, .raw.json")
    run.add_argument("--model", metavar="NAME", default="claude-opus-5-5")
    run.add_argument("--budget", metavar="USD", default="2",
                     help="the most the marker may spend (2)")
    run.add_argument("--claude", metavar="PROGRAM", default="claude",
                     help="Claude Code's program (claude, found on PATH)")
    run.add_argument("--pairs", action="store_true",
                     help="the marker answers one object an item, for all its letters")
    run.add_argument("--images", metavar="FILE", nargs="+",
                     help="pictures sent beside the sheet, each after a line naming its file")
    jobs = verbs.add_parser("jobs", allow_abbrev=False,
                            help="write sheets' marking as questions for lmt-batch, one a sheet")
    jobs.add_argument("--brief", metavar="FILE", required=True, help="what the marker is told")
    jobs.add_argument("--sheet", metavar="FILE", nargs="+", required=True, help="the sheets it marks")
    jobs.add_argument("--out", metavar="FILE", required=True, help="a new jobs file, in lmt-batch's form")
    jobs.add_argument("--images", metavar="FILE", nargs="+",
                      help="pictures beside one sheet, each after a line naming its file")
    jobs.add_argument("--max-tokens", metavar="N", type=int,
                      help="the room each answer is given (lmt-batch's own default without it)")
    take = verbs.add_parser("take", allow_abbrev=False,
                            help="read lmt-batch's answers to mark jobs' questions back as marks")
    take.add_argument("--answers", metavar="FILE", required=True, help="the answers file lmt-batch wrote")
    take.add_argument("--sheet", metavar="FILE", nargs="+", required=True, help="the sheets that were asked")
    take.add_argument("--out", metavar="FILE", required=True, help="a new file for all the sheets' marks")
    take.add_argument("--pairs", action="store_true",
                      help="the marker answers one object an item, for all its letters")
    desk = verbs.add_parser("desk", allow_abbrev=False, help="write a page for a person to mark a sheet at a desk")
    desk.add_argument("--sheet", metavar="FILE", required=True, help="a sheet made by mark sheets")
    desk.add_argument("--out", metavar="FILE", required=True, help="a new Markdown page")
    read = verbs.add_parser("read", allow_abbrev=False, help="read a filled-in desk page back as pair marks")
    read.add_argument("--page", metavar="FILE", required=True, help="the page, filled in")
    read.add_argument("--sheet", metavar="FILE", required=True, help="the sheet the page is of")
    read.add_argument("--out", metavar="FILE", required=True,
                      help="a new file of pair marks, for mark tally --pairs")
    tally = verbs.add_parser("tally", allow_abbrev=False, help="unblind the marks and count them for each set")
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
    tally.add_argument("--id", metavar="FIELD", default="item",
                       help="the id field of each line of --items (item)")
    tally.add_argument("--group-pattern", metavar="REGEX",
                       help="tally by the first group of this pattern on each item too")
    tally.add_argument("--item-prefix", metavar="TEXT", default="",
                       help="put before each mark's item to find it in the key")
    tally.add_argument("--earlier-key", metavar="FILE", help="the key of an earlier marking")
    tally.add_argument("--earlier-marks", metavar="FILE", nargs="+",
                       help="the earlier marking's marks, for the agreement")
    tally.add_argument("--pairs", action="store_true",
                       help="marks are pairs: one object an item, an object for each letter")
    tally.add_argument("--item-from-name", metavar="REGEX",
                       help="files of one object each, the item from the first group of this on the name")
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
    """How many entries a list field holds; text is one entry, or none when it is empty."""
    return len(value) if isinstance(value, list) else int(bool(value.strip()))


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _why_not_countable(fields, scheme, has, whose):
    """Why one of the fields the scheme counts cannot be counted, or None: left out, it would make a maker's
    total or mean another one than its marker gave."""
    for name in (*scheme.get("sums", []), *scheme.get("means", []), *scheme.get("lists", [])):
        if name not in fields:
            return f"{has} no {name}"
        if name in scheme.get("lists", []):
            if not isinstance(fields[name], (list, str)):
                return f"{whose} {name} {fields[name]!r} is not a list"
        elif not _number(fields[name]):
            return f"{whose} {name} {fields[name]!r} is not a number"
    return None


def _mean(numbers):
    numbers = list(numbers)
    return f"{sum(numbers) / len(numbers):.2f}" if numbers else "-"


def _only_compared(scheme):
    """The scheme an earlier marking is read by: its mark or preference is all that is compared."""
    return {name: value for name, value in scheme.items() if name not in ("sums", "means", "lists")}


class _Tally:
    """The marks checked against the key: those counted, and those not, each with its reason."""

    def __init__(self, key, scheme, prefix):
        self.key = {item: letters for item, letters in key.items() if item.startswith(prefix)}
        self.scheme, self.prefix = scheme, prefix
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
        if mark["letter"] not in list(self.key[item]):
            return f"the key's item {mark['item']} has no letter {mark['letter']}"
        value = mark.get(self.scheme["mark"])
        if value not in self.scheme["values"]:
            return (f"the mark {value!r} is not one of {', '.join(self.scheme['values'])}")
        return _why_not_countable(mark, self.scheme, "it has", "its")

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
                entries = [_entries(row[field]) for row in mine]
                cells += [str(sum(1 for n in entries if n)), str(sum(entries))]
            cells += [_mean(row[field] for row in mine) for field in s.get("means", [])]
            lines.append("| " + " | ".join(cells) + " |")
        return "\n".join(lines) + "\n"

    def shown(self, item):
        return item.removeprefix(self.prefix)


def _agreement(tally, earlier_key_path, earlier_paths):
    earlier = _Tally(_key(earlier_key_path), _only_compared(tally.scheme), tally.prefix)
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


def _first_five(names):
    return ", ".join(names[:5]) + (", …" if len(names) > 5 else "")


def _by(tally, a):
    """{item: group} from --items and --by; every gap named on stderr; no group at all refused
    (Request 09, Settled 28)."""
    of, no_id, no_field = {}, [], []
    for number, item in _jsonl(a.items):
        if not isinstance(item, dict) or a.id not in item:
            no_id.append(str(number))
        elif a.by not in item:
            no_field.append(str(item[a.id]))
        else:
            of[tally.prefix + str(item[a.id])] = str(item[a.by])
    if not of:
        raise MarkError(f"--by {a.by} found no group: no line of {a.items} has both the id field "
                        f"{a.id} and {a.by}; if the items name their id otherwise, give --id "
                        "FIELD.", 2)
    if no_id:
        many = len(no_id) != 1
        print(f"mark: {a.items}: {len(no_id)} line{'s' if many else ''} with no {a.id} field "
              f"(line{'s' if many else ''} {_first_five(no_id)}), in no group.", file=sys.stderr)
    if no_field:
        many = len(no_field) != 1
        print(f"mark: {a.items}: {len(no_field)} item{'s' if many else ''} with no {a.by} field "
              f"({_first_five(no_field)}), in no group.", file=sys.stderr)
    alone = sorted({tally.shown(row["_item"]) for row in tally.rows if row["_item"] not in of})
    if alone:
        many = len(alone) != 1
        print(f"mark: {len(alone)} marked item{'s' if many else ''} in no {a.by} group "
              f"({_first_five(alone)}): counted under All answers only.", file=sys.stderr)
    return of


def _groups(tally, a):
    sections = []
    if a.by:
        of = _by(tally, a)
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
    if a.pairs:
        return _tally_pairs(a)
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


def _pairs_scheme(path):
    scheme = _json(path)
    names = ("sums", "means", "lists")
    if not (isinstance(scheme, dict) and scheme.get("pairs") is True
            and all(isinstance(scheme.get(n, []), list)
                    and all(isinstance(v, str) for v in scheme.get(n, [])) for n in names)
            and isinstance(scheme.get("preferred", ""), str)
            and (any(scheme.get(n) for n in names) or scheme.get("preferred"))):
        raise MarkError(f"{path} is not a pairs scheme: give a JSON object with \"pairs\": true and "
                        "one or more of \"sums\", \"means\", \"lists\" and \"preferred\".", 4)
    return scheme


class _PairTally(_Tally):
    """Pairs marked as one object an item: one object for each letter, and a preference."""

    def read(self, sources, item_from_name=None):
        candidates = collections.defaultdict(list)
        for path in sources:
            if item_from_name:
                found = re.search(item_from_name, os.path.basename(path))
                mark = _json(path)
                if isinstance(mark, dict) and found and found.groups():
                    mark = dict(mark, item=found.group(1))
                entries = [(1, mark)]
            else:
                entries = _jsonl(path)
            for number, mark in entries:
                why = self._why_malformed(mark)
                if why:
                    item = mark.get("item", "?") if isinstance(mark, dict) else "?"
                    self.malformed.append((item, None, why, f"{path}, line {number}"))
                    continue
                candidates[self.prefix + str(mark["item"])].append(mark)
        self.pairs = []
        field = self.scheme.get("preferred")
        for item, marks in candidates.items():
            if len(marks) > 1:
                self.twice.append((item, None, len(marks)))
                continue
            self.pairs.append(marks[0])
            for letter, maker in self.key[item].items():
                self.rows.append(dict(marks[0][letter], _item=item, _set=maker,
                                      _preferred=bool(field) and marks[0].get(field) == letter))
        doubled = {item for item, _, _ in self.twice}
        counted = {self.prefix + str(pair["item"]) for pair in self.pairs}
        self.missing = [(item, None) for item in self.key
                        if item not in counted and item not in doubled]

    def _why_malformed(self, mark):
        if not isinstance(mark, dict):
            return "it is not a JSON object"
        if "item" not in mark:
            return "it has no item"
        item = self.prefix + str(mark["item"])
        if item not in self.key:
            return f"the key has no item {mark['item']}"
        letters = list(self.key[item])
        for letter in letters:
            if not isinstance(mark.get(letter), dict):
                return f"it has no object for letter {letter}"
        field = self.scheme.get("preferred")
        if field and mark.get(field) not in [*letters, "equal"]:
            return (f"the preferred {mark.get(field)!r} is not one of {', '.join(letters)} or "
                    "equal")
        unfit = (_why_not_countable(mark[letter], self.scheme, f"letter {letter} has", f"letter {letter}'s")
                 for letter in letters)
        return next((why for why in unfit if why), None)

    def table(self, rows):
        s = self.scheme
        heads = ["set", "answers", *[f"{field}: total" for field in s.get("sums", [])],
                 *[f"{field}: mean" for field in s.get("means", [])]]
        for field in s.get("lists", []):
            heads += [f"{field}: answers with any", f"{field}: in all"]
        if s.get("preferred"):
            heads.append("preferred")
        lines = ["| " + " | ".join(heads) + " |", "|" + "---|" * len(heads)]
        for name in self.sets:
            mine = [row for row in rows if row["_set"] == name]
            cells = [name, str(len(mine))]
            for field in s.get("sums", []):
                cells.append(f"{sum(row[field] for row in mine):g}")
            cells += [_mean(row[field] for row in mine) for field in s.get("means", [])]
            for field in s.get("lists", []):
                entries = [_entries(row[field]) for row in mine]
                cells += [str(sum(1 for n in entries if n)), str(sum(entries))]
            if s.get("preferred"):
                cells.append(str(sum(1 for row in mine if row["_preferred"])))
            lines.append("| " + " | ".join(cells) + " |")
        return "\n".join(lines) + "\n"


def _chosen(tally):
    """{item: the set that was preferred, or "equal"} for the pairs counted."""
    field = tally.scheme["preferred"]
    chosen = {}
    for pair in tally.pairs:
        item = tally.prefix + str(pair["item"])
        chosen[item] = "equal" if pair[field] == "equal" else tally.key[item][pair[field]]
    return chosen


def _pairs_agreement(tally, a):
    earlier = _PairTally(_key(a.earlier_key), _only_compared(tally.scheme), tally.prefix)
    earlier.read(a.earlier_marks, a.item_from_name)
    before, now = _chosen(earlier), _chosen(tally)
    both = sorted(item for item in now if item in before)
    only_one = sorted(set(now) ^ set(before))
    same = sum(1 for item in both if before[item] == now[item])
    shown = f" ({same / len(both):.0%})" if both else ""
    lines = ["## Agreement with the earlier marking", "",
             f"- Same preference both times: {same} of {len(both)} items{shown}."]
    lines += [f"- {tally.shown(item)}: earlier {before[item]}, now {now[item]}"
              for item in both if before[item] != now[item]]
    for name in tally.sets:
        in_both = sum(1 for item in both if before[item] == name == now[item])
        in_earlier = sum(1 for item in both if before[item] == name != now[item])
        in_later = sum(1 for item in both if now[item] == name != before[item])
        lines.append(f"- {name}: preferred both times {in_both}, in the earlier only "
                     f"{in_earlier}, in the later only {in_later}")
    if only_one:
        lines.append("- Not compared (counted in only one of the two markings): "
                     + _first_five([tally.shown(item) for item in only_one]))
    return "\n".join(lines) + "\n"


def _tally_pairs(a):
    if bool(a.earlier_key) != bool(a.earlier_marks):
        raise MarkError("--earlier-key and --earlier-marks go together.", 2)
    tally = _PairTally(_key(a.key), _pairs_scheme(a.scheme), a.item_prefix)
    if a.earlier_key and not tally.scheme.get("preferred"):
        raise MarkError("--earlier-key with --pairs compares what was preferred: give a "
                        "\"preferred\" field in the scheme.", 2)
    tally.read(a.marks, a.item_from_name)
    expected = len(tally.key)
    counts = (len(tally.malformed), len(tally.twice), len(tally.missing))
    first = "## All answers\n\n" + tally.table(tally.rows)
    field = tally.scheme.get("preferred")
    if field:
        equal = sum(1 for pair in tally.pairs if pair.get(field) == "equal")
        first += f"\nJudged equal: {equal} of {len(tally.pairs)} items.\n"
    sections = [first, *_groups(tally, a)]
    if a.earlier_key:
        sections.append(_pairs_agreement(tally, a))
    if tally.malformed:
        sections.append("## Malformed (not counted)\n\n" + "".join(
            f"- {item}: {why} ({where})\n" for item, _, why, where in tally.malformed))
    if tally.twice:
        sections.append("## Marked twice (neither counted)\n\n" + "".join(
            f"- {tally.shown(item)}: marked {n} times\n" for item, _, n in sorted(tally.twice)))
    if tally.missing:
        sections.append("## Missing\n\n" + "".join(
            f"- {tally.shown(item)}\n" for item, _ in tally.missing))
    if a.again:
        sections.append(_again(tally, a))
    head = (f"# Blind marks, unblinded\n\n*{len(tally.pairs)} pairs marked of {expected} "
            f"expected, in {len(tally.sets)} sets ({', '.join(tally.sets)}). Malformed: {counts[0]}; "
            f"marked twice: {counts[1]}; missing: {counts[2]}. Nothing was filled in.*\n")
    with open(a.out, "x", encoding="utf-8") as handle:
        handle.write("\n".join([head, *sections]))
    print(f"{len(tally.pairs)} pairs marked of {expected}; malformed {counts[0]}, marked twice "
          f"{counts[1]}, missing {counts[2]}; tally written to {a.out}")
    return 0


def _pairs_in(text, items):
    """Each top-level JSON object in the reply that holds a letter of a sheet's item, with its
    item (a one-item sheet's object may leave it out)."""
    found, decoder, at = [], json.JSONDecoder(), 0
    while True:
        at = text.find("{", at)
        if at < 0:
            return found
        try:
            value, end = decoder.raw_decode(text, at)
        except ValueError:
            at += 1
            continue
        at = end
        if "item" not in value and len(items) == 1:
            value = dict(value, item=next(iter(items)))
        letters = items.get(str(value.get("item")), [])
        if any(isinstance(value.get(letter), dict) for letter in letters):
            found.append(value)


def _inside(path, folder):
    path, folder = os.path.abspath(path), os.path.abspath(folder)
    return os.path.commonpath([path, folder]) == folder


def _sets(words):
    found = {}
    for word in words:
        name, equals, path = word.partition("=")
        if not equals or not name or not path:
            raise MarkError(f"--sets {word}: give each set as NAME=FILE.", 2)
        if name in found:
            raise MarkError(f"the set {name} is given twice.", 2)
        found[name] = path
    if len(found) < 2:
        raise MarkError("give at least two sets: marking one set blind compares it with "
                        "nothing.", 2)
    return found


def _items(a):
    items, seen = [], set()
    for number, item in _jsonl(a.items):
        if not isinstance(item, dict) or a.id not in item:
            raise MarkError(f"{a.items}, line {number}, has no {a.id}.", 4)
        name = str(item[a.id])
        if name in seen:
            raise MarkError(f"{a.items} gives {name} twice.", 4)
        seen.add(name)
        for field in a.context:
            if field not in item:
                raise MarkError(f"{a.items}, line {number} ({name}), has no {field}, a --context "
                                "field.", 4)
        items.append((name, item))
    return items


def _sheets(a, shuffle):
    if _inside(a.key, a.out):
        raise MarkError(f"--key {a.key} is inside --out {a.out}: keep the key out of what goes to "
                        "the marker.", 2)
    sets = _sets(a.sets)
    if a.per_sheet < 1:
        raise MarkError(f"--per-sheet {a.per_sheet}: give at least 1.", 2)
    if not os.path.isdir(a.out):
        raise MarkError(f"--out {a.out} is not a folder; make it, or name the folder that goes to "
                        "the marker.", 2)
    if os.path.lexists(a.key):
        raise MarkError(f"{a.key} is there already; give a new file.", 3)
    there = sorted(name for name in os.listdir(a.out) if re.fullmatch(r"sheet-.*\.jsonl", name))
    if there:
        raise MarkError(f"{os.path.join(a.out, there[0])} is there already; give an OUT folder "
                        "with no sheets in it.", 3)
    answers = {name: {str(line[a.id]): line.get(a.answer) for _, line in _jsonl(path)
                      if isinstance(line, dict) and a.id in line}
               for name, path in sets.items()}
    items = dict(_items(a))
    names = list(items)
    shuffle(names)
    key, lines = {}, []
    for name in names:
        item = items[name]
        order = list(sets)
        shuffle(order)
        letters = [chr(ord("A") + n) for n in range(len(order))]
        key[name] = dict(zip(letters, order))
        given = {}
        for letter, maker in zip(letters, order):
            text = answers[maker].get(name)
            if text is None:
                print(f"no answer from {maker} for {name}: \"(no answer)\" put in its place")
                text = "(no answer)"
            given[letter] = text
        lines.append({"item": name, **{field: item[field] for field in a.context},
                      "answers": given})
    chunks = [lines[n:n + a.per_sheet] for n in range(0, len(lines), a.per_sheet)]
    said = (f"{len(chunks)} sheet{'' if len(chunks) == 1 else 's'}, {len(lines)} items (at most "
            f"{a.per_sheet} a sheet), {len(sets)} sets lettered A to {chr(ord('A') + len(sets) - 1)} "
            f"afresh for each item, into {a.out}")
    if a.dry_run:
        print(f"would make {said}; key to {a.key}")
        return 0
    for number, chunk in enumerate(chunks, start=1):
        with open(os.path.join(a.out, f"sheet-{number}.jsonl"), "x", encoding="utf-8") as handle:
            handle.writelines(json.dumps(line, ensure_ascii=False) + "\n" for line in chunk)
    with open(a.key, "x", encoding="utf-8") as handle:
        json.dump(key, handle, indent=1, ensure_ascii=False)
        handle.write("\n")
    print(f"{said}; key written to {a.key} (not shown)")
    return 0


def _sheet_lines(path):
    """The lines of a sheet, each checked to be a sheet's line."""
    _expected(path)
    lines = [line for _, line in _jsonl(path)]
    if not lines:
        raise MarkError(f"{path} has no items: give a sheet that mark sheets made.", 4)
    return lines


def _new(path):
    if os.path.lexists(path):
        raise MarkError(f"{path} is there already; give a new file.", 3)


def _desk(a):
    _new(a.out)
    lines = _sheet_lines(a.sheet)
    with open(a.out, "x", encoding="utf-8") as handle:
        handle.write(desk.page(os.path.basename(a.sheet), lines))
    print(f"page of {len(lines)} items written to {a.out}")
    return 0


def _read_page(a):
    _new(a.out)
    lines = _sheet_lines(a.sheet)
    try:
        marks, unmarked = desk.read_page(_read(a.page), lines)
    except desk.DeskError as error:
        raise MarkError(str(error), 4) from None
    if unmarked:
        print(f"mark: not marked: {_first_five(unmarked)}", file=sys.stderr)
    with open(a.out, "x", encoding="utf-8") as handle:
        handle.writelines(json.dumps(mark, ensure_ascii=False) + "\n" for mark in marks)
    print(f"{len(marks)} of {len(lines)} items marked; marks written to {a.out}")
    return 0


def _expected(path):
    """The item-and-letter pairs a sheet asks to be marked, in its order."""
    pairs, items = [], 0
    for number, line in _jsonl(path):
        if not (isinstance(line, dict) and "item" in line and isinstance(line.get("answers"), dict)):
            raise MarkError(f"{path}, line {number}, is not a sheet's line: give each line an item "
                            "and its answers by letter.", 4)
        items += 1
        pairs += [(str(line["item"]), letter) for letter in line["answers"]]
    return pairs, items


def _marks_in(text):
    """The reply's lines that are JSON objects with an item and a letter, and how many others."""
    marks, others = [], 0
    for line in text.splitlines():
        line = line.strip().rstrip(",")
        if not line:
            continue
        try:
            found = json.loads(line) if line.startswith("{") else None
        except ValueError:
            found = None
        if isinstance(found, dict) and "item" in found and "letter" in found:
            marks.append(found)
        else:
            others += 1
    return marks, others


def _picture(path):
    """A picture's bytes and media type, refused unless it is a picture of at most 5 MB."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except FileNotFoundError:
        raise MarkError(f"cannot read {path}: it is not there.", 2) from None
    media = pictures.media(data)
    if not media:
        raise MarkError(f"{path} is not a PNG, JPEG, GIF or WebP picture; give pictures "
                        "only.", 2)
    if len(data) > pictures.LARGEST:
        raise MarkError(f"{path} is {len(data)} bytes, over the 5 MB a picture may be; make "
                        "it smaller.", 2)
    return data, media


def _with_pictures(text, paths):
    """One stream-json line: a user message of the brief and sheet, then each picture after a line
    naming its file."""
    content = [{"type": "text", "text": text}]
    for path in paths:
        data, media = _picture(path)
        content += [{"type": "text", "text": f"Picture {os.path.basename(path)}:"},
                    pictures.block(data, media)]
    return json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"


def _sheet_id(path):
    return os.path.basename(path).removesuffix(".jsonl")


def _jobs(a):
    """Each sheet's marking as one question in lmt-batch's jobs form (PLAN.md, "A local marker
    through lmt-batch"). Rule L1: the brief, the sheet and the pictures' paths, nothing else."""
    _new(a.out)
    if a.max_tokens is not None and a.max_tokens < 1:
        raise MarkError(f"--max-tokens {a.max_tokens}: give at least 1.", 2)
    if a.images and len(a.sheet) > 1:
        raise MarkError("--images goes with one sheet only: the pictures belong to one sheet's "
                        "answers.", 2)
    ids = [_sheet_id(path) for path in a.sheet]
    doubled = sorted({name for name in ids if ids.count(name) > 1})
    if doubled:
        raise MarkError(f"two sheets are named {doubled[0]}: each question's id is its sheet's "
                        "name, so give sheets with different names.", 2)
    brief = _read(a.brief)
    folder = os.path.dirname(os.path.abspath(a.out))
    for path in a.images or []:
        _picture(path)
    questions, items = [], 0
    for name, path in zip(ids, a.sheet):
        items += _expected(path)[1]
        text = brief + "\n" + _read(path)
        content = text
        if a.images:
            content = [{"type": "text", "text": text}]
            for picture in a.images:
                where = os.path.relpath(os.path.abspath(picture), folder).replace(os.sep, "/")
                content += [{"type": "text", "text": f"Picture {os.path.basename(picture)}:"},
                            {"type": "image", "path": where}]
        question = {"id": name, "messages": [{"role": "user", "content": content}]}
        if a.max_tokens is not None:
            question["max_tokens"] = a.max_tokens
        questions.append(question)
    with open(a.out, "x", encoding="utf-8") as handle:
        handle.writelines(json.dumps(q, ensure_ascii=False) + "\n" for q in questions)
    many = len(questions) != 1
    print(f"{len(questions)} question{'s' if many else ''} ({len(questions)} sheet{'s' if many else ''}, "
          f"{items} item{'' if items == 1 else 's'}) written to {a.out}")
    return 0


def _lmt_answers(path):
    """{id: (line number, answer line)} from lmt-batch's answers file, the last line for an id
    counting; nothing read past a line that is not lmt-batch's."""
    answers = {}
    for number, line in _jsonl(path):
        if not isinstance(line, dict) or "id" not in line:
            raise MarkError(f"{path}, line {number}, has no id: give the answers file lmt-batch "
                            "wrote.", 4)
        answers[str(line["id"])] = (number, line)
    for name, (number, line) in answers.items():
        if line.get("finish") in ("stop", "length") and not isinstance(line.get("answer"), str):
            raise MarkError(f"{path}, line {number} ({name}), has an answer that is not text.", 4)
    return answers


def _take(a):
    """A local marker's answers, one a sheet, read back as marks (PLAN.md, "A local marker through
    lmt-batch")."""
    _new(a.out)
    sheets = [(_sheet_id(path), path, _expected(path)) for path in a.sheet]
    answers = _lmt_answers(a.answers)
    found, taken, failed = [], 0, False
    for name, path, (expected, items) in sheets:
        if name not in answers:
            print(f"mark: {name}: no answer in {a.answers}; no marks from it.", file=sys.stderr)
            failed = True
            continue
        line = answers[name][1]
        if line.get("finish") not in ("stop", "length"):
            print(f"mark: {name}: the answer failed ({line.get('error', line.get('finish'))}); no marks "
                  "from it.", file=sys.stderr)
            failed = True
            continue
        if line["finish"] == "length":
            print(f"mark: {name}: the answer was cut at its max_tokens ({line.get('max_tokens', '?')}); its "
                  "marks are kept, and tally lists the rest as missing.", file=sys.stderr)
            failed = True
        taken += 1
        text = line["answer"]
        if a.pairs:
            letters = {str(item["item"]): list(item["answers"]) for _, item in _jsonl(path)}
            marks = _pairs_in(text, letters)
            have = {str(mark["item"]) for mark in marks}
            missing = [item for item in letters if item not in have]
            print(f"{name}: {len(marks)} pair marks of {len(letters)} expected; missing {len(missing)}"
                  f"{': ' + ', '.join(missing[:6]) if missing else ''}")
        else:
            marks, others = _marks_in(text)
            have = {(str(mark["item"]), mark["letter"]) for mark in marks}
            missing = [pair for pair in expected if pair not in have]
            shown = ", ".join(f"{item} {letter}" for item, letter in missing[:6])
            print(f"{name}: {len(marks)} marks of {len(expected)} expected ({items} "
                  f"item{'' if items == 1 else 's'}); missing {len(missing)}{': ' + shown if missing else ''}"
                  f"{', …' if len(missing) > 6 else ''}; {others} other line{'' if others == 1 else 's'} "
                  "in the answer")
        found += marks
    with open(a.out, "x", encoding="utf-8") as handle:
        handle.writelines(json.dumps(mark, ensure_ascii=False) + "\n" for mark in found)
    sheets_said = (f"{taken} sheets" if taken == len(sheets) else f"{taken} of {len(sheets)} sheets")
    print(f"{len(found)} {'pair marks' if a.pairs else 'marks'} from {sheets_said} written to {a.out}")
    return 6 if failed else 0


def _result_line(stream, raw):
    """The stream's result line, the last line whose type is result."""
    for line in reversed(stream.splitlines()):
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict) and value.get("type") == "result":
            return value
    raise MarkError(f"claude's reply has no result line; it is kept in {raw}; no marks "
                    "written.", 6)


def _run(a, call_seconds):
    raw = a.out + ".raw.json"
    for path in (a.out, raw):
        if os.path.lexists(path):
            raise MarkError(f"{path} is there already; give a new file.", 3)
    brief, sheet = _read(a.brief), _read(a.sheet)
    expected, items = _expected(a.sheet)
    program = shutil.which(a.claude)
    if not program:
        raise MarkError(f"{a.claude} is not a program that can be run; install Claude Code, or "
                        "give --claude PROGRAM.", 5)
    # Rule L1 (Settled 22): the marker gets the brief and the sheet (and the pictures named),
    # nothing else; it starts in a new empty folder of its own, so that it sees no project file,
    # memory or key.
    line = [program, "-p", "--model", a.model, *limits(), "--output-format", "stream-json", "--verbose",
            "--no-session-persistence", "--max-budget-usd", a.budget]
    given = brief + "\n" + sheet
    if a.images:
        line += ["--input-format", "stream-json"]
        given = _with_pictures(given, a.images)
    folder = tempfile.mkdtemp(prefix="mark-")
    try:
        done = run_headless(line, given, folder, call_seconds)
    except NotHeld as more:
        raise MarkError(f"the marker was stopped, since {more}: it may have no tool and no MCP server. No marks written. See whether this Claude "
                        "Code still takes the limits it is started with.", 31) from None
    except TookTooLong as late:
        raise MarkError(f"{late}; no marks written. Its connection may have died: run the same command again.", 6) from None
    except Stopped as stopped:
        raise MarkError("stopped; no marks written.", stopped.code) from None
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    with open(raw, "x", encoding="utf-8") as handle:
        handle.write(done.stdout)
    if done.returncode:
        said = (done.stderr.strip().splitlines() or ["no message"])[-1][:300]
        raise MarkError(f"claude ended with exit {done.returncode} ({said}); its reply is kept in "
                        f"{raw}; no marks written.", 6)
    try:
        reply = _result_line(done.stdout, raw)
        text = reply["result"]
        if not isinstance(text, str):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise MarkError("claude's reply is not the JSON expected (an object with \"result\"); it "
                        f"is kept in {raw}; no marks written.", 6) from None
    if a.pairs:
        letters = {}
        for _, line in _jsonl(a.sheet):
            letters[str(line["item"])] = list(line["answers"])
        found = _pairs_in(text, letters)
        with open(a.out, "x", encoding="utf-8") as handle:
            handle.writelines(json.dumps(mark, ensure_ascii=False) + "\n" for mark in found)
        have = {str(mark["item"]) for mark in found}
        missing = [item for item in letters if item not in have]
        print(f"{a.out}: {len(found)} pair marks of {len(letters)} expected; missing {len(missing)}"
              f"{': ' + ', '.join(missing[:6]) if missing else ''}; cost USD "
              f"{reply.get('total_cost_usd', '?')}, {reply.get('duration_ms', 0) / 1000:.0f} s")
        return 0
    marks, others = _marks_in(text)
    with open(a.out, "x", encoding="utf-8") as handle:
        handle.writelines(json.dumps(mark, ensure_ascii=False) + "\n" for mark in marks)
    have = {(str(mark["item"]), mark["letter"]) for mark in marks}
    missing = [pair for pair in expected if pair not in have]
    shown = ", ".join(f"{item} {letter}" for item, letter in missing[:6])
    print(f"{a.out}: {len(marks)} marks of {len(expected)} expected ({items} items); missing "
          f"{len(missing)}{': ' + shown if missing else ''}{', …' if len(missing) > 6 else ''}; "
          f"{others} other lines in the reply (kept in the raw reply); cost USD "
          f"{reply.get('total_cost_usd', '?')}, {reply.get('duration_ms', 0) / 1000:.0f} s")
    return 0


def main(argv=None, shuffle=None, call_seconds=CALL_SECONDS):
    """shuffle, call_seconds: the letters' order, and the longest a marker may take, for the tests."""
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as leaving:
        if leaving.code == 0:
            raise
        return leaving.code if isinstance(leaving.code, int) else 2
    try:
        if arguments.verb == "sheets":
            return _sheets(arguments, shuffle or random.SystemRandom().shuffle)
        if arguments.verb == "run":
            return _run(arguments, call_seconds)
        if arguments.verb == "jobs":
            return _jobs(arguments)
        if arguments.verb == "take":
            return _take(arguments)
        if arguments.verb == "desk":
            return _desk(arguments)
        if arguments.verb == "read":
            return _read_page(arguments)
        return _tally(arguments)
    except MarkError as error:
        print(f"mark: {error.message}", file=sys.stderr)
        return error.code
