"""A headless Claude, for mark run, yardstick and replay: what it is given of the account's variables, the limits it is held to, the look at its
first line, which says what it has, and the one time limit (PLAN.md, "a time limit on each headless Claude call", and Requests 44 and 58)."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field

from modelbenchtools.stopping import end, running, stoppable

# The longest a Claude may take over one answer, in seconds: a call whose connection has died never ends by itself.
CALL_SECONDS = 1800

# All that Claude Code is given of the account's variables: those it runs by, and USER, by which it finds its login. Any other
# could take what it is asked elsewhere, or charge a key (a changed address, a proxy, telemetry), with no check of ours seeing it.
PASSED_ON = ("PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE")

NO_START = "its record does not begin by saying what tools it has"
NO_PLUGINS = "its record does not say what plugins it has"


class TookTooLong(Exception):
    """A Claude that gave no answer in its time."""

    def __init__(self, limit):
        super().__init__(f"claude gave no answer in {limit:g} seconds, and was stopped")


class NotHeld(Exception):
    """A Claude that had a tool, an MCP server or a plugin that it may not, or did not say what it had, and was stopped."""


def environment():
    return {name: os.environ[name] for name in PASSED_ON if name in os.environ}


def limits(tools=()):
    """Claude Code's flags that leave it these of its own tools and nothing of the account's: no connected tool (MCP server), no settings, no
    CLAUDE.md, nobody to ask. --tools alone takes away only its own tools. Held by hand (PLAN.md, "Things to be checked")."""
    edits = ("--permission-mode", "acceptEdits") if tools else ()
    return ("--restricted", "--strict-mcp-config", "--disable-slash-commands", "--no-chrome", "--permission-prompts", "none", *edits,
            "--tools", ",".join(tools))


@dataclass
class Heard:
    """What a Claude's record says. not_held: why it was stopped for having more than it may. late: it was stopped at the time limit."""

    start: dict = field(default_factory=dict)
    result: dict = field(default_factory=dict)
    not_held: str = ""
    late: bool = False
    code: int | None = None


def _event(line):
    """The JSON object the line holds, or None: Claude Code may say a notice in plain words."""
    with contextlib.suppress(ValueError):
        found = json.loads(line)
        if isinstance(found, dict):
            return found
    return None


def _is_start(event):
    return (event.get("type"), event.get("subtype")) == ("system", "init")


def _is_claude_codes_own(plugin):
    return isinstance(plugin, dict) and plugin.get("path") == "builtin" and str(plugin.get("source")).endswith("@builtin")


def plugin_names(start):
    """The plugins a Claude named in its first line, for the record: a later Claude Code may have others. None if it named none that can be read."""
    found = start.get("plugins")
    return [str(each.get("name") if isinstance(each, dict) else each) for each in found] if isinstance(found, list) else None


def _too_much(start, tools):
    """What is wrong with a line that says what a Claude has, or nothing: it must say these tools, or fewer, no MCP server, and no plugin but
    Claude Code's own, which --restricted leaves on: another could bring words or programs of this machine's into the answer."""
    if not isinstance(start.get("tools"), list):
        return NO_START
    others = [str(name) for name in start["tools"] if name not in tools]
    servers = [str(each.get("name") if isinstance(each, dict) else each) for each in start.get("mcp_servers") or []]
    if others:
        return f"it has the tool {', '.join(others)}"
    if servers:
        return f"it has the MCP server {', '.join(servers)}"
    if not isinstance(start.get("plugins"), list):
        return NO_PLUGINS
    plugins = plugin_names({"plugins": [each for each in start["plugins"] if not _is_claude_codes_own(each)]})
    return f"it has the plugin {', '.join(plugins)}" if plugins else ""


def _not_held(heard, event, tools):
    """Why this Claude must be stopped at this object of its record, or nothing. The first must be its start, and every start must say no more than
    it may have. A Claude that could not begin says so in a result alone: that is a call that ended badly, and there is no answer in it."""
    if _is_start(event):
        return NO_START if heard.result and not heard.start else _too_much(event, tools)
    if heard.start:
        return ""
    failed = event.get("type") == "result" and (event.get("subtype") != "success" or event.get("is_error"))
    return "" if failed and not heard.result else NO_START


def listen(line, folder, sent, said, limit, tools, keep):
    """One Claude started in folder, and listened to until it ends, has more than tools, or limit seconds are over. sent, said: the open files of its
    standard input and its complaints. keep is given each line of its record."""
    heard = Heard()
    with running(line, cwd=folder, stdin=sent, stdout=subprocess.PIPE, stderr=said, env=environment()) as process:
        def too_late():
            heard.late = True
            end(process)

        timer = threading.Timer(limit, too_late)
        timer.start()
        try:
            for text in process.stdout:
                keep(text)
                event = _event(text)
                if event is None:
                    continue
                heard.not_held = _not_held(heard, event, tools)
                if heard.not_held:
                    break
                if _is_start(event):
                    heard.start = heard.start or event
                elif event.get("type") == "result":
                    heard.result = event
            else:
                process.wait()
        finally:
            timer.cancel()
    heard.code = process.returncode
    return heard


@dataclass
class Done:
    """How a headless Claude ended, what it printed, and its first line."""

    returncode: int | None
    stdout: str
    stderr: str
    start: dict
    result: dict = field(default_factory=dict)


def run_headless(line, given, folder, limit):
    """line, a Claude that may have no tool, run once in folder with given on its standard input: how it ended, what it printed and its result. NotHeld if it has
    one, TookTooLong after limit seconds with no result."""
    printed = []
    with stoppable(), tempfile.TemporaryFile() as sent, tempfile.TemporaryFile() as said:
        sent.write(given.encode("utf-8"))
        sent.seek(0)
        heard = listen(line, folder, sent, said, limit, (), printed.append)
        said.seek(0)
        complaint = said.read().decode("utf-8", "replace")
    if heard.not_held:
        raise NotHeld(heard.not_held)
    if heard.late and not heard.result:
        raise TookTooLong(limit)
    return Done(heard.code, b"".join(printed).decode("utf-8", "replace"), complaint, heard.start, heard.result)
