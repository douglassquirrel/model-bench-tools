"""What became of each task with each maker, read from a replay's WORK alone (PLAN.md, "replay", step 5). It counts, and gives no verdict."""

from __future__ import annotations

import itertools
import json
import os
from dataclasses import dataclass

from modelbenchtools.errors import ExamError
from modelbenchtools.replayconf import CODER
from modelbenchtools.replayfolder import BLOCKS
from modelbenchtools.replaymoney import Money, card_seconds
from modelbenchtools.replaysteps import ASK, BEGAN, MARK, Record, Step
from modelbenchtools.taskform import form_line

PASSED = ("first answer", "after 1 mend", "after 2 mends")
NOT, UNSTEADY, NOT_DONE = "not", "unsteady", "not done"
RESULTS = (*PASSED, NOT, UNSTEADY, NOT_DONE)
TOKENS = ("input", "cache_written", "cache_read", "output")


@dataclass
class Told:
    """One maker's answers to one task. answers: a dict a round, its step's line as asked and, if it was marked, as marked. last_marked: the round of
    the last answer that was, or None."""

    result: str
    answers: list[dict]
    last_marked: int | None
    reviewed: bool = False

    @property
    def at_end(self):
        """Whether the given tests passed with the last answer there is to be; None where that is not settled."""
        if self.result == NOT_DONE or (self.reviewed and len(self.answers) < 2):
            return None
        last = self.answers[-1]
        if last["asked"]["cannot_be_used"]:
            return False
        marked = last["marked"]
        if marked is None:
            return None
        return False if marked["faults"] else True if marked["passes"] else None

    @property
    def marked(self):
        return self.answers[self.last_marked]["marked"] if self.last_marked is not None else None

    @property
    def first_marked(self):
        return self.answers[0]["marked"] if self.answers else None

    @property
    def passed_at_first(self):
        marked = self.first_marked
        return bool(marked and not marked["faults"] and marked["passes"])


class Work:
    """A replay's WORK as it is now, which may be while a run goes on."""

    def __init__(self, work):
        self.work, path = work, os.path.join(work, BEGAN)
        if not os.path.isfile(path):
            raise ExamError(f"no replay in {work}: give the folder a replay was given as --work.", 2)
        try:
            with open(path, encoding="utf-8") as handle:
                self.began = json.load(handle)
            values = self.began["settings"]
            self.makers, self.mends = values["MAKERS"].split(), int(values["MENDS"])
            self.tasks = sorted(self.began["tasks"])
            self.in_blocks = [task for task in self.tasks if self.began["tasks"][task].get("coder_format") == BLOCKS]
            self.reviewed = [task for task in self.tasks if self.began["tasks"][task].get("review")]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ExamError(f"{path} cannot be read: put it back as it was.", 2) from None
        self.done = Record(work).done
        self.told = {task: {maker: self._told(maker, task) for maker in self.makers} for task in self.tasks}

    def _told(self, maker, task):
        answers, mends = [], 1 if task in self.reviewed else self.mends
        for number in range(mends + 1):
            asked = self.done.get(Step(maker, number, ASK, task))
            if asked is None:
                break
            answers.append({"round": number, "asked": asked, "marked": self.done.get(Step(maker, number, MARK, task))})
        marked = [each["round"] for each in answers if each["marked"]]
        reviewed = task in self.reviewed
        return Told(self._result(answers, mends, reviewed), answers, marked[-1] if marked else None, reviewed)

    def _result(self, answers, mends, reviewed):
        """When the given tests first passed, or why they did not. With a review that is said of the answer they first passed with, whether
        the review came after it or not."""
        if not answers:
            return NOT_DONE
        if reviewed:
            for each in answers:
                marked = each["marked"]
                if marked and not marked["faults"] and marked["passes"]:
                    return PASSED[each["round"]]
            if len(answers) == 1:
                return NOT_DONE
        last = answers[-1]
        if last["marked"] and not last["marked"]["faults"]:
            return PASSED[last["round"]] if last["marked"]["passes"] else UNSTEADY
        used_up = last["round"] == mends and (last["marked"] or last["asked"]["cannot_be_used"])
        return NOT if used_up else NOT_DONE

    def answer(self, task, maker):
        """The folder of the maker's last marked answer, as it arrived; None if there is none."""
        told = self.told[task][maker]
        if told.last_marked is None:
            return None
        return os.path.join(self.work, "arrived", task, told.marked["letter"])

    def same(self, task):
        """The makers whose last marked answers are the same, byte for byte: a list for each such answer."""
        found = {}
        for maker in self.makers:
            answer = self.answer(task, maker)
            files = _contents(answer) if answer else ()
            if files:
                found.setdefault(files, []).append(maker)
        return [makers for makers in found.values() if len(makers) > 1]


def _contents(folder):
    """Every file under folder, by its path in it, with its bytes."""
    found = []
    for top, _folders, names in os.walk(folder):
        for name in names:
            path = os.path.join(top, name)
            with open(path, "rb") as handle:
                found.append((os.path.relpath(path, folder), handle.read()))
    return tuple(sorted(found))


def _sum(lines, *keys):
    """The numbers under keys added up, or None where there is none."""
    found = [line[key] for line in lines for key in keys if isinstance(line.get(key), (int, float))]
    return round(sum(found), 3) if found else None


def _all_kept_back_pass(marked):
    kept = marked and marked["kept_back"]
    return bool(kept) and not kept["problem"] and kept["pass"] > 0 and not kept["fail"] and not kept["unsteady"]


def _totals(found, maker, money, card):
    """One maker's totals over all tasks."""
    told = [found.told[task][maker] for task in found.tasks]
    asked = [each["asked"] for one in told for each in one.answers]
    marked = [each["marked"] for one in told for each in one.answers if each["marked"]]
    results = [one.result for one in told]
    tokens = [each.get("tokens") or {} for each in asked]
    spent, used = money.of(maker), card.of(maker)
    first = {"tasks in which every kept-back test passes as first given, of those reviewed":
             sum(_all_kept_back_pass(found.told[task][maker].first_marked) for task in found.reviewed)} if found.reviewed else {}
    return {
        **first,
        "results": {result: results.count(result) for result in RESULTS},
        "tasks in which every kept-back test passes": sum(_all_kept_back_pass(one.marked) for one in told),
        "answers that could not be used": sum(bool(each["cannot_be_used"]) for each in asked),
        "calls that gave no answer": max(0, spent[0] + used[0] - len(asked)),
        "seconds to the answers": _sum(asked, "seconds"),
        "seconds waiting for the card": _sum(asked, "waited"),
        "seconds of the card": float(used[1]) if used[0] else None,
        "usd": float(spent[1]) if spent[0] else None,
        "harness: seconds to prepare and take in": _sum(asked + marked, "seconds_to_prepare", "seconds_to_take_in"),
        "harness: seconds to mark": _sum(marked, "seconds"),
        "tokens": {kind: _sum(tokens, kind) for kind in TOKENS}}


def _compared(pairs, one, other):
    """How many tasks both passed, only one, only the other, neither. pairs: whether each passed, a task."""
    return {"both": pairs.count((True, True)), f"only {one}": pairs.count((True, False)), f"only {other}": pairs.count((False, True)),
            "neither": pairs.count((False, False))}


def _differences(found):
    """Between each two makers, in the tasks both have finished; one that is unsteady for either is counted neither way."""
    said = []
    for one, other in itertools.combinations(found.makers, 2):
        told = [(found.told[task][one], found.told[task][other]) for task in found.tasks]
        told = [(first, second) for first, second in told if None not in (first.at_end, second.at_end)]
        by_the_end = [(first.at_end, second.at_end) for first, second in told]
        at_first = [(first.passed_at_first, second.passed_at_first) for first, second in told]
        said.append({
            "makers": [one, other], "tasks": len(told),
            "by the end": _compared(by_the_end, one, other),
            "at the first answer": _compared(at_first, one, other)})
    return said


def _asked_together(found):
    """{coder that has answered: the most of its answers that were asked for at once, or None where its answers are from before that}."""
    said = {}
    for step, kept in found.done.items():
        if step.do == ASK and found.began["settings"].get(f"KIND_{step.maker}") == CODER:
            said[step.maker] = max(said.get(step.maker) or 0, kept.get("together") or 0) or None
    return said


def _sent_of_thinking(kept, asked_for):
    """What was sent of a coder's thinking with one answer. kept: its step's line; asked_for: THINK_ of the replay's settings, or None."""
    effort = (kept.get("sampling") or {}).get("reasoning_effort")
    think = kept.get("think")
    if think is None:
        think = {"on": True, "off": False}.get(asked_for)
    if effort is not None:
        return f"on, reasoning_effort={effort}" if think else f"reasoning_effort={effort}"
    return "not known" if think is None else "on" if think else "off"


def _thinking(found, coders):
    """{coder: what was sent with its answers of thinking: "on", "off", "not known", the profile's own reasoning_effort=...}."""
    said = {maker: set() for maker in coders}
    for step, kept in found.done.items():
        if step.do == ASK and step.maker in said:
            said[step.maker].add(_sent_of_thinking(kept, found.began["settings"].get(f"THINK_{step.maker}")))
    return {maker: " / ".join(sorted(each)) for maker, each in said.items()}


def _in_words(thinking):
    said = {"on": "with thinking", "off": "without thinking", "not known": "thinking not known"}
    return " / ".join(", ".join(said.get(part, f"sent {part}") for part in each.split(", ")) for each in thinking.split(" / "))


def _room(found, coders):
    """{coder: the tokens an answer was given room for, or None where it was lmt-code's own}."""
    settings = found.began["settings"]
    return {maker: int(settings[f"MAX_TOKENS_{maker}"]) if f"MAX_TOKENS_{maker}" in settings else None for maker in coders}


def _servers(found):
    """The releases on the server as each coder's answer was asked for, one entry for each time they are not those before: from which answer on."""
    said = []
    for step, kept in found.done.items():
        if step.do == ASK and "server" in kept and (not said or said[-1]["releases"] != kept["server"]):
            said.append({"from": {"maker": step.maker, "round": step.round, "task": step.task}, "releases": kept["server"]})
    return said


def as_json(found):
    """All there is to say, with every step's line as it was kept."""
    money, card = Money(found.work), card_seconds(found.work)
    together = _asked_together(found)
    return {
        "began": found.began.get("began"), "settings": found.began["settings"], "releases": found.began.get("releases"),
        "tasks": {task: {maker: {"result": one.result, "last_marked": one.last_marked, "answers": one.answers}
                         for maker, one in makers.items()} for task, makers in found.told.items()},
        "asked in blocks": found.in_blocks, "asked together": together, "thinking": _thinking(found, together),
        "max tokens": _room(found, together), "server": _servers(found),
        "totals": {maker: _totals(found, maker, money, card) for maker in found.makers}, "differences": _differences(found),
        "same": {task: same for task in found.tasks for same in [found.same(task)] if same},
        **({"reviewed": found.reviewed} if found.reviewed else {})}


def _columns(rows):
    """Rows of cells as lines, each column as wide as its widest cell."""
    widths = [max(len(row[number]) for row in rows) for number in range(len(rows[0]))]
    return "\n".join("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows) + "\n"


def _kept_back(marked):
    if marked is None:
        return "-"
    kept = marked["kept_back"]
    if kept is None:
        return "none"
    if kept["problem"]:
        return kept["problem"]
    unsteady = f", {kept['unsteady']} unsteady" if kept["unsteady"] else ""
    return f"{kept['pass']} of {kept['pass'] + kept['fail'] + kept['unsteady']}{unsteady}"


def _one_of_two(answer):
    """One answer of a reviewed task, in a cell; answer: None where there is none."""
    if answer is None:
        return "-"
    if answer["asked"]["cannot_be_used"]:
        return "cannot be used"
    marked = answer["marked"]
    if marked is None:
        return "-"
    said = "faults" if marked["faults"] else "passes" if marked["passes"] else UNSTEADY
    return said + (f", kept-back {_kept_back(marked)}" if marked["kept_back"] is not None else "")


def _both(told):
    first, after = (_one_of_two(told.answers[number] if number < len(told.answers) else None) for number in (0, 1))
    return f"{first} -> {after}"


def _rows_of_totals(totals, makers):
    def row(said, value, form="{:.0f}"):
        found = [value(totals[maker]) for maker in makers]
        return [said, *("-" if each is None else form.format(each) for each in found)]

    def plain(said, form="{:.0f}"):
        return row(said, lambda each: each[said], form)

    return [
        ["", *makers], *(row(result, lambda each, result=result: each["results"][result]) for result in RESULTS),
        plain("tasks in which every kept-back test passes"),
        *(plain(said) for said in totals[makers[0]] if said.endswith("of those reviewed")), plain("answers that could not be used"), plain("calls that gave no answer"),
        plain("seconds to the answers"), row("  of them waiting for the card", lambda each: each["seconds waiting for the card"]),
        plain("seconds of the card"), row("US dollars", lambda each: each["usd"], "{:.2f}"),
        plain("harness: seconds to prepare and take in"), plain("harness: seconds to mark"),
        *(row(f"tokens: {kind}", lambda each, kind=kind: each["tokens"][kind]) for kind in TOKENS)]


def same_lines(said):
    return [f"{task}: {', '.join(makers)}" for task, each in said.items() for makers in each]


def _suites_that_did_not_end(found):
    """A line for each such answer, also one that was mended since: a reader must see where a fault is only that."""
    return [f"{task}, {maker}, {'mend ' + str(each['round']) if each['round'] else 'first answer'}: {each['marked']['problem']}\n"
            for task, makers in found.told.items() for maker, one in makers.items() for each in one.answers
            if each["marked"] and each["marked"].get("problem")]


def _how_asked(said):
    """Lines on how each coder was asked, from as_json's answers."""
    lines = []
    for maker, most in said["asked together"].items():
        room = said["max tokens"][maker]
        lines.append(f"{maker}: " + (f"the answers of a round together, at most {most} at once; the seconds to an answer hold its wait behind "
                                     "the others\n" if most else "one answer after another\n"))
        lines.append(f"{maker}: {_in_words(said['thinking'][maker])}" + (f", at most {room} tokens an answer\n" if room else "\n"))
    return lines


def _on_the_server(said):
    """Lines on the releases there: the first ones, then each change and the answer it came before."""
    lines = []
    for each in said:
        first, releases = each["from"], each["releases"]
        mend = f", mend {first['round']}" if first["round"] else ""
        lines.append((f"from {first['maker']} {first['task']}{mend}, on: " if lines else "")
                     + (", ".join(f"{name} {release}" for name, release in releases.items()) if releases else "not known") + "\n")
    return lines


def for_a_person(found):
    said, makers = as_json(found), found.makers
    def rows(cell):
        return _columns([["", *makers], *([task, *(cell(found.told[task][maker]) for maker in makers)] for task in found.tasks)])

    parts = ["When the given tests passed, with nothing else broken:\n" + rows(lambda one: one.result),
             "Kept-back tests that pass, in the last answer marked:\n" + rows(lambda one: _kept_back(one.marked))]
    if found.reviewed:
        cells = [["", *makers], *([task, *(_both(found.told[task][maker]) for maker in makers)] for task in found.reviewed)]
        parts.append("Tasks with a review, each answer as first given -> after the review:\n" + _columns(cells))
    not_ended = _suites_that_did_not_end(found)
    if not_ended:
        parts.append("The repository's tests did not come to their end with these answers in place:\n" + "".join(not_ended))
    if found.in_blocks:
        parts.append(f"Asked in blocks, of the coders: {', '.join(found.in_blocks)}\n")
    if said["asked together"]:
        parts.append("How the coders were asked:\n" + "".join(_how_asked(said)))
    if said["server"]:
        parts.append("The releases on the server when the coders were asked:\n" + "".join(_on_the_server(said["server"])))
    forms = [f"{task}, {maker}: {form_line(one.marked['form'])}\n" for task, each in found.told.items() for maker, one in each.items()
             if one.marked and one.marked["form"]]
    if forms:
        parts.append("Form of the last answer marked:\n" + "".join(forms))
    parts.append("Totals:\n" + _columns(_rows_of_totals(said["totals"], makers)))
    if said["differences"]:
        lines = []
        for each in said["differences"]:
            counts = "; ".join(f"{when} " + ", ".join(f"{who} {count}" for who, count in each[when].items())
                               for when in ("by the end", "at the first answer"))
            lines.append(f"{' and '.join(each['makers'])}, {each['tasks']} task{'' if each['tasks'] == 1 else 's'}: {counts}\n")
        parts.append("Differences, in the tasks that both have finished:\n" + "".join(lines))
    if said["same"]:
        parts.append("The same answer, byte for byte:\n" + "".join(line + "\n" for line in same_lines(said["same"])))
    return "\n".join(parts)


def table(work, in_json):
    found = Work(work)
    print(json.dumps(as_json(found), indent=1, ensure_ascii=False) if in_json else for_a_person(found).rstrip("\n"))
    return 0
