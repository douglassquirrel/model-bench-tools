"""The form of an answer to a task on a tree: the project's own lint, what its automatic fixes change and leave, long lines and
long functions (PLAN.md, "exam for a task on a tree, with pytest", step 4). Recorded, the same for every maker; no part of
passing, and never told to a maker."""

from __future__ import annotations

import ast
import difflib
import os
import re

from modelbenchtools.scratch import new_scratch, remove, sandboxed, was_cut
from modelbenchtools.settings import _refuse
from modelbenchtools.treerun import places, tree_with

_FINDING = re.compile(r"[^:\s][^:]*:\d+:")


def _read(path):
    """A file's text, or None when it is not there or is not text."""
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            return handle.read()
    except (FileNotFoundError, UnicodeDecodeError):
        return None


def _is_python(name, text):
    first = text.split("\n", 1)[0]
    return name.endswith(".py") or (first.startswith("#!") and "python" in first)


def _function_lines(text):
    """Each function's length by its name, Class.method for a method; the longest where a name is there twice."""
    found = {}

    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + child.name
                found[name] = max(found.get(name, 0), child.end_lineno - child.lineno + 1)
                visit(child, name + ".")
            else:
                visit(child, f"{prefix}{child.name}." if isinstance(child, ast.ClassDef) else prefix)

    visit(ast.parse(text), "")
    return found


def _long_lines(files, limit):
    over, new = 0, []
    for name, (before, after) in files.items():
        known = set((before or "").splitlines())
        for number, line in enumerate((after or "").splitlines(), start=1):
            if len(line) > limit:
                over += 1
                if line not in known:
                    new.append(f"{name}:{number} ({len(line)})")
    return {"limit": limit, "over": over, "new": new}


def _long_functions(files, limit):
    new, grown, unreadable = [], [], []
    for name, (before, after) in files.items():
        if after is None or not _is_python(name, after):
            continue
        try:
            now = _function_lines(after)
        except (SyntaxError, ValueError):
            unreadable.append(name)
            continue
        try:
            then = _function_lines(before or "")
        except (SyntaxError, ValueError):
            then = {}
        for function, lines in now.items():
            if lines > limit and function not in then:
                new.append({"name": f"{name}: {function}", "lines": lines})
            elif lines > limit and lines > then[function]:
                grown.append({"name": f"{name}: {function}", "before": then[function], "lines": lines})
    return {"limit": limit, "new": new, "grown": grown, "unreadable": unreadable}


def lengths(files, line_length, function_length):
    """files: {name: (text before the change or None, the answer's text or None)}. A length of 0 is not asked for."""
    return {"lines": _long_lines(files, line_length) if line_length else None,
            "functions": _long_functions(files, function_length) if function_length else None}


def _program(task, name):
    if name == "python3":
        return task.python
    for folder in (task.tools_folder, "/usr/bin", "/bin"):
        path = os.path.join(folder, name)
        if os.access(path, os.X_OK) and not os.path.isdir(path):
            return path
    return None


def check_form(task):
    """Said before anything runs, on the machine that marks."""
    for key, words in (("LINT_COMMAND", task.lint), ("FIX_COMMAND", task.fix)):
        if words and not _program(task, words[0]):
            _refuse(os.path.join(task.folder, "task.conf"),
                    f"{key}'s {words[0]} is not in TOOLS_FOLDER, /usr/bin or /bin")


def _start(task, words, tree, sandbox, raw_path, writable=False):
    """(exit code or None when it hung, output). The tree is read only to it, unless it is the fixer's own copy: then it lies
    in the folder the sandbox lets it write in."""
    scratch = os.path.dirname(tree) if writable else new_scratch()
    try:
        environment = places(task, scratch, task.tools_folder)
        # The tree is not its to write in, and ruff stops when it cannot make its cache.
        environment["RUFF_CACHE_DIR"] = os.path.join(environment["TMPDIR"], "ruff-cache")
        code = sandboxed([_program(task, words[0]), *words[1:]], tree, environment, scratch,
                         sandbox, task.time_limit, raw_path, read_only=[] if writable else [tree])
    finally:
        if not writable:
            remove(scratch)
    return code, _read(raw_path) or ""


def _problem(task, code, raw):
    if code is None:
        return f"hung (over {task.time_limit} seconds; see {raw})"
    return "" if code in (0, 1) else f"did not work (exit {code}; see {raw})"


def _lint(task, names, tree, sandbox, results, raw):
    """(how many findings, problem): the lines of its output that name a place, FILE:LINE:."""
    code, said = _start(task, [*task.lint, *names], tree, sandbox, os.path.join(results, raw))
    problem = _problem(task, code, raw)
    if not problem and was_cut(os.path.join(results, raw)):
        problem = f"printed more than exam keeps, so its findings cannot be counted (see {raw})"
    findings = sum(1 for line in said.splitlines() if _FINDING.match(line))
    if code == 1 and not findings:
        problem = f"failed and named no FILE:LINE: (see {raw})"
    return (None if problem else findings), problem


def _version(task, tree, sandbox, results):
    path = os.path.join(results, "form-version.txt")
    code, said = _start(task, [task.lint[0], "--version"], tree, sandbox, path)
    os.remove(path)
    return said.splitlines()[0].strip() if code == 0 and said.strip() else None


def _lined(text):
    return [line + "\n" for line in (text or "").splitlines()]


def _fixes(task, attempt, names, changed, sandbox, results):
    with tree_with(task, (attempt, names)) as tree:
        code, _said = _start(task, [*task.fix, *changed], tree, sandbox, os.path.join(results, "form-fix.txt"),
                             writable=True)
        problem = _problem(task, code, "form-fix.txt")
        if problem:
            return {"problem": problem, "changes": [], "left": None}
        fixed = {name: _read(os.path.join(tree, name)) for name in changed}
        answer = {name: _read(os.path.join(attempt, name)) for name in changed}
        with open(os.path.join(results, "form-fixes.diff"), "x", encoding="utf-8") as handle:
            for name in changed:
                handle.writelines(difflib.unified_diff(_lined(answer[name]), _lined(fixed[name]), name, name + " fixed"))
        left, problem = _lint(task, changed, tree, sandbox, results, "form-lint-left.txt")
    return {"problem": problem, "changes": [name for name in changed if fixed[name] != answer[name]], "left": left}


def measure_form(task, attempt, names, changed, sandbox, results):
    """An answer's form, for summary.json; None when the task asks for none, or the answer changes nothing."""
    if not changed or not (task.lint or task.line_length or task.function_length):
        return None
    files = {name: (_read(os.path.join(task.tree, name)), _read(os.path.join(attempt, name))) for name in changed}
    found = {"lint": None, "fixes": None, **lengths(files, task.line_length, task.function_length)}
    if task.lint:
        there = [name for name in changed if os.path.isfile(os.path.join(task.tree, name))]
        with tree_with(task) as tree:
            version = _version(task, tree, sandbox, results)
            before = _lint(task, there, tree, sandbox, results, "form-lint-before.txt")[0] if there else 0
        with tree_with(task, (attempt, names)) as tree:
            findings, problem = _lint(task, changed, tree, sandbox, results, "form-lint.txt")
        found["lint"] = {"problem": problem, "findings": findings, "before": before, "version": version}
        if task.fix and not problem:
            found["fixes"] = _fixes(task, attempt, names, changed, sandbox, results)
    return found


def _counted(count, what):
    return f"{count or 'no'} new {what}{'' if count == 1 or not count else 's'}"


def form_line(form):
    """The form in one line, for a person."""
    said = []
    if form["lint"]:
        lint, fixes = form["lint"], form["fixes"]
        text = lint["problem"] or f"{lint['findings']} finding{'' if lint['findings'] == 1 else 's'}"
        if not lint["problem"]:
            text += "" if lint["before"] is None else f" ({lint['before']} before)"
        if fixes:
            text += (f", its automatic fixes {fixes['problem']}" if fixes["problem"]
                     else f", {fixes['left']} left after its automatic fixes")
        said.append("lint " + text)
    if form["lines"]:
        said.append(f"{_counted(len(form['lines']['new']), 'line')} over {form['lines']['limit']}")
    if form["functions"]:
        functions = form["functions"]
        named = ", ".join(f"{each['name']} ({each['lines']} lines)" for each in functions["new"])
        said.append(f"{_counted(len(functions['new']), 'function')} over {functions['limit']}" + (named and f": {named}"))
        if functions["grown"]:
            said.append(f"grown and over {functions['limit']}: " + ", ".join(
                f"{each['name']} ({each['before']} to {each['lines']})" for each in functions["grown"]))
        if functions["unreadable"]:
            said.append("not readable as Python: " + ", ".join(functions["unreadable"]))
    return "; ".join(said)
