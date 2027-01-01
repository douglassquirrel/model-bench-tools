"""exam faults: how many planted faults each attempt's own tests catch (PLAN.md, "exam faults")."""

import json
import os
import shutil
import sys
import tempfile

from modelbenchtools.faults import assess, read_faults
from modelbenchtools.receive import Refused
from modelbenchtools.run import new_results_folder, verify_received
from modelbenchtools.scratch import copy_folder
from modelbenchtools.suites import Suite, check_can_run, run_suite, warn_launcher
from modelbenchtools.where import where


def _baseline_line(letter, result, passed):
    line = f"{letter} baseline: {len(passed)} own tests pass in both runs"
    unsteady = sorted(t for t, outcome in result.outcomes.items() if outcome == "unsteady")
    if unsteady:
        line += "; unsteady: " + ", ".join(unsteady)
    return line


def _letter(test_folder, letter, faults, settings, now, sandbox):
    """Exit code for this letter: 0, 4 (planted wrongly) or 5 (baseline did not finish)."""
    attempt = verify_received(test_folder, letter)
    program = os.path.join(attempt, settings.program)
    if not os.path.isfile(program):
        print(f"{letter}: no {settings.program} in attempts/{letter}; nothing to plant a fault in")
        return 0
    results = new_results_folder(test_folder, letter, now, prefix="faults-")
    baseline = run_suite(Suite("baseline", attempt, program, program_inside=True), settings,
                         test_folder, sandbox, results)
    summary = {"kind": "faults", "letter": letter,
               "time": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "baseline": baseline.runs,
               "where": where(sandbox, baseline.python), "baseline_run_again": baseline.run_again}
    for entry in baseline.run_again:
        print(f"{letter} baseline: {entry}")
    if baseline.problem:
        print(f"{letter} baseline: {baseline.problem}; no faults assessed")
        summary["problem"] = baseline.problem
        code = 5
    else:
        passed = sorted(t for t, outcome in baseline.outcomes.items() if outcome == "passed")
        print(_baseline_line(letter, baseline, passed))
        with open(program, encoding="utf-8", errors="surrogateescape") as handle:
            text = handle.read()
        found, code = {}, 0
        scratch = tempfile.mkdtemp(prefix="exam-faults-")
        try:
            for fault in faults:
                def run_planted(planted, number=fault.number):
                    copy = os.path.join(scratch, f"fault-{number}")
                    copy_folder(attempt, copy)
                    os.chmod(os.path.join(copy, settings.program), 0o644)
                    with open(os.path.join(copy, settings.program), "w", encoding="utf-8", errors="surrogateescape") as out:
                        out.write(planted)
                    return run_suite(Suite(f"fault-{number}", copy, program, program_inside=True),
                                     settings, test_folder, sandbox, results)

                outcome, words = assess(fault, text, passed, run_planted, settings.time_limit)
                found[str(fault.number)] = outcome
                for entry in outcome.get("run_again", []):
                    print(f"{letter} fault {fault.number}: {entry}")
                print(f"{letter} fault {fault.number}: {words}")
                if outcome["result"] == "planted wrongly":
                    code = 4
        finally:
            shutil.rmtree(scratch)
        plantable = sum(1 for o in found.values()
                        if o["result"] not in ("not plantable", "planted wrongly"))
        caught = sum(1 for o in found.values() if o["result"] == "caught")
        hung = sum(1 for o in found.values() if o["result"] == "hung")
        said = f"; {hung} hung twice, which says nothing of the tests" if hung else ""
        print(f"{letter}: {caught} of {plantable} plantable faults caught{said}")
        warn_launcher(letter, results)
        summary.update({"passed_baseline": passed, "faults": found, "caught": caught,
                        "plantable": plantable, **({"hung": hung} if hung else {})})
    with open(os.path.join(results, "summary.json"), "x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=1, sort_keys=True)
    return code


def faults(test_folder, letters, settings, now, sandbox):
    check_can_run(settings, test_folder, sandbox)
    files = {letter: read_faults(os.path.join(test_folder, "faults", letter + ".json"))
             for letter in letters}
    codes = []
    for letter in letters:
        try:
            codes.append(_letter(test_folder, letter, files[letter], settings, now, sandbox))
        except Refused as reason:
            codes.append(3)
            print(f"exam: {letter} refused: {reason}", file=sys.stderr)
        sys.stdout.flush()
    for code in (3, 5, 4):
        if code in codes:
            return code
    return 0
