"""Tier 2: exam on-server, which marks on a server and removes its copy there (PLAN.md, "exam on Linux in
bubblewrap, and marked on a server", step 3), against stand-ins for server-tools' server-copy and server-run and
for the installed release (tests/stubs/server-tools/), which act on a test folder standing for the server."""

import fcntl
import json
import os
import shutil
import subprocess
import sys
import threading

import pytest
from conftest import (
    GREET,
    OWN_TESTS,
    STUBS,
    receive_attempt,
    say_where_compiled_files_are,
    set_setting,
)

from modelbenchtools.cli import main

PYTHON_SAID = ".".join(str(part) for part in sys.version_info[:2])
FOLDER = "/data/work/model-bench-tools"
R = f"{FOLDER}/rounds/x-00a1b2c3"
FAULT = {"number": 1, "replacements": [{"find": "hello, ", "replace": "hi, "}]}
WRONG = {"number": 2, "replacements": [{"find": "not in the program", "replace": "x"}]}
GONE = f"exam: the copy on the server is removed ({R})\n"


def rand():
    return 0xA1B2C3


class Bench:
    def __init__(self, test, home, stub):
        self.test, self.home, self.stub = test, home, stub

    def exam(self, verb, *arguments):
        return main(["on-server", verb, str(self.test), *arguments], home=str(self.home), rand=rand)

    def calls(self):
        """Each call of a server tool: [program, argument, ...], this machine's settings left out."""
        log = self.stub / "calls.log"
        text = log.read_text(encoding="utf-8") if log.exists() else ""
        found = [call.split("\n")[:-1] for call in text.split("--- ")[1:]]
        common = ["--settings", str(self.home / "projects/servers/servers.conf"),
                  "--server", "invented", "--run-as", "miao"]
        assert all(call[1:7] == common for call in found)
        return [[call[0], *call[7:]] for call in found]

    def did(self):
        """The calls in short: about, make, put, run, tidy, get, rm."""
        short = []
        for call in self.calls():
            if call[0] == "server-copy":
                short.append(next(word for word in call if word in ("put", "get", "rm")))
            elif "about" in call:
                short.append("about")
            elif "mkdir" in call:
                short.append("make")
            else:
                short.append("run" if "python3" in call else "tidy")
        return short

    def left(self):
        return sorted(os.listdir(self.stub / ("server" + FOLDER) / "rounds"))

    def records(self):
        folder = self.test / ".on-server"
        return sorted(os.listdir(folder)) if folder.exists() else []

    def steer(self, name, text):
        (self.stub / name).write_text(text, encoding="utf-8")

    def seen(self):
        return json.loads((self.stub / "seen.json").read_text(encoding="utf-8"))

    def results(self, name="A"):
        folder = self.test / "results" / name
        return sorted(os.listdir(folder)) if folder.exists() else []


@pytest.fixture
def bench(set_test, tmp_path, monkeypatch):
    """The invented test in a folder with an awkward name, a stand-in server with the release
    installed, and this machine's settings."""
    awkward = tmp_path / "it's a \"test\" $HOME é"
    shutil.move(str(set_test), str(awkward))
    stub = tmp_path / "stub"
    installed = stub / ("server" + FOLDER)
    (installed / "current").mkdir(parents=True)
    (installed / "rounds").mkdir()
    os.symlink(os.path.join(STUBS, "server-tools", "release-exam"), installed / "current" / "exam")
    os.symlink(os.path.join(STUBS, "bwrap-exam"), stub / "bwrap")
    say_where_compiled_files_are(stub)
    monkeypatch.setenv("ROUND_STUB", str(stub))
    monkeypatch.setenv("PATH", os.path.join(STUBS, "git") + os.pathsep + os.environ["PATH"])
    home = tmp_path / "home"
    home.mkdir()
    (home / ".model-bench-tools.conf").write_text(
        f"SERVER_TOOLS={os.path.join(STUBS, 'server-tools')}\nSERVER=invented\nRUN_AS=miao\n"
        f"PYTHON_SAID={PYTHON_SAID}\n", encoding="utf-8")
    return Bench(awkward, home, stub)


@pytest.fixture
def about(bench):
    """A server that says it is as expected, with nothing started to find out."""
    def say(**changes):
        from modelbenchtools.about import code_sum

        found = {"code": code_sum(), "machine": "invented", "system": "Linux 7 x86_64",
                 "sandbox": "/usr/bin/bwrap", "python": PYTHON_SAID + ".4",
                 "checkers": {"ruff": "0.17.6", "pylint": "3.3.9"}}
        found.update(changes)
        bench.steer("about.json", json.dumps(found))
    return say


def received(bench, tmp_path, letter="A", own=OWN_TESTS):
    receive_attempt(main, bench.test, tmp_path, letter, {"greet": GREET, "test_own.py": own})


def test_run_marks_on_the_server_brings_the_results_home_and_removes_the_copy(bench, tmp_path,
                                                                             capsys):
    received(bench, tmp_path)
    received(bench, tmp_path, "B")
    capsys.readouterr()
    assert bench.exam("run", "A") == 0
    out, err = capsys.readouterr()
    assert out.startswith("marking on the server: Python " + PYTHON_SAID)
    assert "A kept-back tests: 2 passed, 0 failed, 0 errors, 0 skipped, 0 unsteady\n" in out
    assert "A own tests: 3 passed, 0 failed, 1 errors, 0 skipped, 0 unsteady\n" in out
    stamp, = bench.results()
    assert f"A: results in {bench.test}/results/A/{stamp}\n" in out
    assert R not in out.replace(GONE[6:], "")
    assert out.endswith(GONE[6:])
    assert err == ""
    summary = json.loads((bench.test / "results" / "A" / stamp / "summary.json").read_text())
    assert summary["kept-back"]["counts"]["passed"] == 2
    assert summary["where"]["sandbox"].endswith("/bwrap")
    assert sorted(os.listdir(bench.test / "results" / "A" / stamp)) == [
        "kept-back-1.txt", "kept-back-2.txt", "own-1.txt", "own-2.txt", "summary.json"]
    assert bench.left() == [] and bench.records() == []


def test_each_step_on_the_server_is_exactly_this(bench, about, tmp_path):
    from modelbenchtools import onserver

    about()
    received(bench, tmp_path)
    assert bench.exam("run", "A") == 0
    calls = bench.calls()
    exam = f"{FOLDER}/current/exam"
    put, get = calls[2], calls[4]
    assert calls == [
        ["server-run", "--timeout", "120s", "--args", "python3", "-I", exam, "about",
         "--python=/usr/bin/python3", "--tools-folder=/usr/local/lib/code-checkers/bin"],
        ["server-run", "--args", "mkdir", "-m", "700", R, R + "/t"],
        ["server-copy", "put", put[2], R],
        ["server-run", "--args", "sh", "-c", onserver.START, "sh", R, "python3", "-I", exam, "run",
         R + "/test", "A"],
        ["server-copy", "get", R + "/test/results", get[3]],
        ["server-copy", "--who", "model-bench-tools", "rm", R]]
    assert put[2].endswith("/test")
    seen = bench.seen()
    assert seen["mode"] == "0o700"
    assert seen["tmpdir"].endswith(R + "/t")


def test_nothing_but_what_run_needs_is_sent_and_the_servers_python_and_checkers_are_named(
        bench, about, tmp_path):
    about()
    received(bench, tmp_path)
    received(bench, tmp_path, "B")
    (bench.test / "faults").mkdir()
    (bench.test / "faults" / "A.json").write_text(json.dumps({"faults": [FAULT]}))
    (bench.test / "notes.md").write_text("private\n")
    before = {path: path.read_bytes() for path in bench.test.rglob("*")
              if path.is_file() and "results" not in path.parts}
    assert bench.exam("run", "A") == 0
    files = bench.seen()["files"]
    assert sorted(name for name in files if name != "pid") == [
        "test/attempts/A.received.txt", "test/attempts/A/greet", "test/attempts/A/test_own.py",
        "test/exam.conf", "test/kept-back/test_greet.py", "test/stand-ins/mailer"]
    conf = files["test/exam.conf"].splitlines()
    assert "PYTHON=/usr/bin/python3" in conf
    assert "TOOLS_FOLDER=/usr/local/lib/code-checkers/bin" in conf
    assert sys.executable not in files["test/exam.conf"]
    assert str(tmp_path) not in files["test/attempts/A.received.txt"]
    after = {path: path.read_bytes() for path in bench.test.rglob("*")
             if path.is_file() and "results" not in path.parts}
    assert after == before


@pytest.mark.parametrize("verb, letters, more", [
    ("prove", [], ["faults/throwaway.json", "throwaway/greet"]),
    ("faults", ["A"], ["attempts/A.received.txt", "attempts/A/greet", "attempts/A/test_own.py",
                       "faults/A.json"]),
    ("measure", ["A"], ["attempts/A.received.txt", "attempts/A/greet", "attempts/A/test_own.py",
                        "ruff.toml"]),
    ("run", ["A"], ["attempts/A.received.txt", "attempts/A/greet", "attempts/A/test_own.py",
                    "given/test_given.py"])])
def test_each_verb_is_sent_only_its_own_parts(bench, tmp_path, verb, letters, more):
    from modelbenchtools import onserver
    from modelbenchtools.settings import read_settings

    received(bench, tmp_path)
    for name, text in (("faults/A.json", "{}"), ("faults/B.json", "{}"), ("ruff.toml", ""),
                       ("faults/throwaway.json", "{}"), ("given/test_given.py", "")):
        (bench.test / name).parent.mkdir(exist_ok=True)
        (bench.test / name).write_text(text)
    set_setting(bench.test, "GIVEN_SUITE", "given")
    target = tmp_path / "copy"
    onserver.fill(str(target), str(bench.test), verb, letters,
                  read_settings(str(bench.test / "exam.conf")), "/usr/bin/python3", "/usr/c/bin")
    found = sorted(str(path.relative_to(target)) for path in target.rglob("*") if path.is_file())
    assert found == sorted(["exam.conf", "kept-back/test_greet.py", "stand-ins/mailer", *more])
    assert (target / "results").is_dir()


def test_prove_and_faults_bring_their_results_home_and_pass_on_their_exit_codes(bench, tmp_path,
                                                                                capsys):
    received(bench, tmp_path)
    (bench.test / "faults").mkdir()
    (bench.test / "faults" / "throwaway.json").write_text(json.dumps({"faults": [FAULT]}))
    (bench.test / "faults" / "A.json").write_text(json.dumps({"faults": [FAULT, WRONG]}))
    assert bench.exam("prove") == 0
    assert "PROVEN:" in capsys.readouterr().out
    assert len(bench.results("prove")) == 1
    assert bench.exam("faults", "A") == 4
    assert "planted wrongly" in capsys.readouterr().out
    name, = bench.results()
    assert name.startswith("faults-")
    assert bench.left() == [] and bench.records() == []


@pytest.mark.parametrize("changes, words", [
    ({"code": "0" * 64}, "the release of model-bench-tools there is not this checkout's"),
    ({"python": "3.2.1"}, f"its Python is 3.2.1, not {PYTHON_SAID} (PYTHON_SAID)"),
    ({"python": None}, "its Python could not be started inside the sandbox"),
    ({"checkers": {"ruff": "0.1.2"}}, (
        "ruff is 0.1.2, not 0.17.6 (CHECKERS_SAID); pylint is not there, "
        "not 3.3.9 (CHECKERS_SAID)"))])
def test_a_server_that_is_not_as_expected_is_refused_before_anything_is_sent(
        bench, about, tmp_path, capsys, changes, words):
    about(**changes)
    with open(bench.home / ".model-bench-tools.conf", "a", encoding="utf-8") as handle:
        handle.write("CHECKERS_SAID=ruff 0.17.6 pylint 3.3.9\n")
    received(bench, tmp_path)
    assert bench.exam("measure", "A") == 25
    err = capsys.readouterr().err
    assert words in err and err.startswith("exam: the server is not as expected: ")
    assert "Nothing was sent." in err
    assert bench.did() == ["about"]
    assert bench.records() == []


INSTALL = ("have this checkout installed there (server-tools' server-card install --who model-bench-tools "
           "--checkout THIS-CHECKOUT)")


def refused_for_its_release(bench, about, tmp_path, capsys):
    """What is said, between the two sums and "Nothing was sent.", when the server's marking code is another."""
    from modelbenchtools.about import code_sum

    about(code="0123456789abcdef" * 4)
    received(bench, tmp_path)
    capsys.readouterr()
    assert bench.exam("run", "A") == 25
    assert bench.did() == ["about"]
    err = capsys.readouterr().err
    start = ("exam: the server is not as expected: the release of model-bench-tools there is not this "
             f"checkout's (the sum of its marking code is 0123456789ab, this checkout's {code_sum()[:12]}). ")
    end = ". Nothing was sent.\n"
    assert err.startswith(start) and err.endswith(end)
    return err[len(start):-len(end)]


def test_another_release_there_with_nothing_changed_here_says_so_and_names_the_install(
        bench, about, tmp_path, capsys):
    from modelbenchtools.about import CODE, TOP

    assert refused_for_its_release(bench, about, tmp_path, capsys) == (
        f"This checkout has no uncommitted change to its marking files: {INSTALL}")
    assert (bench.stub / "git-call").read_text(encoding="utf-8").split("\n")[:-1] == [
        "--no-optional-locks", "-C", TOP, "status", "--porcelain", "--no-renames", "-z", "--", *CODE]


def test_another_release_there_names_the_marking_files_changed_here_and_not_committed(
        bench, about, tmp_path, capsys):
    bench.steer("git-status", " M modelbenchtools/measure.py\0M  modelbenchtools/toolreports.py\0")
    assert refused_for_its_release(bench, about, tmp_path, capsys) == (
        "This checkout has uncommitted changes to its marking files (modelbenchtools/measure.py, "
        "modelbenchtools/toolreports.py), which may be the cause: finish or undo them, and if it is still "
        f"refused, {INSTALL}")


def test_another_release_there_when_git_cannot_say_what_is_changed_here(bench, about, tmp_path, capsys):
    bench.steer("git-exit", "128")
    assert refused_for_its_release(bench, about, tmp_path, capsys) == (
        f"Whether this checkout has uncommitted changes could not be told (git status failed): {INSTALL}")


def test_a_machine_without_git_is_told_the_same(tmp_path, monkeypatch):
    from modelbenchtools import onserver

    monkeypatch.setenv("PATH", str(tmp_path))
    assert onserver.changed_here() is None


def test_git_is_asked_only_when_the_release_there_is_another(bench, about, tmp_path):
    about(python="3.2.1")
    received(bench, tmp_path)
    assert bench.exam("run", "A") == 25
    assert not (bench.stub / "git-call").exists()


def test_the_checkers_are_minded_only_by_measure(bench, about, tmp_path):
    about(checkers={})
    with open(bench.home / ".model-bench-tools.conf", "a", encoding="utf-8") as handle:
        handle.write("CHECKERS_SAID=ruff 0.17.6\n")
    received(bench, tmp_path)
    bench.steer("exam-exit", "0")
    assert bench.exam("run", "A") == 0


def test_a_release_with_no_about_is_refused_and_the_install_named(bench, tmp_path, capsys):
    received(bench, tmp_path)
    release = bench.stub / ("server" + FOLDER) / "current" / "exam"
    os.remove(release)
    release.write_text("import sys\nsys.exit(2)\n")
    assert bench.exam("run", "A") == 25
    err = capsys.readouterr().err
    assert "server-card install --who model-bench-tools" in err and "Nothing was sent." in err
    assert bench.did() == ["about"]


def test_a_dry_run_asks_the_server_what_it_is_and_sends_nothing(bench, about, tmp_path, capsys):
    about()
    received(bench, tmp_path)
    capsys.readouterr()
    assert bench.exam("run", "A", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "would copy 6 files, " in out and f" bytes, to {R} (mode 700), run exam run A there" in out
    assert out.endswith("nothing was sent (a dry run)\n")
    assert bench.did() == ["about"]
    assert bench.records() == [] and bench.results() == []


def test_a_copy_that_fails_leaves_nothing_on_the_server(bench, about, tmp_path, capsys):
    about()
    received(bench, tmp_path)
    bench.steer("put-exit", "156")
    capsys.readouterr()
    assert bench.exam("run", "A") == 24
    out, err = capsys.readouterr()
    assert "exam: the copy to the server failed (server-copy exit 156): see its message above." in err
    assert out.endswith(GONE[6:])
    assert bench.did() == ["about", "make", "put", "tidy", "rm"]
    assert bench.left() == [] and bench.records() == [] and bench.results() == []


def test_a_connection_lost_during_the_run_is_said_and_the_copy_removed(bench, about, tmp_path,
                                                                     capsys):
    about()
    received(bench, tmp_path)
    bench.steer("exam-exit", "255")
    capsys.readouterr()
    assert bench.exam("run", "A") == 26
    out, err = capsys.readouterr()
    assert "exam: the connection to the server was lost while run was going on there" in err
    assert out.endswith(GONE[6:])
    assert bench.did() == ["about", "make", "put", "run", "tidy", "rm"]
    assert bench.left() == [] and bench.records() == [] and bench.results() == []


def test_an_exam_that_fails_on_the_server_is_said(bench, about, tmp_path, capsys):
    about()
    received(bench, tmp_path)
    bench.steer("exam-exit", "1")
    assert bench.exam("run", "A") == 26
    assert "exam: run did not end properly on the server (exit 1)" in capsys.readouterr().err
    assert bench.left() == [] and bench.records() == []


@pytest.mark.parametrize("name, code", [("SIGINT", 130), ("SIGTERM", 143), ("SIGHUP", 129)])
def test_a_run_that_is_stopped_leaves_nothing_on_the_server(bench, about, tmp_path, capsys, name,
                                                           code):
    about()
    received(bench, tmp_path)
    bench.steer("stop-me", f"{os.getpid()} {name}")
    capsys.readouterr()
    assert bench.exam("run", "A") == code
    out, err = capsys.readouterr()
    assert "exam: stopped; nothing was brought home" in err
    assert out.endswith(GONE[6:])
    assert bench.did() == ["about", "make", "put", "run", "tidy", "rm"]
    assert bench.left() == [] and bench.records() == [] and bench.results() == []


def test_a_run_whose_terminal_closes_leaves_nothing_on_the_server(bench, about, tmp_path, monkeypatch):
    """The terminal is gone before the signal comes, so that not a word can be printed any more."""
    about()
    received(bench, tmp_path)
    bench.steer("stop-me", f"{os.getpid()} SIGHUP")
    ours, terminal = os.openpty()

    def close_it():
        heard = b""
        while b"marking on the server" not in heard:
            heard += os.read(ours, 1000)
        os.close(ours)

    closing = threading.Thread(target=close_it)
    closing.start()
    with open(terminal, "w", encoding="utf-8") as screen:
        monkeypatch.setattr(sys, "stdout", screen)
        monkeypatch.setattr(sys, "stderr", screen)
        assert bench.exam("run", "A") == 129
        monkeypatch.undo()
    closing.join()
    assert bench.did() == ["about", "make", "put", "run", "tidy", "rm"]
    assert bench.left() == [] and bench.records() == []


def test_a_copy_is_removed_too_when_this_machine_fails(bench, about, tmp_path, monkeypatch, capsys):
    from modelbenchtools import onserver

    def full(*_arguments):
        raise OSError(28, "No space left on device", "results")

    about()
    received(bench, tmp_path)
    monkeypatch.setattr(onserver, "bring_in", full)
    assert bench.exam("run", "A") == 24
    assert "exam: this machine failed (results: No space left on device); nothing more was brought home. Run it again once that is mended.\n" in (
        capsys.readouterr().err)
    assert bench.left() == [] and bench.records() == []


def test_a_copy_that_cannot_be_removed_is_said_recorded_and_removed_by_clean(bench, about, tmp_path,
                                                                            capsys):
    about()
    received(bench, tmp_path)
    bench.steer("exam-exit", "0")
    bench.steer("rm-exit", "159")
    assert bench.exam("run", "A") == 27
    err = capsys.readouterr().err
    assert f"exam: THE COPY IS STILL ON THE SERVER, in {R}" in err
    assert "exam on-server clean" in err
    assert bench.left() == ["x-00a1b2c3"] and bench.records() == ["x-00a1b2c3.json"]
    os.remove(bench.stub / "rm-exit")
    assert bench.exam("clean") == 0
    assert f"removed what an earlier run left on the server ({R})" in capsys.readouterr().out
    assert bench.left() == [] and bench.records() == []


def test_the_next_run_removes_what_an_earlier_one_left_before_it_sends_anything(bench, about,
                                                                             tmp_path, capsys):
    about()
    received(bench, tmp_path)
    bench.steer("exam-exit", "0")
    bench.steer("rm-exit", "159")
    assert bench.exam("run", "A") == 27
    os.remove(bench.stub / "rm-exit")
    os.remove(bench.stub / "calls.log")
    capsys.readouterr()
    assert bench.exam("run", "A") == 0
    assert capsys.readouterr().out.startswith("removed what an earlier run left on the server")
    assert bench.did() == ["tidy", "rm", "about", "make", "put", "run", "get", "rm"]


def record(bench, **changes):
    found = {"server": "invented", "copy": R}
    found.update(changes)
    (bench.test / ".on-server").mkdir()
    path = bench.test / ".on-server" / "x-00a1b2c3.json"
    path.write_text(json.dumps(found))
    return path


def test_a_copy_already_gone_is_forgotten(bench, capsys):
    record(bench)
    assert bench.exam("clean") == 0
    assert "nothing of an earlier run is left on the server" in capsys.readouterr().out
    assert bench.records() == [] and bench.did() == ["tidy"]


def test_a_copy_whose_run_is_still_going_is_left_alone(bench, capsys):
    with open(record(bench), encoding="utf-8") as held:  # as the run that wrote it holds it
        fcntl.flock(held, fcntl.LOCK_EX)
        assert bench.exam("clean") == 0
    assert f"another run is still using {R}: left alone" in capsys.readouterr().out
    assert bench.records() == ["x-00a1b2c3.json"] and bench.did() == []


def test_a_copy_left_on_another_server_is_named_and_kept_on_record(bench, capsys):
    record(bench, server="elsewhere")
    assert bench.exam("clean") == 27
    err = capsys.readouterr().err
    assert f"an earlier run left {R} on the server elsewhere, and SERVER is now invented" in err
    assert bench.records() == ["x-00a1b2c3.json"] and bench.did() == []


def test_a_letter_that_fails_its_sums_is_left_out_and_the_others_are_marked(bench, about, tmp_path,
                                                                           capsys):
    about()
    received(bench, tmp_path)
    received(bench, tmp_path, "B")
    os.chmod(bench.test / "attempts" / "B" / "greet", 0o644)
    (bench.test / "attempts" / "B" / "greet").write_text("changed")
    bench.steer("exam-exit", "0")
    assert bench.exam("run", "A", "B") == 3
    assert "exam: B refused: attempts/B/greet no longer matches its sum" in capsys.readouterr().err
    assert not any("/B" in name for name in bench.seen()["files"])
    os.remove(bench.stub / "calls.log")
    assert bench.exam("run", "B") == 3
    assert bench.calls() == []


@pytest.mark.parametrize("arguments, words", [
    (["run"], "run needs a LETTER or more"), (["prove", "A"], "prove takes no LETTER"),
    (["clean", "A"], "clean takes no LETTER"), (["faults", "A"], "faults/A.json"),
    (["prove"], "throwaway.json")])
def test_what_is_wrong_here_is_said_before_the_server_is_asked_anything(bench, tmp_path, capsys,
                                                                       arguments, words):
    received(bench, tmp_path)
    assert bench.exam(*arguments) == 2
    assert words in capsys.readouterr().err
    assert bench.calls() == []


def test_server_tools_not_there_and_a_server_not_reached_or_refused(bench, tmp_path, capsys):
    received(bench, tmp_path)
    bench.steer("server-run-fails", "1")
    assert bench.exam("run", "A") == 23
    assert "exam: the server cannot be reached" in capsys.readouterr().err
    bench.steer("server-run-exit", "122")
    assert bench.exam("run", "A") == 22
    assert "exam: server-tools refused the server or its settings (server-run exit 122)" in (
        capsys.readouterr().err)
    with open(bench.home / ".model-bench-tools.conf", encoding="utf-8") as handle:
        text = handle.read()
    (bench.home / ".model-bench-tools.conf").write_text(
        text.replace(os.path.join(STUBS, "server-tools"), "/nowhere"), encoding="utf-8")
    assert bench.exam("run", "A") == 20
    assert "server-tools' server-run is not in /nowhere" in capsys.readouterr().err


def test_results_that_are_there_already_are_never_written_over(tmp_path):
    from modelbenchtools import onserver

    came, test = tmp_path / "came", tmp_path / "test"
    for top, text in ((came, "new"), (test / "results", "old")):
        (top / "A" / "20261224T080000Z").mkdir(parents=True)
        (top / "A" / "20261224T080000Z" / "summary.json").write_text(text)
    assert onserver.bring_in(str(came), str(test)) == [
        os.path.join("results", "A", "20261224T080000Z-2")]
    assert (test / "results/A/20261224T080000Z/summary.json").read_text() == "old"
    assert (test / "results/A/20261224T080000Z-2/summary.json").read_text() == "new"


def test_tidying_stops_a_run_still_going_there_and_opens_folders_it_closed(tmp_path):
    from modelbenchtools import onserver

    copy = tmp_path / "a copy $HOME"
    closed = copy / "t" / "closed"
    closed.mkdir(parents=True)
    os.chmod(closed, 0o000)
    going = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", str(copy)])
    (copy / "pid").write_text(f"{going.pid}\n")
    # Its end is taken note of here at once, as it is on a server: until then it is still there for TIDY, which waits up to 5 seconds.
    threading.Thread(target=going.wait).start()
    done = subprocess.run(["sh", "-c", onserver.TIDY, "sh", str(copy)], check=False)
    assert done.returncode == 0
    assert going.wait(timeout=5) == -15
    assert os.listdir(closed) == []
    shutil.rmtree(copy)
    assert subprocess.run(["sh", "-c", onserver.TIDY, "sh", str(copy)], check=False).returncode == 3


def test_tidying_never_stops_a_process_that_is_not_the_runs_own(tmp_path):
    from modelbenchtools import onserver

    other = subprocess.Popen(["/bin/sleep", "30"])
    try:
        (tmp_path / "pid").write_text(f"{other.pid}\n")
        subprocess.run(["sh", "-c", onserver.TIDY, "sh", str(tmp_path)], check=True)
        assert other.poll() is None
    finally:
        other.kill()
        other.wait()


def test_every_program_on_server_starts_here_is_server_tools_and_no_connection_is_opened(
        bench, about, tmp_path, monkeypatch):
    import socket

    about()
    received(bench, tmp_path)
    bench.steer("exam-exit", "0")
    started = []
    real_popen = subprocess.Popen

    def recording_popen(command, *arguments, **keywords):
        started.append(command[0])
        return real_popen(command, *arguments, **keywords)

    def refuse(*_arguments, **_keywords):
        raise AssertionError("exam tried to open a socket")

    monkeypatch.setattr(subprocess, "Popen", recording_popen)
    monkeypatch.setattr(socket, "socket", refuse)
    assert bench.exam("run", "A") == 0
    tools = os.path.join(STUBS, "server-tools")
    assert {os.path.dirname(name) for name in started} == {tools}
    assert {os.path.basename(name) for name in started} == {"server-run", "server-copy"}


def test_shortened_flags_are_refused(bench, tmp_path, capsys):
    received(bench, tmp_path)
    assert bench.exam("run", "A", "--dry") == 2
    assert bench.calls() == []



def test_a_settings_file_that_is_wrong_is_said_before_the_server_is_asked(bench, tmp_path, capsys):
    received(bench, tmp_path)
    settings = tmp_path / "other settings.conf"
    settings.write_text(f"SERVER_TOOLS={os.path.join(STUBS, 'server-tools')}\nCHECKERS_SAID=ruff\n")
    assert bench.exam("run", "A", "--settings", str(settings)) == 2
    assert "CHECKERS_SAID is 'ruff': give each checker and its version" in capsys.readouterr().err
    assert bench.calls() == []


def test_with_no_server_and_no_account_named_server_tools_own_choice_is_left_to_it(bench, about, tmp_path):
    about()
    received(bench, tmp_path)
    settings = tmp_path / "plain.conf"
    settings.write_text(f"SERVER_TOOLS={os.path.join(STUBS, 'server-tools')}\nPYTHON_SAID={PYTHON_SAID}\n")
    assert bench.exam("run", "A", "--dry-run", "--settings", str(settings)) == 0
    text = (bench.stub / "calls.log").read_text(encoding="utf-8")
    assert "--server\n" not in text and "--run-as\n" not in text


def test_a_folder_that_cannot_be_made_there_is_said_and_nothing_is_sent(bench, about, tmp_path, capsys):
    about()
    received(bench, tmp_path)
    shutil.rmtree(bench.stub / ("server" + FOLDER) / "rounds")
    capsys.readouterr()
    assert bench.exam("run", "A") == 24
    assert f"exam: the folder {R} could not be made on the server (exit 1)" in capsys.readouterr().err
    assert bench.did() == ["about", "make", "tidy"]
    assert bench.records() == []


def test_a_stop_before_anything_is_sent_ends_at_once(bench, tmp_path, monkeypatch, capsys):
    from modelbenchtools import onserver

    received(bench, tmp_path)
    monkeypatch.setattr(onserver._Server, "check", lambda *_: os.kill(os.getpid(), 2))
    assert bench.exam("run", "A") == 130
    assert "exam: stopped; anything left on the server is on record" in capsys.readouterr().err
    assert bench.calls() == [] and bench.records() == []


def test_a_removal_that_fails_is_tried_once_more_after_tidying(bench, about, tmp_path, monkeypatch):
    from modelbenchtools import onserver

    about()
    received(bench, tmp_path)
    bench.steer("exam-exit", "0")
    remove, tries = onserver._Server.remove, []

    def fail_once(server, copy):
        tries.append(copy)
        return 159 if len(tries) == 1 else remove(server, copy)

    monkeypatch.setattr(onserver._Server, "remove", fail_once)
    assert bench.exam("run", "A") == 0
    assert tries == [R, R]
    assert bench.did()[-2:] == ["tidy", "rm"]
    assert bench.left() == []


def test_what_an_earlier_run_left_and_cannot_be_removed_stops_the_next(bench, about, tmp_path, capsys):
    about()
    received(bench, tmp_path)
    (bench.stub / ("server" + R)).mkdir()
    record(bench)
    bench.steer("rm-exit", "159")
    assert bench.exam("run", "A") == 27
    assert f"exam: THE COPY IS STILL ON THE SERVER, in {R}" in capsys.readouterr().err
    assert "about" not in bench.did()
    assert bench.records() == ["x-00a1b2c3.json"]


HOME_ALREADY = "exam: stopped; the results were home already, so there is nothing to mark again\n"


def test_asked_to_end_as_the_results_come_home_it_says_that_they_are(bench, about, tmp_path, monkeypatch, capsys):
    from modelbenchtools import onserver

    real = onserver.bring_in

    def asked_meanwhile(*arguments):
        os.kill(os.getpid(), 2)
        return real(*arguments)

    about()
    received(bench, tmp_path)
    monkeypatch.setattr(onserver, "bring_in", asked_meanwhile)
    capsys.readouterr()
    assert bench.exam("run", "A") == 130
    out, err = capsys.readouterr()
    assert err == HOME_ALREADY and out.endswith(GONE[6:])
    assert len(bench.results()) == 1
    assert bench.left() == [] and bench.records() == []


def test_asked_to_end_as_the_copy_is_removed_it_says_the_same(bench, about, tmp_path, monkeypatch, capsys):
    from modelbenchtools import onserver

    real = onserver._Server.remove

    def asked_meanwhile(*arguments):
        os.kill(os.getpid(), 15)
        return real(*arguments)

    about()
    received(bench, tmp_path)
    monkeypatch.setattr(onserver._Server, "remove", asked_meanwhile)
    capsys.readouterr()
    assert bench.exam("run", "A") == 143
    out, err = capsys.readouterr()
    assert err == HOME_ALREADY and out.endswith(GONE[6:])
    assert bench.left() == [] and bench.records() == [] and len(bench.results()) == 1


class Closes:
    """A standard output that takes so many lines and then no more."""

    def __init__(self, lines, error):
        self.left, self.error, self.said = lines, error, ""

    def write(self, text):
        if self.left <= 0:
            raise self.error
        self.said += text
        self.left -= text.count("\n")
        return len(text)

    def flush(self):
        pass


@pytest.mark.parametrize("error", [BrokenPipeError(32, "Broken pipe"), OSError(28, "No space left on device")])
def test_an_output_that_takes_no_more_leaves_no_copy_and_no_traceback(bench, about, tmp_path, monkeypatch, capsys, error):
    about()
    received(bench, tmp_path)
    capsys.readouterr()
    monkeypatch.setattr(sys, "stdout", Closes(2, error))
    assert bench.exam("run", "A") == 24
    err = capsys.readouterr().err
    assert err == (f"exam: this machine failed (its output: {error.strerror}); nothing more was brought home. Run it again once that is mended.\n"
                   f"exam: {GONE[6:]}")
    assert bench.left() == [] and bench.records() == []


def test_run_is_sent_the_names_of_the_proven_tests_and_nothing_else_of_the_proof(bench, tmp_path, capsys):
    (bench.test / "faults").mkdir()
    (bench.test / "faults" / "throwaway.json").write_text('{"faults": []}')
    assert bench.exam("prove") == 0
    received(bench, tmp_path)
    capsys.readouterr()
    assert bench.exam("run", "A") == 0
    proofs = [name for name in bench.seen()["files"] if name.startswith("test/results/")]
    stamp, = bench.results("prove")
    assert proofs == [f"test/results/prove/{stamp}/kept-back-tests.json"]
    assert json.loads(bench.seen()["files"][proofs[0]])["tests"] == [
        "test_greet.Greet.test_greets_by_name", "test_greet.Greet.test_greets_the_world_by_default"]
    assert bench.results("prove") == [stamp] and len(bench.results()) == 1


def test_a_run_that_left_a_scratch_folder_there_still_brings_its_results_home(bench, about, tmp_path, capsys):
    about()
    received(bench, tmp_path)
    bench.steer("exam-exit", "7")
    assert bench.exam("run", "A") == 7
    assert "did not end properly" not in capsys.readouterr().err
    assert bench.left() == [] and bench.records() == []


# --- Request 147, second piece ------------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_named_settings_file_that_is_not_there_is_refused_and_the_server_not_asked(bench, tmp_path, capsys):
    received(bench, tmp_path)
    assert bench.exam("run", "A", "--settings", str(tmp_path / "nign.conf")) == 2
    assert f"no settings file at {tmp_path / 'nign.conf'}" in capsys.readouterr().err
    assert bench.calls() == []
