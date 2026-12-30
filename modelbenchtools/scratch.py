"""The scratch folder a model's code runs in: made, filled, run in and removed. The one home for these: whatever runs or marks a model's
code uses them (PLAN.md, "Request 147")."""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
import sys
import tempfile
import time

from modelbenchtools.printed import Kept, run_reading

# The scratch folders of this command that could not be removed (cli.main empties it and ends with LEFT_BEHIND if any).
left = []
LEFT_BEHIND = 7
_TRIES = 5
# Of a file a model's code left, no more than this is read: the outcomes of thousands of tests are a few MiB.
MOST_READ = 64 * 1024 * 1024

# Of what a command prints, the bytes kept in its raw file: the first and the last.
RAW_FIRST = 8 * 1024 * 1024
RAW_LAST = 2 * 1024 * 1024


def new_scratch():
    """A scratch folder, its path resolved (macOS's temporary folder is a link)."""
    return os.path.realpath(tempfile.mkdtemp(prefix="exam-"))


def _closed(info):
    return stat.S_ISDIR(info.st_mode) and info.st_mode & stat.S_IRWXU != stat.S_IRWXU


def _open_one(folder):
    """A closed folder opened to us, and nothing that has taken its place meanwhile: something of a model's may still be dying."""
    opened = stat.S_IRWXU
    if hasattr(os, "O_PATH"):  # Linux: what is held here cannot be changed for a link
        handle = os.open(folder, os.O_PATH | os.O_NOFOLLOW)
        try:
            info = os.fstat(handle)
            if _closed(info):
                os.chmod(f"/proc/self/fd/{handle}", stat.S_IMODE(info.st_mode) | opened)
        finally:
            os.close(handle)
    else:
        info = os.lstat(folder)
        if _closed(info):
            os.chmod(folder, stat.S_IMODE(info.st_mode) | opened, follow_symlinks=False)


def _open_folders(top):
    """Every folder made ours to empty: a model's code can close one. A link is passed over, since chmod would open what it leads to,
    which may be any file of this account; so is a file, which goes with its folder's leave and may have another name elsewhere."""
    waiting = [top]
    while waiting:
        folder = waiting.pop()
        # What cannot be opened is left to rmtree, which says so if it matters.
        with contextlib.suppress(OSError):
            _open_one(folder)
            with os.scandir(folder) as found:
                waiting += [entry.path for entry in found if entry.is_dir(follow_symlinks=False)]


def remove(path):
    """A file or a link, or a folder with all that is in it, though folders in it, or it, be closed. Nothing outside it is touched."""
    if os.path.isdir(path) and not os.path.islink(path):
        _open_folders(path)
        shutil.rmtree(path)
    else:
        os.remove(path)


def _pause(seconds):
    time.sleep(seconds)


def _clear(folder):
    """A scratch folder removed, tried for a second: something of a model's may still be writing in it. One that will not go is
    said and kept in left, and nothing is raised: what was done in it stands."""
    for attempt in range(_TRIES):
        try:
            return remove(folder)
        except (OSError, RecursionError) as error:  # RecursionError: folders very deep in one another
            why = error
        if attempt + 1 < _TRIES:
            _pause(1 / _TRIES)
    left.append(folder)
    print(f"exam: a scratch folder could not be removed and is LEFT at {folder} ({why}). It may hold the kept-back tests: remove it "
          "by hand. The results are kept.", file=sys.stderr)
    return None


@contextlib.contextmanager
def scratch_folder():
    """A new scratch folder for one run, removed at its end however it ends."""
    folder = new_scratch()
    try:
        yield folder
    finally:
        _clear(folder)


def read_left(path):
    """The bytes of a file that a model's code could have put there, or None if it is not to be read: not there, not an ordinary
    file, closed to us, or over MOST_READ. A link is not followed and a named pipe is not waited on."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return None
        with os.fdopen(handle, "rb", closefd=False) as opened:
            data = opened.read(MOST_READ + 1)
    finally:
        os.close(handle)
    return None if len(data) > MOST_READ else data


def copy_folder(source, target):
    """Contents only, never modes: received folders are read-only, the copy must not be."""
    for top, folders, names in os.walk(source):
        here = os.path.join(target, os.path.relpath(top, source))
        os.makedirs(here, exist_ok=True)
        for name in names:
            shutil.copyfile(os.path.join(top, name), os.path.join(here, name))


@contextlib.contextmanager
def _raw_file(path):
    """A new file for what a command prints; what is given back takes each block of it. The two ends are kept, and what was left out
    between them is said there."""
    kept = Kept(RAW_FIRST, RAW_LAST)
    with open(path, "xb") as handle:
        try:
            yield lambda block: handle.write(kept.add(block))
        finally:
            left_out, last = kept.end()
            if left_out:
                handle.write(f"\n[... {left_out} bytes left out: exam keeps the first {RAW_FIRST} and the last {RAW_LAST} bytes of what a "
                             "command prints ...]\n".encode())
            if last:
                handle.write(last)


def was_cut(raw_path):
    """Whether a raw file holds only the two ends of what was printed: it is then longer than both, by the words between them."""
    return os.path.getsize(raw_path) > RAW_FIRST + RAW_LAST


def sandboxed(command, cwd, environment, scratch, sandbox, time_limit, stdout_path,
              stderr_path=None, deny_exec=(), read_only=()):
    """Runs command inside the sandbox, writing allowed only under scratch. Its output goes to new
    files (stderr with stdout unless stderr_path is given), of which only the two ends are kept when
    it is long (RAW_FIRST, RAW_LAST). Returns the exit code, or None when it
    was killed, with its whole process group, at the time limit. deny_exec: programs the sandbox
    refuses to start. read_only: files outside scratch the command must be able to read. Every
    path is given to the sandbox as an argument of its own (sandboxes.py)."""
    full = sandbox.line(command, cwd, scratch, deny_exec=deny_exec, read_only=read_only)
    with contextlib.ExitStack() as files:
        out = files.enter_context(_raw_file(stdout_path))
        err = files.enter_context(_raw_file(stderr_path)) if stderr_path else None
        return run_reading(full, time_limit, out, err, cwd=cwd, env=environment, start_new_session=True)
