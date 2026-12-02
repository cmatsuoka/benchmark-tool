"""End-to-end log analysis."""

from __future__ import annotations

import hashlib
from pathlib import Path

from benchmark import __version__
from benchmark.checks import run_checks
from benchmark.coverage import compute_coverage, determine_status
from benchmark.events import extract_events, select_adapters
from benchmark.findings import build_findings
from benchmark.intervals import (
    build_downloads,
    build_intervals,
    compute_exclusive,
)
from benchmark.models import Report
from benchmark.reader import read_log
from benchmark.suggestions import build_suggestions
from benchmark.summary import build_run_metadata, build_summary


def analyze(path: Path, *, tool: str = "auto", redact_paths: bool = True) -> Report:
    """Analyze a log. Raises only ``OSError`` if the file cannot be read."""
    lines, diagnostics = read_log(path, redact_paths=redact_paths)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if not lines:
        diagnostics.warnings.append("No timestamped lines found.")
    adapters = select_adapters(lines, tool, diagnostics)
    diagnostics.adapters = [adapter.name for adapter in adapters]
    events = extract_events(lines, adapters, diagnostics)
    intervals, missing = build_intervals(events, lines, diagnostics, adapters=adapters)
    compute_exclusive(intervals)
    run_checks(intervals, lines, diagnostics)
    downloads = build_downloads(events, intervals)
    status = determine_status(events, adapters, diagnostics)
    report = Report(
        schema_version=1,
        parser_version=__version__,
        input={
            "path": path.name,
            "sha256": digest,
            "line_count": diagnostics.total_lines,
        },
        run=build_run_metadata(events, lines, adapters),
        status=status,
        intervals=intervals,
        downloads=downloads,
        findings=[],
        diagnostics=diagnostics,
        summary=build_summary(intervals, downloads),
        missing_markers=missing,
    )
    report.coverage = compute_coverage(report)
    report.findings = build_findings(report, events)
    report.log_suggestions = build_suggestions(report, events)
    return report
