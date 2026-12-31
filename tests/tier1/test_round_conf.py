"""Tier 1: reading a round's round.conf and this machine's settings for round (PLAN.md, "round in
detail"). Every model name, letter and setting here is invented."""

import pytest

from modelbenchtools.roundconf import RoundError, job_name, read_machine, read_round

ROUND = """\
# an invented round
MODELS=alpha-7b beta.q4
LETTERS=C D
FILES=greet README.md
THINK=on
MINUTES=480
TURNS=0
COMMAND_SECONDS=300
LIMIT=9h
CHECKERS=yes
OPTIONS=--temperature 1.0 --top-p 0.95
OPTIONS_beta.q4="--top-k 20 --keep-reasoning"
"""


def write(tmp_path, text, name="round.conf"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def with_line(key, value):
    lines = [line for line in ROUND.splitlines() if not line.startswith(key + "=")]
    if value is not None:
        lines.append(f"{key}={value}")
    return "\n".join(lines) + "\n"


def test_reads_every_setting_of_a_round(tmp_path):
    found = read_round(write(tmp_path, ROUND))
    assert found.models == ["alpha-7b", "beta.q4"]
    assert found.letters == ["C", "D"]
    assert found.files == ["greet", "README.md"]
    assert found.think == "on"
    assert (found.minutes, found.turns, found.command_seconds) == (480, 0, 300)
    assert found.limit == "9h"
    assert found.checkers is True
    assert found.options == {"alpha-7b": ["--temperature", "1.0", "--top-p", "0.95"],
                             "beta.q4": ["--temperature", "1.0", "--top-p", "0.95",
                                         "--top-k", "20", "--keep-reasoning"]}


def test_options_may_be_left_out(tmp_path):
    text = with_line("OPTIONS", None)
    text = "\n".join(line for line in text.splitlines() if not line.startswith("OPTIONS_")) + "\n"
    found = read_round(write(tmp_path, text))
    assert found.options == {"alpha-7b": [], "beta.q4": []}


@pytest.mark.parametrize("key", ["MODELS", "LETTERS", "FILES", "THINK", "MINUTES", "TURNS",
                                 "COMMAND_SECONDS", "LIMIT", "CHECKERS"])
def test_refuses_a_round_conf_missing_a_needed_key(tmp_path, key):
    path = write(tmp_path, with_line(key, None))
    with pytest.raises(RoundError) as refused:
        read_round(path)
    assert refused.value.code == 2
    assert refused.value.message == (f"{path}: {key} is missing; fix the round's settings and run "
                                     "again.")


@pytest.mark.parametrize("key, value, problem", [
    ("LETTERS", "C", "LETTERS gives 1 letter for 2 models; give one for each"),
    ("LETTERS", "C C", "LETTERS gives C twice"),
    ("LETTERS", "C d", "LETTERS: d is not one or two capitals"),
    ("MODELS", "alpha-7b alpha-7b", "MODELS gives alpha-7b twice"),
    ("MODELS", "alpha-7b ../beta", ("MODELS: ../beta is not a card service's name (letters, "
                                   "digits, ., _ and -, starting with a letter or digit)")),
    ("MODELS", "", "MODELS is empty"),
    ("FILES", "", "FILES is empty"),
    ("FILES", "greet ../x", "FILES: ../x is not a file name"),
    ("THINK", "maybe", "THINK is 'maybe': give on or off"),
    ("MINUTES", "lots", "MINUTES is 'lots': give a whole number, 0 for no limit"),
    ("TURNS", "-1", "TURNS is '-1': give a whole number, 0 for no limit"),
    ("COMMAND_SECONDS", "0", "COMMAND_SECONDS is '0': give a whole number of seconds, at least 1"),
    ("LIMIT", "nine hours", "LIMIT is 'nine hours': give the card's ceiling like 90m or 8h"),
    ("CHECKERS", "true", "CHECKERS is 'true': give yes or no"),
    ("OPTIONS", "--endpoint http://elsewhere/", ("OPTIONS: --endpoint is not one of the options "
     "a round may set (--temperature, --top-p, --top-k, --min-p, --presence-penalty, "
     "--reasoning-effort, --max-tokens, --max-context, --keep-reasoning)")),
    ("OPTIONS", "--temperature warm", ("OPTIONS: attempt does not take '--temperature warm': "
     "argument --temperature: invalid float value: 'warm'")),
    ("OPTIONS", "--top-p 'unclosed", "OPTIONS cannot be read as words: No closing quotation"),
    ("OPTIONS_gamma", "--top-k 3", "OPTIONS_gamma names gamma, which is not in MODELS"),
    ("SPEED", "fast", "SPEED is not a key round knows (a typing mistake?)"),
])
def test_refuses_a_bad_setting_saying_what_is_wrong(tmp_path, key, value, problem):
    path = write(tmp_path, with_line(key, value))
    with pytest.raises(RoundError) as refused:
        read_round(path)
    assert refused.value.code == 2
    assert refused.value.message == f"{path}: {problem}; fix the round's settings and run again."


def test_refuses_a_line_that_is_not_key_equals_value_and_a_key_given_twice(tmp_path):
    path = write(tmp_path, ROUND + "just words\n")
    with pytest.raises(RoundError, match="line 13 has no = "):
        read_round(path)
    path = write(tmp_path, ROUND + "THINK=off\n")
    with pytest.raises(RoundError, match="THINK is given twice"):
        read_round(path)


def test_refuses_a_round_conf_that_is_not_there(tmp_path):
    path = str(tmp_path / "round.conf")
    with pytest.raises(RoundError) as refused:
        read_round(path)
    assert (refused.value.code, refused.value.message) == (
        2, f"no round.conf at {path}; write the round's settings there (README, \"round\").")


def test_this_machines_settings_have_their_defaults_when_the_file_is_missing(tmp_path):
    found = read_machine("/Users/invented/.model-bench-tools.conf", "/Users/invented")
    assert found.server_tools == "/Users/invented/projects/code/server-tools-code/server-tools"
    assert found.server_settings == "/Users/invented/projects/servers/servers.conf"
    assert found.server == ""
    assert found.server_folder == "/data/work/model-bench-tools"
    assert (found.bwrap, found.checkers_folder, found.python_said) == (
        "/usr/bin/bwrap", "/usr/local/lib/code-checkers/bin", "3.14")


def test_this_machines_settings_read_tilde_quotes_and_comments_and_leave_other_keys(tmp_path):
    path = write(tmp_path, "# mine\nSERVER_TOOLS=~/st\nSERVER='aws'\nSERVER_FOLDER=\"/data/work/x y\"\n"
                           "PYTHON_SAID=3.13\nSETTING=~/somewhere\n", "machine.conf")
    found = read_machine(path, "/Users/invented")
    assert found.server_tools == "/Users/invented/st"
    assert found.server == "aws"
    assert found.server_folder == "/data/work/x y"
    assert found.python_said == "3.13"


def test_this_machines_settings_refuse_a_server_folder_that_is_not_absolute(tmp_path):
    path = write(tmp_path, "SERVER_FOLDER=work/x\n", "machine.conf")
    with pytest.raises(RoundError) as refused:
        read_machine(path, "/Users/invented")
    assert (refused.value.code, refused.value.message) == (
        2, (f"{path}: SERVER_FOLDER is 'work/x': give the folder's whole path on the server, "
           "starting /; fix the settings and run again."))


def test_a_jobs_name_is_the_round_its_service_and_at_most_40_characters():
    assert job_name("20261211-140000-a1b2c3", "alpha-7b") == "round a1b2c3 alpha-7b"
    assert len(job_name("20261211-140000-a1b2c3", "m" * 60)) == 40


def test_this_machines_settings_run_as_nobody_in_particular_unless_run_as_is_given(tmp_path):
    assert read_machine("/Users/invented/.model-bench-tools.conf", "/Users/invented").run_as == ""
    path = write(tmp_path, "RUN_AS=miao\n", "machine.conf")
    assert read_machine(path, "/Users/invented").run_as == "miao"


@pytest.mark.parametrize("name", ["mi ao", "-miao", "mi$ao", "miao;id", "Miao", "mi'ao"])
def test_this_machines_settings_refuse_a_run_as_that_is_not_an_account_name(tmp_path, name):
    path = write(tmp_path, f'RUN_AS="{name}"\n', "machine.conf")
    with pytest.raises(RoundError) as refused:
        read_machine(path, "/Users/invented")
    assert (refused.value.code, refused.value.message) == (
        2, (f"{path}: RUN_AS is {name!r}: give the name of an account on the server (lower-case "
           "letters, digits, - and _, beginning with a letter); fix the settings and run again."))


# --- Request 147, second piece: a settings file that is named and is not there ------------------------------


def test_the_default_settings_file_may_be_missing(tmp_path):
    assert read_machine(str(tmp_path / ".model-bench-tools.conf"), str(tmp_path)).server == ""


def test_any_other_settings_file_that_is_missing_is_refused(tmp_path):
    path = str(tmp_path / "ning.conf")
    with pytest.raises(RoundError) as refused:
        read_machine(path, str(tmp_path))
    assert refused.value.code == 2
    assert refused.value.message == (f"no settings file at {path}: check the name given with --settings, or leave it out "
                                     "for ~/.model-bench-tools.conf.")


@pytest.mark.parametrize("read", [read_round, lambda path: read_machine(path, "/home/invented")], ids=["round", "machine"])
def test_a_settings_file_that_is_not_utf8_text_is_said(tmp_path, read):
    path = tmp_path / "round.conf"
    path.write_bytes(b"MODELS=\xff\n")
    with pytest.raises(RoundError, match="the file is not UTF-8 text"):
        read(str(path))


# --- Request 147, second piece read by gardener: three money mends (31 December 2026) ---------------------


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("word", ["nan", "inf"])
def test_a_round_whose_budget_is_no_limit_is_refused(tmp_path, word):
    text = ("MODELS=claude\nLETTERS=C\nFILES=greet\nTHINK=on\nMINUTES=0\nTURNS=0\nCOMMAND_SECONDS=300\nLIMIT=9h\n"
            f"CHECKERS=yes\nCLAUDE_MODEL=claude-opus-5-5\nCLAUDE_EFFORT=high\nCLAUDE_BUDGET={word}\n")
    path = write(tmp_path, text)
    with pytest.raises(RoundError) as refused:
        read_round(path)
    assert f"CLAUDE_BUDGET is '{word}': give the most the attempt may cost" in refused.value.message
