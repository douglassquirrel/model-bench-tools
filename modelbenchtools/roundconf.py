"""Reading a round's round.conf and this machine's settings for round (PLAN.md, "round in detail")."""


class RoundError(Exception):
    """A round that cannot go on: a plain message, and the exit code for it."""

    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def read_round(path):
    raise NotImplementedError


def read_machine(path, home):
    raise NotImplementedError


def job_name(round_id, service):
    raise NotImplementedError
