"""An invented replay for replay's tests (PLAN.md, "replay"): two jam tasks, a coder and a Claude. Nothing here comes from
a real repository or test bank (CLAUDE.md, rule L1)."""

import json
import os
import shutil
import time

from conftest import OWN_PLUGINS, STUBS, say_where_the_claude_stand_in_keeps
from tasks import GOOD, make_task, set_key, write

LMT_CODE = os.path.join(STUBS, "in-house-tools", "lmt-code")
CLAUDE = os.path.join(STUBS, "claude")
TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Where the release is on the server (test_on_server.py).
FOLDER = "/data/work/model-bench-tools"

VALUES = {
    "MAKERS": "flash small", "MENDS": "2", "WHO": "jam-bench",
    "KIND_flash": "coder", "SERVICE_flash": "flash-svc", "LIMIT_flash": "9m",
    "KIND_small": "claude", "MODEL_small": "claude-invented-1", "EFFORT_small": "medium", "CALL_USD_small": "0.50",
    "LMT_CODE": LMT_CODE, "LMT_PROFILES": "~/profiles.conf", "CARD_SECONDS_CEILING": "3600",
    "USD_CEILING": "5", "CLAUDE": CLAUDE,
}


def write_conf(folder, **changes):
    """replay.conf with VALUES, but for changes; a change to None leaves the key out."""
    values = {**VALUES, **changes}
    path = folder / "replay.conf"
    path.write_text("# An invented replay\n" + "".join(
        f"{key}={value}\n" for key, value in values.items() if value is not None), encoding="utf-8")
    return path


def prove(folder):
    """A proof of the task as it is now, written as exam prove writes it, with no test run."""
    from modelbenchtools.task import read_task, task_sum

    results = folder / "results" / "prove" / "20261224T120000Z"
    shutil.rmtree(folder / "results", ignore_errors=True)
    results.mkdir(parents=True)
    (results / "summary.json").write_text(json.dumps(
        {"proven": True, "task": task_sum(read_task(str(folder)))}), encoding="utf-8")


def make_past_task(folder):
    make_task(folder, kept_back=True)
    set_key(folder, "MAY_CHANGE", "jam/spread.py")
    write(folder, {"task.md": "Add jars(grams) to jam/spread.py.\n", "shown": "tests/test_jars.py\njam/__init__.py\n"})
    prove(folder)


def make_replay(folder, **changes):
    folder.mkdir(parents=True)
    for name in ("jam-jars", "jam-lids"):
        make_past_task(folder / "tasks" / name)
    write(folder, {"wrapper.md": "Change the files you are asked to.\n", "mend.md": "This is still wrong.\n"})
    write_conf(folder, **changes)
    return folder


SERVICES = {"services": [{"name": "flash-svc", "endpoint": "http://127.0.0.1:8000/v1", "model": "flash"}],
            "unusable": [{"name": "broken-svc", "why": "its files are gone"}]}


class Bench:
    def __init__(self, folder, work, home, stub):
        self.folder, self.work, self.home, self.stub = folder, work, home, stub

    def replay(self, *arguments, **keywords):
        from modelbenchtools.replay import main

        return main([str(self.folder), "--work", str(self.work), *arguments], home=str(self.home), **keywords)

    def dry(self, *arguments):
        return self.replay("--dry-run", *arguments)

    def steer(self, name, text):
        (self.stub / name).write_text(text, encoding="utf-8")

    def until_the_coder_began(self, _seconds):
        """In place of the pause between two of a coder's jobs: until the stand-in begun last has its number, so that the next one's is the next."""
        with open(self.work / "card.jsonl", encoding="utf-8") as handle:
            begun = sum("cap" in json.loads(line) for line in handle)
        for _try in range(2000):
            if (self.stub / f"coder-rounds-{begun}.log").exists():
                return
            time.sleep(0.005)
        raise AssertionError(f"the coder's run {begun} never began")

    def server(self, **changes):
        from modelbenchtools import about

        found = {"code": "0" * 64, "task_code": about.code_sum(names=about.TASK_CODE), "machine": "invented",
                 "system": "Linux 7 x86_64", "sandbox": "/usr/bin/bwrap", "python": "3.14.4", "checkers": {}}
        self.steer("about.json", json.dumps({**found, **changes}))

    def calls(self):
        """Every call of a server tool, less this machine's settings."""
        log = self.stub / "calls.log"
        text = log.read_text(encoding="utf-8") if log.exists() else ""
        return [call.split("\n")[:-1] for call in text.split("--- ")[1:]]


def make_bench(tmp_path, monkeypatch):
    """A replay in a folder with an awkward name, a stand-in server with the release installed, this machine's settings."""
    from modelbenchtools import replayrun

    stub = tmp_path / "stub"
    installed = stub / ("server" + FOLDER)
    (installed / "current").mkdir(parents=True)
    os.symlink(os.path.join(STUBS, "server-tools", "release-exam"), installed / "current" / "exam")
    monkeypatch.setenv("ROUND_STUB", str(stub))
    say_where_the_claude_stand_in_keeps(stub, monkeypatch)
    monkeypatch.setenv("PATH", os.path.join(STUBS, "git") + os.pathsep + os.environ["PATH"])
    home = tmp_path / "home"
    home.mkdir()
    (home / ".model-bench-tools.conf").write_text(
        f"SERVER_TOOLS={os.path.join(STUBS, 'server-tools')}\nSERVER=invented\nRUN_AS=miao\nPYTHON_SAID=3.14\n"
        "CHECKERS_SAID=ruff 0.17.6 pylint 3.3.9\n", encoding="utf-8")
    (home / "profiles.conf").write_text("[serve]\n", encoding="utf-8")
    made = Bench(make_replay(tmp_path / "it's a \"replay\" $HOME é"), tmp_path / "work", home, stub)
    made.steer("git-head", "f0968251aa00f0968251aa00f0968251aa00f096\n")
    made.steer("services.json", json.dumps(SERVICES))
    made.server()
    monkeypatch.setattr(replayrun, "pause", made.until_the_coder_began, raising=False)
    return made

# An answer with a fault: its jars come one short.
WRONG = GOOD.replace("+ 299", "+ 0")
FAULTS = "# What is still wrong\n\nThese tests should pass with the change, and do not:\n\n- `tests/test_jars.py::test_jars[100-1]` (failed)\n"


def marked_by_content(bench, monkeypatch):
    """In place of exam on-server: GOOD passes, anything else has a fault, in which its lines "# try ..." are named. exam receive is the real one. bench.exam_ends holds the exits of
    the markings that shall fail, by their number (1, 2, ...); bench.marked lists each marking's (task, letter)."""
    from modelbenchtools import replaymark
    from modelbenchtools.cli import main

    bench.exam_ends, bench.marked = {}, []

    def exam(words, now, home):
        assert home == str(bench.home)
        if words[0] == "receive":
            return main(words, now=now, home=home)
        assert words[:2] == ["on-server", "run"] and words[4:] == ["--settings", str(bench.home / ".model-bench-tools.conf")]
        folder, letter = words[2:4]
        bench.marked.append((os.path.basename(folder), letter))
        code = bench.exam_ends.get(len(bench.marked), 0)
        return code if code not in (0, 5) else mark_by_content(folder, letter, now, code)

    monkeypatch.setattr(replaymark, "exam", exam)


def mark_by_content(folder, letter, now, code=0):
    from modelbenchtools.run import new_results_folder

    with open(os.path.join(folder, "attempts", letter, "jam", "spread.py"), encoding="utf-8") as handle:
        text = handle.read()
    passes = text == GOOD
    results = new_results_folder(folder, letter, now)
    if not passes:
        with open(os.path.join(results, "faults-for-the-maker.md"), "x", encoding="utf-8") as handle:
            handle.write(FAULTS + "".join(line + "\n" for line in text.splitlines() if line.startswith("# try")))
    failing = {} if passes else {"tests/test_jars.py::test_jars[100-1]": "failed"}
    summary = {"letter": letter, "passes": passes,
               "suite": {"given": {"pass": ["one", "two"], "fail": failing, "unsteady": []}, "broken": {}, "problem": ""},
               "kept_back": {"problem": "", "pass": 0, "fail": 1, "unsteady": 0}, "form": None,
               "faults_for_the_maker": None if passes else "faults-for-the-maker.md", "run_again": []}
    with open(os.path.join(results, "summary.json"), "x", encoding="utf-8") as handle:
        json.dump(summary, handle)
    print(f"{letter}: marked by the stand-in")
    return code


FIVE = ["Edit", "Glob", "Grep", "Read", "Write"]


def said(usd=0.02, tools=FIVE, servers=(), plugins=OWN_PLUGINS, subtype="success", start=True, message=True, end=True, model="claude-invented-1", before=""):
    """What a headless Claude prints: its start, one message, its result; of the shape seen by hand on 24 December 2026. before: what comes
    before all that."""
    lines = []
    if start:
        lines.append({"type": "system", "subtype": "init", "cwd": "/private/invented", "tools": list(tools),
                      "mcp_servers": list(servers), "plugins": plugins, "model": model, "permissionMode": "acceptEdits",
                      "claude_code_version": "2.1.332"})
    if message:
        lines.append({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Done."}]}})
    if end:
        lines.append({"type": "result", "subtype": subtype, "is_error": subtype != "success", "num_turns": 3, "result": "Done.",
                      "total_cost_usd": usd, "permission_denials": [{"tool_name": "Read"}],
                      "usage": {"input_tokens": 46, "cache_creation_input_tokens": 9492, "cache_read_input_tokens": 233270,
                                "output_tokens": 3796}})
    return before + "".join(json.dumps(line) + "\n" for line in lines)


def claude_will(bench, number, files=None, exit_code=None, **what):
    """Run number of the stand-in for Claude: the files it writes in its folder, what it prints, how it ends."""
    if files:
        write(bench.stub / f"answer-{number}", files)
    bench.steer(f"reply-{number}.json", said(**what))
    if exit_code is not None:
        bench.steer(f"exit-{number}", str(exit_code))


def claude_runs(bench):
    path = bench.stub / "count"
    return int(path.read_text(encoding="utf-8")) if path.exists() else 0


def coder_will(bench, number, module=GOOD, exit_code=0, said="", mended=0, record=True, **line):
    """Run number of the stand-in for lmt-code: the changed module it writes, the line it adds to its record, what it says, how it
    ends. The record's keys are those of real records seen on 24 December 2026; the values are invented."""
    if module is not None:
        write(bench.stub / f"coder-answer-{number}", {f"round-{mended + 1}/spread.py": module})
    if record:
        found = {"time": "2026-12-06T17:32:00Z", "tool": "lmt-code", "step": "mend" if mended else "write", "round": mended + 1,
                 "service": "flash-svc", "model": "flash", "sampling": {"seed": 57, "temperature": 0.6}, "think": False,
                 "format": "marks", "card_job": 41, "waited_s": 61.5, "ran_s": 84.2, "answer_s": 80.1, "tokens_in": 1200, "tokens_out": 300,
                 "usable": True, "unusable": None, "parses": True, "undefined": [], "exit": exit_code, **line}
        bench.steer(f"coder-record-{number}", json.dumps(found) + "\n")
    bench.steer(f"coder-said-{number}", said)
    bench.steer(f"coder-exit-{number}", str(exit_code))


def coder_runs(bench):
    path = bench.stub / "coder-count"
    return int(path.read_text(encoding="utf-8")) if path.exists() else 0
