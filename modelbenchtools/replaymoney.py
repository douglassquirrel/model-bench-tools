"""What a replay's Claude calls cost (PLAN.md, "replay", step 2): a line before each call, with the most it may cost, and one after
it, with what it did. A call with no second line counts at its cap, so that a cut never hides money."""

from __future__ import annotations

import os
from decimal import Decimal, InvalidOperation

from modelbenchtools.replaysteps import Lines

MONEY = "money.jsonl"


class Money:
    def __init__(self, work):
        # Each call's cost, or its cap until it has said one; and which answer each call was for.
        self._usd, self._for = [], []
        self._lines = Lines(os.path.join(work, MONEY), "a line", self._read)

    def _read(self, found):
        if "usd" in found:
            self._usd[self._place(found["call"])] = _amount(found["usd"])
        elif found["call"] == len(self._usd) + 1:
            self._usd.append(_amount(found["cap"]))
            self._for.append((found["maker"], found["round"], found["task"]))
        else:
            raise ValueError

    def _place(self, number):
        if number not in range(1, len(self._usd) + 1):
            raise ValueError
        return number - 1

    @property
    def spent(self):
        return sum(self._usd, Decimal(0))

    @property
    def calls(self):
        return len(self._usd)

    def times(self, maker, number, task):
        """How many times this answer has been asked for."""
        return self._for.count((maker, number, task))

    def begin(self, maker, number, task, cap):
        """A call is about to begin; the number to end it by."""
        found = {"call": self.calls + 1, "maker": maker, "round": number, "task": task, "cap": cap}
        self._lines.add(found)
        self._read(found)
        return self.calls

    def end(self, call, usd):
        found = {"call": call, "usd": str(usd)}
        self._lines.add(found)
        self._read(found)


def _amount(text):
    try:
        found = Decimal(text)
    except InvalidOperation:
        raise ValueError(text) from None
    if not found.is_finite() or found < 0:
        raise ValueError(text)
    return found
