"""Tier 2: the form of an answer to a task on a tree: recorded by exam run, and no part of passing (PLAN.md, "exam for a task
on a tree, with pytest", step 4). The linter and pytest are stand-ins."""

import json
import os

import pytest
from conftest import STUBS, bwrap_calls, fixed_now, make_arrival, sandbox_calls
from tasks import SAID_BEFORE, SAID_GOOD, make_said, set_key

from modelbenchtools.cli import main

FORM = {"LINT_COMMAND": "lint-said", "FIX_COMMAND": "lint-said --fix", "LINE_LENGTH": "100", "FUNCTION_LENGTH": "50"}
ANSWER = SAID_GOOD + "A=1 # LINT\nB=2 # LINT fixable\nC=3 # LINT\n# " + "x" * 100 + "\n"


def add(folder, **settings):
    with open(folder / "task.conf", "a", encoding="utf-8") as handle:
        handle.writelines(f"{key}={value}\n" for key, value in settings.items())


@pytest.fixture
def folder(tmp_path, sandbox, capsys):
    """A proven task that asks for its answers' form, and one answer received."""
    made = make_said(tmp_path / "it's a \"task\" $HOME é", before=SAID_BEFORE + "Z=0 # LINT\n")
    tools = tmp_path / "tools"
    tools.mkdir()
    os.symlink(os.path.join(STUBS, "lint-said"), tools / "lint-said")
    set_key(made, "TOOLS_FOLDER", str(tools))
    add(made, **FORM)
    assert main(["prove", str(made)], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/jam/spread.py": ANSWER})
    assert main(["receive", str(made), "A", "--from", str(arrival), "--sums", str(sums)], now=fixed_now) == 0
    capsys.readouterr()
    return made


def run(folder, sandbox):
    return main(["run", str(folder), "A"], now=fixed_now, sandbox_exec=str(sandbox))


def results(folder):
    return folder / "results" / "A" / "20261206T173005Z"


def form(folder):
    return json.loads((results(folder) / "summary.json").read_text(encoding="utf-8"))["form"]


def test_the_form_is_recorded_and_is_no_part_of_passing(folder, sandbox, capsys):
    assert run(folder, sandbox) == 0
    out = capsys.readouterr().out
    assert ("A form: lint 3 findings (1 before), 2 left after its automatic fixes; 1 new line over 100; "
            "no new function over 50; not readable as Python: jam/spread.py\n") in out
    found = form(folder)
    assert found["lint"] == {"problem": "", "findings": 3, "before": 1, "version": "lint-said 1.2"}
    assert found["fixes"] == {"problem": "", "changes": ["jam/spread.py"], "left": 2}
    assert found["lines"]["new"] == [f"jam/spread.py:{ANSWER.count(chr(10))} (102)"]
    summary = json.loads((results(folder) / "summary.json").read_text(encoding="utf-8"))
    assert summary["passes"] is True and summary["faults_for_the_maker"] is None
    assert (results(folder) / "form-fixes.diff").read_text(encoding="utf-8").splitlines()[-4:] == [
        "-B=2 # LINT fixable", "+B=2", " C=3 # LINT", " # " + "x" * 100]
    assert "form-lint.txt" in os.listdir(results(folder))
    assert (folder / "attempts" / "A" / "jam" / "spread.py").read_text(encoding="utf-8") == ANSWER


def test_the_linter_is_given_only_the_changed_files_and_cannot_change_the_tree(folder, tmp_path, monkeypatch, capsys):
    from modelbenchtools import sandboxes

    monkeypatch.setattr(sandboxes, "LINUX_SHOWN", ("/usr", os.path.realpath(STUBS), os.path.realpath(tmp_path)))
    link = tmp_path / "bwrap"
    os.symlink(os.path.join(STUBS, "bwrap-exam"), link)
    assert main(["run", str(folder), "A"], now=fixed_now, bwrap=str(link)) == 0
    lint = os.path.join(os.path.realpath(tmp_path), "tools", "lint-said")
    calls = [call for call in bwrap_calls(link) if any(word.endswith("lint-said") for word in call[-3:])]
    ends = [call[call.index("--chdir") + 2:] for call in calls]
    tool = ends[0][0]
    assert tool == lint or tool == str(tmp_path / "tools" / "lint-said")
    assert ends == [[tool, "--version"], [tool, "jam/spread.py"], [tool, "jam/spread.py"],
                    [tool, "--fix", "jam/spread.py"], [tool, "jam/spread.py"]]
    for number, call in enumerate(calls):
        tree, scratch = call[call.index("--chdir") + 1], call[call.index("--bind") + 1]
        writable = tree.startswith(scratch + "/")
        assert writable == (number == 3), number
        assert writable or ["--ro-bind", tree, tree] == call[call.index("--remount-ro") - 3:call.index("--remount-ro")]


def test_nothing_of_the_form_is_in_what_the_maker_is_told(folder, sandbox, tmp_path, capsys):
    arrival = tmp_path / "again"
    sums = make_arrival(arrival, {"B/jam/spread.py": ANSWER.replace("passed 'tests/test_jars.py::test_jars[100-1]'",
                                                                    "failed 'tests/test_jars.py::test_jars[100-1]'")})
    assert main(["receive", str(folder), "B", "--from", str(arrival), "--sums", str(sums)], now=fixed_now) == 0
    assert main(["run", str(folder), "B"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    told = (folder / "results" / "B" / "20261206T173005Z" / "faults-for-the-maker.md").read_text(encoding="utf-8")
    assert "test_jars[100-1]" in told and "LINT" not in told and "lint" not in told


@pytest.mark.parametrize("command, words", [
    ("lint-said --break", "did not work (exit 2; see form-lint.txt)"),
    ("lint-said --hang", "hung (over 30 seconds; see form-lint.txt)")])
def test_a_linter_that_does_not_work_is_said_and_the_rest_is_marked(folder, sandbox, capsys, command, words, hangs_at_once):
    set_key(folder, "LINT_COMMAND", command)
    set_key(folder, "FIX_COMMAND", "")
    set_key(folder, "TIME_LIMIT", "30")
    assert main(["prove", str(folder)], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert run(folder, sandbox) == 0
    assert f"A form: lint {words}; 1 new line over 100; no new function over 50; not readable as Python: jam/spread.py\n" in capsys.readouterr().out
    assert form(folder)["lint"]["problem"] == words
    assert form(folder)["fixes"] is None


def test_a_fixer_that_does_not_work_is_said(folder, sandbox, capsys):
    set_key(folder, "FIX_COMMAND", "lint-said --break")
    assert run(folder, sandbox) == 0
    assert "A form: lint 3 findings (1 before), its automatic fixes did not work (exit 2; see form-fix.txt); " in (
        capsys.readouterr().out)


def test_a_task_that_asks_for_no_form_gets_none(folder, sandbox, capsys):
    path = folder / "task.conf"
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(line for line in lines if line.split("=")[0] not in FORM) + "\n", encoding="utf-8")
    already = len(sandbox_calls(sandbox))
    assert run(folder, sandbox) == 0
    assert "form" not in capsys.readouterr().out
    assert form(folder) is None
    assert len(sandbox_calls(sandbox)) == already + 2


def test_the_forms_settings_are_no_part_of_the_proof(folder, sandbox):
    set_key(folder, "LINE_LENGTH", "300")
    set_key(folder, "FIX_COMMAND", "")
    assert run(folder, sandbox) == 0
    assert form(folder)["lines"]["new"] == []


@pytest.mark.parametrize("key, value, words", [
    ("LINE_LENGTH", "long", "LINE_LENGTH must be a whole number, or empty"),
    ("FUNCTION_LENGTH", "-1", "FUNCTION_LENGTH must be a whole number, or empty"),
    ("LINT_COMMAND", "", "FIX_COMMAND needs a LINT_COMMAND, which says what the fixes leave"),
    ("LINT_COMMAND", "'lint", "LINT_COMMAND has a quote that is not closed"),
    ("LINT_COMMAND", "/usr/bin/lint", "LINT_COMMAND must begin with a program's name, with no folder"),
    ("LINT_COMMAND", "no-such-linter", "LINT_COMMAND's no-such-linter is not in TOOLS_FOLDER, /usr/bin or /bin")])
def test_a_bad_setting_of_the_form_is_refused(folder, sandbox, capsys, key, value, words):
    set_key(folder, key, value)
    assert run(folder, sandbox) == 2
    assert capsys.readouterr().err == f"exam: {folder}/task.conf: {words}; fix the settings file and run again.\n"


def test_an_answer_that_changes_nothing_has_no_form(folder, sandbox, tmp_path, capsys):
    before = (folder / "tree" / "jam" / "spread.py").read_text(encoding="utf-8")
    arrival = tmp_path / "again"
    sums = make_arrival(arrival, {"B/jam/spread.py": before})
    assert main(["receive", str(folder), "B", "--from", str(arrival), "--sums", str(sums)], now=fixed_now) == 0
    assert main(["run", str(folder), "B"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert "B form" not in capsys.readouterr().out


def test_a_linter_that_fails_and_names_no_place_is_said(folder, sandbox, tmp_path, capsys):
    tool = tmp_path / "tools" / "silent"
    tool.write_text("#!/bin/sh\necho 'Found 3 errors.'\nexit 1\n", encoding="utf-8")
    os.chmod(tool, 0o755)
    set_key(folder, "LINT_COMMAND", "silent")
    assert run(folder, sandbox) == 0
    assert "A form: lint failed and named no FILE:LINE: (see form-lint.txt); " in capsys.readouterr().out


def test_a_checker_that_is_a_module_is_run_by_the_tasks_python_and_a_new_file_has_nothing_before(
        folder, sandbox, tmp_path, capsys):
    set_key(folder, "LINT_COMMAND", "python3 -m some_linter")
    set_key(folder, "FIX_COMMAND", "")
    arrival = tmp_path / "again"
    sums = make_arrival(arrival, {"B/jam/spread.py": SAID_GOOD, "B/jam/extra.py": "A = 1\n"})
    assert main(["receive", str(folder), "B", "--from", str(arrival), "--sums", str(sums)], now=fixed_now) == 0
    already = len(sandbox_calls(sandbox))
    assert main(["run", str(folder), "B"], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    ends = [[word for word in call if word][-4:] for call in sandbox_calls(sandbox)[already + 2:]]
    said = os.path.join(STUBS, "pytest-said")
    assert ends[1:] == [[said, "-m", "some_linter", "jam/spread.py"], ["-m", "some_linter", "jam/extra.py", "jam/spread.py"]]


def test_ruff_is_told_to_keep_its_cache_out_of_the_tree_which_it_cannot_write_in(folder, sandbox, tmp_path):
    """Found with the real ruff, 24 December 2026: it stops (exit 2) when it cannot make its cache folder."""
    tool = tmp_path / "tools" / "says-cache"
    tool.write_text('#!/bin/sh\necho "cache:$RUFF_CACHE_DIR tmp:$TMPDIR"\n', encoding="utf-8")
    os.chmod(tool, 0o755)
    set_key(folder, "LINT_COMMAND", "says-cache")
    assert run(folder, sandbox) == 0
    said = (results(folder) / "form-lint.txt").read_text(encoding="utf-8").strip()
    cache, _, place = said[len("cache:"):].partition(" tmp:")
    assert cache == place + "/ruff-cache"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_linters_output_that_was_cut_is_not_counted(folder, sandbox, monkeypatch, capsys):
    from modelbenchtools import scratch

    monkeypatch.setattr(scratch, "RAW_FIRST", 60)
    monkeypatch.setattr(scratch, "RAW_LAST", 20)
    assert run(folder, sandbox) == 0
    words = "printed more than exam keeps, so its findings cannot be counted (see form-lint.txt)"
    assert form(folder)["lint"]["problem"] == words and form(folder)["lint"]["findings"] is None
    assert f"A form: lint {words}; " in capsys.readouterr().out
