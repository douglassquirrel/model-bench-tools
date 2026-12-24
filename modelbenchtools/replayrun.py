"""A replay's run: each step that is still to be done, in order, and on record when it has ended (PLAN.md, "replay"). So far the
first answers of the claude makers."""

from __future__ import annotations

import contextlib
import fcntl
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Callable

from modelbenchtools import replayclaude
from modelbenchtools.errors import ExamError
from modelbenchtools.onserver import _Stopped
from modelbenchtools.replaycommands import OWN_CLAUDE_MD, Answers
from modelbenchtools.replaycopy import changes, fresh_copy, put_in_place
from modelbenchtools.replayfolder import Replay
from modelbenchtools.replaymoney import Money
from modelbenchtools.replaysteps import ASK, LOCK, Record, in_order
from modelbenchtools.roundconf import Machine

# The longest a Claude may take over one answer, in seconds: a call whose connection has died never ends by itself.
CALL_SECONDS = 1800


@contextlib.contextmanager
def only_run(work):
    """WORK locked for as long as this run lasts: two at once would ask everything twice."""
    os.makedirs(work, exist_ok=True)
    with open(os.path.join(work, LOCK), "a", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ExamError(f"another run is at work in {work}: wait until it ends, or stop it.", 32) from None
        yield


def _why_not_usable(changed, gone, may_change):
    """Why an answer cannot be marked, which is its maker's own doing; None if it can."""
    other = next((name for name in changed if name not in may_change), None)
    if gone:
        return f"it takes away {gone[0]}"
    if other:
        return f"it changes {other}, which it may not"
    return None if changed else "it changes nothing"


@dataclass
class Run:
    replay: Replay
    machine: Machine
    work: str
    now: Callable[[], datetime]
    past_half: bool = False
    call_seconds: float = CALL_SECONDS
    not_done: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.record, self.money = Record(self.work), Money(self.work)
        self.ceiling = Decimal(self.replay.conf.values["USD_CEILING"])

    def _check_money(self, maker):
        """Before each call: a stop at half the ceiling, and none begun that could pass it."""
        spent, cap = self.money.spent, Decimal(maker.call_usd)
        if spent + cap > self.ceiling:
            raise ExamError(f"USD {spent:.2f} is spent, and the next call may cost {cap:.2f}, which would pass USD_CEILING "
                            f"({self.ceiling:.2f}): raise it to go on.", 30)
        if spent * 2 >= self.ceiling and not self.past_half:
            raise ExamError(f"half of USD_CEILING is spent (USD {spent:.2f} of {self.ceiling:.2f}), so it stops here and asks: to "
                            "go on, run the same command with --past-half.", 29)

    def _call(self, answers, copy):
        """(how the call went, its number among those for this answer, the path its record is kept at)."""
        maker, past = answers.maker, answers.past
        call = self.money.begin(maker.name, 0, past.name, maker.call_usd)
        times = self.money.times(maker.name, 0, past.name)
        kept = os.path.join("answers", maker.name, past.name, f"0-call-{times}")
        os.makedirs(os.path.dirname(os.path.join(self.work, kept)), exist_ok=True)
        ended = replayclaude.ask(answers.claude(replayclaude.own_claude_md(past)), copy, os.path.join(self.work, kept),
                                 replayclaude.question(self.replay, past), maker.call_usd, self.call_seconds)
        if ended.usd is not None:
            self.money.end(call, ended.usd)
        return ended, times, kept + ".jsonl"

    def _ask(self, step, answers):
        """The answer asked for, taken from the copy and on record. How the call went."""
        who, past = f"{step.maker} {step.task}", answers.past
        start, began = self.now().strftime("%Y-%m-%dT%H:%M:%SZ"), time.monotonic()
        with fresh_copy(past.task) as copy:
            prepared = time.monotonic()
            ended, times, kept = self._call(answers, copy)
            if ended.other_tools:
                raise ExamError(f"{who}: the Claude was stopped, and its answer is not kept: {ended.other_tools}. A maker may have "
                                "Edit, Glob, Grep, Read and Write and nothing else: see whether this Claude Code still takes the "
                                "limits replay gives it (--dry-run shows them).", 31)
            if ended.problem:
                raise_it = f": raise CALL_USD_{step.maker} before asking again" if ended.at_cap else ""
                print(f"{who}: not done: {ended.problem}{raise_it}", flush=True)
                return ended
            answered = time.monotonic()
            changed, gone = changes(past.task.tree, copy)
            put_in_place(copy, changed, os.path.join(self.work, "arrived", past.name), answers.letter(0))
        why = _why_not_usable(changed, gone, past.task.may_change)
        own = OWN_CLAUDE_MD if replayclaude.own_claude_md(past) else ""
        self.record.add(step, {
            "letter": answers.letter(0), "start": start, "asked": times, "seconds": ended.seconds,
            "seconds_to_prepare": round(prepared - began, 3), "seconds_to_take_in": round(time.monotonic() - answered, 3),
            "sent": answers.claude(own), "record": kept, **replayclaude.of_the_record(ended),
            "changed": changed, "gone": gone, "cannot_be_used": why})
        cost = ", its cost not said, so counted at its cap" if ended.usd is None else f", USD {ended.usd:.2f}"
        print(f"{who}: answered{cost}" + (f", and cannot be used: {why}" if why else f": {', '.join(changed)}"), flush=True)
        return ended

    def first_answers(self):
        makers = {maker.name: maker for maker in self.replay.makers}
        tasks = {past.name: past for past in self.replay.tasks}
        left = [step for step in in_order(makers, 0, tasks) if step.do == ASK and step not in self.record.done]
        in_a_row = 0
        for step in left:
            answers = Answers(self.replay.conf, self.machine, self.work, makers[step.maker], tasks[step.task])
            self._check_money(answers.maker)
            print(f"{step.maker} {step.task}: asking", flush=True)
            ended = self._ask(step, answers)
            if ended.problem:
                self.not_done.append(f"{step.maker} {step.task}")
            in_a_row = in_a_row + 1 if ended.problem and not ended.at_cap else 0
            if in_a_row == 2:
                raise ExamError("two calls in a row ended badly, so the others were not begun: look at the reasons above (a login or "
                                "an allowance that has run out ends every call), then run the same command again.", 26)
        self._say_how_it_went(len(left))

    def _say_how_it_went(self, asked):
        if self.not_done:
            count = len(self.not_done)
            raise ExamError(f"{count} answer{' is' if count == 1 else 's are'} not done ({', '.join(self.not_done)}), and "
                            f"{'is' if count == 1 else 'are'} held against no maker: run the same command again to ask for "
                            f"{'it' if count == 1 else 'them'}.", 26)
        what = f"{asked} answer{'' if asked == 1 else 's'} asked for, all in" if asked else "nothing left to ask: every answer is in"
        print(f"{what}; USD {self.money.spent:.2f} spent in this replay, of at most {self.ceiling:.2f}")
        print("marking and mends are not built yet")


def run(replay, machine, work, now, past_half, call_seconds):
    """The run itself, WORK being locked and the replay begun there. Raises ExamError, with its exit code, unless all is done."""
    try:
        Run(replay, machine, work, now, past_half, call_seconds).first_answers()
    except _Stopped as stopped:
        raise ExamError("stopped; what was done is kept, and the call that was cut counts at its cap: run the same command again to "
                        "carry on.", stopped.code) from None
