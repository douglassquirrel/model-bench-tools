"""One question to one headless Claude, held to one folder (PLAN.md, "replay", step 2; CLAUDE.md, rule L1): what it is sent, and what
its own record says of how it went."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass, field

from modelbenchtools.stopping import end

TOOLS = ("Edit", "Glob", "Grep", "Read", "Write")
NO_START = "its record does not begin by saying what tools it has"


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


def _environment():
    """This session's own, less what would tell a Claude of the session that started it, or give it a key."""
    return {key: value for key, value in os.environ.items() if not key.startswith(("CLAUDE", "ANTHROPIC"))}


def _event(line):
    """The JSON object the line holds, or None: Claude Code may say a notice in plain words."""
    with contextlib.suppress(ValueError):
        found = json.loads(line)
        if isinstance(found, dict):
            return found
    return None


def _is_start(event):
    return (event.get("type"), event.get("subtype")) == ("system", "init")


def _other_tools(start):
    """What is wrong with a line that says what a Claude has, or nothing: it must say the five tools, or fewer, and no MCP server."""
    if not isinstance(start.get("tools"), list):
        return NO_START
    others = [str(name) for name in start["tools"] if name not in TOOLS]
    servers = [str(each.get("name") if isinstance(each, dict) else each) for each in start.get("mcp_servers") or []]
    if others:
        return f"it has the tool {', '.join(others)}"
    return f"it has the MCP server {', '.join(servers)}" if servers else ""


def _not_held(ended, event):
    """Why this Claude must be stopped at this object of its record, or nothing. The first must be its start, and every start must say no more than
    it may have. A Claude that could not begin says so in a result alone: that is a call that ended badly, and there is no answer in it."""
    if _is_start(event):
        return NO_START if ended.result and not ended.start else _other_tools(event)
    if ended.start:
        return ""
    failed = event.get("type") == "result" and (event.get("subtype") != "success" or event.get("is_error"))
    return "" if failed and not ended.result else NO_START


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
    ended, late = Ended(), threading.Event()
    began = time.monotonic()
    with open(kept + ".question.md", "rb") as sent, open(kept + ".jsonl", "xb") as record, open(kept + ".errors.txt", "xb") as said:
        process = subprocess.Popen(line, cwd=copy, stdin=sent, stdout=subprocess.PIPE, stderr=said, env=_environment(),
                                   start_new_session=True)

        def too_late():
            late.set()
            end(process)

        timer = threading.Timer(limit, too_late)
        timer.start()
        try:
            for text in process.stdout:
                record.write(text)
                event = _event(text)
                if event is None:
                    continue
                ended.other_tools = _not_held(ended, event)
                if ended.other_tools:
                    break
                if _is_start(event):
                    ended.start = ended.start or event
                elif event.get("type") == "result":
                    ended.result = event
            else:
                process.wait()
        finally:
            timer.cancel()
            end(process)
            process.stdout.close()
    ended.seconds = round(time.monotonic() - began, 3)
    with open(kept + ".errors.txt", encoding="utf-8", errors="replace") as handle:
        errors = handle.read()
    if not errors:
        os.remove(kept + ".errors.txt")
    if late.is_set() and not ended.result:
        ended.problem = f"it gave no result in {limit:g} seconds, and was stopped"
    elif not ended.other_tools:
        _judge(ended, process.returncode, errors, cap)
    return ended


def of_the_record(ended):
    """What the Claude's own record says of its settings and its work, for the step's line."""
    usage = ended.result.get("usage") or {}
    return {"model": ended.start.get("model"), "tools": ended.start.get("tools"),
            "claude_code": ended.start.get("claude_code_version"), "usd": ended.usd, "turns": ended.result.get("num_turns"),
            "refused_calls": len(ended.result.get("permission_denials") or []),
            "tokens": {"input": usage.get("input_tokens"), "cache_written": usage.get("cache_creation_input_tokens"),
                       "cache_read": usage.get("cache_read_input_tokens"), "output": usage.get("output_tokens")}}
