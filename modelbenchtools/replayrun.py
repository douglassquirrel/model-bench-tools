"""A replay's run: each step that is still to be done, in order, and on record when it has ended (PLAN.md, "replay")."""

from __future__ import annotations

import contextlib
import itertools
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Callable

from modelbenchtools import replayclaude, replaycoder, replaymark, replayserver
from modelbenchtools.errors import ExamError
from modelbenchtools.headless import CALL_SECONDS
from modelbenchtools.onlyone import only_one
from modelbenchtools.onserver import _Server
from modelbenchtools.replaycommands import OWN_CLAUDE_MD, Answers
from modelbenchtools.replayconf import CLAUDE, CODER
from modelbenchtools.replaycopy import changes, fresh_copy, lay_over, put_in_place
from modelbenchtools.replayfolder import Replay
from modelbenchtools.replaymoney import Money, card_seconds
from modelbenchtools.replaysteps import ASK, LOCK, MARK, Record, in_order
from modelbenchtools.stopping import Stopped

# Between the beginnings of two of a coder's jobs: a server takes only so many new connections at once, and its card takes jobs in the order they come.
SECONDS_APART = 2
pause = time.sleep


@contextlib.contextmanager
def only_run(work):
    """WORK locked for as long as this run lasts: two at once would ask everything twice."""
    os.makedirs(work, exist_ok=True)
    lock = os.path.join(work, LOCK)
    with open(lock, "a", encoding="utf-8"):
        pass
    with only_one(lock, ExamError(f"another run is at work in {work}: wait until it ends, or stop it.", 32)):
        yield


def _why_not_usable(changed, gone, may_change):
    """Why an answer cannot be marked, which is its maker's own doing; None if it can."""
    other = next((name for name in changed if name not in may_change), None)
    if gone:
        return f"it takes away {gone[0]}"
    if other:
        return f"it changes {other}, which it may not"
    return None if changed else "it changes nothing"


def steps_of(replay, makers):
    """Every step there can be with these makers, in order: a task has the rounds its own mends give it."""
    mends = {past.name: past.mends(replay.conf.mends) for past in replay.tasks}
    return [step for step in in_order(makers, max(mends.values()), list(mends)) if step.round <= mends[step.task]]


@dataclass
class Taken:
    """What a call gave. problem: why there is no answer, if so; at_cap: because the call's own cap was reached. unusable: why the
    answer cannot be used, where the maker's tool said so. cost: what it cost, in words. kept: for the step's line."""

    problem: str = ""
    at_cap: bool = False
    unusable: str | None = None
    cost: str = ""
    kept: dict = field(default_factory=dict)


@dataclass
class Run:
    replay: Replay
    server: _Server
    work: str
    home: str
    now: Callable[[], datetime]
    past_half: bool = False
    call_seconds: float = CALL_SECONDS
    not_done: list[str] = field(default_factory=list)
    # By kind of step: how many were done in this run, and how many of the last ones ended badly.
    ended: dict[str, int] = field(default_factory=lambda: {ASK: 0, MARK: 0})
    in_a_row: dict[str, int] = field(default_factory=lambda: {ASK: 0, MARK: 0})

    def __post_init__(self):
        self.record, self.money, self.card = Record(self.work), Money(self.work), card_seconds(self.work)
        self.on_card = 0  # a coder's jobs begun and not yet waited for

    def _ceiling(self, name):
        return Decimal(self.replay.conf.values[name])

    def _check_money(self, maker):
        """Before each call: a stop at half its ceiling, of money or of the card's time, and none begun that could pass it."""
        if maker.kind == CLAUDE:
            spent, cap, ceiling = self.money.spent, Decimal(maker.call_usd), self._ceiling("USD_CEILING")
            half = f"half of USD_CEILING is spent (USD {spent:.2f} of {ceiling:.2f})"
            over = (f"USD {spent:.2f} is spent, and the next call may cost {cap:.2f}, which would pass USD_CEILING "
                    f"({ceiling:.2f})")
        else:
            spent, cap, ceiling = self.card.spent, maker.limit_seconds, self._ceiling("CARD_SECONDS_CEILING")
            half = f"half of CARD_SECONDS_CEILING is used ({int(spent)} seconds of {ceiling})"
            over = (f"{int(spent)} seconds of the card are used, and the next job may take {cap}, which would pass "
                    f"CARD_SECONDS_CEILING ({ceiling})")
        if spent + cap > ceiling:
            raise ExamError(f"{over}: raise it to go on.", 30)
        if spent * 2 >= ceiling and not self.past_half:
            raise ExamError(f"{half}, so it stops here and asks: to go on, run the same command with --past-half.", 29)

    def _kept_at(self, answers, name):
        """Where in WORK something of these answers is kept, its folder made."""
        kept = os.path.join("answers", answers.maker.name, name)
        os.makedirs(os.path.dirname(os.path.join(self.work, kept)), exist_ok=True)
        return kept

    def _claude(self, who, answers, copy, number, faults):
        maker, past = answers.maker, answers.past
        call = self.money.begin(maker.name, number, past.name, maker.call_usd)
        times = self.money.times(maker.name, number, past.name)
        kept = self._kept_at(answers, os.path.join(past.name, f"{number}-call-{times}"))
        own = replayclaude.own_claude_md(past)
        ended = replayclaude.ask(answers.claude(own), copy, os.path.join(self.work, kept),
                                 replayclaude.question(self.replay, past, faults), maker.call_usd, self.call_seconds)
        if ended.usd is not None:
            self.money.end(call, ended.usd)
        if ended.other_tools:
            raise ExamError(f"{who}: the Claude was stopped, and its answer is not kept: {ended.other_tools}. A maker may have "
                            "Edit, Glob, Grep, Read and Write and nothing else: see whether this Claude Code still takes the "
                            "limits replay gives it (--dry-run shows them).", 31)
        raise_it = f": raise CALL_USD_{maker.name} before asking again" if ended.at_cap else ""
        return Taken(ended.problem + raise_it, ended.at_cap, None,
                     "its cost not said, so counted at its cap" if ended.usd is None else f"USD {ended.usd:.2f}",
                     {"asked": times, "seconds": ended.seconds, "sent": answers.claude(OWN_CLAUDE_MD if own else ""),
                      "record": kept + ".jsonl", **replayclaude.of_the_record(ended)})

    @contextlib.contextmanager
    def _coder(self, who, answers, copy, number):
        """The coder asked, in copy; gives what waits for its answer and says what the call gave."""
        maker, past = answers.maker, answers.past
        call = self.card.begin(maker.name, number, past.name, str(maker.limit_seconds))
        times = self.card.times(maker.name, number, past.name)
        said, began = self._kept_at(answers, f"{past.name}-{number}-call-{times}.txt"), time.monotonic()

        def taken():
            ended = wait()
            self.on_card -= 1
            seconds = round(ended.at - began, 3)
            self.card.end(call, ended.card)
            waited, unknown = ended.kept["waited"], ended.kept["counted_at_limit"]
            return Taken(ended.problem, False, ended.unusable, f"{int(self.card.cost_of(call))} seconds of the card"
                         + (f" ({int(waited)} waiting for it)" if waited is not None else "")
                         + (" (its whole limit, since what it ran is not known)" if unknown else ""),
                         {"asked": times, "seconds": seconds, "asked_in": past.coder_format, "sent": answers.coder(number),
                          "record": os.path.join("answers", maker.name, past.name, "record.jsonl"), **ended.kept})

        with replaycoder.asking(answers, number, copy, os.path.join(self.work, said)) as wait:
            self.on_card += 1
            yield taken

    def _stamp(self):
        return self.now().strftime("%Y-%m-%dT%H:%M:%SZ")

    def _before(self, step, answers, copy):
        """For a mend: what the maker is sent of its last answer's marking, and that answer put where it will find it. For a first answer nothing."""
        number = step.round
        if not number:
            return ""
        asked = [self.record.done[step._replace(round=earlier)] for earlier in range(number)]
        marked = self.record.done.get(step._replace(round=number - 1, do=MARK))
        if answers.maker.kind == CODER:
            replaycoder.prepare_mend(answers, number, asked)
        else:
            lay_over(copy, os.path.join(self.work, "arrived", step.task), answers.letter(number - 1), answers.past.task.may_change)
        return replaymark.write_faults(answers, number, self.replay.texts.get("mend.md", ""), asked[-1], marked, answers.past.review)

    def _ask_claude(self, step):
        """The answer asked for, taken from the copy and on record. How the call went."""
        who, answers = self._who(step), self._answers(step)
        self._check_money(answers.maker)
        print(f"{who}: asking", flush=True)
        start, began = self._stamp(), time.monotonic()
        with fresh_copy(answers.past.task) as copy:
            faults = self._before(step, answers, copy)
            kept = {"start": start, "seconds_to_prepare": round(time.monotonic() - began, 3)}
            return self._take_in(who, step, answers, copy, kept, self._claude(who, answers, copy, step.round, faults))

    def _take_in(self, who, step, answers, copy, kept, taken):
        """The answer taken from the copy and on record, if there is one. kept: what its step keeps besides what the call gave. How the call went."""
        if taken.problem:
            print(f"{who}: not done: {taken.problem}", flush=True)
            return taken
        past, letter, answered = answers.past, answers.letter(step.round), time.monotonic()
        changed, gone = changes(past.task.tree, copy)
        put_in_place(copy, changed, os.path.join(self.work, "arrived", past.name), letter)
        why = taken.unusable or _why_not_usable(changed, gone, past.task.may_change)
        self.record.add(step, {
            "letter": letter, **kept, "seconds_to_take_in": round(time.monotonic() - answered, 3), **taken.kept, "changed": changed,
            "gone": gone, "cannot_be_used": why})
        print(f"{who}: answered, {taken.cost}" + (f", and cannot be used: {why}" if why else f": {', '.join(changed)}"), flush=True)
        return taken

    @contextlib.contextmanager
    def _coder_begun(self, step):
        """A coder's answer asked for; gives what waits for it and takes it in, told what its step keeps of all that were asked for with it."""
        who, answers = self._who(step), self._answers(step)
        print(f"{who}: asking", flush=True)
        start, began = self._stamp(), time.monotonic()
        with fresh_copy(answers.past.task) as copy:
            self._before(step, answers, copy)
            try:
                replaycoder.make_checkout(copy)
            except ExamError as error:
                raise ExamError(f"{who}: {error.message}", error.code) from None
            kept = {"start": start, "seconds_to_prepare": round(time.monotonic() - began, 3)}
            with self._coder(who, answers, copy, step.round) as taken:
                yield lambda of_all: self._take_in(who, step, answers, copy, {**kept, **of_all}, taken())

    def _ask_batch(self, steps, maker):
        """The first of these answers asked for, and as many of the others as CARD_SECONDS_CEILING has room for, each at its whole limit; then all are
        waited for, in the order they were begun. How each call went."""
        server, problem, begun = replayserver.releases_there(self.server), None, []
        with contextlib.ExitStack() as jobs:
            for step in steps:
                if begun and self.card.spent + maker.limit_seconds > self._ceiling("CARD_SECONDS_CEILING"):
                    break
                if begun:
                    pause(SECONDS_APART)
                try:
                    begun.append(jobs.enter_context(self._coder_begun(step)))
                except ExamError as error:
                    # Those that are begun come home first.
                    problem = error
                    break
            went = [take_in({"together": len(begun), "server": server}) for take_in in begun]
        if problem:
            raise problem
        return went

    def _ask_together(self, steps):
        """A coder's answers of one round: their jobs stand side by side in the card's queue, so that its model is loaded once and they wait for their
        turn once."""
        while steps:
            maker = self._answers(steps[0]).maker
            self._check_money(maker)
            went = self._ask_batch(steps, maker)
            for step, each in zip(steps, went):
                self._count(step, each)
            steps = steps[len(went):]

    def _mark(self, step):
        """The answer marked on the server, and its marking on record. How that went."""
        who, answers, start = self._who(step), self._answers(step), self._stamp()
        print(f"{who}: marking", flush=True)
        marked = replaymark.mark(answers, step.round, self.now, self.home)
        stopped = marked.exit in replaymark.STOPPED
        if stopped and marked.problem:
            raise Stopped(marked.exit - 128)
        replaymark.refuse_if_still_there(who, marked.exit)
        if marked.problem:
            print(f"{who}: not marked: {marked.problem}", flush=True)
            return marked
        self.record.add(step, {"letter": answers.letter(step.round), "start": start, **marked.kept})
        faults = marked.kept["faults"]
        said = "it has faults" if faults else "it passes" if marked.kept["passes"] else "no fault, but a given test is unsteady"
        if answers.past.review and not step.round:
            said += ", and goes back with the review"
        elif faults and step.round < answers.past.mends(self.replay.conf.mends):
            said += ", and goes back for a mend"
        print(f"{who}: marked: {said}", flush=True)
        if stopped:
            raise Stopped(marked.exit - 128)
        return marked

    def _is_due(self, step):
        """Whether step is still to be done, and what it stands on is done: an answer that can be used is marked; one that cannot, or that has
        faults, is mended. With a review the first answer is mended once it is marked, whatever was found."""
        done = self.record.done
        if step in done:
            return False
        if step.do == MARK:
            asked = done.get(step._replace(do=ASK))
            return asked is not None and not asked["cannot_be_used"]
        if step.round == 0:
            return True
        asked = done.get(step._replace(round=step.round - 1))
        marked = done.get(step._replace(round=step.round - 1, do=MARK))
        if self._answers(step).past.review:
            return bool(asked and (asked["cannot_be_used"] or marked))
        return bool(asked and asked["cannot_be_used"]) or bool(marked and marked["faults"])

    def _answers(self, step):
        maker, = (each for each in self.replay.makers if each.name == step.maker)
        past, = (each for each in self.replay.tasks if each.name == step.task)
        return Answers(self.replay.conf, self.server.machine, self.work, maker, past)

    def _who(self, step):
        return f"{step.maker} {step.task}" + (f", mend {step.round}" if step.round else "")

    def every_step(self):
        kinds = {maker.name: maker.kind for maker in self.replay.makers}
        steps = steps_of(self.replay, kinds)
        for (maker, _round, do), round_of_steps in itertools.groupby(steps, key=lambda step: step[:3]):
            if do == ASK and kinds[maker] == CODER:
                self._ask_together([step for step in round_of_steps if self._is_due(step)])
                continue
            for step in filter(self._is_due, round_of_steps):
                self._count(step, self._ask_claude(step) if do == ASK else self._mark(step))
        self._say_how_it_went()

    def _count(self, step, went):
        """Notes how a step went; stops the replay at the second in a row, of asking or of marking, that ended badly."""
        if not went.problem:
            self.ended[step.do] += 1
            self.in_a_row[step.do] = 0
            return
        self.not_done.append(self._who(step) + (", its marking" if step.do == MARK else ""))
        at_cap = step.do == ASK and went.at_cap
        self.in_a_row[step.do] = 0 if at_cap else self.in_a_row[step.do] + 1
        if self.in_a_row[step.do] == 2:
            raise ExamError("two calls in a row ended badly, so the others were not begun: look at the reasons above (a login or "
                            "an allowance that has run out ends every call), then run the same command again." if step.do == ASK else
                            "two markings in a row ended badly, so nothing more was begun: see exam's messages above, then run the same "
                            "command again.", 26)

    def _say_how_it_went(self):
        if self.not_done:
            count = len(self.not_done)
            raise ExamError(f"{count} step{' is' if count == 1 else 's are'} not done ({'; '.join(self.not_done)}), and "
                            f"{'is' if count == 1 else 'are'} held against no maker: run the same command again to go on.", 26)
        asked, marked = self.ended[ASK], self.ended[MARK]
        parts = [f"{asked} answer{'' if asked == 1 else 's'} asked for and {marked} marked, nothing left to do" if asked or marked else
                 "nothing left to do: every answer is in and marked"]
        kinds = {maker.kind for maker in self.replay.makers}
        if CLAUDE in kinds:
            parts.append(f"USD {self.money.spent:.2f} spent in this replay, of at most {self._ceiling('USD_CEILING'):.2f}")
        if CODER in kinds:
            parts.append(f"{int(self.card.spent)} seconds of the card, of at most {self._ceiling('CARD_SECONDS_CEILING')}")
        print("; ".join(parts))


def run(replay, server, work, home, now, past_half, call_seconds):
    """The run itself, WORK being locked and the replay begun there. Raises ExamError, with its exit code, unless all is done."""
    going = Run(replay, server, work, home, now, past_half, call_seconds)
    try:
        going.every_step()
    except Stopped as stopped:
        said = "stopped; what was done is kept, and a call that was cut counts at its cap: run the same command again to carry on."
        if going.on_card:
            said += (f" {going.on_card} of the coder's jobs that were begun may still stand in the card's queue or run there: "
                     f"`{server.typed('server-card', 'status')}` shows them and `{server.typed('server-card', 'stop')} JOB` takes one off.")
        raise ExamError(said, stopped.code) from None
