"""Tier 2: mark takes no flag from its first letters (LOBSTER-RULES.md, non-negotiable 7)."""

import pytest

from modelbenchtools.mark import main

FILES = ["--key", "k.json", "--marks", "m.jsonl", "--scheme", "s.json"]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("argv", [
    ["desk", "--sheet", "s.jsonl", "--ou", "p.md"],
    ["desk", "--sh", "s.jsonl", "--out", "p.md"],
    ["read", "--pag", "p.md", "--sheet", "s.jsonl", "--out", "m.jsonl"],
    ["sheets", "--items", "i.jsonl", "--sets", "a=a.jsonl", "b=b.jsonl", "--out", "o", "--ke", "k"],
    ["sheets", "--items", "i.jsonl", "--sets", "a=a.jsonl", "b=b.jsonl", "--out", "o", "--key",
     "k", "--per", "5"],
    ["run", "--brief", "b.md", "--sheet", "s.jsonl", "--ou", "o.jsonl"],
    ["run", "--brief", "b.md", "--sheet", "s.jsonl", "--out", "o.jsonl", "--pair"],
    ["tally", *FILES, "--ou", "t.md"],
    ["tally", *FILES, "--out", "t.md", "--pair"],
    ["tally", *FILES, "--out", "t.md", "--earlier-k", "k2.json"],
])
def test_a_shortened_flag_is_refused_by_the_parser_never_read_as_another(argv, capsys):
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "error:" in err and "cannot read" not in err and "Traceback" not in err
