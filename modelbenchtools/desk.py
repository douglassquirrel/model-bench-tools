"""desk: the page a person marks at a desk, and the reading of it back as pair marks (PLAN.md,
"mark", "Pair agreement and a desk sheet"). Skeleton: the behaviour is written test-first."""


class DeskError(Exception):
    """A page or sheet that cannot be used; the message says why."""


def page(name, lines):
    raise NotImplementedError


def read_page(text, lines):
    raise NotImplementedError
