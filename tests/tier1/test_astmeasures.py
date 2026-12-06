"""Tier 1: plain measures read with ast, nothing run (PLAN.md, "exam measure")."""

from modelbenchtools.astmeasures import measure_source

SAMPLE = '''\
#!/usr/bin/env python3
"""A module docstring."""
import sys

COUNT = 0  # how many


def short(a, b):
    """Add two numbers."""
    global COUNT
    COUNT += 1
    return a + b


def nested(x):
    if x:
        for i in x:
            while i:
                i -= 1

        def inner():
            # four deep
            if x:
                if x:
                    if x:
                        if x:
                            pass

        inner()
    elif x is None:
        pass
    else:
        if x == 0:
            pass
    return sys


class Thing:
    def method(self, a, b, c, *args, **kwargs):
        try:
            pass
        except Exception:
            pass
        except (ValueError, BaseException):
            pass
        try:
            pass
        except:
            pass
'''


def test_measures_a_sample_counted_by_hand():
    assert measure_source(SAMPLE) == {
        "parses": True,
        "lines": 49,
        "functions": 3,
        "methods": 1,
        "classes": 1,
        "median_function_lines": 9.0,
        "longest_function": {"name": "nested", "lines": 21},
        "functions_over_30": 0,
        "functions_over_50": 0,
        "deepest_nesting": {"name": "inner", "depth": 4},
        "most_parameters": {"name": "method", "count": 5},
        "broad_excepts": 3,
        "globals_changed": ["COUNT"],
        "module_docstring": True,
        "functions_with_docstrings": 1,
        "comment_lines": 2,
    }


def depth_of(source):
    return measure_source(source)["deepest_nesting"]["depth"]


def test_an_elif_chain_stays_at_its_ifs_level():
    assert depth_of("def f(x):\n    if x == 1:\n        pass\n    elif x == 2:\n        pass\n"
                    "    elif x == 3:\n        pass\n    else:\n        pass\n") == 1


def test_an_if_written_inside_an_else_is_one_level_deeper():
    assert depth_of("def f(x):\n    if x:\n        pass\n    else:\n        if x == 0:\n"
                    "            pass\n") == 2


def test_with_and_while_and_async_for_count_as_levels():
    assert depth_of("async def f(x):\n    with x:\n        while x:\n            async for y in x:"
                    "\n                pass\n") == 3


def test_counts_functions_over_30_and_over_50_lines():
    def function(name, length):
        return f"def {name}():\n" + "    x = 1\n" * (length - 1)

    source = function("a", 31) + function("b", 51) + function("c", 30)
    measures = measure_source(source)
    assert measures["functions_over_30"] == 2
    assert measures["functions_over_50"] == 1
    assert measures["longest_function"] == {"name": "b", "lines": 51}


def test_cls_is_not_counted_as_a_parameter():
    source = "class C:\n    @classmethod\n    def make(cls, a):\n        return a\n"
    assert measure_source(source)["most_parameters"] == {"name": "make", "count": 1}


def test_a_program_with_no_functions_has_empty_function_measures():
    measures = measure_source("print('hello')\n")
    assert measures["functions"] == 0
    assert measures["median_function_lines"] is None
    assert measures["longest_function"] is None
    assert measures["deepest_nesting"] is None
    assert measures["most_parameters"] is None
    assert measures["module_docstring"] is False


def test_a_program_that_will_not_parse_is_recorded_with_its_line_count():
    measures = measure_source("def broken(:\n    pass\n")
    assert measures["parses"] is False
    assert measures["lines"] == 2
    assert "line 1" in measures["error"]
