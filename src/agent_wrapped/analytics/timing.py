"""Elapsed time for half-open intervals on an absolute clock."""

from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime, timedelta

from ..schema import Window

Interval = tuple[float, float]


def clip(start: float, end: float | None, window: Window) -> Interval | None:
    if end is None:
        return None
    left, right = max(start, window.start), min(end, window.end)
    return (left, right) if left < right else None


def interval_metrics(intervals: Iterable[Interval]) -> dict:
    edges: Counter[float] = Counter()
    effort = 0.0
    for start, end in intervals:
        if end > start:
            edges[start] += 1
            edges[end] -= 1
            effort += end - start
    active = peak = 0
    wall = 0.0
    previous = 0.0
    for stamp, change in sorted(edges.items()):
        if active:
            wall += stamp - previous
        active += change
        peak = max(peak, active)
        previous = stamp
    return {
        "agent_seconds": round(effort, 6),
        "wall_seconds": round(wall, 6),
        "peak_concurrent": peak,
    }


def daily_intervals(interval: Interval) -> Iterable[tuple[date, Interval]]:
    """Split at local midnight, including days that change daylight-saving offset."""
    start, end = interval
    while start < end:
        day = datetime.fromtimestamp(start).date()
        tomorrow = day + timedelta(days=1)
        midnight = datetime.combine(tomorrow, datetime.min.time()).timestamp()
        stop = min(end, midnight)
        yield day, (start, stop)
        start = stop
