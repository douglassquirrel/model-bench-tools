"""Tier 1: what of an attempt's folder is brought home (Request 110)."""

import pytest


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("entries, first, brought, left", [
    ([("A.py", "file"), ("a.py", "file")], ["a.py"], ["a.py"], [("A.py", "its name differs only in capitals from 'a.py'")]),
    ([("Notes/x", "file"), ("notes", "file")], [], ["Notes/x"], [("notes", "its name differs only in capitals from 'Notes'")]),
    ([("Lib/a", "file"), ("lib/b", "file")], [], ["Lib/a", "lib/b"], []),
    ([("l", "link"), ("p", "other"), ("f", "file")], [], ["f"], [("l", "a link"), ("p", "not a plain file")]),
])
def test_only_plain_files_that_a_mac_keeps_apart_are_brought_home(entries, first, brought, left):
    from modelbenchtools.bringhome import choose
    assert choose(entries, first) == (brought, left)
