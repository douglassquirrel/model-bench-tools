"""Tier 2: a coder's answers of one round asked for together, so that its jobs stand side by side in the card's queue (PLAN.md, "A round of
a coder's answers together"), against stand-ins for lmt-code, git and server-tools. No model is ever asked."""

import json
import os
import shlex

import pytest
from conftest import fixed_now
from replays import (
    STUBS,
    WRONG,
    coder_runs,
    coder_will,
    make_bench,
    make_past_task,
    marked_by_content,
    write_conf,
)
from tasks import GOOD

RELEASES = {"in-house-tools": "aaa111", "model-manager-tools": "bbb222", "server-tools": "ccc333"}


@pytest.fixture
def bench(tmp_path, monkeypatch):
    made = make_bench(tmp_path, monkeypatch)
    marked_by_content(made, monkeypatch)
    write_conf(made.folder, MAKERS="flash", MENDS="0", **{key: None for key in (
        "KIND_small", "MODEL_small", "EFFORT_small", "CALL_USD_small", "USD_CEILING", "CLAUDE")})
    return made


def conf(bench, **changes):
    path = bench.folder / "replay.conf"
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.partition("=")[0] not in changes]
    path.write_text("\n".join([*lines, *(f"{key}={value}" for key, value in changes.items())]) + "\n", encoding="utf-8")


def installed(bench, **releases):
    for name, release in releases.items():
        folder = bench.stub / "server" / "data" / "work" / name.replace("_", "-")
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / "current").is_symlink():
            (folder / "current").unlink()
        (folder / "current").symlink_to(f"releases/{release}")


def go(bench, *arguments, **keywords):
    return bench.replay(*arguments, now=fixed_now, **keywords)


def steps(bench, do="ask"):
    path = bench.work / "steps.jsonl"
    found = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    return [step for step in found if step["do"] == do]


def card(bench):
    from modelbenchtools.replaymoney import card_seconds

    return float(card_seconds(str(bench.work)).spent)


def test_all_first_answers_are_asked_for_before_any_is_waited_for(bench, capsys):
    coder_will(bench, 1)
    coder_will(bench, 2)
    bench.steer("coder-waits-1", "2\n")
    assert go(bench) == 0
    out = capsys.readouterr().out
    assert ("flash jam-jars: asking\nflash jam-lids: asking\nflash jam-jars: answered, 84 seconds of the card (61 waiting for it): "
            "jam/spread.py\nflash jam-lids: answered, ") in out
    assert [(step["task"], step["together"]) for step in steps(bench)] == [("jam-jars", 2), ("jam-lids", 2)]
    assert [step["passes"] for step in steps(bench, "mark")] == [True, True]


def test_the_mends_of_a_round_are_asked_for_together_too_and_only_those_that_are_due(bench):
    make_past_task(bench.folder / "tasks" / "jam-pots")
    conf(bench, MENDS="2")
    for number, module in ((1, WRONG), (2, GOOD), (3, WRONG)):
        coder_will(bench, number, module=module)
    coder_will(bench, 4, module=WRONG, mended=1)
    coder_will(bench, 5, mended=1)
    coder_will(bench, 6, mended=2)
    bench.steer("coder-waits-4", "5\n")
    assert go(bench) == 0
    assert [(step["round"], step["task"], step["together"]) for step in steps(bench)] == [
        (0, "jam-jars", 3), (0, "jam-lids", 3), (0, "jam-pots", 3), (1, "jam-jars", 2), (1, "jam-pots", 2), (2, "jam-jars", 1)]


def test_an_answer_that_cannot_be_used_does_not_hold_up_the_others(bench):
    conf(bench, MENDS="1")
    coder_will(bench, 1, module=None, exit_code=20, unusable="no change in it")
    coder_will(bench, 2)
    coder_will(bench, 3, mended=1)
    assert go(bench) == 0
    assert bench.marked == [("jam-lids", "A"), ("jam-jars", "B")]


def test_only_as_many_are_begun_as_the_ceiling_has_room_for_and_the_others_after_them(bench):
    make_past_task(bench.folder / "tasks" / "jam-pots")
    conf(bench, CARD_SECONDS_CEILING="1300")
    for number in (1, 2, 3):
        coder_will(bench, number, ran_s=5.0)
    bench.steer("coder-waits-1", "2\n")
    assert go(bench) == 0
    assert [step["together"] for step in steps(bench)] == [2, 2, 1]
    assert card(bench) == 15


def test_half_the_ceiling_is_looked_at_before_the_next_ones_are_begun(bench, capsys):
    make_past_task(bench.folder / "tasks" / "jam-pots")
    conf(bench, CARD_SECONDS_CEILING="1300")
    for number, seconds in ((1, 400.0), (2, 300.0), (3, 5.0)):
        coder_will(bench, number, ran_s=seconds)
    assert go(bench) == 29
    assert "half of CARD_SECONDS_CEILING is used (700 seconds of 1300)" in capsys.readouterr().err
    assert coder_runs(bench) == 2 and len(steps(bench)) == 2
    assert go(bench, "--past-half") == 0


def test_they_are_begun_some_seconds_apart(bench, monkeypatch):
    from modelbenchtools import replayrun

    coder_will(bench, 1)
    coder_will(bench, 2)
    paused = []

    def pause(seconds):
        paused.append(seconds)
        bench.until_the_coder_began(seconds)

    monkeypatch.setattr(replayrun, "pause", pause)
    assert go(bench) == 0
    assert paused == [2]


@pytest.mark.parametrize("signal, code", [("INT", 130), ("TERM", 143), ("HUP", 129)])
def test_stopped_with_all_of_them_begun_none_is_left_and_the_next_run_asks_again(bench, capsys, signal, code):
    coder_will(bench, 1)
    bench.steer("coder-waits-1", "9\n")
    bench.steer("coder-stop-me-2", f"{os.getpid()} {signal}\n")
    assert go(bench) == code
    assert steps(bench) == [] and card(bench) == 1080 and "not done" not in capsys.readouterr().out
    for number in (1, 2):
        with pytest.raises(ProcessLookupError):
            os.kill(int((bench.stub / f"coder-pid-{number}.log").read_text(encoding="utf-8")), 0)
        assert not os.path.exists((bench.stub / f"coder-cwd-{number}.log").read_text(encoding="utf-8").strip())
    coder_will(bench, 3)
    coder_will(bench, 4)
    assert go(bench) == 0
    assert coder_runs(bench) == 4 and [step["asked"] for step in steps(bench)] == [2, 2]


def test_every_one_that_answered_is_on_record_though_two_before_it_ended_badly(bench, capsys):
    make_past_task(bench.folder / "tasks" / "jam-pots")
    for number in (1, 2):
        coder_will(bench, number, module=None, exit_code=13, record=False)
    coder_will(bench, 3)
    assert go(bench) == 26
    assert "two calls in a row ended badly" in capsys.readouterr().err
    assert [step["task"] for step in steps(bench)] == ["jam-pots"] and bench.marked == []


def test_one_that_cannot_be_begun_lets_the_others_come_home_first(bench, monkeypatch, capsys):
    from modelbenchtools import replaycoder
    from modelbenchtools.errors import ExamError

    real, made = replaycoder.make_checkout, []

    def make_checkout(copy):
        made.append(copy)
        if len(made) == 2:
            raise ExamError("its copy could not be made a git checkout", 20)
        real(copy)

    monkeypatch.setattr(replaycoder, "make_checkout", make_checkout)
    coder_will(bench, 1)
    assert go(bench) == 20
    assert "replay: flash jam-lids: its copy could not be made a git checkout" in capsys.readouterr().err
    assert [(step["task"], step["together"]) for step in steps(bench)] == [("jam-jars", 1)] and coder_runs(bench) == 1


def test_the_releases_on_the_server_are_asked_before_each_round_and_kept_with_each_answer(bench, monkeypatch):
    installed(bench, in_house_tools="aaa111", model_manager_tools="bbb222", server_tools="ccc333", film_tools="ddd444")
    conf(bench, MENDS="1")
    coder_will(bench, 1, module=WRONG)
    coder_will(bench, 2, module=WRONG)
    coder_will(bench, 3, mended=1)
    coder_will(bench, 4, mended=1)
    assert go(bench) == 0
    assert [step["server"] for step in steps(bench)] == [RELEASES] * 4
    asked = [call for call in bench.calls() if "server-tools" in call]
    assert len(asked) == 2
    assert asked[0][-5:] == ["sh", "/data/work", "in-house-tools", "model-manager-tools", "server-tools"]


@pytest.mark.parametrize("before", ["nothing installed", "not reached"])
def test_a_server_that_does_not_say_its_releases_stops_nothing(bench, monkeypatch, before):
    if before == "not reached":
        from modelbenchtools import replayserver

        installed(bench, server_tools="ccc333")
        monkeypatch.setattr(replayserver, "ASKS_RELEASES", "exit 255")
    coder_will(bench, 1)
    coder_will(bench, 2)
    assert go(bench) == 0
    assert [step["server"] for step in steps(bench)] == [None, None]


def test_a_dry_run_says_how_many_jobs_stand_in_the_queue_at_once_and_the_limit_of_each(bench, capsys):
    assert bench.dry() == 0
    assert ("\nflash: the answers of a round are asked for together, at most 2 jobs at once in the card's queue, each of at most 9m\n"
            in capsys.readouterr().out)
    conf(bench, CARD_SECONDS_CEILING="3000", LIMIT_flash="40m")
    assert bench.dry() == 0
    assert ("at most 1 job at once in the card's queue, each of at most 40m; over 30 minutes is a long job where card's settings are the "
            "usual ones, and every short one goes before it\n") in capsys.readouterr().out


def table(bench, capsys, *arguments):
    from modelbenchtools.replay import main

    capsys.readouterr()
    assert main(["table", str(bench.work), *arguments]) == 0
    return capsys.readouterr().out


def test_the_table_says_that_they_were_asked_for_together_and_what_was_on_the_server(bench, capsys):
    installed(bench, in_house_tools="aaa111", model_manager_tools="bbb222", server_tools="ccc333")
    conf(bench, MENDS="1")
    coder_will(bench, 1, module=WRONG)
    coder_will(bench, 2, module=WRONG)
    assert go(bench) == 26
    installed(bench, server_tools="eee555")
    for number in (5, 6):
        coder_will(bench, number, mended=1)
    assert go(bench) == 0
    out = table(bench, capsys)
    assert ("How the coders were asked:\nflash: the answers of a round together, at most 2 at once; the seconds to an answer hold its wait "
            "behind the others\n") in out
    assert ("The releases on the server when the coders were asked:\nin-house-tools aaa111, model-manager-tools bbb222, server-tools "
            "ccc333\nfrom flash jam-jars, mend 1, on: in-house-tools aaa111, model-manager-tools bbb222, server-tools eee555\n") in out
    found = json.loads(table(bench, capsys, "--json"))
    assert found["asked together"] == {"flash": 2}
    assert found["server"] == [
        {"from": {"maker": "flash", "round": 0, "task": "jam-jars"}, "releases": RELEASES},
        {"from": {"maker": "flash", "round": 1, "task": "jam-jars"}, "releases": {**RELEASES, "server-tools": "eee555"}}]


def test_the_table_says_of_answers_from_before_that_they_were_asked_for_one_by_one(bench, capsys):
    coder_will(bench, 1)
    coder_will(bench, 2)
    assert go(bench) == 0
    path = bench.work / "steps.jsonl"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    path.write_text("".join(json.dumps({key: value for key, value in line.items() if key not in ("together", "server")}) + "\n"
                            for line in lines), encoding="utf-8")
    out = table(bench, capsys)
    assert "How the coders were asked:\nflash: one answer after another\n" in out
    assert "The releases on the server" not in out


def test_the_table_says_when_the_releases_are_not_known(bench, capsys):
    coder_will(bench, 1)
    coder_will(bench, 2)
    assert go(bench) == 0
    assert "The releases on the server when the coders were asked:\nnot known\n" in table(bench, capsys)


def test_the_seconds_to_an_answer_are_its_own_though_one_before_it_is_waited_for(bench):
    coder_will(bench, 1)
    coder_will(bench, 2)
    bench.steer("coder-sleeps-1", "1\n")
    assert go(bench) == 0
    first, second = steps(bench)
    assert second["seconds"] < first["seconds"] - 0.5


def test_a_stop_says_how_many_jobs_may_still_stand_on_the_card_and_how_to_take_them_off(bench, capsys):
    coder_will(bench, 1)
    bench.steer("coder-waits-1", "9\n")
    bench.steer("coder-stop-me-2", f"{os.getpid()} INT\n")
    assert go(bench) == 130
    card = [os.path.join(STUBS, "server-tools", "server-card"), "--settings", str(bench.home / "projects/servers/servers.conf"), "--server",
            "invented", "--run-as", "miao"]
    assert (f"2 of the coder's jobs that were begun may still stand in the card's queue or run there: `{shlex.join([*card, 'status'])}` "
            f"shows them and `{shlex.join([*card, 'stop'])} JOB` takes one off.") in capsys.readouterr().err


def test_a_dry_run_says_how_far_the_ceiling_can_be_passed(bench, capsys):
    assert bench.dry() == 0
    assert ("CARD_SECONDS_CEILING counts each job at one LIMIT, and lmt-code may ask once more by itself: it can be passed by up "
            "to one LIMIT for each job begun.\n") in capsys.readouterr().out
