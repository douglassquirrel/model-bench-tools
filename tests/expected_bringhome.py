"""The words round's server-run is called with to set an attempt apart, as calls.log holds them: one a line, so the script's lines too."""

from modelbenchtools import bringhome

with open(bringhome.__file__, encoding="utf-8") as handle:
    SCRIPT = handle.read().split("\n")


def set_apart(head, remote, service, files=("greet", "README.md")):
    return ["server-run", *head, "--timeout", "10m", "--args", "python3", "-I", "-c", *SCRIPT,
            f"{remote}/attempts/{service}", f"{remote}/home/{service}", *files]
