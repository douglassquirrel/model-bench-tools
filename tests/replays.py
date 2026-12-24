"""An invented replay for replay's tests (PLAN.md, "replay"): two jam tasks, a coder and a Claude. Nothing here comes from
a real repository or test bank (CLAUDE.md, rule L1)."""

import json
import os
import shutil

from conftest import STUBS
from tasks import make_task, set_key, write

LMT_CODE = os.path.join(STUBS, "in-house-tools", "lmt-code")
CLAUDE = os.path.join(STUBS, "claude")

VALUES = {
    "MAKERS": "flash small", "MENDS": "2", "WHO": "jam-bench",
    "KIND_flash": "coder", "SERVICE_flash": "flash-svc", "LIMIT_flash": "9m",
    "KIND_small": "claude", "MODEL_small": "claude-invented-1", "EFFORT_small": "medium", "CALL_USD_small": "0.50",
    "LMT_CODE": LMT_CODE, "LMT_PROFILES": "~/profiles.conf", "CARD_SECONDS_CEILING": "3600",
    "USD_CEILING": "5", "CLAUDE": CLAUDE,
}


def write_conf(folder, **changes):
    """replay.conf with VALUES, but for changes; a change to None leaves the key out."""
    values = {**VALUES, **changes}
    path = folder / "replay.conf"
    path.write_text("# An invented replay\n" + "".join(
        f"{key}={value}\n" for key, value in values.items() if value is not None), encoding="utf-8")
    return path


def prove(folder):
    """A proof of the task as it is now, written as exam prove writes it, with no test run."""
    from modelbenchtools.task import read_task, task_sum

    results = folder / "results" / "prove" / "20261224T120000Z"
    shutil.rmtree(folder / "results", ignore_errors=True)
    results.mkdir(parents=True)
    (results / "summary.json").write_text(json.dumps(
        {"proven": True, "task": task_sum(read_task(str(folder)))}), encoding="utf-8")


def make_past_task(folder):
    make_task(folder, kept_back=True)
    set_key(folder, "MAY_CHANGE", "jam/spread.py")
    write(folder, {"task.md": "Add jars(grams) to jam/spread.py.\n", "shown": "tests/test_jars.py\njam/__init__.py\n"})
    prove(folder)


def make_replay(folder, **changes):
    folder.mkdir(parents=True)
    for name in ("jam-jars", "jam-lids"):
        make_past_task(folder / "tasks" / name)
    write(folder, {"wrapper.md": "Change the files you are asked to.\n", "mend.md": "This is still wrong.\n"})
    write_conf(folder, **changes)
    return folder
