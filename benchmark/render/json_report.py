"""JSON report renderer."""

from __future__ import annotations

import json
from datetime import datetime
from enum import Enum
from typing import Any

from benchmark.models import (
    Diagnostics,
    Download,
    Finding,
    Interval,
    LogSuggestion,
    MissingMarker,
    Report,
)


def _value(value: Any) -> Any:
    """Convert one value to its JSON form."""
    if isinstance(value, datetime):
        return value.isoformat(timespec="milliseconds")
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, float):
        return round(value, 3)
    if isinstance(value, dict):
        return {str(key): _value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_value(item) for item in value]
    return value


def _interval(interval: Interval) -> dict[str, Any]:
    return _value(
        {
            "id": interval.id,
            "name": interval.name,
            "category": interval.category,
            "clock": interval.clock,
            "start": interval.start,
            "end": interval.end,
            "duration_seconds": interval.duration_seconds,
            "exclusive_seconds": interval.exclusive_seconds,
            "start_confidence": interval.start_confidence,
            "end_confidence": interval.end_confidence,
            "lines": interval.lines,
            "parent_id": interval.parent_id,
            "children": interval.children,
            "part": interval.part,
            "step": interval.step,
        }
    )


def _download(download: Download) -> dict[str, Any]:
    return _value(
        {
            "kind": download.kind,
            "is_total": download.is_total,
            "name": download.name,
            "time": download.time,
            "size_bytes": download.size_bytes,
            "duration_seconds": download.duration_seconds,
            "lines": download.lines,
        }
    )


def _finding(finding: Finding) -> dict[str, Any]:
    return _value(
        {
            "id": finding.id,
            "title": finding.title,
            "severity": finding.severity,
            "detail": finding.detail,
            "interval_ids": finding.interval_ids,
            "lines": finding.lines,
        }
    )


def _diagnostics(diagnostics: Diagnostics) -> dict[str, Any]:
    return {
        "total_lines": diagnostics.total_lines,
        "unmatched_lines": diagnostics.unmatched_lines,
        "merged_continuation_lines": diagnostics.merged_continuation_lines,
        "untimestamped_lines": diagnostics.untimestamped_lines,
        "top_unmatched": [
            {"message": message, "count": count}
            for message, count in diagnostics.top_unmatched
        ],
        "warnings": list(diagnostics.warnings),
        "codes": list(diagnostics.codes),
        "adapters": list(diagnostics.adapters),
    }


def _missing(marker: MissingMarker) -> dict[str, Any]:
    return _value(
        {
            "kind": marker.kind,
            "needed_for": marker.needed_for,
            "interval_id": marker.interval_id,
            "seconds_affected": marker.seconds_affected,
        }
    )


def _suggestion(suggestion: LogSuggestion) -> dict[str, Any]:
    return _value(
        {
            "id": suggestion.id,
            "title": suggestion.title,
            "library": suggestion.library,
            "example": suggestion.example,
            "reason": suggestion.reason,
            "seconds_affected": suggestion.seconds_affected,
            "interval_ids": suggestion.interval_ids,
        }
    )


def report_to_dict(report: Report) -> dict[str, Any]:
    """Convert a report to plain JSON-compatible data."""
    return {
        "schema_version": report.schema_version,
        "parser_version": report.parser_version,
        "input": {**report.input, "path": str(report.input["path"]).split("/")[-1]},
        "run": dict(report.run),
        "status": report.status,
        "summary": _value(report.summary),
        "coverage": _value(report.coverage),
        "intervals": [_interval(i) for i in report.intervals],
        "downloads": [_download(d) for d in report.downloads],
        "findings": [_finding(f) for f in report.findings],
        "missing_markers": [_missing(m) for m in report.missing_markers],
        "log_suggestions": [_suggestion(s) for s in report.log_suggestions],
        "diagnostics": _diagnostics(report.diagnostics),
    }


def to_json(report: Report) -> str:
    """Render the canonical, deterministic JSON report."""
    return (
        json.dumps(report_to_dict(report), indent=2, sort_keys=True, ensure_ascii=False)
        + "\n"
    )
