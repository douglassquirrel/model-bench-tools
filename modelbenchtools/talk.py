"""The pure parts of a turn with the model (PLAN.md, "Step 2", attempt), as the harness attempt
replaces does them."""

import codecs
import re

from modelbenchtools.printed import Kept

_RULES = """You are working alone in a folder that {folder}. You act by writing blocks like these in your answer, as many as you
like; they are carried out in order, and the results come back in the next message:

<write path="NAME">
the whole content of the file
</write>

<edit path="NAME">
<old>text that is in the file exactly once</old>
<new>what replaces it</new>
</edit>

<run>a shell command, run with bash in your folder, at most {seconds} seconds</run>

Nothing else you write is carried out. Files are written in your own folder only. There is no network; python3 is {python}.
A run is cut at 8,000 characters of output. Work in small steps, as the task says, and keep DIARY.md as you go. Do not leave
blocks half-written at the end of an answer. When everything in the task is done and all {whose} tests pass, answer with the line
<done/> and no other block.
"""
_EARLIER = "already holds your own earlier work (the task says what is there)"
_OUTPUT_FIRST, _OUTPUT_LAST = 3000, 5000
_KEPT_LAST = 6


def rules_text(python_said, command_seconds, start_from, given, turns, minutes):
    text = _RULES.format(folder=_EARLIER if start_from else "starts empty",
                         seconds=command_seconds, python=python_said,
                         whose="the" if given else "your")
    if turns and minutes:
        return text + (f"You have at most {turns} answers and {int(minutes)} minutes; when they "
                       "are used up, the files are taken as they are.")
    return text + ("There is no limit on the number of answers or on time: take what the task "
                   "needs, and stop only when it is done.")


class NoteNotClosed(ValueError):
    """The task begins with <!--, a note for its setter, that is never closed."""


def task_for_model(text):
    """The task as the model sees it: a leading HTML comment, a note for us, is taken off."""
    if text.startswith("<!--"):
        _note, closed, rest = text.partition("-->")
        if not closed:
            raise NoteNotClosed(text[:40])
        return rest.lstrip("\n")
    return text


def clean_answer(text, reasoning, think, finish="stop"):
    """The answer without its reasoning, and whether it was cut off while still reasoning (then
    nothing in it is carried out): only an answer stopped at the length limit, since a reasoning
    parser leaves an answer given without thinking as plain content with no reasoning."""
    if think and not reasoning and "</think>" not in text and finish == "length":
        return "", True
    clean = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    return clean.split("</think>")[-1], False


def said_done(clean):
    return re.search(r"^\s*<done/>\s*$", clean, flags=re.MULTILINE) is not None


class Output:
    """What a command printed, as the model is told it: taken in blocks of bytes, and of a long one only the start and the end, so
    that one that prints without end is not held."""

    def __init__(self):
        self._letters = codecs.getincrementaldecoder("utf-8")("replace")
        self._kept, self._first = Kept(_OUTPUT_FIRST, _OUTPUT_LAST), []

    def take(self, block, final=False):
        first = self._kept.add(self._letters.decode(block, final))
        if first:  # after the start is full every piece leaves an empty one, and a program can print millions
            self._first.append(first)

    def told(self):
        self.take(b"", final=True)
        left_out, last = self._kept.end()
        return "".join(self._first) + (f"\n[... {left_out} characters left out ...]\n" if left_out else "") + last


def shorten_talk(messages, max_context):
    """Older messages shortened, oldest first, until the talk fits; the rules, the task and the
    last six messages are never shortened."""
    messages = [dict(message) for message in messages]

    def size():
        return sum(len(message["content"]) for message in messages) // 3

    index = 2
    while size() > max_context and index < len(messages) - _KEPT_LAST:
        content = messages[index]["content"]
        if len(content) > 400:
            messages[index]["content"] = (content[:200] + "\n[... older text left out to save "
                                          "room ...]\n" + content[-150:])
        index += 1
    return messages


def shorten_by_count(messages, limit, count):
    """With --window: the talk shortened in place until count(messages), the server's own count of
    the prompt, is within limit. First older answers' reasoning is dropped (the last 6 answers keep
    theirs, then only the last 2), then older texts are shortened twenty messages at a time (the
    last 4 kept whole), counting again after each step. Returns the trim event's fields, or None
    when the talk already fits."""
    tokens = count(messages)
    if tokens <= limit:
        return None
    before, dropped, shortened = tokens, 0, 0
    answers = [message for message in messages if message["role"] == "assistant"]
    for keep in (6, 2):
        for message in answers[:-keep]:
            if message.get("reasoning"):
                message.pop("reasoning")
                dropped += 1
        tokens = count(messages)
        if tokens <= limit:
            break
    index = 2
    while tokens > limit and index < len(messages) - 4:
        for message in messages[index:min(index + 20, len(messages) - 4)]:
            content = message["content"]
            if len(content) > 400:
                message["content"] = (content[:200] + "\n[... older text left out to save "
                                      "room ...]\n" + content[-150:])
                shortened += 1
        index += 20
        tokens = count(messages)
    return {"tokens_before": before, "tokens_after": tokens, "limit": limit,
            "reasoning_dropped": dropped, "texts_shortened": shortened}
