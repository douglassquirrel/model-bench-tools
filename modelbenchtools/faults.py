"""Fault files, and planting a fault in a copy of a program (PLAN.md, "The fault file")."""

import json
from dataclasses import dataclass, field

from modelbenchtools.errors import ExamError


class PlantedWrongly(Exception):
    pass


@dataclass
class Replacement:
    find: str
    replace: str
    every: bool = False


@dataclass
class Fault:
    number: int
    replacements: list[Replacement] = field(default_factory=list)
    not_plantable: str = ""


def _refuse(path, problem):
    raise ExamError(f"{path}: {problem}; fix the fault file and run again.", 2)


def _replacement(path, number, item):
    if not isinstance(item, dict):
        _refuse(path, f"fault {number}: each replacement needs a find and a replace")
    for key in item:
        if key not in ("find", "replace", "every"):
            _refuse(path, f"fault {number}: unknown key {key}")
    find, replace = item.get("find"), item.get("replace")
    if not isinstance(find, str) or not find or not isinstance(replace, str):
        _refuse(path, f"fault {number}: each replacement needs a find and a replace")
    every = item.get("every", False)
    if not isinstance(every, bool):
        _refuse(path, f"fault {number}: every must be true or false")
    return Replacement(find, replace, every)


def _fault(path, item, seen):
    number = item.get("number") if isinstance(item, dict) else None
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        _refuse(path, "each fault number must be a whole number, 1 or more")
    if number in seen:
        _refuse(path, f"fault {number} is given twice")
    seen.add(number)
    for key in item:
        if key not in ("number", "replacements", "not_plantable"):
            _refuse(path, f"fault {number}: unknown key {key}")
    replacements = item.get("replacements")
    reason = item.get("not_plantable")
    has_replacements = isinstance(replacements, list) and len(replacements) > 0
    has_reason = isinstance(reason, str) and reason != ""
    if has_replacements == has_reason or ("replacements" in item and "not_plantable" in item):
        _refuse(path, f"fault {number} needs replacements or not_plantable (with a reason), "
                "one of the two")
    if has_reason:
        return Fault(number, not_plantable=reason)
    return Fault(number, [_replacement(path, number, r) for r in replacements])


def read_faults(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        raise ExamError(f"no fault file at {path}; write the faults to plant first.", 2) from None
    except ValueError as error:
        _refuse(path, f"it is not JSON ({error})")
    if not isinstance(data, dict) or not isinstance(data.get("faults"), list):
        _refuse(path, 'it must be {"faults": [...]}')
    seen = set()
    return [_fault(path, item, seen) for item in data["faults"]]


def plant(text, fault):
    for replacement in fault.replacements:
        found = text.count(replacement.find)
        if found == 0 or (found > 1 and not replacement.every):
            raise PlantedWrongly(f"{replacement.find!r} found {found} times")
        text = text.replace(replacement.find, replacement.replace)
    return text


def assess(fault, text, passed, run_planted, time_limit):
    """One fault's result (caught, not caught, planted wrongly, not plantable, hung, did not finish) and the words
    to print. passed: the tests that passed in both runs before planting. run_planted(text): runs
    the tests on a program with that text, returning a SuiteResult."""
    if fault.not_plantable:
        return {"result": "not plantable", "reason": fault.not_plantable}, (
            f"not plantable: {fault.not_plantable}")
    try:
        planted = plant(text, fault)
    except PlantedWrongly as reason:
        return {"result": "planted wrongly", "reason": str(reason)}, f"planted wrongly: {reason}"
    result = run_planted(planted)
    found, words = _judged(result, passed, time_limit)
    return ({**found, "run_again": result.run_again} if result.run_again else found), words


def _judged(result, passed, time_limit):
    if result.problem:
        if result.problem.startswith("hung"):
            return {"result": "hung", "reason": result.problem}, f"hung (over {time_limit} seconds)"
        return {"result": "did not finish", "reason": result.problem}, result.problem
    # A test that is not there at all, though it passed before planting, was lost with its file or its class: the suite is red.
    lost = sorted(t for t in passed if t not in result.outcomes)
    caught_by = sorted([*lost, *(t for t in passed if result.outcomes.get(t) in ("failed", "error"))])
    if caught_by:
        words = ", ".join(t + (" (did not run)" if t in lost else "") for t in caught_by)
        return {"result": "caught", "by": caught_by, **({"did_not_run": lost} if lost else {})}, f"caught by {words}"
    return {"result": "not caught"}, "NOT CAUGHT"
