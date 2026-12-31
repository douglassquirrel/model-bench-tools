"""Tier 1: an attempt's log read again (Request 147, second piece). The logs are invented."""

import pytest

from modelbenchtools.attemptlog import read_events

START = '{"event": "start"}\n'


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_last_line_cut_as_it_was_written_does_not_count(tmp_path):
    (tmp_path / "log.jsonl").write_text(START + '{"event": "ans', encoding="utf-8")
    assert read_events(str(tmp_path / "log.jsonl")) == [{"event": "start"}]


def test_a_whole_line_that_is_not_json_leaves_no_events(tmp_path):
    (tmp_path / "log.jsonl").write_text(START + "not json\n", encoding="utf-8")
    assert read_events(str(tmp_path / "log.jsonl")) == []


@pytest.mark.parametrize("text", ["", "some notes of mine"])
def test_what_is_no_log_leaves_no_events(tmp_path, text):
    (tmp_path / "log.jsonl").write_text(text, encoding="utf-8")
    assert read_events(str(tmp_path / "log.jsonl")) == []
