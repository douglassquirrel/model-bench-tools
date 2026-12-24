"""Tier 1: the lines and functions over a length in an answer, read and never run (taskform.py)."""

import pytest


def lengths(files, line=20, function=3):
    from modelbenchtools.taskform import lengths as real

    return real(files, line, function)


def function(name, lines, indent=""):
    return f"{indent}def {name}():\n" + f"{indent}    pass\n" * (lines - 1)


def test_only_new_long_lines_are_named_and_all_are_counted():
    old, new = "x = 1  # " + "o" * 20, "y = 2  # " + "n" * 20
    found = lengths({"a.py": (f"{old}\n", f"z = 0\n{old}\n{new}\n")})
    assert found["lines"] == {"limit": 20, "over": 2, "new": ["a.py:3 (29)"]}


def test_a_new_long_function_and_one_that_grew_are_said_apart():
    before = function("short", 2) + function("long", 5) + "class C:\n" + function("grew", 3, "    ")
    after = (function("short", 3) + function("long", 5) + "class C:\n" + function("grew", 6, "    ")
             + function("added", 4) + function("small", 3))
    assert lengths({"a.py": (before, after)})["functions"] == {
        "limit": 3, "new": [{"name": "a.py: added", "lines": 4}],
        "grown": [{"name": "a.py: C.grew", "before": 3, "lines": 6}], "unreadable": []}


def test_a_function_that_was_over_and_did_not_grow_is_not_said():
    text = function("long", 9)
    assert lengths({"a.py": (text, function("long", 8))})["functions"]["grown"] == []


def test_a_new_file_and_a_program_with_no_py_in_its_name_are_read():
    found = lengths({"tool": (None, "#!/usr/bin/env python3\n" + function("main", 4))})
    assert found["functions"]["new"] == [{"name": "tool: main", "lines": 4}]


def test_what_is_not_python_has_lines_and_no_functions():
    found = lengths({"notes.md": (None, "def x():\n" + "w" * 30 + "\n"), "b.py": (None, "def (:\n"),
                     "p.bin": (None, None)})
    assert found["lines"]["new"] == ["notes.md:2 (30)"]
    assert found["functions"] == {"limit": 3, "new": [], "grown": [], "unreadable": ["b.py"]}


def test_a_length_not_asked_for_is_not_measured():
    assert lengths({"a.py": (None, "x\n")}, line=0, function=0) == {"lines": None, "functions": None}


def test_a_file_that_was_not_python_before_has_only_new_functions():
    found = lengths({"a.py": ("def (:\n", function("main", 4))})
    assert found["functions"]["new"] == [{"name": "a.py: main", "lines": 4}]


def test_the_line_for_a_person():
    from modelbenchtools.taskform import form_line

    form = {"lint": None, "fixes": None, "lines": {"limit": 100, "over": 0, "new": []}, "functions": {
        "limit": 50, "new": [{"name": "a.py: main", "lines": 60}, {"name": "a.py: more", "lines": 51}],
        "grown": [{"name": "a.py: C.grew", "before": 48, "lines": 55}], "unreadable": []}}
    assert form_line(form) == ("no new line over 100; 2 new functions over 50: a.py: main (60 lines), a.py: more (51 lines); "
                               "grown and over 50: a.py: C.grew (48 to 55)")
    lint = {"problem": "", "findings": 1, "before": None, "version": None}
    assert form_line({"lint": lint, "fixes": None, "lines": None, "functions": None}) == "lint 1 finding"


@pytest.mark.parametrize("raw, wanted", [(b"\xff\xfe\x00", None), (b"one\n", "one\n")])
def test_a_file_that_is_not_text_is_not_read_as_text(tmp_path, raw, wanted):
    from modelbenchtools.taskform import _read

    (tmp_path / "f").write_bytes(raw)
    assert _read(str(tmp_path / "f")) == wanted
    assert _read(str(tmp_path / "none")) is None
