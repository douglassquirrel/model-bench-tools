"""exam prove: the kept-back tests fail on an empty program, pass on the throwaway program, and
catch each fault planted in it (PLAN.md, "exam prove")."""

import json
import os
import shutil
import sys
import tempfile

from modelbenchtools.errors import ExamError
from modelbenchtools.faults import assess, read_faults
from modelbenchtools.run import PROVEN_TESTS, kept_back_sum, new_results_folder
from modelbenchtools.suites import Suite, check_can_run, run_suite, say_refused, warn_launcher
from modelbenchtools.where import where


def _suite(kind, test_folder, settings, program):
    return Suite(kind, os.path.join(test_folder, "kept-back"), program,
                 modules=settings.kept_back_tests)


def _must_finish(name, result):
    if result.problem:
        raise ExamError(f"the {name} program's run {result.problem}; nothing is proven.", 5)


def _say_again(name, result):
    said = [f"{name} program: {entry}" for entry in result.run_again]
    for line in said:
        print(line)
    return said


def _empty(test_folder, settings, sandbox, results, scratch):
    program = os.path.join(scratch, "empty", settings.program)
    os.mkdir(os.path.dirname(program))
    open(program, "w").close()
    result = run_suite(_suite("empty", test_folder, settings, program), settings, test_folder,
                       sandbox, results)
    _must_finish("empty", result)
    _say_again("empty", result)
    total = len(result.outcomes)
    listed = set(settings.empty_may_pass)
    standing = sorted(test for test, outcome in result.outcomes.items()
                      if outcome not in ("failed", "error"))
    allowed = [test for test in standing if test in listed]
    standing = [test for test in standing if test not in listed]
    failing_listed = sorted(test for test in listed if test not in allowed)
    ok = not standing
    if ok:
        others = " other" if allowed else ""
        print(f"empty program: all {total - len(allowed)}{others} kept-back tests fail")
    else:
        print(f"empty program: {len(standing)} of {total} kept-back tests do not fail, which "
              f"proves nothing: {', '.join(standing)}")
    if allowed:
        print(f"allowed to pass on the empty program: {', '.join(allowed)}")
    if failing_listed:
        print(f"listed but fails on the empty program: {', '.join(failing_listed)}")
    return result, ok


def _throwaway(test_folder, settings, sandbox, results, program):
    result = run_suite(_suite("throwaway", test_folder, settings, program), settings,
                       test_folder, sandbox, results)
    _must_finish("throwaway", result)
    _say_again("throwaway", result)
    total = len(result.outcomes)
    passed = sorted(t for t, outcome in result.outcomes.items() if outcome == "passed")
    if total and len(passed) == total:
        print(f"throwaway program: all {total} kept-back tests pass, twice")
        return result, passed, True
    others = sorted(t for t in result.outcomes if t not in passed)
    print(f"throwaway program: {len(passed)} of {total} kept-back tests pass in both runs; "
          f"not passing: {', '.join(others)}")
    return result, passed, False


def _fault(fault, text, passed, test_folder, settings, sandbox, results, scratch):
    def run_planted(planted):
        program = os.path.join(scratch, f"fault-{fault.number}", settings.program)
        os.mkdir(os.path.dirname(program))
        with open(program, "w", encoding="utf-8") as handle:
            handle.write(planted)
        return run_suite(_suite(f"fault-{fault.number}", test_folder, settings, program),
                         settings, test_folder, sandbox, results)

    return assess(fault, text, passed, run_planted, settings.time_limit)


def prove(test_folder, settings, now, sandbox):
    check_can_run(settings, test_folder, sandbox)
    say_refused(settings)
    throwaway = os.path.join(test_folder, "throwaway", settings.program)
    if not os.path.isfile(throwaway):
        raise ExamError(f"no throwaway program at {throwaway}; write it first.", 2)
    faults = read_faults(os.path.join(test_folder, "faults", "throwaway.json"))
    with open(throwaway, encoding="utf-8") as handle:
        text = handle.read()
    results = new_results_folder(test_folder, "prove", now)
    scratch = tempfile.mkdtemp(prefix="exam-prove-")
    try:
        emptied, empty_ok = _empty(test_folder, settings, sandbox, results, scratch)
        thrown, passed, throwaway_ok = _throwaway(test_folder, settings, sandbox, results,
                                                  throwaway)
        if throwaway_ok:
            with open(os.path.join(results, PROVEN_TESTS), "x", encoding="utf-8") as handle:
                json.dump({"sum": kept_back_sum(test_folder), "tests": passed}, handle, indent=1)
        reasons = []
        if not empty_ok:
            reasons.append("a test does not fail on the empty program")
        if not throwaway_ok:
            reasons.append("a test does not pass on the throwaway program")
        found = {}
        for fault in faults:
            outcome, line = _fault(fault, text, passed, test_folder, settings, sandbox,
                                   results, scratch)
            found[str(fault.number)] = outcome
            for entry in outcome.get("run_again", []):
                print(f"fault {fault.number}: {entry}")
            print(f"fault {fault.number}: {line}")
            if outcome["result"] != "caught":
                reasons.append(f"fault {fault.number} {outcome['result']}")
    finally:
        shutil.rmtree(scratch)
    summary = {"time": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "proven": not reasons,
               "empty_program_fails": empty_ok, "throwaway_program_passes": throwaway_ok,
               "run_again": [f"{name} program: {entry}" for name, result in (("empty", emptied), ("throwaway", thrown)) for entry in result.run_again],
               "faults": found, "reasons": reasons, "where": where(sandbox, thrown.python)}
    with open(os.path.join(results, "summary.json"), "x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=1, sort_keys=True)
    warn_launcher("prove", results)
    if reasons:
        print("NOT PROVEN: " + "; ".join(reasons) + ".")
    else:
        print("PROVEN: the kept-back tests fail on the empty program, pass on the throwaway "
              "program, and catch every fault.")
    sys.stdout.flush()
    return 4 if reasons else 0
