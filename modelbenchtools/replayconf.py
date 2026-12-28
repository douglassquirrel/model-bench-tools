"""Reading a replay's replay.conf: KEY=value lines, read and never run (PLAN.md, "replay")."""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field

from modelbenchtools.errors import ExamError
from modelbenchtools.roundconf import EFFORTS
from modelbenchtools.settings import _parse, _refuse

CODER, CLAUDE = "coder", "claude"
# By kind: what each maker needs of its own (KEY_NAME) and may have; what a replay with such a maker needs and may have.
OF_A_MAKER = {CODER: ("SERVICE", "LIMIT"), CLAUDE: ("MODEL", "EFFORT", "CALL_USD")}
MAY_HAVE = {CODER: ("SAMPLING", "THINK", "MAX_TOKENS"), CLAUDE: ()}
OF_A_KIND = {CODER: ("LMT_CODE", "LMT_PROFILES", "CARD_SECONDS_CEILING"), CLAUDE: ("USD_CEILING",)}
KIND_MAY_HAVE = {CODER: (), CLAUDE: ("CLAUDE",)}

_MAKER = re.compile(r"[a-z0-9][a-z0-9.-]*")
_PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_LIMIT = re.compile(r"[1-9][0-9]*[smh]")
_SECONDS = {"s": 1, "m": 60, "h": 3600}
_USD = re.compile(r"[0-9]+(\.[0-9]+)?")
_SAMPLING = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.+", re.DOTALL)
_TOKENS = re.compile(r"[1-9][0-9]*")


@dataclass
class Maker:
    """A coder has a service, a limit, sampling and perhaps thinking and room; a Claude a model, an effort and the most one
    call may cost. think and max_tokens are empty where lmt-code is to use its own."""

    name: str
    kind: str
    service: str = ""
    limit: str = ""
    sampling: list[str] = field(default_factory=list)
    think: str = ""
    max_tokens: str = ""
    model: str = ""
    effort: str = ""
    call_usd: str = ""

    @property
    def limit_seconds(self):
        return int(self.limit[:-1]) * _SECONDS[self.limit[-1]]


@dataclass
class Conf:
    makers: list[Maker]
    mends: int
    who: str
    settings: str
    lmt_code: str = ""
    lmt_profiles: str = ""
    claude: str = ""
    usd_ceiling: float = 0
    card_seconds_ceiling: int = 0
    values: dict[str, str] = field(default_factory=dict)

    def of_kind(self, kind):
        return [maker for maker in self.makers if maker.kind == kind]


def _names(path, value):
    names = value.split()
    if not names:
        _refuse(path, "MAKERS must name one or more makers")
    for name in names:
        if not _MAKER.fullmatch(name):
            _refuse(path, f"MAKERS names {name}: a maker's name is small letters, digits, . and -, and begins with a "
                          "letter or digit")
        if names.count(name) > 1:
            _refuse(path, f"MAKERS names {name} twice")
    return names


def _check_keys(path, values, names):
    """Every key that must be there is, and no other: those of a kind no maker is are unknown."""
    def need(*keys):
        missing = [key for key in keys if key not in values]
        if missing:
            _refuse(path, "missing setting " + ", ".join(missing))

    need("MENDS", "WHO", *(f"KIND_{name}" for name in names))
    known, needed = {"MAKERS", "MENDS", "WHO", "SETTINGS"}, []
    for name in names:
        kind = values[f"KIND_{name}"]
        if kind not in OF_A_MAKER:
            _refuse(path, f"KIND_{name} must be coder or claude")
        needed += [f"KIND_{name}", *(f"{key}_{name}" for key in OF_A_MAKER[kind]), *OF_A_KIND[kind]]
        known.update([f"{key}_{name}" for key in MAY_HAVE[kind]], KIND_MAY_HAVE[kind])
    unknown = [key for key in values if key not in known and key not in needed]
    if unknown:
        _refuse(path, "unknown setting " + ", ".join(unknown))
    need(*dict.fromkeys(needed))


def _path(path, key, value, home):
    if value.startswith("~/"):
        value = home + value[1:]
    if not os.path.isabs(value):
        _refuse(path, f"{key} must be a whole path, or begin with ~/")
    return value


def _usd(path, key, value):
    if not _USD.fullmatch(value) or float(value) <= 0:
        _refuse(path, f"{key} must be US dollars, more than 0, such as 0.50")
    return float(value)


def _coder(path, name, values):
    service, limit = values[f"SERVICE_{name}"], values[f"LIMIT_{name}"]
    if not _PLAIN.fullmatch(service):
        _refuse(path, f"SERVICE_{name} must be a card service's name")
    if not _LIMIT.fullmatch(limit):
        _refuse(path, f"LIMIT_{name} must be the card's time limit, such as 9m or 2h")
    try:
        sampling = shlex.split(values.get(f"SAMPLING_{name}", ""))
    except ValueError:
        sampling = [""]
    if not all(_SAMPLING.fullmatch(word) for word in sampling):
        _refuse(path, f"SAMPLING_{name} must be NAME=VALUE words, such as temperature=0.6")
    think, room = values.get(f"THINK_{name}"), values.get(f"MAX_TOKENS_{name}")
    if think not in (None, "on", "off"):
        _refuse(path, f"THINK_{name} must be on or off")
    if room is not None and not _TOKENS.fullmatch(room):
        _refuse(path, f"MAX_TOKENS_{name} must be a whole number of tokens, at least 1")
    return Maker(name, CODER, service=service, limit=limit, sampling=sampling, think=think or "", max_tokens=room or "")


def _claude(path, name, values):
    model, effort, call = (values[f"{key}_{name}"] for key in OF_A_MAKER[CLAUDE])
    if not _PLAIN.fullmatch(model):
        _refuse(path, f"MODEL_{name} must be a model's name")
    if effort not in EFFORTS:
        _refuse(path, f"EFFORT_{name} must be {', '.join(EFFORTS[:-1])} or {EFFORTS[-1]}")
    ceiling = _usd(path, "USD_CEILING", values["USD_CEILING"])
    if _usd(path, f"CALL_USD_{name}", call) > ceiling:
        _refuse(path, f"CALL_USD_{name} is over USD_CEILING, so no call could begin")
    return Maker(name, CLAUDE, model=model, effort=effort, call_usd=call)


def _add_the_coders(path, conf, home):
    seconds = conf.values["CARD_SECONDS_CEILING"]
    if not re.fullmatch(r"[0-9]+", seconds) or int(seconds) < 1:
        _refuse(path, "CARD_SECONDS_CEILING must be a whole number of seconds, at least 1")
    conf.card_seconds_ceiling = int(seconds)
    for maker in conf.of_kind(CODER):
        if maker.limit_seconds > conf.card_seconds_ceiling:
            _refuse(path, f"LIMIT_{maker.name} is over CARD_SECONDS_CEILING, so no job could begin")
    conf.lmt_code = _path(path, "LMT_CODE", conf.values["LMT_CODE"], home)
    conf.lmt_profiles = _path(path, "LMT_PROFILES", conf.values["LMT_PROFILES"], home)


def read_conf(path, home):
    """The replay's settings; ExamError (exit 2) naming what is wrong."""
    try:
        with open(path, encoding="utf-8") as handle:
            values = _parse(path, handle.read())
    except FileNotFoundError:
        raise ExamError(f"no replay.conf at {path}: write the replay's settings there (README, \"replay\").", 2) from None
    except UnicodeDecodeError:
        _refuse(path, "the file is not UTF-8 text")
    names = _names(path, values.get("MAKERS", ""))
    _check_keys(path, values, names)
    if values["MENDS"] not in ("0", "1", "2"):
        _refuse(path, "MENDS must be 0, 1 or 2")
    if not _PLAIN.fullmatch(values["WHO"]):
        _refuse(path, "WHO must be a plain name: letters, digits, ., _ and -")
    read = {CODER: _coder, CLAUDE: _claude}
    conf = Conf(makers=[read[values[f"KIND_{name}"]](path, name, values) for name in names], mends=int(values["MENDS"]),
                who=values["WHO"], values=values,
                settings=_path(path, "SETTINGS", values.get("SETTINGS", "~/.model-bench-tools.conf"), home))
    if conf.of_kind(CODER):
        _add_the_coders(path, conf, home)
    if conf.of_kind(CLAUDE):
        conf.claude, conf.usd_ceiling = values.get("CLAUDE", "claude"), float(values["USD_CEILING"])
    return conf
