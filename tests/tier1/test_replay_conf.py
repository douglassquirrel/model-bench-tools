"""Tier 1: reading replay.conf (PLAN.md, "replay")."""

import pytest
from replays import VALUES, write_conf

from modelbenchtools.errors import ExamError


def read(path):
    from modelbenchtools.replayconf import read_conf

    return read_conf(str(path), "/home/ada")


def refused(tmp_path, **changes):
    path = write_conf(tmp_path, **changes)
    with pytest.raises(ExamError) as raised:
        read(path)
    assert raised.value.code == 2
    start, end = f"{path}: ", "; fix the settings file and run again."
    assert raised.value.message.startswith(start) and raised.value.message.endswith(end)
    return raised.value.message[len(start):-len(end)]


def test_reads_the_makers_in_the_order_they_are_named(tmp_path):
    conf = read(write_conf(tmp_path, SAMPLING_flash="temperature=0.6 top_p=0.9", SETTINGS="~/ning.conf"))
    coder, claude = conf.makers
    assert (coder.name, coder.kind, coder.service, coder.limit) == ("flash", "coder", "flash-svc", "9m")
    assert coder.sampling == ["temperature=0.6", "top_p=0.9"]
    assert (claude.name, claude.kind, claude.model) == ("small", "claude", "claude-invented-1")
    assert (claude.effort, claude.call_usd) == ("medium", "0.50")
    assert (conf.mends, conf.who, conf.usd_ceiling, conf.card_seconds_ceiling) == (2, "jam-bench", 5.0, 3600)
    assert (conf.lmt_code, conf.lmt_profiles) == (VALUES["LMT_CODE"], "/home/ada/profiles.conf")
    assert (conf.claude, conf.settings) == (VALUES["CLAUDE"], "/home/ada/ning.conf")


def test_the_settings_file_and_claude_have_defaults_and_no_sampling_is_sent(tmp_path):
    conf = read(write_conf(tmp_path, CLAUDE=None))
    assert (conf.claude, conf.settings) == ("claude", "/home/ada/.model-bench-tools.conf")
    assert conf.makers[0].sampling == []


def test_a_replay_of_one_kind_needs_only_that_kinds_settings(tmp_path):
    coder = {key: None for key in VALUES if key.endswith("_small") or key in ("USD_CEILING", "CLAUDE")}
    assert [maker.name for maker in read(write_conf(tmp_path, MAKERS="flash", **coder)).makers] == ["flash"]
    claude = {key: None for key in VALUES if key.endswith("_flash") or key.startswith(("LMT_", "CARD_"))}
    assert [maker.name for maker in read(write_conf(tmp_path, MAKERS="small", **claude)).makers] == ["small"]


@pytest.mark.parametrize("changes, said", [
    ({"MAKERS": ""}, "MAKERS must name one or more makers"),
    ({"MAKERS": "flash small flash"}, "MAKERS names flash twice"),
    ({"MAKERS": "Flash small"},
     "MAKERS names Flash: a maker's name is small letters, digits, . and -, and begins with a letter or digit"),
    ({"MAKERS": "../up small"},
     "MAKERS names ../up: a maker's name is small letters, digits, . and -, and begins with a letter or digit"),
    ({"MENDS": "3"}, "MENDS must be 0, 1 or 2"),
    ({"MENDS": "two"}, "MENDS must be 0, 1 or 2"),
    ({"WHO": None}, "missing setting WHO"),
    ({"WHO": "a b"}, "WHO must be a plain name: letters, digits, ., _ and -"),
    ({"KIND_flash": None}, "missing setting KIND_flash"),
    ({"KIND_flash": "person"}, "KIND_flash must be coder or claude"),
    ({"SERVICE_flash": None}, "missing setting SERVICE_flash"),
    ({"SERVICE_flash": "-x"}, "SERVICE_flash must be a card service's name"),
    ({"LIMIT_flash": "9"}, "LIMIT_flash must be the card's time limit, such as 9m or 2h"),
    ({"LIMIT_flash": "0m"}, "LIMIT_flash must be the card's time limit, such as 9m or 2h"),
    ({"SAMPLING_flash": "temperature"}, "SAMPLING_flash must be NAME=VALUE words, such as temperature=0.6"),
    ({"SAMPLING_flash": "'a=1"}, "SAMPLING_flash must be NAME=VALUE words, such as temperature=0.6"),
    ({"MODEL_small": ""}, "MODEL_small must be a model's name"),
    ({"MODEL_small": "--restricted"}, "MODEL_small must be a model's name"),
    ({"EFFORT_small": "some"}, "EFFORT_small must be low, medium, high, xhigh or max"),
    ({"CALL_USD_small": "0"}, "CALL_USD_small must be US dollars, more than 0, such as 0.50"),
    ({"CALL_USD_small": "nan"}, "CALL_USD_small must be US dollars, more than 0, such as 0.50"),
    ({"CALL_USD_small": "1e3"}, "CALL_USD_small must be US dollars, more than 0, such as 0.50"),
    ({"CALL_USD_small": "5.01"}, "CALL_USD_small is over USD_CEILING, so no call could begin"),
    ({"USD_CEILING": "lots"}, "USD_CEILING must be US dollars, more than 0, such as 0.50"),
    ({"USD_CEILING": None}, "missing setting USD_CEILING"),
    ({"CARD_SECONDS_CEILING": "0"}, "CARD_SECONDS_CEILING must be a whole number of seconds, at least 1"),
    ({"CARD_SECONDS_CEILING": None}, "missing setting CARD_SECONDS_CEILING"),
    ({"LMT_CODE": "lmt-code"}, "LMT_CODE must be a whole path, or begin with ~/"),
    ({"LMT_PROFILES": None}, "missing setting LMT_PROFILES"),
    ({"MODEL_flash": "x"}, "unknown setting MODEL_flash"),
    ({"LIMIT_other": "9m"}, "unknown setting LIMIT_other"),
    ({"MAKER": "x"}, "unknown setting MAKER"),
])
def test_refuses_a_setting_that_is_wrong_naming_it(tmp_path, changes, said):
    assert refused(tmp_path, **changes) == said


def test_refuses_a_setting_of_a_kind_no_maker_is(tmp_path):
    changes = {key: None for key in VALUES if key.endswith("_small")}
    assert refused(tmp_path, MAKERS="flash", **changes) == "unknown setting USD_CEILING, CLAUDE"


def test_refuses_a_folder_with_no_replay_conf_and_one_that_is_not_text(tmp_path):
    with pytest.raises(ExamError) as raised:
        read(tmp_path / "replay.conf")
    assert raised.value.message == f"no replay.conf at {tmp_path}/replay.conf: write the replay's settings there " \
        "(README, \"replay\")."
    (tmp_path / "replay.conf").write_bytes(b"MAKERS=\xff\n")
    with pytest.raises(ExamError) as raised:
        read(tmp_path / "replay.conf")
    assert "the file is not UTF-8 text" in raised.value.message


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_coder_may_be_given_thinking_and_more_room(tmp_path):
    coder = read(write_conf(tmp_path, THINK_flash="on", MAX_TOKENS_flash="32000")).makers[0]
    assert (coder.think, coder.max_tokens) == ("on", "32000")
    assert read(write_conf(tmp_path, THINK_flash="off")).makers[0].think == "off"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_without_those_keys_nothing_is_said_of_thinking_or_room(tmp_path):
    coder = read(write_conf(tmp_path)).makers[0]
    assert (coder.think, coder.max_tokens) == ("", "")


@pytest.mark.parametrize("changes, said", [
    pytest.param({"THINK_flash": "yes"}, "THINK_flash must be on or off",
                 marks=pytest.mark.xfail(strict=True, reason="waiting for the code")),
    pytest.param({"THINK_flash": ""}, "THINK_flash must be on or off",
                 marks=pytest.mark.xfail(strict=True, reason="waiting for the code")),
    pytest.param({"MAX_TOKENS_flash": "0"}, "MAX_TOKENS_flash must be a whole number of tokens, at least 1",
                 marks=pytest.mark.xfail(strict=True, reason="waiting for the code")),
    pytest.param({"MAX_TOKENS_flash": "16k"}, "MAX_TOKENS_flash must be a whole number of tokens, at least 1",
                 marks=pytest.mark.xfail(strict=True, reason="waiting for the code")),
    ({"THINK_small": "on"}, "unknown setting THINK_small"),
    ({"MAX_TOKENS_small": "100"}, "unknown setting MAX_TOKENS_small"),
])
def test_refuses_thinking_or_room_that_is_wrong_or_not_a_coders(tmp_path, changes, said):
    assert refused(tmp_path, **changes) == said
