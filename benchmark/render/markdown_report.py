"""Markdown report renderer."""

from __future__ import annotations

from collections.abc import Sequence

from benchmark.models import Confidence, Interval, Report

NOT_AVAILABLE = "_Not available in this log._"
_DASH = "—"
_END_LABEL = {
    Confidence.EXPLICIT: "exact",
    Confidence.INFERRED: "estimated",
    Confidence.LOWER_BOUND: "≥",
    Confidence.UNKNOWN: "?",
}
_LIMITATIONS = (
    "- Steps that log only a start marker have estimated ends.",
    "- Durations are wall-clock time.",
    "- The log has no CPU, memory or I/O data, so none is reported.",
    "- One run is not a benchmark; repeat the build before drawing conclusions.",
)


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    lines.extend("| " + " | ".join(_cell(c) for c in row) + " |" for row in rows)
    return lines


def _seconds(value: float | None) -> str:
    return _DASH if value is None else f"{value:.3f}"


def _percent(value: float) -> str:
    return f"{value * 100:.1f}%"


def _size(size: int | None) -> str:
    if size is None:
        return _DASH
    if size < 1000:
        return f"{size} B"
    value = float(size)
    for unit in ("kB", "MB", "GB", "TB"):
        value /= 1000
        if value < 1000 or unit == "TB":
            text = f"{value:.1f}"
            return f"{text.removesuffix('.0')} {unit}"
    return f"{size} B"  # pragma: no cover


def _share(seconds: float | None, managed: float | None) -> str:
    if seconds is None or not managed:
        return _DASH
    return _percent(seconds / managed)


def _depth(interval: Interval, by_id: dict[str, Interval]) -> int:
    depth = 0
    current = interval
    seen = {interval.id}
    while current.parent_id in by_id and current.parent_id not in seen:
        current = by_id[current.parent_id]
        seen.add(current.id)
        depth += 1
    return depth


def _summary(report: Report) -> list[str]:
    summary = report.summary
    managed = summary.get("managed_seconds")
    bound = "≥" if summary.get("outer_is_lower_bound") else ""
    outer = summary.get("outer_seconds")
    rows: list[tuple[str, str, str]] = [
        (
            "Outer total (host clock)",
            _DASH if outer is None else f"{bound}{outer:.3f}",
            _DASH,
        ),
        ("Managed total", _seconds(managed), _share(managed, managed)),
    ]
    by_id = {i.id: i for i in report.intervals}
    for interval in report.intervals:
        if interval.category in ("container.create", "container.setup"):
            rows.append((interval.name, _seconds(interval.duration_seconds), _DASH))
    for interval in report.intervals:
        parent = by_id.get(interval.parent_id or "")
        if interval.category.startswith("env.") and not (
            parent is not None and parent.category.startswith("env.")
        ):
            rows.append(
                (
                    f"Environment: {interval.name}",
                    _seconds(interval.duration_seconds),
                    _share(interval.duration_seconds, managed),
                )
            )
    for step, value in summary.get("steps", {}).items():
        rows.append(
            (f"Lifecycle step: {step}", _seconds(value), _share(value, managed))
        )
    for interval in report.intervals:
        if interval.category == "finalize" or (
            interval.category.startswith("finalize.")
            and by_id.get(interval.parent_id or "") is not None
            and by_id[interval.parent_id or ""].category == "finalize"
        ):
            rows.append(
                (
                    f"Finalization: {interval.name}",
                    _seconds(interval.duration_seconds),
                    _share(interval.duration_seconds, managed),
                )
            )
    if summary.get("downloaded_bytes") is not None:
        rows.append(
            (
                f"Downloaded, known sizes: {_size(summary['downloaded_bytes'])}",
                _DASH,
                _DASH,
            )
        )
    for kind, size in summary.get("aggregate_downloaded_bytes", {}).items():
        rows.append((f"Reported total {kind}: {_size(int(size))}", _DASH, _DASH))
    lines = ["## Summary", "", *_table(("Metric", "Seconds", "Share of managed"), rows)]
    candidates = [f for f in report.findings if f.severity == "candidate"][:3]
    if candidates:
        lines += ["", *(f"- **{f.title}**: {f.detail}" for f in candidates)]
    return lines


def _run(report: Report) -> list[str]:
    labels = (
        ("Tool", "tool"),
        ("Version", "version"),
        ("Command", "command"),
        ("Provider", "provider"),
        ("Target", "target"),
        ("Base", "base"),
        ("Code path", "code_path"),
    )
    rows: list[tuple[str, object]] = [
        (label, report.run.get(key) or _DASH) for label, key in labels
    ]
    rows += [
        ("Status", report.status),
        ("Input file", report.input.get("path", _DASH)),
        ("SHA-256", report.input.get("sha256", _DASH)),
        ("Lines", report.input.get("line_count", _DASH)),
    ]
    return ["## Run", "", *_table(("Field", "Value"), rows)]


def _timeline(report: Report) -> list[str]:
    if not report.intervals:
        return ["## Timeline", "", NOT_AVAILABLE]
    by_id = {i.id: i for i in report.intervals}
    rows = []
    for interval in report.intervals:
        name = interval.name
        if interval.category == "unattributed":
            name = "unattributed (summary of uncovered time)"
        rows.append(
            (
                interval.clock.value,
                interval.start.strftime("%H:%M:%S.%f")[:-3],
                "&nbsp;&nbsp;" * _depth(interval, by_id) + name,
                _seconds(interval.duration_seconds),
                _seconds(interval.exclusive_seconds),
                _END_LABEL[interval.end_confidence],
                interval.lines[0] if interval.lines else _DASH,
            )
        )
    header = ("Clock", "Start", "Interval", "Seconds", "Exclusive", "End", "Lines")
    return ["## Timeline", "", *_table(header, rows)]


def _parts(report: Report) -> list[str]:
    steps_by_part: dict[str, dict[str, float | None]] = {}
    order: list[str] = []
    for interval in report.intervals:
        if interval.category != "part.step" or interval.part is None:
            continue
        if interval.step is not None and interval.step not in order:
            order.append(interval.step)
        steps_by_part.setdefault(interval.part, {})[interval.step or "?"] = (
            interval.duration_seconds
        )
    if not steps_by_part:
        return ["## Parts", "", NOT_AVAILABLE]
    rows = []
    for part, values in steps_by_part.items():
        known = [v for v in values.values() if v is not None]
        rows.append(
            (
                part,
                *(_seconds(values.get(step)) for step in order),
                f"{sum(known):.3f}" if known else _DASH,
            )
        )
    return ["## Parts", "", *_table(("Part", *order, "Total"), rows)]


def _downloads(report: Report) -> list[str]:
    if not report.downloads:
        return ["## Downloads", "", NOT_AVAILABLE]
    ordered = sorted(
        report.downloads,
        key=lambda d: (d.duration_seconds is None, -(d.duration_seconds or 0.0)),
    )
    rows = [
        (d.kind, d.name, _size(d.size_bytes), _seconds(d.duration_seconds))
        for d in ordered
    ]
    return ["## Downloads", "", *_table(("Kind", "Name", "Size", "Seconds"), rows)]


def _findings(report: Report) -> list[str]:
    if not report.findings:
        return ["## Findings", "", NOT_AVAILABLE]
    lines = ["## Findings"]
    for finding in report.findings:
        lines += ["", f"### {finding.title}", "", f"- Severity: {finding.severity}"]
        lines.append(f"- Detail: {finding.detail}")
        if finding.lines:
            lines.append("- Source lines: " + ", ".join(map(str, finding.lines)))
    return lines


def _coverage(report: Report) -> list[str]:
    coverage = report.coverage
    lines = ["## Coverage", "", f"Status: {report.status}", ""]
    build = coverage.get("build_seconds")
    if build:
        exact, estimated, unattributed = (
            _percent((coverage.get(key) or 0.0) / build)
            for key in ("explicit_seconds", "inferred_seconds", "unattributed_seconds")
        )
        lines.append(
            f"{exact} of build time has exact boundaries, {estimated} estimated, "
            f"{unattributed} unattributed."
        )
    else:
        lines.append(NOT_AVAILABLE)
    lines.append("")
    if report.missing_markers:
        rows = [
            (m.kind, m.needed_for, _seconds(m.seconds_affected))
            for m in report.missing_markers
        ]
        lines += _table(("Missing marker", "Needed for", "Seconds affected"), rows)
    else:
        lines.append(NOT_AVAILABLE)
    return lines


def _suggestions(report: Report) -> list[str]:
    if not report.log_suggestions:
        return ["## Logging suggestions", "", NOT_AVAILABLE]
    rows = [
        (
            s.title,
            s.library,
            f"`{s.example.replace('`', chr(39))}`",
            _seconds(s.seconds_affected),
            s.reason,
        )
        for s in report.log_suggestions
    ]
    return [
        "## Logging suggestions",
        "",
        "These messages are missing from the log. Adding them to the listed "
        "library would make the measurements above exact.",
        "",
        *_table(
            ("Suggestion", "Library", "Example message", "Seconds", "Reason"), rows
        ),
    ]


def _diagnostics(report: Report) -> list[str]:
    d = report.diagnostics
    lines = [
        "## Diagnostics",
        "",
        f"- Tool adapter: {', '.join(d.adapters) if d.adapters else _DASH}",
        f"- Lines: {d.total_lines} total, {d.unmatched_lines} unmatched, "
        f"{d.merged_continuation_lines} merged continuation, "
        f"{d.untimestamped_lines} without timestamp",
    ]
    if d.warnings:
        lines += ["- Warnings:", *(f"  - {w}" for w in d.warnings)]
    else:
        lines.append("- Warnings: none")
    if d.top_unmatched:
        lines += ["- Top unmatched messages:"]
        lines += [
            f"  - `{message.replace('`', chr(39))}` ({count})"
            for message, count in d.top_unmatched[:5]
        ]
    return lines


def to_markdown(report: Report, chart_paths: list[str] | None = None) -> str:
    """Render the Markdown report from the same data as the JSON report."""
    tool = report.run.get("tool") or "unknown tool"
    command = report.run.get("command") or ""
    sections = [
        [f"# Build benchmark: {tool} {command}".rstrip()],
        _summary(report),
        _run(report),
        _timeline(report),
        _parts(report),
        _downloads(report),
        _findings(report),
        _coverage(report),
        _suggestions(report),
        _diagnostics(report),
        ["## Limitations", "", *_LIMITATIONS],
    ]
    if chart_paths:
        sections.append(["## Charts", "", *(f"![{p}]({p})" for p in chart_paths)])
    return "\n\n".join("\n".join(section) for section in sections) + "\n"
