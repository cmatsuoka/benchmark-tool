"""Analysis sanity checks."""

from __future__ import annotations

from datetime import datetime

from benchmark.models import Clock, Diagnostics, Interval, LogLine

_CLOCK_WARNING = (
    "Managed clock does not fit inside the host wait; clocks may be out of sync."
)


def _warn(diagnostics: Diagnostics, message: str) -> None:
    if message not in diagnostics.warnings:
        diagnostics.warnings.append(message)


def _covered(parent: Interval, children: list[Interval]) -> float:
    ranges: list[tuple[datetime, datetime]] = []
    for child in children:
        if child.category == "unattributed" or child.end is None:
            continue
        if child.clock != parent.clock and not (
            parent.category == "host.wait" and child.category == "managed"
        ):
            continue
        if parent.end is None:
            continue
        start = max(parent.start, child.start)
        end = min(parent.end, child.end)
        if end > start:
            ranges.append((start, end))
    ranges.sort()
    covered = 0.0
    current: tuple[datetime, datetime] | None = None
    for start, end in ranges:
        if current is None:
            current = (start, end)
        elif start <= current[1]:
            current = (current[0], max(current[1], end))
        else:
            covered += (current[1] - current[0]).total_seconds()
            current = (start, end)
    if current is not None:
        covered += (current[1] - current[0]).total_seconds()
    return covered


def run_checks(
    intervals: list[Interval], lines: list[LogLine], diagnostics: Diagnostics
) -> None:
    """Record non-fatal clock and interval consistency problems."""
    by_id = {interval.id: interval for interval in intervals}
    host_wait = next(
        (interval for interval in intervals if interval.category == "host.wait"), None
    )
    managed = next(
        (interval for interval in intervals if interval.category == "managed"), None
    )
    if (
        host_wait is not None
        and host_wait.end is not None
        and managed is not None
        and managed.end is not None
        and (managed.start < host_wait.start or managed.end > host_wait.end)
    ):
        _warn(diagnostics, _CLOCK_WARNING)

    previous: dict[Clock, datetime] = {}
    for line in lines:
        prior = previous.get(line.clock)
        if prior is not None and (line.time - prior).total_seconds() < -1:
            _warn(diagnostics, f"Timestamps go backwards at line {line.number}.")
        previous[line.clock] = line.time

    for interval in intervals:
        if interval.end is not None and interval.end < interval.start:
            _warn(diagnostics, f"Negative duration in {interval.id}.")
            continue
        if interval.end is None:
            continue
        children = [by_id[child] for child in interval.children if child in by_id]
        if (
            _covered(interval, children)
            > (interval.end - interval.start).total_seconds() + 0.01
        ):
            _warn(diagnostics, f"Children exceed parent in {interval.id}.")
