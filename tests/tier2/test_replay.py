"""Tier 2: replay's folder, checks and dry run (PLAN.md, "replay", step 1), against stand-ins for lmt-code, Claude Code, git,
server-tools and the release on the server."""

import hashlib
import json
import os
import shlex
import socket
import subprocess
import sys

import pytest
from replays import CLAUDE, LMT_CODE, TOP, make_bench, prove, write_conf
from tasks import set_key, write


@pytest.fixture
def bench(tmp_path, monkeypatch):
    return make_bench(tmp_path, monkeypatch)


def refused(bench, capsys, code, *arguments):
    assert bench.dry(*arguments) == code
    _out, err = capsys.readouterr()
    assert err.startswith("replay: ") and err.count("\n") == 1
    assert not bench.work.exists()
    return err[len("replay: "):-1]


def snapshot(folder):
    return {path.relative_to(folder): path.read_bytes() for path in sorted(folder.rglob("*")) if path.is_file()}


def test_a_dry_run_says_what_there_is_to_do(bench, capsys):
    from modelbenchtools import about, replayserver

    assert bench.dry() == 0
    out, err = capsys.readouterr()
    assert err == ""
    ours = about.code_sum(names=replayserver.CODE)[:12]
    assert out.startswith(
        "marking on the server: Python 3.14.4, Linux 7 x86_64\n"
        "2 tasks, each proven: jam-jars, jam-lids\n"
        "2 makers, one after the other: flash (coder on flash-svc, at most 9m a job), small (claude, claude-invented-1 at medium "
        "effort, at most USD 0.50 a call)\n"
        "at most 2 mends: at most 12 answers, each marked on the server\n"
        "Claude: at most 6 calls, USD 3.00 if each spent its whole cap; the ceiling is USD 5.00\n"
        "the card: the ceiling is 3600 seconds\n"
        "flash: the answers of a round are asked for together, at most 2 jobs at once in the card's queue, each of at most 9m\n"
        f"releases: this checkout {ours}, in-house-tools f0968251aa00, Claude Code 2.1.332 (Claude Code)\n"
        "done already: nothing\n")
    assert out.endswith("the same for 1 more task: jam-lids\nnothing was asked, sent or written (a dry run)\n")


def shown_commands(out):
    """{maker: [each line shown for it]} from a dry run."""
    found, maker = {}, None
    for line in out.split("COPY stands for", 1)[1].splitlines()[1:]:
        if line.endswith(":") and not line.startswith(" "):
            maker = found.setdefault(line[:-1], [])
        elif line.startswith("  "):
            maker.append(line[2:])
    return found


def test_a_dry_run_shows_the_coders_commands_in_full(bench, capsys):
    assert bench.dry() == 0
    lines = shown_commands(capsys.readouterr().out)["flash"]
    task, work = bench.folder / "tasks" / "jam-jars", bench.work
    common = ["--file", "A file of the repository=tests/test_jars.py", "--file",
              "A file of the repository=jam/__init__.py", "--change", "jam/spread.py", "--who", "jam-bench",
              "--service", "flash-svc", "--limit", "9m", "--settings", f"{bench.home}/projects/servers/servers.conf",
              "--server", "invented", "--profiles", f"{bench.home}/profiles.conf", "--out", f"{work}/answers/flash/jam-jars"]
    exam = os.path.join(TOP, "exam")
    marking = f"{work}/marking/jam-jars"
    commands = {line.partition(": ")[0]: shlex.split(line.partition(": ")[2]) for line in lines}
    assert list(commands) == ["ask, in COPY", "take in", "mark", "mend 1, in COPY"]
    assert commands["ask, in COPY"] == [LMT_CODE, "write", "--task", f"{task}/task.md", *common]
    assert commands["take in"] == [exam, "receive", marking, "A", "--from", f"{work}/arrived/jam-jars", "--sums",
                                   f"{work}/arrived/jam-jars/A.sums"]
    assert commands["mark"] == [exam, "on-server", "run", marking, "A", "--settings", f"{bench.home}/.model-bench-tools.conf"]
    assert commands["mend 1, in COPY"] == [LMT_CODE, "mend", "--task", f"{task}/task.md", *common, "--faults",
                                           f"{work}/faults/flash/jam-jars-1.md"]


def test_a_coders_sampling_is_sent_with_every_question(bench, capsys):
    write_conf(bench.folder, SAMPLING_flash="temperature=0.6 top_p=0.9")
    assert bench.dry() == 0
    out = capsys.readouterr().out
    assert out.count("--sampling temperature=0.6 --sampling top_p=0.9") == 2


def test_a_dry_run_shows_the_claudes_command_with_the_limits_that_hold_it(bench, capsys):
    write(bench.folder, {"tasks/jam-jars/tree/CLAUDE.md": "# Jam\n"})
    prove(bench.folder / "tasks" / "jam-jars")
    assert bench.dry() == 0
    lines = shown_commands(capsys.readouterr().out)["small"]
    command = shlex.split(next(line for line in lines if line.startswith("ask, in COPY: ")).partition(": ")[2])
    assert command == [
        CLAUDE, "-p", "--model", "claude-invented-1", "--effort", "medium", "--restricted", "--strict-mcp-config",
        "--disable-slash-commands", "--no-chrome", "--permission-prompts", "none", "--permission-mode", "acceptEdits",
        "--tools", "Read,Edit,Write,Glob,Grep", "--append-system-prompt", "(the tree's own CLAUDE.md, in full)",
        "--output-format", "stream-json", "--verbose", "--no-session-persistence", "--max-budget-usd", "0.50"]
    assert "on its standard input: wrapper.md, the task's task.md, and the list in shown" in lines
    assert next(line for line in lines if line.startswith("mark: ")).split(" D ")[1:]
    mend = next(line for line in lines if line.startswith("mend 1, in COPY with its own last answer: "))
    assert mend.partition(": ")[2] == next(line for line in lines if line.startswith("ask")).partition(": ")[2]
    assert f"on its standard input: the same, then {bench.work}/faults/small/jam-jars-1.md" in lines


def test_a_tree_with_no_claude_md_adds_nothing_to_the_system_prompt(bench, capsys):
    assert bench.dry() == 0
    assert "--append-system-prompt" not in capsys.readouterr().out


def test_with_no_mends_none_is_shown_and_mend_md_is_not_needed(bench, capsys):
    write_conf(bench.folder, MENDS="0")
    os.remove(bench.folder / "mend.md")
    assert bench.dry() == 0
    out = capsys.readouterr().out
    assert "\nno mends: at most 4 answers, each marked on the server\n" in out and "mend 1" not in out


def test_a_replay_of_coders_alone_starts_no_claude_and_needs_no_wrapper(bench, capsys):
    none = {f"{key}_small": None for key in ("KIND", "MODEL", "EFFORT", "CALL_USD")}
    write_conf(bench.folder, MAKERS="flash", USD_CEILING=None, CLAUDE=None, **none)
    os.remove(bench.folder / "wrapper.md")
    assert bench.dry() == 0
    out = capsys.readouterr().out
    assert "Claude" not in out and "\n1 maker: flash " in out


def test_a_replay_of_claudes_alone_asks_nothing_of_the_card_or_in_house_tools(bench, capsys):
    none = {f"{key}_flash": None for key in ("KIND", "SERVICE", "LIMIT")}
    write_conf(bench.folder, MAKERS="small", LMT_CODE=None, LMT_PROFILES=None, CARD_SECONDS_CEILING=None, **none)
    set_key(bench.folder / "tasks" / "jam-jars", "MAY_CHANGE", "jam/spread.py jam/extra.py")
    prove(bench.folder / "tasks" / "jam-jars")
    assert bench.dry() == 0
    out = capsys.readouterr().out
    assert "the card" not in out and "in-house-tools" not in out
    assert [call[0] for call in bench.calls()] == ["server-run"]


def test_only_and_tasks_choose_some_and_keep_the_order(bench, capsys):
    assert bench.dry("--only", "small", "--tasks", "jam-lids") == 0
    out = capsys.readouterr().out
    assert "\n1 task, proven: jam-lids\n1 maker: small (claude, " in out and "at most 3 answers" in out
    assert "more task" not in out and " D --settings " in out
    assert bench.dry("--tasks", "jam-lids", "jam-jars", "--only", "small", "flash") == 0
    assert "\n2 tasks, each proven: jam-jars, jam-lids\n2 makers, one after the other: flash " in capsys.readouterr().out


def test_only_and_tasks_refuse_a_name_that_is_not_there(bench, capsys):
    assert refused(bench, capsys, 2, "--only", "flsh") == "--only names flsh, which is not in MAKERS (flash, small)."
    assert refused(bench, capsys, 2, "--tasks", "jam") == "--tasks names jam, which is not in tasks/ (jam-jars, jam-lids)."


def test_a_shortened_flag_is_refused(bench, capsys):
    assert bench.replay("--dry") == 2
    assert "unrecognized arguments: --dry" in capsys.readouterr().err


def test_a_dry_run_changes_and_writes_nothing_and_asks_no_maker(bench, monkeypatch, capsys):
    before, started = snapshot(bench.folder), []
    real = subprocess.Popen

    def noted(command, *arguments, **keywords):
        started.append([os.path.basename(command[0]), *command[1:]])
        return real(command, *arguments, **keywords)

    def no_network(*_arguments, **_keywords):
        raise AssertionError("replay opened a connection itself")

    monkeypatch.setattr(subprocess, "Popen", noted)
    monkeypatch.setattr(socket, "socket", no_network)
    assert bench.dry() == 0
    assert snapshot(bench.folder) == before and not bench.work.exists()
    assert not (bench.stub / "lmt-code.log").exists() and not (bench.stub / "count").exists()
    assert sorted({command[0] for command in started}) == ["claude", "git", "server-card", "server-run"]
    assert [command[1:] for command in started if command[0] == "claude"] == [["--version"]]
    assert all("--no-optional-locks" in command for command in started if command[0] == "git")
    about, services = bench.calls()
    assert about[0] == "server-run" and "about" in about
    assert services[0] == "server-card" and services[-2:] == ["services", "--json"] and "--run-as" not in services


def test_the_folder_and_its_parts_must_be_there(bench, capsys):
    tasks = bench.folder / "tasks"
    os.rename(tasks, bench.folder / "elsewhere")
    assert refused(bench, capsys, 2) == f"no tasks in {bench.folder}/tasks: put a folder there for each task."
    tasks.mkdir()
    assert refused(bench, capsys, 2) == f"no tasks in {bench.folder}/tasks: put a folder there for each task."
    os.remove(bench.folder / "replay.conf")
    assert refused(bench, capsys, 2).startswith(f"no replay.conf at {bench.folder}/replay.conf: ")
    bench.folder = bench.folder / "nowhere"
    assert refused(bench, capsys, 2) == f"no folder at {bench.folder}: give the folder that holds replay.conf."


@pytest.mark.parametrize("name", ["wrapper.md", "mend.md", "tasks/jam-lids/task.md", "tasks/jam-lids/shown"])
def test_each_text_must_be_there_and_be_utf_8(bench, capsys, name):
    path = bench.folder / name
    os.remove(path)
    assert refused(bench, capsys, 2) == f"no {path.name} at {path}: write it there (README, \"replay\")."
    path.write_bytes(b"\xff")
    assert refused(bench, capsys, 2) == f"{path} is not UTF-8 text."


@pytest.mark.parametrize("name", ["wrapper.md", "mend.md", "tasks/jam-lids/task.md"])
def test_a_text_a_maker_is_sent_may_not_be_empty_or_name_a_kept_back_test(bench, capsys, name):
    path = bench.folder / name
    path.write_text(" \n", encoding="utf-8")
    assert refused(bench, capsys, 2) == f"{path} is empty."
    path.write_text("See tests/test_hidden.py for more.\n", encoding="utf-8")
    assert refused(bench, capsys, 2) == f"{path} names a kept-back test (test_hidden), and makers are sent it: take that out."


def test_a_single_kept_back_test_is_looked_for_by_its_own_name(bench, capsys):
    task = bench.folder / "tasks" / "jam-jars"
    os.rename(task / "kept-back" / "tests" / "test_hidden.py", task / "kept-back" / "tests" / "test_slices.py")
    set_key(task, "KEPT_BACK_TESTS", "tests/test_slices.py::test_no_jam_needs_no_jar")
    prove(task)
    write(task, {"task.md": "tests/test_slices.py must still pass; test_no_jam_needs_no_jar_2 is another.\n"})
    assert bench.dry() == 0
    capsys.readouterr()
    write(task, {"task.md": "Make test_no_jam_needs_no_jar pass.\n"})
    assert "names a kept-back test (test_no_jam_needs_no_jar)" in refused(bench, capsys, 2)


@pytest.mark.parametrize("line, said", [
    ("tests/none.py", "names tests/none.py, which is not a plain file in the tree"),
    ("tests", "names tests, which is not a plain file in the tree"),
    ("../task.md", "names ../task.md, which is not a plain file in the tree"),
    ("linked.py", "names linked.py, which is not a plain file in the tree"),
    ("tests/test_jars.py", "names tests/test_jars.py twice"),
    ("jam/spread.py", "names jam/spread.py, which the maker is shown in any case, since it may change it"),
])
def test_shown_lists_plain_files_of_the_tree_once_each(bench, capsys, line, said):
    task = bench.folder / "tasks" / "jam-jars"
    os.symlink("jam/spread.py", task / "tree" / "linked.py")
    prove(task)
    write(task, {"shown": f"tests/test_jars.py\n\n{line}\n"})
    assert refused(bench, capsys, 2) == f"{task}/shown {said}: fix it and run again."


def test_a_task_that_exam_cannot_read_or_that_is_not_proven_as_it_is_now_is_refused_by_name(bench, capsys):
    task = bench.folder / "tasks" / "jam-lids"
    write(task, {"tree/jam/more.py": "x = 1\n"})
    assert refused(bench, capsys, 2).startswith("the task jam-lids: no proof of this task as it is now: run exam prove first")
    os.remove(task / "task.conf")
    assert refused(bench, capsys, 2) == f"the task jam-lids: no task.conf in {task}: each task is a folder as exam has it for a " \
        "task on a tree."


@pytest.mark.parametrize("files, may_change, said", [
    ({}, "jam/spread.py jam/extra.py", "may change 2 files, and a coder (flash) changes one module only"),
    ({"good/notes.txt": "x", "tree/notes.txt": "y"}, "notes.txt", ("changes notes.txt, and a coder (flash) changes one "
     "Python module that is in the tree")),
    ({"good/jam/new.py": "x"}, "jam/new.py", ("changes jam/new.py, and a coder (flash) changes one Python module that is in "
     "the tree")),
    ({"tree/jam/spread.py": "def (:\n"}, "jam/spread.py", ("changes jam/spread.py, which does not parse as Python "
     f"{sys.version_info[0]}.{sys.version_info[1]}, so a coder (flash) cannot be asked")),
])
def test_a_coder_needs_one_python_module_to_change(bench, capsys, files, may_change, said):
    task = bench.folder / "tasks" / "jam-jars"
    if any(name.startswith("good/") for name in files):
        os.remove(task / "good" / "jam" / "spread.py")
    write(task, files)
    set_key(task, "MAY_CHANGE", may_change)
    prove(task)
    assert refused(bench, capsys, 2) == f"the task jam-jars {said}: leave the task out, or that maker."


def test_a_coder_that_is_not_chosen_asks_nothing_of_the_tasks(bench, capsys):
    set_key(bench.folder / "tasks" / "jam-jars", "MAY_CHANGE", "jam/spread.py jam/extra.py")
    prove(bench.folder / "tasks" / "jam-jars")
    assert bench.dry("--only", "small") == 0


def test_the_work_folder_is_apart_from_the_replays_and_holds_nothing_else(bench, capsys, tmp_path):
    bench.work = bench.folder / "work"
    assert refused(bench, capsys, 2) == f"--work {bench.work} is inside {bench.folder}, which is only read: give a folder outside it."
    bench.work = bench.folder.parent
    assert bench.dry() == 2
    assert f"--work {bench.work} holds {bench.folder}, which is only read" in capsys.readouterr().err
    bench.work = tmp_path / "other"
    bench.work.mkdir()
    assert bench.dry() == 0
    write(bench.work, {"notes.md": "mine\n"})
    capsys.readouterr()
    assert bench.dry() == 2
    assert capsys.readouterr().err == (f"replay: --work {bench.work} holds other things and no replay.json: give a new folder, or "
                                       "the one an earlier run of this replay used.\n")


def begun(bench, **changes):
    """WORK as an earlier run of this replay left it: begun, with two steps done."""
    from modelbenchtools import about, replayserver, replaysteps

    def sum_of(name):
        return hashlib.sha256((bench.folder / name).read_bytes()).hexdigest()

    values = dict(line.split("=", 1) for line in (bench.folder / "replay.conf").read_text(encoding="utf-8").splitlines()[1:])
    tasks = {name: {"task": json.loads(next((bench.folder / "tasks" / name).glob("results/prove/*/summary.json")).read_text())[
        "task"], "text": sum_of(f"tasks/{name}/task.md"), "shown": sum_of(f"tasks/{name}/shown"), "coder_format": "marks"} for name in ("jam-jars", "jam-lids")}
    replaysteps.begin(str(bench.work), {
        "settings": values, "tasks": tasks, "texts": {name: sum_of(name) for name in ("wrapper.md", "mend.md")},
        "releases": {"this checkout": about.code_sum(names=replayserver.CODE)[:12], "in-house-tools": "f0968251aa00",
                     "Claude Code": "2.1.332 (Claude Code)", **changes}}, "2026-12-24T12:00:00Z")
    record = replaysteps.Record(str(bench.work))
    for task in ("jam-jars", "jam-lids"):
        record.add(replaysteps.Step("flash", 0, "ask", task), {})


def test_a_dry_run_says_what_an_earlier_run_did(bench, capsys):
    begun(bench)
    before = snapshot(bench.work)
    assert bench.dry() == 0
    assert "\ndone already: 2 steps of at most 24 (flash: 2)\n" in capsys.readouterr().out
    assert bench.dry("--only", "small") == 0
    assert "\ndone already: nothing\n" in capsys.readouterr().out
    assert snapshot(bench.work) == before


def test_a_replay_of_some_tasks_is_still_the_same_replay(bench, capsys):
    begun(bench)
    assert bench.dry("--tasks", "jam-lids") == 0
    assert "\ndone already: 1 step of at most 12 (flash: 1)\n" in capsys.readouterr().out


def test_another_release_or_task_in_the_middle_is_refused(bench, capsys):
    begun(bench)
    bench.steer("git-head", "a" * 40 + "\n")
    assert bench.dry() == 28
    assert "began otherwise: in-house-tools was f0968251aa00 and is aaaaaaaaaaaa. " in capsys.readouterr().err
    bench.steer("git-head", "f0968251aa00" + "0" * 28 + "\n")
    write(bench.folder / "tasks" / "jam-lids", {"task.md": "Another task.\n"})
    assert bench.dry("--tasks", "jam-jars") == 28
    assert "began otherwise: the task jam-lids is not as it was. " in capsys.readouterr().err


def test_in_house_tools_with_uncommitted_changes_is_a_release_of_its_own(bench, capsys):
    bench.steer("git-status", " M inhousetools/codecmd.py\0")
    assert bench.dry() == 0
    assert "in-house-tools f0968251aa00 with uncommitted changes, " in capsys.readouterr().out


def test_programs_that_are_not_there_or_say_no_version_are_refused(bench, capsys):
    write_conf(bench.folder, LMT_CODE="/nowhere/lmt-code")
    assert refused(bench, capsys, 20) == "no lmt-code at /nowhere/lmt-code: clone in-house-tools, and set LMT_CODE to its lmt-code."
    write_conf(bench.folder, CLAUDE="/nowhere/claude")
    assert refused(bench, capsys, 20) == "/nowhere/claude --version could not be run: install Claude Code, or set CLAUDE to its program."
    write_conf(bench.folder)
    bench.steer("claude-version-exit", "1")
    assert "--version could not be run" in refused(bench, capsys, 20)
    os.remove(bench.stub / "claude-version-exit")
    bench.steer("git-exit", "128")
    assert refused(bench, capsys, 20) == (f"the commit of in-house-tools could not be told (git failed in {os.path.dirname(LMT_CODE)}): "
                                          "replay records which release made each answer, so LMT_CODE must be in a git checkout.")


@pytest.mark.parametrize("service, said", [
    ("broken-svc", "broken-svc (flash) cannot be used: its files are gone"),
    ("gone-svc", "gone-svc (flash) is not a card service on the server (there are: flash-svc)"),
])
def test_a_service_that_is_not_there_or_cannot_be_used_is_refused(bench, capsys, service, said):
    write_conf(bench.folder, SERVICE_flash=service)
    assert refused(bench, capsys, 25) == f"{said}: ask model-manager-tools for its service, or leave that maker out."


@pytest.mark.parametrize("exit_code, code, said", [
    ("143", 23, "the server cannot be reached (server-card exit 143)"),
    ("141", 22, "server-tools refused the server or its settings (server-card exit 141)"),
    ("1", 25, "server-card services --json failed (exit 1)"),
])
def test_a_server_that_does_not_say_its_services_is_refused(bench, capsys, exit_code, code, said):
    bench.steer("services-exit", exit_code)
    assert bench.dry() == code
    assert f"replay: {said}" in capsys.readouterr().err


def test_services_that_cannot_be_read_are_refused(bench, capsys):
    bench.steer("services.json", "[]")
    assert refused(bench, capsys, 25) == ("server-card services --json gave no list replay can read: check that server-tools is up to "
                                          "date.")


def test_a_server_that_would_mark_otherwise_is_refused_before_its_services_are_asked(bench, capsys):
    bench.server(task_code="1" * 64)
    message = refused(bench, capsys, 25)
    assert "the release of model-bench-tools there is not this checkout's" in message
    assert [call[0] for call in bench.calls()] == ["server-run"]


def test_the_checkers_any_task_uses_must_be_on_the_server(bench, capsys):
    path = bench.folder / "tasks" / "jam-lids" / "task.conf"
    path.write_text(path.read_text(encoding="utf-8") + "LINT_COMMAND=ruff check jam\n", encoding="utf-8")
    prove(bench.folder / "tasks" / "jam-lids")
    assert "ruff is not there, not 0.17.6 (CHECKERS_SAID)" in refused(bench, capsys, 25)
    bench.server(checkers={"ruff": "0.17.6"})
    assert bench.dry() == 0


def test_server_tools_that_are_not_there_are_said_plainly(bench, capsys):
    (bench.home / ".model-bench-tools.conf").write_text("SERVER_TOOLS=/nowhere\n", encoding="utf-8")
    assert "server-tools' server-run is not in /nowhere" in refused(bench, capsys, 20)


def test_the_command_starts_from_any_folder(tmp_path):
    done = subprocess.run([sys.executable, os.path.join(TOP, "replay"), "--help"], cwd=tmp_path, capture_output=True, text=True,
                          check=False)
    assert done.returncode == 0 and done.stdout.startswith("usage: replay ")


def test_a_work_folder_that_is_a_file_and_a_file_that_cannot_be_read_are_said_plainly(bench, capsys):
    bench.work.write_text("mine\n", encoding="utf-8")
    assert bench.dry() == 2
    assert capsys.readouterr().err == f"replay: --work {bench.work} is a file: give a folder.\n"
    os.remove(bench.work)
    os.chmod(bench.folder / "replay.conf", 0o000)
    assert refused(bench, capsys, 2) == f"cannot read {bench.folder}/replay.conf: Permission denied."


def test_a_profiles_file_that_is_not_there_is_refused(bench, capsys):
    write_conf(bench.folder, LMT_PROFILES="~/none.conf")
    assert refused(bench, capsys, 20) == (f"no profiles file at {bench.home}/none.conf: set LMT_PROFILES to the one lmt-code is used "
                                          "with.")


def test_with_no_server_named_lmt_code_is_told_none(bench, capsys):
    path = bench.home / ".model-bench-tools.conf"
    path.write_text(path.read_text(encoding="utf-8").replace("SERVER=invented\n", ""), encoding="utf-8")
    assert bench.dry("--only", "flash") == 0
    assert "--server " not in capsys.readouterr().out


def test_a_mend_is_taken_in_and_marked_under_the_next_letter(bench):
    from modelbenchtools.replaycommands import Answers
    from modelbenchtools.replayfolder import read_replay
    from modelbenchtools.roundconf import read_machine

    replay = read_replay(str(bench.folder), str(bench.home))
    machine = read_machine(replay.conf.settings, str(bench.home))
    letters = [[(answers.take_in(number)[3], answers.mark(number)[4]) for number in (0, 1, 2)]
               for answers in (Answers(replay.conf, machine, "/work", maker, replay.tasks[0]) for maker in replay.makers)]
    assert letters == [[("A", "A"), ("B", "B"), ("C", "C")], [("D", "D"), ("E", "E"), ("F", "F")]]


@pytest.mark.parametrize("verb", ["table", "diffs", "task"])
def test_a_replay_in_a_folder_named_as_a_verb_is_given_with_a_dot(tmp_path, monkeypatch, capsys, verb):
    from modelbenchtools.replay import main

    monkeypatch.chdir(tmp_path)
    assert main([f"./{verb}", "--work", "work"]) == 2
    assert capsys.readouterr().err.endswith(f"/{verb}: give the folder that holds replay.conf.\n")


def test_a_task_in_blocks_is_shown_so_and_no_other_is(bench, capsys):
    write(bench.folder / "tasks" / "jam-jars", {"coder-format": "blocks\n"})
    assert bench.dry("--only", "flash") == 0
    commands = [line for line in capsys.readouterr().out.splitlines() if "lmt-code" in line and " in COPY: " in line]
    assert len(commands) == 2 and all(" --format blocks --out " in line for line in commands)
    assert bench.dry("--only", "flash", "--tasks", "jam-lids") == 0
    assert "--format" not in capsys.readouterr().out


@pytest.mark.parametrize("text", ["block\n", "", "marks blocks\n", "BLOCKS"])
def test_any_other_word_for_the_form_is_refused(bench, capsys, text):
    task = bench.folder / "tasks" / "jam-lids"
    write(task, {"coder-format": text})
    assert refused(bench, capsys, 2) == f"{task}/coder-format must hold one word, marks or blocks, and holds {text.strip()!r}."


def test_a_task_that_says_marks_is_as_one_that_says_nothing(bench, capsys):
    write(bench.folder / "tasks" / "jam-jars", {"coder-format": "marks\n"})
    assert bench.dry("--only", "flash") == 0
    assert "--format" not in capsys.readouterr().out


def test_a_file_that_names_nothing_yet_and_is_asked_for_in_marks_is_said(bench, capsys):
    for name in ("jam-jars", "jam-lids"):
        task = bench.folder / "tasks" / name
        write(task, {"tree/jam/spread.py": '"""Jam."""\n'})
        prove(task)
    write(bench.folder / "tasks" / "jam-lids", {"coder-format": "blocks\n"})
    said = ("jam-jars: jam/spread.py names nothing yet, so a coder asked in marks can put nothing in it: put the word blocks in the task's "
            "coder-format\n")
    assert bench.dry("--only", "flash") == 0
    out = capsys.readouterr().out
    assert said in out and "jam-lids: jam/spread.py names nothing" not in out
    assert bench.dry("--only", "small") == 0
    assert "names nothing yet" not in capsys.readouterr().out


def coder_lines(bench, capsys):
    """The coder's two lines in a dry run, ask and mend, as arguments."""
    assert bench.dry() == 0
    lines = shown_commands(capsys.readouterr().out)["flash"]
    found = {line.partition(": ")[0]: shlex.split(line.partition(": ")[2]) for line in lines}
    return [found["ask, in COPY"], found["mend 1, in COPY"]]


def test_without_thinking_or_room_set_neither_flag_is_passed(bench, capsys):
    for line in coder_lines(bench, capsys):
        assert "--think" not in line and "--max-tokens" not in line


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("think", ["on", "off"])
def test_a_coders_thinking_ends_the_ask_and_every_mend(bench, capsys, think):
    write_conf(bench.folder, THINK_flash=think)
    for line in coder_lines(bench, capsys):
        assert line[-2:] == ["--think", think] and "--max-tokens" not in line


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_coders_room_is_passed_with_every_question(bench, capsys):
    write_conf(bench.folder, THINK_flash="on", MAX_TOKENS_flash="32000")
    for line in coder_lines(bench, capsys):
        assert line[-4:] == ["--max-tokens", "32000", "--think", "on"]
