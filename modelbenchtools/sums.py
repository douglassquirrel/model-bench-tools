"""Reading a SHA-256 list in shasum -a 256 form, and taking sums of files."""

import hashlib
import re

from modelbenchtools.errors import ExamError

_LINE = re.compile(r"([0-9A-Fa-f]{64}) [ *](.+)")


def _refuse(path, problem):
    raise ExamError(f"{path}: {problem}; fix the sums list and run again.", 2)


def read_sums(path):
    """A dictionary from each listed path (relative, with /) to its lower-case sum."""
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except FileNotFoundError:
        raise ExamError(f"no sums file at {path}; give the list sent with the attempts.", 2) from None
    except UnicodeDecodeError:
        _refuse(path, "the file is not UTF-8 text")
    sums = {}
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        match = _LINE.fullmatch(line)
        if not match:
            _refuse(path, f"line {number} is not '<64 hex digits>  <path>'")
        digest, name = match.group(1).lower(), match.group(2)
        if name.startswith("/") or ".." in name.split("/"):
            _refuse(path, f"line {number} names a path outside the folder the attempts came in")
        if name in sums:
            _refuse(path, f"{name} is listed twice")
        sums[name] = digest
    return sums


def sum_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


