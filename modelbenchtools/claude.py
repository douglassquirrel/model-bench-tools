"""The Claude half of the reference attempt (PLAN.md, "The Claude reference attempt"). Not built yet."""

PRICES = {"claude-opus-5-5": None}


class ClaudeError(Exception):
    """A plain message about Claude's API."""


def request(body, model, effort):
    return None


def answer(reply):
    return None, None, None, None


def cost(usage, prices):
    return None


def ask(api, body, key):
    return None


def key_from_environment():
    return None
