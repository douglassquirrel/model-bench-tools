"""Tier 2: round, run in-process against stand-ins for server-tools' server-card and server-copy
(tests/stubs/server-tools/), which act on a test folder standing for the server (PLAN.md, "round in
detail"). Models, tasks and attempts are invented."""

import json
import os
import shlex
from datetime import datetime, timezone

import pytest

from modelbenchtools.round import main

STUBS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stubs")
NOW = datetime(2026, 12, 6, 17, 30, 5, tzinfo=timezone.utc)
ID = "20261206-173005-a1b2c3"
R = "/data/work/model-bench-tools/rounds/" + ID
SERVICES = {"services": [
    {"name": "alpha-7b", "maintainer": "invented", "endpoint": "http://127.0.0.1:8001/v1/chat/completions",
     "model": "invented/alpha", "context": 131072},
    {"name": "beta.q4", "maintainer": "invented", "endpoint": "http://127.0.0.1:8002/v1/chat/completions",
     "model": "invented/beta", "context": None},
    {"name": "painter", "maintainer": "invented", "endpoint": None, "model": None, "context": None}],
    "unusable": [{"name": "broken", "why": "broken.conf has no HEALTH"}]}
ROUND = """\
# an invented round
MODELS=alpha-7b beta.q4
LETTERS=C D
FILES=greet README.md
THINK=on
MINUTES=480
TURNS=0
COMMAND_SECONDS=300
LIMIT=9h
CHECKERS=yes
OPTIONS=--temperature 1.0 --top-p 0.95
OPTIONS_beta.q4=--top-k 20
"""


def rand():
    return 0xA1B2C3


def keep_order(items):
    pass


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """A round folder, a stand-in server and its tools, this machine's settings, OUT and a keys
    folder. Folder names hold spaces and non-ASCII, as arguments are data (rule 7)."""
    stub = tmp_path / "stub"
    stub.mkdir()
    monkeypatch.setenv("ROUND_STUB", str(stub))
    (stub / "services.json").write_text(json.dumps(SERVICES) + "\n", encoding="utf-8")
    for model, text in (("invented/alpha", "alpha"), ("invented/beta", "beta")):
        folder = stub / "attempts" / model
        folder.mkdir(parents=True)
        (folder / "greet").write_text(f"#!/bin/sh\necho {text}\n", encoding="utf-8")
        os.chmod(folder / "greet", 0o755)
        (folder / "README.md").write_text(f"# {text}\n", encoding="utf-8")
        (folder / "notes.txt").write_text("not lettered\n", encoding="utf-8")
    tools = tmp_path / "server tools"
    tools.mkdir()
    for name in ("server-card", "server-copy"):
        os.symlink(os.path.join(STUBS, "server-tools", name), tools / name)
    machine = tmp_path / "machine.conf"
    machine.write_text(f"SERVER_TOOLS={tools}\nSERVER_SETTINGS=/invented/servers.conf\n",
                       encoding="utf-8")
    folder = tmp_path / "bench" / "round één"
    (folder / "given").mkdir(parents=True)
    (folder / "round.conf").write_text(ROUND, encoding="utf-8")
    (folder / "task.md").write_text("# Task\nWrite greet and README.md.\n", encoding="utf-8")
    (folder / "given" / "test_given.py").write_text("# an invented given test\n", encoding="utf-8")
    (folder / "kept-back").mkdir()
    (folder / "kept-back" / "test_secret.py").write_text("# never sent\n", encoding="utf-8")
    (tmp_path / "out").mkdir()
    (tmp_path / "keys").mkdir()
    return tmp_path


def arguments(tmp_path, *more):
    return [str(tmp_path / "bench" / "round één"), "--work", str(tmp_path / "work"),
            "--out", str(tmp_path / "out"), "--key", str(tmp_path / "keys" / "key-C-D.json"),
            "--settings", str(tmp_path / "machine.conf"), *more]


def run(tmp_path, *more):
    return main(arguments(tmp_path, *more), now=lambda: NOW, rand=rand, shuffle=keep_order)


def calls(tmp_path):
    log = tmp_path / "stub" / "calls.log"
    found = []
    for line in (log.read_text(encoding="utf-8").splitlines() if log.exists() else []):
        if line.startswith("--- "):
            found.append([line[4:]])
        else:
            found[-1].append(line)
    return found


def tool(tmp_path, name):
    return str(tmp_path / "server tools" / name)


def attempt_line(model, service, endpoint, *more):
    return ["python3", "-I", "/data/work/model-bench-tools/current/attempt",
            "--settings", f"{R}/attempt.conf", "--task", f"{R}/task.md", "--given", f"{R}/given",
            "--dir", f"{R}/attempts/{service}", "--log", f"{R}/logs/{service}.jsonl",
            "--model", model, "--endpoint", endpoint, "--think", "on", "--minutes", "480",
            "--turns", "0", "--command-seconds", "300", "--checkers", *more]


ALPHA = attempt_line("invented/alpha", "alpha-7b", "http://127.0.0.1:8001/v1/chat/completions",
                     "--window", "131072", "--temperature", "1.0", "--top-p", "0.95")
BETA = attempt_line("invented/beta", "beta.q4", "http://127.0.0.1:8002/v1/chat/completions",
                    "--temperature", "1.0", "--top-p", "0.95", "--top-k", "20")


def card_run(service, line):
    return ["run", "--who", "model-bench-tools", "--name", f"round a1b2c3 {service}",
            "--limit", "9h", "--uses", service, "--", *line]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_help_says_what_round_does(capsys):
    with pytest.raises(SystemExit) as leaving:
        main(["--help"])
    assert leaving.value.code == 0
    assert "round" in capsys.readouterr().out


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_dry_run_reads_the_services_says_every_command_and_sends_nothing(bench, capsys):
    assert run(bench, "--dry-run") == 0
    out = capsys.readouterr().out
    quoted = " ".join
    copy = [tool(bench, "server-copy"), "--settings", "/invented/servers.conf"]
    card = [tool(bench, "server-card"), "--settings", "/invented/servers.conf"]
    assert out == (
        f"would send task.md, 1 given file and attempt.conf to {R}:\n"
        f"  {quoted(map(shlex.quote, copy + ['put', 'TEMP/' + ID, '/data/work/model-bench-tools/rounds']))}\n"
        "would run alpha-7b on the card:\n"
        f"  {quoted(map(shlex.quote, card + card_run('alpha-7b', ALPHA)))}\n"
        "would run beta.q4 on the card:\n"
        f"  {quoted(map(shlex.quote, card + card_run('beta.q4', BETA)))}\n"
        f"would then fetch each attempt into {bench / 'work'}, letter C and D into {bench / 'out'} "
        f"(sums to {bench / 'out' / 'SUMS-C-D.txt'}, key to {bench / 'keys' / 'key-C-D.json'}), "
        f"and remove {R} from the server\n")
    assert calls(bench) == [["server-card", "--settings", "/invented/servers.conf", "services",
                             "--json"]]
    assert not (bench / "work").exists()
    assert not (bench / "stub" / "server").exists()
    assert os.listdir(bench / "out") == []


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_dry_run_names_the_server_when_the_settings_name_one(bench, capsys):
    with open(bench / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write("SERVER=aws\n")
    assert run(bench, "--dry-run") == 0
    assert calls(bench)[0] == ["server-card", "--settings", "/invented/servers.conf", "--server",
                               "aws", "services", "--json"]


def refused(capsys, code, message):
    err = capsys.readouterr().err
    assert err == f"round: {message}\n", err
    return code


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_refuses_a_round_folder_with_no_task(bench, capsys):
    (bench / "bench" / "round één" / "task.md").unlink()
    folder = bench / "bench" / "round één"
    assert run(bench) == refused(capsys, 2, f"no task.md in {folder}; write the task to send "
                                            "there.")
    assert calls(bench) == []


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_refuses_given_files_that_are_not_all_plain_files(bench, capsys):
    given = bench / "bench" / "round één" / "given"
    (given / "sub").mkdir()
    assert run(bench) == refused(capsys, 2, f"{given} holds sub, which is not a plain file; give "
                                            "the given files only, no folders.")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_refuses_a_key_that_is_there_already(bench, capsys):
    key = bench / "keys" / "key-C-D.json"
    key.write_text("{}\n", encoding="utf-8")
    assert run(bench) == refused(capsys, 3, f"{key} is there already; already lettered? Name a "
                                            "new key file.")
    assert key.read_text(encoding="utf-8") == "{}\n"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_refuses_a_letter_already_in_out(bench, capsys):
    (bench / "out" / "D").mkdir()
    assert run(bench) == refused(capsys, 3, f"{bench / 'out' / 'D'} is there already; already "
                                            "lettered? Give letters not yet used in OUT.")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_refuses_a_sums_file_already_in_out(bench, capsys):
    (bench / "out" / "SUMS-C-D.txt").write_text("", encoding="utf-8")
    assert run(bench) == refused(capsys, 3, f"{bench / 'out' / 'SUMS-C-D.txt'} is there "
                                            "already; already lettered?")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_refuses_a_key_or_work_folder_inside_out(bench, capsys):
    key = bench / "out" / "key.json"
    assert main([*arguments(bench)[:5], "--key", str(key), "--settings", str(bench / "machine.conf")],
                now=lambda: NOW, rand=rand, shuffle=keep_order) == 2
    assert capsys.readouterr().err == (f"round: --key {key} is inside --out {bench / 'out'}: keep "
                                       "the key out of what goes to the marking.\n")
    work = bench / "out" / "work"
    code = main([arguments(bench)[0], "--work", str(work), *arguments(bench)[3:]],
                now=lambda: NOW, rand=rand, shuffle=keep_order)
    assert code == refused(capsys, 2, f"--work {work} is inside --out {bench / 'out'}: the work "
                                      "folder names the models; keep it out of what goes to the "
                                      "marking.")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_refuses_an_out_folder_that_is_not_there(bench, capsys):
    os.rmdir(bench / "out")
    assert run(bench) == refused(capsys, 2, f"--out {bench / 'out'} is not a folder; make it, "
                                            "or name the folder that goes to the marking.")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_refuses_a_work_folder_that_is_not_this_rounds(bench, capsys):
    (bench / "work").mkdir()
    (bench / "work" / "other.txt").write_text("", encoding="utf-8")
    assert run(bench) == refused(capsys, 2, f"--work {bench / 'work'} holds other things and no "
                                            "round.json: give a new folder, or the one an earlier "
                                            "run of this round used.")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_refuses_when_server_tools_are_not_there(bench, capsys):
    (bench / "server tools" / "server-copy").unlink()
    tools = bench / "server tools"
    assert run(bench) == refused(
        capsys, 20, f"server-tools' server-copy is not in {tools}. round reaches the server only "
                    "through server-tools (https://github.com/douglassquirrel/server-tools), usually "
                    "checked out at ~/projects/code/server-tools-code/server-tools: clone it there, "
                    "or set SERVER_TOOLS in the settings file to the folder it is in.")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("services, problem", [
    ({"services": [], "unusable": []}, ("alpha-7b is not a card service on the server (there are "
                                       "none)")),
    ({"services": [SERVICES["services"][2]], "unusable": []},
     "alpha-7b is not a card service on the server (there are: painter)"),
    ({"services": [], "unusable": [{"name": "alpha-7b", "why": "alpha-7b.conf has no HEALTH"}]},
     "alpha-7b cannot be used: alpha-7b.conf has no HEALTH"),
    ({"services": [dict(SERVICES["services"][0], endpoint=None), SERVICES["services"][1]],
      "unusable": []}, "alpha-7b's service file gives no ENDPOINT"),
    ({"services": [SERVICES["services"][0], dict(SERVICES["services"][1], model=None)],
      "unusable": []}, "beta.q4's service file gives no MODEL"),
])
def test_refuses_a_model_that_is_not_a_usable_card_service(bench, capsys, services, problem):
    (bench / "stub" / "services.json").write_text(json.dumps(services), encoding="utf-8")
    assert run(bench) == refused(capsys, 25, f"{problem}; ask model-manager-tools for its service, "
                                             "or leave it out of MODELS. Nothing was sent.")
    assert len(calls(bench)) == 1


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("code, wanted, message", [
    (141, 22, ("server-tools refused the server or its settings (server-card exit 141): see its "
              "message above, and check /invented/servers.conf.")),
    (143, 23, ("the server cannot be reached (server-card exit 143): it may be stopped, or its "
              "address in /invented/servers.conf out of date; round never starts a server.")),
    (129, 25, "server-card services --json failed (exit 129): see its message above."),
])
def test_says_plainly_when_the_services_cannot_be_read(bench, capsys, code, wanted, message):
    (bench / "stub" / "services-exit").write_text(f"{code}\n", encoding="utf-8")
    assert run(bench) == wanted
    assert capsys.readouterr().err.endswith(f"round: {message}\n")
