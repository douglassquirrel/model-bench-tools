"""Tier 1: what a replay's Claude calls cost, kept so that a cut hides nothing (PLAN.md, "replay", step 2)."""

from decimal import Decimal

import pytest

from modelbenchtools.errors import ExamError

pytestmark = pytest.mark.xfail(strict=True, reason="waiting for the code")


def money(work):
    from modelbenchtools.replaymoney import Money

    return Money(str(work))


def test_a_call_counts_at_its_cap_until_it_says_what_it_cost(tmp_path):
    found = money(tmp_path)
    assert found.spent == 0
    first = found.begin("small", 0, "x", "0.50")
    assert found.spent == Decimal("0.50") and money(tmp_path).spent == Decimal("0.50")
    found.end(first, 0.0123)
    second = found.begin("small", 0, "y", "0.50")
    assert found.spent == Decimal("0.5123") and money(tmp_path).spent == Decimal("0.5123")
    found.end(second, 0.61)
    assert money(tmp_path).spent == Decimal("0.6223")


def test_it_knows_how_often_each_answer_was_asked_for(tmp_path):
    found = money(tmp_path)
    for task in ("x", "y", "x"):
        found.begin("small", 0, task, "0.50")
    again = money(tmp_path)
    assert (again.times("small", 0, "x"), again.times("small", 0, "y"), again.times("big", 0, "x")) == (2, 1, 0)


def test_a_cost_cut_short_as_it_was_written_leaves_the_cap(tmp_path):
    found = money(tmp_path)
    found.end(found.begin("small", 0, "x", "0.50"), 0.02)
    path = tmp_path / "money.jsonl"
    path.write_bytes(path.read_bytes()[:-4])
    again = money(tmp_path)
    assert again.spent == Decimal("0.50")
    again.end(again.begin("small", 0, "x", "0.50"), 0.01)
    assert money(tmp_path).spent == Decimal("0.51")


@pytest.mark.parametrize("line", ["nonsense", '{"call": 9, "usd": "0.1"}', '{"call": 1}', '{"call": 1, "usd": "much"}',
                                  '{"call": 1, "usd": "-1"}', '{"call": 1, "usd": "NaN"}'])
def test_a_line_that_cannot_be_read_is_refused(tmp_path, line):
    money(tmp_path).begin("small", 0, "x", "0.50")
    path = tmp_path / "money.jsonl"
    path.write_text(path.read_text(encoding="utf-8") + line + "\n", encoding="utf-8")
    with pytest.raises(ExamError) as raised:
        money(tmp_path)
    assert raised.value.code == 2 and raised.value.message.startswith(f"{path}, line 2, is not a line replay wrote: ")
