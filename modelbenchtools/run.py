"""exam run: each received letter's kept-back tests and own tests, twice, in the sandbox."""

import json
import os
import sys

from modelbenchtools.receive import Refused, _files_under, _same_form
from modelbenchtools.suites import Suite, check_can_run, run_suite, say_refused, warn_launcher
from modelbenchtools.sums import sum_of
from modelbenchtools.where import where

LABELS = {"kept-back": "kept-back tests", "own": "own tests", "given": "given suite"}


def verify_received(test_folder, letter):
    """Nothing runs that was not received with matching sums."""
    attempt = os.path.join(test_folder, "attempts", letter)
    record = os.path.join(test_folder, "attempts", letter + ".received.txt")
    if not os.path.isdir(attempt) or not os.path.isfile(record):
        raise Refused(f"{letter} was not received; run exam receive first")
    listed = {}
    with open(record, encoding="utf-8") as handle:
        for line in handle.read().splitlines()[3:]:
            digest, _, name = line.partition("  ")
            listed[_same_form(name[len(letter) + 1:])] = digest
    on_disk = _files_under(letter, attempt)
    if sorted(_same_form(name) for name in on_disk) != sorted(listed):
        raise Refused(f"the files in attempts/{letter} are not the ones received")
    for name in on_disk:
        if sum_of(os.path.join(attempt, name)) != listed[_same_form(name)]:
            raise Refused(f"attempts/{letter}/{name} no longer matches its sum")
    return attempt


def new_results_folder(test_folder, name, now, prefix=""):
    """A new folder under results/NAME, named by the time; never one already there."""
    parent = os.path.join(test_folder, "results", name)
    os.makedirs(parent, exist_ok=True)
    stamp = prefix + now().strftime("%Y%m%dT%H%M%SZ")
    number = 1
    while True:
        folder = os.path.join(parent, stamp if number == 1 else f"{stamp}-{number}")
        try:
            os.mkdir(folder)
            return folder
        except FileExistsError:
            number += 1


def describe(letter, label, result):
    if result.problem:
        return [f"{letter} {label}: {result.problem}"]
    counts = result.counts
    lines = [(f"{letter} {label}: {counts['passed']} passed, {counts['failed']} failed, "
              f"{counts['error']} errors, {counts['skipped']} skipped, "
              f"{counts['unsteady']} unsteady")]
    for kind, names in result.names.items():
        if names:
            lines.append(f"  {kind}: {', '.join(names)}")
    return lines


def _run_letter(test_folder, letter, settings, now, sandbox):
    attempt = verify_received(test_folder, letter)
    results = new_results_folder(test_folder, letter, now)
    program = os.path.join(attempt, settings.program)
    suites = [Suite("kept-back", os.path.join(test_folder, "kept-back"), program,
                    modules=settings.kept_back_tests)]
    if settings.given_suite:
        suites.append(Suite("given", os.path.join(test_folder, settings.given_suite), program))
    else:
        suites.append(Suite("own", attempt, program, program_inside=True))
    summary = {"letter": letter, "time": now().strftime("%Y-%m-%dT%H:%M:%SZ"),
               "attempt": attempt}
    finished, python = True, None
    for suite in suites:
        result = run_suite(suite, settings, test_folder, sandbox, results)
        summary[suite.kind] = {"runs": result.runs, "problem": result.problem,
                               "counts": result.counts, "outcomes": result.outcomes}
        finished = finished and not result.problem
        python = python or result.python
        print("\n".join(describe(letter, LABELS[suite.kind], result)))
    summary["where"] = where(sandbox, python)
    with open(os.path.join(results, "summary.json"), "x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=1, sort_keys=True)
    warn_launcher(letter, results)
    print(f"{letter}: results in {results}")
    return finished


def run(test_folder, letters, settings, now, sandbox):
    check_can_run(settings, test_folder, sandbox)
    say_refused(settings)
    refused = unfinished = 0
    for letter in letters:
        try:
            if not _run_letter(test_folder, letter, settings, now, sandbox):
                unfinished += 1
        except Refused as reason:
            refused += 1
            print(f"exam: {letter} refused: {reason}", file=sys.stderr)
        sys.stdout.flush()
    if refused:
        return 3
    return 5 if unfinished else 0
