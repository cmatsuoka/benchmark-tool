"""Report status and analysis coverage."""

from __future__ import annotations

from collections.abc import Sequence

from benchmark.adapters.base import Adapter
from benchmark.models import Confidence, Diagnostics, Event, Interval, Report

INCOMPLETE_WARNING = "Log ends before the build finished."
_BUILD_PREFIXES = ("step.", "env.", "finalize.", "download.", "rock.")


def determine_status(
    events: Sequence[Event],
    adapters: Sequence[Adapter],
    diagnostics: Diagnostics,
) -> str:
    """Classify the run; failed beats success beats incomplete beats unknown."""
    completion = {kind for adapter in adapters for kind in adapter.completion_kinds()}
    kinds = {event.kind for event in events}
    if "app.failed" in kinds:
        return "failed"
    if kinds & completion:
        return "success"
    if any(kind.startswith(_BUILD_PREFIXES) for kind in kinds):
        if INCOMPLETE_WARNING not in diagnostics.warnings:
            diagnostics.warnings.append(INCOMPLETE_WARNING)
        return "incomplete"
    return "unknown"


def _seconds(intervals: Sequence[Interval]) -> float:
    return round(sum(i.duration_seconds or 0.0 for i in intervals), 3)


def compute_coverage(report: Report) -> dict[str, float | None]:
    """Measure how much build-clock time rests on explicit boundaries."""
    managed = next((i for i in report.intervals if i.category == "managed"), None)
    result: dict[str, float | None] = {
        "explicit_seconds": 0.0,
        "inferred_seconds": 0.0,
        "unattributed_seconds": 0.0,
        "build_seconds": None,
        "explicit_ratio": None,
    }
    if managed is None:
        return result
    on_clock = [i for i in report.intervals if i.clock == managed.clock]
    leaves = [
        i
        for i in on_clock
        if not i.children and i.category not in ("unattributed", "managed")
    ]
    result["explicit_seconds"] = _seconds(
        [i for i in leaves if i.end_confidence is Confidence.EXPLICIT]
    )
    result["inferred_seconds"] = _seconds(
        [i for i in leaves if i.end_confidence is Confidence.INFERRED]
    )
    result["unattributed_seconds"] = _seconds(
        [i for i in on_clock if i.category == "unattributed"]
    )
    build = managed.duration_seconds
    result["build_seconds"] = build
    if build:
        result["explicit_ratio"] = round(
            float(result["explicit_seconds"] or 0) / build, 3
        )
    return result
