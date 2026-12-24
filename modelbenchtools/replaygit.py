"""What replay task asks of git: a repository's files as they were at a commit. The repository is only read, and nothing is fetched
(PLAN.md, "replay task")."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass

from modelbenchtools.errors import ExamError

GIT = "git"
_COMMIT = re.compile(r"[0-9a-f]{7,64}")
LINK, SUBMODULE = "120000", "160000"


@dataclass
class Entry:
    """A file as git has it. name: its contents' own name in git."""

    mode: str
    name: str

    @property
    def is_link(self):
        return self.mode == LINK

    @property
    def is_submodule(self):
        return self.mode == SUBMODULE

    @property
    def is_plain(self):
        return not self.is_link and not self.is_submodule

    @property
    def runs(self):
        return self.is_plain and bool(int(self.mode, 8) & 0o100)


def _environment():
    """No settings of this machine's, no lock, no commit in another's place, and nothing fetched that a partial clone lacks."""
    kept = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return {**kept, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_OPTIONAL_LOCKS": "0",
            "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""}


class Repository:
    def __init__(self, path):
        self.path = path

    def _git(self, *words, given=b""):
        """(git's exit, what it printed)."""
        try:
            done = subprocess.run([GIT, "-C", self.path, *words], input=given, capture_output=True, env=_environment(), check=False)
        except OSError:
            raise ExamError("git could not be started: install it, or put it on PATH.", 2) from None
        if done.returncode not in (0, 1):
            said = done.stderr.decode("utf-8", "replace").strip().split("\n")[-1]
            if not os.path.isdir(self.path) or "not a git repository" in said:
                raise ExamError(f"no git repository at {self.path} (REPOSITORY).", 2)
            raise ExamError(f"git could not read {self.path} (REPOSITORY): {said or f'it ended with exit {done.returncode}'}", 2)
        return done.returncode, done.stdout

    def commit(self, key, name):
        """The whole name of the commit that the setting key names."""
        if not _COMMIT.fullmatch(name):
            raise ExamError(f"{key} must be a commit's name, 7 or more of 0 to 9 and a to f, not {name or 'empty'}: a branch may say another "
                            "commit tomorrow.", 2)
        code, said = self._git("rev-parse", "--verify", "--quiet", "--end-of-options", name + "^{commit}")
        found = said.decode("ascii", "replace").strip()
        # A branch can be named as a commit is.
        if code or not found.startswith(name):
            raise ExamError(f"{key}: no commit {name} in {self.path}.", 2)
        return found

    def is_before(self, earlier, later):
        return self._git("merge-base", "--is-ancestor", earlier, later)[0] == 0

    def files(self, commit):
        """{path: Entry}, for every file tracked at the commit."""
        found = {}
        for line in self._git("ls-tree", "-r", "-z", "--full-tree", commit)[1].split(b"\0")[:-1]:
            about, path = line.split(b"\t", 1)
            mode, _kind, name = about.decode("ascii").split(" ")
            found[os.fsdecode(path)] = Entry(mode, name)
        return found

    def contents(self, entries):
        """{path: the file's bytes, as git keeps them}, for the files entries ({path: Entry}); a link's are where it leads."""
        names = sorted({entry.name for entry in entries.values()})
        said = self._git("cat-file", "--batch", given="".join(name + "\n" for name in names).encode())[1]
        held, at = {}, 0
        for name in names:
            end = said.find(b"\n", at)
            words = said[at:end].split(b" ")
            if end < 0 or words[0] != name.encode() or len(words) != 3:
                raise ExamError(f"{self.path} has not got the contents of every file at that commit: is it a partial clone?", 2)
            held[name] = said[end + 1:end + 1 + int(words[2])]
            at = end + 2 + int(words[2])
        return {path: held[entry.name] for path, entry in entries.items()}
