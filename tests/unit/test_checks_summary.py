from datetime import datetime, timedelta

from benchmark.adapters.rockcraft import RockcraftAdapter
from benchmark.checks import run_checks
from benchmark.models import (
    Clock,
    Confidence,
    Diagnostics,
    Download,
    Event,
    Interval,
    LogLine,
)
from benchmark.summary import build_run_metadata, build_summary


def _interval(
    id_: str, category: str, start: float, end: float, *, parent_id: str | None = None
) -> Interval:
    base = datetime(2026, 1, 1)
    return Interval(
        id=id_,
        name=id_,
        category=category,
        clock=Clock.MANAGED,
        start=base + timedelta(seconds=start),
        end=base + timedelta(seconds=end),
        start_confidence=Confidence.EXPLICIT,
        end_confidence=Confidence.EXPLICIT,
        lines=(1,),
        parent_id=parent_id,
    )


def test_run_checks_reports_managed_clock_outside_host_wait() -> None:
    wait = _interval("wait", "host.wait", 10, 20)
    managed = _interval("managed", "managed", 9, 21)
    diagnostics = Diagnostics()

    run_checks([wait, managed], [], diagnostics)

    assert diagnostics.warnings == [
        "Managed clock does not fit inside the host wait; clocks may be out of sync."
    ]


def test_run_checks_reports_backwards_timestamps() -> None:
    base = datetime(2026, 1, 1)
    lines = [
        LogLine(
            1,
            "",
            (base + timedelta(seconds=2),),
            Clock.OUTER,
            base + timedelta(seconds=2),
            "",
            False,
            None,
        ),
        LogLine(2, "", (base,), Clock.OUTER, base, "", False, None),
    ]
    diagnostics = Diagnostics()

    run_checks([], lines, diagnostics)

    assert diagnostics.warnings == ["Timestamps go backwards at line 2."]


def test_summary_uses_observed_intervals_and_downloads() -> None:
    intervals = [_interval("run", "run", 0, 3), _interval("build", "managed", 1, 2)]
    intervals.append(_interval("step", "part.step", 1, 2))
    intervals[-1].step = "build"
    events: list[Event] = [
        Event(
            "app.start",
            datetime(2026, 1, 1),
            Clock.OUTER,
            (1,),
            attrs={"tool": "rockcraft", "version": "1.0"},
        ),
        Event(
            "app.command",
            datetime(2026, 1, 1),
            Clock.OUTER,
            (2,),
            attrs={"command": "pack", "build_for": "amd64"},
        ),
        Event(
            "provider.selected",
            datetime(2026, 1, 1),
            Clock.OUTER,
            (3,),
            attrs={"provider": "lxd"},
        ),
    ]

    metadata = build_run_metadata(events, [], [])
    summary = build_summary(intervals, [])

    assert metadata == {
        "tool": "rockcraft",
        "version": "1.0",
        "command": "pack",
        "provider": "lxd",
        "target": "amd64",
        "base": None,
        "code_path": None,
    }
    assert summary["managed_seconds"] == 1.0
    assert summary["build_seconds"] == 1.0
    assert summary["downloaded_bytes"] is None


def test_summary_sums_repeated_steps_and_environment_categories() -> None:
    intervals = [
        _interval("step-a", "part.step", 0, 2),
        _interval("step-b", "part.step", 2, 5),
        _interval("env-a", "env.build_packages", 5, 7),
        _interval("env-b", "env.build_packages", 7, 8),
    ]
    intervals[0].step = "build"
    intervals[1].step = "build"

    summary = build_summary(intervals, [])

    assert summary["steps"] == {"build": 5.0}
    assert summary["build_seconds"] == 5.0
    assert summary["environment_seconds"] == {"env.build_packages": 3.0}


def test_summary_splits_known_download_sizes_by_kind() -> None:
    downloads = [
        Download(
            "download.stage_package",
            False,
            "a",
            datetime(2026, 1, 1),
            100,
            None,
            (1,),
        ),
        Download(
            "download.stage_package",
            False,
            "b",
            datetime(2026, 1, 1),
            200,
            None,
            (2,),
        ),
        Download(
            "download.apt_total",
            True,
            "apt",
            datetime(2026, 1, 1),
            500,
            None,
            (3,),
        ),
    ]

    summary = build_summary([], downloads)

    assert summary["downloaded_bytes"] == 300
    assert summary["artifact_downloaded_bytes"] == {"download.stage_package": 300}
    assert summary["apt_downloaded_bytes"] == 500


def test_rockcraft_metadata_hook_does_not_crash() -> None:
    events = [
        Event(
            "app.start",
            datetime(2026, 1, 1),
            Clock.OUTER,
            (1,),
            attrs={"tool": "rockcraft", "version": "1.0"},
        )
    ]

    metadata = build_run_metadata(events, [], [RockcraftAdapter()])

    assert metadata["tool"] == "rockcraft"
    assert metadata["code_path"] is None


def test_target_uses_the_build_clock() -> None:
    base = datetime(2026, 1, 1)
    lines = [
        LogLine(1, "", (base,), Clock.OUTER, base, "", False, None),
        LogLine(2, "", (base,), Clock.MANAGED, base, "", False, None),
    ]
    events = [
        Event(
            "app.command",
            base,
            Clock.OUTER,
            (1,),
            attrs={"command": "pack", "build_for": "outer"},
        ),
        Event(
            "app.command",
            base,
            Clock.MANAGED,
            (2,),
            attrs={"command": "pack", "build_for": "managed"},
        ),
    ]

    metadata = build_run_metadata(events, lines, [])

    assert metadata["target"] == "managed"
