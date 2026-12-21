"""Reminder policy. A late wake-up still allows time to answer a reminder."""


def due(opened: float, now: float, reminded: bool) -> str | None:
    if reminded and now >= opened + 5400:
        return "handoff"
    if not reminded and now >= opened + 1800:
        return "remind"
    return None
