"""Tier 1: what a command prints is read as it comes and only its two ends are kept (PLAN.md, "Request 147")."""

import subprocess
import sys
import time

import pytest


def printed():
    from modelbenchtools import printed as module

    return module


def run(script, seconds=20, **how):
    found = []
    code = printed().run_reading([sys.executable, "-c", script], seconds, found.append, **how)
    return code, b"".join(found)


@pytest.mark.parametrize("pieces, left_out, text", [
    ([], 0, ""),
    (["abc", "defgh"], 0, "abcdefgh"),
    (["abcdefgh"], 0, "abcdefgh"),
    (["abcdefghi"], 1, "abc<1>efghi"),
    (["a", "bcdefg", "h", "ijklmnop", "q"], 9, "abc<9>mnopq"),
    (list("abcdefghijklmnopq"), 9, "abc<9>mnopq")])
def test_the_first_and_the_last_are_kept_and_the_rest_counted(pieces, left_out, text):
    for turn in (str, str.encode):
        kept = printed().Kept(3, 5)
        first = [kept.add(turn(piece)) for piece in pieces]
        count, last = kept.end()
        empty = turn("")
        assert count == left_out
        assert empty.join(first) + (turn(f"<{count}>") if count else empty) + (last or empty) == turn(text)


def test_no_more_than_two_ends_are_ever_held():
    kept = printed().Kept(3, 5)
    for _ in range(1000):
        kept.add("x" * 100)
        assert kept.held <= 5 + 100
    assert kept.end() == (100_000 - 8, "xxxxx")


def test_all_it_prints_is_read_and_its_exit_is_said():
    assert run("import sys\nprint('x' * 300000)\nsys.exit(7)") == (7, b"x" * 300000 + b"\n")


def test_its_errors_go_with_its_output_or_apart():
    script = "import sys\nprint('out', flush=True)\nprint('err', file=sys.stderr)"
    assert run(script) == (0, b"out\nerr\n")
    errors = []
    assert run(script, take_errors=errors.append) == (0, b"out\n")
    assert b"".join(errors) == b"err\n"


def test_one_over_its_time_is_ended_and_what_it_said_is_kept():
    code, said = run("import time\nprint('begun', flush=True)\ntime.sleep(60)", seconds=1)
    assert (code, said) == (None, b"begun\n")


def test_one_that_closes_its_output_and_goes_on_is_still_held_to_its_time():
    assert run("import os, time\nos.close(1)\nos.close(2)\ntime.sleep(60)", seconds=1) == (None, b"")


def test_one_that_has_ended_is_not_waited_for_through_what_it_left_running():
    script = ("import subprocess\nleft = subprocess.Popen(['/bin/sleep', '15'])\n"
              "print(left.pid, flush=True)")
    code, said = run(script, seconds=10, start_new_session=True)
    subprocess.run(["/bin/kill", said.decode().strip()], check=False)
    assert code == 0


def test_it_is_ended_when_what_reads_it_fails(monkeypatch):
    def full(_block):
        raise OSError("no room")

    started = []

    class Started(subprocess.Popen):
        def __init__(self, *words, **how):
            super().__init__(*words, **how)
            started.append(self)

    monkeypatch.setattr(subprocess, "Popen", Started)
    with pytest.raises(OSError, match="no room"):
        printed().run_reading([sys.executable, "-c", "import time\nprint('x', flush=True)\ntime.sleep(60)"], 20, full)
    assert started[0].returncode is not None and started[0].returncode < 0


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_what_a_program_printed_before_it_ended_is_read_though_the_time_is_up():
    process = subprocess.Popen([sys.executable, "-c", "print('the last finding')"], stdout=subprocess.PIPE)
    process.wait()
    got = []
    printed()._read(process, [(process.stdout, got.append)], time.monotonic() - 1)
    process.stdout.close()
    assert b"".join(got) == b"the last finding\n"
