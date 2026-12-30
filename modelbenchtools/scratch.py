"""The scratch folder a model's code runs in: made, filled, run in and removed. The one home for these: whatever runs or marks a model's
code uses them (PLAN.md, "Request 147")."""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
import tempfile

from modelbenchtools.printed import Kept, run_reading

# Of what a command prints, the bytes kept in its raw file: the first and the last.
RAW_FIRST = 8 * 1024 * 1024
RAW_LAST = 2 * 1024 * 1024


def new_scratch():
    """A scratch folder, its path resolved (macOS's temporary folder is a link)."""
    return os.path.realpath(tempfile.mkdtemp(prefix="exam-"))


def _open_folders(top):
    """Every folder made ours to empty: a model's code can close one. A link is passed over, since chmod would open what it leads to,
    which may be any file of this account; so is a file, which goes with its folder's leave and may have another name elsewhere."""
    waiting = [top]
    while waiting:
        folder = waiting.pop()
        # What cannot be opened is left to rmtree, which says so if it matters.
        with contextlib.suppress(OSError):
            os.chmod(folder, stat.S_IMODE(os.lstat(folder).st_mode) | stat.S_IRWXU)
            with os.scandir(folder) as found:
                waiting += [entry.path for entry in found if entry.is_dir(follow_symlinks=False)]


def remove(path):
    """A file or a link, or a folder with all that is in it, though folders in it, or it, be closed. Nothing outside it is touched."""
    if os.path.isdir(path) and not os.path.islink(path):
        _open_folders(path)
        shutil.rmtree(path)
    else:
        os.remove(path)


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
