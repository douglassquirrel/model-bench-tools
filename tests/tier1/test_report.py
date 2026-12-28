"""Tier 1: the part of the report for one attempt, from its log's events (PLAN.md, "Step 2",
attempt-report). The events are invented."""

import pytest

from modelbenchtools.report import section

SUITE_OK = ("[ran: python3 -m unittest -v test_prog test_new]\nexit 0\ntest_a ... ok\n"
            + "-" * 70 + "\nRan 41 tests in 3.210s\n\nOK\n")
SUITE_FAILED = ("[ran: python3 -m unittest test_prog]\nexit 1\n" + "-" * 70
                + "\nRan 12 tests in 0.500s\n\nFAILED (failures=2)\n")


def log(*middle, ending=None):
    start = {"t": 0.0, "event": "start", "model": "secret-model-name", "think": True,
             "command_seconds": 300}
    end = {"t": 2250.0, "event": "end", "turn": 12, "minutes": 37.5}
    return [start, *middle, *(ending or []), end]


def answer(turn, finish="stop"):
    return {"t": 1.0, "event": "answer", "turn": turn, "usage": {}, "finish": finish,
            "reasoning_chars": 5, "text": "..."}


def results(turn, text):
    return {"t": 2.0, "event": "results", "turn": turn, "text": text}


def test_a_mending_attempt_that_said_done():
    events = log(answer(1), results(1, SUITE_FAILED), answer(2, "length"),
                 results(2, "[ran: ]\nexit 0\n\n\n[nothing was run: no command was found]"),
                 answer(3), results(3, "[ran: sleep 900]\nexit 124\n\n[stopped after 300 s]"),
                 answer(4), results(4, SUITE_OK),
                 ending=[{"t": 3.0, "event": "done", "turn": 12},
                         {"t": 3.0, "event": "given-check", "unchanged": True, "changed": []},
                         {"t": 3.0, "event": "changed-from-start", "files": {
                             "prog": {"lines_added": 2, "lines_removed": 1, "lines_before": 2,
                                      "lines_after": 3},
                             "README.md": "unchanged", "notes.txt": "gone"},
                          "new_files": ["extra.txt"]}])
    assert section("M", events, mends="K", before=["", "Ran 40 tests", "", "FAILED (errors=1)"]) == [
        "## M (K mended)",
        "",
        "- Ended: said it was done after 12 answers, 37.5 min.",
        "- The one-command cut: 300 s.",
        "- Test runs in its results: 2; the last, as printed:",
        "",
        "```",
        "-" * 70 + "\nRan 41 tests in 3.210s\n\nOK",
        "```",
        "",
        "- Given files unchanged at the end, by the harness's own check: yes.",
        ("- Change from the start: prog +2 -1 (2 to 3 lines), README.md unchanged, notes.txt gone; "
         "new files: extra.txt."),
        ("- The harness: commands run empty 1; commands not run (nothing read) 1; commands cut at "
         "the limit 1; answers cut at the length limit 1 of 4, and not told so where whole blocks came before the cut."),
        "- Before: Ran 40 tests / FAILED (errors=1).",
    ]


def test_suite_words_count_only_runs_of_the_whole_suite():
    events = log(answer(1), results(1, SUITE_OK), answer(2), results(2, SUITE_FAILED))
    lines = section("N", events, suite=["test_prog", "test_new"])
    assert "- Test runs in its results: 1; the last, as printed:" in lines
    assert "Ran 41 tests" in lines[lines.index("```") + 1]


def test_an_attempt_with_no_test_run_stuck_and_given_files_changed():
    events = log(answer(1), results(1, "[ran: ls]\nexit 0\n"),
                 ending=[{"t": 3.0, "event": "stuck", "turn": 9},
                         {"t": 3.0, "event": "given-check", "unchanged": False,
                          "changed": ["test_prog.py", "standin"]}])
    lines = section("G", events)
    assert lines[0] == "## G"
    assert "- Ended: stuck (nine answers in a row with no block) after 12 answers, 37.5 min." in lines
    assert "- Test runs in its results: none." in lines
    assert ("- Given files unchanged at the end, by the harness's own check: no: test_prog.py, "
            "standin.") in lines
    assert not any(line.startswith("- Change from the start") for line in lines)


def test_a_model_that_stopped_answering_and_one_that_ran_out_of_time():
    errors = [{"t": 1.0, "event": "error", "turn": 3, "error": "refused"}] * 6
    assert "- Ended: the model stopped answering after 12 answers, 37.5 min." in section(
        "H", log(answer(1), results(1, "x"), *errors))
    assert "- Ended: did not say done (a limit was reached) after 12 answers, 37.5 min." in section(
        "H", log(answer(1), results(1, "x")))


def test_a_test_run_in_another_form_is_shown_by_its_end():
    text = "[ran: python3 t.py]\nexit 1\n" + "x" * 700 + "\nRan 3 tests oddly"
    lines = section("J", log(answer(1), results(1, text)))
    assert lines[lines.index("```") + 1] == text[-600:].strip()


def test_the_model_is_never_named():
    lines = section("M", log(answer(1), results(1, SUITE_OK)), mends="K")
    assert not any("secret-model-name" in line for line in lines)


def test_a_model_that_never_answered_at_all():
    errors = [{"t": 1.0, "event": "error", "turn": 1, "error": "refused"}] * 6
    assert "- Ended: the model stopped answering after 12 answers, 37.5 min." in section(
        "H", log(*errors))


BUDGET = "the budget of USD 5 is reached (USD 5.01 spent)"


def test_an_attempt_the_relay_stopped_says_so_and_why():
    stopped = {"t": 3.0, "event": "stopped", "turn": 1, "why": BUDGET}
    assert (f'- Ended: stopped by the relay ("{BUDGET}") after 12 answers, 37.5 min.'
            in section("C", log(answer(1), results(1, "x"), stopped)))


def test_a_stopped_attempt_carried_on_ends_as_its_last_stretch_did():
    stopped = {"t": 3.0, "event": "stopped", "turn": 1, "why": "first stop"}
    middle_end = {"t": 3.5, "event": "end", "turn": 1, "minutes": 0.1}
    resume = {"t": 4.0, "event": "resume", "turn": 1, "used_minutes": 0.1}
    carried_on = [answer(1), results(1, "x"), stopped, middle_end, resume, answer(2),
                  results(2, "y")]
    assert "- Ended: did not say done (a limit was reached) after 12 answers, 37.5 min." in section(
        "C", log(*carried_on))
    again = {"t": 5.0, "event": "stopped", "turn": 2, "why": BUDGET}
    assert (f'- Ended: stopped by the relay ("{BUDGET}") after 12 answers, 37.5 min.'
            in section("C", log(*carried_on, again)))


@pytest.mark.parametrize("why, said", [
    ("gave up", "the model stopped answering"), ("done", "said it was done"), ("stuck", "stuck (nine answers in a row with no block)")])
def test_why_the_end_says_it_came_is_believed(why, said):
    events = log(answer(1), results(1, "x"))
    events[-1]["why"] = why
    assert f"- Ended: {said} after 12 answers, 37.5 min." in section("C", events)


@pytest.mark.parametrize("why", ["turns", "minutes"])
def test_an_end_at_a_limit_is_said_as_that(why):
    events = log(answer(1), results(1, "x"))
    events[-1]["why"] = why
    assert "- Ended: did not say done (a limit was reached) after 12 answers, 37.5 min." in section("C", events)


def test_an_older_attempt_whose_last_asking_failed_ended_for_want_of_its_model():
    # Five answers with no block and one failure ended it, before the two were counted apart.
    failed = {"t": 3.0, "event": "error", "turn": 12, "error": "gone"}
    check = {"t": 3.0, "event": "given-check", "unchanged": True, "changed": []}
    assert "- Ended: the model stopped answering after 12 answers, 37.5 min." in section("C", log(answer(1), results(1, "x"), failed, check))


def test_a_model_that_was_told_of_every_cut_is_said_so():
    events = log(answer(1, "length"), results(1, SUITE_OK), answer(2))
    events[0]["tells_of_a_cut"] = True
    assert "; answers cut at the length limit 1 of 2, each told so." in "\n".join(section("N", events))
    events[1]["finish"] = "stop"
    assert "; answers cut at the length limit 0 of 2." in "\n".join(section("N", events))


def test_waits_of_a_minute_and_more_that_were_left_out_of_the_minutes_are_said_together():
    events = log({**answer(1), "unanswered": 7140.0}, {"t": 1.0, "event": "error", "turn": 2, "error": "none", "unanswered": 3600.0},
                 {**answer(2), "unanswered": 59.0}, results(2, "x"))
    assert section("C", events)[3] == "- Left out of its minutes: 179 min in which nobody answered it."


def test_short_waits_are_not_said():
    events = log({**answer(1), "unanswered": 59.0}, {**answer(2), "unanswered": 2.0}, results(2, "x"))
    assert "Left out" not in "\n".join(section("C", events))


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_model_told_of_a_cut_only_since_the_run_was_resumed_is_said_so():
    events = log(answer(1, "length"), results(1, SUITE_OK), answer(2))
    events.insert(2, {"t": 2.0, "event": "resume", "turn": 1, "tells_of_a_cut": True, "used_minutes": 1.0})
    assert "; answers cut at the length limit 1 of 2, told so only since the run was resumed." in "\n".join(section("N", events))
