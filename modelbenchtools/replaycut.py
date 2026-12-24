"""Whole tests cut out of a test file, and nothing else touched (PLAN.md, "replay task")."""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass

from modelbenchtools.errors import ExamError

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


@dataclass
class Cut:
    """data: the file without the tests. before, after: how many tests it had and has. unused: what only the tests cut named, of what the
    file itself defines or imports. comments: the lines, in the file as it was, of comments right above a test cut."""

    data: bytes
    before: int
    after: int
    unused: list[str]
    comments: list[int]


def _parsed(file, data):
    try:
        return ast.parse(data)
    except (SyntaxError, ValueError):
        raise ExamError(f"{file} does not parse as Python {sys.version_info[0]}.{sys.version_info[1]}, which replay runs under, so no test "
                        "can be cut from it.", 2) from None


def _find(file, module, name):
    """(the test's node, the module or class it stands in, that one's name)."""
    holder, held_in = module, ""
    *classes, last = name.split("::")
    for part, kinds in [*((part, (ast.ClassDef,)) for part in classes), (last, _FUNCTIONS)]:
        found = [node for node in holder.body if isinstance(node, kinds) and node.name == part]
        if not found:
            raise ExamError(f"{file} has no test {name}: name it as pytest does, FILE::TEST or FILE::CLASS::TEST.", 2)
        if len(found) > 1:
            raise ExamError(f"{file} defines {part} twice: which of them is meant cannot be told.", 2)
        if kinds is _FUNCTIONS:
            return found[0], holder, held_in
        holder, held_in = found[0], part
    raise AssertionError(name)


def count_tests(holder):
    """The test functions in a module, and in its classes."""
    return sum(node.name.startswith("test") if isinstance(node, _FUNCTIONS) else count_tests(node)
               for node in holder.body if isinstance(node, (*_FUNCTIONS, ast.ClassDef)))


def _blank(line):
    return not line.strip()


def _comment(line):
    """How far in a line's comment stands, or None if the line is no comment."""
    bare = line.lstrip(b" \t")
    return len(line) - len(bare) if bare.startswith(b"#") else None


def _extent(lines, node, last):
    """(the first line that goes, the one after the last that goes, the test's own first line), from 0. A comment further in than the
    test's def, after its body, is the test's. The blank lines after it go too; or, if nothing that stays follows it, those before."""
    own = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)]) - 1
    end = at = node.end_lineno
    while at < len(lines) and (_blank(lines[at]) or (_comment(lines[at]) or 0) > node.col_offset):
        at += 1
        if not _blank(lines[at - 1]):
            end = at
    first = own
    if not last:
        return first, at, own
    while first and _blank(lines[first - 1]):
        first -= 1
    return first, end, own


def _names(node):
    """Every name in it, a parameter's and a text's among them: a test asks for a fixture by either."""
    found = set()
    for each in ast.walk(node):
        if isinstance(each, ast.Name):
            found.add(each.id)
        elif isinstance(each, ast.arg):
            found.add(each.arg)
        elif isinstance(each, ast.Constant) and isinstance(each.value, str):
            found.add(each.value)
    return found


def _defined(node):
    """The names that a line of the module gives to something. A test is no helper."""
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return {alias.asname or alias.name.split(".")[0] for alias in node.names}
    if isinstance(node, (*_FUNCTIONS, ast.ClassDef)):
        return set() if node.name.startswith("test") else {node.name}
    targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
    return {each.id for target in targets for each in ast.walk(target) if isinstance(each, ast.Name)}


def _unused(module, gone):
    """What of the module, once the tests in gone are out of it, only they named."""
    wanted = set().union(*map(_names, gone)) & set().union(*map(_defined, module.body))
    return sorted(name for name in wanted
                  if not any(name in _names(node) for node in module.body if name not in _defined(node)))


def cut(file, data, names):
    """data, the contents of file, without the tests names (TEST or CLASS::TEST). Refused unless all the rest is the same program."""
    module = _parsed(file, data)
    before, lines = count_tests(module), data.splitlines(keepends=True)
    found = [_find(file, module, name) for name in names]
    gone = [node for node, _holder, _name in found]
    going, comments = set(), []
    for node, holder, _name in found:
        rest = holder.body[holder.body.index(node) + 1:]
        first, end, own = _extent(lines, node, all(any(each is one for one in gone) for each in rest))
        going.update(range(first, end))
        if own and _comment(lines[own - 1]) is not None:
            comments.append(own)
    for node, holder, name in found:
        holder.body.remove(node)
        if not holder.body and holder is not module:
            raise ExamError(f"{file}: without the tests to be cut, the class {name} would have nothing in it and the file would not parse: "
                            "leave one of its tests in.", 2)
    left = b"".join(line for number, line in enumerate(lines) if number not in going)
    try:
        clean = ast.dump(ast.parse(left)) == ast.dump(module)
    except (SyntaxError, ValueError):
        clean = False
    if not clean:
        raise ExamError(f"{file}: {', '.join(names)} cannot be cut cleanly from it: the rest of the file would not stay as it is.", 2)
    return Cut(left, before, count_tests(module), _unused(module, gone) if gone else [], sorted(comments))
