"""exam measure: plain measures, linters, coverage of the kept-back tests and --help, for each
received attempt (PLAN.md, "exam measure")."""

import json
import os
import re
import shutil
import sys

from modelbenchtools.astmeasures import measure_source
from modelbenchtools.receive import Refused
from modelbenchtools.run import new_results_folder, verify_received
from modelbenchtools.scratch import new_scratch, remove, sandboxed, was_cut
from modelbenchtools.suites import (
    Suite,
    check_can_run,
    environment_in,
    real_programs,
    run_once,
    warn_launcher,
)
from modelbenchtools.toolreports import (
    VULTURE_ENDS,
    Unreadable,
    coverage_totals,
    help_summary,
    pylint_report,
    radon_cc,
    radon_raw,
    ruff_counts,
    vulture_findings,
)
from modelbenchtools.where import where

DEFAULT_RUFF_RULES = "F,E,W,B,S,BLE,C90,PLR,PLW,SIM,RET,ARG,TRY"


class Measuring:
    """What one letter's measuring needs: where things are, and how to run a tool."""

    def __init__(self, test_folder, settings, sandbox, results, scratch):
        self.test_folder, self.settings, self.sandbox = test_folder, settings, sandbox
        self.results, self.scratch = results, scratch
        self.lint = os.path.join(scratch, "lint")
        os.mkdir(self.lint)
        for name in ("home", "tmp"):
            os.mkdir(os.path.join(scratch, name))
        self.environment = {
            "PATH": settings.tools_folder + ":/usr/bin:/bin",
            "HOME": os.path.join(scratch, "home"),
            "TMPDIR": os.path.join(scratch, "tmp"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
        }

    def tool(self, name):
        path = os.path.join(self.settings.tools_folder, name)
        return path if os.access(path, os.X_OK) and not os.path.isdir(path) else None

    def run(self, command, raw_name, cwd=None, scratch=None, read_only=()):
        """(exit code or None if hung, stdout text). read_only: files outside the scratch folder
        the command is given to read."""
        raw = os.path.join(self.results, raw_name)
        code = sandboxed(command, cwd or self.lint, self.environment, scratch or self.scratch,
                         self.sandbox, self.settings.time_limit, raw,
                         raw.replace(".txt", ".stderr.txt"), read_only=read_only)
        with open(raw, encoding="utf-8", errors="replace") as handle:
            return code, handle.read()

    def report(self, command, raw_name, reader, ends=None, **where):
        """What reader makes of the command's output. ends: the exits after which that output is a result; None: reader can tell by itself."""
        code, text = self.run(command, raw_name, **where)
        if code is None:
            return {"hung": f"over {self.settings.time_limit} seconds"}
        try:
            if ends and code not in ends:
                raise Unreadable(f"it ended with exit {code}")
            if was_cut(os.path.join(self.results, raw_name)):
                raise Unreadable(_TOO_LONG)
            return reader(text)
        except Unreadable as reason:
            return {"unreadable": str(reason), "exit": code, "raw": raw_name}


_TOO_LONG = "it printed more than exam keeps"
CHECKERS = ("ruff", "pylint", "vulture", "radon", "coverage")


def version(measuring, program, raw_name):
    """The first version number the program names when asked, or None."""
    code, text = measuring.run([program, "--version"], raw_name)
    found = re.search(r"\d+(\.\d+)+", text)
    return found.group() if code == 0 and found else None


def checkers(measuring):
    """Each checker there, with its version; what each said is kept."""
    return {name: version(measuring, measuring.tool(name), f"{name}-version.txt")
            for name in CHECKERS if measuring.tool(name)}


def _linters(measuring, name, python):
    summary = {}
    ruff = measuring.tool("ruff")
    if ruff:
        own = [os.path.join(measuring.test_folder, n) for n in ("ruff.toml", ".ruff.toml")]
        own = [path for path in own if os.path.isfile(path)]
        rules = ["--config", own[0]] if own else ["--isolated", "--select", DEFAULT_RUFF_RULES]
        summary["ruff"] = measuring.report(
            [ruff, "check", "--no-cache", "--output-format", "json", *rules, name], "ruff.txt",
            ruff_counts, read_only=own[:1])
    pylint = measuring.tool("pylint")
    if pylint:
        flags = [f"--py-version={'.'.join(python.split('.')[:2])}"] if python else []
        summary["pylint"] = measuring.report(
            [pylint, "--output-format=json2", *flags, "--disable=duplicate-code",
             "--persistent=n", name], "pylint.txt", pylint_report)
    vulture = measuring.tool("vulture")
    if vulture:
        summary["vulture"] = measuring.report([vulture, "--min-confidence", "60", name],
                                              "vulture.txt", vulture_findings, VULTURE_ENDS)
    radon = measuring.tool("radon")
    if radon:
        summary["radon"] = {
            "cc": measuring.report([radon, "cc", "-j", name], "radon-cc.txt", radon_cc),
            "raw": measuring.report([radon, "raw", "-j", name], "radon-raw.txt", radon_raw)}
    for tool in ("ruff", "pylint", "vulture", "radon"):
        if tool not in summary:
            summary[tool] = {"missing": os.path.join(measuring.settings.tools_folder, tool)}
    return summary


def _coverage(measuring, program):
    coverage = measuring.tool("coverage")
    if not coverage:
        return {"missing": os.path.join(measuring.settings.tools_folder, "coverage")}
    found = {}

    def report(scratch):
        data = "--data-file=" + os.path.join(scratch, "coverage", "data")
        out = os.path.join(scratch, "coverage", "report.json")
        work = os.path.join(scratch, "work")
        measuring.run([coverage, "combine", data], "coverage-combine.txt", cwd=work,
                      scratch=scratch)
        only = "--include=" + os.path.join(scratch, "real", measuring.settings.program)
        code, _text = measuring.run([coverage, "json", data, only, "--ignore-errors", "-o", out],
                                    "coverage-json.txt",
                                    cwd=work, scratch=scratch)
        try:
            with open(out, encoding="utf-8") as handle:
                found.update(coverage_totals(handle.read()))
        except (OSError, Unreadable) as reason:
            found.update({"unreadable": str(reason), "exit": code, "raw": "coverage-json.txt"})

    settings = measuring.settings
    suite = Suite("coverage-tests", os.path.join(measuring.test_folder, "kept-back"), program,
                  modules=settings.kept_back_tests, coverage=coverage)
    status, _outcomes, _python = run_once(suite, settings, measuring.test_folder, measuring.sandbox,
                                 os.path.join(measuring.results, "coverage-tests.txt"),
                                 after=report)
    return found if status == "finished" else {status: "the kept-back tests under coverage"}


def _help(measuring, program):
    settings = measuring.settings
    scratch = new_scratch()
    try:
        environment = environment_in(scratch, settings, measuring.test_folder)
        copy = os.path.join(scratch, settings.program)
        shutil.copyfile(program, copy)
        os.chmod(copy, 0o755)
        raw = os.path.join(measuring.results, "help.txt")
        code = sandboxed([copy, "--help"], scratch, environment, scratch, measuring.sandbox,
                         settings.time_limit, raw, raw.replace(".txt", ".stderr.txt"),
                         deny_exec=real_programs(settings))
        if code is None:
            return {"hung": f"over {settings.time_limit} seconds"}
        if was_cut(raw):
            return {"unreadable": _TOO_LONG, "exit": code, "raw": "help.txt"}
        with open(raw, encoding="utf-8", errors="replace") as handle:
            return help_summary(code, handle.read())
    finally:
        remove(scratch)


def _branches(percent):
    return "no branches" if percent is None else f"{percent}% of branches"


def _problem(found):
    """Words for a measure that did not come out, or None if it did."""
    if "missing" in found:
        return f"missing ({found['missing']})"
    if "unreadable" in found:
        return f"output unreadable ({found['unreadable']}); see {found['raw']}"
    if "hung" in found:
        return f"hung ({found['hung']})"
    return None


def _describe(letter, summary):
    lines = []

    def say(tool, words):
        problem = _problem(summary[tool])
        lines.append(f"{letter} {tool}: {problem or words()}")

    plain = summary["plain"]
    if plain["parses"]:
        lines.append(f"{letter} plain: {plain['lines']} lines, {plain['functions']} functions, "
                     f"{plain['methods']} methods, {plain['classes']} classes")
    else:
        lines.append(f"{letter} plain: does not parse ({plain['error']})")
    say("ruff", lambda: f"{summary['ruff']['total']} findings")
    say("pylint", lambda: f"{summary['pylint']['score']}/10, "
                          f"{summary['pylint']['total']} messages")
    say("vulture", lambda: f"{summary['vulture']['total']} findings")
    radon = summary["radon"]
    cc = radon.get("cc", {})
    problem = _problem(radon) or _problem(cc)
    if not problem and not cc["blocks"]:
        problem = "no function or class to grade"
    lines.append(f"{letter} radon: " + (problem or f"average complexity {cc['average']}, "
                                                   f"{len(cc['c_or_worse'])} blocks graded C or "
                                                   "worse"))
    say("coverage", lambda: f"{summary['coverage']['lines_percent']}% of lines, " + _branches(
        summary['coverage']['branches_percent']))
    say("help", lambda: f"{summary['help']['lines']} lines, exit {summary['help']['exit']}")
    return [line.replace(f"{letter} help:", f"{letter} --help:") for line in lines]


def _letter(test_folder, letter, settings, now, sandbox):
    attempt = verify_received(test_folder, letter)
    program = os.path.join(attempt, settings.program)
    if not os.path.isfile(program):
        print(f"{letter}: no {settings.program} in attempts/{letter}; nothing to measure")
        return
    results = new_results_folder(test_folder, letter, now, prefix="measure-")
    with open(program, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    summary = {"kind": "measure", "letter": letter,
               "time": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "plain": measure_source(text)}
    scratch = new_scratch()
    try:
        measuring = Measuring(test_folder, settings, sandbox, results, scratch)
        name = settings.program + ".py"
        shutil.copyfile(program, os.path.join(measuring.lint, name))
        python = version(measuring, settings.python, "python-version.txt")
        summary.update(_linters(measuring, name, python))
        summary["coverage"] = _coverage(measuring, program)
        summary["help"] = _help(measuring, program)
        summary["where"] = where(sandbox, python, checkers(measuring))
    finally:
        remove(scratch)
    with open(os.path.join(results, "summary.json"), "x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=1, sort_keys=True)
    print("\n".join(_describe(letter, summary)))
    warn_launcher(letter, results)
    print(f"{letter}: results in {results}")


def measure(test_folder, letters, settings, now, sandbox):
    check_can_run(settings, test_folder, sandbox, tools=True)
    refused = 0
    for letter in letters:
        try:
            _letter(test_folder, letter, settings, now, sandbox)
        except Refused as reason:
            refused += 1
            print(f"exam: {letter} refused: {reason}", file=sys.stderr)
        sys.stdout.flush()
    return 3 if refused else 0
