"""Tier 2: exam prove for a task on a tree (PLAN.md, "exam for a task on a tree, with pytest"), its pytest runs real
ones on an invented repository, against stand-ins for the sandbox."""

import json
import os
import sys

import pytest
from conftest import STUBS, bwrap_calls, fixed_now, sandbox_calls
from tasks import BEFORE, COMPILED, GOOD, HIDDEN, JARS, make_task, set_key, write

from modelbenchtools.cli import main


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "it's a \"task\" $HOME é"


def prove(folder, sandbox):
    return main(["prove", str(folder)], now=fixed_now, sandbox_exec=str(sandbox))


def proof(folder):
    name, = os.listdir(folder / "results" / "prove")
    return json.loads((folder / "results" / "prove" / name / "summary.json").read_text(encoding="utf-8"))


def contents(folder):
    return {str(path.relative_to(folder)): (path.read_bytes(), path.stat().st_mode)
            for path in sorted(folder.rglob("*")) if path.is_file()}


def test_a_sound_task_is_proven_and_nothing_of_it_is_changed(folder, sandbox, capsys):
    make_task(folder, kept_back=True)
    before = contents(folder)
    assert prove(folder, sandbox) == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert out == (
        "given tests: 3 fail before the change and pass with the good one, twice\n"
        "kept-back tests: 1 fails before the change and passes with the good one, twice\n"
        "the rest of the suite: 3 pass before the change and with the good one\n"
        f"results in {folder}/results/prove/20261206T173005Z\n"
        "PROVEN: the named tests fail before the change and pass with the good one, and nothing else breaks.\n")
    found = proof(folder)
    assert found["proven"] is True and found["reasons"] == []
    assert found["suite"]["given"] == [
        "tests/test_jars.py::test_jars[100-1]", "tests/test_jars.py::test_jars[500-2]",
        "tests/test_jars.py::test_label_is_trimmed"]
    assert found["suite"]["rest"] == [
        "tests/test_jars.py::test_label_plain", "tests/test_slices.py::test_slices",
        "tests/test_slices.py::test_the_commands_variable_is_set"]
    assert found["kept_back"]["given"] == ["tests/test_hidden.py::test_no_jam_needs_no_jar"]
    assert found["where"]["python"] == ".".join(str(part) for part in sys.version_info[:3])
    assert found["where"]["pytest"] == pytest.__version__
    assert len(found["task"]) == 64
    after = contents(folder)
    assert {name: after[name] for name in before} == before
    assert {name.split("/")[0] for name in set(after) - set(before)} == {"results"}
    raw = sorted(os.listdir(folder / "results" / "prove" / "20261206T173005Z"))
    assert raw == ["before-1.txt", "before-2.txt", "good-1.txt", "good-2.txt", "kept-back-before-1.txt",
                   "kept-back-before-2.txt", "kept-back-good-1.txt", "kept-back-good-2.txt", "summary.json"]
    assert "test_hidden" not in (folder / "results/prove/20261206T173005Z/good-1.txt").read_text(encoding="utf-8")


def test_a_task_with_no_kept_back_test_says_so(folder, sandbox, capsys):
    make_task(folder)
    assert prove(folder, sandbox) == 0
    assert "kept-back tests: none in this task\n" in capsys.readouterr().out
    assert proof(folder)["kept_back"] is None


def test_the_tree_is_read_only_to_the_tests_and_the_command_is_the_tasks(folder, tmp_path, monkeypatch):
    from modelbenchtools import sandboxes

    make_task(folder)
    monkeypatch.setattr(sandboxes, "LINUX_SHOWN", ("/usr", os.path.dirname(os.path.realpath(sys.executable))))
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
        sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts=", "-p",
        "exam_recorder", f"--rootdir={tree}", "--continue-on-collection-errors"]
    assert not os.path.exists(tree) and not os.path.exists(scratch)


def test_the_tests_see_a_clean_environment_and_a_place_to_write(folder, sandbox, monkeypatch):
    make_task(folder, tree={"tests/test_place.py": (
        "import os\nimport shutil\nimport tempfile\n\n\ndef test_place(tmp_path):\n"
        "    assert 'SECRET' not in os.environ\n"
        "    assert os.environ['PATH'].split(':')[1:] == ['/usr/bin', '/bin']\n"
        "    assert os.path.realpath(shutil.which('python3')) == os.path.realpath(os.environ['WANTED'])\n"
        "    for place in (str(tmp_path), tempfile.gettempdir(), os.environ['HOME']):\n"
        "        assert place.startswith(os.path.dirname(os.environ['HOME']))\n"
        "        assert not os.getcwd().startswith(os.path.dirname(os.environ['HOME']))\n")})
    set_key(folder, "TEST_COMMAND", f"{COMPILED}WANTED={sys.executable} JAM_LEVEL=2 python3 -m pytest -o addopts=")
    monkeypatch.setenv("SECRET", "1")
    assert prove(folder, sandbox) == 0
    assert "tests/test_place.py::test_place" in proof(folder)["suite"]["rest"]


def test_links_and_modes_in_the_tree_are_kept_and_left_overs_are_not_copied(folder, sandbox):
    make_task(folder, tree={"run-me": "#!/bin/sh\necho ran\n", "__pycache__/x.pyc": "x", "tests/test_modes.py": (
        "import os\nimport subprocess\n\n\ndef test_modes():\n"
        "    assert subprocess.run(['./run-me'], capture_output=True).stdout == b'ran\\n'\n"
        "    assert os.readlink('linked') == 'run-me'\n"
        "    assert not os.path.exists('__pycache__')\n")})
    os.chmod(folder / "tree" / "run-me", 0o755)
    os.symlink("run-me", folder / "tree" / "linked")
    write(folder / "good", {"run-me": "#!/bin/sh\necho ran\n"})
    set_key(folder, "MAY_CHANGE", "jam/spread.py run-me")
    assert prove(folder, sandbox) == 0
    assert "tests/test_modes.py::test_modes" in proof(folder)["suite"]["rest"]


def test_a_good_change_that_breaks_another_test_does_not_prove(folder, sandbox, capsys):
    make_task(folder, good=GOOD.replace("* 10", "* 11"))
    assert prove(folder, sandbox) == 4
    assert capsys.readouterr().out.endswith(
        "NOT PROVEN: tests/test_slices.py::test_slices passed before and does not with the good change (failed).\n")
    assert proof(folder)["proven"] is False


def test_a_file_that_cannot_be_collected_is_said_as_that(folder, sandbox, capsys):
    make_task(folder, tree={"tests/test_new.py": "from jam.spread import jars\n\n\ndef test_new():\n    assert jars(1)\n",
                            "tests/test_lost.py": "import no_such_module\n\n\ndef test_lost():\n    pass\n"})
    set_key(folder, "GIVEN_TESTS", "tests/test_new.py")
    assert prove(folder, sandbox) == 0
    out = capsys.readouterr().out
    assert ("could not be collected before the change: tests/test_lost.py (ModuleNotFoundError: No module named "
            "'no_such_module'), tests/test_new.py (ImportError: cannot import name 'jars' from 'jam.spread'") in out
    assert "could not be collected with the good change: tests/test_lost.py (ModuleNotFoundError" in out
    assert "given tests: 1 fails before the change and passes with the good one, twice\n" in out
    assert proof(folder)["suite"]["given"] == ["tests/test_new.py::test_new"]


def test_a_test_that_passes_once_and_fails_once_is_unsteady_and_left_out(folder, sandbox, capsys):
    make_task(folder, tree={"tests/test_moody.py": (
        "import os\n\n\ndef test_moody():\n    assert int(os.environ['EXAM_STUB_RUN']) % 2\n")})
    assert prove(folder, sandbox) == 0
    assert ("left out of the marks, since they do not pass steadily both before and with the good change: "
            "tests/test_moody.py::test_moody\n") in capsys.readouterr().out
    assert proof(folder)["suite"]["left_out"] == ["tests/test_moody.py::test_moody"]


@pytest.mark.parametrize("mark", ["skip", "xfail"])
def test_a_given_test_that_waits_does_not_count_as_passed(folder, sandbox, capsys, mark):
    waiting = JARS.replace("def test_label_is_trimmed", f"@pytest.mark.{mark}\ndef test_label_is_trimmed")
    make_task(folder, tree={"tests/test_jars.py": waiting})
    set_key(folder, "GIVEN_TESTS", "tests/test_jars.py::test_jars tests/test_jars.py::test_label_is_trimmed")
    set_key(folder, "MAY_CHANGE", "jam/spread.py")
    write(folder / "good", {"jam/spread.py": BEFORE + "\n\ndef jars(grams):\n    return (grams + 299) // 300\n"})
    assert prove(folder, sandbox) == 4
    assert "tests/test_jars.py::test_label_is_trimmed does not fail before the change (skipped)" in capsys.readouterr().out


def test_a_kept_back_test_that_passes_before_the_change_does_not_prove(folder, sandbox, capsys):
    make_task(folder, kept_back=True, hidden=HIDDEN.replace("jars(0)", "slices(0)"))
    assert prove(folder, sandbox) == 4
    assert "NOT PROVEN: kept back: no test in tests/test_hidden.py fails before the change." in capsys.readouterr().out


def test_a_suite_that_hangs_and_one_that_stops_short_prove_nothing(folder, sandbox, capsys):
    make_task(folder, tree={"tests/test_slow.py": "import time\n\n\ndef test_slow():\n    time.sleep(60)\n"})
    set_key(folder, "TIME_LIMIT", "2")
    assert prove(folder, sandbox) == 5
    assert capsys.readouterr().err == (
        "exam: the suite before the change hung (over 2 seconds; see before-1.txt in "
        f"{folder}/results/prove/20261206T173005Z); nothing is proven.\n")
    write(folder / "tree", {"tests/test_slow.py": "import os\n\n\ndef test_slow():\n    os._exit(0)\n"})
    assert prove(folder, sandbox) == 5
    assert capsys.readouterr().err == (
        "exam: the suite before the change did not finish (it stopped with exit 0 before pytest's end; see "
        f"before-1.txt in {folder}/results/prove/20261206T173005Z-2); nothing is proven.\n")


def test_a_pytest_that_refuses_its_command_is_said_as_that(folder, sandbox, capsys):
    make_task(folder)
    set_key(folder, "TEST_COMMAND", "python3 -m pytest --no-such-flag")
    assert prove(folder, sandbox) == 5
    assert "the suite before the change did not finish (it stopped with exit 4 before pytest's end;" in (
        capsys.readouterr().err)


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


def test_a_pytest_that_ends_badly_is_said_as_that(folder, sandbox, capsys):
    make_task(folder, tree={"tests/conftest.py": (
        "import pytest\n\n\ndef pytest_collection_modifyitems():\n    pytest.exit('enough', returncode=7)\n")})
    assert prove(folder, sandbox) == 5
    assert "the suite before the change did not finish (pytest ended with exit 7; see before-1.txt" in (
        capsys.readouterr().err)


def test_a_single_case_kept_back_and_still_in_the_tree_does_not_prove(folder, sandbox, capsys):
    make_task(folder, tree={"tests/test_jars.py": JARS})
    write(folder / "kept-back", {"tests/test_jars.py": JARS})
    set_key(folder, "KEPT_BACK_TESTS", "tests/test_jars.py::test_jars[500-2]")
    assert prove(folder, sandbox) == 4
    assert ("NOT PROVEN: the kept-back tests/test_jars.py::test_jars[500-2] is in the tree, where a maker would see "
            "it.\n") in capsys.readouterr().out
