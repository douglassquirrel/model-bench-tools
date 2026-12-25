"""The files mark reads, and the one error its verbs raise on purpose: for mark.py and lists.py."""

import json


class MarkError(Exception):
    """A plain message, and the exit code to leave with."""

    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def read_text(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        raise MarkError(f"cannot read {path}: it is not there.", 2) from None
    except OSError as error:
        raise MarkError(f"cannot read {path}: {error.strerror}.", 2) from None
    except UnicodeDecodeError:
        raise MarkError(f"{path} is not text in UTF-8; give a text file.", 4) from None


class JsonObject(dict):
    """A JSON object that still knows which of its names stood in the file more than once: a dict keeps the last alone."""

    def __init__(self, pairs):
        super().__init__(pairs)
        names = [name for name, _ in pairs]
        self.twice = [name for name in self if names.count(name) > 1] if len(names) > len(self) else []


def read_json(path, **how):
    """The file's JSON; how is json.loads's own."""
    try:
        return json.loads(read_text(path), **how)
    except ValueError:
        raise MarkError(f"{path} is not JSON; give a JSON file.", 4) from None


def read_jsonl(path):
    """(line number, value) for each line that is not blank. Only a line feed ends a line: JSON text may hold the other
    line separators that splitlines() cuts at."""
    found = []
    for number, line in enumerate(read_text(path).split("\n"), start=1):
        if not line.strip():
            continue
        try:
            found.append((number, json.loads(line)))
        except ValueError:
            raise MarkError(f"{path}, line {number}, is not JSON; give JSON lines.", 4) from None
    return found


def lmt_answers(path):
    """{id: (line number, answer line)} from lmt-batch's answers file, the last line for an id
    counting; nothing read past a line that is not lmt-batch's."""
    answers = {}
    for number, line in read_jsonl(path):
        if not isinstance(line, dict) or "id" not in line:
            raise MarkError(f"{path}, line {number}, has no id: give the answers file lmt-batch "
                            "wrote.", 4)
        answers[str(line["id"])] = (number, line)
    for name, (number, line) in answers.items():
        if line.get("finish") in ("stop", "length") and not isinstance(line.get("answer"), str):
            raise MarkError(f"{path}, line {number} ({name}), has an answer that is not text.", 4)
    return answers
