"""Run metadata and measurement summaries."""

from __future__ import annotations

from collections.abc import Sequence

from benchmark.adapters.base import Adapter
from benchmark.models import Clock, Download, Event, Interval, LogLine


def _first(events: Sequence[Event], kind: str) -> Event | None:
    return next((event for event in events if event.kind == kind), None)


def build_run_metadata(
    events: Sequence[Event],
    lines: Sequence[LogLine],
    adapters: Sequence[Adapter],
) -> dict[str, str | None]:
    """Build common metadata, allowing adapters to provide owned fields."""
    start = _first(events, "app.start")
    command = _first(events, "app.command")
    provider = _first(events, "provider.selected")
    build_clock = (
        Clock.MANAGED
        if any(line.clock == Clock.MANAGED for line in lines)
        else Clock.OUTER
    )
    target = next(
        (
            str(event.attrs["build_for"])
            for event in events
            if event.kind == "app.command"
            and event.clock == build_clock
            and event.attrs.get("build_for") is not None
        ),
        None,
    )
    base = next(
        (
            str(event.attrs["base"])
            for event in events
            if event.kind == "app.base" and event.attrs.get("base") is not None
        ),
        None,
    )
    metadata: dict[str, str | None] = {
        "tool": str(start.attrs["tool"]) if start and "tool" in start.attrs else None,
        "version": str(start.attrs["version"])
        if start and "version" in start.attrs
        else None,
        "command": str(command.attrs["command"])
        if command and "command" in command.attrs
        else None,
        "provider": str(provider.attrs["provider"])
        if provider and "provider" in provider.attrs
        else None,
        "target": target,
        "base": base,
        "code_path": None,
    }
    for adapter in adapters:
        for key, value in adapter.metadata(events, lines).items():
            if key in metadata:
                metadata[key] = value
    return metadata


def build_summary(
    intervals: Sequence[Interval], downloads: Sequence[Download]
) -> dict[str, object]:
    """Summarize only measurements observed in the input log."""
    by_category = {interval.category: interval for interval in intervals}

    def duration(category: str) -> float | None:
        interval = by_category.get(category)
        return interval.duration_seconds if interval else None

    summary: dict[str, object] = {
        "outer_seconds": duration("run"),
        "outer_is_lower_bound": (
            by_category.get("run") is not None
            and by_category["run"].end_confidence.value == "lower_bound"
        ),
        "managed_seconds": duration("managed"),
        "container_create_seconds": duration("container.create"),
        "container_setup_seconds": duration("container.setup"),
        "host_wait_seconds": duration("host.wait"),
        "teardown_seconds": duration("container.teardown"),
        "finalize_seconds": duration("finalize"),
        "downloaded_bytes": None,
        "steps": {},
        "environment_seconds": {},
        "artifact_downloaded_bytes": {},
    }
    steps: dict[str, float] = {}
    environment: dict[str, float] = {}
    for interval in intervals:
        if interval.duration_seconds is None:
            continue
        if interval.category == "part.step" and interval.step is not None:
            steps[interval.step] = round(
                steps.get(interval.step, 0.0) + interval.duration_seconds, 3
            )
        elif interval.category.startswith("env."):
            environment[interval.category] = round(
                environment.get(interval.category, 0.0) + interval.duration_seconds,
                3,
            )
    summary["steps"] = steps
    summary.update({f"{step}_seconds": value for step, value in steps.items()})
    summary["environment_seconds"] = environment
    known = [download for download in downloads if not download.is_total]
    summary["downloaded_bytes"] = (
        sum(
            download.size_bytes for download in known if download.size_bytes is not None
        )
        if any(download.size_bytes is not None for download in known)
        else None
    )
    artifacts: dict[str, float] = {}
    for download in downloads:
        if download.is_total or download.size_bytes is None:
            continue
        artifacts[download.kind] = (
            artifacts.get(download.kind, 0.0) + download.size_bytes
        )
    summary["artifact_downloaded_bytes"] = artifacts
    aggregates = {
        download.kind: sum(
            item.size_bytes
            for item in downloads
            if item.kind == download.kind and item.size_bytes is not None
        )
        for download in downloads
        if download.is_total and download.size_bytes is not None
    }
    if aggregates:
        summary["aggregate_downloaded_bytes"] = aggregates
        if "download.apt_total" in aggregates:
            summary["apt_downloaded_bytes"] = aggregates["download.apt_total"]
    return summary
