"""Plain measures of a program read with ast: nothing is run (PLAN.md, "exam measure")."""

import ast
import io
import statistics
import tokenize

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_LEVELS = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try)
_BROAD = ("Exception", "BaseException")


def _functions(tree):
    """Each function and method with whether it is a method (defined directly in a class)."""
    found = []

    def visit(node, in_class):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, _FUNCTIONS):
                found.append((child, in_class))
                visit(child, False)
            else:
                visit(child, isinstance(child, ast.ClassDef))

    visit(tree, False)
    return sorted(found, key=lambda item: (item[0].lineno, item[0].col_offset))


def _is_elif(child, parent, lines):
    return (isinstance(parent, ast.If) and parent.orelse == [child] and isinstance(child, ast.If)
            and lines[child.lineno - 1].lstrip().startswith("elif"))


def _depth(function, lines):
    def walk(node, depth):
        deepest = depth
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (*_FUNCTIONS, ast.Lambda, ast.ClassDef)):
                continue
            deeper = isinstance(child, _LEVELS) and not _is_elif(child, node, lines)
            deepest = max(deepest, walk(child, depth + 1 if deeper else depth))
        return deepest

    return walk(function, 0)


def _parameters(function):
    arguments = function.args
    named = [a.arg for a in arguments.posonlyargs + arguments.args]
    if named and named[0] in ("self", "cls"):
        named = named[1:]
    return (len(named) + len(arguments.kwonlyargs) + (arguments.vararg is not None)
            + (arguments.kwarg is not None))


def _is_broad(handler):
    names = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return handler.type is None or any(
        isinstance(name, ast.Name) and name.id in _BROAD for name in names)


def _comment_lines(text):
    lines = set()
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type == tokenize.COMMENT:
            if token.start[0] == 1 and token.string.startswith("#!"):
                continue
            lines.add(token.start[0])
    return len(lines)


def _first_largest(pairs):
    """The (name, value) with the largest value, the first one if several tie; None if empty."""
    best = None
    for name, value in pairs:
        if best is None or value > best[1]:
            best = (name, value)
    return best


def measure_source(text):
    lines = text.splitlines()
    try:
        tree = ast.parse(text)
    except SyntaxError as error:
        return {"parses": False, "lines": len(lines), "error": f"line {error.lineno}: {error.msg}"}
    functions = _functions(tree)
    lengths = [(f.name, f.end_lineno - f.lineno + 1) for f, _ in functions]
    longest = _first_largest(lengths)
    deepest = _first_largest((f.name, _depth(f, lines)) for f, _ in functions)
    most = _first_largest((f.name, _parameters(f)) for f, _ in functions)
    nodes = list(ast.walk(tree))
    return {
        "parses": True,
        "lines": len(lines),
        "functions": sum(1 for _, method in functions if not method),
        "methods": sum(1 for _, method in functions if method),
        "classes": sum(1 for node in nodes if isinstance(node, ast.ClassDef)),
        "median_function_lines": (float(statistics.median(n for _, n in lengths))
                                  if lengths else None),
        "longest_function": {"name": longest[0], "lines": longest[1]} if longest else None,
        "functions_over_30": sum(1 for _, n in lengths if n > 30),
        "functions_over_50": sum(1 for _, n in lengths if n > 50),
        "deepest_nesting": {"name": deepest[0], "depth": deepest[1]} if deepest else None,
        "most_parameters": {"name": most[0], "count": most[1]} if most else None,
        "broad_excepts": sum(1 for node in nodes
                             if isinstance(node, ast.ExceptHandler) and _is_broad(node)),
        "globals_changed": sorted({name for node in nodes if isinstance(node, ast.Global)
                                   for name in node.names}),
        "module_docstring": ast.get_docstring(tree) is not None,
        "functions_with_docstrings": sum(1 for f, _ in functions
                                         if ast.get_docstring(f) is not None),
        "comment_lines": _comment_lines(text),
    }
