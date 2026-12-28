"""The command lines a replay runs, for one answer of one maker (PLAN.md, "replay"). Every name goes as an argument of its
own, never through a shell."""

from __future__ import annotations

import os
from dataclasses import dataclass

from modelbenchtools.about import TOP
from modelbenchtools.headless import limits
from modelbenchtools.replayclaude import TOOLS
from modelbenchtools.replayconf import Conf, Maker
from modelbenchtools.replayfolder import MARKS, PastTask
from modelbenchtools.replaysteps import letter_of
from modelbenchtools.roundconf import Machine

# Held to its own copy, with no tool that runs a command or reaches the web: checked by hand (PLAN.md, "Things to be checked").
CLAUDE_LIMITS = limits(TOOLS)
# The heading each shown file has in the coder's question; lmt-code puts its path beside it.
SHOWN = "A file of the repository"
# What stands for the words of the tree's own CLAUDE.md where a command is shown or kept.
OWN_CLAUDE_MD = "(the tree's own CLAUDE.md, in full)"


@dataclass
class Answers:
    """One maker's answers to one task: where they are kept in work, and the commands that make and mark them. number: 0 for
    the first answer, 1 and 2 for the mends."""

    conf: Conf
    machine: Machine
    work: str
    maker: Maker
    past: PastTask

    def letter(self, number):
        return letter_of(self.conf.makers.index(self.maker), number)

    @property
    def marking(self):
        return os.path.join(self.work, "marking", self.past.name)

    def faults(self, number):
        """What the maker is sent for that mend: mend.md, then the faults exam made for it."""
        return os.path.join(self.work, "faults", self.maker.name, f"{self.past.name}-{number}.md")

    @property
    def coder_out(self):
        """lmt-code's own folder for this maker and task, all its rounds."""
        return os.path.join(self.work, "answers", self.maker.name, self.past.name)

    def coder(self, number):
        """lmt-code's line, run in the copy, so that the paths the coder reads are the tree's own."""
        machine, task = self.machine, self.past.task
        line = [self.conf.lmt_code, "mend" if number else "write", "--task", os.path.join(task.folder, "task.md")]
        for name in self.past.shown:
            line += ["--file", f"{SHOWN}={name}"]
        line += ["--change", task.may_change[0], "--who", self.conf.who, "--service", self.maker.service, "--limit",
                 self.maker.limit, "--settings", machine.server_settings]
        if machine.server:
            line += ["--server", machine.server]
        line += ["--profiles", self.conf.lmt_profiles]
        for word in self.maker.sampling:
            line += ["--sampling", word]
        if self.past.coder_format != MARKS:
            line += ["--format", self.past.coder_format]
        line += ["--out", self.coder_out]
        line += ["--faults", self.faults(number)] if number else []
        if self.maker.max_tokens:
            line += ["--max-tokens", self.maker.max_tokens]
        return line + (["--think", self.maker.think] if self.maker.think else [])

    def claude(self, own_claude_md):
        """Claude Code's line, run in the copy. own_claude_md: the words of the tree's CLAUDE.md, which --restricted does not
        read; empty if it has none."""
        return [self.conf.claude, "-p", "--model", self.maker.model, "--effort", self.maker.effort, *CLAUDE_LIMITS,
                *(["--append-system-prompt", own_claude_md] if own_claude_md else []),
                "--output-format", "stream-json", "--verbose", "--no-session-persistence",
                "--max-budget-usd", self.maker.call_usd]

    def take_in(self, number):
        arrived, letter = os.path.join(self.work, "arrived", self.past.name), self.letter(number)
        return [os.path.join(TOP, "exam"), "receive", self.marking, letter, "--from", arrived, "--sums",
                os.path.join(arrived, letter + ".sums")]

    def mark(self, number):
        return [os.path.join(TOP, "exam"), "on-server", "run", self.marking, self.letter(number), "--settings",
                self.conf.settings]
