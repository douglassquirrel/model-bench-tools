"""Tier 2: attempt, run in-process against the stand-in bwrap (tests/stubs/bwrap) and a stand-in
model answering from a script (PLAN.md, "Step 2", attempt). Tasks and files are invented."""

import json
import os
import signal
import tracemalloc

import pytest

from modelbenchtools.attempt import main

STUBS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stubs")
DEFAULT_SETTINGS = {"temperature": 0.6, "top_p": None, "top_k": None, "min_p": None,
                    "presence_penalty": None, "max_tokens": 30000,
                    "chat_template_kwargs": {"enable_thinking": True}, "keep_reasoning": False,
                    "window": None}
TASK = "<!-- a note for us -->\n# Task\nWrite hello.txt saying hello, then say done.\n"


class Model:
    """A stand-in model: answers from a list in turn, and keeps every request it was sent."""

    def __init__(self, answers, reasoning="thinking", finish="stop"):
        self.answers, self.reasoning, self.finish, self.sent = list(answers), reasoning, finish, []

    def __call__(self, endpoint, body):
        self.sent.append((endpoint, json.loads(json.dumps(body))))
        answer = self.answers[min(len(self.sent), len(self.answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer, self.reasoning, {"prompt_tokens": 7, "completion_tokens": 3}, self.finish


class Clock:
    def __init__(self, step=1.0):
        self.now, self.step = 1000.0, step

    def __call__(self):
        self.now += self.step
        return self.now


@pytest.fixture
def setup(tmp_path, monkeypatch):
    bwrap = tmp_path / "bin" / "bwrap"
    bwrap.parent.mkdir()
    bwrap.symlink_to(os.path.join(STUBS, "bwrap"))
    monkeypatch.setenv("BWRAP_STUB_LOG", str(tmp_path / "bwrap.log"))
    checkers = tmp_path / "checkers"
    checkers.mkdir()
    settings = tmp_path / "attempt.conf"
    settings.write_text(f"# invented settings\nBWRAP={bwrap}\nCHECKERS={checkers}\nPYTHON_SAID=3.14\n",
                        encoding="utf-8")
    (tmp_path / "task.md").write_text(TASK, encoding="utf-8")
    return tmp_path


def arguments(tmp_path, *more):
    return ["--settings", str(tmp_path / "attempt.conf"), "--task", str(tmp_path / "task.md"),
            "--dir", str(tmp_path / "work"), "--log", str(tmp_path / "log.jsonl"),
            "--model", "invented-model", "--endpoint", "http://127.0.0.1:8000/v1/chat/completions",
            "--think", "on", *more]


def events(tmp_path):
    return [json.loads(line) for line in (tmp_path / "log.jsonl").read_text().splitlines()]


def test_a_short_attempt_writes_runs_and_ends_when_the_model_says_done(setup, capsys):
    model = Model(['<write path="hello.txt">\nhello\n</write>\n<run>cat hello.txt</run>',
                   "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(step=0.0), sleep=None) == 0
    assert (setup / "work" / "hello.txt").read_text() == "hello\n"
    log = events(setup)
    assert [e["event"] for e in log] == ["start", "answer", "results", "answer", "done", "end"]
    assert log[0] == {"t": 0.0, "event": "start", "model": "invented-model", "think": True,
                      "command_seconds": 120, "tells_of_a_cut": True, "settings": DEFAULT_SETTINGS}
    assert log[1]["turn"] == 1 and log[1]["finish"] == "stop" and log[1]["reasoning_chars"] == 8
    assert log[1]["usage"] == {"prompt_tokens": 7, "completion_tokens": 3}
    assert log[2]["text"] == ("[wrote hello.txt: 5 characters]\n\n[ran: cat hello.txt]\n"
                              "exit 0\nhello\n")
    assert log[-1]["event"] == "end" and log[-1]["turn"] == 2
    first = model.sent[0][1]
    assert model.sent[0][0] == "http://127.0.0.1:8000/v1/chat/completions"
    assert [m["role"] for m in first["messages"]] == ["system", "user"]
    assert first["messages"][1]["content"] == "# Task\nWrite hello.txt saying hello, then say done.\n"
    assert "python3 is 3.14." in first["messages"][0]["content"]
    assert {k: first[k] for k in ("model", "max_tokens", "temperature", "seed",
                                  "chat_template_kwargs")} == {
        "model": "invented-model", "max_tokens": 30000, "temperature": 0.6, "seed": 11,
        "chat_template_kwargs": {"enable_thinking": True}}
    second = model.sent[1][1]["messages"]
    assert second[-1]["content"].startswith("[wrote hello.txt: 5 characters]")
    assert second[-1]["content"].endswith("(answers left: 199; minutes left: 120)")
    assert capsys.readouterr().out == "ended after 2 answers, 0.0 min\n"


def test_the_sandbox_is_run_with_the_replaced_harnesss_arguments(setup):
    model = Model(["<run>echo hi</run>", "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(), sleep=None) == 0
    work = str(setup / "work")
    assert commands_run(setup) == [[
        "--unshare-all", "--die-with-parent", "--new-session", "--uid", "65534", "--gid", "65534",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/sbin", "/sbin",
        "--ro-bind", "/etc/alternatives", "/etc/alternatives", "--ro-bind", "/etc/passwd",
        "/etc/passwd", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--bind", work,
        "/work", "--chdir", "/work", "--clearenv", "--setenv", "PATH", "/usr/bin:/bin",
        "--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8",
        "--setenv", "PYTHONDONTWRITEBYTECODE", "1", "bash", "-c",
        "ulimit -v 4000000; ulimit -u 400 2>/dev/null; echo hi"]]


def commands_run(tmp_path):
    """The arguments of each bwrap run after the one that asks whether the sandbox can be made."""
    runs = [run.strip("\n").split("\n") for run in (tmp_path / "bwrap.log").read_text().split("--- run\n")[1:]]
    assert runs[0][-1].endswith("; true")
    return runs[1:]



def results(tmp_path):
    return [e["text"] for e in events(tmp_path) if e["event"] == "results"]


def test_an_edit_is_made_only_when_the_old_text_is_there_once(setup):
    model = Model(['<write path="a.txt">\none two one\n</write>',
                   '<edit path="a.txt">\n<old>one</old>\n<new>1</new>\n</edit>',
                   '<edit path="a.txt">\n<old>two</old>\n<new>2</new>\n</edit>',
                   '<edit path="nowhere.txt">\n<old>x</old>\n<new>y</new>\n</edit>', "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup)[1:] == ["[edit of a.txt not done: the old text is there 2 times]",
                                  "[edited a.txt]", results(setup)[3]]
    assert results(setup)[3].startswith("[error: ") and "nowhere.txt" in results(setup)[3]
    assert (setup / "work" / "a.txt").read_text() == "one 2 one\n"


def test_an_empty_command_is_never_run(setup):
    model = Model(["<run>   </run>", "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup) == [("[nothing was run: no command was found in your run block. "
                               "Write it as <run>the command</run>.]")]
    assert commands_run(setup) == []


@pytest.mark.parametrize("path", ["../escape.txt", "/tmp/escape.txt", "sub/../../escape.txt"])
def test_a_write_outside_the_folder_is_refused(setup, path):
    model = Model([f'<write path="{path}">\nx\n</write>', "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup) == [f"[error: outside the folder: {path}]"]
    assert not (setup / "escape.txt").exists()


def test_a_write_through_a_link_is_refused(setup):
    model = Model([f"<run>ln -s {setup / 'task.md'} link.txt</run>",
                   '<write path="link.txt">\nx\n</write>', "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup)[1] == "[error: outside the folder: link.txt]"
    assert (setup / "task.md").read_text() == TASK


@pytest.mark.parametrize("act", ['<write path="{}">\nx\n</write>', '<edit path="{}">\n<old>there</old>\n<new>x</new>\n</edit>'])
@pytest.mark.parametrize("path", ["door/theirs.txt", "door/sub/theirs.txt", "door/new/theirs.txt", "in/../door/theirs.txt"])
def test_nothing_is_written_or_read_through_a_link_to_a_folder_outside(setup, act, path):
    outside = setup / "outside"
    (outside / "sub").mkdir(parents=True)
    for name in ("theirs.txt", "sub/theirs.txt"):
        (outside / name).write_text("there\n", encoding="utf-8")
    model = Model([f"<run>mkdir in; ln -s {outside} door</run>", act.format(path), "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup)[1] == f"[error: outside the folder: {path}]"
    assert {str(each.relative_to(outside)): each.read_text(encoding="utf-8") for each in outside.rglob("*") if each.is_file()} == {
        "theirs.txt": "there\n", "sub/theirs.txt": "there\n"}
    assert not (outside / "new").exists()


@pytest.mark.parametrize("path", ["again/test_given.py", "again/again/test_given.py"])
def test_a_given_file_is_not_changed_through_a_link_to_its_own_folder(setup, path):
    given = setup / "given"
    given.mkdir()
    (given / "test_given.py").write_text("# given\n", encoding="utf-8")
    model = Model(["<run>ln -s . again</run>", f'<write path="{path}">\nx\n</write>',
                   f'<edit path="{path}">\n<old>given</old>\n<new>x</new>\n</edit>', "<done/>"])
    assert main(arguments(setup, "--given", str(given)), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup)[1:] == [f"[error: {path} was given and cannot be changed]"] * 2
    assert (setup / "work" / "test_given.py").read_text(encoding="utf-8") == "# given\n"


def test_a_link_to_a_folder_of_the_attempts_own_may_be_used(setup):
    model = Model(["<run>mkdir real; ln -s real also</run>", '<write path="also/a.txt">\nx\n</write>', "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup)[1] == "[wrote also/a.txt: 1 characters]"
    assert (setup / "work" / "real" / "a.txt").read_text(encoding="utf-8") == "x\n"


def test_long_output_is_shortened_and_a_slow_command_cut(setup):
    model = Model(["<run>head -c 9000 /dev/zero | tr '\\0' x</run>\n<run>sleep 5; echo late</run>",
                   "<done/>"])
    assert main(arguments(setup, "--command-seconds", "1"), ask=model, clock=Clock(0.0),
                sleep=None) == 0
    first, second = results(setup)[0].split("\n\n[ran: sleep")
    assert "[... 1000 characters left out ...]" in first
    assert second.startswith(" 5; echo late]\nexit 124\n") and "[stopped after 1 s]" in second
    assert "late" not in second.split("]\n", 1)[1]


def test_an_answer_with_no_blocks_is_told_how_to_act(setup):
    model = Model(["Let me think.", "<done/>"], finish="length")
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup) == [("Nothing was carried out: no complete block was found in your "
                               "answer. Use exactly the blocks described at the start, for "
                               "example <run>ls -la</run> (it was cut off at the length limit: "
                               "use shorter answers).")]


def test_an_answer_cut_off_in_its_reasoning_is_not_carried_out(setup):
    model = Model(["I will <run>touch made.txt</run>", "<done/>"], reasoning="", finish="length")
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert not (setup / "work" / "made.txt").exists()
    assert events(setup)[1]["text"] == ""


def test_nine_answers_in_a_row_with_no_blocks_end_it_stuck(setup):
    model = Model(["nothing"] * 20)
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    log = events(setup)
    assert log[-2] == {"t": 0.0, "event": "stuck", "turn": 9}
    assert log[-1]["event"] == "end" and len(model.sent) == 9


def test_a_model_that_stops_answering_ends_it_with_exit_6(setup, capsys):
    slept = []
    model = Model([OSError("connection refused")])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=slept.append) == 6
    log = events(setup)
    assert [e["event"] for e in log] == ["start"] + ["error"] * 6 + ["end"]
    assert log[1] == {"t": 0.0, "event": "error", "turn": 1, "error": "connection refused"}
    assert slept == [5] * 6
    assert "the model did not answer six times in a row" in capsys.readouterr().err


def test_a_model_error_then_an_answer_carries_on(setup):
    model = Model([OSError("busy"), "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=lambda s: None) == 0
    assert [e["event"] for e in events(setup)] == ["start", "error", "answer", "done", "end"]


def test_the_answer_limit_ends_it(setup):
    model = Model(["<run>true</run>"] * 5)
    assert main(arguments(setup, "--turns", "3"), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert len(model.sent) == 3 and events(setup)[-1]["turn"] == 3


def test_the_time_limit_ends_it(setup):
    clock = Clock(step=0.0)

    class SlowModel(Model):
        def __call__(self, endpoint, body):
            clock.now += 30
            return super().__call__(endpoint, body)

    model = SlowModel(["<run>true</run>"] * 50)
    assert main(arguments(setup, "--minutes", "1"), ask=model, clock=clock, sleep=None) == 0
    assert len(model.sent) == 2
    assert events(setup)[-1] == {"t": 60.0, "event": "end", "why": "minutes", "turn": 2, "minutes": 1.0}
def test_checkers_go_first_on_the_sandboxs_path(setup):
    model = Model(["<run>echo $PATH</run>", "<done/>"])
    assert main(arguments(setup, "--checkers"), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup)[0].endswith(f"exit 0\n{setup / 'checkers'}:/usr/bin:/bin\n")


@pytest.fixture
def given(setup):
    folder = setup / "given"
    folder.mkdir()
    (folder / "test_given.py").write_text("# invented given tests\n", encoding="utf-8")
    (folder / "standin").write_text("#!/bin/sh\necho invented\n", encoding="utf-8")
    os.chmod(folder / "standin", 0o755)
    return folder


def test_given_files_are_copied_in_and_cannot_be_written_or_edited(setup, given):
    model = Model([('<write path="test_given.py">\nhacked\n</write>\n'
                    '<edit path="standin">\n<old>invented</old>\n<new>hacked</new>\n</edit>'),
                   "<done/>"])
    assert main(arguments(setup, "--given", str(given)), ask=model, clock=Clock(0.0),
                sleep=None) == 0
    work = setup / "work"
    assert (work / "test_given.py").read_text() == "# invented given tests\n"
    assert os.stat(work / "standin").st_mode & 0o777 == 0o755
    assert os.stat(work / "test_given.py").st_mode & 0o777 == 0o644
    assert results(setup) == [("[error: test_given.py was given and cannot be changed]\n\n"
                               "[error: standin was given and cannot be changed]")]
    assert events(setup)[-2] == {"t": 0.0, "event": "given-check", "unchanged": True,
                                 "changed": []}
    assert "all the tests pass" in model.sent[0][1]["messages"][0]["content"]


def test_given_files_are_bound_read_only_in_the_sandbox(setup, given):
    model = Model(["<run>true</run>", "<done/>"])
    assert main(arguments(setup, "--given", str(given)), ask=model, clock=Clock(0.0),
                sleep=None) == 0
    line, = commands_run(setup)
    work = str(setup / "work")
    at = line.index("/work")
    assert line[at + 1:at + 7] == ["--ro-bind", f"{work}/standin", "/work/standin",
                                   "--ro-bind", f"{work}/test_given.py", "/work/test_given.py"]


def test_a_given_file_changed_in_the_sandbox_is_reported(setup, given):
    model = Model(["<run>echo hacked >> test_given.py</run>", "<done/>"])
    assert main(arguments(setup, "--given", str(given)), ask=model, clock=Clock(0.0),
                sleep=None) == 0
    assert events(setup)[-2] == {"t": 0.0, "event": "given-check", "unchanged": False,
                                 "changed": ["test_given.py"]}


@pytest.fixture
def earlier(setup):
    folder = setup / "earlier"
    folder.mkdir()
    (folder / "prog").write_text("old line\nkept line\n", encoding="utf-8")
    (folder / "DIARY.md").write_text("Day one.\n", encoding="utf-8")
    (folder / "notes.txt").write_text("to be removed\n", encoding="utf-8")
    (folder / "test_given.py").write_text("# the OLD suite\n", encoding="utf-8")
    (folder / ".hidden").write_text("not copied\n", encoding="utf-8")
    (folder / "cache").mkdir()
    return folder


def test_start_from_begins_with_the_earlier_files_and_reports_the_change(setup, given, earlier):
    model = Model([('<edit path="prog">\n<old>old line</old>\n<new>new line\nanother</new>\n'
                    '</edit>\n<write path="extra.txt">\nnew\n</write>\n<run>rm notes.txt</run>'),
                   "<done/>"])
    assert main(arguments(setup, "--given", str(given), "--start-from", str(earlier)),
                ask=model, clock=Clock(0.0), sleep=None) == 0
    work = setup / "work"
    assert sorted(os.listdir(work)) == ["DIARY.md", "extra.txt", "prog", "standin",
                                        "test_given.py"]
    assert (work / "test_given.py").read_text() == "# invented given tests\n"
    assert events(setup)[-2] == {"t": 0.0, "event": "changed-from-start", "files": {
        "DIARY.md": "unchanged", "notes.txt": "gone",
        "prog": {"lines_added": 2, "lines_removed": 1, "lines_before": 2, "lines_after": 3}},
        "new_files": ["extra.txt"]}
    assert "already holds your own earlier work" in model.sent[0][1]["messages"][0]["content"]


def interrupted(setup, last_answer_carried_out=True):
    """A folder and a log as an attempt left them when it was stopped after one answer."""
    (setup / "work").mkdir()
    (setup / "work" / "made.txt").write_text("from before\n", encoding="utf-8")
    lines = [{"t": 0.0, "event": "start", "model": "invented-model", "think": True,
              "command_seconds": 120},
             {"t": 90.0, "event": "answer", "turn": 1, "usage": {}, "finish": "stop",
              "reasoning_chars": 3, "text": "<run>ls</run>"}]
    if last_answer_carried_out:
        lines.append({"t": 120.0, "event": "results", "turn": 1, "text": "[ran: ls]\nexit 0\n"})
    (setup / "log.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines),
                                     encoding="utf-8")


def test_resume_carries_on_from_the_log(setup):
    interrupted(setup)
    model = Model(["<done/>"])
    assert main(arguments(setup, "--resume"), ask=model, clock=Clock(0.0), sleep=None) == 0
    sent = model.sent[0][1]["messages"]
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    assert sent[2]["content"] == "<run>ls</run>" and sent[3]["content"] == "[ran: ls]\nexit 0\n"
    log = events(setup)
    assert log[3] == {"t": 120.0, "event": "resume", "turn": 1, "tells_of_a_cut": True, "used_minutes": 2.0}
    assert log[4]["event"] == "answer" and log[4]["turn"] == 2
    assert (setup / "work" / "made.txt").read_text() == "from before\n"


def test_resume_after_an_answer_not_carried_out_asks_for_it_again(setup):
    interrupted(setup, last_answer_carried_out=False)
    model = Model(["<done/>"])
    assert main(arguments(setup, "--resume"), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert model.sent[0][1]["messages"][-1]["content"] == (
        "(The run was paused here and goes on now; your last blocks were not carried out: "
        "send them again.)")


def test_resume_does_not_copy_the_given_files_again(setup, given):
    interrupted(setup)
    (setup / "work" / "test_given.py").write_text("# invented given tests\n", encoding="utf-8")
    (given / "test_given.py").write_text("# changed since\n", encoding="utf-8")
    model = Model(["<done/>"])
    assert main(arguments(setup, "--resume", "--given", str(given)), ask=model,
                clock=Clock(0.0), sleep=None) == 0
    assert (setup / "work" / "test_given.py").read_text() == "# invented given tests\n"


def _no_settings(setup):
    (setup / "attempt.conf").unlink()
    return f"no settings file at {setup / 'attempt.conf'}"


def _missing_key(setup):
    (setup / "attempt.conf").write_text("BWRAP=/usr/bin/true\nPYTHON_SAID=3.14\n")
    return "missing setting CHECKERS"


def _unknown_key(setup):
    with open(setup / "attempt.conf", "a") as handle:
        handle.write("COLOUR=blue\n")
    return "unknown setting COLOUR"


def _no_task(setup):
    (setup / "task.md").unlink()
    return f"no task file at {setup / 'task.md'}"


def _bad_endpoint(setup):
    return "--endpoint ftp://example: give the model's http:// or https:// address"


@pytest.mark.parametrize("spoil, more", [
    (_no_settings, []), (_missing_key, []), (_unknown_key, []), (_no_task, []),
    (_bad_endpoint, ["--endpoint", "ftp://example"]),
])
def test_refuses_bad_settings_and_arguments_with_exit_2(setup, capsys, spoil, more):
    message = spoil(setup)
    model = Model(["<done/>"])
    assert main(arguments(setup, *more), ask=model, clock=Clock(0.0), sleep=None) == 2
    err = capsys.readouterr().err
    assert err.startswith("attempt: ") and message in err and "Traceback" not in err
    assert model.sent == [] and not (setup / "work").exists() and not (setup / "log.jsonl").exists()


@pytest.mark.parametrize("option, make, message", [
    ("--given", None, "--given {path}: not a folder"),
    ("--start-from", None, "--start-from {path}: not a folder"),
    ("--given", "subfolder", "--given {path}: holds sub, which is not a plain file"),
])
def test_refuses_a_given_or_start_folder_it_cannot_use(setup, capsys, option, make, message):
    path = setup / "inputs"
    if make:
        (path / "sub").mkdir(parents=True)
    assert main(arguments(setup, option, str(path)), ask=Model([]), clock=Clock(0.0),
                sleep=None) == 2
    assert message.format(path=path) in capsys.readouterr().err


@pytest.mark.parametrize("number", ["--minutes=-1", "--turns=-2", "--command-seconds=0",
                                    "--max-context=0"])
def test_refuses_a_limit_that_makes_no_sense(setup, capsys, number):
    assert main(arguments(setup, number), ask=Model([]), clock=Clock(0.0), sleep=None) == 2
    assert number.split("=")[0] in capsys.readouterr().err


def test_refuses_a_folder_that_is_not_empty_with_exit_3(setup, capsys):
    (setup / "work").mkdir()
    (setup / "work" / "old.txt").write_text("x")
    assert main(arguments(setup), ask=Model([]), clock=Clock(0.0), sleep=None) == 3
    assert f"{setup / 'work'} is not empty" in capsys.readouterr().err
    assert not (setup / "log.jsonl").exists()


def test_refuses_a_log_that_is_there_already_with_exit_3(setup, capsys):
    (setup / "log.jsonl").write_text("earlier\n")
    assert main(arguments(setup), ask=Model([]), clock=Clock(0.0), sleep=None) == 3
    assert f"{setup / 'log.jsonl'} is there already" in capsys.readouterr().err
    assert (setup / "log.jsonl").read_text() == "earlier\n"


def test_resume_refuses_with_no_log_to_resume_from(setup, capsys):
    assert main(arguments(setup, "--resume"), ask=Model([]), clock=Clock(0.0), sleep=None) == 3
    assert f"no log at {setup / 'log.jsonl'} to resume from" in capsys.readouterr().err


def test_refuses_a_sandbox_program_it_cannot_run_with_exit_5(setup, capsys):
    (setup / "attempt.conf").write_text(f"BWRAP={setup / 'nowhere'}\nCHECKERS=/x\n"
                                        "PYTHON_SAID=3.14\n")
    assert main(arguments(setup), ask=Model([]), clock=Clock(0.0), sleep=None) == 5
    assert f"BWRAP {setup / 'nowhere'} is not a program that can be run" in (
        capsys.readouterr().err)
    assert not (setup / "work").exists()


@pytest.fixture
def model_server():
    """A stand-in model server on 127.0.0.1, answering from a script; it keeps what it was sent."""
    import http.server
    import threading

    script, sent = ["<run>echo over http</run>", "<done/>"], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            sent.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            asked = sum(path != "/tokenize" for path, _ in sent)
            if self.path == "/tokenize":
                reply = json.dumps({"count": 10}).encode()
            else:
                reply = json.dumps({"choices": [{"message": {"content": script[min(asked, 2) - 1],
                                                             "reasoning_content": "hm"},
                                                 "finish_reason": "stop"}],
                                    "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *_arguments):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1/chat/completions", sent
    server.shutdown()
    server.server_close()


def test_asks_the_model_over_http_and_reaches_nothing_but_the_endpoint(setup, model_server,
                                                                       monkeypatch):
    import socket

    endpoint, sent = model_server
    reached = []
    real = socket.create_connection

    def recording(address, *more, **keywords):
        reached.append(address)
        return real(address, *more, **keywords)

    monkeypatch.setattr(socket, "create_connection", recording)
    argv = arguments(setup)
    argv[argv.index("--endpoint") + 1] = endpoint
    assert main(argv, clock=Clock(0.0), sleep=None) == 0
    port = int(endpoint.split(":")[2].split("/")[0])
    assert reached == [("127.0.0.1", port)] * 2
    assert [path for path, _ in sent] == ["/v1/chat/completions"] * 2
    roles = [[m["role"] for m in body["messages"]] for _, body in sent]
    assert roles == [["system", "user"], ["system", "user", "assistant", "user"]]
    assert "over http" in results(setup)[0]


def test_dry_run_checks_everything_and_does_nothing(setup, capsys):
    model = Model(["<done/>"])
    assert main(arguments(setup, "--dry-run", "--turns", "0", "--minutes", "480"), ask=model,
                clock=Clock(0.0), sleep=None) == 0
    assert capsys.readouterr().out == (
        f"would run invented-model (reasoning on) on {setup / 'task.md'} in {setup / 'work'}, "
        f"logging to {setup / 'log.jsonl'}; limits: no answer limit, 480 minutes, 120 s a "
        "command; endpoint http://127.0.0.1:8000/v1/chat/completions\n")
    assert model.sent == [] and not (setup / "work").exists()
    assert not (setup / "log.jsonl").exists() and not (setup / "bwrap.log").exists()


def test_dry_run_refuses_what_a_real_run_would_refuse(setup, capsys):
    (setup / "log.jsonl").write_text("earlier\n")
    assert main(arguments(setup, "--dry-run"), ask=Model([]), clock=Clock(0.0), sleep=None) == 3


def test_refuses_a_task_that_is_not_utf8_text(setup, capsys):
    (setup / "task.md").write_bytes(b"\xff\xfe not text")
    assert main(arguments(setup), ask=Model([]), clock=Clock(0.0), sleep=None) == 2
    err = capsys.readouterr().err
    assert f"{setup / 'task.md'} is not UTF-8 text" in err and "Traceback" not in err


def test_runs_as_a_program_and_shows_help():
    import subprocess
    import sys

    checkout = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    done = subprocess.run([sys.executable, os.path.join(checkout, "attempt"), "--help"],
                          capture_output=True, text=True, cwd="/", check=False)
    assert done.returncode == 0 and done.stdout.startswith("usage: attempt")
    for option in ("--settings", "--task", "--dir", "--log", "--model", "--endpoint", "--think",
                   "--given", "--start-from", "--checkers", "--resume", "--dry-run"):
        assert option in done.stdout


def test_resume_does_not_write_the_earlier_files_again(setup, earlier):
    interrupted(setup)
    (setup / "work" / "prog").write_text("mended before the pause\n", encoding="utf-8")
    model = Model(["<done/>"])
    assert main(arguments(setup, "--resume", "--start-from", str(earlier)), ask=model,
                clock=Clock(0.0), sleep=None) == 0
    assert (setup / "work" / "prog").read_text() == "mended before the pause\n"
    assert events(setup)[-2]["files"]["prog"]["lines_after"] == 1


def test_with_no_limit_the_model_is_told_how_many_answers_so_far(setup):
    model = Model(["<run>true</run>", "<done/>"])
    assert main(arguments(setup, "--turns", "0"), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert model.sent[1][1]["messages"][-1]["content"].endswith("(answers so far: 1; no limit)")


def test_a_missing_option_is_bad_arguments_without_a_traceback(capsys):
    assert main(["--task", "t.md"]) == 2
    err = capsys.readouterr().err
    assert "the following arguments are required: --settings" in err and "Traceback" not in err


def test_an_answer_without_reasoning_not_cut_off_is_carried_out(setup):
    model = Model(["<run>touch made.txt</run>", "<done/>"], reasoning="")
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert (setup / "work" / "made.txt").exists()


def test_the_answer_event_keeps_the_last_20000_characters_of_the_reasoning(setup):
    model = Model(["<done/>"], reasoning="r" * 5000 + "s" * 20000)
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    answer = events(setup)[1]
    assert answer["reasoning"] == "s" * 20000 and answer["reasoning_chars"] == 25000


SAMPLING = ("top_p", "top_k", "min_p", "presence_penalty", "reasoning_effort")


def test_with_no_settings_given_the_request_is_as_before(setup):
    model = Model(["<done/>"])
    assert main(arguments(setup, "--think", "off"), ask=model, clock=Clock(0.0), sleep=None) == 0
    body = model.sent[0][1]
    assert body["max_tokens"] == 16000 and body["temperature"] == 0.6
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert not any(field in body for field in SAMPLING)


def test_the_makers_settings_are_sent_and_logged(setup):
    model = Model(["<done/>"])
    assert main(arguments(setup, "--temperature", "1.0", "--top-p", "0.95", "--top-k", "20",
                          "--min-p", "0", "--presence-penalty", "0", "--reasoning-effort", "xhigh",
                          "--max-tokens", "131072"),
                ask=model, clock=Clock(0.0), sleep=None) == 0
    body = model.sent[0][1]
    kwargs = {"enable_thinking": True, "reasoning_effort": "xhigh"}
    assert {k: body[k] for k in ("temperature", "top_p", "top_k", "min_p", "presence_penalty",
                                 "max_tokens", "chat_template_kwargs")} == {
        "temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0, "presence_penalty": 0.0,
        "max_tokens": 131072, "chat_template_kwargs": kwargs}
    assert events(setup)[0]["settings"] == {
        "temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0, "presence_penalty": 0.0,
        "max_tokens": 131072, "chat_template_kwargs": kwargs, "keep_reasoning": False,
        "window": None}


def test_keep_reasoning_sends_earlier_reasoning_back_and_logs_it_whole(setup):
    model = Model(["<run>true</run>", "<done/>"], reasoning="r" * 25000)
    assert main(arguments(setup, "--keep-reasoning"), ask=model, clock=Clock(0.0),
                sleep=None) == 0
    second = model.sent[1][1]
    assert second["messages"][2] == {"role": "assistant", "content": "<run>true</run>",
                                     "reasoning": "r" * 25000}
    assert second["chat_template_kwargs"] == {"enable_thinking": True, "preserve_thinking": True}
    log = events(setup)
    assert log[1]["reasoning"] == "r" * 25000
    assert log[0]["settings"]["keep_reasoning"] is True


def test_without_keep_reasoning_none_is_sent_back(setup):
    model = Model(["<run>true</run>", "<done/>"], reasoning="thought")
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert model.sent[1][1]["messages"][2] == {"role": "assistant", "content": "<run>true</run>"}


def test_resume_with_keep_reasoning_rebuilds_the_reasoning(setup):
    interrupted(setup)
    lines = (setup / "log.jsonl").read_text().splitlines()
    answer = json.loads(lines[1])
    answer["reasoning"] = "an earlier thought"
    lines[1] = json.dumps(answer)
    (setup / "log.jsonl").write_text("\n".join(lines) + "\n")
    model = Model(["<done/>"])
    assert main(arguments(setup, "--resume", "--keep-reasoning"), ask=model, clock=Clock(0.0),
                sleep=None) == 0
    assert model.sent[0][1]["messages"][2]["reasoning"] == "an earlier thought"


class Count:
    """A stand-in for the server's /tokenize: a prompt's size as its characters."""

    def __init__(self, fail=None):
        self.asked, self.fail = [], fail

    def __call__(self, url, body):
        self.asked.append((url, body))
        if self.fail:
            raise self.fail
        return sum(len(m["content"]) for m in body["messages"])


def test_window_trims_by_the_servers_count_and_logs_it(setup):
    count = Count()
    model = Model([f"<run>head -c 3000 /dev/zero | tr '\\0' {n}</run>" for n in "abcdefgh"]
                  + ["<done/>"])
    assert main(arguments(setup, "--window", "16000", "--max-tokens", "2000"), ask=model,
                count=count, clock=Clock(0.0), sleep=None) == 0
    url, body = count.asked[0]
    assert url == "http://127.0.0.1:8000/tokenize"
    assert body["model"] == "invented-model" and body["add_generation_prompt"] is True
    assert body["chat_template_kwargs"] == {"enable_thinking": True}
    trims = [e for e in events(setup) if e["event"] == "trim"]
    assert trims and all(e["limit"] == 10000 and e["tokens_after"] < e["tokens_before"]
                         for e in trims)
    assert events(setup)[0]["settings"]["window"] == 16000


def test_a_count_that_fails_is_logged_and_the_estimate_used(setup):
    model = Model(["<run>true</run>", "<done/>"])
    assert main(arguments(setup, "--window", "200000"), ask=model,
                count=Count(OSError("no tokenize here")), clock=Clock(0.0), sleep=None) == 0
    errors = [e for e in events(setup) if e["event"] == "trim-error"]
    assert errors[0] == {"t": 0.0, "event": "trim-error", "error": "no tokenize here"}
    assert len(model.sent) == 2


def test_without_window_nothing_is_counted(setup):
    count = Count()
    assert main(arguments(setup), ask=Model(["<done/>"]), count=count, clock=Clock(0.0),
                sleep=None) == 0
    assert count.asked == []


def test_refuses_a_window_too_small_for_an_answer(setup, capsys):
    assert main(arguments(setup, "--window", "34000"), ask=Model([]), count=Count(),
                clock=Clock(0.0), sleep=None) == 2
    assert ("--window 34000: give the served window, more than --max-tokens (30000) and 4000 "
            "tokens") in capsys.readouterr().err


def test_window_counts_at_the_endpoints_own_host_and_reaches_nothing_else(setup, model_server,
                                                                          monkeypatch):
    import socket

    endpoint, sent = model_server
    reached = []
    real = socket.create_connection

    def recording(address, *more, **keywords):
        reached.append(address)
        return real(address, *more, **keywords)

    monkeypatch.setattr(socket, "create_connection", recording)
    argv = arguments(setup, "--window", "100000")
    argv[argv.index("--endpoint") + 1] = endpoint
    assert main(argv, clock=Clock(0.0), sleep=None) == 0
    port = int(endpoint.split(":")[2].split("/")[0])
    assert set(reached) == {("127.0.0.1", port)}
    assert [path for path, _ in sent] == ["/tokenize", "/v1/chat/completions"] * 2
    assert sent[0][1]["add_generation_prompt"] is True


def test_the_model_is_asked_past_any_proxy_the_account_has_set(setup, model_server, monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")  # nothing answers there
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    endpoint, sent = model_server
    argv = arguments(setup, "--window", "100000")
    argv[argv.index("--endpoint") + 1] = endpoint
    assert main(argv, clock=Clock(0.0), sleep=lambda _seconds: None) == 0
    assert {path for path, _ in sent} == {"/tokenize", "/v1/chat/completions"}


WORKS, SAYS_NOTHING, GONE = "<run>true</run>", "Let me think.", OSError("connection refused")


@pytest.mark.parametrize("answers, limits, code, why", [
    ([WORKS, "<done/>"], [], 0, "done"),
    ([WORKS], ["--turns", "2"], 0, "turns"),
    ([WORKS], ["--turns", "0", "--minutes", "2"], 0, "minutes"),
    ([SAYS_NOTHING], [], 0, "stuck"),
    ([WORKS, GONE], [], 6, "gave up")])
def test_the_end_says_why(setup, answers, limits, code, why):
    assert main(arguments(setup, *limits), ask=Model(answers), clock=Clock(10.0), sleep=lambda _seconds: None) == code
    assert (events(setup)[-1]["event"], events(setup)[-1]["why"]) == ("end", why)


@pytest.mark.parametrize("answers", [
    [SAYS_NOTHING] * 5 + [GONE, "<done/>"],                   # one failure after five answers with no block
    [GONE] * 5 + [SAYS_NOTHING] + [GONE] * 5 + ["<done/>"]])  # never six failures in a row
def test_failures_to_answer_and_answers_with_no_block_are_counted_apart(setup, answers):
    assert main(arguments(setup), ask=Model(answers), clock=Clock(0.0), sleep=lambda _seconds: None) == 0
    assert events(setup)[-1]["why"] == "done"


def test_a_limit_reached_while_the_model_was_gone_is_not_the_attempts_own_end(setup, capsys):
    assert main(arguments(setup, "--turns", "4"), ask=Model([WORKS, WORKS, GONE]), clock=Clock(0.0), sleep=lambda _seconds: None) == 6
    assert events(setup)[-1]["why"] == "gave up"
    assert "attempt: the model did not answer the last 2 times it was asked, and a limit was reached, at http://127.0.0.1:8000" in capsys.readouterr().err


@pytest.fixture
def never_waits():
    """A named pipe holds whoever opens it until somebody opens its other end: here for two seconds at most, so that the test fails and does not hang."""
    def held(_number, _frame):
        raise AssertionError("held by a named pipe")

    before = signal.signal(signal.SIGALRM, held)
    signal.setitimer(signal.ITIMER_REAL, 2)
    yield
    signal.setitimer(signal.ITIMER_REAL, 0)
    signal.signal(signal.SIGALRM, before)


@pytest.mark.parametrize("act", ['<write path="{}">\nx\n</write>', '<edit path="{}">\n<old>there</old>\n<new>x</new>\n</edit>'])
@pytest.mark.parametrize("make, path", [("mkfifo pipe.txt", "pipe.txt"), ("mkdir also; mkfifo also/pipe.txt", "also/pipe.txt"),
                                        ("mkdir notes.txt", "notes.txt")])
def test_only_an_ordinary_file_is_written_or_edited(setup, never_waits, act, make, path):
    model = Model([f"<run>{make}</run>", act.format(path), "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup)[1] == f"[error: {path} is there and is not an ordinary file: remove it, or use another name]"


@pytest.mark.parametrize("instead", ["mkfifo prog", "ln -s /etc/passwd prog"])
def test_a_file_from_the_start_that_is_no_ordinary_file_any_more_is_said_and_not_read(setup, never_waits, earlier, instead):
    model = Model([f"<run>rm prog; {instead}</run>", "<done/>"])
    assert main(arguments(setup, "--start-from", str(earlier)), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert events(setup)[-2]["files"]["prog"] == "not an ordinary file"


NO_TEXT = "(This answer held no text.)"


def test_an_answer_with_no_text_goes_back_into_the_talk_as_words_and_is_logged_as_it_was(setup):
    model = Model(["", " \n", "<done/>"], finish="length")
    assert main(arguments(setup, "--keep-reasoning"), ask=model, clock=Clock(0.0), sleep=None) == 0
    talk = model.sent[2][1]["messages"]
    assert talk[2] == talk[4] == {"role": "assistant", "content": NO_TEXT, "reasoning": "thinking"}
    assert [event["text"] for event in events(setup) if event["event"] == "answer"] == ["", " \n", "<done/>"]


def test_resume_puts_words_for_an_answer_with_no_text_too(setup):
    interrupted(setup)
    log = setup / "log.jsonl"
    log.write_text(log.read_text(encoding="utf-8").replace("<run>ls</run>", ""), encoding="utf-8")
    model = Model(["<done/>"])
    assert main(arguments(setup, "--resume"), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert model.sent[0][1]["messages"][2]["content"] == NO_TEXT


TOLD = "[Your answer was cut off at the length limit: what came after the last block above was not carried out. Send it again, in shorter answers.]"


def test_a_model_whose_answer_was_cut_after_whole_blocks_is_told_so_after_their_results(setup):
    cut = '<write path="one.txt">\n1\n</write>\n<write path="two.txt">\nhal'
    model = Model([cut, "<done/>"], finish="length")
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup) == ["[wrote one.txt: 1 characters]\n\n" + TOLD]
    assert model.sent[1][1]["messages"][3]["content"].startswith("[wrote one.txt: 1 characters]\n\n" + TOLD)


def test_a_model_whose_answer_was_whole_is_told_of_no_cut(setup):
    model = Model(["<run>echo hi</run>", "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert "cut off" not in results(setup)[0]


def test_the_log_says_that_the_model_is_told_of_a_cut(setup):
    """So that a table never puts attempts of before and after this beside each other unsaid."""
    interrupted(setup)
    assert main(arguments(setup, "--resume"), ask=Model(["<done/>"]), clock=Clock(0.0), sleep=None) == 0
    assert events(setup)[3]["event"] == "resume" and events(setup)[3]["tells_of_a_cut"] is True


def test_a_sandbox_that_cannot_be_made_is_refused_before_the_first_turn(setup, monkeypatch, capsys):
    monkeypatch.setenv("BWRAP_STUB_REFUSES", "bwrap: setting up uid map: Permission denied")
    model = Model(["<run>echo hi</run>", "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(), sleep=None) == 5
    assert model.sent == []
    assert not (setup / "log.jsonl").exists() and not (setup / "work").exists()
    assert capsys.readouterr().err == (
        f"attempt: the sandbox cannot be made: {setup / 'bin' / 'bwrap'} ran nothing (exit 1: bwrap: setting up uid map: "
        "Permission denied). Nothing was asked of the model: mend bubblewrap on this server, then run again.\n")


def test_the_log_holds_every_word_that_was_sent_so_a_resumed_attempt_asks_the_same(setup):
    many = "<run>head -c 30000 /dev/zero | tr '\\0' a</run>\n" * 4
    model = Model([many + "x" * 70000, "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    sent = model.sent[1][1]["messages"]
    answered, came = [event for event in events(setup) if event["event"] in ("answer", "results")][:2]
    assert sent[-2]["content"] == answered["text"]
    assert sent[-1]["content"] == came["text"] + "\n\n" + came["left"]


def test_a_command_that_prints_without_end_is_not_held_in_memory(setup):
    model = Model(["<run>echo begun; yes</run>", "<done/>"])
    tracemalloc.start()
    try:
        assert main(arguments(setup, "--command-seconds", "2"), ask=model, clock=Clock(0.0), sleep=None) == 0
        most = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    said = results(setup)[0]
    assert said.startswith("[ran: echo begun; yes]\nexit 124\nbegun\ny\ny\n") and said.endswith("\n[stopped after 2 s]")
    left_out = int(said.split("[... ")[1].split(" characters left out ...]")[0])
    assert left_out > 1_000_000 and most < 5_000_000


@pytest.mark.parametrize("last", ["", "<run>true</run>"])
def test_letters_of_more_than_one_byte_are_counted_and_cut_as_letters(setup, last):
    model = Model(["<run>for n in $(seq 9000); do printf '\\303\\251'; done; printf '\\377'</run>" + last, "<done/>"])
    assert main(arguments(setup), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert "exit 0\n" + "é" * 3000 + "\n[... 1001 characters left out ...]\n" + "é" * 4999 + "\ufffd" in results(setup)[0]


def test_a_model_s_file_too_big_to_hold_is_not_edited_or_compared(setup, earlier, monkeypatch):
    from modelbenchtools import scratch

    monkeypatch.setattr(scratch, "MOST_READ", 40, raising=False)
    model = Model(['<write path="prog">\n' + "there " * 20 + "\n</write>\n"
                   '<edit path="prog">\n<old>there</old>\n<new>x</new>\n</edit>', "<done/>"])
    assert main(arguments(setup, "--start-from", str(earlier)), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert results(setup)[0].endswith("[edit of prog not done: it cannot be read: over 40 bytes, or closed to reading]")
    assert events(setup)[-2]["files"]["prog"] == "too big to compare, or closed to reading"


# --- Request 147, second piece: a log that ends in half a line, and a settings file that is not text --------


def test_resume_goes_on_from_the_last_whole_line_of_a_log_that_was_cut(setup):
    interrupted(setup)
    with open(setup / "log.jsonl", "a", encoding="utf-8") as handle:
        handle.write('{"t": 130.0, "event": "ans')
    model = Model(["<done/>"])
    assert main(arguments(setup, "--resume"), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert [event["event"] for event in events(setup)][:4] == ["start", "answer", "results", "resume"]


def test_a_settings_file_that_is_not_utf8_text_is_said(setup, capsys):
    (setup / "attempt.conf").write_bytes(b"BWRAP=\xff\n")
    assert main(arguments(setup), ask=Model(["<done/>"]), clock=Clock(0.0), sleep=None) == 2
    assert f"{setup / 'attempt.conf'}: the file is not UTF-8 text" in capsys.readouterr().err


# --- gardener's mend 3: a model that closed its own folder -----------------------------------------------------


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("mode", ["644", "000"])
def test_a_folder_the_model_closed_is_opened_before_the_given_files_are_looked_at(setup, given, mode):
    model = Model([f"<run>chmod {mode} .</run>", "<done/>"])
    assert main(arguments(setup, "--given", str(given)), ask=model, clock=Clock(0.0), sleep=None) == 0
    assert [event for event in events(setup) if event["event"] == "given-check"] == [
        {"t": 0.0, "event": "given-check", "unchanged": True, "changed": []}]
    assert events(setup)[-1]["event"] == "end"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("mode", ["644", "000"])
def test_a_folder_the_model_closed_is_opened_before_it_is_compared_with_where_it_began(setup, given, earlier, mode):
    model = Model([f"<run>chmod {mode} .</run>", "<done/>"])
    assert main(arguments(setup, "--given", str(given), "--start-from", str(earlier)), ask=model, clock=Clock(0.0), sleep=None) == 0
    changes = [event for event in events(setup) if event["event"] == "changed-from-start"]
    assert changes and "gone" not in changes[0]["files"].values()
    assert events(setup)[-1]["event"] == "end"
