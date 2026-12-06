"""Combining the two runs of a test suite, and counting the outcomes."""

KINDS = ("passed", "failed", "error", "skipped", "unsteady")


def combine(first, second):
    """Each test's outcome over both runs: the same twice keeps it; anything else is unsteady."""
    combined = {}
    for test in set(first) | set(second):
        same = test in first and test in second and first[test] == second[test]
        combined[test] = first[test] if same else "unsteady"
    return combined


def count(combined):
    """How many tests had each outcome, and the names of all but the passed, sorted."""
    counts = {kind: 0 for kind in KINDS}
    names = {kind: [] for kind in KINDS if kind != "passed"}
    for test in sorted(combined):
        kind = combined[test]
        counts[kind] += 1
        if kind != "passed":
            names[kind].append(test)
    return counts, names
