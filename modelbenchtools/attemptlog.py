"""Why an attempt ended, as its log says it: for round, which letters only what a model or its limits ended, and attempt-report (PLAN.md, "No mark
wrong in silence")."""

from __future__ import annotations

from modelbenchtools.linelog import Lines

GAVE_UP, STOPPED = "gave up", "stopped"
# Its model was gone, or its relay was told to stop: there is more to come.
CUT_SHORT = (GAVE_UP, STOPPED)


class _NotALog(Exception):
    pass


def read_events(path):
    """The log's events, or none where it is missing or not such a log. A last line cut as it was written does not count."""
    events = []
    try:
        Lines(path, events.append, lambda _number: _NotALog())
    except (OSError, _NotALog):
        return []
    return events if all(isinstance(event, dict) for event in events) else []


def _last_stretch(events):
    resumed = [i for i, event in enumerate(events) if event.get("event") == "resume"]
    return events[resumed[-1] if resumed else 0:]


def the_stop(events):
    """What the relay said when it stopped the attempt's last stretch, or None."""
    stops = [event.get("why", "") for event in _last_stretch(events) if event.get("event") == STOPPED]
    return stops[-1] if stops else None


def worked_out(events):
    """The same as an end's own "why", from the events before it: the end of an attempt made before 25 December 2026 does not say it."""
    kinds = [event.get("event") for event in events]
    for kind in ("done", "stuck"):
        if kind in kinds:
            return kind
    if the_stop(events) is not None:
        return STOPPED
    # The last asking failed: whatever limit was then reached, its model was gone.
    last = next((kind for kind in reversed(kinds) if kind in ("error", "answer", "results")), None)
    return GAVE_UP if last == "error" else "limit"


def why_ended(events):
    """done, stuck, turns, minutes or limit; one of CUT_SHORT; or None: the attempt has not come to an end, for its last event is not one."""
    if not events or events[-1].get("event") != "end":
        return None
    return events[-1].get("why") or worked_out(events)
