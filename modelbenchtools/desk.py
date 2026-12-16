"""desk: the page a person marks at a desk, and the reading of it back as pair marks (PLAN.md,
"mark", "Pair agreement and a desk sheet"). Every line of the question and the answers is quoted
with ">", so nothing an answer says can be taken for the person's own lines."""

import json

_INTRO = ('For each item, write after "Preferred:" the letter of the answer you prefer, or the '
          'word equal. Write a few words after "Why:" if you like. Change nothing else: lines '
          'that begin with ">" are the question and the answers.')
_HEADING = "## Item "


class DeskError(Exception):
    """A page or sheet that cannot be used; the message says why."""


def _text(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _quoted(text):
    return "\n".join(">" if not line else f"> {line}" for line in text.split("\n"))


def page(name, lines):
    """The Markdown page for a sheet's lines: item, context fields, lettered answers, then the
    person's own two lines."""
    out = [f"# Marking page: {name}", "", _INTRO, ""]
    for line in lines:
        out += [f"{_HEADING}{line['item']}", ""]
        for field, value in line.items():
            if field not in ("item", "answers"):
                out += [_quoted(f"**{field}:** {_text(value)}"), ""]
        for letter, answer in line["answers"].items():
            out += [f"### {letter}", "", _quoted(_text(answer)), ""]
        out += ["Preferred: ", "Why: ", ""]
    return "\n".join(out) + "\n"


def _sections(text, ids):
    """{item: the lines under its heading}, refusing an item missing from the page or not on the
    sheet. A quoted line starts with ">", so it is never a heading or a line of the person's."""
    sections, current = {}, None
    for line in text.split("\n"):
        if line.startswith(_HEADING):
            current = sections.setdefault(line[len(_HEADING):].rstrip(), [])
        elif current is not None:
            current.append(line)
    for item in ids:
        if item not in sections:
            raise DeskError(f"the page has no item {item} from the sheet.")
    for item in sections:
        if item not in ids:
            raise DeskError(f"the page has an item {item} that is not on the sheet.")
    return sections


def _only(item, lines, word):
    found = [line[len(word) + 1:].strip() for line in lines if line.startswith(word + ":")]
    if len(found) > 1:
        raise DeskError(f"the item {item} has more than one \"{word}:\" line: keep one.")
    return found[0] if found else ""


def read_page(text, lines):
    """(the pair marks of the items marked, the items not marked), from a filled page."""
    letters = {str(line["item"]): list(line["answers"]) for line in lines}
    sections = _sections(text, list(letters))
    marks, unmarked = [], []
    for item, options in letters.items():
        typed = _only(item, sections[item], "Preferred")
        why = _only(item, sections[item], "Why")
        if not typed:
            unmarked.append(item)
            continue
        value = "equal" if typed.lower() == "equal" else typed.upper()
        if value != "equal" and value not in options:
            names = (", ".join(options[:-1]) + " or " + options[-1]) if len(options) > 1 else options[0]
            raise DeskError(f"the item {item} has {typed!r} after \"Preferred:\": write {names}, "
                            "or equal.")
        marks.append({"item": item, **{letter: {} for letter in options}, "preferred": value,
                      **({"why": why} if why else {})})
    return marks, unmarked
