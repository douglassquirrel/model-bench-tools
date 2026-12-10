"""letter: letter finished attempts at random for blind marking (PLAN.md, "letter")."""

import argparse
import difflib
import json
import os
import random
import re
import shutil
import sys

from modelbenchtools.errors import ExamError as LetterError
from modelbenchtools.sums import read_sums, sum_of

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
    parser.add_argument("--fixed", action="store_true",
                        help="draw nothing: the first SOURCE gets the first LETTER, and so on")
    parser.add_argument("--mends", metavar="OLD", nargs="+", default=[],
                        help="with --fixed: the earlier letter each attempt mends, already in "
                        "OUT, one per LETTER in the same order")
    parser.add_argument("--given", metavar="NAME", nargs="+", default=[],
                        help="with --mends: files given unchanged from the earlier round; each "
                        "must be byte for byte OUT/OLD/NAME")
    parser.add_argument("--diff", metavar="NAME", nargs="+", default=[],
                        help="with --mends: files to diff against the earlier letter's")
    parser.add_argument("--diffs", metavar="FOLDER",
                        help="with --diff: a new folder for the diffs, OLD-to-LETTER-NAME.diff")
    parser.add_argument("--given-sums", metavar="FILE",
                        help="with --fixed: a SHA-256 list (paths LETTER/NAME) of what was "
                        "given to each attempt in this round; each listed file must match")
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


def _check_letters(letters):
    for letter in letters:
        if not _LETTER.fullmatch(letter):
            raise LetterError(f"{letter!r}: a LETTER is one or two capital letters, such as A "
                              "or AB.", 2)


def _check_mending_arguments(arguments):
    if arguments.mends and not arguments.fixed:
        raise LetterError("--mends needs --fixed: a mending round's letters are set, not drawn.",
                          2)
    if arguments.given_sums and not arguments.fixed:
        raise LetterError("--given-sums needs --fixed: its paths name the letters, which must "
                          "be set, not drawn.", 2)
    if arguments.given and not arguments.mends:
        raise LetterError("--given needs --mends: the given files are checked against the "
                          "earlier letters.", 2)
    if arguments.diff and not arguments.diffs:
        raise LetterError("--diff needs --diffs, the folder to write the diffs in.", 2)
    if arguments.diffs and not arguments.diff:
        raise LetterError("--diffs needs --diff, the files to diff.", 2)
    if arguments.diff and not arguments.mends:
        raise LetterError("--diff needs --mends: each file is diffed against the earlier "
                          "letter's.", 2)
    for option, names in (("--given", arguments.given), ("--diff", arguments.diff)):
        for name in names:
            if name not in arguments.files:
                raise LetterError(f"{option} {name} is not among --files; it must be copied "
                                  "too.", 2)
    if not arguments.mends:
        return
    _check_letters(arguments.mends)
    if len(arguments.mends) != len(arguments.letters):
        raise LetterError(f"{len(arguments.letters)} letters but {len(arguments.mends)} earlier "
                          "letters: give one earlier letter for each, in the same order.", 2)
    for old in arguments.mends:
        if old in arguments.letters:
            raise LetterError(f"{old} cannot mend itself or another letter of this round; give "
                              "the earlier letters.", 2)


def _read_given_sums(arguments):
    """The list of what was given, as {(LETTER, NAME): sum}; empty without --given-sums."""
    path = arguments.given_sums
    if path is None:
        return {}
    if not os.path.isfile(path):
        raise LetterError(f"no list of given files at {path}; give the SHA-256 list of what "
                          "was given to each attempt.", 2)
    given = {}
    for listed, digest in read_sums(path).items():
        letter, _, name = listed.partition("/")
        if letter not in arguments.letters:
            raise LetterError(f"{path}: {listed}: {letter} is not one of the letters given; "
                              "list only this round's letters.", 2)
        if name not in arguments.files:
            raise LetterError(f"{path}: {listed}: {name} is not among --files; list only "
                              "files that are copied.", 2)
        given[(letter, name)] = digest
    return given


def _check_mending(arguments, sources, given):
    for letter, source in zip(arguments.letters, sources):
        for name in arguments.files:
            digest = given.get((letter, name))
            if digest is not None and sum_of(os.path.join(source, name)) != digest:
                raise LetterError(f"{letter}: {name} is not what was given (its sum in "
                                  f"{arguments.given_sums}); nothing was lettered.", 4)
    if not arguments.mends:
        return
    for old in arguments.mends:
        if not os.path.isdir(os.path.join(arguments.out, old)):
            raise LetterError(f"{old} is not lettered in {arguments.out}; letter the earlier "
                              "round there first, or give its letter.", 4)
    for letter, old, source in zip(arguments.letters, arguments.mends, sources):
        for name in arguments.given:
            earlier = os.path.join(arguments.out, old, name)
            if not os.path.isfile(earlier) or sum_of(earlier) != sum_of(
                    os.path.join(source, name)):
                missing = "" if os.path.isfile(earlier) else f" ({old} has no {name})"
                raise LetterError(f"{letter}: {name} differs from {old}/{name}{missing}; "
                                  "nothing was lettered.", 4)
        for name in arguments.diff:
            if not os.path.isfile(os.path.join(arguments.out, old, name)):
                raise LetterError(f"{old} has no {name} to diff against; nothing was "
                                  "lettered.", 4)


def _check_arguments(arguments):
    _check_letters(arguments.letters)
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
    _check_mending_arguments(arguments)
    given = _read_given_sums(arguments)
    out = os.path.realpath(arguments.out)
    folders = [arguments.out] + [os.path.dirname(os.path.abspath(path)) for path in (
        arguments.sums, arguments.key, arguments.diffs) if path is not None]
    for folder in folders:
        if not os.path.isdir(folder):
            raise LetterError(f"no folder at {folder}; make it, or give another.", 2)
    if _inside(os.path.realpath(arguments.key), out):
        raise LetterError(f"the key would go out with the attempts: put it outside {out}.", 2)
    for there in [os.path.join(arguments.out, letter) for letter in arguments.letters] + [
            path for path in (arguments.sums, arguments.key, arguments.diffs)
            if path is not None]:
        if os.path.lexists(there):
            raise LetterError(f"already lettered: nothing done ({there} is there). Letter into "
                              "a new folder, or give new names for the sums and the key.", 3)
    for source in sources:
        _check_source(source, arguments.files, arguments.exact)
    _check_mending(arguments, sources, given)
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
    if arguments.diffs is not None:
        os.mkdir(arguments.diffs)
        written.append(arguments.diffs)
        for letter, old in zip(arguments.letters, arguments.mends):
            for name in arguments.diff:
                _write_diff(arguments, old, letter, name)
    for path, text in ((arguments.sums, "".join(lines)),
                       (arguments.key, json.dumps(key, indent=1) + "\n")):
        with open(path, "x", encoding="utf-8") as handle:
            written.append(path)
            handle.write(text)
    return lines


def _lines(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
        return handle.read().splitlines(keepends=True)


def _write_diff(arguments, old, letter, name):
    diff = difflib.unified_diff(_lines(os.path.join(arguments.out, old, name)),
                                _lines(os.path.join(arguments.out, letter, name)),
                                f"{old}/{name}", f"{letter}/{name}")
    with open(os.path.join(arguments.diffs, f"{old}-to-{letter}-{name}.diff"), "x",
              encoding="utf-8", errors="surrogateescape", newline="") as handle:
        handle.write("".join(diff))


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
        print(f"would letter {_and(arguments.letters)}"
              f"{' (set, not drawn)' if arguments.fixed else ''}: {len(order)} attempts, "
              f"{len(arguments.files)} files each, into {arguments.out}; sums to "
              f"{arguments.sums}; key to {arguments.key}"
              f"{'' if arguments.diffs is None else f'; diffs to {arguments.diffs}'}")
        return 0
    if not arguments.fixed:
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
    if arguments.diffs is not None:
        print(f"diffs written to {arguments.diffs}")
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
