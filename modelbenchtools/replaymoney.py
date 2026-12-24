"""What a replay's calls cost, a Claude's in US dollars and the coder's in seconds of the card (PLAN.md, "replay", steps 2 and 3): a
line before each call, with the most it may cost, and one after it, with what it did. A call with no second line counts at its cap,
so that a cut never hides anything."""

from __future__ import annotations

import os
from decimal import Decimal, InvalidOperation

from modelbenchtools.replaysteps import Lines

MONEY, CARD = "money.jsonl", "card.jsonl"


class Money:
    def __init__(self, work, name=MONEY, unit="usd"):
        self.unit = unit
        # Each call's cost, or its cap until it has said one; and which answer each call was for.
        self._cost, self._for = [], []
        self._lines = Lines(os.path.join(work, name), "a line", self._read)

    def _read(self, found):
        if self.unit in found:
            self._cost[self._place(found["call"])] = _amount(found[self.unit])
        elif found["call"] == len(self._cost) + 1:
            self._cost.append(_amount(found["cap"]))
            self._for.append((found["maker"], found["round"], found["task"]))
        else:
            raise ValueError

    def _place(self, number):
        if number not in range(1, len(self._cost) + 1):
            raise ValueError
        return number - 1

    @property
    def spent(self):
        return sum(self._cost, Decimal(0))

    @property
    def calls(self):
        return len(self._cost)

    def cost_of(self, call):
        """What a call cost, or its cap until it has said."""
        return self._cost[call - 1]

    def times(self, maker, number, task):
        """How many times this answer has been asked for."""
        return self._for.count((maker, number, task))

    def of(self, maker):
        """(how many calls this maker has had, what they cost)."""
        found = [cost for cost, (who, _number, _task) in zip(self._cost, self._for) if who == maker]
        return len(found), sum(found, Decimal(0))

    def begin(self, maker, number, task, cap):
        """A call is about to begin; the number to end it by."""
        found = {"call": self.calls + 1, "maker": maker, "round": number, "task": task, "cap": cap}
        self._lines.add(found)
        self._read(found)
        return self.calls

    def end(self, call, cost):
        found = {"call": call, self.unit: str(cost)}
        self._lines.add(found)
        self._read(found)


def card_seconds(work):
    return Money(work, CARD, "seconds")


def _amount(text):
    try:
        found = Decimal(text)
    except InvalidOperation:
        raise ValueError(text) from None
    if not found.is_finite() or found < 0:
        raise ValueError(text)
    return found
