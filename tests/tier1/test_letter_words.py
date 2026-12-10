"""Tier 1: how letter names the letters it gave (PLAN.md, "letter")."""

import pytest

from modelbenchtools.letter import _and


@pytest.mark.parametrize("letters, words", [
    (["G"], "G"), (["G", "H"], "G and H"), (["G", "H", "I"], "G, H and I"),
    (["A", "B", "C", "AA"], "A, B, C and AA"),
])
def test_names_the_letters_in_plain_english(letters, words):
    assert _and(letters) == words
