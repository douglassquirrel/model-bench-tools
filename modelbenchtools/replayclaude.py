"""One question to one headless Claude, held to one folder (PLAN.md, "replay", step 2; CLAUDE.md, rule L1): what it is sent, and what
its own record says of how it went."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

from modelbenchtools.headless import listen, plugin_names

# In the order --tools is given them.
TOOLS = ("Read", "Edit", "Write", "Glob", "Grep")


def question(replay, past, faults=""):
    """All a Claude is sent on standard input, the same for every Claude; for a mend, faults comes last."""
    parts = [replay.texts["wrapper.md"].strip(), past.text.strip(),
             "\n".join(["The files you may change:", *(f"- {name}" for name in past.task.may_change)])]
    if past.shown:
        parts.append("\n".join(["Other files that belong to the task:", *(f"- {name}" for name in past.shown)]))
    return "\n\n".join([*parts, *filter(None, [faults.strip()])]) + "\n"


def own_claude_md(past):
    """The words of the tree's own CLAUDE.md, which a Claude held to its folder does not read by itself; empty if there is none."""
    path = os.path.join(past.task.tree, "CLAUDE.md")
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8", errors="replace", newline="") as handle:
        return handle.read()


@dataclass
class Ended:
    """How a call went. problem: why it gave no answer, if so. at_cap: because its cap was reached. other_tools: why it was stopped
    for having more than the five tools."""

    problem: str = ""
    at_cap: bool = False
    other_tools: str = ""
    start: dict = field(default_factory=dict)
    result: dict = field(default_factory=dict)
    seconds: float = 0

    @property
    def usd(self):
        """What it says it cost, or None."""
        found = self.result.get("total_cost_usd")
        return found if isinstance(found, (int, float)) and not isinstance(found, bool) and found >= 0 else None


def _judge(ended, code, errors, cap):
    """Why the call gave no answer, put in ended; nothing if it gave one."""
    kind = ended.result.get("subtype")
    if not ended.result:
        last = errors.strip().splitlines()[-1:]
        ended.problem = f"Claude Code ended with exit {code} and no result" + (f" ({last[0][:300]})" if last else "")
    elif kind == "error_max_budget_usd":
        ended.at_cap, ended.problem = True, f"it reached its call's cap of USD {cap}"
    elif kind != "success" or ended.result.get("is_error"):
        ended.problem = f"Claude Code's result is an error: {kind}"


def ask(line, copy, kept, words, cap, limit):
    """Asks once, in copy. kept: the path, less its ending, at which the question, the record and any complaint are kept."""
    with open(kept + ".question.md", "x", encoding="utf-8", newline="") as handle:
        handle.write(words)
    began = time.monotonic()
    with open(kept + ".question.md", "rb") as sent, open(kept + ".jsonl", "xb") as record, open(kept + ".errors.txt", "xb") as said:
        heard = listen(line, copy, sent, said, limit, TOOLS, record.write)
    ended = Ended(other_tools=heard.not_held, start=heard.start, result=heard.result, seconds=round(time.monotonic() - began, 3))
    with open(kept + ".errors.txt", encoding="utf-8", errors="replace") as handle:
        errors = handle.read()
    if not errors:
        os.remove(kept + ".errors.txt")
    if heard.late and not ended.result:
        ended.problem = f"it gave no result in {limit:g} seconds, and was stopped"
    elif not ended.other_tools:
        _judge(ended, heard.code, errors, cap)
    return ended


def of_the_record(ended):
    """What the Claude's own record says of its settings and its work, for the step's line."""
    usage = ended.result.get("usage") or {}
    return {"model": ended.start.get("model"), "tools": ended.start.get("tools"), "plugins": plugin_names(ended.start),
            "claude_code": ended.start.get("claude_code_version"), "usd": ended.usd, "turns": ended.result.get("num_turns"),
            "refused_calls": len(ended.result.get("permission_denials") or []),
            "tokens": {"input": usage.get("input_tokens"), "cache_written": usage.get("cache_creation_input_tokens"),
                       "cache_read": usage.get("cache_read_input_tokens"), "output": usage.get("output_tokens")}}
