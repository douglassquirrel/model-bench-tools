"""exam run for a task on a tree: an answer's given tests, what it breaks, and the kept-back tests, kept apart (PLAN.md, "exam
for a task on a tree, with pytest", step 2). Nothing about a kept-back test but how many pass goes anywhere but into
kept-back.json and those runs' own output: the rest could be handed to a maker."""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field

from modelbenchtools.errors import ExamError
from modelbenchtools.receive import Refused
from modelbenchtools.run import new_results_folder, verify_received
from modelbenchtools.task import _files, file_of, task_sum
from modelbenchtools.taskform import check_form, form_line, measure_form
from modelbenchtools.taskproof import kept_back_layer
from modelbenchtools.treerun import check_task_can_run, run_to_its_end, run_tree, tree_with, twice
from modelbenchtools.where import where

FAULTS = "faults-for-the-maker.md"
NOT_RUN = "not run"
# exam's exit when this machine could not mark an answer.
NOT_MARKED = 6
# What is said of each kind of run: its name, that it came to its end, that it does so.
SUITE = ("the suite", "it came to its end", "it comes to its end")
KEPT_BACK = ("kept-back tests", "they came to their end", "they come to their end")
# An object's address differs from run to run: without it the same fault always reads the same.
_ADDRESS = re.compile(r"\bat 0x[0-9a-f]+")


@dataclass
class Sorted:
    """Some tests' outcomes for an answer: passed, failing (each with its outcome), unsteady."""

    passed: list[str] = field(default_factory=list)
    fail: dict[str, str] = field(default_factory=dict)
    unsteady: list[str] = field(default_factory=list)


def sort_out(tests, outcome):
    found = Sorted()
    for test in tests:
        said = outcome(test)
        if said == "passed":
            found.passed.append(test)
        elif said == "unsteady":
            found.unsteady.append(test)
        else:
            found.fail[test] = said
    return found


def find_proof(task):
    """(path in the task folder, summary) of the newest proof of this very task."""
    folder, wanted = os.path.join(task.folder, "results", "prove"), task_sum(task)
    for name in sorted(os.listdir(folder), reverse=True) if os.path.isdir(folder) else []:
        try:
            with open(os.path.join(folder, name, "summary.json"), encoding="utf-8") as handle:
                found = json.load(handle)
        except (OSError, ValueError):
            continue
        if found.get("proven") is True and found.get("task") == wanted:
            return f"results/prove/{name}", found
    raise ExamError("no proof of this task as it is now: run exam prove first (a proof made before the task changed "
                    "does not count).", 2)


def _same_python(proof, ran):
    before = proof["where"]["python"]
    if ran.python and ran.python != before:
        raise ExamError(f"the proof was made under Python {before}, and this is {ran.python}: run exam prove here "
                        "first.", 2)


class NotMarked(Exception):
    """This machine could not bring the tests to their end, whatever was in place: why."""


def _settle(task, what, ran, sandbox, results, *layers):
    """For a run that did not come to its end, twice: the known good change in the answer's place, once, in the same files. Where that does not come to its
    end either it is this machine that cannot, and nothing is marked; where it does, it was the answer. layers: laid over the tree too."""
    raw = "good-kept-back.txt" if layers else "good-suite.txt"
    with tree_with(task, (os.path.join(task.folder, "good"), task.good), *layers) as tree:
        good = run_tree(task, tree, sandbox, os.path.join(results, raw), ran.files)
    if good.problem:
        raise NotMarked(f"{what[0]} {ran.said()}, twice, and with the known good change too ({raw}), so it is this machine's trouble and not the "
                        f"answer's. Mark it again when the machine is less busy. What was printed is in {os.path.relpath(results, task.folder)}.")


def _say_how_it_ended(letter, what, ran):
    """Says it of a run that did not come to its end at once, and nothing of one that did."""
    name, came, comes = what
    if ran.problem:
        print(f"{letter} {name} {ran.said()}" + (f", twice; with the known good change {comes}" if ran.first_try else ""))
    elif ran.first_try:
        print(f"{letter} {name} {ran.first_try}; run once more, {came}")


def _run_suite(task, attempt, names, proof, sandbox, results):
    """(the run, or the one that did not end; each test's outcome over both, or None). The whole suite once; then only the files that hold a
    given test, or one that passed before the change and did not now."""
    given, rest = proof["suite"]["given"], proof["suite"]["rest"]
    with tree_with(task, (attempt, names)) as tree:
        first = run_to_its_end(task, tree, sandbox, os.path.join(results, "suite-1.txt"))
        _same_python(proof, first)
        if first.problem:
            return first, None
        again = given + [test for test in rest if first.outcomes.get(test) != "passed"]
        files = sorted({file_of(test) for test in again})
        second = run_to_its_end(task, tree, sandbox, os.path.join(results, "suite-2.txt"), files)
    if second.problem:
        return second, None

    def outcome(test):
        once = first.outcomes.get(test, NOT_RUN)
        return once if file_of(test) not in files or second.outcomes.get(test, NOT_RUN) == once else "unsteady"

    first.why = {**second.why, **first.why}
    first.first_try = first.first_try or second.first_try
    return first, outcome


def _run_kept_back(task, attempt, names, proof, sandbox, results, suite_ended):
    """(the run, the kept-back tests' counts for summary.json); their names go in kept-back.json. After a suite that the answer keeps from its end, it is
    known that the answer can do that, so these are neither run again nor tried with the good change."""
    tests, layer = proof["kept_back"]["given"] + proof["kept_back"]["rest"], kept_back_layer(task)
    with tree_with(task, (attempt, names), layer) as tree:
        ran = twice(task, tree, sandbox, results, "kept-back", sorted({file_of(test) for test in tests}),
                    run_to_its_end if suite_ended else run_tree)
    if ran.problem and suite_ended:
        _settle(task, KEPT_BACK, ran, sandbox, results, layer)
    found = Sorted() if ran.problem else sort_out(tests, lambda test: ran.outcomes.get(test, NOT_RUN))
    _write_json(os.path.join(results, "kept-back.json"), {
        "problem": ran.said(), "pass": found.passed, "fail": found.fail, "unsteady": found.unsteady,
        "why": {test: ran.why[test] for test in found.fail if test in ran.why}, "not_collected": ran.not_collected})
    return ran, {"problem": ran.said(), "pass": len(found.passed), "fail": len(found.fail),
                 "unsteady": len(found.unsteady)}


def _write_json(path, found):
    with open(path, "x", encoding="utf-8") as handle:
        json.dump(found, handle, indent=1, sort_keys=True)


def _items(faults, why):
    lines = []
    for test, said in faults.items():
        lines += ["", f"- `{test}`" + (f" ({said})" if said else "")]
        text = _ADDRESS.sub("at ADDRESS", why.get(test, ""))[:2000]
        if text:
            lines += ["", *[f"      {line}".rstrip() for line in text.splitlines()]]
    return lines


def faults_text(ran, given, broken, not_collected):
    """The faults in plain words, for a mend: only from runs of the suite the maker's own tree holds."""
    lines = ["# What is still wrong", ""]
    if ran.problem:
        lines.append("The repository's tests did not come to an end with your change in place: "
                     f"{ran.problem} ({ran.detail}).")
        return "\n".join(lines) + "\n"
    lines.append("The repository's tests were run with your change in place.")
    for title, faults, why in (
            ("pytest could not read these test files, so their tests did not run:", dict.fromkeys(not_collected, ""),
             not_collected),
            ("These tests should pass with the change, and do not:", given, ran.why),
            ("These tests passed before your change, and do not now:", broken, ran.why)):
        if faults:
            lines += ["", title, *_items(faults, why)]
    return "\n".join(lines) + "\n"


def _listed(faults):
    return ", ".join(f"{test} ({said})" for test, said in faults.items())


def _say(letter, given, rest, not_collected, total):
    failing = f"; not passing: {_listed(given.fail)}" if given.fail else ""
    print(f"{letter} given tests: {len(given.passed)} of {total} pass{failing}")
    if rest.fail:
        count = len(rest.fail)
        print(f"{letter} the rest of the suite: {count} that passed before {'does' if count == 1 else 'do'} not now: "
              f"{_listed(rest.fail)}")
    elif rest.unsteady:
        steady = len(rest.passed)
        print(f"{letter} the rest of the suite: {steady} of {steady + len(rest.unsteady)} that passed before still pass, {len(rest.unsteady)} unsteady")
    else:
        print(f"{letter} the rest of the suite: all {len(rest.passed)} that passed before still pass")
    if not_collected:
        print(f"{letter} could not be collected: "
              + ", ".join(f"{name} ({why})" for name, why in not_collected.items()))
    if given.unsteady + rest.unsteady:
        print(f"{letter} unsteady, counted neither way: {', '.join(given.unsteady + rest.unsteady)}")


def _say_kept_back(letter, kept):
    if kept is None:
        print(f"{letter} kept-back tests: none in this task")
    elif not kept["problem"]:
        unsteady = f", {kept['unsteady']} unsteady" if kept["unsteady"] else ""
        print(f"{letter} kept-back tests: {kept['pass']} of {kept['pass'] + kept['fail'] + kept['unsteady']} pass"
              + unsteady)


def _changed(task, attempt, names):
    """The answer's files that are not, byte for byte, the tree's own."""
    def read(path):
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as handle:
            return handle.read()

    return [name for name in names if read(os.path.join(attempt, name)) != read(os.path.join(task.tree, name))]


def check_attempt(task, letter):
    """(the answer's folder, its files), as received and none that it may not change."""
    attempt = verify_received(task.folder, letter)
    names = _files(attempt, "attempts/" + letter)
    other = next((name for name in names if name not in task.may_change), None)
    if other:
        raise Refused(f"attempts/{letter}/{other} is not a file an answer may change (MAY_CHANGE)")
    return attempt, names


def _mark(task, letter, proof_path, proof, now, sandbox):
    attempt, names = check_attempt(task, letter)
    results = new_results_folder(task.folder, letter, now)
    changed = _changed(task, attempt, names)
    if not changed:
        print(f"{letter} changes nothing: each of its files is as it was in the tree")
    ran, outcome = _run_suite(task, attempt, names, proof, sandbox, results)
    given = sort_out(proof["suite"]["given"], outcome) if outcome else Sorted()
    rest = sort_out(proof["suite"]["rest"], outcome) if outcome else Sorted()
    missing = {file_of(test) for test in [*given.fail, *rest.fail]}
    not_collected = {name: why for name, why in sorted(ran.not_collected.items()) if name in missing}
    if ran.problem:
        _settle(task, SUITE, ran, sandbox, results)
    endings = [(SUITE, ran)]
    _say_how_it_ended(letter, SUITE, ran)
    if not ran.problem:
        _say(letter, given, rest, not_collected, len(proof["suite"]["given"]))
    kept = None
    if proof["kept_back"]:
        ran_kept_back, kept = _run_kept_back(task, attempt, names, proof, sandbox, results, not ran.problem)
        endings.append((KEPT_BACK, ran_kept_back))
        _say_how_it_ended(letter, KEPT_BACK, ran_kept_back)
    _say_kept_back(letter, kept)
    form = measure_form(task, attempt, names, changed, sandbox, results)
    if form:
        print(f"{letter} form: {form_line(form)}")
    faulty = bool(ran.problem or given.fail or rest.fail)
    if faulty:
        path = os.path.join(results, FAULTS)
        with open(path, "x", encoding="utf-8") as handle:
            handle.write(faults_text(ran, given.fail, rest.fail, not_collected))
        print(f"{letter}: faults fit for the maker in {path}")
    _write_json(os.path.join(results, "summary.json"), {
        "letter": letter, "kind": "task", "time": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "attempt": f"attempts/{letter}",
        "changed": changed, "passes": False if faulty else None if given.unsteady else True,
        "suite": {"problem": ran.said(), "given": {"pass": given.passed, "fail": given.fail, "unsteady": given.unsteady},
                  "broken": rest.fail, "unsteady": rest.unsteady, "not_collected": not_collected},
        "run_again": [f"{what[0]} {each.first_try}" for what, each in endings if each.first_try and not each.problem],
        "kept_back": kept, "form": form, "faults_for_the_maker": FAULTS if faulty else None, "proof": proof_path,
        "where": {**where(sandbox, ran.python), "pytest": ran.pytest}})
    print(f"{letter}: results in {results}")
    return not (ran.problem or (kept and kept["problem"]))


def run_task(task, letters, now, sandbox):
    check_task_can_run(task, sandbox)
    check_form(task)
    proof_path, proof = find_proof(task)
    refused = not_marked = unfinished = 0
    for letter in letters:
        try:
            unfinished += not _mark(task, letter, proof_path, proof, now, sandbox)
        except Refused as reason:
            refused += 1
            print(f"exam: {letter} refused: {reason}", file=sys.stderr)
        except NotMarked as reason:
            not_marked += 1
            print(f"exam: {letter} is not marked: {reason}", file=sys.stderr)
        sys.stdout.flush()
    return 3 if refused else NOT_MARKED if not_marked else 5 if unfinished else 0
