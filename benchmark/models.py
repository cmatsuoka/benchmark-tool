"""Data model for benchmark log analysis."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Clock(str, Enum):
    OUTER = "outer"
    MANAGED = "managed"


class Confidence(str, Enum):
    EXPLICIT = "explicit"
    INFERRED = "inferred"
    LOWER_BOUND = "lower_bound"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class LogLine:
    number: int
    raw: str
    timestamps: tuple[datetime, ...]
    clock: Clock
    time: datetime
    message: str
    is_subprocess_output: bool
    continuation_of: int | None


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    time: datetime
    clock: Clock
    lines: tuple[int, ...]
    part: str | None = None
    step: str | None = None
    name: str | None = None
    attrs: Mapping[str, str | int | float | bool] = field(default_factory=dict)
    library: str | None = None


@dataclass(slots=True)
class Interval:
    id: str
    name: str
    category: str
    clock: Clock
    start: datetime
    end: datetime | None
    start_confidence: Confidence
    end_confidence: Confidence
    lines: tuple[int, ...]
    parent_id: str | None = None
    children: list[str] = field(default_factory=list)
    part: str | None = None
    step: str | None = None
    exclusive_seconds: float | None = None

    @property
    def duration_seconds(self) -> float | None:
        """Return the interval duration rounded to milliseconds."""
        if self.end is None:
            return None
        return round((self.end - self.start).total_seconds(), 3)


@dataclass(slots=True)
class Download:
    kind: str
    is_total: bool
    name: str
    time: datetime
    size_bytes: int | None
    duration_seconds: float | None
    lines: tuple[int, ...]


@dataclass(slots=True)
class Finding:
    id: str
    title: str
    severity: str
    detail: str
    interval_ids: list[str]
    lines: list[int]


@dataclass(frozen=True, slots=True)
class MissingMarker:
    kind: str  # event kind that was expected, e.g. "step.end"
    needed_for: str  # interval category or summary key it blocks
    interval_id: str | None  # interval that got an inferred or no end
    seconds_affected: float  # duration of that interval, 0.0 if unknown


@dataclass(frozen=True, slots=True)
class LogSuggestion:
    id: str
    title: str
    library: str  # library or tool that should log the message
    example: str  # example log message
    reason: str  # why, with numbers from this log
    seconds_affected: float
    interval_ids: tuple[str, ...]


@dataclass(slots=True)
class Diagnostics:
    total_lines: int = 0
    unmatched_lines: int = 0
    merged_continuation_lines: int = 0
    untimestamped_lines: int = 0
    top_unmatched: list[tuple[str, int]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    codes: list[str] = field(default_factory=list)
    adapters: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Report:
    schema_version: int
    parser_version: str
    input: dict[str, str | int]
    run: dict[str, str | None]
    status: str  # "success", "failed", "incomplete" or "unknown"
    intervals: list[Interval]
    downloads: list[Download]
    findings: list[Finding]
    diagnostics: Diagnostics
    summary: dict[str, Any]
    coverage: dict[str, float | None] = field(default_factory=dict)
    missing_markers: list[MissingMarker] = field(default_factory=list)
    log_suggestions: list[LogSuggestion] = field(default_factory=list)
