"""attempt-report: how each lettered attempt ended, from its attempt log (PLAN.md, "Step 2",
attempt-report). It names no model."""

import argparse
import json
import os
import re
import sys

from modelbenchtools.attemptlog import GAVE_UP, STOPPED, the_stop, why_ended, worked_out
from modelbenchtools.errors import ExamError as ReportError

_RAN = re.compile(r"Ran \d+ tests")
_PRINTED = re.compile(r"-{20,}\nRan \d+ tests in [\d.]+s\n\n?\S+(?: \([^)]*\))?")
_LETTER = re.compile(r"[A-Z]{1,2}")


_ENDINGS = {"done": "said it was done", "stuck": "stuck (nine answers in a row with no block)", GAVE_UP: "the model stopped answering"}


def _ending(events):
    why = why_ended(events) or worked_out(events)
    if why == STOPPED:
        return f'stopped by the relay ("{the_stop(events) or ""}")'
    return _ENDINGS.get(why, "did not say done (a limit was reached)")


def _test_runs(texts, suite):
    runs = []
    for text in texts:
        if not _RAN.search(text):
            continue
        command = text.split("\n", 1)[0]
        if all(word in command for word in suite):
            runs.append(text)
    if not runs:
        return ["- Test runs in its results: none."]
    printed = _PRINTED.search(runs[-1])
    shown = printed.group(0) if printed else runs[-1][-600:]
    return [f"- Test runs in its results: {len(runs)}; the last, as printed:", "", "```",
            shown.strip(), "```", ""]


def _change(event):
    parts = []
    for name, change in event["files"].items():
        if isinstance(change, dict):
            parts.append(f"{name} +{change['lines_added']} -{change['lines_removed']} "
                         f"({change['lines_before']} to {change['lines_after']} lines)")
        else:
            parts.append(f"{name} {change}")
    new = ", ".join(event["new_files"]) or "none"
    return f"- Change from the start: {', '.join(parts)}; new files: {new}."


def section(letter, events, suite=(), mends=None, before=None):
    """The Markdown lines for one attempt."""
    first = {}
    for event in events:
        first.setdefault(event["event"], event)
    end = [event for event in events if event["event"] == "end"][-1]
    texts = [event["text"] for event in events if event["event"] == "results"]
    answers = [event for event in events if event["event"] == "answer"]
    lines = [f"## {letter}" + (f" ({mends} mended)" if mends else ""), "",
             f"- Ended: {_ending(events)} after {end['turn']} answers, {end['minutes']} min.",
             f"- The one-command cut: {first['start']['command_seconds']} s."]
    left_out = sum(event["unanswered"] for event in events if event.get("unanswered", 0) >= 60)
    if left_out:
        lines.insert(3, f"- Left out of its minutes: {round(left_out / 60)} min in which nobody answered it.")
    lines += _test_runs(texts, suite)
    if "given-check" in first:
        check = first["given-check"]
        lines.append("- Given files unchanged at the end, by the harness's own check: "
                     + ("yes." if check["unchanged"] else f"no: {', '.join(check['changed'])}."))
    if "changed-from-start" in first:
        lines.append(_change(first["changed-from-start"]))
    cut = sum(a["finish"] == "length" for a in answers)
    if first["start"].get("tells_of_a_cut"):
        told = ", each told so"
    elif any(event["event"] == "resume" and event.get("tells_of_a_cut") for event in events):
        told = ", told so only since the run was resumed"
    else:
        told = ", and not told so where whole blocks came before the cut"
    lines.append(
        f"- The harness: commands run empty {sum('[ran: ]' in text for text in texts)}; "
        f"commands not run (nothing read) {sum('[nothing was run' in text for text in texts)}; "
        f"commands cut at the limit {sum('stopped after' in text for text in texts)}; answers "
        f"cut at the length limit {cut} of "
        f"{len(answers)}{told if cut else ''}.")
    if before is not None:
        lines.append("- Before: " + " / ".join([line for line in before if line.strip()][-3:])
                     + ".")
    return lines


def _parser():
    parser = argparse.ArgumentParser(
        prog="attempt-report", allow_abbrev=False,
        description="Say how each lettered attempt ended, from its attempt log, naming no model.")
    parser.add_argument("attempts", metavar="LETTER=LOG", nargs="+",
                        help="a lettered attempt and its attempt log")
    parser.add_argument("--out", metavar="FILE", required=True, help="a new Markdown file")
    parser.add_argument("--suite", metavar="WORD", nargs="+", default=[],
                        help="count only test runs whose command holds every WORD")
    parser.add_argument("--mends", metavar="NEW=OLD", nargs="+", default=[],
                        help="the earlier letter each attempt mends, for the headings")
    parser.add_argument("--before", metavar="LETTER=FILE", nargs="+", default=[],
                        help="a file whose last three lines are shown as the run before")
    parser.add_argument("--dry-run", action="store_true",
                        help="make every check, say what would be written, and write nothing")
    return parser


def _pairs(words, what, form, letters=None):
    pairs = {}
    for word in words:
        letter, equals, value = word.partition("=")
        if not equals or not value:
            raise ReportError(f"{word!r}: give each {what} as {form}.", 2)
        if not _LETTER.fullmatch(letter):
            raise ReportError(f"{letter!r}: a LETTER is one or two capital letters, such as A "
                              "or AB.", 2)
        if letter in pairs:
            raise ReportError(f"the letter {letter} is given twice; give each once.", 2)
        if letters is not None and letter not in letters:
            raise ReportError(f"--{what} {word}: {letter} is not one of the letters given.", 2)
        pairs[letter] = value
    return pairs


def _read_log(letter, path):
    events = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            try:
                events.append(json.loads(line))
            except ValueError:
                raise ReportError(f"{letter}: line {number} of its log is not JSON; give the "
                                  "log attempt wrote.", 4) from None
    for kind in ("start", "end"):
        if not any(event.get("event") == kind for event in events):
            raise ReportError(f"{letter}: its log has no {kind} event; give the log of a "
                              "finished attempt.", 4)
    return events


def _report(a):
    attempts = _pairs(a.attempts, "attempt", "LETTER=LOG")
    for letter, path in attempts.items():
        if not os.path.isfile(path):
            raise ReportError(f"{letter}: no log at {path}; give the attempt's log.", 2)
    mends = _pairs(a.mends, "mends", "NEW=OLD", attempts)
    before = _pairs(a.before, "before", "LETTER=FILE", attempts)
    for letter, path in before.items():
        if not os.path.isfile(path):
            raise ReportError(f"--before {letter}: no file at {path}.", 2)
    if os.path.lexists(a.out):
        raise ReportError(f"{a.out} is there already; give a new file for the report.", 3)
    logs = {letter: _read_log(letter, path) for letter, path in attempts.items()}
    names = " and ".join([", ".join(list(attempts)[:-1]), list(attempts)[-1]]
                         if len(attempts) > 1 else list(attempts))
    if a.dry_run:
        print(f"would report on {names} into {a.out}")
        return 0
    lines = [f"# How each attempt ended: {names}", "",
             ("Made by attempt-report from each attempt's log. No model is named here, but how an attempt ended can tell whose it is: not for a marker "
              "before the marks are in."), ""]
    for letter, events in logs.items():
        earlier = None
        if letter in before:
            with open(before[letter], encoding="utf-8", errors="replace") as handle:
                earlier = handle.read().splitlines()
        lines += section(letter, events, a.suite, mends.get(letter), earlier) + [""]
    with open(a.out, "x", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    print(f"report written to {a.out}")
    return 0


def main(argv=None):
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as leaving:
        return leaving.code if isinstance(leaving.code, int) else 2
    try:
        return _report(arguments)
    except ReportError as error:
        print(f"attempt-report: {error.message}", file=sys.stderr)
        return error.code
    except OSError as error:
        print(f"attempt-report: cannot write {error.filename}: {error.strerror}.", file=sys.stderr)
        return 2
