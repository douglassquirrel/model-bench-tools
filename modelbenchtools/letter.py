"""letter: letter finished attempts at random for blind marking (PLAN.md, "letter")."""

import argparse
import json
import os
import random
import re
import shutil
import sys

from modelbenchtools.errors import ExamError as LetterError
from modelbenchtools.sums import sum_of

_LETTER = re.compile(r"[A-Z]{1,2}")


def _parser():
    parser = argparse.ArgumentParser(
        prog="letter",
        description="Letter finished attempts at random for blind marking: copy the named files "
        "of each attempt into OUT/LETTER, write their SHA-256 list, and write the key (which "
        "attempt got which letter) to a file of its own, never printed.",
    )
    parser.add_argument("sources", metavar="SOURCE", nargs="+",
                        help="an attempt's folder, one for each letter")
    parser.add_argument("--letters", metavar="LETTER", nargs="+", required=True,
                        help="the letters to give, one or two capitals each, one per attempt")
    parser.add_argument("--files", metavar="NAME", nargs="+", required=True,
                        help="the files to copy from each attempt's folder; nothing else goes")
    parser.add_argument("--out", metavar="FOLDER", required=True,
                        help="the folder sent to the marker: the copies go in OUT/LETTER")
    parser.add_argument("--sums", metavar="FILE", required=True,
                        help="a new file for the SHA-256 list (shasum -a 256 form)")
    parser.add_argument("--key", metavar="FILE", required=True,
                        help="a new file for the key, outside OUT; it is never printed")
    parser.add_argument("--exact", action="store_true",
                        help="refuse an attempt whose folder holds anything besides the files")
    parser.add_argument("--dry-run", action="store_true",
                        help="make every check, say what would be written, and write nothing")
    return parser


def _and(letters):
    return letters[0] if len(letters) == 1 else ", ".join(letters[:-1]) + " and " + letters[-1]


def _once_each(items, what):
    seen = set()
    for item in items:
        if item in seen:
            raise LetterError(f"{what} {item} is given twice; give each once.", 2)
        seen.add(item)


def _inside(path, folder):
    return os.path.commonpath([path, folder]) == folder


def _check_arguments(arguments):
    for letter in arguments.letters:
        if not _LETTER.fullmatch(letter):
            raise LetterError(f"{letter!r}: a LETTER is one or two capital letters, such as A "
                              "or AB.", 2)
    _once_each(arguments.letters, "the letter")
    sources = [os.path.realpath(source) for source in arguments.sources]
    _once_each(sources, "the attempt")
    if len(sources) != len(arguments.letters):
        raise LetterError(f"{len(sources)} attempts but {len(arguments.letters)} letters: give "
                          "one letter for each attempt.", 2)
    for name in arguments.files:
        if "/" in name or name in ("", ".", ".."):
            raise LetterError(f"{name!r}: give a file's name in the attempt's folder, "
                              "without /.", 2)
        if "\n" in name or "\r" in name:
            raise LetterError(f"{name!r}: a file name with a line break cannot go in the sums "
                              "list; rename the file in the attempt's folder.", 2)
    _once_each(arguments.files, "the file name")
    out = os.path.realpath(arguments.out)
    for folder in (arguments.out, os.path.dirname(os.path.abspath(arguments.sums)),
                   os.path.dirname(os.path.abspath(arguments.key))):
        if not os.path.isdir(folder):
            raise LetterError(f"no folder at {folder}; make it, or give another.", 2)
    if _inside(os.path.realpath(arguments.key), out):
        raise LetterError(f"the key would go out with the attempts: put it outside {out}.", 2)
    for there in [os.path.join(arguments.out, letter) for letter in arguments.letters] + [
            arguments.sums, arguments.key]:
        if os.path.lexists(there):
            raise LetterError(f"already lettered: nothing done ({there} is there). Letter into "
                              "a new folder, or give new names for the sums and the key.", 3)
    for source in sources:
        _check_source(source, arguments.files, arguments.exact)
    return sources


def _check_source(source, names, exact):
    if not os.path.isdir(source):
        raise LetterError(f"{source} is not a folder; give each attempt's folder.", 4)
    for name in names:
        path = os.path.join(source, name)
        if not os.path.lexists(path):
            raise LetterError(f"{source}: {name} is missing; nothing was lettered.", 4)
        if os.path.islink(path) or not os.path.isfile(path):
            raise LetterError(f"{source}: {name} is not a plain file (a folder or a symbolic "
                              "link); nothing was lettered.", 4)
    others = sorted(set(os.listdir(source)) - set(names))
    if exact and others:
        raise LetterError(f"{source} holds more than the named files: {', '.join(others)}; "
                          "nothing was lettered.", 4)


def _write(arguments, key, written):
    """Copy, then the sums, then the key; each path is noted in written once this run made it."""
    lines = []
    for letter, source in key.items():
        folder = os.path.join(arguments.out, letter)
        os.mkdir(folder)
        written.append(folder)
        for name in arguments.files:
            copy = os.path.join(folder, name)
            shutil.copy(os.path.join(source, name), copy)
            lines.append(f"{sum_of(copy)}  {letter}/{name}\n")
    for path, text in ((arguments.sums, "".join(lines)),
                       (arguments.key, json.dumps(key, indent=1) + "\n")):
        with open(path, "x", encoding="utf-8") as handle:
            written.append(path)
            handle.write(text)
    return lines


def _remove(written):
    for path in reversed(written):
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            os.remove(path)


def _system_shuffle(items):
    random.SystemRandom().shuffle(items)


def _letter(arguments, shuffle):
    order = _check_arguments(arguments)
    if arguments.dry_run:
        print(f"would letter {_and(arguments.letters)}: {len(order)} attempts, "
              f"{len(arguments.files)} files each, into {arguments.out}; sums to "
              f"{arguments.sums}; key to {arguments.key}")
        return 0
    shuffle(order)
    key = dict(zip(arguments.letters, order))
    written = []
    try:
        lines = _write(arguments, key, written)
    except OSError as error:
        _remove(written)
        raise LetterError(f"could not write the lettered attempts ({error.strerror or error}); "
                          "what this run wrote is removed. Fix the cause and run again.",
                          5) from None
    print(f"lettered {_and(arguments.letters)} into {arguments.out}; key written to "
          f"{arguments.key} (not shown)")
    print("".join(lines), end="")
    return 0


def main(argv=None, shuffle=_system_shuffle):
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as leaving:
        return leaving.code if isinstance(leaving.code, int) else 2
    try:
        return _letter(arguments, shuffle)
    except LetterError as error:
        print(f"letter: {error.message}", file=sys.stderr)
        return error.code
