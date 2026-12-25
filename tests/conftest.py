"""Shared fixtures: an invented test folder and invented attempts. Nothing here comes from
model-bench's test bank (CLAUDE.md, rule L1)."""

import contextlib
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

import pytest

SETTINGS = """\
# An invented test: a program that greets someone
PROGRAM=greet
PROGRAM_VARIABLE=GREET
KEPT_BACK_TESTS=test_greet
STAND_INS_FOLDER=stand-ins
STAND_INS=mailer
ATTEMPT_EXECUTABLES=
REFUSED_PROGRAMS=
ALLOWED_TOOLS=
PYTHON={python}
TOOLS_FOLDER=/nowhere/bin
TIME_LIMIT={time_limit}
GIVEN_SUITE=
EMPTY_MAY_PASS=
"""

FIXED_TIME = datetime(2026, 12, 6, 17, 30, 5, tzinfo=timezone.utc)


def fixed_now():
    return FIXED_TIME


# What a headless Claude is given of the account's variables, and some that could send its words elsewhere, or charge a key.
HANDED_ON = {"PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE"}
NOT_HANDED_ON = {"ANTHROPIC_BASE_URL": "http://127.0.0.1:9", "ANTHROPIC_API_KEY": "invented", "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
                 "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9", "JAM_UNKNOWN": "1"}


def set_the_accounts_variables(monkeypatch):
    for name, value in {**dict.fromkeys(HANDED_ON - {"PATH", "HOME", "TMPDIR"}, "C"), **NOT_HANDED_ON}.items():
        monkeypatch.setenv(name, value)


def handed_on(names):
    """The variables a stand-in says it had, less those a shell or macOS adds by itself, and the stand-in's own."""
    return set(names.split()) - {"PWD", "OLDPWD", "SHLVL", "_", "__CF_USER_TEXT_ENCODING", "CLAUDE_STUB"}


# The plugins a real Claude Code 2.1.332 names though it is held: its own (seen by hand, 25 December 2026).
OWN_PLUGINS = [{"name": f"cc-plugin-{name}", "path": "builtin", "source": f"cc-plugin-{name}@builtin"} for name in ("agents-md", "telemetry")]


def claude_stream(result, tools=(), servers=(), plugins=OWN_PLUGINS, start=True, **ending):
    """What a headless Claude prints with --output-format stream-json: its start, which names all it has, a message, its result."""
    lines = [{"type": "system", "subtype": "init", "model": "claude-opus-5-5", "tools": list(tools), "mcp_servers": list(servers),
              "plugins": plugins}] if start else []
    lines += [{"type": "assistant", "message": {"content": [{"type": "text", "text": result}]}},
              {"type": "result", "subtype": "success", "is_error": False, "result": result, **ending}]
    return "".join(json.dumps(line) + "\n" for line in lines)


# What a Claude that may have no tool is stopped for, and how that is said.
NOT_HELD = [({"tools": ["mcp__mail__send"]}, "it has the tool mcp__mail__send"),
            ({"servers": [{"name": "documents", "status": "connected"}]}, "it has the MCP server documents"),
            ({"tools": ["Read"]}, "it has the tool Read"),
            pytest.param({"plugins": [*OWN_PLUGINS, {"name": "helper", "path": "/Users/x/helper", "source": "helper@a-market"}]}, "it has the plugin helper", marks=pytest.mark.xfail(strict=True, reason="waiting for the code")),
            pytest.param({"plugins": [{"name": "helper", "path": "/Users/x/helper", "source": "helper@builtin"}]}, "it has the plugin helper", marks=pytest.mark.xfail(strict=True, reason="waiting for the code")),
            pytest.param({"plugins": ["helper"]}, "it has the plugin helper", marks=pytest.mark.xfail(strict=True, reason="waiting for the code")),
            pytest.param({"plugins": None}, "its record does not say what plugins it has", marks=pytest.mark.xfail(strict=True, reason="waiting for the code")),
            ({"start": False}, "its record does not begin by saying what tools it has")]
NO_TOOLS = ["--restricted", "--strict-mcp-config", "--disable-slash-commands", "--no-chrome", "--permission-prompts", "none", "--tools", ""]


def say_where_the_claude_stand_in_keeps(stub, monkeypatch):
    """tests/stubs/claude finds the test's folder by a variable, which a real Claude would not be given."""
    from modelbenchtools import headless

    monkeypatch.setenv("CLAUDE_STUB", str(stub))
    monkeypatch.setattr(headless, "PASSED_ON", (*getattr(headless, "PASSED_ON", ()), "CLAUDE_STUB"), raising=False)


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


@pytest.fixture(autouse=True)
def a_hang_up_nobody_heeds_fails_the_test():
    """Left alone, SIGHUP would end pytest; or, where pytest was started with it ignored, do nothing."""
    def heard(_number, _frame):
        raise AssertionError("SIGHUP, and nobody heeded it")

    earlier = signal.signal(signal.SIGHUP, heard)
    yield
    signal.signal(signal.SIGHUP, earlier)


@pytest.fixture
def test_folder(tmp_path):
    folder = tmp_path / "bench" / "greet-test"
    folder.mkdir(parents=True)
    (folder / "exam.conf").write_text(
        SETTINGS.format(python=sys.executable, time_limit=20), encoding="utf-8"
    )
    return folder


def make_arrival(root, files):
    """Write files ({"A/greet": "text"}) under root, and a sums list beside them."""
    root.mkdir(parents=True, exist_ok=True)
    lines = []
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.chmod(path, 0o755)
        lines.append(f"{sha256(path)}  {name}")
    sums = root.parent / (root.name + "-sums.txt")
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sums


STUBS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stubs")

# The invented program, as sh: it starts in a fraction of the time Python takes, and the tests start
# it hundreds of times (open question 14). exam measure's tests use the Python one, GREET_PY, since
# they measure a Python program.
GREET = """\
#!/bin/sh
printf 'hello, %s\\n' "${1:-world}"
"""

GREET_PY = """\
#!/usr/bin/env python3
import sys
print("hello, " + (sys.argv[1] if len(sys.argv) > 1 else "world"))
"""

# A line that makes the sh program hang, in the first of each pair of runs only (the sandbox
# stand-in numbers its runs in EXAM_STUB_RUN). It says that it does: see hangs_at_once.
HANG_ONCE = '[ $((EXAM_STUB_RUN % 2)) -eq 1 ] && { : > "$EXAM_STUB_HANGS"; exec /bin/sleep 30; }\n'

KEPT_BACK = """\
import os
import subprocess
import unittest

PROGRAM = os.environ["GREET"]


class Greet(unittest.TestCase):
    def test_greets_by_name(self):
        done = subprocess.run([PROGRAM, "Ada"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "hello, Ada\\n")

    def test_greets_the_world_by_default(self):
        done = subprocess.run([PROGRAM], capture_output=True, text=True)
        self.assertEqual(done.stdout, "hello, world\\n")
"""

MAILER = "#!/bin/sh\necho sent\n"

OWN_TESTS = """\
import os
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Own(unittest.TestCase):
    def test_says_hello(self):
        done = subprocess.run([os.path.join(HERE, "greet"), "Bo"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "hello, Bo\\n")

    def test_the_mailer_stand_in_is_on_path(self):
        done = subprocess.run(["mailer"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "sent\\n")

    def test_runs_with_a_clean_environment_and_one_folder_on_path(self):
        self.assertEqual(os.environ["PYTHONDONTWRITEBYTECODE"], "1")
        self.assertEqual(len(os.environ["PATH"].split(":")), 1)

    def test_cannot_reach_a_real_program_left_off_path(self):
        subprocess.run(["curl", "--version"], capture_output=True)
"""


@pytest.fixture
def set_test(test_folder):
    """The invented test's parts: kept-back tests, a stand-in, the throwaway program."""
    (test_folder / "kept-back").mkdir()
    (test_folder / "kept-back" / "test_greet.py").write_text(KEPT_BACK)
    (test_folder / "stand-ins").mkdir()
    (test_folder / "stand-ins" / "mailer").write_text(MAILER)
    (test_folder / "throwaway").mkdir()
    (test_folder / "throwaway" / "greet").write_text(GREET)
    return test_folder


def say_where_compiled_files_are(folder):
    """For the stand-in sandbox linked in folder: see tests/stubs/sandbox-exec."""
    if sys.pycache_prefix:
        (folder / "pycache-prefix").write_text(sys.pycache_prefix + "\n", encoding="utf-8")


@pytest.fixture
def sandbox(tmp_path):
    """A link, named sandbox-exec, to the stand-in; its log lands beside the link."""
    folder = tmp_path / "stub-bin"
    folder.mkdir()
    link = folder / "sandbox-exec"
    os.symlink(os.path.join(STUBS, "sandbox-exec"), link)
    say_where_compiled_files_are(folder)
    return link


@pytest.fixture
def hangs_at_once(sandbox, monkeypatch):
    """A run whose program says that it hangs, by making the file EXAM_STUB_HANGS, is over its time limit then and there. Any other has all of
    its time, however busy the machine is. test_run.py and test_where.py each have a run that hangs through the whole of a real limit."""
    said, wait = sandbox.parent / "hangs", subprocess.Popen.wait

    def hurried(process, timeout=None):
        ends = None if timeout is None else time.monotonic() + timeout
        while ends is not None and time.monotonic() < ends:
            if said.exists():
                said.unlink()
                break
            with contextlib.suppress(subprocess.TimeoutExpired):
                return wait(process, 0.02)
        if ends is None:
            return wait(process)
        raise subprocess.TimeoutExpired(process.args, timeout)

    monkeypatch.setattr(subprocess.Popen, "wait", hurried)


def sandbox_calls(link):
    log = link.parent / "sandbox-exec.log"
    text = log.read_text() if log.exists() else ""
    return [call.split("\n") for call in text.split("--end of call--\n") if call]


def receive_attempt(main, test_folder, tmp_path, letter, files):
    arrival = tmp_path / ("arrived-" + letter)
    sums = make_arrival(arrival, {letter + "/" + name: text for name, text in files.items()})
    code = main(["receive", str(test_folder), letter, "--from", str(arrival), "--sums", str(sums)],
                now=fixed_now)
    assert code == 0


def set_setting(test_folder, key, value):
    path = test_folder / "exam.conf"
    lines = [f"{key}={value}" if line.startswith(key + "=") else line
             for line in path.read_text(encoding="utf-8").splitlines()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture
def bwrap(tmp_path):
    """A link, named bwrap, to exam's stand-in for bubblewrap; its log lands beside the link."""
    folder = tmp_path / "bwrap-bin"
    folder.mkdir()
    link = folder / "bwrap"
    os.symlink(os.path.join(STUBS, "bwrap-exam"), link)
    say_where_compiled_files_are(link.parent)
    return link


def bwrap_calls(link):
    log = link.parent / "bwrap.log"
    text = log.read_text() if log.exists() else ""
    return [call.split("\n")[:-1] for call in text.split("--end of call--\n") if call]


@pytest.fixture
def linux_test(set_test):
    """The invented test as a Linux machine would have it: PYTHON under /usr."""
    set_setting(set_test, "PYTHON", "/usr/bin/python3")
    return set_test
