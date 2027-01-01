"""Every test has a limit of time: one that expects a refusal and waits instead ends, and fails."""

import signal

import pytest


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_every_test_has_a_limit_that_ends_it():
    assert 0 < signal.getitimer(signal.ITIMER_REAL)[0] <= 120
    with pytest.raises(AssertionError, match="ran for more than"):
        signal.getsignal(signal.SIGALRM)(signal.SIGALRM, None)
