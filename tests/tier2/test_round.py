"""Tier 2: round, run in-process against stand-ins for server-tools' server-card and server-copy
(tests/stubs/server-tools/), which act on a test folder standing for the server (PLAN.md, "round in
detail"). Models, tasks and attempts are invented."""

import contextlib
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

import pytest
from expected_bringhome import set_apart

from modelbenchtools import round as round_module
from modelbenchtools.round import main

STUBS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stubs")
CHECKOUT = os.path.dirname(os.path.dirname(STUBS))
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
    for name in ("server-card", "server-copy", "server-job", "server-run"):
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


def test_help_says_what_round_does(capsys):
    with pytest.raises(SystemExit) as leaving:
        main(["--help"])
    assert leaving.value.code == 0
    assert "round" in capsys.readouterr().out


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


def test_refuses_a_round_folder_with_no_task(bench, capsys):
    (bench / "bench" / "round één" / "task.md").unlink()
    folder = bench / "bench" / "round één"
    assert run(bench) == refused(capsys, 2, f"no task.md in {folder}; write the task to send "
                                            "there.")
    assert calls(bench) == []


def test_refuses_given_files_that_are_not_all_plain_files(bench, capsys):
    given = bench / "bench" / "round één" / "given"
    (given / "sub").mkdir()
    assert run(bench) == refused(capsys, 2, f"{given} holds sub, which is not a plain file; give "
                                            "the given files only, no folders.")


def test_refuses_a_key_that_is_there_already(bench, capsys):
    key = bench / "keys" / "key-C-D.json"
    key.write_text("{}\n", encoding="utf-8")
    assert run(bench) == refused(capsys, 3, f"{key} is there already; already lettered? Name a "
                                            "new key file.")
    assert key.read_text(encoding="utf-8") == "{}\n"


def test_refuses_a_letter_already_in_out(bench, capsys):
    (bench / "out" / "D").mkdir()
    assert run(bench) == refused(capsys, 3, f"{bench / 'out' / 'D'} is there already; already "
                                            "lettered? Give letters not yet used in OUT.")


def test_refuses_a_sums_file_already_in_out(bench, capsys):
    (bench / "out" / "SUMS-C-D.txt").write_text("", encoding="utf-8")
    assert run(bench) == refused(capsys, 3, f"{bench / 'out' / 'SUMS-C-D.txt'} is there "
                                            "already; already lettered?")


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


def test_refuses_an_out_folder_that_is_not_there(bench, capsys):
    os.rmdir(bench / "out")
    assert run(bench) == refused(capsys, 2, f"--out {bench / 'out'} is not a folder; make it, "
                                            "or name the folder that goes to the marking.")


def test_refuses_a_work_folder_that_is_not_this_rounds(bench, capsys):
    (bench / "work").mkdir()
    (bench / "work" / "other.txt").write_text("", encoding="utf-8")
    assert run(bench) == refused(capsys, 2, f"--work {bench / 'work'} holds other things and no "
                                            "round.json: give a new folder, or the one an earlier "
                                            "run of this round used.")


def test_refuses_when_server_tools_are_not_there(bench, capsys):
    (bench / "server tools" / "server-copy").unlink()
    tools = bench / "server tools"
    assert run(bench) == refused(
        capsys, 20, f"server-tools' server-copy is not in {tools}. round reaches the server only "
                    "through server-tools (https://github.com/douglassquirrel/server-tools), usually "
                    "checked out at ~/projects/code/server-tools-code/server-tools: clone it there, "
                    "or set SERVER_TOOLS in the settings file to the folder it is in.")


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


class EndsWith(str):
    """Equal to any string ending as this one does: a scratch folder's path, made by round."""

    def __eq__(self, other):
        return isinstance(other, str) and other.endswith(str(self))

    __hash__ = str.__hash__


SCRATCH = EndsWith("")
S = ["--settings", "/invented/servers.conf"]


def model_calls(service, line, resume=False):
    run_line = card_run(service, line + (["--resume"] if resume else []))
    return [["server-card", *S, "status", "--json"],
            ["server-copy", *S, "--json", "ls", f"{R}/logs"],
            ["server-card", *S, *run_line],
            ["server-copy", *S, "get", f"{R}/logs/{service}.jsonl", SCRATCH],
            set_apart(S, R, service),
            ["server-copy", *S, "get", f"{R}/home/{service}",
             SCRATCH]]


def fail_run(bench, model, code):
    path = bench / "stub" / f"run-exit-{model}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{code}\n", encoding="utf-8")
    return path


def snapshot(folder):
    return {str(path.relative_to(folder)): (path.read_bytes() if path.is_file() else None)
            for path in sorted(folder.rglob("*"))}


def test_a_round_runs_each_model_on_the_card_brings_it_home_and_letters_it(bench, capsys):
    assert run(bench) == 0
    assert calls(bench) == [
        ["server-card", *S, "services", "--json"],
        ["server-copy", *S, "put", EndsWith("/" + ID), "/data/work/model-bench-tools/rounds"],
        *model_calls("alpha-7b", ALPHA), *model_calls("beta.q4", BETA),
        ["server-copy", *S, "--who", "model-bench-tools", "rm", R]]
    work = bench / "work"
    record = json.loads((work / "round.json").read_text(encoding="utf-8"))
    assert (record["id"], record["server_folder"], sorted(record["began"])) == (ID, R, ["files", "settings"])
    assert sorted(os.listdir(work / "alpha-7b" / "attempt")) == ["README.md", "greet", "notes.txt"]
    assert '"event": "end"' in (work / "beta.q4" / "log.jsonl").read_text(encoding="utf-8")
    out = bench / "out"
    assert sorted(os.listdir(out)) == ["C", "D", "SUMS-C-D.txt"]
    assert sorted(os.listdir(out / "C")) == ["README.md", "greet"]
    assert (out / "C" / "greet").read_text(encoding="utf-8") == "#!/bin/sh\necho alpha\n"
    key = json.loads((bench / "keys" / "key-C-D.json").read_text(encoding="utf-8"))
    assert key == {"C": str(work / "alpha-7b" / "attempt"), "D": str(work / "beta.q4" / "attempt")}
    assert not (bench / "stub" / "server" / R.lstrip("/")).exists()
    printed = capsys.readouterr().out
    assert f"sent task.md, 1 given file and attempt.conf to {R}\n" in printed
    assert "alpha-7b: running on the card\n" in printed
    assert f"alpha-7b: brought home into {work / 'alpha-7b'}\n" in printed
    assert (f"lettered C and D into {out}; key written to {bench / 'keys' / 'key-C-D.json'} (not "
            "shown)\n") in printed
    assert str(work / "alpha-7b" / "attempt") not in printed


def test_only_the_task_the_given_files_and_attempt_conf_are_sent(bench):
    fail_run(bench, "invented/alpha", 6)
    assert run(bench) == 27
    sent = bench / "stub" / "server" / R.lstrip("/")
    assert sorted(os.listdir(sent)) == ["attempt.conf", "attempts", "given", "logs", "task.md"]
    assert os.listdir(sent / "given") == ["test_given.py"]
    assert (sent / "task.md").read_text(encoding="utf-8") == "# Task\nWrite greet and README.md.\n"
    assert (sent / "attempt.conf").read_text(encoding="utf-8") == (
        "BWRAP=/usr/bin/bwrap\nCHECKERS=/usr/local/lib/code-checkers/bin\nPYTHON_SAID=3.14\n")


def test_a_job_that_did_not_end_stops_the_round_and_a_second_run_carries_it_on(bench, capsys):
    stop = fail_run(bench, "invented/beta", 6)
    assert run(bench) == 27
    assert capsys.readouterr().err.endswith(
        "round: beta.q4's job did not end its attempt (exit 6): see the messages above; run round "
        "again to carry on from where it got.\n")
    assert os.listdir(bench / "out") == []
    assert sorted(os.listdir(bench / "work")) == ["alpha-7b", "round.json"]
    stop.unlink()
    (bench / "stub" / "calls.log").unlink()
    assert run(bench) == 0
    assert calls(bench) == [
        ["server-card", *S, "services", "--json"],
        ["server-card", *S, "status", "--json"],
        ["server-copy", *S, "--json", "ls", f"{R}/logs"],
        ["server-copy", *S, "get", f"{R}/logs/beta.q4.jsonl", SCRATCH],
        *model_calls("beta.q4", BETA, resume=True)[2:],
        ["server-copy", *S, "--who", "model-bench-tools", "rm", R]]
    printed = capsys.readouterr().out
    assert "alpha-7b ended already: skipped\n" in printed
    assert "beta.q4: carrying on on the card from where it got (--resume)\n" in printed
    assert sorted(os.listdir(bench / "out")) == ["C", "D", "SUMS-C-D.txt"]


def test_a_job_that_ended_on_the_server_while_round_was_away_is_brought_home_unrun(bench, capsys):
    stop = fail_run(bench, "invented/beta", 255)
    assert run(bench) == 27
    assert capsys.readouterr().err.endswith(
        "round: the connection to the server was lost while beta.q4 ran (exit 255): its job goes "
        "on there; run round again once it has ended (server-card status shows it).\n")
    stop.unlink()
    log = bench / "stub" / "server" / R.lstrip("/") / "logs" / "beta.q4.jsonl"
    with open(log, "a", encoding="utf-8") as handle:
        handle.write('{"t": 90.0, "event": "end", "turn": 3, "minutes": 1.5}\n')
    (bench / "stub" / "calls.log").unlink()
    assert run(bench) == 0
    assert not [call for call in calls(bench) if "run" in call]
    assert "beta.q4: its job ended while round was away: brought home\n" in capsys.readouterr().out
    assert '"turn": 3' in (bench / "work" / "beta.q4" / "log.jsonl").read_text(encoding="utf-8")


@pytest.mark.parametrize("where", ["running", "waiting", "beside"])
def test_refuses_while_a_job_of_the_round_is_still_on_the_card(bench, capsys, where):
    job = {"id": 9, "who": "model-bench-tools", "name": "round a1b2c3 alpha-7b", "command": []}
    other = {**job, "id": 8, "who": "another", "name": "theirs"}
    status = {"reservation": None, "running": job if where == "running" else other if where == "beside" else None,
              "waiting": [job] if where == "waiting" else [], "ended": [], **({"running_beside": [job]} if where == "beside" else {})}
    (bench / "stub" / "status.json").write_text(json.dumps(status), encoding="utf-8")
    assert run(bench) == 26
    assert capsys.readouterr().err == (
        "round: job 9 \"round a1b2c3 alpha-7b\" of this round is still on the card: wait for it "
        f"({shlex.join([tool(bench, 'server-card'), *S, 'wait', '9'])}), then run round again.\n")
    assert not [call for call in calls(bench) if "run" in call]


@pytest.mark.parametrize("code, wanted, message", [
    (122, 27, ("alpha-7b's job was stopped at the card's limit (LIMIT 9h) before its attempt "
              "ended: give LIMIT more room than MINUTES, then run round again to carry on.")),
    (141, 22, ("server-tools refused the server or its settings (server-card exit 141): see its "
              "message above, and check /invented/servers.conf.")),
    (143, 23, (
        "the connection to the server was lost, or could not be made, for alpha-7b's job (server-card exit 143): "
        "if the job was queued, it goes on there. When the server can be reached again, run round again to carry "
        "on: it says if the job is still on the card. round never starts a server.")),
])
def test_says_plainly_why_a_models_job_failed(bench, capsys, code, wanted, message):
    fail_run(bench, "invented/alpha", code)
    assert run(bench) == wanted
    assert capsys.readouterr().err.endswith(f"round: {message}\n")
    assert os.listdir(bench / "out") == []


@pytest.mark.parametrize("verb, code, wanted, message", [
    ("put", 157, 24, ("the copy to the server failed (server-copy exit 157): see its message "
                     "above.")),
    ("put", 153, 23, ("the server cannot be reached (server-copy exit 153): it may be stopped, or "
                     "its address in /invented/servers.conf out of date; round never starts a "
                     "server.")),
    ("get", 157, 24, ("the copy from the server failed (server-copy exit 157): see its message "
                     "above.")),
    ("ls", 150, 22, ("server-tools refused the server or its settings (server-copy exit 150): see "
                    "its message above, and check /invented/servers.conf.")),
])
def test_says_plainly_when_a_copy_fails(bench, capsys, verb, code, wanted, message):
    (bench / "stub" / f"{verb}-exit").write_text(f"{code}\n", encoding="utf-8")
    assert run(bench) == wanted
    assert capsys.readouterr().err.endswith(f"round: {message}\n")
    assert not (bench / "keys" / "key-C-D.json").exists()


def test_an_attempt_missing_a_file_stops_the_round_before_lettering(bench, capsys):
    (bench / "stub" / "attempts" / "invented" / "beta" / "README.md").unlink()
    assert run(bench) == 28
    assert capsys.readouterr().err.endswith(
        "round: letter refused the attempts (exit 4): see its message above. Nothing was lettered; "
        f"every attempt is kept in {bench / 'work'} (open question 24).\n")
    assert os.listdir(bench / "out") == []
    assert not (bench / "keys" / "key-C-D.json").exists()
    assert sorted(os.listdir(bench / "work")) == ["alpha-7b", "beta.q4", "round.json"]


def test_a_round_folder_left_on_the_server_is_a_note_not_a_failure(bench, capsys):
    (bench / "stub" / "rm-exit").write_text("159\n", encoding="utf-8")
    assert run(bench) == 0
    assert capsys.readouterr().out.endswith(
        f"note: the round's folder could not be removed from the server (server-copy exit 159): "
        f"remove it with {shlex.join([tool(bench, 'server-copy'), *S, '--who', 'model-bench-tools', 'rm', R])}\n")


def test_round_never_writes_in_the_round_folder(bench):
    before = snapshot(bench / "bench")
    assert run(bench) == 0
    assert snapshot(bench / "bench") == before


def test_round_opens_no_network_connection_itself(bench, monkeypatch):
    import socket

    def refuse(*_arguments, **_keywords):
        raise AssertionError("round tried to open a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    assert run(bench) == 0


def test_options_reach_attempt_as_one_word_each_whatever_they_hold(bench):
    conf = bench / "bench" / "round één" / "round.conf"
    effort = "it's \"high\" $HOME `x` ünï"
    conf.write_text(ROUND.replace("OPTIONS_beta.q4=--top-k 20",
                                  "OPTIONS_beta.q4=--reasoning-effort " + shlex.quote(effort)),
                    encoding="utf-8")
    assert run(bench) == 0
    beta = next(call for call in calls(bench) if "beta.q4" in call and "run" in call)
    assert beta[-2:] == ["--reasoning-effort", effort]


def test_a_round_with_no_given_files_sends_none_and_says_so(bench, capsys):
    given = bench / "bench" / "round één" / "given"
    (given / "test_given.py").unlink()
    given.rmdir()
    assert run(bench, "--dry-run") == 0
    out = capsys.readouterr().out
    assert out.startswith(f"would send task.md and attempt.conf to {R}:\n")
    assert "--given" not in out


def test_refuses_a_services_answer_it_cannot_read(bench, capsys):
    (bench / "stub" / "services.json").write_text("not json\n", encoding="utf-8")
    assert run(bench) == refused(capsys, 25, "server-card services --json gave no list of services "
                                             "that round can read; check server-tools' version.")


def test_round_runs_as_a_program(bench):
    import subprocess
    import sys

    checkout = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    done = subprocess.run([sys.executable, os.path.join(checkout, "round"),
                           *arguments(bench, "--dry-run")], capture_output=True, text=True,
                          check=False)
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.startswith("would send task.md, 1 given file and attempt.conf to "
                                  "/data/work/model-bench-tools/rounds/")


def test_says_plainly_when_the_cards_status_cannot_be_read(bench, capsys):
    (bench / "stub" / "status-exit").write_text("129\n", encoding="utf-8")
    assert run(bench) == 22
    assert capsys.readouterr().err.endswith(
        "round: server-card status --json failed (exit 129): see its message above.\n")


def test_a_dry_run_after_a_model_ended_says_it_is_skipped(bench, capsys):
    fail_run(bench, "invented/beta", 6)
    assert run(bench) == 27
    capsys.readouterr()
    assert run(bench, "--dry-run") == 0
    out = capsys.readouterr().out
    assert "alpha-7b ended already: skipped\nwould run beta.q4 on the card:\n" in out


def test_refuses_bad_arguments(bench, capsys):
    assert main([str(bench / "bench" / "round één"), "--out", str(bench / "out")]) == 2
    assert "the following arguments are required: --work, --key" in capsys.readouterr().err


def test_without_checkers_the_attempt_line_has_none(bench, capsys):
    conf = bench / "bench" / "round één" / "round.conf"
    conf.write_text(ROUND.replace("CHECKERS=yes", "CHECKERS=no"), encoding="utf-8")
    assert run(bench, "--dry-run") == 0
    assert "--checkers" not in capsys.readouterr().out


def test_a_round_with_no_given_files_sends_no_given_folder(bench):
    given = bench / "bench" / "round één" / "given"
    (given / "test_given.py").unlink()
    given.rmdir()
    fail_run(bench, "invented/alpha", 6)
    assert run(bench) == 27
    sent = bench / "stub" / "server" / R.lstrip("/")
    assert sorted(os.listdir(sent)) == ["attempt.conf", "attempts", "logs", "task.md"]


def test_a_log_brought_home_without_its_end_is_never_lettered(bench, capsys):
    tools = bench / "server tools"
    (tools / "server-card").unlink()
    (tools / "server-card").write_text(
        "#!/bin/sh\n"
        "# the stand-in, but a run's log loses its end event, as a job that exits 0 too soon\n"
        f"{shlex.quote(os.path.join(STUBS, 'server-tools', 'server-card'))} \"$@\" || exit $?\n"
        "case \" $* \" in *\" run \"*)\n"
        "  for log in \"$ROUND_STUB\"/server/data/work/model-bench-tools/rounds/*/logs/*.jsonl; do\n"
        "    grep -v '\"event\": \"end\"' \"$log\" > \"$log.new\"; mv \"$log.new\" \"$log\"\n"
        "  done ;;\nesac\n", encoding="utf-8")
    os.chmod(tools / "server-card", 0o755)
    assert run(bench) == 27
    assert capsys.readouterr().err.endswith(
        "round: alpha-7b's job ended (exit 0) but its log has no end: the attempt did not finish; "
        f"its log is still on the server, in {R}/logs. Nothing was brought home.\n")
    assert not (bench / "work" / "alpha-7b").exists()
    assert os.listdir(bench / "out") == []


@pytest.mark.parametrize("options, think, refused_too", [
    ("", "on", True),                      # 30000 a turn and 4000 more: over 32768
    ("--max-tokens 20000", "on", False),   # 24000: inside
    ("", "off", False),                    # 16000 a turn without reasoning: inside
])
def test_refuses_at_home_a_window_too_small_for_a_turns_allowance(bench, capsys, options, think,
                                                                  refused_too):
    services = json.loads(json.dumps(SERVICES))
    services["services"][1]["context"] = 32768
    (bench / "stub" / "services.json").write_text(json.dumps(services), encoding="utf-8")
    conf = bench / "bench" / "round één" / "round.conf"
    conf.write_text(ROUND.replace("THINK=on", f"THINK={think}")
                    .replace("OPTIONS_beta.q4=--top-k 20", f"OPTIONS_beta.q4={options}"),
                    encoding="utf-8")
    code = run(bench, "--dry-run")
    if refused_too:
        assert code == refused(capsys, 2, "beta.q4 serves a window of 32768 tokens, too small for "
                                          "a turn's allowance of 30000 and 4000 more: set "
                                          "--max-tokens in OPTIONS_beta.q4 below 28768. Nothing "
                                          "was sent.")
    else:
        assert code == 0


def test_says_plainly_when_the_card_cannot_start_the_models_service(bench, capsys):
    fail_run(bench, "invented/alpha", 130)
    assert run(bench) == 27
    assert capsys.readouterr().err.endswith(
        "round: the card could not start alpha-7b's service, or it did not answer (card exit 130): "
        "the attempt was not run; ask model-manager-tools about the service, then run round again "
        "to carry on.\n")


def test_says_plainly_when_the_job_was_taken_off_with_card_stop(bench, capsys):
    fail_run(bench, "invented/alpha", 128)
    assert run(bench) == 27
    assert capsys.readouterr().err.endswith(
        "round: alpha-7b's job was stopped with card stop (card exit 128), before or while it ran: "
        "nothing is lost; run round again when the card is free, to carry on.\n")


# --- Claude as one more model (PLAN.md, "The Claude reference attempt", step 2c; Settled 30) ---

CLAUDE_ROUND = ROUND.replace("MODELS=alpha-7b beta.q4", "MODELS=alpha-7b claude").replace(
    "OPTIONS_beta.q4=--top-k 20\n", "") + (
    "CLAUDE_MODEL=claude-opus-5-5\nCLAUDE_EFFORT=high\nCLAUDE_BUDGET=20\n")
CLAUDE_SETTINGS = json.dumps({"model": "claude-opus-5-5", "effort": "high", "budget_usd": 20.0,
                              "relay": "claude-relay"})
CLAUDE_LINE = ["python3", "-I", "/data/work/model-bench-tools/current/attempt",
               "--settings", f"{R}/attempt.conf", "--task", f"{R}/task.md", "--given",
               f"{R}/given", "--dir", f"{R}/attempts/claude", "--log", f"{R}/logs/claude.jsonl",
               "--model", "claude-opus-5-5", "--handover", f"{R}/handover", "--model-settings",
               CLAUDE_SETTINGS, "--think", "on", "--minutes", "480", "--turns", "0",
               "--command-seconds", "300", "--checkers", "--max-context", "1000000",
               "--temperature", "1.0", "--top-p", "0.95", "--carry-on"]
# server-job gives the folder of --who to the account that runs the job, so never the one our release is in.
THE_JOB = ["--who", "model-bench-tools-runs", "--name", "round-a1b2c3-claude"]
START = ["start", *THE_JOB, "--limit", "9h", "--", *CLAUDE_LINE]
WAIT = ["wait", *THE_JOB]
STATUS = ["status", *THE_JOB, "--json"]
RUNNING = {"who": "model-bench-tools-runs", "name": "round-a1b2c3-claude", "state": "running", "started": "2026-12-06T17:30:05Z", "ended": None,
           "exit": None, "signal": None, "stopped": None}


@pytest.fixture
def with_claude(bench):
    folder = bench / "bench" / "round één"
    (folder / "round.conf").write_text(CLAUDE_ROUND, encoding="utf-8")
    attempt = bench / "stub" / "attempts" / "claude-opus-5-5"
    attempt.mkdir(parents=True)
    (attempt / "greet").write_text("#!/bin/sh\necho claude\n", encoding="utf-8")
    (attempt / "README.md").write_text("# claude\n", encoding="utf-8")
    with open(bench / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write(f"CLAUDE_RELAY={os.path.join(STUBS, 'claude-relay')}\n")
    return bench


def relay_line(bench):
    return [os.path.join(STUBS, "claude-relay"), "--handover", f"{R}/handover", "--log",
            str(bench / "work" / "claude-relay.jsonl"), "--budget", "20", "--model",
            "claude-opus-5-5", "--effort", "high", "--settings", str(bench / "machine.conf")]


def job_calls(tmp_path):
    """Each call of server-job, less its settings."""
    return [call[3:] for call in calls(tmp_path) if call[0] == "server-job"]


def test_a_dry_run_says_claudes_job_and_its_relay(with_claude, capsys):
    assert run(with_claude, "--dry-run") == 0
    out = capsys.readouterr().out
    job = [tool(with_claude, "server-job"), "--settings", "/invented/servers.conf"]
    assert ("would run claude on the server, holding no card, its turns answered by claude-relay on this Mac:\n"
            f"  {' '.join(map(shlex.quote, job + START))}\n"
            f"  {' '.join(map(shlex.quote, relay_line(with_claude)))}\n"
            f"  {' '.join(map(shlex.quote, job + WAIT))}\n") in out
    assert not (with_claude / "stub" / "relay.log").exists()


def test_claude_runs_beside_its_relay_and_holds_no_card_and_is_lettered_with_the_others(with_claude, capsys):
    assert run(with_claude) == 0
    assert (with_claude / "stub" / "relay.log").read_text().splitlines() == \
        relay_line(with_claude)[1:]
    assert job_calls(with_claude) == [STATUS, START, WAIT]
    card = [c for c in calls(with_claude) if c[0] == "server-card" and "run" in c]
    assert len(card) == 1 and "alpha-7b" in card[0]
    assert (with_claude / "work" / "claude" / "attempt" / "greet").exists()
    assert "claude-relay: the stand-in started" in \
        (with_claude / "work" / "claude-relay.out").read_text()
    key = json.loads((with_claude / "keys" / "key-C-D.json").read_text())
    assert sorted(os.path.basename(os.path.dirname(path)) for path in key.values()) == [
        "alpha-7b", "claude"]
    assert "claude: running on the server, holding no card, its turns answered by claude-relay" in \
        capsys.readouterr().out


def test_with_run_as_claudes_job_is_started_as_that_account(with_claude):
    with open(with_claude / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write("RUN_AS=miao\nSERVER=aws\n")
    assert run(with_claude) == 0
    found = [call[1:] for call in calls(with_claude) if call[0] == "server-job"]
    head = ["--settings", "/invented/servers.conf", "--server", "aws"]
    assert found == [[*head, *STATUS], [*head, "start", *THE_JOB, "--limit", "9h", "--run-as", "miao", "--", *CLAUDE_LINE], [*head, *WAIT]]


def lose_the_connection(tmp_path, capsys):
    """A first run whose wait lost the server while Claude's job went on there."""
    cut = will_end(tmp_path, "claude-opus-5-5", '{"t": 9.0, "event": "answer", "turn": 1}\n')
    (tmp_path / "stub" / "job-wait-exit").write_text("203")
    assert run(tmp_path) == 23
    assert capsys.readouterr().err.endswith(
        "round: the connection to the server was lost while claude ran (server-job exit 203): its job goes on there, waiting for its relay. When the "
        "server can be reached again, run round again: it goes on with the same job.\n")
    cut.unlink()
    (tmp_path / "stub" / "job-wait-exit").unlink()
    (tmp_path / "stub" / "calls.log").unlink()
    (tmp_path / "stub" / "relay.log").unlink()


def test_a_job_of_claudes_that_still_runs_is_gone_on_with_and_not_started_again(with_claude, capsys):
    lose_the_connection(with_claude, capsys)
    (with_claude / "stub" / "job-status.json").write_text(json.dumps(RUNNING))
    (with_claude / "stub" / "job-log-ends").write_text(f"{R}/logs/claude.jsonl")
    assert run(with_claude) == 0
    assert job_calls(with_claude) == [STATUS, WAIT]
    assert (with_claude / "stub" / "relay.log").read_text().splitlines() == relay_line(with_claude)[1:]
    assert "claude: its job of an earlier run still runs on the server: going on with it" in capsys.readouterr().out
    assert sorted(os.listdir(with_claude / "out")) == ["C", "D", "SUMS-C-D.txt"]


def test_a_job_of_claudes_that_has_ended_meanwhile_is_brought_home_with_nothing_started(with_claude, capsys):
    (with_claude / "stub" / "job-wait-exit").write_text("203")
    assert run(with_claude) == 23
    (with_claude / "stub" / "calls.log").unlink()
    (with_claude / "stub" / "job-status.json").write_text(json.dumps({**RUNNING, "state": "ended", "exit": 0}))
    assert run(with_claude) == 0
    assert job_calls(with_claude) == [STATUS]


@pytest.mark.parametrize("code, said", [
    (124, ("claude's job was ended before its attempt was: at LIMIT (9h), or by server-job stop. Give LIMIT more room than MINUTES if that is why, "
          "then run round again to carry on.")),
    (243, "the server restarted while claude ran: nothing is lost; run round again to carry on."),
    (6, "claude's job did not end its attempt (exit 6): see the messages above, and {output}; run round again to carry on from where it got."),
])
def test_a_job_of_claudes_that_ends_early_is_said_and_carried_on(with_claude, capsys, code, said):
    exits = with_claude / "stub" / "run-exit-claude-opus-5-5"
    exits.write_text(str(code))
    assert run(with_claude) == 27
    output = shlex.join([tool(with_claude, "server-job"), *S, "output", "--who", "model-bench-tools-runs", "--name", "round-a1b2c3-claude"])
    assert capsys.readouterr().err.endswith(f"round: {said.replace('{output}', output)}\n")
    assert not (with_claude / "work" / "claude").exists()
    exits.unlink()
    assert run(with_claude) == 0
    log = (with_claude / "work" / "claude" / "log.jsonl").read_text(encoding="utf-8")
    assert [json.loads(line)["event"] for line in log.splitlines()] == ["start", "resume", "end"]


@pytest.mark.parametrize("verb, code, exit_code, said", [
    ("status", 200, 22, ("server-tools refused the server or its settings (server-job exit 200): see its message above, and check "
                        "/invented/servers.conf.")),
    ("status", 203, 23, ("the server cannot be reached (server-job exit 203): it may be stopped, or its address in /invented/servers.conf out of date; "
                        "round never starts a server.")),
    ("status", 241, 27, "server-job could not say whether claude's job runs (exit 241): see its message above. Nothing was started."),
    ("start", 241, 27, "it is not known that claude's job was started (server-job exit 241): see its message above. Nothing was asked of Claude; run round again."),
    ("start", 203, 27, "it is not known that claude's job was started (server-job exit 203): see its message above. Nothing was asked of Claude; run round again."),
])
def test_a_job_of_claudes_that_cannot_be_looked_for_or_started_starts_no_relay(with_claude, capsys, verb, code, exit_code, said):
    (with_claude / "stub" / f"job-{verb}-exit").write_text(str(code))
    assert run(with_claude) == exit_code
    assert capsys.readouterr().err.endswith(f"round: {said}\n")
    assert not (with_claude / "stub" / "relay.log").exists()


def test_a_status_of_claudes_job_that_cannot_be_read_starts_nothing(with_claude, capsys):
    (with_claude / "stub" / "job-status.json").write_text("going well")
    assert run(with_claude) == 27
    assert "server-job could not say whether claude's job runs" in capsys.readouterr().err
    assert job_calls(with_claude) == [STATUS]


def test_server_job_must_be_there_for_claude_and_only_for_claude(with_claude, bench, capsys):
    (with_claude / "server tools" / "server-job").unlink()
    assert run(with_claude, "--dry-run") == 20
    assert "server-tools' server-job is not in" in capsys.readouterr().err
    folder = with_claude / "bench" / "round één"
    (folder / "round.conf").write_text(ROUND, encoding="utf-8")
    assert run(with_claude, "--dry-run") == 0


def test_a_relay_that_fails_is_named_with_its_output(with_claude, capsys):
    (with_claude / "stub" / "relay-exit").write_text("23")
    assert run(with_claude) == 0
    assert (f"claude-relay ended with exit 23: see {with_claude / 'work' / 'claude-relay.out'}"
            in capsys.readouterr().err)


def test_a_relay_still_running_after_the_job_is_stopped(with_claude, capsys, monkeypatch):
    monkeypatch.setattr(round_module, "RELAY_GRACE", 0.2)
    (with_claude / "stub" / "relay-sleep").write_text("30")
    assert run(with_claude) == 0
    assert "claude-relay was still running two minutes after the job: stopped" in \
        capsys.readouterr().err


@pytest.mark.parametrize("change, problem", [
    (("CLAUDE_BUDGET=20\n", ""), "CLAUDE_BUDGET is missing (claude is in MODELS)"),
    (("CLAUDE_EFFORT=high", "CLAUDE_EFFORT=extreme"),
     "CLAUDE_EFFORT is 'extreme': give low, medium, high, xhigh or max"),
    (("CLAUDE_BUDGET=20", "CLAUDE_BUDGET=lots"),
     "CLAUDE_BUDGET is 'lots': give the most the attempt may cost, in US dollars, more than 0"),
    (("MODELS=alpha-7b claude", "MODELS=alpha-7b beta.q4"),
     "CLAUDE_MODEL is given, but claude is not in MODELS"),
])
def test_claudes_settings_are_checked(with_claude, capsys, change, problem):
    folder = with_claude / "bench" / "round één"
    (folder / "round.conf").write_text(CLAUDE_ROUND.replace(*change), encoding="utf-8")
    assert run(with_claude, "--dry-run") == 2
    assert capsys.readouterr().err == (f"round: {folder / 'round.conf'}: {problem}; fix the "
                                       "round's settings and run again.\n")


def test_claudes_job_has_no_given_or_checkers_when_the_round_has_none(with_claude, capsys):
    folder = with_claude / "bench" / "round één"
    for name in os.listdir(folder / "given"):
        os.remove(folder / "given" / name)
    os.rmdir(folder / "given")
    (folder / "round.conf").write_text(CLAUDE_ROUND.replace("CHECKERS=yes", "CHECKERS=no"),
                                       encoding="utf-8")
    assert run(with_claude, "--dry-run") == 0
    line = next(line for line in capsys.readouterr().out.splitlines() if "--handover" in line
            and "server-job" in line)
    assert "--given" not in line and "--checkers" not in line


RUN_AS = ["--settings", "/invented/servers.conf", "--run-as", "miao"]


def card_verb(call):
    """The verb of a server-card call: the first word after the flags (each a flag and its value)."""
    words = call[1:]
    at = 0
    while words[at].startswith("--"):
        at += 2
    return words[at]


def test_with_run_as_every_server_copy_and_every_card_run_and_status_is_run_as_that_account(bench):
    with open(bench / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write("RUN_AS=miao\n")
    assert run(bench) == 0
    found = calls(bench)
    assert [call for call in found if call[0] == "server-copy"] == [
        ["server-copy", *RUN_AS, "put", EndsWith("/" + ID), "/data/work/model-bench-tools/rounds"],
        ["server-copy", *RUN_AS, "--json", "ls", f"{R}/logs"],
        ["server-copy", *RUN_AS, "get", f"{R}/logs/alpha-7b.jsonl", SCRATCH],
        ["server-copy", *RUN_AS, "get", f"{R}/home/alpha-7b", SCRATCH],
        ["server-copy", *RUN_AS, "--json", "ls", f"{R}/logs"],
        ["server-copy", *RUN_AS, "get", f"{R}/logs/beta.q4.jsonl", SCRATCH],
        ["server-copy", *RUN_AS, "get", f"{R}/home/beta.q4", SCRATCH],
        ["server-copy", *RUN_AS, "--who", "model-bench-tools", "rm", R]]
    card = [call for call in found if call[0] == "server-card"]
    heads = [call[1:call.index(verb)] for call in card for verb in [card_verb(call)]
             if verb in ("run", "status")]
    assert len(heads) >= 4 and all(head == RUN_AS for head in heads)
    assert all("--run-as" not in call for call in card if card_verb(call) == "services")


def test_a_dry_run_with_run_as_says_the_copy_and_the_card_run_are_run_as_that_account(bench, capsys):
    with open(bench / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write("RUN_AS=miao\nSERVER=aws\n")
    assert run(bench, "--dry-run") == 0
    out = capsys.readouterr().out
    copy = " ".join(shlex.quote(word) for word in [
        tool(bench, "server-copy"), "--settings", "/invented/servers.conf", "--server", "aws",
        "--run-as", "miao", "put", "TEMP/" + ID, "/data/work/model-bench-tools/rounds"])
    assert f"  {copy}\n" in out
    card = [shlex.split(line) for line in out.splitlines() if "server-card" in line]
    runs = [words for words in card if "run" in words]
    assert runs and all(words[words.index("run") - 2:words.index("run")] == ["--run-as", "miao"]
                        for words in runs)
    assert all("--run-as" not in words for words in card if "run" not in words)


def test_without_run_as_no_card_call_and_no_copy_has_a_run_as(bench):
    assert run(bench) == 0
    assert all("--run-as" not in call for call in calls(bench))


def test_services_is_the_one_card_call_that_is_not_run_as_that_account(bench):
    with open(bench / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write("RUN_AS=miao\n")
    assert run(bench) == 0
    assert [call for call in calls(bench) if call[0] == "server-card" and call[3] == "services"] == [
        ["server-card", *S, "services", "--json"]]


def test_card_refusing_a_call_not_run_as_the_account_lets_a_round_with_run_as_through(bench):
    (bench / "stub" / "require-run-as").write_text("", encoding="utf-8")
    with open(bench / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write("RUN_AS=miao\n")
    assert run(bench) == 0
    assert len(list((bench / "out").glob("SUMS-*.txt"))) == 1


def test_a_round_stopped_by_card_exit_134_is_carried_on_with_run_as_in_the_same_work_folder(bench, capsys):
    (bench / "stub" / "require-run-as").write_text("", encoding="utf-8")
    assert run(bench) != 0
    assert "(exit 134)" in capsys.readouterr().err
    assert not list((bench / "out").glob("SUMS-*.txt"))
    with open(bench / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write("RUN_AS=miao\n")
    assert run(bench) == 0
    assert len(list((bench / "out").glob("SUMS-*.txt"))) == 1


def test_a_job_card_refused_at_run_is_queued_afresh_not_resumed_when_the_round_is_run_again_with_run_as(bench, capsys):
    (bench / "stub" / "require-run-as").write_text("run\n", encoding="utf-8")
    assert run(bench) != 0
    assert "(exit 134)" in capsys.readouterr().err
    with open(bench / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write("RUN_AS=miao\n")
    assert run(bench) == 0
    runs = [call for call in calls(bench) if call[0] == "server-card" and "run" in call]
    assert [call for call in runs if "--resume" in call] == []
    assert [call[1:call.index("run")] for call in runs[1:]] == [RUN_AS] * 2
    assert len(list((bench / "out").glob("SUMS-*.txt"))) == 1


# --- an attempt cut short is carried on, never lettered (Request 58, point 1) ---

def the_real_log(tmp_path, answers, **changes):
    """The lines the real attempt logs when its model gives these answers. changes: to its end event, None taking a field out."""
    from test_attempt import Clock, Model

    from modelbenchtools.attempt import main as attempt

    here = tmp_path / "a real attempt"
    here.mkdir()
    (here / "attempt.conf").write_text(f"BWRAP=/usr/bin/true\nCHECKERS={here}\nPYTHON_SAID=3.14\n", encoding="utf-8")
    (here / "task.md").write_text("# Task\n", encoding="utf-8")
    attempt(["--settings", str(here / "attempt.conf"), "--task", str(here / "task.md"), "--dir", str(here / "work"), "--log",
             str(here / "log.jsonl"), "--model", "invented/beta", "--endpoint", "http://127.0.0.1:1/v1", "--think", "off"],
            ask=Model(answers), clock=Clock(0.0), sleep=lambda _seconds: None)
    events = [json.loads(line) for line in (here / "log.jsonl").read_text(encoding="utf-8").splitlines()][1:]
    events[-1] = {key: value for key, value in {**events[-1], **changes}.items() if value is not None}
    return "".join(json.dumps(event) + "\n" for event in events)


def will_end(bench, model, text):
    path = bench / "stub" / f"run-end-{model}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("changes", [{}, {"why": None}])  # the second: an attempt of an earlier release, whose end does not say why
def test_an_attempt_whose_model_was_gone_is_carried_on_and_not_lettered_as_it_was(bench, tmp_path, capsys, changes):
    gone = will_end(bench, "invented/beta", the_real_log(tmp_path, ['<write path="a">x</write>', OSError("gone")], **changes))
    exits = fail_run(bench, "invented/beta", 6)
    assert run(bench) == 27
    gone.unlink()
    exits.unlink()
    capsys.readouterr()
    assert run(bench) == 0
    printed = capsys.readouterr().out
    assert "beta.q4: carrying on on the card from where it got (--resume)\n" in printed
    assert "ended while round was away" not in printed
    kept = [json.loads(line) for line in (bench / "work" / "beta.q4" / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [event["event"] for event in kept][-3:] == ["end", "resume", "end"]


@pytest.mark.parametrize("last", ["done", "turns", "minutes", "stuck"])
def test_an_attempt_that_came_to_its_own_end_or_a_limit_is_brought_home(bench, last):
    will_end(bench, "invented/beta", json.dumps({"t": 9.0, "event": "end", "why": last, "turn": 3, "minutes": 1.5}) + "\n")
    assert run(bench) == 0
    assert sorted(os.listdir(bench / "out")) == ["C", "D", "SUMS-C-D.txt"]


def test_claude_stopped_at_its_budget_is_not_lettered_and_carries_on_once_it_is_raised(with_claude, capsys):
    stop = "the budget of USD 20 is reached (USD 20.10 spent)"
    ends = will_end(with_claude, "claude-opus-5-5", "".join(json.dumps(event) + "\n" for event in (
        {"t": 9.0, "event": "stopped", "turn": 3, "why": stop}, {"t": 9.0, "event": "end", "why": "stopped", "turn": 3, "minutes": 1.5})))
    assert run(with_claude) == 27
    assert capsys.readouterr().err.endswith(
        f"round: claude's attempt was cut short (stopped: {stop}), so it is not lettered; it is still on the server. Raise CLAUDE_BUDGET if "
        "that is why, then run round again: it carries on from where it got.\n")
    assert os.listdir(with_claude / "out") == [] and not (with_claude / "work" / "claude").exists()
    ends.unlink()
    conf = with_claude / "bench" / "round één" / "round.conf"
    conf.write_text(CLAUDE_ROUND.replace("CLAUDE_BUDGET=20", "CLAUDE_BUDGET=40"), encoding="utf-8")
    assert run(with_claude) == 0
    assert sorted(os.listdir(with_claude / "out")) == ["C", "D", "SUMS-C-D.txt"]


def test_an_attempt_cut_short_that_an_earlier_release_brought_home_is_not_lettered(bench, capsys):
    exits = fail_run(bench, "invented/beta", 6)
    assert run(bench) == 27
    exits.unlink()
    home = bench / "work" / "beta.q4"
    (home / "attempt").mkdir(parents=True)
    (home / "log.jsonl").write_text('{"event": "start"}\n' + '{"event": "error"}\n' * 6 + '{"event": "end", "turn": 1, "minutes": 1.0}\n',
                                    encoding="utf-8")
    assert run(bench) == 27
    assert capsys.readouterr().err.endswith(
        f"round: beta.q4's attempt in {home} was cut short (gave up), so it is not lettered. Move that folder away and run round again: it "
        "carries on if the attempt is still on the server, and else runs it anew.\n")
    assert os.listdir(bench / "out") == []


# --- One relay at a time, and a round that sees it end (PLAN.md, "One relay at a time for Claude's attempt") ---


def stub_says(tmp_path, name, text):
    (tmp_path / "stub" / name).write_text(text, encoding="utf-8")


def is_gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def wait_until(holds, seconds=20):
    until = time.monotonic() + seconds
    while not holds():
        assert time.monotonic() < until, "waited in vain"
        time.sleep(0.02)


def number_in(path):
    """The process number a stand-in wrote there, or None before it is there whole."""
    text = path.read_text() if path.exists() else ""
    return int(text) if text.endswith("\n") else None


@contextlib.contextmanager
def round_under_way(tmp_path):
    """round as a program of its own, in the middle of Claude's attempt; its relay's process number."""
    stub_says(tmp_path, "relay-sleep", "30")
    stub_says(tmp_path, "job-waits-for", "never")
    process = subprocess.Popen([sys.executable, os.path.join(CHECKOUT, "round"), *arguments(tmp_path)], stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, text=True)
    try:
        both = [tmp_path / "stub" / "relay-pid", tmp_path / "stub" / "job-wait-pid"]
        wait_until(lambda: all(map(number_in, both)))
        yield process, *map(number_in, both)
    finally:
        process.terminate()
        process.communicate()


@pytest.mark.parametrize("number, code", [(signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGHUP, 129)])
def test_a_round_asked_to_end_ends_its_relay_too_and_says_that_claudes_job_goes_on(with_claude, number, code):
    with round_under_way(with_claude) as (process, relay, waits):
        process.send_signal(number)
        _, err = process.communicate(timeout=20)
        assert process.returncode == code
        assert err.endswith("round: stopped, and claude-relay with it. Claude's job goes on on the server, waiting for its answers: run round again, and "
                            "it goes on with the same job.\n")
        assert is_gone(relay) and is_gone(waits)


def test_a_second_round_on_the_same_work_folder_is_refused_and_starts_nothing(with_claude, capsys):
    with round_under_way(with_claude):
        before = calls(with_claude)
        assert run(with_claude) == 32
        assert capsys.readouterr() == ("", (f"round: another run of round is at work in {with_claude / 'work'}: wait until it ends, or stop it. "
                                            "Nothing was started.\n"))
        assert calls(with_claude) == before


def test_a_relay_that_would_refuse_ends_the_round_before_any_model_runs(with_claude, capsys):
    stub_says(with_claude, "relay-dry-exit", "5")
    assert run(with_claude) == 29
    assert capsys.readouterr().err == ("round: claude-relay cannot answer Claude's attempt (exit 5): claude-relay: the stand-in was told to refuse. "
                                       "Nothing was sent or started: mend that, then run round again.\n")
    assert (with_claude / "stub" / "relay-dry.log").read_text().splitlines() == [*relay_line(with_claude)[1:], "--dry-run"]
    assert [call for call in calls(with_claude) if "services" not in call] == []


def test_a_relay_is_not_tried_once_claudes_attempt_is_home(with_claude, capsys):
    exits = fail_run(with_claude, "invented/alpha", 6)
    conf = with_claude / "bench" / "round één" / "round.conf"
    conf.write_text(CLAUDE_ROUND.replace("alpha-7b claude", "claude alpha-7b"), encoding="utf-8")
    assert run(with_claude) == 27
    exits.unlink()
    assert (with_claude / "stub" / "relay-dry.log").exists()
    stub_says(with_claude, "relay-dry-exit", "5")
    assert run(with_claude) == 0


def test_a_relay_that_lost_the_server_is_said_at_once_and_begun_again(with_claude, capsys, monkeypatch):
    monkeypatch.setattr(round_module, "LOOK_EVERY", 0.05)
    stub_says(with_claude, "relay-exits", "23\n23\n")
    stub_says(with_claude, "job-waits-for", "relay-ended-well")
    assert run(with_claude) == 0
    said = ("round: claude-relay lost the server while Claude's job runs there (claude-relay: the stand-in ends with 23); it is begun again. Until it "
            "reaches the server, nobody answers Claude's attempt.\n")
    assert capsys.readouterr().err == said * 2
    assert (with_claude / "work" / "claude-relay.out").read_text().count("the stand-in started") == 3


@pytest.mark.parametrize("code", ["5", "1"])
def test_a_relay_that_ends_for_another_reason_ends_the_round_while_the_job_goes_on(with_claude, capsys, code, monkeypatch):
    monkeypatch.setattr(round_module, "LOOK_EVERY", 0.05)
    stub_says(with_claude, "relay-exits", code + "\n")
    stub_says(with_claude, "job-waits-for", "never")
    assert run(with_claude) == 29
    assert capsys.readouterr().err == (
        f"round: claude-relay ended (exit {code}) while Claude's job runs on the server: claude-relay: the stand-in ends with {code}. (Its output is in "
        f"{with_claude / 'work' / 'claude-relay.out'}.) The job goes on there with nobody to answer it, and gives up after some six hours: mend that, "
        "then run round again, and it goes on with the same job.\n")
    assert is_gone(number_in(with_claude / "stub" / "job-wait-pid"))
    assert job_calls(with_claude) == [STATUS, START, WAIT]


@pytest.mark.parametrize("limit", ["25h", "1441m", "24.5h", "86401s"])
def test_a_limit_that_server_job_does_not_take_is_refused_with_the_settings(with_claude, capsys, limit):
    conf = with_claude / "bench" / "round één" / "round.conf"
    conf.write_text(CLAUDE_ROUND.replace("LIMIT=9h", f"LIMIT={limit}"), encoding="utf-8")
    assert run(with_claude, "--dry-run") == 2
    assert capsys.readouterr().err == (f"round: {conf}: LIMIT is {limit}, and claude is in MODELS: its job may run 24h at most (server-job); fix the "
                                       "round's settings and run again.\n")
    assert calls(with_claude) == []


def test_a_limit_of_a_whole_day_and_a_longer_one_without_claude_are_taken(with_claude):
    conf = with_claude / "bench" / "round één" / "round.conf"
    conf.write_text(CLAUDE_ROUND.replace("LIMIT=9h", "LIMIT=24h"), encoding="utf-8")
    assert run(with_claude, "--dry-run") == 0
    conf.write_text(ROUND.replace("LIMIT=9h", "LIMIT=30h"), encoding="utf-8")
    assert run(with_claude, "--dry-run") == 0




def test_a_relay_that_ended_well_is_begun_again_where_the_job_goes_on(with_claude, capsys, monkeypatch):
    """It told the attempt to stop, say, and the attempt never read it: nobody would answer for hours."""
    monkeypatch.setattr(round_module, "LOOK_EVERY", 0.05)
    monkeypatch.setattr(round_module, "RELAY_GRACE", 0.2)
    stub_says(with_claude, "relay-exits", "0\n")
    stub_says(with_claude, "job-waits-for", "relay-ended-well")
    assert run(with_claude) == 0
    assert capsys.readouterr().err == ("round: claude-relay ended (claude-relay: the stand-in ends with 0), and Claude's job still runs two minutes "
                                       "later; it is begun again.\n")


def test_a_dry_run_tries_the_relay_too(with_claude, capsys):
    stub_says(with_claude, "relay-dry-exit", "5")
    assert run(with_claude, "--dry-run") == 29
    assert "claude-relay cannot answer Claude's attempt (exit 5)" in capsys.readouterr().err
    assert not (with_claude / "work").exists()


# --- Request 110 (gardener): the stand-ins made as true as the real programs ------------------------------




def test_a_service_file_of_another_model_that_card_cannot_use_stops_nothing(bench):
    assert run(bench, "--dry-run") == 0


def test_a_wanted_model_whose_service_file_cannot_be_used_is_refused_with_why(bench, capsys):
    (bench / "stub" / "services.json").write_text(json.dumps({"services": [], "unusable": [
        {"name": "alpha-7b", "why": "alpha-7b.conf has no HEALTH"}]}), encoding="utf-8")
    assert run(bench) == refused(capsys, 25, "alpha-7b cannot be used: alpha-7b.conf has no HEALTH; ask model-manager-tools "
                                             "for its service, or leave it out of MODELS. Nothing was sent.")


def alpha_leaves(bench, lines):
    """Shell lines run in alpha-7b's attempt folder on the server, after it wrote its files."""
    (bench / "stub" / "run-after-invented").mkdir()
    (bench / "stub" / "run-after-invented" / "alpha").write_text(lines, encoding="utf-8")


@pytest.fixture
def closed_folders_opened(bench):
    """A test that leaves a closed folder behind opens it, so that pytest can clear its folder."""
    yield
    subprocess.run(["chmod", "-R", "u+rwx", str(bench)], check=False, stderr=subprocess.DEVNULL)


@pytest.mark.parametrize("left, named", [
    ("ln -s /nowhere/at/all python3", "'python3' (a link)"),
    ("ln -s /bin/sh python3", "'python3' (a link)"),
    ("mkdir venv && ln -s ../nowhere venv/python", "'venv/python' (a link)"),
    ("mkfifo pipe", "'pipe' (not a plain file)"),
])
def test_a_link_a_model_leaves_does_not_keep_its_attempt_on_the_server(bench, capsys, closed_folders_opened, left, named):
    alpha_leaves(bench, left + "\n")
    assert run(bench) == 0
    assert f"alpha-7b: not brought home, and removed with the round's folder: {named}\n" in capsys.readouterr().out
    home = bench / "work" / "alpha-7b" / "attempt"
    assert sorted(os.listdir(home)) == ["README.md", "greet", "notes.txt"]
    assert os.access(home / "greet", os.X_OK)
    assert (bench / "out" / "D" / "greet").exists()


def test_a_folder_the_model_closed_is_opened_and_brought_home(bench, closed_folders_opened):
    alpha_leaves(bench, "mkdir shut && echo kept > shut/inside && chmod 000 shut\n")
    assert run(bench) == 0
    assert (bench / "work" / "alpha-7b" / "attempt" / "shut" / "inside").read_text(encoding="utf-8") == "kept\n"


def test_with_run_as_an_attempt_is_set_apart_as_that_account(bench):
    with open(bench / "machine.conf", "a", encoding="utf-8") as handle:
        handle.write("RUN_AS=miao\n")
    assert run(bench) == 0
    assert [call for call in calls(bench) if call[0] == "server-run"] == [
        set_apart(RUN_AS, R, "alpha-7b"), set_apart(RUN_AS, R, "beta.q4")]


# --- Request 147, second piece: a named settings file, and a round stopped while a card's model runs --------


def test_a_named_settings_file_that_is_not_there_is_refused_and_nothing_started(bench, capsys):
    assert run(bench, "--settings", str(bench / "machin.conf")) == 2
    assert f"no settings file at {bench / 'machin.conf'}" in capsys.readouterr().err
    assert calls(bench) == []


@pytest.mark.parametrize("number, code", [(signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGHUP, 129)])
def test_a_round_asked_to_end_while_a_card_job_runs_says_the_job_goes_on_and_how_to_take_it_off(bench, number, code):
    stub_says(bench, "card-sleeps", "30")
    process = subprocess.Popen([sys.executable, os.path.join(CHECKOUT, "round"), *arguments(bench)], stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, text=True)
    try:
        wait_until(lambda: number_in(bench / "stub" / "card-pid"))
        process.send_signal(number)
        _, err = process.communicate(timeout=20)
    finally:
        process.kill()
        process.communicate()
    assert process.returncode == code
    card = [tool(bench, "server-card"), "--settings", "/invented/servers.conf"]
    queued = next(words for words in calls(bench) if "--name" in words)
    job = queued[queued.index("--name") + 1]
    assert job.startswith("round ") and job.endswith(" alpha-7b")
    assert err.endswith(f"round: stopped. alpha-7b's job may still stand in the card's queue or run there, and it goes on to its end: "
                        f"`{shlex.join([*card, 'status'])}` shows it and `{shlex.join([*card, 'stop'])} JOB` takes it off "
                        f"(the job is named '{job}' there). Run round again once it has ended or is off.\n")
    assert is_gone(number_in(bench / "stub" / "card-pid"))


# --- Request 148, first piece: a paid answer is kept, and nothing blind lies where the marker reads ------------


@pytest.mark.parametrize("flag, name", [("--key", "key.json"), ("--work", "work")])
def test_a_key_or_work_folder_that_lies_in_out_by_its_real_path_is_refused(bench, capsys, flag, name):
    os.symlink(bench / "out", bench / "link")
    words = arguments(bench)
    words[words.index(flag) + 1] = str(bench / "out" / name)
    words[words.index("--out") + 1] = str(bench / "link")
    assert main([*words, "--settings", str(bench / "machine.conf")] if "--settings" not in words else words,
                now=lambda: NOW, rand=rand, shuffle=keep_order) == 2
    assert "is inside --out" in capsys.readouterr().err
    assert calls(bench) == []


def test_a_work_folder_that_cannot_be_made_is_one_line(bench, capsys):
    (bench / "a-file").write_text("", encoding="utf-8")
    words = arguments(bench)
    words[words.index("--work") + 1] = str(bench / "a-file" / "work")
    assert main(words, now=lambda: NOW, rand=rand, shuffle=keep_order) == 2
    assert capsys.readouterr().err.startswith("round: cannot write ")


# --- a model taken out or added between two runs (gardener, 1 January, mend 2) ---

ONE_MODEL = ROUND.replace("MODELS=alpha-7b beta.q4", "MODELS=alpha-7b").replace("LETTERS=C D", "LETTERS=C").replace("OPTIONS_beta.q4=--top-k 20\n", "")


def settings(bench, text):
    (bench / "bench" / "round één" / "round.conf").write_text(text, encoding="utf-8")


def stopped_at_beta(bench, capsys):
    stop = fail_run(bench, "invented/beta", 6)
    assert run(bench) == 27
    stop.unlink()
    capsys.readouterr()
    (bench / "stub" / "calls.log").unlink()


def test_a_model_that_cannot_be_run_is_taken_out_with_its_letter_and_the_round_finished(bench, capsys):
    stopped_at_beta(bench, capsys)
    settings(bench, ONE_MODEL)
    assert run(bench) == 0
    assert sorted(os.listdir(bench / "out")) == ["C", "SUMS-C.txt"]
    assert not [call for call in calls(bench) if "run" in call]
    assert ("beta.q4: taken out of the round; what it left on the server goes with the round's folder\n") in capsys.readouterr().out


def test_a_model_can_be_added_to_a_round_and_keeps_to_it_afterwards(bench, capsys):
    settings(bench, ONE_MODEL)
    stop = fail_run(bench, "invented/alpha", 6)
    assert run(bench) == 27
    stop.unlink()
    settings(bench, ROUND)
    stop = fail_run(bench, "invented/beta", 6)
    capsys.readouterr()
    assert run(bench) == 27
    assert "beta.q4: added to the round\n" in capsys.readouterr().out
    stop.unlink()
    settings(bench, ROUND.replace("--top-k 20", "--top-k 40"))
    assert run(bench) == 30
    assert "OPTIONS_beta.q4 was --top-k 20 and is --top-k 40" in capsys.readouterr().err


def test_a_model_taken_out_comes_back_only_as_it_was(bench, capsys):
    stop = fail_run(bench, "invented/alpha", 6)
    assert run(bench) == 27
    settings(bench, ONE_MODEL)
    assert run(bench) == 27
    stop.unlink()
    settings(bench, ROUND.replace("--top-k 20", "--top-k 40"))
    capsys.readouterr()
    assert run(bench) == 30
    assert "OPTIONS_beta.q4 was --top-k 20 and is --top-k 40" in capsys.readouterr().err


@pytest.mark.parametrize("old,new,said", [
    ("MODELS=alpha-7b beta.q4\nLETTERS=C D", "MODELS=beta.q4\nLETTERS=D", "alpha-7b has its answer at home and is not in MODELS"),
    ("LETTERS=C D", "LETTERS=E D", "the letter of alpha-7b was C and is E"),
])
def test_a_model_with_an_answer_keeps_its_place_and_letter(bench, capsys, old, new, said):
    stopped_at_beta(bench, capsys)
    settings(bench, ROUND.replace(old, new))
    assert run(bench) == 30
    assert said in capsys.readouterr().err
    assert os.listdir(bench / "out") == []


def test_a_model_is_not_taken_out_while_its_job_is_on_the_card(bench, capsys):
    stopped_at_beta(bench, capsys)
    job = {"id": 9, "who": "model-bench-tools", "name": "round a1b2c3 beta.q4", "command": []}
    (bench / "stub" / "status.json").write_text(json.dumps({"reservation": None, "running": job, "waiting": [], "ended": []}), encoding="utf-8")
    settings(bench, ONE_MODEL)
    assert run(bench) == 26
    assert os.listdir(bench / "out") == []


# --- what a cut or the Finder leaves behind (gardener, 1 January, small ones) ---

def half_a_record(bench):
    (bench / "work").mkdir()
    (bench / "work" / "round.json.new").write_text('{"id": ', encoding="utf-8")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_record_left_half_written_by_a_cut_run_does_not_stop_the_round(bench):
    half_a_record(bench)
    assert run(bench) == 0
    assert sorted(os.listdir(bench / "work")) == ["alpha-7b", "beta.q4", "round.json"]
    assert json.loads((bench / "work" / "round.json").read_text(encoding="utf-8"))["server_folder"] == R


def test_half_a_record_beside_other_things_does_not_make_work_this_rounds(bench, capsys):
    half_a_record(bench)
    (bench / "work" / "other.txt").write_text("", encoding="utf-8")
    assert run(bench) == refused(capsys, 2, f"--work {bench / 'work'} holds other things and no "
                                            "round.json: give a new folder, or the one an earlier "
                                            "run of this round used.")


def finder_looks_into_given(bench, data):
    (bench / "bench" / "round één" / "given" / ".DS_Store").write_bytes(data)


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_finders_own_file_in_given_is_not_sent(bench, capsys):
    finder_looks_into_given(bench, b"\x00\x00\x00\x01Bud1")
    fail_run(bench, "invented/alpha", 6)
    assert run(bench) == 27
    assert os.listdir(bench / "stub" / "server" / R.lstrip("/") / "given") == ["test_given.py"]
    assert "sent task.md, 1 given file and attempt.conf" in capsys.readouterr().out


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_dry_run_does_not_count_the_finders_own_file(bench, capsys):
    finder_looks_into_given(bench, b"one")
    assert run(bench, "--dry-run") == 0
    assert "task.md, 1 given file and attempt.conf" in capsys.readouterr().out


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_finders_own_file_appearing_does_not_change_a_round_that_has_begun(bench, capsys):
    stopped_at_beta(bench, capsys)
    finder_looks_into_given(bench, b"one")
    assert run(bench) == 0


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_round_that_recorded_the_finders_own_file_still_goes_on(bench, capsys):
    stopped_at_beta(bench, capsys)
    record = bench / "work" / "round.json"
    began = json.loads(record.read_text(encoding="utf-8"))
    began["began"]["files"]["given/.DS_Store"] = "0" * 64
    record.write_text(json.dumps(began), encoding="utf-8")
    assert run(bench) == 0
