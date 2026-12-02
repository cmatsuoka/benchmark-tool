from datetime import datetime, timedelta
from pathlib import Path

from benchmark.adapters.base import Pair
from benchmark.events import extract_events, select_adapters
from benchmark.intervals import (
    boundary,
    build_build_intervals,
    build_downloads,
    build_intervals,
    build_outer_intervals,
    compute_exclusive,
    first,
    link_intervals,
    make_id,
    next_event,
    parse_size,
)
from benchmark.models import (
    Clock,
    Confidence,
    Diagnostics,
    Event,
    Interval,
    LogLine,
)
from benchmark.reader import read_log

BASE = datetime(2026, 12, 2, 9, 0, 0)


def _line(number: int, seconds: float, *, clock: Clock = Clock.OUTER) -> LogLine:
    timestamp = BASE + timedelta(seconds=seconds)
    return LogLine(
        number=number,
        raw=f"line {number}",
        timestamps=(timestamp,),
        clock=clock,
        time=timestamp,
        message=f"line {number}",
        is_subprocess_output=False,
        continuation_of=None,
    )


def _event(
    kind: str,
    seconds: float,
    number: int,
    *,
    clock: Clock = Clock.OUTER,
    part: str | None = None,
    step: str | None = None,
    name: str | None = None,
    attrs: dict | None = None,
) -> Event:
    return Event(
        kind=kind,
        time=BASE + timedelta(seconds=seconds),
        clock=clock,
        lines=(number,),
        part=part,
        step=step,
        name=name,
        attrs=attrs or {},
    )


def _sample_intervals(
    sample_log_path: Path,
) -> tuple[list, Diagnostics, list[LogLine]]:
    lines, diagnostics = read_log(sample_log_path)
    adapters = select_adapters(lines, "auto", diagnostics)
    events = extract_events(lines, adapters, diagnostics)
    return build_outer_intervals(events, lines, diagnostics), diagnostics, lines


def _sample_all_intervals(
    sample_log_path: Path,
) -> tuple[list, Diagnostics, list[LogLine]]:
    lines, diagnostics = read_log(sample_log_path)
    adapters = select_adapters(lines, "auto", diagnostics)
    events = extract_events(lines, adapters, diagnostics)
    intervals, _ = build_intervals(events, lines, diagnostics, adapters=adapters)
    compute_exclusive(intervals)
    return intervals, diagnostics, lines


def test_first_filters_and_returns_earliest() -> None:
    events = [
        _event("step.start", 2, 2),
        _event("step.start", 1, 1),
        _event("step.start", 3, 3, clock=Clock.MANAGED),
    ]

    event = first(events, "step.start", clock=Clock.OUTER)

    assert event is not None
    assert event.lines == (1,)


def test_next_event_is_strictly_after() -> None:
    after = BASE + timedelta(seconds=1)
    events = [
        _event("host.resume", 1, 1),
        _event("host.resume", 2, 2),
    ]

    event = next_event(events, after, {"host.resume"}, Clock.OUTER)

    assert event is not None
    assert event.lines == (2,)


def test_make_id_is_stable_and_uses_dashes_for_missing_fields() -> None:
    assert make_id("part.step", None, None, "pull (app)", 12) == (
        "part.step:-:-:pull (app):12"
    )
    assert make_id("part.step", "app", "pull", None, 12) == ("part.step:app:pull:-:12")


def test_boundary_after_is_exclusive_and_before_is_inclusive() -> None:
    events = [
        _event("provider.launch", 1, 1),
        _event("container.launch", 2, 2),
        _event("container.launch", 3, 3),
    ]

    event = boundary(
        events,
        ("provider.launch", "container.launch"),
        clock=Clock.OUTER,
        after=BASE + timedelta(seconds=1),
        before=BASE + timedelta(seconds=2),
    )

    assert event is not None
    assert event.lines == (2,)


def test_sample_outer_intervals_match_expected_durations(
    sample_log_path: Path,
) -> None:
    intervals, diagnostics, _ = _sample_intervals(sample_log_path)

    actual = {
        interval.category: (interval.duration_seconds, interval.end_confidence)
        for interval in intervals
    }

    assert actual == {
        "run": (63.150, Confidence.LOWER_BOUND),
        "host.setup": (0.019, Confidence.EXPLICIT),
        "provider.check": (0.192, Confidence.EXPLICIT),
        "container.create": (6.983, Confidence.EXPLICIT),
        "container.setup": (9.687, Confidence.EXPLICIT),
        "host.wait": (41.840, Confidence.EXPLICIT),
        "host.log_retrieval": (0.246, Confidence.EXPLICIT),
        "container.teardown": (4.183, Confidence.LOWER_BOUND),
    }
    assert diagnostics.warnings == []


def test_sample_outer_intervals_are_children_of_run(
    sample_log_path: Path,
) -> None:
    intervals, _, _ = _sample_intervals(sample_log_path)
    run = next(interval for interval in intervals if interval.category == "run")

    assert all(interval.parent_id == run.id for interval in intervals[1:])
    assert len(run.children) == len(intervals) - 1


def test_single_clock_run_adds_warning() -> None:
    lines = [_line(1, 0), _line(2, 5)]
    diagnostics = Diagnostics()

    intervals = build_outer_intervals([], lines, diagnostics)

    assert diagnostics.warnings == ["No managed instance found; single-clock run."]
    assert len(intervals) == 1
    assert intervals[0].category == "run"
    assert intervals[0].start == BASE
    assert intervals[0].end == BASE + timedelta(seconds=5)
    assert intervals[0].end_confidence is Confidence.LOWER_BOUND


def test_host_setup_ends_at_launch_without_provider_check() -> None:
    lines = [_line(1, 0), _line(2, 10, clock=Clock.MANAGED)]
    events = [_event("provider.launch", 2, 2)]

    intervals = build_outer_intervals(events, lines)

    setup = next(
        interval for interval in intervals if interval.category == "host.setup"
    )
    assert setup.duration_seconds == 2.0
    assert not any(interval.category == "provider.check" for interval in intervals)


def test_retrieval_and_teardown_require_host_wait_start() -> None:
    lines = [
        _line(1, 0),
        _line(2, 1),
        _line(3, 2, clock=Clock.MANAGED),
        _line(4, 3),
    ]
    events = [
        _event("host.resume", 1, 2),
        _event("host.logs_retrieved", 2, 3),
    ]

    intervals = build_outer_intervals(events, lines)

    assert not any(
        interval.category in {"host.wait", "host.log_retrieval", "container.teardown"}
        for interval in intervals
    )


def test_container_create_starts_after_provider_check() -> None:
    lines = [_line(1, 0), _line(2, 1), _line(3, 2), _line(4, 3, clock=Clock.MANAGED)]
    events = [
        _event("provider.launch", 0, 1),
        _event("provider.check", 1, 2),
        _event("container.start", 2, 3),
    ]

    intervals = build_outer_intervals(events, lines)

    assert not any(interval.category == "container.create" for interval in intervals)


def test_sample_build_intervals_match_expected_durations(
    sample_log_path: Path,
) -> None:
    intervals, _, _ = _sample_all_intervals(sample_log_path)

    actual = {
        (interval.category, interval.name): (
            interval.duration_seconds,
            interval.end_confidence,
        )
        for interval in intervals
        if interval.clock == Clock.MANAGED and interval.category != "unattributed"
    }

    assert actual == {
        ("managed", "build"): (40.031, Confidence.EXPLICIT),
        ("managed.setup", "application setup"): (0.048, Confidence.EXPLICIT),
        ("env.build_packages", "build packages"): (6.527, Confidence.EXPLICIT),
        ("env.apt_update", "apt update"): (3.560, Confidence.EXPLICIT),
        ("env.apt_install", "apt install"): (2.964, Confidence.INFERRED),
        ("env.build_snaps", "build snaps"): (11.469, Confidence.INFERRED),
        ("part.step", "pull (mpg123)"): (14.251, Confidence.INFERRED),
        ("download.stage_packages", "stage packages"): (1.938, Confidence.INFERRED),
        ("download.stage_snap", "hello"): (5.534, Confidence.INFERRED),
        ("download.stage_snap", "word-salad"): (4.346, Confidence.INFERRED),
        ("download.source", "mpg123-1.33.7.tar.bz2"): (
            0.351,
            Confidence.EXPLICIT,
        ),
        ("part.step", "build (mpg123)"): (6.867, Confidence.INFERRED),
        ("part.step", "stage (mpg123)"): (0.100, Confidence.INFERRED),
        ("part.step", "prime (mpg123)"): (0.066, Confidence.INFERRED),
        ("finalize", "finalize"): (0.703, Confidence.EXPLICIT),
        ("finalize.metadata", "metadata"): (0.007, Confidence.INFERRED),
        ("finalize.linters", "linters"): (0.404, Confidence.INFERRED),
        ("finalize.pack", "pack"): (0.292, Confidence.EXPLICIT),
    }


def test_sample_host_gaps_are_outer_children_of_host_wait(
    sample_log_path: Path,
) -> None:
    intervals, _, _ = _sample_all_intervals(sample_log_path)
    host_wait = next(
        interval for interval in intervals if interval.category == "host.wait"
    )

    gaps = {
        interval.name: interval
        for interval in intervals
        if interval.category == "host.unattributed"
    }

    assert set(gaps) == {"managed startup", "managed exit"}
    assert gaps["managed startup"].duration_seconds == 1.683
    assert gaps["managed exit"].duration_seconds == 0.126
    assert all(gap.clock == Clock.OUTER for gap in gaps.values())
    assert all(gap.parent_id == host_wait.id for gap in gaps.values())
    assert host_wait.exclusive_seconds == 0.0


def test_sample_managed_has_no_unattributed_gap(sample_log_path: Path) -> None:
    intervals, _, _ = _sample_all_intervals(sample_log_path)
    managed = next(interval for interval in intervals if interval.category == "managed")

    assert managed.exclusive_seconds == 0.0
    assert not any(
        interval.category == "unattributed" and interval.parent_id == managed.id
        for interval in intervals
    )


def test_sample_pull_gets_unattributed_summary(sample_log_path: Path) -> None:
    intervals, _, _ = _sample_all_intervals(sample_log_path)
    pull = next(
        interval
        for interval in intervals
        if interval.category == "part.step" and interval.step == "pull"
    )
    gaps = [
        interval
        for interval in intervals
        if interval.category == "unattributed" and interval.parent_id == pull.id
    ]

    assert pull.exclusive_seconds is not None
    assert 2.07 <= pull.exclusive_seconds <= 2.09
    assert len(gaps) == 1
    assert gaps[0].duration_seconds is not None
    assert 2.07 <= gaps[0].duration_seconds <= 2.09
    assert gaps[0].start_confidence is Confidence.UNKNOWN
    assert gaps[0].end_confidence is Confidence.UNKNOWN


def test_sample_parent_links(sample_log_path: Path) -> None:
    intervals, _, _ = _sample_all_intervals(sample_log_path)
    by_category = {interval.category: interval for interval in intervals}
    by_name = {interval.name: interval for interval in intervals}

    assert by_category["managed"].parent_id == by_category["host.wait"].id
    assert by_category["finalize"].parent_id == by_category["managed"].id
    assert by_category["finalize.pack"].parent_id == by_category["finalize"].id
    assert by_category["env.apt_update"].parent_id == (
        by_category["env.build_packages"].id
    )
    assert by_category["env.apt_install"].parent_id == (
        by_category["env.build_packages"].id
    )
    assert by_name["pull (mpg123)"].parent_id == by_category["managed"].id
    assert by_name["stage packages"].parent_id == by_name["pull (mpg123)"].id
    assert by_name["hello"].parent_id == by_name["pull (mpg123)"].id


def test_all_intervals_are_sorted_outer_first_then_start(sample_log_path: Path) -> None:
    intervals, _, _ = _sample_all_intervals(sample_log_path)

    outer = [interval for interval in intervals if interval.clock == Clock.OUTER]
    managed = [interval for interval in intervals if interval.clock == Clock.MANAGED]

    assert intervals[: len(outer)] == outer
    assert [interval.start for interval in outer] == sorted(
        interval.start for interval in outer
    )
    assert [interval.start for interval in managed] == sorted(
        interval.start for interval in managed
    )


def test_pair_without_end_is_inferred_at_last_line() -> None:
    lines = [
        _line(1, 0, clock=Clock.MANAGED),
        _line(2, 1, clock=Clock.MANAGED),
        _line(3, 2, clock=Clock.MANAGED),
    ]
    events = [
        _event("app.start", 0, 1, clock=Clock.MANAGED),
        _event("finalize.pack", 1, 2, clock=Clock.MANAGED),
    ]
    pair = Pair("finalize.pack", "finalize.packed", "finalize.pack", "pack")

    intervals = build_build_intervals(events, lines, [], [pair])

    pack = next(
        interval for interval in intervals if interval.category == "finalize.pack"
    )
    assert pack.duration_seconds == 1.0
    assert pack.end_confidence is Confidence.INFERRED


def test_pair_finalize_interval_replaces_single_marker_at_same_start() -> None:
    lines = [
        _line(1, 0, clock=Clock.MANAGED),
        _line(2, 1, clock=Clock.MANAGED),
        _line(3, 2, clock=Clock.MANAGED),
    ]
    events = [
        _event("finalize.metadata", 1, 2, clock=Clock.MANAGED),
        _event("rock.metadata_add", 1, 2, clock=Clock.MANAGED),
        _event("rock.metadata_added", 2, 3, clock=Clock.MANAGED),
    ]
    pair = Pair(
        "rock.metadata_add",
        "rock.metadata_added",
        "finalize.metadata",
        "add metadata",
    )

    intervals = build_build_intervals(events, lines, [], [pair])

    metadata = [
        interval for interval in intervals if interval.category == "finalize.metadata"
    ]
    assert len(metadata) == 1
    assert metadata[0].name == "add metadata"
    assert metadata[0].end_confidence is Confidence.EXPLICIT


def test_build_intervals_use_outer_clock_without_managed_lines() -> None:
    lines = [
        _line(1, 1),
        _line(2, 2),
        _line(3, 3),
        _line(4, 4),
        _line(5, 5),
        _line(6, 6),
    ]
    events = [
        _event("app.start", 1, 1),
        _event("step.start", 2, 2, part="app", step="pull"),
        _event("step.start", 3, 3, part="app", step="build"),
        _event("finalize.pack", 4, 4),
        _event("finalize.packed", 5, 5),
    ]
    pair = Pair("finalize.pack", "finalize.packed", "finalize.pack", "pack")

    intervals = build_build_intervals(
        events, lines, [], [pair], completion_kinds={"finalize.packed"}
    )

    managed = next(interval for interval in intervals if interval.category == "managed")
    steps = {
        interval.step for interval in intervals if interval.category == "part.step"
    }
    assert managed.clock == Clock.OUTER
    assert managed.start == BASE + timedelta(seconds=1)
    assert managed.end == BASE + timedelta(seconds=5)
    assert steps == {"pull", "build"}


def test_missing_managed_log_keeps_host_wait_without_build_intervals() -> None:
    lines = [_line(1, 0), _line(2, 1), _line(3, 2)]
    events = [
        _event("host.pause", 1, 2),
        _event("host.resume", 2, 3),
    ]
    diagnostics = Diagnostics()

    intervals, _ = build_intervals(
        events,
        lines,
        diagnostics,
        adapters=[],
    )

    assert any(interval.category == "host.wait" for interval in intervals)
    assert not any(interval.category == "managed" for interval in intervals)
    assert diagnostics.warnings == ["Managed build log was not retrieved."]


def test_sample_only_pull_has_unattributed_child_and_exclusive_is_idempotent(
    sample_log_path: Path,
) -> None:
    intervals, _, _ = _sample_all_intervals(sample_log_path)
    parents = {i.parent_id for i in intervals if i.category == "unattributed"}
    pull = next(i for i in intervals if i.category == "part.step" and i.step == "pull")
    build = next(
        i for i in intervals if i.category == "part.step" and i.step == "build"
    )
    assert pull.id in parents
    assert build.id not in parents
    assert build.exclusive_seconds == build.duration_seconds

    before = [(i.id, i.exclusive_seconds) for i in intervals]
    compute_exclusive(intervals)
    assert [(i.id, i.exclusive_seconds) for i in intervals] == before


def test_non_pull_container_gets_unattributed_child() -> None:
    parent = _interval_for_exclusive("build", 0, 10, "p1")
    child = _interval_for_exclusive("download.source", 1, 4, "c1", parent_id="p1")
    intervals = [parent, child]
    link_intervals(intervals)

    compute_exclusive(intervals)

    gap = next(i for i in intervals if i.category == "unattributed")
    assert gap.parent_id == parent.id
    assert gap.duration_seconds == 7.0


def test_parse_size_uses_si_units() -> None:
    assert parse_size("298 kB") == 298_000
    assert parse_size("27.4 MB") == 27_400_000
    assert parse_size("7792 B") == 7_792
    assert parse_size("1.2 GB") == 1_200_000_000
    assert parse_size("not a size") is None


def _sample_downloads(sample_log_path: Path):
    lines, diagnostics = read_log(sample_log_path)
    adapters = select_adapters(lines, "auto", diagnostics)
    events = extract_events(lines, adapters, diagnostics)
    intervals, _ = build_intervals(events, lines, diagnostics, adapters=adapters)
    compute_exclusive(intervals)
    return build_downloads(events, intervals)


def test_sample_downloads(sample_log_path: Path) -> None:
    downloads = _sample_downloads(sample_log_path)
    counts: dict[str, int] = {}
    for download in downloads:
        counts[download.kind] = counts.get(download.kind, 0) + 1

    assert counts == {
        "download.stage_package": 16,
        "download.stage_snap": 2,
        "download.source": 1,
        "download.apt_total": 2,
    }
    assert not any(
        download.kind.endswith(("_start", "_size")) for download in downloads
    )

    package = next(
        download for download in downloads if download.kind == "download.stage_package"
    )
    assert package.name == "libpulse0"
    assert package.size_bytes == 298_000

    by_name = {download.name: download for download in downloads}
    assert by_name["hello"].duration_seconds == 5.534
    assert by_name["word-salad"].duration_seconds == 4.346
    assert by_name["mpg123-1.33.7.tar.bz2"].duration_seconds == 0.351

    totals = [download for download in downloads if download.is_total]
    assert [total.size_bytes for total in totals] == [27_400_000, 11_100_000]
    assert all(total.duration_seconds is None for total in totals)
    assert len(totals) == 2


def test_package_size_event_enriches_the_package_record() -> None:
    events = [
        _event("download.stage_package", 1, 1, name="libpulse0"),
        _event(
            "download.stage_package_size",
            2,
            2,
            attrs={"file": "libpulse0_1.0_amd64.deb", "size": "298 kB"},
        ),
    ]

    downloads = build_downloads(events, [])

    assert len(downloads) == 1
    assert downloads[0].size_bytes == 298_000


def test_download_without_size_or_end_has_none() -> None:
    event = _event("download.build_dependency", 1, 1, name="dep")

    downloads = build_downloads([event], [])

    assert len(downloads) == 1
    assert downloads[0].size_bytes is None
    assert downloads[0].duration_seconds is None


def _interval_for_exclusive(
    category: str, start: float, end: float, id_: str, parent_id: str | None = None
):
    return Interval(
        id=id_,
        name=category,
        category=category if category != "build" else "part.step",
        clock=Clock.MANAGED,
        start=BASE + timedelta(seconds=start),
        end=BASE + timedelta(seconds=end),
        start_confidence=Confidence.EXPLICIT,
        end_confidence=Confidence.EXPLICIT,
        lines=(1,),
        parent_id=parent_id,
        step="build" if category == "build" else None,
    )
