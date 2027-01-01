"""exam receive: copy attempts in, read-only, checked against their SHA-256 list."""

import os
import shutil
import stat
import sys
import unicodedata

from modelbenchtools.errors import ExamError
from modelbenchtools.sums import read_sums, sum_of


class Refused(Exception):
    """One letter is refused; the others go ahead."""


def _same_form(name):
    return unicodedata.normalize("NFC", name)


def _files_under(letter, folder):
    """Every file under folder, as paths relative to it with /; refuses anything else."""
    found = []
    for top, folders, names in os.walk(folder):
        for name in folders + names:
            path = os.path.join(top, name)
            shown = letter + "/" + os.path.relpath(path, folder).replace(os.sep, "/")
            mode = os.lstat(path).st_mode
            if stat.S_ISLNK(mode):
                raise Refused(f"{shown} is a link")
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise Refused(f"{shown} is not a plain file or folder")
            if stat.S_ISREG(mode):
                found.append(os.path.relpath(path, folder).replace(os.sep, "/"))
    return sorted(found)


def _check_against_list(letter, origin, files, sums):
    """The sum each file must have, keyed by its name on disk; refuses any mismatch."""
    listed = {_same_form(name): digest for name, digest in sums.items()
              if name.startswith(letter + "/")}
    wanted = {}
    for name in files:
        key = _same_form(letter + "/" + name)
        if key not in listed:
            raise Refused(f"{letter}/{name} is not in the sums list")
        wanted[name] = listed.pop(key)
    if listed:
        raise Refused(f"{min(listed)} is listed but did not arrive")
    for name, digest in wanted.items():
        if sum_of(os.path.join(origin, name)) != digest:
            raise Refused(f"{letter}/{name} does not match its sum")
    return wanted


def _make_read_only(folder):
    for top, folders, names in os.walk(folder, topdown=False):
        for name in names:
            os.chmod(os.path.join(top, name), 0o444)
        for name in folders:
            os.chmod(os.path.join(top, name), 0o555)
    os.chmod(folder, 0o555)


def _copy_in(letter, origin, incoming, wanted):
    os.mkdir(incoming)
    try:
        for name, digest in wanted.items():
            target = os.path.join(incoming, name)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(os.path.join(origin, name), target)
            if sum_of(target) != digest:
                raise Refused(f"{letter}/{name} changed while it was copied")
    except BaseException:
        shutil.rmtree(incoming, ignore_errors=True)
        raise
    _make_read_only(incoming)


def _receive_letter(test_folder, letter, source, sums_path, sums, now, dry_run):
    attempts = os.path.join(test_folder, "attempts")
    final = os.path.join(attempts, letter)
    record = os.path.join(attempts, letter + ".received.txt")
    if os.path.lexists(record):
        raise Refused(f"{letter} was received already")
    origin = os.path.join(source, letter)
    if not os.path.isdir(origin) or os.path.islink(origin):
        raise Refused(f"no folder {letter} in {source}")
    wanted = _check_against_list(letter, origin, _files_under(letter, origin), sums)
    # In place with no record: a run was cut between the two. Only what is still as the list has it is recorded.
    unrecorded = os.path.lexists(final)
    if unrecorded:
        try:
            _check_against_list(letter, final, _files_under(letter, final), sums)
        except Refused:
            raise Refused(f"{letter} was received already, and attempts/{letter} is not as the list has it") from None
    if dry_run:
        return len(wanted)
    os.makedirs(attempts, exist_ok=True)
    incoming = os.path.join(attempts, "." + letter + ".incoming")
    if not unrecorded:
        if os.path.lexists(incoming):
            raise Refused(f"{incoming} is left from an earlier run; look at it, remove it, run again")
        _copy_in(letter, origin, incoming, wanted)
        os.rename(incoming, final)
    lines = [
        "received: " + now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "from: " + source,
        "sums: " + sums_path,
    ]
    lines += [f"{digest}  {letter}/{name}" for name, digest in sorted(wanted.items())]
    with open(record + ".new", "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    os.replace(record + ".new", record)
    return len(wanted)


def receive(test_folder, letters, source, sums_path, now, dry_run=False):
    if not os.path.isdir(source):
        raise ExamError(f"no folder at {source}; give the folder the attempts arrived in.", 2)
    source = os.path.realpath(source)
    sums_path = os.path.realpath(sums_path)
    sums = read_sums(sums_path)
    refused = 0
    for letter in letters:
        try:
            count = _receive_letter(test_folder, letter, source, sums_path, sums, now, dry_run)
        except Refused as reason:
            refused += 1
            print(f"exam: {letter} refused: {reason}", file=sys.stderr)
            continue
        if dry_run:
            print(f"{letter}: would receive {count} files (dry run: nothing copied)")
        else:
            print(f"{letter}: received {count} files")
    sys.stdout.flush()
    return 3 if refused else 0
