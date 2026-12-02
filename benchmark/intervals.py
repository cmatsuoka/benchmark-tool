"""Interval construction utilities."""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta

from benchmark.adapters.base import Adapter, Pair
from benchmark.models import (
    Clock,
    Confidence,
    Diagnostics,
    Download,
    Event,
    Interval,
    LogLine,
    MissingMarker,
)

_CLOCK_WARNING = (
    "Managed clock does not fit inside the host wait; clocks may be out of sync."
)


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
    part: str | None = None,
    step: str | None = None,
) -> Interval:
    interval = Interval(
        id=make_id(category, part, step, name, start_lines[0]),
        name=name,
        category=category,
        clock=clock,
        start=start,
        end=end,
        start_confidence=start_confidence,
        end_confidence=end_confidence,
        lines=tuple(dict.fromkeys(start_lines + end_lines)),
        parent_id=parent_id,
        part=part,
        step=step,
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
        wait_start = boundary(
            events,
            ("host.pause", "host.run_in_instance"),
            clock=Clock.OUTER,
        )
        if wait_start is None:
            if diagnostics is not None:
                diagnostics.warnings.append(
                    "No managed instance found; single-clock run."
                )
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
        if diagnostics is not None:
            _warn(diagnostics, "Managed build log was not retrieved.")
            if "managed-log-missing" not in diagnostics.codes:
                diagnostics.codes.append("managed-log-missing")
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

    retrieval_end = None
    if managed_lines:
        last_managed_line = managed_lines[-1].number
        retrieval_end = next(
            (line for line in outer_lines if line.number > last_managed_line), None
        )
    if managed_lines and wait_start and wait_end and retrieval_end:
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
    link_intervals(intervals)
    return intervals


def link_intervals(intervals: list[Interval]) -> None:
    """Fill parent-to-child links and put intervals in report order."""
    intervals.sort(
        key=lambda interval: (
            interval.clock != Clock.OUTER,
            interval.start,
            -(
                interval.duration_seconds
                if interval.duration_seconds is not None
                else 0.0
            ),
            interval.id,
        )
    )
    by_id = {interval.id: interval for interval in intervals}
    for interval in intervals:
        interval.children.clear()
    for interval in intervals:
        if interval.parent_id is None:
            continue
        parent = by_id.get(interval.parent_id)
        if parent is not None:
            parent.children.append(interval.id)


def _lines_for_clock(lines: Sequence[LogLine], clock: Clock) -> list[LogLine]:
    return [line for line in lines if line.clock == clock]


def _end_kind(kind: str) -> str:
    """Name the explicit end event for a start event kind."""
    for suffix in (".start", "_start"):
        if kind.endswith(suffix):
            return f"{kind[: -len(suffix)]}.end"
    return f"{kind}.end"


def _event_key(event: Event) -> tuple[datetime, int]:
    return event.time, event.lines[0]


class _EventIndex:
    """Sorted event lookup tables for one clock."""

    def __init__(self, events: Sequence[Event]) -> None:
        self.events = sorted(events, key=_event_key)
        self.by_kind: dict[str, list[Event]] = defaultdict(list)
        for event in self.events:
            self.by_kind[event.kind].append(event)
        self.keys = {
            kind: [_event_key(event) for event in kind_events]
            for kind, kind_events in self.by_kind.items()
        }

    def between(
        self,
        kinds: set[str],
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Event]:
        result: list[Event] = []
        for kind in kinds:
            kind_events = self.by_kind.get(kind, [])
            kind_keys = self.keys.get(kind, [])
            left = bisect_left(kind_keys, (start, -1)) if start is not None else 0
            right = (
                bisect_right(kind_keys, (end, 10**18))
                if end is not None
                else len(kind_events)
            )
            result.extend(kind_events[left:right])
        return sorted(result, key=_event_key)

    def matching_end(
        self, start: Event, before: datetime | None = None
    ) -> Event | None:
        """Find a ``*.end`` event with the same part, step and name."""
        kind = _end_kind(start.kind)
        kind_events = self.by_kind.get(kind, [])
        kind_keys = self.keys.get(kind, [])
        index = bisect_right(kind_keys, (start.time, -1))
        for event in kind_events[index:]:
            if before is not None and event.time > before:
                return None
            if (event.part, event.step, event.name) == (
                start.part,
                start.step,
                start.name,
            ):
                return event
        return None

    def after(
        self,
        kinds: set[str],
        time: datetime,
        *,
        before: datetime | None = None,
    ) -> Event | None:
        candidates: list[Event] = []
        for kind in kinds:
            kind_events = self.by_kind.get(kind, [])
            kind_keys = self.keys.get(kind, [])
            index = bisect_right(kind_keys, (time, 10**18))
            if index < len(kind_events):
                event = kind_events[index]
                if before is None or event.time <= before:
                    candidates.append(event)
        return min(candidates, key=_event_key, default=None)


def _add_build_interval(
    intervals: list[Interval],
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
    part: str | None = None,
    step: str | None = None,
) -> Interval | None:
    if end is not None and end < start:
        return None
    interval = _interval(
        category,
        name,
        clock,
        start,
        end,
        start_confidence,
        end_confidence,
        start_lines,
        end_lines,
        parent_id=parent_id,
        part=part,
        step=step,
    )
    intervals.append(interval)
    return interval


def _containing_parent(
    intervals: Sequence[Interval],
    start: datetime,
    end: datetime | None,
    clock: Clock,
) -> Interval | None:
    """Return the most specific interval that fully contains a range."""
    if end is None:
        return None
    rank = {"finalize": 0, "part.step": 1, "managed": 2}
    candidates: list[tuple[int, float, str, Interval]] = []
    for interval in intervals:
        if (
            interval.clock == clock
            and interval.end is not None
            and interval.start <= start
            and end <= interval.end
        ):
            candidates.append(
                (
                    rank.get(interval.category, 3),
                    (interval.end - interval.start).total_seconds(),
                    interval.id,
                    interval,
                )
            )
    if not candidates:
        return None
    return min(candidates, key=lambda item: (item[0], item[1], item[2]))[3]


def _resolve_end(
    index: _EventIndex,
    start: Event,
    end_event: Event | None,
    fallback_time: datetime,
    fallback_lines: tuple[int, ...],
    default: Confidence = Confidence.INFERRED,
) -> tuple[datetime, tuple[int, ...], Confidence]:
    """Prefer a matching ``*.end`` event, else the next boundary or fallback."""
    time = end_event.time if end_event else fallback_time
    lines = end_event.lines if end_event else fallback_lines
    explicit = index.matching_end(start, before=time)
    if explicit is not None:
        return explicit.time, explicit.lines, Confidence.EXPLICIT
    return time, lines, default


def build_build_intervals(
    events: Sequence[Event],
    lines: Sequence[LogLine],
    outer_intervals: Sequence[Interval],
    pairs: Sequence[Pair] = (),
    diagnostics: Diagnostics | None = None,
    completion_kinds: Collection[str] = (),
) -> list[Interval]:
    """Build managed-build intervals on the build clock.

    The build clock is the managed clock when the log contains one, otherwise
    the outer clock.  Events from the other clock are deliberately ignored.
    """
    managed_lines = _lines_for_clock(lines, Clock.MANAGED)
    if not managed_lines and any(
        interval.category == "host.wait" for interval in outer_intervals
    ):
        return []
    build_clock = Clock.MANAGED if managed_lines else Clock.OUTER
    build_lines = _lines_for_clock(lines, build_clock)
    if not build_lines or not lines:
        return []

    build_events = sorted(
        (event for event in events if event.clock == build_clock), key=_event_key
    )
    event_index = _EventIndex(build_events)
    app_starts = event_index.by_kind.get("app.start", [])
    if diagnostics is not None and (
        len(app_starts) > 1
        or any(
            isinstance(count := event.attrs.get("count"), int) and count > 1
            for event in event_index.by_kind.get("app.build_plan", [])
        )
    ):
        _warn(diagnostics, "Several builds found; only the last one is analyzed.")
    if app_starts:
        after_start = app_starts[-1].time
        m0_line = next(
            (line for line in build_lines if line.time >= after_start),
            build_lines[-1],
        )
    else:
        m0_line = build_lines[0]
    m0 = m0_line.time

    # A failure ends the build; later events belong to cleanup, not the build.
    failure = next(
        iter(event_index.between({"app.failed"}, start=m0)),
        None,
    )
    if failure is not None:
        event_index = _EventIndex(
            [
                event
                for event in build_events
                if _event_key(event) <= _event_key(failure)
            ]
        )

    # The build end is the last adapter-declared completion event, not any
    # finalize.* pair end.
    finalize_ends = event_index.between(set(completion_kinds), start=m0)
    if failure is not None:
        m_n = failure.time
        m_n_lines = failure.lines
        m_n_explicit = False
    elif finalize_ends:
        m_n_event = max(finalize_ends, key=_event_key)
        m_n = m_n_event.time
        m_n_lines = m_n_event.lines
        m_n_explicit = True
    else:
        last_line = build_lines[-1]
        m_n = last_line.time
        m_n_lines = (last_line.number,)
        m_n_explicit = False

    host_wait = next(
        (interval for interval in outer_intervals if interval.category == "host.wait"),
        None,
    )
    run = next(
        (interval for interval in outer_intervals if interval.category == "run"), None
    )
    managed_parent = host_wait or run
    intervals: list[Interval] = []
    managed = _add_build_interval(
        intervals,
        "managed",
        "build",
        build_clock,
        m0,
        m_n,
        Confidence.EXPLICIT,
        Confidence.EXPLICIT if m_n_explicit else Confidence.INFERRED,
        (m0_line.number,),
        m_n_lines,
        parent_id=managed_parent.id if managed_parent else None,
    )
    if managed is None:
        return []

    setup_end = next(
        iter(
            event_index.between(
                {"env.build_packages", "env.build_snaps", "step.start"},
                start=m0,
            )
        ),
        None,
    )
    if setup_end is not None:
        _add_build_interval(
            intervals,
            "managed.setup",
            "application setup",
            build_clock,
            m0,
            setup_end.time,
            Confidence.EXPLICIT,
            Confidence.EXPLICIT,
            (m0_line.number,),
            setup_end.lines,
            parent_id=managed.id,
        )

    build_packages = next(
        iter(event_index.between({"env.build_packages"}, start=m0)), None
    )
    build_packages_interval: Interval | None = None
    if build_packages is not None:
        packages_end = event_index.after(
            {"env.build_snaps", "step.start"}, build_packages.time
        )
        if packages_end is not None:
            build_packages_interval = _add_build_interval(
                intervals,
                "env.build_packages",
                "build packages",
                build_clock,
                build_packages.time,
                packages_end.time,
                Confidence.EXPLICIT,
                Confidence.EXPLICIT,
                build_packages.lines,
                packages_end.lines,
                parent_id=managed.id,
            )
        apt_events = event_index.between(
            {"env.apt_update", "env.apt_install"}, start=build_packages.time
        )
        apt_update = next(
            (event for event in apt_events if event.kind == "env.apt_update"), None
        )
        apt_install = next(
            (event for event in apt_events if event.kind == "env.apt_install"), None
        )
        if (
            packages_end is not None
            and build_packages_interval is not None
            and apt_update is not None
        ):
            _add_build_interval(
                intervals,
                "env.apt_update",
                "apt update",
                build_clock,
                apt_update.time,
                apt_install.time if apt_install else packages_end.time,
                Confidence.EXPLICIT,
                Confidence.EXPLICIT if apt_install else Confidence.INFERRED,
                apt_update.lines,
                apt_install.lines if apt_install else packages_end.lines,
                parent_id=build_packages_interval.id,
            )
        if (
            packages_end is not None
            and build_packages_interval is not None
            and apt_install is not None
        ):
            _add_build_interval(
                intervals,
                "env.apt_install",
                "apt install",
                build_clock,
                apt_install.time,
                packages_end.time,
                Confidence.EXPLICIT,
                Confidence.INFERRED,
                apt_install.lines,
                packages_end.lines,
                parent_id=build_packages_interval.id,
            )

    build_snaps = next(iter(event_index.between({"env.build_snaps"}, start=m0)), None)
    if build_snaps is not None:
        snaps_end = event_index.after({"step.start"}, build_snaps.time)
        if snaps_end is not None:
            end, end_lines, end_conf = _resolve_end(
                event_index, build_snaps, snaps_end, snaps_end.time, snaps_end.lines
            )
            _add_build_interval(
                intervals,
                "env.build_snaps",
                "build snaps",
                build_clock,
                build_snaps.time,
                end,
                Confidence.EXPLICIT,
                end_conf,
                build_snaps.lines,
                end_lines,
                parent_id=managed.id,
            )

    step_starts = event_index.between({"step.start"}, start=m0)
    if not step_starts and diagnostics is not None:
        _warn(diagnostics, "No lifecycle step markers found.")
        if "no-step-markers" not in diagnostics.codes:
            diagnostics.codes.append("no-step-markers")
    last_step_start = step_starts[-1].time if step_starts else None
    finalize_start_kinds = {
        "finalize.metadata",
        "finalize.linters",
        "finalize.pack",
    }
    for pair in pairs:
        if pair.category.startswith("finalize."):
            finalize_start_kinds.add(pair.start_kind)
    f0_candidates = [
        event
        for event in event_index.between(finalize_start_kinds, start=m0)
        if last_step_start is None or event.time > last_step_start
    ]
    f0_event = min(f0_candidates, key=_event_key, default=None)
    f0 = f0_event.time if f0_event is not None else None
    f0_lines = f0_event.lines if f0_event is not None else ()

    step_intervals: list[Interval] = []
    for index, start_event in enumerate(step_starts):
        if index + 1 < len(step_starts):
            end = step_starts[index + 1].time
            end_lines = step_starts[index + 1].lines
        elif f0 is not None:
            end = f0
            end_lines = f0_lines
        else:
            end = m_n
            end_lines = m_n_lines
        name = f"{start_event.step} ({start_event.part})"
        end_event = event_index.matching_end(start_event, before=end)
        end_confidence = Confidence.INFERRED
        if end_event is not None:
            end, end_lines = end_event.time, end_event.lines
            end_confidence = Confidence.EXPLICIT
        interval = _add_build_interval(
            intervals,
            "part.step",
            name,
            build_clock,
            start_event.time,
            end,
            Confidence.EXPLICIT,
            end_confidence,
            start_event.lines,
            end_lines,
            parent_id=managed.id,
            part=start_event.part,
            step=start_event.step,
        )
        if interval is not None:
            step_intervals.append(interval)

    download_end_kinds = {
        "download.stage_snap",
        "step.scriptlet",
        "download.source",
        "step.start",
    }
    for pull in (
        interval
        for interval in step_intervals
        if interval.step == "pull" and interval.end is not None
    ):
        pull_start = pull.start
        pull_end = pull.end
        assert pull_end is not None
        inside = event_index.between(
            {
                "download.stage_packages_start",
                "download.stage_snap",
                "step.scriptlet",
                "download.source",
                "step.start",
                "ctl.done",
            },
            start=pull_start,
            end=pull_end,
        )
        for start_event in (
            event for event in inside if event.kind == "download.stage_packages_start"
        ):
            end_event = event_index.after(
                download_end_kinds, start_event.time, before=pull_end
            )
            end, end_lines, end_conf = _resolve_end(
                event_index, start_event, end_event, pull_end, pull.lines[-1:]
            )
            _add_build_interval(
                intervals,
                "download.stage_packages",
                "stage packages",
                build_clock,
                start_event.time,
                end,
                Confidence.EXPLICIT,
                end_conf,
                start_event.lines,
                end_lines,
                parent_id=pull.id,
            )
        for start_event in (
            event for event in inside if event.kind == "download.stage_snap"
        ):
            end_event = event_index.after(
                download_end_kinds, start_event.time, before=pull_end
            )
            end, end_lines, end_conf = _resolve_end(
                event_index, start_event, end_event, pull_end, pull.lines[-1:]
            )
            _add_build_interval(
                intervals,
                "download.stage_snap",
                start_event.name or "stage snap",
                build_clock,
                start_event.time,
                end,
                Confidence.EXPLICIT,
                end_conf,
                start_event.lines,
                end_lines,
                parent_id=pull.id,
            )
        for start_event in (
            event for event in inside if event.kind == "download.source"
        ):
            end_event = event_index.after(
                {"ctl.done"}, start_event.time, before=pull_end
            )
            end, end_lines, end_conf = _resolve_end(
                event_index,
                start_event,
                end_event,
                pull_end,
                pull.lines[-1:],
                Confidence.EXPLICIT if end_event else Confidence.INFERRED,
            )
            _add_build_interval(
                intervals,
                "download.source",
                start_event.name or "source",
                build_clock,
                start_event.time,
                end,
                Confidence.EXPLICIT,
                end_conf,
                start_event.lines,
                end_lines,
                parent_id=pull.id,
            )

    finalize_interval: Interval | None = None
    if f0_event is not None:
        finalize_interval = _add_build_interval(
            intervals,
            "finalize",
            "finalize",
            build_clock,
            f0_event.time,
            m_n,
            Confidence.EXPLICIT,
            Confidence.EXPLICIT if m_n_explicit else Confidence.INFERRED,
            f0_event.lines,
            m_n_lines,
            parent_id=managed.id,
        )
    if finalize_interval is not None:
        for start_event in event_index.between(
            {"finalize.metadata"}, start=finalize_interval.start, end=m_n
        ):
            if start_event.time >= m_n:
                continue
            end_event = event_index.after(
                {"finalize.linters", "finalize.pack"},
                start_event.time,
                before=m_n,
            )
            end, end_lines, end_conf = _resolve_end(
                event_index, start_event, end_event, m_n, m_n_lines
            )
            _add_build_interval(
                intervals,
                "finalize.metadata",
                "metadata",
                build_clock,
                start_event.time,
                end,
                Confidence.EXPLICIT,
                end_conf,
                start_event.lines,
                end_lines,
                parent_id=finalize_interval.id,
            )
        for start_event in event_index.between(
            {"finalize.linters"}, start=finalize_interval.start, end=m_n
        ):
            if start_event.time >= m_n:
                continue
            end_event = event_index.after(
                {"finalize.pack"}, start_event.time, before=m_n
            )
            end, end_lines, end_conf = _resolve_end(
                event_index, start_event, end_event, m_n, m_n_lines
            )
            _add_build_interval(
                intervals,
                "finalize.linters",
                "linters",
                build_clock,
                start_event.time,
                end,
                Confidence.EXPLICIT,
                end_conf,
                start_event.lines,
                end_lines,
                parent_id=finalize_interval.id,
            )

    pair_intervals: list[Interval] = []
    for pair in pairs:
        starts = event_index.between({pair.start_kind}, start=m0, end=m_n)
        for start_event in starts:
            next_start_event = event_index.after({pair.start_kind}, start_event.time)
            next_start = next_start_event.time if next_start_event else None
            end_event = event_index.after(
                {pair.end_kind}, start_event.time, before=next_start
            )
            if (
                next_start is not None
                and end_event is not None
                and end_event.time >= next_start
            ):
                end_event = None
            if end_event is not None:
                end = end_event.time
                end_lines = end_event.lines
                end_confidence = Confidence.EXPLICIT
            else:
                fallback: list[tuple[datetime, tuple[int, ...]]] = []
                next_step = event_index.after({"step.start"}, start_event.time)
                if next_step is not None:
                    fallback.append((next_step.time, next_step.lines))
                if f0 is not None and f0 > start_event.time:
                    fallback.append((f0, f0_lines))
                if m_n > start_event.time:
                    fallback.append((m_n, m_n_lines))
                if fallback:
                    end, end_lines = min(fallback, key=lambda item: item[0])
                else:
                    end, end_lines = None, ()
                end_confidence = Confidence.INFERRED
            parent = _containing_parent(intervals, start_event.time, end, build_clock)
            interval = _add_build_interval(
                intervals,
                pair.category,
                pair.name.format(name=start_event.name or ""),
                build_clock,
                start_event.time,
                end,
                Confidence.EXPLICIT,
                end_confidence,
                start_event.lines,
                end_lines,
                parent_id=parent.id if parent else managed.id,
            )
            if interval is not None:
                pair_intervals.append(interval)

    pair_ids = {interval.id for interval in pair_intervals}
    for pair_interval in pair_intervals:
        if not pair_interval.category.startswith("finalize."):
            continue
        intervals[:] = [
            interval
            for interval in intervals
            if interval.id in pair_ids
            or interval.category != pair_interval.category
            or interval.start != pair_interval.start
        ]

    if host_wait is not None and host_wait.end is not None:
        if m0 > host_wait.start:
            _add_build_interval(
                intervals,
                "host.unattributed",
                "managed startup",
                Clock.OUTER,
                host_wait.start,
                m0,
                Confidence.EXPLICIT,
                Confidence.EXPLICIT,
                host_wait.lines[:1],
                (m0_line.number,),
                parent_id=host_wait.id,
            )
        elif m0 < host_wait.start:
            _warn_clock(diagnostics)
        if m_n < host_wait.end:
            _add_build_interval(
                intervals,
                "host.unattributed",
                "managed exit",
                Clock.OUTER,
                m_n,
                host_wait.end,
                Confidence.EXPLICIT,
                Confidence.EXPLICIT,
                m_n_lines,
                host_wait.lines[-1:],
                parent_id=host_wait.id,
            )
        elif m_n > host_wait.end:
            _warn_clock(diagnostics)

    return intervals


def _warn(diagnostics: Diagnostics, message: str) -> None:
    if message not in diagnostics.warnings:
        diagnostics.warnings.append(message)


def _warn_clock(diagnostics: Diagnostics | None) -> None:
    if diagnostics is not None and _CLOCK_WARNING not in diagnostics.warnings:
        diagnostics.warnings.append(_CLOCK_WARNING)


def build_intervals(
    events: Sequence[Event],
    lines: Sequence[LogLine],
    diagnostics: Diagnostics | None = None,
    *,
    adapters: Sequence[Adapter] | None = None,
) -> tuple[list[Interval], list[MissingMarker]]:
    """Build both interval trees and record the markers that were missing."""
    if adapters is None:
        from benchmark.events import select_adapters

        adapters = select_adapters(lines, "auto")
    pairs = [pair for adapter in adapters for pair in adapter.pairs()]
    completion = {kind for adapter in adapters for kind in adapter.completion_kinds()}

    intervals = build_outer_intervals(events, lines, diagnostics)
    intervals.extend(
        build_build_intervals(events, lines, intervals, pairs, diagnostics, completion)
    )
    link_intervals(intervals)
    return intervals, _missing_markers(intervals)


def _missing_marker_kind(interval: Interval) -> str | None:
    """Name the end marker an inferred interval would need, if one is knowable."""
    if interval.end_confidence is not Confidence.INFERRED:
        return None
    if interval.category == "part.step":
        return "step.end"
    if interval.category == "managed":
        return "app.end"
    return f"{interval.category}.end"


def _missing_markers(intervals: Sequence[Interval]) -> list[MissingMarker]:
    markers: list[MissingMarker] = []
    for interval in intervals:
        kind = _missing_marker_kind(interval)
        if kind is not None:
            markers.append(
                MissingMarker(
                    kind,
                    interval.category,
                    interval.id,
                    interval.duration_seconds or 0.0,
                )
            )
    return markers


_SIZE_PATTERN = re.compile(
    r"^\s*(?P<number>\d+(?:\.\d+)?)\s*(?P<unit>[kKmMgGtTpP]?)B\s*$"
)
_SIZE_MULTIPLIERS = {
    "": 1,
    "k": 1000,
    "m": 1000**2,
    "g": 1000**3,
    "t": 1000**4,
    "p": 1000**5,
}


def parse_size(value: str) -> int | None:
    """Parse an SI size such as ``298 kB`` or ``7792 B`` into bytes."""
    match = _SIZE_PATTERN.match(value)
    if match is None:
        return None
    return round(
        float(match.group("number")) * _SIZE_MULTIPLIERS[match.group("unit").lower()]
    )


def _is_size_marker(event: Event) -> bool:
    """Return True for a size observation that enriches another download."""
    return event.name is None and "file" in event.attrs and "size" in event.attrs


def _attach_size(records: list[Download], event: Event, size: int | None) -> None:
    if size is None:
        return
    file_name = str(event.attrs.get("file", "")).rsplit("/", 1)[-1]
    candidates = [
        record
        for record in records
        if not record.is_total
        and record.size_bytes is None
        and record.time <= event.time
    ]
    if not candidates:
        return
    matching = [record for record in candidates if file_name.startswith(record.name)]
    target = max(
        matching or candidates, key=lambda record: (record.time, record.lines[0])
    )
    target.size_bytes = size


def build_downloads(
    events: Sequence[Event],
    intervals: Sequence[Interval],
) -> list[Download]:
    """Build download records from ``download.*`` events."""
    interval_by_start: dict[tuple[str, int], Interval] = {}
    for interval in intervals:
        if interval.lines:
            interval_by_start.setdefault(
                (interval.category, interval.lines[0]), interval
            )

    download_events = sorted(
        (event for event in events if event.kind.startswith("download.")),
        key=_event_key,
    )
    records: list[Download] = []
    for event in download_events:
        if event.kind.endswith("_start"):
            continue
        size_attr = event.attrs.get("size")
        size = parse_size(size_attr) if isinstance(size_attr, str) else None
        if _is_size_marker(event):
            _attach_size(records, event, size)
            continue
        interval = interval_by_start.get((event.kind, event.lines[0]))
        records.append(
            Download(
                kind=event.kind,
                is_total=event.kind.endswith("_total"),
                name=event.name or event.kind,
                time=event.time,
                size_bytes=size,
                duration_seconds=(
                    interval.duration_seconds if interval is not None else None
                ),
                lines=event.lines,
            )
        )
    return records


def _merged_seconds(ranges: list[tuple[datetime, datetime]]) -> float:
    if not ranges:
        return 0.0
    ranges.sort()
    merged: list[list[datetime]] = [[ranges[0][0], ranges[0][1]]]
    for start, end in ranges[1:]:
        if start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return sum((end - start).total_seconds() for start, end in merged)


def compute_exclusive(intervals: list[Interval]) -> None:
    """Set exclusive time and add summary gaps for long uncovered ranges."""
    summary_ids = {
        interval.id
        for interval in intervals
        if interval.category == "unattributed"
        and interval.name == "unattributed"
        and interval.start_confidence is Confidence.UNKNOWN
    }
    if summary_ids:
        intervals[:] = [
            interval for interval in intervals if interval.id not in summary_ids
        ]
        for interval in intervals:
            interval.children[:] = [
                child for child in interval.children if child not in summary_ids
            ]

    by_id = {interval.id: interval for interval in intervals}
    for parent in list(intervals):
        if parent.end is None:
            continue
        ranges: list[tuple[datetime, datetime]] = []
        for child_id in parent.children:
            child = by_id.get(child_id)
            if child is None or child.end is None:
                continue
            same_clock = child.clock == parent.clock
            managed_wait = (
                parent.category == "host.wait" and child.category == "managed"
            )
            if not (same_clock or managed_wait):
                continue
            start = max(parent.start, child.start)
            end = min(parent.end, child.end)
            if end > start:
                ranges.append((start, end))
        duration = (parent.end - parent.start).total_seconds()
        exclusive = max(0.0, round(duration - _merged_seconds(ranges), 3))
        parent.exclusive_seconds = exclusive
        # Leaves are one measured activity; only containers (or the build)
        # get an unattributed summary of their uncovered time.
        summarize = parent.category == "managed" or bool(parent.children)
        if summarize and exclusive > 0.5:
            gap = _interval(
                "unattributed",
                "unattributed",
                parent.clock,
                parent.start,
                parent.start + timedelta(seconds=exclusive),
                Confidence.UNKNOWN,
                Confidence.UNKNOWN,
                parent.lines[:1],
                (),
                parent_id=parent.id,
            )
            intervals.append(gap)
            parent.children.append(gap.id)

    link_intervals(intervals)
