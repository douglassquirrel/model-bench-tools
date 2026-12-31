"""Tier 2: attempt-report, run in-process on invented logs (PLAN.md, "Step 2", attempt-report)."""

import json
import os
import subprocess
import sys

import pytest

from modelbenchtools.report import main

CHECKOUT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def write_log(path, model="secret-model-name", done=True):
    events = [{"t": 0.0, "event": "start", "model": model, "think": True, "command_seconds": 120},
              {"t": 5.0, "event": "answer", "turn": 1, "usage": {}, "finish": "stop",
               "reasoning_chars": 1, "text": "<run>ls</run>"},
              {"t": 6.0, "event": "results", "turn": 1, "text": "[ran: ls]\nexit 0\n"}]
    events += [{"t": 7.0, "event": "done", "turn": 2}] if done else []
    events += [{"t": 7.0, "event": "end", "turn": 2, "minutes": 0.1}]
    path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    return path


@pytest.fixture
def logs(tmp_path):
    return (write_log(tmp_path / "model-one-run.jsonl"),
            write_log(tmp_path / "model-two-run.jsonl", model="other-secret", done=False))


def test_writes_a_report_on_each_letter_in_order(tmp_path, logs, capsys):
    one, two = logs
    out = tmp_path / "report.md"
    (tmp_path / "before-L.txt").write_text("Ran 4 tests\n\nOK\n", encoding="utf-8")
    assert main([f"M={one}", f"N={two}", "--out", str(out), "--mends", "M=K", "N=L",
                 "--before", f"N={tmp_path / 'before-L.txt'}"]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# How each attempt ended: M and N\n\nMade by attempt-report from each "
                           "attempt's log. No model is named here, but how an attempt ended can tell whose it is: not for a "
                           "marker before the marks are in.\n\n## M (K mended)\n")
    assert "## N (L mended)" in text and text.index("## M") < text.index("## N")
    assert "- Ended: did not say done (a limit was reached) after 2 answers, 0.1 min." in text
    assert "- Before: Ran 4 tests / OK." in text
    assert capsys.readouterr().out == f"report written to {out}\n"
    for secret in ("secret-model-name", "other-secret", "model-one", "model-two"):
        assert secret not in text


@pytest.mark.parametrize("argv, message", [
    (["m=LOG1"], "'m': a LETTER is one or two capital letters"),
    (["M=LOG1", "M=LOG2"], "the letter M is given twice"),
    (["M"], "'M': give each attempt as LETTER=LOG"),
    (["M=NOWHERE"], "M: no log at NOWHERE"),
    (["M=LOG1", "--mends", "N=K"], "--mends N=K: N is not one of the letters given"),
    (["M=LOG1", "--before", "M=NOWHERE"], "--before M: no file at NOWHERE"),
])
def test_refuses_bad_arguments_with_exit_2(tmp_path, logs, capsys, argv, message):
    swap = {"LOG1": str(logs[0]), "LOG2": str(logs[1]), "NOWHERE": str(tmp_path / "nowhere")}
    for key, value in swap.items():
        argv = [word.replace(key, value) for word in argv]
        message = message.replace(key, value)
    assert main([*argv, "--out", str(tmp_path / "report.md")]) == 2
    err = capsys.readouterr().err
    assert err.startswith("attempt-report: ") and message in err and "Traceback" not in err
    assert not (tmp_path / "report.md").exists()


def test_never_writes_over_a_report(tmp_path, logs, capsys):
    (tmp_path / "report.md").write_text("earlier\n")
    assert main([f"M={logs[0]}", "--out", str(tmp_path / "report.md")]) == 3
    assert f"{tmp_path / 'report.md'} is there already" in capsys.readouterr().err
    assert (tmp_path / "report.md").read_text() == "earlier\n"


@pytest.mark.parametrize("content, message", [
    ('{"event": "start"}\nnot json\n', "M: line 2 of its log is not JSON"),
    ('{"t": 0, "event": "answer"}\n', "M: its log has no start event"),
    ('{"t": 0, "event": "start", "command_seconds": 1}\n', "M: its log has no end event"),
])
def test_refuses_a_log_that_is_not_an_attempt_log_with_exit_4(tmp_path, capsys, content, message):
    (tmp_path / "bad.jsonl").write_text(content, encoding="utf-8")
    assert main([f"M={tmp_path / 'bad.jsonl'}", "--out", str(tmp_path / "report.md")]) == 4
    assert message in capsys.readouterr().err
    assert not (tmp_path / "report.md").exists()


def test_dry_run_checks_and_writes_nothing(tmp_path, logs, capsys):
    out = tmp_path / "report.md"
    assert main([f"M={logs[0]}", f"N={logs[1]}", "--out", str(out), "--dry-run"]) == 0
    assert capsys.readouterr().out == f"would report on M and N into {out}\n"
    assert not out.exists()


def test_runs_as_a_program_and_shows_help():
    done = subprocess.run([sys.executable, os.path.join(CHECKOUT, "attempt-report"), "--help"],
                          capture_output=True, text=True, cwd="/", check=False)
    assert done.returncode == 0 and done.stdout.startswith("usage: attempt-report")
    for option in ("--out", "--suite", "--mends", "--before", "--dry-run"):
        assert option in done.stdout


def test_a_missing_option_is_bad_arguments_without_a_traceback(capsys):
    assert main(["M=x.jsonl"]) == 2
    err = capsys.readouterr().err
    assert "the following arguments are required: --out" in err and "Traceback" not in err


@pytest.mark.parametrize("shortened", ["--ou", "--dry", "--suit"])
def test_a_shortened_flag_is_refused_never_read_as_another(tmp_path, logs, capsys, shortened):
    out = tmp_path / "report.md"
    argv = [f"M={logs[0]}", "--out", str(out), shortened]
    if shortened == "--ou":
        argv = [f"M={logs[0]}", "--ou", str(out)]
    elif shortened == "--suit":
        argv += ["unittest"]
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert f"unrecognized arguments: {shortened}" in err or "required: --out" in err
    assert "Traceback" not in err and not out.exists()


# --- Request 148, first piece: a paid answer is kept, and nothing blind lies where the marker reads ------------


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_report_that_cannot_be_written_is_one_line(tmp_path, logs, capsys):
    one, _ = logs
    assert main([f"M={one}", "--out", str(tmp_path / "nowhere" / "report.md")]) == 2
    assert capsys.readouterr().err.startswith("attempt-report: cannot write ")
