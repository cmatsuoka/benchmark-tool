"""Optional SVG chart renderer.

Matplotlib is deliberately imported only when a chart is requested.  This
keeps the parser and the other renderers usable in the core installation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from benchmark.models import Clock, Confidence, Interval, Report

_COLORS = {
    "container": "#4c78a8",
    "env": "#f58518",
    "part": "#54a24b",
    "download": "#e45756",
    "finalize": "#b279a2",
    "host": "#9d755d",
    "managed": "#79706e",
}
_FALLBACK_COLOR = "#bab0ab"


def _pyplot() -> Any:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def _save(fig: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")


def _color(category: str) -> str:
    return _COLORS.get(category.split(".", 1)[0], _FALLBACK_COLOR)


def _plottable(report: Report) -> list[Interval]:
    return [
        interval
        for interval in report.intervals
        if interval.category not in {"run", "unattributed", "host.unattributed"}
        and interval.end is not None
    ]


def _origin(report: Report):
    run = next((i for i in report.intervals if i.category == "run"), None)
    if run is not None:
        return run.start
    intervals = _plottable(report)
    outer = [i.start for i in intervals if i.clock == Clock.OUTER]
    if outer:
        return min(outer)
    managed = [i.start for i in intervals if i.clock == Clock.MANAGED]
    return min(managed) if managed else None


def timeline(report: Report, path: Path) -> None:
    """Render interval bars against seconds from the first available clock."""
    plt = _pyplot()
    intervals = _plottable(report)
    origin = _origin(report)
    fig, axis = plt.subplots(figsize=(10, max(2.5, len(intervals) * 0.3)))
    if intervals and origin is not None:
        for row, interval in enumerate(intervals):
            start = (interval.start - origin).total_seconds()
            duration = interval.duration_seconds
            if duration is None:
                continue
            axis.barh(
                row,
                duration,
                left=start,
                color=_color(interval.category),
                hatch="//" if interval.end_confidence == Confidence.INFERRED else None,
                edgecolor="black"
                if interval.end_confidence == Confidence.INFERRED
                else None,
            )
        axis.set_yticks(range(len(intervals)), [i.name for i in intervals])
        axis.invert_yaxis()
    else:
        axis.text(0.5, 0.5, "No timed intervals", ha="center", va="center")
        axis.set_yticks([])
    axis.set_xlabel("Seconds from start")
    axis.set_title("Build timeline")
    _save(fig, path)
    plt.close(fig)


def categories(report: Report, path: Path) -> None:
    """Render exclusive time for direct children of the managed interval."""
    plt = _pyplot()
    managed = next((i for i in report.intervals if i.category == "managed"), None)
    children = (
        [i for i in report.intervals if i.parent_id == managed.id]
        if managed is not None
        else []
    )
    # Synthetic unattributed gaps have no exclusive value yet; their whole
    # duration is the uncovered slice that must remain visible.
    values: list[float] = []
    slices: list[Interval] = []
    for interval in children:
        value = interval.exclusive_seconds
        if value is None:
            value = interval.duration_seconds
        if value is None:
            continue
        slices.append(interval)
        values.append(value)
    children = slices
    fig, axis = plt.subplots(figsize=(10, 2.5))
    left = 0.0
    for interval, value in zip(children, values, strict=True):
        axis.barh(
            ["managed"],
            [value],
            left=left,
            color=_color(interval.category),
            label=interval.category,
        )
        left += value
    if children:
        axis.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3)
    else:
        axis.text(0.5, 0.5, "No managed child intervals", ha="center", va="center")
        axis.set_yticks([])
    axis.set_xlabel("Exclusive seconds")
    axis.set_title("Managed time by interval")
    _save(fig, path)
    plt.close(fig)


def _download_size(report: Report, interval: Interval) -> int | None:
    matches = [
        download for download in report.downloads if download.name == interval.name
    ]
    if not matches:
        matches = [
            download
            for download in report.downloads
            if download.name and download.name in interval.name
        ]
    sizes = [
        download.size_bytes for download in matches if download.size_bytes is not None
    ]
    return sum(sizes) if sizes else None


def scatter(report: Report, path: Path) -> None:
    """Render interval duration against its share of managed time."""
    plt = _pyplot()
    managed = next((i for i in report.intervals if i.category == "managed"), None)
    managed_seconds = managed.duration_seconds if managed else None
    intervals = [
        i
        for i in report.intervals
        if i.category not in {"run", "managed", "host.wait"}
        and i.duration_seconds is not None
    ]
    fig, axis = plt.subplots(figsize=(9, 6))
    if intervals and managed_seconds is not None and managed_seconds > 0:
        sizes = []
        for interval in intervals:
            size = _download_size(report, interval)
            sizes.append(20 + (size / 1_000_000 * 10 if size is not None else 0))
        axis.scatter(
            [i.duration_seconds or 0.0 for i in intervals],
            [(i.duration_seconds or 0.0) / managed_seconds * 100 for i in intervals],
            s=sizes,
            c=[_color(i.category) for i in intervals],
        )
        for interval in sorted(
            intervals, key=lambda i: i.duration_seconds or 0, reverse=True
        )[:5]:
            axis.annotate(
                interval.name,
                (
                    interval.duration_seconds or 0,
                    (interval.duration_seconds or 0) / managed_seconds * 100,
                ),
            )
    else:
        axis.text(0.5, 0.5, "No timed managed intervals", ha="center", va="center")
    axis.set_xlabel("Duration (seconds)")
    axis.set_ylabel("Share of managed time (%)")
    axis.set_title("Interval duration")
    _save(fig, path)
    plt.close(fig)
