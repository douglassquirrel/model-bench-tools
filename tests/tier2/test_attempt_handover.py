"""Tier 2: attempt --handover, each turn handed over in files for a relay to answer (PLAN.md, "The
Claude reference attempt", step 2a; Settled 30). Run in-process against the stand-in bwrap; the
relay is a stand-in that answers whenever attempt waits. Tasks and answers are invented."""

import json
import os

import pytest

from modelbenchtools.attempt import main

STUBS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stubs")
TASK = "# Task\nWrite hello.txt saying hello, then say done.\n"
USAGE = {"input_tokens": 9, "output_tokens": 4}


def said(text, finish="stop"):
    return {"text": text, "reasoning": "", "usage": USAGE, "finish": finish}


class Relay:
    """Stands for claude-relay: each time attempt waits (its sleep), the oldest request without
    an answer is answered with the next of its answers, and the requests are kept."""

    def __init__(self, folder, answers):
        self.folder, self.answers, self.requests, self.waits = folder, list(answers), [], 0

    def __call__(self, seconds):
        self.waits += 1
        names = sorted((n for n in os.listdir(self.folder) if n.startswith("request-")
                        and n.endswith(".json")), key=lambda n: int(n[8:-5]))
        for name in names:
            k = name[8:-5]
            answer = self.folder / f"answer-{k}.json"
            if not answer.exists() and self.answers:
                self.requests.append(json.loads((self.folder / name).read_text()))
                reply = self.answers.pop(0)
                if reply is not None:
                    answer.write_text(reply if isinstance(reply, str) else json.dumps(reply),
                                      encoding="utf-8")
                return


class Clock:
    def __init__(self, step=0.0):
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
    (tmp_path / "checkers").mkdir()
    (tmp_path / "attempt.conf").write_text(
        f"BWRAP={bwrap}\nCHECKERS={tmp_path / 'checkers'}\nPYTHON_SAID=3.14\n", encoding="utf-8")
    (tmp_path / "task.md").write_text(TASK, encoding="utf-8")
    return tmp_path


def arguments(tmp_path, *more, handover="handover"):
    return ["--settings", str(tmp_path / "attempt.conf"), "--task", str(tmp_path / "task.md"),
            "--dir", str(tmp_path / "work"), "--log", str(tmp_path / "log.jsonl"),
            "--model", "claude-opus-5-5", "--handover", str(tmp_path / handover), "--think", "on",
            *more]


def events(tmp_path):
    return [json.loads(line) for line in (tmp_path / "log.jsonl").read_text().splitlines()]


def run(tmp_path, answers, *more, clock=None):
    relay = Relay(tmp_path / "handover", answers)
    code = main(arguments(tmp_path, *more), clock=clock or Clock(), sleep=relay)
    return code, relay


def test_each_turn_is_handed_over_as_the_request_it_would_post_and_the_answer_read_back(setup):
    code, relay = run(setup, [said('<write path="hello.txt">\nhello\n</write>'), said("<done/>")])
    assert code == 0
    assert (setup / "work" / "hello.txt").read_text() == "hello\n"
    first = relay.requests[0]
    assert first["model"] == "claude-opus-5-5" and first["max_tokens"] == 30000
    assert [m["role"] for m in first["messages"]] == ["system", "user"]
    assert first["messages"][1]["content"] == TASK
    assert [m["role"] for m in relay.requests[1]["messages"]] == ["system", "user", "assistant",
                                                                  "user"]
    log = events(setup)
    assert [e["event"] for e in log] == ["start", "answer", "results", "answer", "done", "end"]
    assert log[1]["usage"] == USAGE and log[1]["finish"] == "stop"


def test_the_requests_are_numbered_and_each_written_whole(setup):
    run(setup, [said("<run>true</run>"), said("<done/>")])
    names = sorted(os.listdir(setup / "handover"))
    assert names == ["answer-1.json", "answer-2.json", "ended", "request-1.json", "request-2.json"]


def test_an_error_answer_is_logged_and_the_turn_asked_again(setup):
    code, relay = run(setup, [{"error": "Claude's API refused the turn (HTTP 529): overloaded"},
                              said("<done/>")])
    assert code == 0
    log = events(setup)
    assert [e["event"] for e in log] == ["start", "error", "answer", "done", "end"]
    assert log[1]["error"] == "the relay: Claude's API refused the turn (HTTP 529): overloaded"
    assert relay.requests[0]["messages"] == relay.requests[1]["messages"]


def test_an_answer_that_is_not_the_relays_form_is_logged_as_an_error(setup):
    code, _ = run(setup, ["not json", {"text": "no finish"}, said("<done/>")])
    assert code == 0
    errors = [e["error"] for e in events(setup) if e["event"] == "error"]
    assert errors == [
        (f"{setup / 'handover' / 'answer-1.json'} is not an answer the relay writes ({{\"text\": "
        "...}, {\"error\": ...} or {\"stop\": ...})"),
        (f"{setup / 'handover' / 'answer-2.json'} is not an answer the relay writes ({{\"text\": "
        "...}, {\"error\": ...} or {\"stop\": ...})")]


def test_a_stop_answer_ends_the_attempt_cleanly_and_resume_carries_on(setup, capsys):
    code, _ = run(setup, [said("<run>true</run>"),
                          {"stop": "the budget of USD 1 is reached (USD 1.02 spent)"}])
    assert code == 0
    log = events(setup)
    assert [e["event"] for e in log][-2:] == ["stopped", "end"] and log[-1]["why"] == "stopped"
    assert log[-2]["why"] == "the budget of USD 1 is reached (USD 1.02 spent)"
    assert log[-2]["turn"] == 1 and log[-1]["turn"] == 1
    assert (setup / "handover" / "ended").exists()
    assert "stopped: the budget of USD 1 is reached (USD 1.02 spent); run again with --resume to " \
           "carry on" in capsys.readouterr().out
    code, relay = run(setup, [said("<done/>")], "--resume")
    assert code == 0
    assert "request-3.json" in os.listdir(setup / "handover")
    assert [e["event"] for e in events(setup)][-4:] == ["resume", "answer", "done", "end"]
    assert [m["role"] for m in relay.requests[0]["messages"]][-2:] == ["assistant", "user"]


def test_no_answer_in_the_time_given_is_an_error_and_six_in_a_row_end_the_attempt(setup, capsys):
    code, _ = run(setup, [None] * 6, "--handover-seconds", "5", clock=Clock(step=1.0))
    assert code == 6
    errors = [e["error"] for e in events(setup) if e["event"] == "error"]
    assert len(errors) == 6
    assert errors[0] == (f"no answer from the relay in 5 s ({setup / 'handover' / 'answer-1.json'})")
    assert "the relay did not answer six times in a row" in capsys.readouterr().err
    assert (setup / "handover" / "ended").exists()


def test_the_model_settings_given_are_recorded_in_the_start(setup):
    run(setup, [said("<done/>")], "--model-settings",
        '{"model": "claude-opus-5-5", "effort": "high", "budget_usd": 20}')
    assert events(setup)[0]["settings"]["model_settings"] == {
        "model": "claude-opus-5-5", "effort": "high", "budget_usd": 20}


@pytest.mark.parametrize("more, message", [
    (["--model-settings", "[1]"], ("--model-settings [1]: give a JSON object, such as "
                                  "'{\"effort\": \"high\"}'.\n")),
    (["--model-settings", "{oops"], ("--model-settings {oops: give a JSON object, such as "
                                    "'{\"effort\": \"high\"}'.\n")),
    (["--window", "100000"], ("--window counts the talk at the endpoint's /tokenize, so it is not "
                             "given with --handover; give --max-context instead.\n")),
    (["--endpoint", "http://127.0.0.1:8000/v1/chat/completions"],
     "give --endpoint or --handover, not both.\n"),
])
def test_refusals_with_handover(setup, capsys, more, message):
    assert main(arguments(setup, *more), clock=Clock(), sleep=None) == 2
    assert capsys.readouterr().err == "attempt: " + message
    assert not (setup / "log.jsonl").exists()


def test_neither_an_endpoint_nor_a_handover_folder_is_refused(setup, capsys):
    argv = arguments(setup)
    at = argv.index("--handover")
    del argv[at:at + 2]
    assert main(argv, clock=Clock(), sleep=None) == 2
    assert capsys.readouterr().err == (
        "attempt: give the model's address with --endpoint URL, or a folder to hand each turn "
        "over in with --handover FOLDER.\n")


def test_a_handover_folder_inside_the_attempts_folder_is_refused(setup, capsys):
    argv = arguments(setup, handover="work/handover")
    assert main(argv, clock=Clock(), sleep=None) == 2
    assert capsys.readouterr().err == (
        f"attempt: --handover {setup / 'work' / 'handover'} is inside --dir {setup / 'work'}, "
        "which the model's commands can read; give a folder outside it.\n")


def test_a_new_attempt_refuses_a_handover_folder_holding_an_earlier_attempts_requests(setup,
                                                                                    capsys):
    (setup / "handover").mkdir()
    (setup / "handover" / "request-1.json").write_text("{}", encoding="utf-8")
    assert main(arguments(setup), clock=Clock(), sleep=None) == 3
    assert capsys.readouterr().err == (
        f"attempt: {setup / 'handover'} holds the requests of an earlier attempt; give a new "
        "folder, or --resume to carry on.\n")


def test_the_dry_run_names_the_handover_folder(setup, capsys):
    assert main(arguments(setup, "--dry-run"), clock=Clock(), sleep=None) == 0
    out = capsys.readouterr().out
    assert f"turns handed over in {setup / 'handover'}" in out
    assert not (setup / "handover").exists()


def test_carry_on_starts_an_attempt_when_there_is_no_log(setup):
    code, _ = run(setup, [said("<done/>")], "--carry-on")
    assert code == 0
    assert [e["event"] for e in events(setup)] == ["start", "answer", "done", "end"]


def test_carry_on_resumes_an_attempt_when_its_log_is_there(setup):
    run(setup, [said("<run>true</run>"), {"stop": "the budget is reached"}])
    code, _ = run(setup, [said("<done/>")], "--carry-on")
    assert code == 0
    assert [e["event"] for e in events(setup)][-4:] == ["resume", "answer", "done", "end"]


def test_what_claude_wrote_before_it_was_cut_at_the_length_is_carried_out(setup):
    """Claude's reasoning never comes back, so an answer with none is no sign that the cut fell in it."""
    cut = '<write path="one.txt">\n1\n</write>\n<write path="two.txt">\n2\n</write>\n<write path="three.txt">\nhal'
    relay = Relay(setup / "handover", [said(cut, "length"), said("<done/>")])
    assert main(arguments(setup), clock=Clock(), sleep=relay) == 0
    assert sorted(os.listdir(setup / "work")) == ["one.txt", "two.txt"]
    assert events(setup)[1]["text"] == cut and events(setup)[1]["finish"] == "length"
    assert relay.requests[1]["messages"][2]["content"] == cut


def test_a_claude_cut_before_it_wrote_anything_is_told_so_and_no_empty_message_goes_back(setup):
    relay = Relay(setup / "handover", [said("", "length"), said("<done/>")])
    assert main(arguments(setup), clock=Clock(), sleep=relay) == 0
    talk = relay.requests[1]["messages"]
    assert talk[2]["content"] == "(This answer held no text.)"
    assert "(it was cut off at the length limit: use shorter answers)" in talk[3]["content"]
    assert all(message["content"].strip() for message in talk)


# --- Time in which nobody answered is not the model's (PLAN.md, "One relay at a time for Claude's attempt") ---

class LateRelay(Relay):
    """A relay that is away: each answer, to the newest request, comes only after the seconds given for it, by the attempt's own clock. The attempt
    looks for an answer once a second; its longer pause after an error is no wait for the relay."""

    def __init__(self, folder, answers, clock):
        super().__init__(folder, [answer for _late, answer in answers])
        self.late, self.clock = [late for late, _answer in answers], clock

    def __call__(self, seconds):
        if seconds != 1:
            self.clock.now += seconds
            return
        self.clock.now += self.late.pop(0)
        k = max(int(name[8:-5]) for name in os.listdir(self.folder) if name.startswith("request-") and name.endswith(".json"))
        self.requests.append(json.loads((self.folder / f"request-{k}.json").read_text()))
        reply = self.answers.pop(0)
        if reply is not None:
            (self.folder / f"answer-{k}.json").write_text(json.dumps(reply), encoding="utf-8")


def run_late(tmp_path, answers, *more):
    clock = Clock()
    relay = LateRelay(tmp_path / "handover", answers, clock)
    return main(arguments(tmp_path, *more), clock=clock, sleep=relay), relay


def took(seconds, text):
    return {**said(text), "seconds": seconds}


def test_the_time_in_which_nobody_answered_is_taken_off_the_attempts_clock(setup):
    three_hours = 3 * 3600
    code, relay = run_late(setup, [(three_hours, took(60, "<run>true</run>")), (90, took(90, "<run>true</run>")), (30, took(30, "<done/>"))],
                           "--minutes", "10", "--handover-seconds", "20000")
    assert code == 0
    log = events(setup)
    assert [(e["event"], e["t"]) for e in log] == [
        ("start", 0.0), ("answer", 60.0), ("results", 60.0), ("answer", 150.0), ("results", 150.0), ("answer", 180.0), ("done", 180.0), ("end", 180.0)]
    assert [e["unanswered"] for e in log if e["event"] == "answer"] == [three_hours - 60, 0.0, 0.0]
    assert (log[-1]["why"], log[-1]["minutes"]) == ("done", 3.0)
    assert "minutes left: 9)" in relay.requests[1]["messages"][-1]["content"]


def test_a_wait_with_no_answer_at_all_is_taken_off_too(setup):
    code, _ = run_late(setup, [(4000, None), (30, took(30, "<done/>"))], "--minutes", "10")
    assert code == 0
    log = events(setup)
    assert [(e["event"], e["t"]) for e in log] == [("start", 0.0), ("error", 0.0), ("answer", 35.0), ("done", 35.0), ("end", 35.0)]
    assert log[1]["unanswered"] == 4000.0


def test_a_refusal_of_claudes_counts_for_as_long_as_it_took(setup):
    code, _ = run_late(setup, [(500, {"error": "Claude's API refused the turn (HTTP 529): overloaded", "seconds": 20}), (5, took(5, "<done/>"))])
    assert code == 0
    assert [(e["event"], e["t"], e.get("unanswered")) for e in events(setup)[1:3]] == [("error", 20.0, 480.0), ("answer", 30.0, 0.0)]


def test_nothing_is_taken_off_for_a_relay_that_does_not_say_how_long_claude_took(setup):
    code, _ = run_late(setup, [(100, said("<done/>"))])
    assert code == 0
    assert (events(setup)[1]["t"], events(setup)[1]["unanswered"]) == (100.0, 0.0)




def test_a_question_that_was_not_answered_is_asked_again_word_for_word_after_a_resume(setup):
    """So that an answer the relay has kept, already paid for, still fits it."""
    _, before = run(setup, [said("<run>true</run>"), {"stop": "the budget"}])
    _, after = run(setup, [said("<done/>")], "--resume")
    assert "(answers left: 199; minutes left: 120)" in before.requests[1]["messages"][-1]["content"]
    assert after.requests[0] == before.requests[1]


def test_an_asking_that_fails_before_it_is_handed_over_takes_no_earlier_wait_off_again(setup):
    clock = Clock()

    class ThenGone(LateRelay):
        def __call__(self, seconds):
            super().__call__(seconds)
            os.chmod(self.folder, 0o500)

    relay = ThenGone(setup / "handover", [(500, took(20, "<run>true</run>"))], clock)
    try:
        assert main(arguments(setup), clock=clock, sleep=relay) != 0
    except OSError:
        pass  # Its "ended" cannot be written either.
    finally:
        os.chmod(setup / "handover", 0o700)
    assert [(e["event"], e["unanswered"]) for e in events(setup) if "unanswered" in e] == [("answer", 480.0), *[("error", 0.0)] * 6]


# --- Request 148, first piece: a paid answer is kept, and nothing blind lies where the marker reads ------------


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_handover_folder_inside_the_attempts_folder_by_its_real_path_is_refused(setup, capsys):
    (setup / "work").mkdir(exist_ok=True)
    os.symlink(setup / "work", setup / "link")
    assert main(arguments(setup, handover="link/handover"), clock=Clock(), sleep=None) == 2
    assert "is inside --dir" in capsys.readouterr().err
