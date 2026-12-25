"""mark lists: lists a model named, marked against a key without judgement (PLAN.md, "mark lists").
It writes no file and asks nobody, and says nothing of the key's items unless asked to."""

import json
import os
import re
import statistics
import sys
import unicodedata

from modelbenchtools.markfiles import JsonObject, MarkError, lmt_answers, read_json

# The name a list stands under, in the quotes of JSON or in those that JSON does not know. With its colon: a model may name the field in its closing words.
_ANSWER_NAMED = re.compile(r"""["']answer["']\s*:""")


def add_parser(verbs):
    lists = verbs.add_parser("lists", allow_abbrev=False,
                             help="mark lists that models named against a key: the share found, the false items")
    lists.add_argument("--key", metavar="FILE", required=True,
                       help='{question: {"answer": [...], "may": [...], "also": {item: [spelling, ...]}}}')
    lists.add_argument("--answers", metavar="FILE", nargs="+", required=True,
                       help="the answers files lmt-ask or lmt-batch wrote, one a run")
    lists.add_argument("--json", action="store_true", help="print one JSON object, by run and question")
    lists.add_argument("--show-missing", action="store_true",
                       help="print the true items each run missed too: this shows part of the key")


def _json(value, **how):
    """JSON as it can be read; with every escape, where it holds half a character, which cannot be printed."""
    text = json.dumps(value, ensure_ascii=False, **how)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return json.dumps(value, **how)
    return text


def _text(entry):
    return entry if isinstance(entry, str) else _json(entry)


def compared(entry):
    """What two items must share to be the same one. NFC, since one accented letter can be stored in two ways."""
    text = unicodedata.normalize("NFC", _text(entry)).strip()
    if text.endswith("."):
        text = text[:-1].strip()
    return unicodedata.normalize("NFC", text.casefold())


def _objects_with_a_list(text):
    """(object, where it starts, where it ends) for each whole JSON object in the text whose answer is a list."""
    decoder, found, at = json.JSONDecoder(), [], text.find("{")
    while at != -1:
        try:
            value, end = decoder.raw_decode(text, at)
        except (ValueError, RecursionError):
            end = at + 1
        else:
            if isinstance(value.get("answer"), list):
                found.append((value, at, end))
        at = text.find("{", end)
    return found


def list_in(text):
    """(the items, what it says under complete, a note or None) of an answer; None when no list can be read."""
    found = _objects_with_a_list(text)
    if not found:
        return None
    value, start, end = found[-1]
    note = None
    if text[:start].strip() or text[end:].strip():
        note = "read in a code fence" if "```" in text else "read among other words"
        if len(found) > 1:
            note += f", the last of {len(found)} lists"
    return value["answer"], value.get("complete"), note


def _after_the_list(text):
    """What stands after the list that list_in takes; nothing when it takes none."""
    found = _objects_with_a_list(text)
    return text[found[-1][2]:].strip() if found else ""


def later_list_unread(text, cut):
    """Whether another list begins after the one that list_in takes: that one is then only a draft of an answer that
    cannot be read. cut: the answer ended at its limit, so that an object only begun may have been the list."""
    after = _after_the_list(text)
    return bool(_ANSWER_NAMED.search(after)) or (cut and "{" in after)


def _is_texts(value):
    return isinstance(value, list) and all(isinstance(entry, str) for entry in value)


class _Question:
    """One question of the key. true: each true item as compared, and as written; stands_for: every spelling
    the key knows, as compared, and the item it stands for."""

    def __init__(self, entry, refuse):
        """entry: a JsonObject, as is what it holds under "also"."""
        for field in ("answer", "may", "also"):
            if field in entry.twice:
                refuse(f'"{field}" stands twice')
        may, also = entry.get("may", []), entry.get("also", JsonObject([]))
        for field, value in (("answer", entry.get("answer")), ("may", may)):
            if not _is_texts(value):
                refuse(f'"{field}" is not a list of text')
        if not (isinstance(also, dict) and all(_is_texts(spellings) for spellings in also.values())):
            refuse('"also" is not an object from an item to a list of text')
        if also.twice:
            refuse('an item stands twice in "also"')
        if not entry["answer"]:
            refuse("it has no true item, so no share can be said")
        self.true = {compared(item): item for item in entry["answer"]}
        self.stands_for = {}
        self._places = {}
        self._refuse = refuse
        for field, items in (("answer", entry["answer"]), ("may", may)):
            for number, item in enumerate(items, start=1):
                self._add_item(compared(item), f'item {number} of "{field}"')
        for number, (item, spellings) in enumerate(also.items(), start=1):
            self._add_spellings(compared(item), spellings, f'entry {number} of "also"')

    def _add_item(self, item, place):
        if not item:
            self._refuse(f"{place} is blank")
        if item in self.stands_for:
            self._refuse(f"{place} is the same as {self._places[item]}")
        self.stands_for[item], self._places[item] = item, place

    def _add_spellings(self, item, spellings, place):
        if item not in self.stands_for:
            self._refuse(f'{place} is for an item in neither "answer" nor "may"')
        item = self.stands_for[item]
        for number, spelling in enumerate(map(compared, spellings), start=1):
            here = f"spelling {number} in {place}"
            if not spelling:
                self._refuse(f"{here} is blank")
            if self.stands_for.get(spelling, item) != item:
                self._refuse(f"{here} is the same as {self._places[spelling]}")
            self.stands_for[spelling] = item
            self._places.setdefault(spelling, here)


def _key(path):
    key = read_json(path, object_pairs_hook=JsonObject)
    if not (isinstance(key, dict) and key and all(isinstance(entry, dict) for entry in key.values())):
        raise MarkError(f'{path} is not a key of lists: give a JSON object from each question to {{"answer": [...], '
                        '"may": [...], "also": {...}}.', 4)
    questions = {}
    for name, entry in key.items():
        def refuse(why, name=name):
            raise MarkError(f"{path}, question {name}: {why}; mend the key.", 4)
        if name in key.twice:
            refuse("it stands twice in the key")
        questions[name] = _Question(entry, refuse)
    return questions


def _yes_or_no(complete):
    said = compared(complete)
    return said if said in ("yes", "no") else None


def _marked(question, items, complete, note):
    """One readable answer, marked against its question."""
    named = {}
    for item in items:
        named.setdefault(compared(item), _text(item))
    named.pop("", None)
    found = {question.stands_for.get(item) for item in named} & set(question.true)
    said = _yes_or_no(complete)
    notes = [note] if note else []
    if complete is not None and said is None:
        notes.append(f'"complete" is {_json(complete)}')
    return {"found": len(found), "false": [text for item, text in named.items() if item not in question.stands_for],
            "complete": said, "read": True, "notes": notes,
            "missing": [text for item, text in question.true.items() if item not in found]}


def _nothing_named(question, why):
    return {"found": 0, "false": [], "complete": None, "read": False, "notes": [f"{why}; names nothing"],
            "missing": list(question.true.values())}


def _answer(question, line):
    """One question's answer marked, and whether there was one: line is None when the file has none."""
    if line is None:
        return _nothing_named(question, "no answer in the file"), False
    if line.get("finish") not in ("stop", "length"):
        why = " ".join(str(line.get("error", line.get("finish"))).split())[:200]
        return _nothing_named(question, f"the answer failed ({why})"), False
    cut = line["finish"] == "length"
    cut_where = f"cut at its max_tokens, {line.get('max_tokens', '?')}"
    read = list_in(line["answer"])
    if read is None:
        why = cut_where if cut else 'no JSON object with a list under "answer"'
        return _nothing_named(question, f"cannot be read ({why})"), True
    if later_list_unread(line["answer"], cut):
        why = f"is {cut_where}" if cut else "is not whole JSON with a list"
        return _nothing_named(question, f"cannot be read (a later list begins after the last whole one, and {why})"), True
    marked = _marked(question, *read)
    if cut and _after_the_list(line["answer"]):
        marked["notes"].append(f"{cut_where}, after this list")
    return marked, True


def _model(path, lines):
    models = list(dict.fromkeys(line.get("profile") for line in lines))
    if not models or not all(isinstance(model, str) and model for model in models):
        raise MarkError(f'{path} names no model ("profile"): give the answers file lmt-ask or lmt-batch wrote.', 4)
    if len(models) > 1:
        raise MarkError(f"{path} holds answers of two models or more ({', '.join(models)}): give a file a run.", 4)
    return models[0]


def _run(path, key):
    """One answers file marked, and how many of the key's questions have no answer there."""
    lines = {name: line for name, (_, line) in lmt_answers(path).items()}
    model = _model(path, lines.values())
    answers, not_there = {}, 0
    for name, question in key.items():
        marked, there = _answer(question, lines.get(name))
        not_there += not there
        true = len(question.true)
        answers[name] = {**marked, "true_items": true, "share": marked["found"] / true}
    found, true = (sum(answer[field] for answer in answers.values()) for field in ("found", "true_items"))
    read = [answer for answer in answers.values() if answer["read"]]
    return {
        "run": path, "model": model, "found": found, "true_items": true, "share": found / true,
        "mean_of_questions": statistics.mean(answer["share"] for answer in answers.values()),
        "false_items": sum(len(answer["false"]) for answer in answers.values()),
        "complete": {
            "yes_with_one_missing": sum(a["complete"] == "yes" and bool(a["missing"]) for a in read),
            "no_with_none_missing": sum(a["complete"] == "no" and not a["missing"] for a in read),
            "not_said": sum(a["complete"] is None for a in read)},
        "names_nothing": [name for name, answer in answers.items() if not answer["read"]],
        "not_in_key": [name for name in lines if name not in key], "questions": answers}, not_there


def _models(runs, key):
    """Each model's lowest, middle and highest share, and its share of each question over all its runs."""
    models = {}
    for model in dict.fromkeys(run["model"] for run in runs):
        own = [run for run in runs if run["model"] == model]
        shares = [run["share"] for run in own]
        models[model] = {
            "runs": len(own), "lowest": min(shares), "middle": statistics.median(shares), "highest": max(shares),
            "questions": {name: sum(run["questions"][name]["found"] for run in own) / (len(own) * len(question.true))
                          for name, question in key.items()}}
    return models


def _table(head, rows):
    """A Markdown table, padded so that it can be read in a terminal too."""
    rows = [[str(cell) for cell in row] for row in (head, *rows)]
    widths = [max(map(len, column)) for column in zip(*rows)]
    lines = ["| " + " | ".join(cell.ljust(width) for cell, width in zip(row, widths)) + " |" for row in rows]
    return "\n".join([lines[0], "|" + "|".join("-" * (width + 2) for width in widths) + "|", *lines[1:]])


def _percent(share):
    return f"{100 * share:.1f}%"


def _of(number, thing):
    return f"{number} {thing}{'' if number == 1 else 's'}"


def _items_said(runs, field):
    """A line for each answer with any items under the field; as JSON text, so that no item can break a line."""
    return [f"- {run['run']}, {name}: " + ", ".join(_json(item) for item in answer[field])
            for run in runs for name, answer in run["questions"].items() if answer[field]]


def _notes_said(runs):
    said = []
    for run in runs:
        said += [f"- {run['run']}, {name}: {note}" for name, answer in run["questions"].items()
                 for note in answer["notes"]]
        said += [f"- {run['run']}, {name}: the key has no such question; not counted" for name in run["not_in_key"]]
    return said


def _report(key, runs, models, show_missing):
    true = sum(len(question.true) for question in key.values())
    parts = [
        (f"{_of(len(key), 'question')}, {_of(true, 'true item')}; {_of(len(runs), 'run')} of "
         f"{_of(len(models), 'model')}"),
        _table(["run", "model", "true items found", "share", "mean of the questions' shares", "named falsely",
                '"yes", one missing', '"no", none missing', "not said", "names nothing"],
               [[run["run"], run["model"], f"{run['found']} of {run['true_items']}", _percent(run["share"]),
                 _percent(run["mean_of_questions"]), run["false_items"], *run["complete"].values(),
                 len(run["names_nothing"])] for run in runs]),
        "Each model's share of the true items, over its runs:",
        _table(["model", "runs", "lowest", "middle", "highest"],
               [[name, model["runs"], *(_percent(model[which]) for which in ("lowest", "middle", "highest"))]
                for name, model in models.items()]),
        "Each question's share, over all of a model's runs:",
        _table(["question", "true items", *models],
               [[name, len(question.true), *(_percent(model["questions"][name]) for model in models.values())]
                for name, question in key.items()])]
    for head, lines in (
            ('Named falsely (another spelling of a true item belongs under "also" in the key):',
             _items_said(runs, "false")),
            ("Missing (this is part of the key):", _items_said(runs, "missing") if show_missing else []),
            ("To look at:", _notes_said(runs))):
        if lines:
            parts.append("\n".join([head, *lines]))
    return "\n\n".join(parts)


def _why_not_whole(not_there, not_in_key):
    whys = []
    if not_there:
        whys.append(f"{_of(not_there, 'answer')} {'is' if not_there == 1 else 'are'} not there or failed; ask lmt-ask "
                    "or lmt-batch for them again")
    if not_in_key:
        whys.append(f"{_of(not_in_key, 'answer')} {'is' if not_in_key == 1 else 'are'} to a question the key has not; "
                    "see whether this is the key of these questions")
    return whys


def mark_lists(a):
    given = set()
    for path in a.answers:
        if os.path.realpath(path) in given:
            raise MarkError(f"{path} is given twice: give each run once.", 2)
        given.add(os.path.realpath(path))
    key = _key(a.key)
    marked = [_run(path, key) for path in a.answers]
    runs = [run for run, _ in marked]
    models = _models(runs, key)
    if a.json:
        if not a.show_missing:
            for run in runs:
                for answer in run["questions"].values():
                    del answer["missing"]
        questions = {name: {"true_items": len(question.true)} for name, question in key.items()}
        print(_json({"questions": questions, "runs": runs, "models": models}, indent=1))
    else:
        print(_report(key, runs, models, a.show_missing))
    whys = _why_not_whole(sum(not_there for _, not_there in marked), sum(len(run["not_in_key"]) for run in runs))
    for why in whys:
        print(f"mark: the figures are not whole: {why}.", file=sys.stderr)
    return 6 if whys else 0
