"""Tier 2: exam on-server for a task on a tree (PLAN.md, "exam for a task on a tree, with pytest", step 3; CLAUDE.md, rule L1),
against the stand-ins of test_on_server.py and, in pytest's place, tests/stubs/pytest-said."""

import json
import os
import shutil
import subprocess

import pytest
from conftest import STUBS, fixed_now, make_arrival
from tasks import SAID_GOOD, make_said, make_task, set_key, write
from test_on_server import FOLDER, GONE, Bench, R

from modelbenchtools.cli import main

PROOF = "results/prove/20261206T173005Z"


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """A task in a folder with an awkward name, a stand-in server with the release installed, this machine's settings."""
    stub = tmp_path / "stub"
    installed = stub / ("server" + FOLDER)
    (installed / "current").mkdir(parents=True)
    (installed / "rounds").mkdir()
    os.symlink(os.path.join(STUBS, "server-tools", "release-exam"), installed / "current" / "exam")
    os.symlink(os.path.join(STUBS, "bwrap-exam"), stub / "bwrap")
    shutil.copy(os.path.join(STUBS, "pytest-said"), stub / "python3")
    monkeypatch.setenv("ROUND_STUB", str(stub))
    home = tmp_path / "home"
    home.mkdir()
    (home / ".model-bench-tools.conf").write_text(
        f"SERVER_TOOLS={os.path.join(STUBS, 'server-tools')}\nSERVER=invented\nRUN_AS=miao\nPYTHON_SAID=3.14\n"
        f"SERVER_PYTHON={os.path.realpath(stub)}/python3\n", encoding="utf-8")
    folder = make_said(tmp_path / "it's a \"task\" $HOME é", kept_back=True)
    made = Bench(folder, home, stub)
    say(made)
    return made


def say(bench, **changes):
    """What the server says it is: as expected, but for changes."""
    from modelbenchtools import about

    found = {"code": "0" * 64, "task_code": about.code_sum(names=about.TASK_CODE), "machine": "invented",
             "system": "Linux 7 x86_64", "sandbox": "/usr/bin/bwrap", "python": "3.14.4", "checkers": {}}
    found.update(changes)
    bench.steer("about.json", json.dumps({key: value for key, value in found.items() if value is not None}))


def received(bench, tmp_path, letter="A", text=SAID_GOOD):
    arrival = tmp_path / ("arrived-" + letter)
    sums = make_arrival(arrival, {f"{letter}/jam/spread.py": text})
    assert main(["receive", str(bench.test), letter, "--from", str(arrival), "--sums", str(sums)], now=fixed_now) == 0


def proven(bench, capsys):
    """Proven here, with this machine's stand-in: quicker than on the stand-in server."""
    link = bench.stub / "sandbox-exec"
    os.symlink(os.path.join(STUBS, "sandbox-exec"), link)
    assert main(["prove", str(bench.test)], now=fixed_now, sandbox_exec=str(link)) == 0
    capsys.readouterr()


def test_a_task_is_proven_there_and_an_answer_marked_against_that_proof(bench, tmp_path, capsys):
    assert bench.exam("prove") == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert out.startswith("marking on the server: Python 3.14.4, Linux 7 x86_64\ngiven tests: 3 fail before")
    assert "\nPROVEN: " in out and out.endswith(GONE[6:])
    stamp, = bench.results("prove")
    assert f"results in {bench.test}/results/prove/{stamp}\n" in out
    received(bench, tmp_path)
    capsys.readouterr()
    assert bench.exam("run", "A") == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert "A given tests: 3 of 3 pass\n" in out and "A kept-back tests: 2 of 2 pass\n" in out
    assert R not in out.replace(GONE[6:], "") and out.endswith(GONE[6:])
    marked, = bench.results()
    summary = json.loads((bench.test / "results" / "A" / marked / "summary.json").read_text(encoding="utf-8"))
    assert summary["passes"] is True and summary["proof"] == f"results/prove/{stamp}"
    assert summary["where"]["sandbox"].endswith("/bwrap")
    assert bench.results("prove") == [stamp]
    assert bench.left() == [] and bench.records() == []


def test_run_sends_the_task_its_proof_and_the_answer_and_nothing_else(bench, tmp_path, capsys):
    received(bench, tmp_path)
    received(bench, tmp_path, "B")
    write(bench.test, {"notes.md": "private\n", "results/B/x/summary.json": "{}", "tree/__pycache__/a.pyc": "x",
                       "tree/.venv/lib.py": "x"})
    proven(bench, capsys)
    assert bench.exam("run", "A") == 0
    seen = bench.seen()
    files = seen["files"]
    assert sorted(name for name in files if name != "pid") == [
        "test/attempts/A.received.txt", "test/attempts/A/jam/spread.py", "test/good/jam/spread.py",
        "test/kept-back/tests/test_hidden.py", f"test/{PROOF}/summary.json", "test/task.conf", "test/tree/jam/__init__.py",
        "test/tree/jam/spread.py", "test/tree/tests/test_jars.py", "test/tree/tests/test_slices.py"]
    assert seen["mode"] == "0o700" and seen["tmpdir"].endswith(R + "/t")
    conf = files["test/task.conf"].splitlines()
    assert f"PYTHON={os.path.realpath(bench.stub)}/python3" in conf
    assert "TOOLS_FOLDER=/usr/local/lib/code-checkers/bin" in conf
    assert str(tmp_path) not in files["test/attempts/A.received.txt"]
    assert bench.did() == ["about", "make", "put", "run", "get", "rm"]
    assert next(call for call in bench.calls() if R + "/test" in call)[-3:] == ["run", R + "/test", "A"]


def test_prove_sends_no_answer_and_no_result(bench, tmp_path, capsys):
    received(bench, tmp_path)
    proven(bench, capsys)
    assert bench.exam("prove") == 0
    parts = {name.split("/")[1] for name in bench.seen()["files"] if name != "pid"}
    assert parts == {"good", "kept-back", "task.conf", "tree"}


def test_the_trees_links_and_modes_go_with_it(bench, tmp_path):
    from modelbenchtools.task import read_task, task_sum
    from modelbenchtools.taskserver import fill_task

    write(bench.test, {"tree/run-me": "#!/bin/sh\n", "tree/tests/data/.hidden": "x"})
    os.chmod(bench.test / "tree" / "run-me", 0o755)
    os.symlink("run-me", bench.test / "tree" / "linked")
    os.symlink("tests", bench.test / "tree" / "more-tests")
    task = read_task(str(bench.test))
    fill_task(str(tmp_path / "copy"), task, "prove", [], "/usr/bin/python3", "/usr/bin")
    assert os.readlink(tmp_path / "copy" / "tree" / "linked") == "run-me"
    assert os.readlink(tmp_path / "copy" / "tree" / "more-tests") == "tests"
    assert os.access(tmp_path / "copy" / "tree" / "run-me", os.X_OK)
    assert task_sum(read_task(str(tmp_path / "copy"))) == task_sum(task)


def test_an_answer_with_no_proof_or_that_is_not_as_received_is_never_sent(bench, tmp_path, capsys):
    received(bench, tmp_path)
    capsys.readouterr()
    assert bench.exam("run", "A") == 2
    assert "exam: no proof of this task as it is now: run exam prove first" in capsys.readouterr().err
    proven(bench, capsys)
    os.chmod(bench.test / "attempts" / "A" / "jam" / "spread.py", 0o644)
    write(bench.test / "attempts" / "A", {"jam/spread.py": "changed\n"})
    assert bench.exam("run", "A") == 3
    assert "exam: A refused: attempts/A/jam/spread.py no longer matches its sum\n" in capsys.readouterr().err
    assert bench.calls() == []


def test_a_letter_with_a_file_that_may_not_change_is_left_out_and_the_others_marked(bench, tmp_path, capsys):
    arrival = tmp_path / "arrived"
    sums = make_arrival(arrival, {"A/jam/spread.py": SAID_GOOD, "A/jam/extra.py": ""})
    assert main(["receive", str(bench.test), "A", "--from", str(arrival), "--sums", str(sums)], now=fixed_now) == 0
    received(bench, tmp_path, "B")
    set_key(bench.test, "MAY_CHANGE", "jam/spread.py")
    proven(bench, capsys)
    assert bench.exam("run", "A", "B") == 3
    out, err = capsys.readouterr()
    assert "exam: A refused: attempts/A/jam/extra.py is not a file an answer may change (MAY_CHANGE)\n" in err
    assert "B given tests: 3 of 3 pass\n" in out
    assert not [name for name in bench.seen()["files"] if name.startswith("test/attempts/A")]


@pytest.mark.parametrize("verb", ["faults", "measure"])
def test_the_verbs_that_do_not_take_a_task_say_so_before_the_server_is_asked(bench, capsys, verb):
    assert bench.exam(verb, "A") == 2
    assert capsys.readouterr().err == (
        f"exam: {verb} does not take a task on a tree (a folder with a task.conf); prove, receive and run do.\n")
    assert bench.calls() == []


@pytest.mark.parametrize("there, words", [
    ("0123456789abcdef" * 4, "is 0123456789ab, this checkout's "),
    (None, "is not known there: it is from before tasks on a tree, this checkout's ")])
def test_a_release_that_would_mark_a_task_otherwise_is_refused(bench, capsys, there, words):
    say(bench, task_code=there)
    assert bench.exam("prove") == 25
    err = capsys.readouterr().err
    assert "the release of model-bench-tools there is not this checkout's (the sum of its marking code " + words in err
    assert bench.did() == ["about"]


def test_a_dry_run_sends_nothing(bench, capsys):
    assert bench.exam("prove", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "would copy 7 files, " in out and "nothing was sent (a dry run)" in out
    assert bench.did() == ["about"]


@pytest.mark.parametrize("name, value, code", [("exam-exit", "1", 26), ("exam-exit", "7", 26),
                                               ("stop-me", "{pid} SIGTERM", 143),
                                               ("get-exit", "157", 24)])
def test_whatever_happens_the_copy_is_removed(bench, capsys, name, value, code):
    bench.steer(name, value.format(pid=os.getpid()))
    assert bench.exam("prove") == code
    assert capsys.readouterr().out.endswith(GONE[6:])
    assert bench.left() == [] and bench.records() == [] and bench.results("prove") == []


def test_every_program_started_here_is_server_tools(bench, monkeypatch):
    started = []
    real = subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda command, *a, **k: started.append(command[0]) or real(command, *a, **k))
    assert bench.exam("prove") == 0
    assert {os.path.dirname(program) for program in started} == {os.path.join(STUBS, "server-tools")}


def test_a_folder_of_the_other_kind_minds_only_its_own_code(tmp_path, bench):
    """An installed release that marks programs alike is not refused for what it does not know of tasks, nor the
    other way about: bench's server says another code for programs all along."""
    from modelbenchtools import about

    assert not set(about.TASK_CODE) >= set(about.CODE)
    assert about.code_sum() != about.code_sum(names=about.TASK_CODE)
    assert bench.exam("prove") == 0


def test_the_sum_for_tasks_covers_every_module_a_tasks_mark_goes_through():
    """Each module of exam that task marking imports, but those that only say, read the command or reach a server."""
    from modelbenchtools import about

    folder = os.path.join(about.TOP, "modelbenchtools")
    seen, waiting = set(), ["taskmark"]
    while waiting:
        name = waiting.pop()
        if name in seen:
            continue
        seen.add(name)
        with open(os.path.join(folder, name + ".py"), encoding="utf-8") as handle:
            waiting += [line.split()[1].split(".")[1] for line in handle
                        if line.startswith("from modelbenchtools.")]
    assert {f"modelbenchtools/{name}.py" for name in seen | {"exam_recorder"}} <= set(about.TASK_CODE)


def test_a_real_task_folder_is_told_apart_from_a_programs(tmp_path, bench, capsys):
    folder = make_task(tmp_path / "both")
    (folder / "exam.conf").write_text("", encoding="utf-8")
    other = Bench(folder, bench.home, bench.stub)
    assert other.exam("prove") == 2
    assert "holds both an exam.conf and a task.conf" in capsys.readouterr().err


def test_run_minds_the_version_of_the_linter_the_task_names_and_no_other(bench, tmp_path, capsys):
    from modelbenchtools import about

    assert "modelbenchtools/taskform.py" in about.TASK_CODE
    received(bench, tmp_path)
    proven(bench, capsys)
    with open(bench.test / "task.conf", "a", encoding="utf-8") as handle:
        handle.write("LINT_COMMAND=ruff check --output-format concise\n")
    with open(bench.home / ".model-bench-tools.conf", "a", encoding="utf-8") as handle:
        handle.write("CHECKERS_SAID=ruff 0.17.6 pylint 3.3.9\n")
    say(bench, checkers={"ruff": "0.1.2"})
    assert bench.exam("run", "A") == 25
    assert "expected: ruff is 0.1.2, not 0.17.6 (CHECKERS_SAID). Nothing was sent." in capsys.readouterr().err
    assert bench.exam("prove", "--dry-run") == 0


def test_an_answers_summary_names_its_folder_from_the_tests_and_nothing_of_the_servers(bench, tmp_path, capsys):
    received(bench, tmp_path)
    proven(bench, capsys)
    assert bench.exam("run", "A") == 0
    text = (bench.test / "results" / "A" / bench.results()[0] / "summary.json").read_text(encoding="utf-8")
    assert json.loads(text)["attempt"] == "attempts/A"
    assert R not in text


def test_exam_there_is_told_which_folder_is_the_rounds_own(bench, tmp_path, capsys):
    received(bench, tmp_path)
    proven(bench, capsys)
    assert bench.exam("prove") == 0
    assert (bench.seen()["round"] or "").endswith(R)


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_an_answer_the_server_cannot_mark_is_not_marked_and_what_was_printed_comes_home(bench, tmp_path, capsys):
    only_there = 'case "$TMPDIR" in */rounds/x-*) exit 3;; esac\n'
    write(bench.test, {"good/jam/spread.py": SAID_GOOD + only_there})
    proven(bench, capsys)
    received(bench, tmp_path, text="exit 3\n")
    capsys.readouterr()
    assert bench.exam("run", "A") == 6
    out, err = capsys.readouterr()
    assert err.startswith("exam: A is not marked: the suite did not finish (it stopped with exit 3 ") and R not in err
    marked, = bench.results()
    assert sorted(os.listdir(bench.test / "results" / "A" / marked)) == ["good-suite.txt", "suite-1-again.txt", "suite-1.txt"]
    assert out.endswith(GONE[6:]) and bench.left() == [] and bench.records() == []
