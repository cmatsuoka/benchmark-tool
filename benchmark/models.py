"""Data model for benchmark log analysis."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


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


@dataclass(slots=True)
class Diagnostics:
    total_lines: int = 0
    unmatched_lines: int = 0
    merged_continuation_lines: int = 0
    untimestamped_lines: int = 0
    top_unmatched: list[tuple[str, int]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    codes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Report:
    schema_version: int
    parser_version: str
    input: dict[str, str | int]
    run: dict[str, str | None]
    intervals: list[Interval]
    downloads: list[Download]
    findings: list[Finding]
    diagnostics: Diagnostics
    summary: dict[str, object]
