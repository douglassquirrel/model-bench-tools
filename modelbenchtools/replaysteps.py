"""A replay's steps, in their order, and its record: what it began with, and each step that has ended (PLAN.md, "replay").
The record is what lets a run that was cut carry on: a step with no line is still to be done; one with a line never is again."""

from __future__ import annotations

import json
import os
from typing import NamedTuple

from modelbenchtools.errors import ExamError

ASK, MARK = "ask", "mark"
STEPS, BEGAN, LOCK = "steps.jsonl", "replay.json", "lock"
# A maker has letters for its first answer and two mends, whatever MENDS is.
ROUNDS = 3
# Where things are and how much may be spent may change in the middle of a replay; what makes an answer may not.
MAY_CHANGE = ("USD_CEILING", "CARD_SECONDS_CEILING", "SETTINGS", "LMT_CODE", "LMT_PROFILES", "CLAUDE")
MAY_CHANGE_FOR_A_MAKER = "CALL_USD_"


class Step(NamedTuple):
    """round: 0 for the first answer, 1 and 2 for the mends. do: ask or mark."""

    maker: str
    round: int
    do: str
    task: str


def in_order(makers, mends, tasks):
    """Every step there can be: a maker at a time, and all its answers of a round before their marks."""
    return [Step(maker, number, do, task)
            for maker in makers for number in range(mends + 1) for do in (ASK, MARK) for task in tasks]


def letter_of(maker, number):
    """The letter exam marks an answer under: maker is its place in MAKERS. A, B, C are the first maker's."""
    count = maker * ROUNDS + number
    return (chr(ord("A") + count // 26 - 1) if count >= 26 else "") + chr(ord("A") + count % 26)


class Lines:
    """A file that only grows, a JSON object a line, each on the disk once add returns. read is called with each object there is, and
    raises when it is not one replay wrote."""

    def __init__(self, path, what, read):
        self.path = path
        data = b""
        if os.path.exists(self.path):
            with open(self.path, "rb") as handle:
                data = handle.read()
        # What follows the last line's end was cut short as it was written, and does not count.
        self.end = data.rfind(b"\n") + 1
        for number, line in enumerate(data[:self.end].split(b"\n")[:-1], start=1):
            try:
                read(json.loads(line))
            except (ValueError, KeyError, TypeError, AttributeError):
                raise ExamError(f"{path}, line {number}, is not {what} replay wrote: put the file back as it was, or begin again "
                                "with a new --work.", 2) from None

    def add(self, found):
        line = json.dumps(found, ensure_ascii=False) + "\n"
        with open(self.path, "r+b" if os.path.exists(self.path) else "xb") as handle:
            handle.seek(self.end)
            handle.truncate()
            handle.write(line.encode())
            handle.flush()
            os.fsync(handle.fileno())
            self.end = handle.tell()


class Record:
    """done: {step: what was kept of it}, for each step in work's steps.jsonl."""

    def __init__(self, work):
        self.done = {}
        self._lines = Lines(os.path.join(work, STEPS), "a step", self._read)

    def _read(self, found):
        step = Step(*(found.pop(name) for name in Step._fields))
        if step.do not in (ASK, MARK):
            raise ValueError(step.do)
        self.done[step] = found

    def add(self, step, found):
        """The step is done, and its files are in place: on record once this returns."""
        if step in self.done:
            raise ValueError(f"{step} is on record already")
        self._lines.add({**step._asdict(), **found})
        self.done[step] = found


def _changed_values(before, now):
    for name in sorted({*before, *now}):
        then, today = before.get(name), now.get(name)
        if then != today and name not in MAY_CHANGE and not name.startswith(MAY_CHANGE_FOR_A_MAKER):
            yield f"{name} was {'not given' if then is None else then} and is {'not given' if today is None else today}"


def _changed_parts(before, now, what):
    for name in sorted({*before, *now}):
        if name not in now:
            yield f"{what}{name} is gone"
        elif name not in before:
            yield f"{what}{name} is new"
        elif before[name] != now[name]:
            yield f"{what}{name} is not as it was"


def _differences(before, now):
    """What is not as it was, in words."""
    return [*_changed_values(before["releases"], now["releases"]), *_changed_values(before["settings"], now["settings"]),
            *_changed_parts(before["tasks"], now["tasks"], "the task "), *_changed_parts(before["texts"], now["texts"], "")]


def has_begun(work):
    return os.path.isfile(os.path.join(work, BEGAN))


def check_same(work, now):
    """Refuses (exit 28) a replay that began in work with anything else than now, as replayfolder.as_begun has it."""
    path = os.path.join(work, BEGAN)
    try:
        with open(path, encoding="utf-8") as handle:
            differences = _differences(json.load(handle), now)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ExamError(f"{path} cannot be read: put it back as it was, or begin again with a new --work.", 2) from None
    if differences:
        raise ExamError(f"this replay began otherwise: {'; '.join(differences)}. All its answers must be made alike: put "
                        "that back as it was, or begin again with a new --work.", 28)


def begin(work, now, when):
    """The replay begins in work, or goes on there if it is the same one."""
    if has_begun(work):
        check_same(work, now)
        return
    os.makedirs(work, exist_ok=True)
    path = os.path.join(work, BEGAN)
    with open(path + ".new", "w", encoding="utf-8") as handle:
        json.dump({"began": when, **now}, handle, indent=1, sort_keys=True, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(path + ".new", path)
