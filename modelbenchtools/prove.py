"""exam prove: the kept-back tests fail on an empty program, pass on the throwaway program, and
catch each fault planted in it (PLAN.md, "exam prove")."""

import json
import os
import shutil
import sys
import tempfile

from modelbenchtools.errors import ExamError
from modelbenchtools.faults import PlantedWrongly, plant, read_faults
from modelbenchtools.run import new_results_folder
from modelbenchtools.suites import Suite, check_can_run, run_suite


def _suite(kind, test_folder, settings, program):
    return Suite(kind, os.path.join(test_folder, "kept-back"), program,
                 modules=settings.kept_back_tests)


def _must_finish(name, result):
    if result.problem:
        raise ExamError(f"the {name} program's run {result.problem}; nothing is proven.", 5)


def _empty(test_folder, settings, sandbox_exec, results, scratch):
    program = os.path.join(scratch, "empty", settings.program)
    os.mkdir(os.path.dirname(program))
    open(program, "w").close()
    result = run_suite(_suite("empty", test_folder, settings, program), settings, test_folder,
                       sandbox_exec, results)
    _must_finish("empty", result)
    total = len(result.outcomes)
    standing = sorted(test for test, outcome in result.outcomes.items()
                      if outcome not in ("failed", "error"))
    if not standing:
        print(f"empty program: all {total} kept-back tests fail")
        return result, True
    print(f"empty program: {len(standing)} of {total} kept-back tests do not fail, which proves "
          f"nothing: {', '.join(standing)}")
    return result, False


def _throwaway(test_folder, settings, sandbox_exec, results, program):
    result = run_suite(_suite("throwaway", test_folder, settings, program), settings,
                       test_folder, sandbox_exec, results)
    _must_finish("throwaway", result)
    total = len(result.outcomes)
    passed = sorted(t for t, outcome in result.outcomes.items() if outcome == "passed")
    if total and len(passed) == total:
        print(f"throwaway program: all {total} kept-back tests pass, twice")
        return result, passed, True
    others = sorted(t for t in result.outcomes if t not in passed)
    print(f"throwaway program: {len(passed)} of {total} kept-back tests pass in both runs; "
          f"not passing: {', '.join(others)}")
    return result, passed, False


def _fault(fault, text, passed, test_folder, settings, sandbox_exec, results, scratch):
    """The fault's result (caught, not caught, planted wrongly, not plantable, hung), and the
    line to print."""
    if fault.not_plantable:
        return {"result": "not plantable", "reason": fault.not_plantable}, (
            f"not plantable: {fault.not_plantable}")
    try:
        planted = plant(text, fault)
    except PlantedWrongly as reason:
        return {"result": "planted wrongly", "reason": str(reason)}, f"planted wrongly: {reason}"
    program = os.path.join(scratch, f"fault-{fault.number}", settings.program)
    os.mkdir(os.path.dirname(program))
    with open(program, "w", encoding="utf-8") as handle:
        handle.write(planted)
    result = run_suite(_suite(f"fault-{fault.number}", test_folder, settings, program), settings,
                       test_folder, sandbox_exec, results)
    if result.problem:
        return {"result": "hung", "reason": result.problem}, (
            f"hung (over {settings.time_limit} seconds)")
    caught_by = sorted(t for t in passed if result.outcomes.get(t) in ("failed", "error"))
    if caught_by:
        return {"result": "caught", "by": caught_by}, f"caught by {', '.join(caught_by)}"
    return {"result": "not caught"}, "NOT CAUGHT"


def prove(test_folder, settings, now, sandbox_exec):
    check_can_run(settings, test_folder, sandbox_exec)
    throwaway = os.path.join(test_folder, "throwaway", settings.program)
    if not os.path.isfile(throwaway):
        raise ExamError(f"no throwaway program at {throwaway}; write it first.", 2)
    faults = read_faults(os.path.join(test_folder, "faults", "throwaway.json"))
    with open(throwaway, encoding="utf-8") as handle:
        text = handle.read()
    results = new_results_folder(test_folder, "prove", now)
    scratch = tempfile.mkdtemp(prefix="exam-prove-")
    try:
        _empty_result, empty_ok = _empty(test_folder, settings, sandbox_exec, results, scratch)
        _thrown, passed, throwaway_ok = _throwaway(test_folder, settings, sandbox_exec, results,
                                                   throwaway)
        reasons = []
        if not empty_ok:
            reasons.append("a test does not fail on the empty program")
        if not throwaway_ok:
            reasons.append("a test does not pass on the throwaway program")
        found = {}
        for fault in faults:
            outcome, line = _fault(fault, text, passed, test_folder, settings, sandbox_exec,
                                   results, scratch)
            found[str(fault.number)] = outcome
            print(f"fault {fault.number}: {line}")
            if outcome["result"] != "caught":
                reasons.append(f"fault {fault.number} {outcome['result']}")
    finally:
        shutil.rmtree(scratch)
    summary = {"time": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "proven": not reasons,
               "empty_program_fails": empty_ok, "throwaway_program_passes": throwaway_ok,
               "faults": found, "reasons": reasons}
    with open(os.path.join(results, "summary.json"), "x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=1, sort_keys=True)
    if reasons:
        print("NOT PROVEN: " + "; ".join(reasons) + ".")
    else:
        print("PROVEN: the kept-back tests fail on the empty program, pass on the throwaway "
              "program, and catch every fault.")
    sys.stdout.flush()
    return 4 if reasons else 0
