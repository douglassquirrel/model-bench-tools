"""exam prove for a task on a tree: the named tests fail before the change and pass with the known good one, and nothing
else breaks (PLAN.md, "exam for a task on a tree, with pytest")."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field

from modelbenchtools.run import new_results_folder
from modelbenchtools.task import _files, file_of, task_sum
from modelbenchtools.treerun import check_task_can_run, must_finish, tree_with, twice
from modelbenchtools.where import where


@dataclass
class Judged:
    """given: the named tests that fail before and pass after. rest: those that pass both times. skipped: those pytest
    skips, or expects to fail, wherever they ran. left_out: those that do none of these steadily. Neither says anything of an
    answer. reasons: why the task is not proven."""

    given: list[str] = field(default_factory=list)
    rest: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def names_it(name, test):
    return test == name or test.startswith((name + "::", name + "["))


def _named(name, before, after, found):
    """The tests a name means, those that fail before the change; what is wrong with them goes in found.reasons."""
    tests = sorted(test for test in after if names_it(name, test))
    if not tests:
        found.reasons.append(f"{name} finds no test")
    # Not run before: its file could not be collected, for want of what the change adds.
    failing = [test for test in tests if before.get(test, "failed") in ("failed", "error")]
    if "::" in name:
        found.reasons += [f"{test} does not fail before the change ({before[test]})"
                          for test in tests if test not in failing]
    elif tests and not failing:
        found.reasons.append(f"no test in {name} fails before the change")
    found.reasons += [f"{test} does not pass with the good change ({after[test]})"
                      for test in failing if after[test] != "passed"]
    return failing


def judge(names, before, after):
    """before, after: each test's outcome on the tree as it was, and with the good change."""
    found = Judged()
    given = {test for name in names for test in _named(name, before, after, found)}
    found.given = sorted(given)
    for test in sorted(set(before) | set(after)):
        then, now = before.get(test), after.get(test)
        if test in given:
            continue
        if then == now == "passed":
            found.rest.append(test)
        elif then == "passed" and now != "unsteady":
            found.reasons.append(f"{test} passed before and does not with the good change ({now or 'not run'})")
        elif {then, now} <= {"skipped", None}:
            found.skipped.append(test)
        else:
            found.left_out.append(test)
    return found


def _verb(count, one, many):
    return f"{count} {one if count == 1 else many}"


def _say_not_collected(ran, when):
    if ran.not_collected:
        listed = ", ".join(f"{name} ({why})" for name, why in sorted(ran.not_collected.items()))
        print(f"could not be collected {when}: {listed}")


def _say_named(label, tests):
    print(f"{label}: " + _verb(len(tests), "fails before the change and passes with the good one, twice",
                               "fail before the change and pass with the good one, twice"))


def _suite(task, sandbox, results):
    """The whole suite, on the tree a maker sees."""
    with tree_with(task) as tree:
        before = twice(task, tree, sandbox, results, "before")
    must_finish("the suite before the change", before, results, "nothing is proven")
    with tree_with(task, (os.path.join(task.folder, "good"), task.good)) as tree:
        after = twice(task, tree, sandbox, results, "good")
    must_finish("the suite with the good change", after, results, "nothing is proven")
    found = judge(task.given_tests, before.outcomes, after.outcomes)
    found.reasons += [f"the kept-back {test} is in the tree, where a maker would see it"
                      for test in sorted(after.outcomes) if any(names_it(name, test) for name in task.kept_back_tests)]
    _say_not_collected(before, "before the change")
    _say_not_collected(after, "with the good change")
    return found, after


def kept_back_layer(task):
    folder = os.path.join(task.folder, "kept-back")
    return folder, _files(folder, "kept-back")


def _kept_back(task, sandbox, results):
    """The kept-back tests, laid over a copy of the tree of their own. Only the tests named are judged."""
    files, layer = sorted({file_of(name) for name in task.kept_back_tests}), kept_back_layer(task)
    ran = []
    for name, when, layers in (("kept-back-before", "before the change", [layer]),
                               ("kept-back-good", "with the good change",
                                [(os.path.join(task.folder, "good"), task.good), layer])):
        with tree_with(task, *layers) as tree:
            both = twice(task, tree, sandbox, results, name, files)
        must_finish(f"the kept-back tests' run {when}", both, results, "nothing is proven")
        ran.append({test: outcome for test, outcome in both.outcomes.items()
                    if any(names_it(each, test) for each in task.kept_back_tests)})
    found = judge(task.kept_back_tests, *ran)
    found.reasons = [f"kept back: {reason}" for reason in found.reasons]
    return found


def _shown(found):
    return {"given": found.given, "rest": found.rest, "skipped": found.skipped, "left_out": found.left_out}


def prove_task(task, now, sandbox):
    check_task_can_run(task, sandbox)
    results = new_results_folder(task.folder, "prove", now)
    suite, ran = _suite(task, sandbox, results)
    kept = _kept_back(task, sandbox, results) if task.kept_back_tests else None
    reasons = suite.reasons + (kept.reasons if kept else [])
    _say_named("given tests", suite.given)
    if kept:
        _say_named("kept-back tests", kept.given)
    else:
        print("kept-back tests: none in this task")
    print("the rest of the suite: " + _verb(len(suite.rest), "passes before the change and with the good one",
                                            "pass before the change and with the good one"))
    skipped = suite.skipped + (kept.skipped if kept else [])
    if skipped:
        print("left out of the marks, since pytest skips them both times, or expects them to fail: " + ", ".join(skipped))
    left_out = suite.left_out + (kept.left_out if kept else [])
    if left_out:
        print("left out of the marks, since they do not pass steadily both before and with the good change: "
              + ", ".join(left_out))
    summary = {"time": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "proven": not reasons, "reasons": reasons,
               "task": task_sum(task), "suite": _shown(suite), "kept_back": _shown(kept) if kept else None,
               "where": {**where(sandbox, ran.python), "pytest": ran.pytest}}
    with open(os.path.join(results, "summary.json"), "x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=1, sort_keys=True)
    print(f"results in {results}")
    if reasons:
        print("NOT PROVEN: " + "; ".join(reasons) + ".")
    else:
        print("PROVEN: the named tests fail before the change and pass with the good one, and nothing else breaks.")
    sys.stdout.flush()
    return 4 if reasons else 0
