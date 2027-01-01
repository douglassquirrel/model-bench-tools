"""Tier 2: round's second pass (PLAN.md, "round's second pass"): with review.md in the round folder, each model has one more attempt, from its
first files, on the task and the review, and both are lettered. Models, tasks, reviews and attempts are invented."""

import json
import os

import pytest
from expected_bringhome import set_apart
from test_round import (
    CLAUDE_ROUND,
    ROUND,
    SCRATCH,
    THE_JOB,
    R,
    S,
    bench,  # noqa: F401 (a fixture)
    calls,
    fail_run,
    job_calls,
    run,
    with_claude,  # noqa: F401 (a fixture)
)

REVIEW = "# Review\nSay whom it greets, as the author was asked: \"$NAME\" é\n"
BETWEEN = ("\n\n---\n\nThe files in your folder are your first answer to the task above. What follows is a review of this work. Change your files as "
           "the review asks. There is one mend, and no further review.\n\n")
TASK = "# Task\nWrite greet and README.md.\n"
TWO_EACH = ROUND.replace("LETTERS=C D", "LETTERS=C D E F")
LABEL = "mend a1b2c3"


def folder_of(tmp_path):
    return tmp_path / "bench" / "round één"


def add_review(tmp_path, conf=TWO_EACH, models=("invented/alpha", "invented/beta")):
    (folder_of(tmp_path) / "review.md").write_text(REVIEW, encoding="utf-8")
    (folder_of(tmp_path) / "round.conf").write_text(conf, encoding="utf-8")
    for model in models:
        mended = tmp_path / "stub" / "mends" / model
        mended.mkdir(parents=True)
        (mended / "greet").write_text(f"#!/bin/sh\necho {model}, mended\n", encoding="utf-8")


@pytest.fixture
def mending(bench):  # noqa: F811
    add_review(bench)
    return bench


def run_lines(tmp_path):
    """Each card job's words, by its name."""
    return {call[call.index("--name") + 1]: call for call in calls(tmp_path) if call[0] == "server-card" and "run" in call}


def option(words, name):
    return words[words.index(name) + 1]


def key_of(tmp_path, name="key-C-D.json"):
    key = json.loads((tmp_path / "keys" / name).read_text(encoding="utf-8"))
    return {letter: os.path.basename(os.path.dirname(source)) for letter, source in key.items()}


def refusal(tmp_path, capsys):
    code = run(tmp_path)
    return code, capsys.readouterr().err


# --- the second pass ---

def test_each_model_has_a_second_pass_and_both_its_answers_are_lettered(mending):
    assert run(mending) == 0
    out = mending / "out"
    assert sorted(os.listdir(out)) == ["C", "D", "E", "F", "SUMS-C-D-E-F.txt"]
    assert key_of(mending) == {"C": "alpha-7b", "D": "alpha-7b@mend", "E": "beta.q4", "F": "beta.q4@mend"}
    assert sorted(os.listdir(mending / "work")) == ["alpha-7b", "alpha-7b@mend", "beta.q4", "beta.q4@mend", "round.json"]
    assert (out / "C" / "greet").read_text(encoding="utf-8") == "#!/bin/sh\necho alpha\n"
    assert (out / "D" / "greet").read_text(encoding="utf-8") == "#!/bin/sh\necho invented/alpha, mended\n"
    # What the mend did not touch is the first answer's.
    assert (out / "D" / "README.md").read_text(encoding="utf-8") == "# alpha\n"


def test_the_second_pass_is_one_more_attempt_from_the_first_files_on_the_task_and_the_review(mending):
    assert run(mending) == 0
    jobs = run_lines(mending)
    assert list(jobs) == ["round a1b2c3 alpha-7b", f"{LABEL} alpha-7b", "round a1b2c3 beta.q4", f"{LABEL} beta.q4"]
    first, second = jobs["round a1b2c3 alpha-7b"], jobs[f"{LABEL} alpha-7b"]
    assert "--start-from" not in first and option(first, "--task") == f"{R}/task.md"
    assert (option(second, "--task"), option(second, "--start-from"), option(second, "--dir"), option(second, "--log")) == (
        f"{R}/task-mend.md", f"{R}/home/alpha-7b", f"{R}/attempts/alpha-7b@mend", f"{R}/logs/alpha-7b@mend.jsonl")
    assert (option(second, "--uses"), option(second, "--model"), option(second, "--given")) == ("alpha-7b", "invented/alpha", f"{R}/given")


def test_the_first_files_are_set_apart_afresh_before_the_second_pass_reads_them(mending):
    assert run(mending) == 0
    found = calls(mending)
    second = next(index for index, call in enumerate(found) if "run" in call and f"{LABEL} alpha-7b" in call)
    assert found[second - 3:second] == [["server-card", *S, "status", "--json"],
                                        ["server-copy", *S, "--json", "ls", f"{R}/logs"],
                                        set_apart(S, R, "alpha-7b")]
    assert found[second + 1:second + 4] == [["server-copy", *S, "get", f"{R}/logs/alpha-7b@mend.jsonl", SCRATCH],
                                            set_apart(S, R, "alpha-7b@mend"),
                                            ["server-copy", *S, "get", f"{R}/home/alpha-7b@mend", SCRATCH]]


def test_a_link_left_by_the_first_pass_is_not_there_for_the_second(mending, capsys):
    (mending / "stub" / "run-after-invented").mkdir()
    (mending / "stub" / "run-after-invented" / "alpha").write_text("[ -e secret ] || ln -s /etc/hosts secret\n", encoding="utf-8")
    fail_run(mending, "mend-invented/beta", 6)
    assert run(mending) == 27
    second = mending / "stub" / "server" / R.lstrip("/") / "attempts" / "alpha-7b@mend"
    assert sorted(os.listdir(second)) == ["README.md", "greet", "notes.txt"]


def test_only_the_task_the_given_files_attempt_conf_and_the_task_with_the_review_are_sent(mending, capsys):
    fail_run(mending, "invented/alpha", 6)
    assert run(mending) == 27
    sent = mending / "stub" / "server" / R.lstrip("/")
    assert sorted(os.listdir(sent)) == ["attempt.conf", "attempts", "given", "logs", "task-mend.md", "task.md"]
    assert (sent / "task.md").read_bytes() == TASK.encode()
    assert (sent / "task-mend.md").read_bytes() == (TASK + BETWEEN + REVIEW).encode()
    assert "sent task.md, task-mend.md, 1 given file and attempt.conf to " in capsys.readouterr().out


def test_a_second_pass_cut_short_carries_on_and_the_first_is_not_run_again(mending, capsys):
    stop = fail_run(mending, "mend-invented/alpha", 6)
    assert run(mending) == 27
    assert capsys.readouterr().err.endswith("round: alpha-7b@mend's job did not end its attempt (exit 6): see the messages above; run round again "
                                            "to carry on from where it got.\n")
    assert os.listdir(mending / "out") == []
    stop.unlink()
    (mending / "stub" / "calls.log").unlink()
    assert run(mending) == 0
    jobs = run_lines(mending)
    assert list(jobs) == [f"{LABEL} alpha-7b", "round a1b2c3 beta.q4", f"{LABEL} beta.q4"]
    assert jobs[f"{LABEL} alpha-7b"][-1] == "--resume"
    assert "alpha-7b ended already: skipped\n" in capsys.readouterr().out


def test_a_second_pass_still_on_the_card_is_not_queued_again(mending, capsys):
    stop = fail_run(mending, "mend-invented/alpha", 6)
    assert run(mending) == 27
    stop.unlink()
    job = {"id": 9, "who": "model-bench-tools", "name": f"{LABEL} alpha-7b", "command": []}
    (mending / "stub" / "status.json").write_text(json.dumps({"reservation": None, "running": job, "waiting": [], "ended": []}), encoding="utf-8")
    capsys.readouterr()
    code, said = refusal(mending, capsys)
    assert code == 26
    assert f"job 9 \"{LABEL} alpha-7b\" of this round is still on the card" in said


def test_a_dry_run_says_both_passes_and_sends_nothing(mending, capsys):
    assert run(mending, "--dry-run") == 0
    out = capsys.readouterr().out
    assert out.startswith(f"would send task.md, task-mend.md, 1 given file and attempt.conf to {R}:\n")
    assert "would run alpha-7b@mend on the card:\n" in out and f"{R}/task-mend.md" in out
    assert "letter C, D, E and F into " in out
    assert not (mending / "stub" / "server").exists()


# --- Claude ---

@pytest.fixture
def mending_claude(with_claude):  # noqa: F811
    add_review(with_claude, CLAUDE_ROUND.replace("LETTERS=C D", "LETTERS=C D E F"), ("invented/alpha", "claude-opus-5-5"))
    return with_claude


def test_claude_has_a_second_job_and_a_second_relay_on_one_log_so_one_budget(mending_claude):
    assert run(mending_claude) == 0
    starts = [call for call in job_calls(mending_claude) if call[0] == "start"]
    mend = [*THE_JOB[:-1], "round-a1b2c3-claude-mend"]
    assert [start[1:5] for start in starts] == [THE_JOB, mend]
    second = starts[1]
    assert (option(second, "--start-from"), option(second, "--task"), option(second, "--handover"), option(second, "--dir")) == (
        f"{R}/home/claude", f"{R}/task-mend.md", f"{R}/handover-mend", f"{R}/attempts/claude@mend")
    # The relay last begun is the second pass's.
    relay = (mending_claude / "stub" / "relay.log").read_text(encoding="utf-8").splitlines()
    assert (option(relay, "--handover"), option(relay, "--log"), option(relay, "--budget")) == (
        f"{R}/handover-mend", str(mending_claude / "work" / "claude-relay.jsonl"), "20")
    assert sorted(key_of(mending_claude).values()) == ["alpha-7b", "alpha-7b@mend", "claude", "claude@mend"]


# --- what is refused ---

@pytest.mark.parametrize("letters, many", [("C D", "2 letters"), ("C D E", "3 letters")])
def test_with_a_review_every_model_needs_two_letters(mending, capsys, letters, many):
    (folder_of(mending) / "round.conf").write_text(ROUND.replace("LETTERS=C D", f"LETTERS={letters}"), encoding="utf-8")
    code, said = refusal(mending, capsys)
    assert code == 2
    assert said == (f"round: {folder_of(mending) / 'round.conf'}: LETTERS gives {many} for 2 models, and with review.md each model answers twice: "
                    "give two for each; fix the round's settings and run again.\n")
    assert calls(mending) == []


@pytest.mark.parametrize("how, problem", [
    (lambda path: path.write_text("  \n", encoding="utf-8"), "is empty"),
    (lambda path: path.write_bytes(b"\xff\xfe\x00"), "is not UTF-8 text"),
    (lambda path: (path.unlink(), path.mkdir()), "is not a plain file"),
], ids=["blank", "not text", "a folder"])
def test_a_review_that_cannot_be_given_is_refused_and_nothing_is_sent(mending, capsys, how, problem):
    path = folder_of(mending) / "review.md"
    how(path)
    code, said = refusal(mending, capsys)
    assert (code, said) == (2, f"round: {path} {problem}; write the review there as text, or take it away for one pass.\n")
    assert calls(mending) == []


def test_a_round_may_not_go_on_with_another_review(mending, capsys):
    fail_run(mending, "invented/beta", 6)
    assert run(mending) == 27
    (folder_of(mending) / "review.md").write_text("another\n", encoding="utf-8")
    capsys.readouterr()
    code, said = refusal(mending, capsys)
    assert code == 30 and "review.md is not as it was" in said


def test_a_model_with_no_answer_is_taken_out_with_its_two_letters(mending):
    stop = fail_run(mending, "invented/beta", 6)
    assert run(mending) == 27
    stop.unlink()
    one = TWO_EACH.replace("MODELS=alpha-7b beta.q4", "MODELS=alpha-7b").replace("LETTERS=C D E F", "LETTERS=C D").replace(
        "OPTIONS_beta.q4=--top-k 20\n", "")
    (folder_of(mending) / "round.conf").write_text(one, encoding="utf-8")
    assert run(mending) == 0
    assert sorted(os.listdir(mending / "out")) == ["C", "D", "SUMS-C-D.txt"]


# --- gardener's reading of the second pass, 1 January 13:15Z ---

ONE_OF_TWO = TWO_EACH.replace("MODELS=alpha-7b beta.q4", "MODELS=alpha-7b").replace("LETTERS=C D E F", "LETTERS=C D").replace(
    "OPTIONS_beta.q4=--top-k 20\n", "")


def stopped_in_betas_second_pass(tmp_path, capsys):
    stop = fail_run(tmp_path, "mend-invented/beta", 6)
    assert run(tmp_path) == 27
    stop.unlink()
    capsys.readouterr()
    (tmp_path / "stub" / "calls.log").unlink()


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_model_whose_second_pass_will_not_end_can_be_taken_out_and_its_first_stays_unlettered(mending, capsys):
    stopped_in_betas_second_pass(mending, capsys)
    (folder_of(mending) / "round.conf").write_text(ONE_OF_TWO, encoding="utf-8")
    assert run(mending) == 0
    assert sorted(os.listdir(mending / "out")) == ["C", "D", "SUMS-C-D.txt"]
    assert (mending / "work" / "beta.q4" / "attempt" / "greet").exists()
    assert (f"beta.q4: taken out of the round; its first answer stays in {mending / 'work' / 'beta.q4'}, not lettered; what it left on the server "
            "goes with the round's folder\n") in capsys.readouterr().out


def test_a_model_with_both_its_answers_keeps_its_place(mending, capsys):
    stopped_in_betas_second_pass(mending, capsys)
    only_beta = TWO_EACH.replace("MODELS=alpha-7b beta.q4", "MODELS=beta.q4").replace("LETTERS=C D E F", "LETTERS=E F")
    (folder_of(mending) / "round.conf").write_text(only_beta, encoding="utf-8")
    code, said = refusal(mending, capsys)
    assert code == 30 and "alpha-7b has its answer" in said
    assert os.listdir(mending / "out") == []


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_model_is_not_taken_out_while_its_second_pass_is_on_the_card(mending, capsys):
    stopped_in_betas_second_pass(mending, capsys)
    job = {"id": 9, "who": "model-bench-tools", "name": f"{LABEL} beta.q4", "command": []}
    (mending / "stub" / "status.json").write_text(json.dumps({"reservation": None, "running": job, "waiting": [], "ended": []}), encoding="utf-8")
    (folder_of(mending) / "round.conf").write_text(ONE_OF_TWO, encoding="utf-8")
    code, said = refusal(mending, capsys)
    assert code == 26 and f"\"{LABEL} beta.q4\"" in said


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_both_of_claudes_jobs_are_asked_after_before_it_is_taken_out(mending_claude, capsys):
    stop = fail_run(mending_claude, "mend-claude-opus-5-5", 6)
    assert run(mending_claude) == 27
    stop.unlink()
    (mending_claude / "stub" / "calls.log").unlink()
    only_alpha = ROUND.replace("MODELS=alpha-7b beta.q4", "MODELS=alpha-7b").replace("LETTERS=C D", "LETTERS=C D").replace(
        "OPTIONS_beta.q4=--top-k 20\n", "")
    (folder_of(mending_claude) / "round.conf").write_text(only_alpha, encoding="utf-8")
    assert run(mending_claude) == 0
    assert [call[:5] for call in job_calls(mending_claude)] == [["status", *THE_JOB], ["status", *THE_JOB[:-1], "round-a1b2c3-claude-mend"]]


def leave_folders(tmp_path):
    """alpha's first answer has tests in a folder, a dot file and what Python leaves behind."""
    (tmp_path / "stub" / "run-after-invented").mkdir()
    (tmp_path / "stub" / "run-after-invented" / "alpha").write_text(
        "mkdir -p tests __pycache__ && echo x > tests/test_own.py && echo 1 > .env && echo 2 > __pycache__/a.pyc\n", encoding="utf-8")


NOT_CARRIED = "Folders, and files whose names begin with a dot, are not carried over, so these are not in the folder: .env, tests/.\n\n"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_what_the_second_pass_begins_without_is_said_to_us_and_to_the_model(mending, capsys):
    leave_folders(mending)
    fail_run(mending, "mend-invented/beta", 6)
    assert run(mending) == 27
    out = capsys.readouterr().out
    assert "alpha-7b@mend: begins without .env, tests/: only the plain files at the top of the first answer are carried over\n" in out
    assert "beta.q4@mend: begins without" not in out
    sent = mending / "stub" / "server" / R.lstrip("/")
    assert (sent / "task-mend-alpha-7b.md").read_bytes() == (TASK + BETWEEN + NOT_CARRIED + REVIEW).encode()
    assert (sent / "task-mend.md").read_bytes() == (TASK + BETWEEN + REVIEW).encode()
    jobs = run_lines(mending)
    assert option(jobs[f"{LABEL} alpha-7b"], "--task") == f"{R}/task-mend-alpha-7b.md"
    assert option(jobs[f"{LABEL} beta.q4"], "--task") == f"{R}/task-mend.md"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_second_pass_carried_on_is_asked_the_same_task_with_what_it_lacks(mending, capsys):
    leave_folders(mending)
    stop = fail_run(mending, "mend-invented/alpha", 6)
    assert run(mending) == 27
    stop.unlink()
    (mending / "stub" / "calls.log").unlink()
    assert run(mending) == 0
    assert option(run_lines(mending)[f"{LABEL} alpha-7b"], "--task") == f"{R}/task-mend-alpha-7b.md"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_note_at_the_head_of_the_review_is_not_sent(mending):
    (folder_of(mending) / "review.md").write_text("<!-- whose review this was: invented -->\n\n" + REVIEW, encoding="utf-8")
    fail_run(mending, "invented/alpha", 6)
    assert run(mending) == 27
    assert (mending / "stub" / "server" / R.lstrip("/") / "task-mend.md").read_bytes() == (TASK + BETWEEN + REVIEW).encode()


@pytest.mark.parametrize("text, problem", [
    ("<!-- not closed\n" + REVIEW, "begins with <!--, a note that is never closed"),
    ("<!-- all of it -->\n", "is empty"),
], ids=["never closed", "nothing but a note"])
@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_review_that_is_a_note_and_nothing_more_is_refused(mending, capsys, text, problem):
    path = folder_of(mending) / "review.md"
    path.write_text(text, encoding="utf-8")
    code, said = refusal(mending, capsys)
    assert (code, said) == (2, f"round: {path} {problem}; write the review there as text, or take it away for one pass.\n")
    assert calls(mending) == []
