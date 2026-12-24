"""The sandbox a model's code runs in, chosen by the system: macOS's sandbox-exec, or bubblewrap
on Linux (PLAN.md, "exam on Linux in bubblewrap, and marked on a server"). This module only says
which program and which command line; suites.py starts it."""

from __future__ import annotations

import os
from dataclasses import dataclass

from modelbenchtools.errors import ExamError

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
BWRAP = "/usr/bin/bwrap"

# All network denied; writing allowed only in the scratch folder (given as a parameter, never
# pasted into this text) and to the terminal devices. The last matching rule wins.
PROFILE = """\
(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write*
    (subpath (param "SCRATCH"))
    (literal "/dev/null")
    (literal "/dev/tty")
    (literal "/dev/dtracehelper"))
"""

# What bubblewrap shows a program besides the scratch folder: /usr only, read-only (Python, the
# checkers, the system's programs), with the links a merged /usr needs. No network, no other
# process, an unprivileged user. As attempt's sandbox, but with no /tmp of its own to write in:
# after the binds the top of the sandbox is made read-only (--remount-ro /), so that, as on
# macOS, nothing outside the scratch folder can be written (the devices in /dev apart).
LINUX_SHOWN = ("/usr",)
_BWRAP_FIXED = (
    "--unshare-all", "--die-with-parent", "--new-session", "--uid", "65534", "--gid", "65534",
    "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
    "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/sbin", "/sbin",
    "--ro-bind", "/etc/alternatives", "/etc/alternatives", "--ro-bind", "/etc/passwd", "/etc/passwd",
    "--proc", "/proc", "--dev", "/dev")


def shown_on_linux(path):
    """Whether a program inside the Linux sandbox can see path: only where it really lies counts."""
    real = os.path.realpath(path)
    return any(real.startswith(root + "/") for root in LINUX_SHOWN)


def _real_files(paths):
    """Each file once, by where it really is: hiding that hides every name that leads to it."""
    found = []
    for path in paths:
        real = os.path.realpath(path)
        if real not in found:
            found.append(real)
    return found


@dataclass(frozen=True)
class Sandbox:
    """kind: sandbox-exec or bwrap. program: where it is."""

    kind: str
    program: str

    def line(self, command, cwd, scratch, deny_exec=(), read_only=()):
        """The whole command line that runs command inside the sandbox, in cwd, able to write
        only under scratch. deny_exec: programs that must not start. read_only: files outside
        the scratch folder the command is given to read (macOS allows every read already).
        Every path is an argument of its own, never pasted into another."""
        if self.kind == "bwrap":
            return [self.program, *_BWRAP_FIXED, "--bind", scratch, scratch,
                    *[word for path in read_only for word in ("--ro-bind", path, path)],
                    *[word for real in _real_files(deny_exec)
                      for word in ("--ro-bind", "/dev/null", real)],
                    "--remount-ro", "/", "--chdir", cwd, *command]
        profile = PROFILE + "".join(f'(deny process-exec (literal (param "REAL_{n}")))\n'
                                    for n in range(1, len(deny_exec) + 1))
        parameters = [part for n, path in enumerate(deny_exec, start=1)
                      for part in ("-D", f"REAL_{n}={path}")]
        return [self.program, "-p", profile, "-D", "SCRATCH=" + scratch, *parameters, *command]


def choose(platform, sandbox_exec=None, bwrap=None):
    """The sandbox for this system (sys.platform's word for it). A caller that names a sandbox
    program gets that one, whatever the system: the tests name their stand-ins so."""
    if sandbox_exec:
        return Sandbox("sandbox-exec", sandbox_exec)
    if bwrap:
        return Sandbox("bwrap", bwrap)
    if platform == "darwin":
        return Sandbox("sandbox-exec", SANDBOX_EXEC)
    if platform.startswith("linux"):
        return Sandbox("bwrap", BWRAP)
    raise ExamError("exam runs a model's code only inside a sandbox: sandbox-exec on macOS, "
                    f"bubblewrap on Linux. This system ({platform}) has neither, so prove, run, "
                    "faults and measure do not run here.", 5)
