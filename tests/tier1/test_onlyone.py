"""Tier 1: a folder or a file that one run at a time may work with (PLAN.md, "One relay at a time for Claude's attempt")."""

import subprocess

import pytest

WAITING = pytest.mark.xfail(strict=True, reason="waiting for the code")


class Busy(Exception):
    pass


@WAITING
@pytest.mark.parametrize("kind", ["folder", "file"])
def test_a_second_run_is_refused_while_the_first_goes_on_and_not_after_it(tmp_path, kind):
    from modelbenchtools.onlyone import only_one

    path = tmp_path if kind == "folder" else tmp_path / "log"
    if kind == "file":
        path.write_text("a line\n", encoding="utf-8")
    with only_one(path, Busy()), pytest.raises(Busy), only_one(path, Busy()):
        raise AssertionError("two at once")
    with only_one(path, Busy()):
        pass
    assert kind == "folder" or path.read_text(encoding="utf-8") == "a line\n"


@WAITING
def test_a_program_begun_meanwhile_does_not_hold_the_place_when_the_run_has_ended(tmp_path):
    from modelbenchtools.onlyone import only_one

    with only_one(tmp_path, Busy()):
        left = subprocess.Popen(["/bin/sleep", "30"])
    try:
        with only_one(tmp_path, Busy()):
            pass
    finally:
        left.kill()
        left.wait()
