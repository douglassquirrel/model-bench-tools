"""exam's pytest recorder, a plugin. exam copies this file into each run's scratch folder and adds it to a task's
test command (-p exam_recorder), so it runs under the test's Python, inside the sandbox. It writes one JSON object a line to
the file EXAM_OUTCOMES names: what it runs under, each file that could not be collected, each phase of each test, and
last the exit code of a pytest that came to its end.

It must keep running under Python 3.9 and any pytest from 7 on. Nothing here may import modelbenchtools."""

import json
import os
import sys

import pytest

# Read once, before any test can change the environment.
_OUT = os.path.abspath(os.environ["EXAM_OUTCOMES"])


def _write(**record):
    with open(_OUT, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def _why(report):
    """The failure in a line or a few: where, and the message pytest shows; never the whole traceback."""
    crash = getattr(report.longrepr, "reprcrash", None)
    if crash is not None:
        return f"{crash.path}:{crash.lineno}: {crash.message}"
    lines = [line.removeprefix("E   ") for line in str(report.longrepr or "").splitlines()]
    errors = [line for line in lines if "Error" in line]
    return (errors or lines or [""])[-1].strip()


def pytest_configure(config):
    _write(python=".".join(str(part) for part in sys.version_info[:3]), pytest=pytest.__version__)


def pytest_collectreport(report):
    if report.failed:
        _write(not_collected=report.nodeid, why=_why(report))


def pytest_runtest_logreport(report):
    record = {"test": report.nodeid, "when": report.when, "outcome": report.outcome}
    if report.failed:
        record["why"] = _why(report)
    _write(**record)


def pytest_sessionfinish(session, exitstatus):
    _write(end=int(exitstatus))
