"""Tier 2: exam about, which says what a machine is before anything is marked on it (PLAN.md, "exam on Linux in
bubblewrap, and marked on a server", step 3), against the stand-in bubblewrap and checkers."""

import json
import os
import re
import sys

import pytest
from conftest import STUBS, bwrap_calls

from modelbenchtools import sandboxes
from modelbenchtools.cli import main

TOP = os.path.dirname(os.path.dirname(STUBS))


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_says_where_it_is_and_the_sum_of_the_code_that_marks(bwrap, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sandboxes, "LINUX_SHOWN", ("/usr", os.path.realpath(tmp_path)))
    tools = tmp_path / "tools"
    tools.mkdir()
    os.symlink(os.path.join(STUBS, "tools", "ruff"), tools / "ruff")
    assert main(["about", "--python", "/usr/bin/python3", "--tools-folder", str(tools)],
                bwrap=str(bwrap)) == 0
    out = capsys.readouterr().out
    found = json.loads(out)
    assert out.count("\n") == 1
    names = os.uname()
    assert re.fullmatch(r"[0-9a-f]{64}", found.pop("code"))
    assert re.fullmatch(r"[0-9a-f]{64}", found.pop("task_code"))
    assert found == {"machine": names.nodename, "sandbox": str(bwrap),
                     "system": f"{names.sysname} {names.release} {names.machine}",
                     "python": ".".join(str(part) for part in sys.version_info[:3]),
                     "checkers": {"ruff": "0.17.6"}}
    assert [call[-1] for call in bwrap_calls(bwrap)] == ["--version"] * 2


def test_refuses_a_python_the_sandbox_would_not_show(bwrap, tmp_path, capsys):
    assert main(["about", "--python", os.path.join(STUBS, "tools", "ruff"), "--tools-folder",
                 str(tmp_path)], bwrap=str(bwrap)) == 2
    assert "is outside /usr" in capsys.readouterr().err
    assert bwrap_calls(bwrap) == []


def test_the_sum_changes_with_any_file_that_makes_a_mark_and_with_no_other(tmp_path):
    from modelbenchtools import about

    for name in about.CODE:
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("one")
    before = about.code_sum(str(tmp_path))
    (tmp_path / "modelbenchtools" / "mark.py").write_text("another tool's")
    assert about.code_sum(str(tmp_path)) == before
    for name in about.CODE:
        (tmp_path / name).write_text("two")
        assert about.code_sum(str(tmp_path)) != before
        (tmp_path / name).write_text("one")
    assert about.code_sum(str(tmp_path)) == before


def test_every_module_the_marking_code_imports_is_in_the_sum():
    from modelbenchtools import about

    assert "exam" in about.CODE
    for verb in ("prove", "run", "faultsverb", "measure"):
        assert f"modelbenchtools/{verb}.py" in about.CODE
    for name in about.CODE:
        with open(os.path.join(TOP, name), encoding="utf-8") as handle:
            text = handle.read()
        if name in ("exam", "modelbenchtools/cli.py"):
            continue
        for module in re.findall(r"^from modelbenchtools\.(\w+) import", text, re.MULTILINE):
            assert f"modelbenchtools/{module}.py" in about.CODE, (name, module)
