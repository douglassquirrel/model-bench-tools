"""Fault files, and planting a fault in a copy of a program (PLAN.md, "The fault file")."""

import json
from dataclasses import dataclass, field
from typing import List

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
    replacements: List[Replacement] = field(default_factory=list)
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
