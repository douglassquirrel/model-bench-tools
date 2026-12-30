"""The scratch folder a model's code runs in: made, filled, run in and removed. The one home for these: whatever runs or marks a model's
code uses them (PLAN.md, "Request 147")."""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import tempfile


def new_scratch():
    """A scratch folder, its path resolved (macOS's temporary folder is a link)."""
    return os.path.realpath(tempfile.mkdtemp(prefix="exam-"))


def remove(scratch):
    def writable_then_retry(function, path, _error):
        os.chmod(os.path.dirname(path), 0o755)
        os.chmod(path, 0o755)
        function(path)

    shutil.rmtree(scratch, onerror=writable_then_retry)


def copy_folder(source, target):
    """Contents only, never modes: received folders are read-only, the copy must not be."""
    for top, folders, names in os.walk(source):
        here = os.path.join(target, os.path.relpath(top, source))
        os.makedirs(here, exist_ok=True)
        for name in names:
            shutil.copyfile(os.path.join(top, name), os.path.join(here, name))


def sandboxed(command, cwd, environment, scratch, sandbox, time_limit, stdout_path,
              stderr_path=None, deny_exec=(), read_only=()):
    """Runs command inside the sandbox, writing allowed only under scratch. Its output goes to new
    files (stderr with stdout unless stderr_path is given). Returns the exit code, or None when it
    was killed, with its whole process group, at the time limit. deny_exec: programs the sandbox
    refuses to start. read_only: files outside scratch the command must be able to read. Every
    path is given to the sandbox as an argument of its own (sandboxes.py)."""
    full = sandbox.line(command, cwd, scratch, deny_exec=deny_exec, read_only=read_only)
    with contextlib.ExitStack() as files:
        out = files.enter_context(open(stdout_path, "x", encoding="utf-8"))
        err = (files.enter_context(open(stderr_path, "x", encoding="utf-8")) if stderr_path
               else subprocess.STDOUT)
        process = subprocess.Popen(full, cwd=cwd, env=environment, stdout=out, stderr=err,
                                   start_new_session=True)
        try:
            return process.wait(timeout=time_limit)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            return None
