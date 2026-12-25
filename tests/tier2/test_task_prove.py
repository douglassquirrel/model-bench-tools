"""Tier 2: exam prove for a task on a tree (PLAN.md, "exam for a task on a tree, with pytest"). The first tests run the
real pytest on an invented repository; the others a stand-in for it that says what each test did, in milliseconds. The sandbox
is a stand-in."""

import json
import os
import sys

import pytest
from conftest import STUBS, bwrap_calls, fixed_now, sandbox_calls
from tasks import (
    COMPILED,
    HIDDEN,
    JARS,
    SAID_BEFORE,
    SAID_GOOD,
    make_said,
    make_task,
    set_key,
    write,
)

from modelbenchtools.cli import main

RESULTS = "results/prove/20261206T173005Z"

PLACE = """\
import os
import shutil
import tempfile


def test_place(tmp_path):
    assert "SECRET" not in os.environ
    assert os.environ["PATH"].split(":")[1:] == ["/usr/bin", "/bin"]
    assert os.path.realpath(shutil.which("python3")) == os.path.realpath(os.environ["WANTED"])
    scratch = os.path.dirname(os.environ["HOME"])
    for place in (str(tmp_path), tempfile.gettempdir()):
        assert place.startswith(scratch)
    assert not os.getcwd().startswith(scratch)
"""

MODES = """\
import os
import subprocess


def test_modes():
    assert subprocess.run(["./run-me"], capture_output=True).stdout == b"ran\\n"
    assert os.readlink("linked") == "run-me"
    assert not os.path.exists("__pycache__")
"""

WAITING = """\
import pytest


@pytest.mark.skip
def test_skipped():
    pass


@pytest.mark.xfail
def test_expected_to_fail():
    assert False
"""


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "it's a \"task\" $HOME é"


def prove(folder, sandbox):
    return main(["prove", str(folder)], now=fixed_now, sandbox_exec=str(sandbox))


def proof(folder):
    return json.loads((folder / RESULTS / "summary.json").read_text(encoding="utf-8"))


def contents(folder):
    return {str(path.relative_to(folder)): (path.read_bytes(), path.stat().st_mode)
            for path in sorted(folder.rglob("*")) if path.is_file()}


def test_a_sound_task_is_proven_with_the_real_pytest_and_nothing_of_it_is_changed(
        folder, sandbox, capsys, monkeypatch):
    make_task(folder, kept_back=True, tree={
        "tests/test_place.py": PLACE, "tests/test_modes.py": MODES, "tests/test_waiting.py": WAITING,
        "tests/test_new.py": "from jam.spread import jars\n\n\ndef test_new():\n    assert jars(1)\n",
        "tests/test_lost.py": "import no_such_module\n\n\ndef test_lost():\n    pass\n",
        "run-me": "#!/bin/sh\necho ran\n", "__pycache__/x.pyc": "x"})
    os.chmod(folder / "tree" / "run-me", 0o755)
    os.symlink("run-me", folder / "tree" / "linked")
    write(folder / "good", {"run-me": "#!/bin/sh\necho ran\n"})
    set_key(folder, "MAY_CHANGE", "jam/spread.py run-me")
    set_key(folder, "GIVEN_TESTS", "tests/test_jars.py tests/test_new.py")
    set_key(folder, "TEST_COMMAND", f"{COMPILED}WANTED={sys.executable} JAM_LEVEL=2 python3 -m pytest -o addopts=")
    monkeypatch.setenv("SECRET", "1")
    before = contents(folder)
    assert prove(folder, sandbox) == 0
    out, err = capsys.readouterr()
    assert err == ""
    lost = "tests/test_lost.py (ModuleNotFoundError: No module named 'no_such_module')"
    assert out.startswith(
        f"could not be collected before the change: {lost}, tests/test_new.py (ImportError: cannot import name 'jars' "
        "from 'jam.spread' (jam/spread.py))\n"
        f"could not be collected with the good change: {lost}\n"
        "given tests: 4 fail before the change and pass with the good one, twice\n"
        "kept-back tests: 1 fails before the change and passes with the good one, twice\n"
        "the rest of the suite: 5 pass before the change and with the good one\n"
        "left out of the marks, since pytest skips them both times, or expects them to fail: "
        "tests/test_waiting.py::test_expected_to_fail, tests/test_waiting.py::test_skipped\n"
        f"results in {folder}/{RESULTS}\nPROVEN: ")
    found = proof(folder)
    assert found["proven"] is True and found["reasons"] == []
    assert found["suite"]["given"] == [
        "tests/test_jars.py::test_jars[100-1]", "tests/test_jars.py::test_jars[500-2]",
        "tests/test_jars.py::test_label_is_trimmed", "tests/test_new.py::test_new"]
    assert found["suite"]["rest"] == [
        "tests/test_jars.py::test_label_plain", "tests/test_modes.py::test_modes",
        "tests/test_place.py::test_place", "tests/test_slices.py::test_slices",
        "tests/test_slices.py::test_the_commands_variable_is_set"]
    assert found["kept_back"]["given"] == ["tests/test_hidden.py::test_no_jam_needs_no_jar"]
    assert found["where"]["python"] == ".".join(str(part) for part in sys.version_info[:3])
    assert found["where"]["pytest"] == pytest.__version__
    assert len(found["task"]) == 64
    after = contents(folder)
    assert {name: after[name] for name in before} == before
    assert {name.split("/")[0] for name in set(after) - set(before)} == {"results"}
    assert sorted(os.listdir(folder / RESULTS)) == [
        "before-1.txt", "before-2.txt", "good-1.txt", "good-2.txt", "kept-back-before-1.txt",
        "kept-back-before-2.txt", "kept-back-good-1.txt", "kept-back-good-2.txt", "summary.json"]
    assert "test_hidden" not in (folder / RESULTS / "good-1.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("command, conftest, words", [
    ("python3 -m pytest --no-such-flag", "", "it stopped with exit 4 before pytest's end"),
    ("python3 -m pytest", "import pytest\n\n\ndef pytest_collection_modifyitems():\n    pytest.exit('x', returncode=7)\n",
     "pytest ended with exit 7")])
def test_a_real_pytest_that_does_not_come_to_a_good_end_is_said_as_that(
        folder, sandbox, capsys, command, conftest, words):
    make_task(folder, tree={"tests/conftest.py": conftest})
    set_key(folder, "TEST_COMMAND", COMPILED + command)
    assert prove(folder, sandbox) == 5
    assert capsys.readouterr().err == (f"exam: the suite before the change did not finish ({words}; see before-1.txt in "
                                       f"{folder}/{RESULTS}); nothing is proven.\n")


def test_a_task_with_no_kept_back_test_says_so(folder, sandbox, capsys):
    make_said(folder)
    assert prove(folder, sandbox) == 0
    assert capsys.readouterr().out == (
        "given tests: 3 fail before the change and pass with the good one, twice\n"
        "kept-back tests: none in this task\n"
        "the rest of the suite: 2 pass before the change and with the good one\n"
        f"results in {folder}/{RESULTS}\n"
        "PROVEN: the named tests fail before the change and pass with the good one, and nothing else breaks.\n")
    assert proof(folder)["kept_back"] is None


def test_the_tree_is_read_only_to_the_tests_and_the_command_is_the_tasks(folder, tmp_path, monkeypatch):
    from modelbenchtools import sandboxes

    make_said(folder)
    monkeypatch.setattr(sandboxes, "LINUX_SHOWN", ("/usr", os.path.realpath(STUBS)))
    link = tmp_path / "bwrap"
    os.symlink(os.path.join(STUBS, "bwrap-exam"), link)
    assert main(["prove", str(folder)], now=fixed_now, bwrap=str(link)) == 0
    calls = bwrap_calls(link)
    assert len(calls) == 4
    call = calls[0]
    tree = call[call.index("--chdir") + 1]
    scratch = call[call.index("--bind") + 1]
    assert not tree.startswith(scratch) and not tree.startswith(str(folder))
    end = call.index("--remount-ro")
    assert call[end - 3:end] == ["--ro-bind", tree, tree]
    assert call[end + 4:] == [
        os.path.join(STUBS, "pytest-said"), "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts=",
        "-p", "exam_recorder", f"--rootdir={tree}", "--continue-on-collection-errors"]
    assert not os.path.exists(tree) and not os.path.exists(scratch)


def test_a_good_change_that_breaks_another_test_does_not_prove(folder, sandbox, capsys):
    make_said(folder, good=SAID_GOOD.replace(" tests/test_slices.py::test_slices", "\n    failed tests/test_slices.py::test_slices"))
    assert prove(folder, sandbox) == 4
    assert capsys.readouterr().out.endswith(
        "NOT PROVEN: tests/test_slices.py::test_slices passed before and does not with the good change (failed).\n")
    assert proof(folder)["proven"] is False


def test_a_skipped_test_and_an_unsteady_one_are_said_apart(folder, sandbox, capsys):
    both = "suite() {\n    skipped t.py::elsewhere\n    if [ $((RUN % 2)) = 1 ]; then passed t.py::moody; else failed t.py::moody; fi"
    make_said(folder, before=SAID_BEFORE.replace("suite() {", both), good=SAID_GOOD.replace("suite() {", both))
    assert prove(folder, sandbox) == 0
    assert ("left out of the marks, since pytest skips them both times, or expects them to fail: t.py::elsewhere\n"
            "left out of the marks, since they do not pass steadily both before and with the good change: t.py::moody\n"
            ) in capsys.readouterr().out
    suite = proof(folder)["suite"]
    assert (suite["skipped"], suite["left_out"]) == (["t.py::elsewhere"], ["t.py::moody"])


def test_a_test_that_passes_once_and_fails_once_is_unsteady_and_left_out(folder, sandbox, capsys):
    moody = "suite() {\n    if [ $((RUN % 2)) = 1 ]; then passed t.py::moody; else failed t.py::moody; fi"
    make_said(folder, before=SAID_BEFORE.replace("suite() {", moody), good=SAID_GOOD.replace("suite() {", moody))
    assert prove(folder, sandbox) == 0
    assert ("left out of the marks, since they do not pass steadily both before and with the good change: "
            "t.py::moody\n") in capsys.readouterr().out
    assert proof(folder)["suite"]["left_out"] == ["t.py::moody"]


def test_a_given_test_that_waits_does_not_count_as_failing_before(folder, sandbox, capsys):
    make_said(folder, before=SAID_BEFORE.replace("failed tests/test_jars.py::test_label", "skipped tests/test_jars.py::test_label"))
    set_key(folder, "GIVEN_TESTS", "tests/test_jars.py::test_jars tests/test_jars.py::test_label_is_trimmed")
    assert prove(folder, sandbox) == 4
    assert "tests/test_jars.py::test_label_is_trimmed does not fail before the change (skipped)" in capsys.readouterr().out


def test_a_kept_back_test_that_passes_before_the_change_does_not_prove(folder, sandbox, capsys):
    make_said(folder, kept_back=True, before=SAID_BEFORE.replace("failed tests/test_hidden", "passed tests/test_hidden"))
    assert prove(folder, sandbox) == 4
    assert "NOT PROVEN: kept back: no test in tests/test_hidden.py fails before the change." in capsys.readouterr().out


def test_a_single_case_kept_back_and_still_in_the_tree_does_not_prove(folder, sandbox, capsys):
    make_said(folder)
    write(folder / "kept-back", {"tests/test_jars.py": JARS, "tests/test_hidden.py": HIDDEN})
    set_key(folder, "KEPT_BACK_TESTS", "'tests/test_jars.py::test_jars[500-2]'")
    assert prove(folder, sandbox) == 4
    assert ("NOT PROVEN: the kept-back tests/test_jars.py::test_jars[500-2] is in the tree, where a maker would see "
            "it.\n") in capsys.readouterr().out


@pytest.mark.parametrize("does, words", [
    (": > \"$EXAM_STUB_HANGS\"; exec /bin/sleep 30", "hung (over 30 seconds"),
    ("exit 0", "did not finish (it stopped with exit 0 before pytest's end")])
def test_a_suite_that_hangs_and_one_that_stops_short_prove_nothing(folder, sandbox, capsys, does, words, hangs_at_once):
    make_said(folder, before=f"suite() {{\n    {does}\n}}\n")
    set_key(folder, "TIME_LIMIT", "30")
    assert prove(folder, sandbox) == 5
    assert capsys.readouterr().err == (f"exam: the suite before the change {words}; see before-1.txt in "
                                       f"{folder}/{RESULTS}); nothing is proven.\n")


@pytest.mark.parametrize("verb", ["faults", "measure"])
def test_the_verbs_that_do_not_take_a_task_say_so(folder, sandbox, capsys, verb):
    make_task(folder)
    assert main([verb, str(folder), "A"], now=fixed_now, sandbox_exec=str(sandbox)) == 2
    assert capsys.readouterr().err == (
        f"exam: {verb} does not take a task on a tree (a folder with a task.conf); prove, receive and run do.\n")


def test_the_task_needs_its_python(folder, sandbox, capsys):
    make_task(folder)
    set_key(folder, "PYTHON", "/no/such/python3")
    assert prove(folder, sandbox) == 5
    assert "PYTHON /no/such/python3 is not there" in capsys.readouterr().err
    assert sandbox_calls(sandbox) == []


PATHS = """\
from pathlib import Path

import pytest


@pytest.mark.parametrize("command, wait", [(str(Path(__file__).parent / "stubs" / "a-check"), False), ("/usr/bin/true", True)])
def test_it(command, wait):
    assert command
"""


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_test_whose_name_carries_the_trees_path_is_one_test_to_the_real_pytest(folder, sandbox, capsys):
    make_task(folder, tree={"tests/test_paths.py": PATHS})
    assert prove(folder, sandbox) == 0
    rest = proof(folder)["suite"]["rest"]
    assert [test for test in rest if "test_paths" in test] == [
        "tests/test_paths.py::test_it[/usr/bin/true-True]", "tests/test_paths.py::test_it[<tree>/tests/stubs/a-check-False]"]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_two_cases_that_differ_only_in_which_of_the_runs_own_folders_they_name_stay_two(folder, sandbox, capsys, monkeypatch, tmp_path):
    own = tmp_path / "round"
    (own / "t").mkdir(parents=True)
    monkeypatch.setattr("tempfile.tempdir", str(own / "t"))
    monkeypatch.setenv("EXAM_ROUND", str(own))
    cases = f'suite() {{\n    passed "t.py::a[$PWD/b]" "t.py::a[$HOME/b]" "t.py::a[{own}/b]"'
    make_said(folder, before=SAID_BEFORE.replace("suite() {", cases), good=SAID_GOOD.replace("suite() {", cases))
    assert prove(folder, sandbox) == 0
    assert [test for test in proof(folder)["suite"]["rest"] if test.startswith("t.py")] == [
        "t.py::a[<round>/b]", "t.py::a[<scratch>/home/b]", "t.py::a[<tree>/b]"]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_two_tests_that_would_have_one_name_stop_the_proof(folder, sandbox, capsys):
    cases = 'suite() {\n    passed "t.py::a[$PWD/b]" "t.py::a[<tree>/b]"'
    make_said(folder, before=SAID_BEFORE.replace("suite() {", cases), good=SAID_GOOD.replace("suite() {", cases))
    assert prove(folder, sandbox) == 5
    assert "exam: two tests of one run cannot be told apart: t.py::a[" in capsys.readouterr().err
