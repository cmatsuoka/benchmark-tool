"""Interval construction utilities."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from benchmark.models import Clock, Confidence, Diagnostics, Event, Interval, LogLine


def first(
    events: Sequence[Event],
    kind: str,
    *,
    clock: Clock | None = None,
    after: datetime | None = None,
    part: str | None = None,
    step: str | None = None,
) -> Event | None:
    """Return the earliest event matching the supplied fields."""
    matches = (
        event
        for event in events
        if event.kind == kind
        and (clock is None or event.clock == clock)
        and (after is None or event.time > after)
        and (part is None or event.part == part)
        and (step is None or event.step == step)
    )
    return min(matches, key=lambda event: (event.time, event.lines[0]), default=None)


def next_event(
    events: Sequence[Event], after: datetime, kinds: set[str], clock: Clock
) -> Event | None:
    """Return the first matching event strictly after ``after``."""
    matches = (
        event
        for event in events
        if event.clock == clock and event.kind in kinds and event.time > after
    )
    return min(matches, key=lambda event: (event.time, event.lines[0]), default=None)


def make_id(
    category: str,
    part: str | None,
    step: str | None,
    name: str | None,
    start_line: int,
) -> str:
    """Create the stable identifier used by an interval."""
    return f"{category}:{part or '-'}:{step or '-'}:{name or '-'}:{start_line}"


def boundary(
    events: Sequence[Event],
    kinds: Sequence[str],
    *,
    clock: Clock,
    after: datetime | None = None,
    before: datetime | None = None,
) -> Event | None:
    """Find the earliest event of any requested kind in the time range."""
    wanted = set(kinds)
    matches = (
        event
        for event in events
        if event.clock == clock
        and event.kind in wanted
        and (after is None or event.time > after)
        and (before is None or event.time <= before)
    )
    return min(matches, key=lambda event: (event.time, event.lines[0]), default=None)


def _interval(
    category: str,
    name: str,
    clock: Clock,
    start: datetime,
    end: datetime | None,
    start_confidence: Confidence,
    end_confidence: Confidence,
    start_lines: tuple[int, ...],
    end_lines: tuple[int, ...],
    *,
    parent_id: str | None = None,
) -> Interval:
    interval = Interval(
        id=make_id(category, None, None, name, start_lines[0]),
        name=name,
        category=category,
        clock=clock,
        start=start,
        end=end,
        start_confidence=start_confidence,
        end_confidence=end_confidence,
        lines=tuple(dict.fromkeys(start_lines + end_lines)),
        parent_id=parent_id,
    )
    return interval


def build_outer_intervals(
    events: Sequence[Event],
    lines: Sequence[LogLine],
    diagnostics: Diagnostics | None = None,
) -> list[Interval]:
    """Build the host-side interval tree for a managed-instance log.

    The outer clock is deliberately kept separate from managed timestamps.  A
    single-clock log receives only its run interval, as there is no reliable
    way to infer host/provider phases from managed output alone.
    """
    outer_lines = [line for line in lines if line.clock == Clock.OUTER]
    managed_lines = [line for line in lines if line.clock == Clock.MANAGED]
    if not lines:
        return []

    if not managed_lines:
        if diagnostics is not None:
            diagnostics.warnings.append("No managed instance found; single-clock run.")
        start_line = lines[0]
        end_line = lines[-1]
        return [
            _interval(
                "run",
                "run",
                start_line.clock,
                start_line.time,
                end_line.time,
                Confidence.EXPLICIT,
                Confidence.LOWER_BOUND,
                (start_line.number,),
                (end_line.number,),
            )
        ]
    if not outer_lines:
        return []

    t0, tN = outer_lines[0], outer_lines[-1]
    run = _interval(
        "run",
        "run",
        Clock.OUTER,
        t0.time,
        tN.time,
        Confidence.EXPLICIT,
        Confidence.LOWER_BOUND,
        (t0.number,),
        (tN.number,),
    )
    intervals = [run]

    def add(
        category: str,
        name: str,
        start_event: Event | None,
        end_event: Event | None,
        *,
        start_time: datetime | None = None,
        start_lines: tuple[int, ...] = (),
        end_time: datetime | None = None,
        end_lines: tuple[int, ...] = (),
        end_confidence: Confidence = Confidence.EXPLICIT,
    ) -> Interval | None:
        start = start_event.time if start_event else start_time
        end = end_event.time if end_event else end_time
        if start is None or end is None or end < start:
            return None
        interval = _interval(
            category,
            name,
            Clock.OUTER,
            start,
            end,
            Confidence.EXPLICIT,
            end_confidence,
            start_event.lines if start_event else start_lines,
            end_event.lines if end_event else end_lines,
            parent_id=run.id,
        )
        intervals.append(interval)
        return interval

    check = first(events, "provider.check", clock=Clock.OUTER)
    setup_end = boundary(
        events,
        ("provider.check", "provider.launch", "container.launch"),
        clock=Clock.OUTER,
    )
    if setup_end:
        add(
            "host.setup",
            "host setup",
            None,
            setup_end,
            start_time=t0.time,
            start_lines=(t0.number,),
        )

    launch = boundary(
        events,
        ("provider.launch", "container.launch"),
        clock=Clock.OUTER,
        after=check.time if check else None,
    )
    if check:
        add("provider.check", "provider check", check, launch)

    container_start = (
        first(events, "container.start", clock=Clock.OUTER, after=launch.time)
        if launch
        else first(events, "container.start", clock=Clock.OUTER)
    )
    if launch:
        add("container.create", "container create", launch, container_start)

    wait_start = boundary(
        events, ("host.pause", "host.run_in_instance"), clock=Clock.OUTER
    )
    if container_start:
        add("container.setup", "container setup", container_start, wait_start)
    wait_end = boundary(
        events,
        ("host.resume", "host.logs_retrieved"),
        clock=Clock.OUTER,
        after=wait_start.time if wait_start else None,
    )
    if wait_start:
        add(
            "host.wait",
            "host wait",
            wait_start,
            wait_end,
            end_confidence=(
                Confidence.INFERRED
                if wait_end is not None and wait_end.kind == "host.logs_retrieved"
                else Confidence.EXPLICIT
            ),
        )

    last_managed_line = managed_lines[-1].number
    retrieval_end = next(
        (line for line in outer_lines if line.number > last_managed_line), None
    )
    if wait_start and wait_end and retrieval_end:
        add(
            "host.log_retrieval",
            "host log retrieval",
            None,
            None,
            start_time=wait_end.time,
            start_lines=wait_end.lines,
            end_time=retrieval_end.time,
            end_lines=(retrieval_end.number,),
        )
        add(
            "container.teardown",
            "container teardown",
            None,
            None,
            start_time=retrieval_end.time,
            start_lines=(retrieval_end.number,),
            end_time=tN.time,
            end_lines=(tN.number,),
            end_confidence=Confidence.LOWER_BOUND,
        )
    for interval in intervals:
        if interval.parent_id is not None:
            parent = next(
                (item for item in intervals if item.id == interval.parent_id), None
            )
            if parent is not None:
                parent.children.append(interval.id)
    return intervals
