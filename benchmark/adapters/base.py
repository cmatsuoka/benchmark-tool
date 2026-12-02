"""Interfaces and data declarations for log adapters."""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from benchmark.models import Clock, Event, LogLine

Extractor = Callable[[re.Match[str], LogLine], dict[str, Any]]


@dataclass(frozen=True, slots=True)
class Rule:
    kind: str
    pattern: re.Pattern[str]
    clock: Clock | None = None
    extract: Extractor | None = None
    subprocess_output: bool = False
    library: str | None = None


@dataclass(frozen=True, slots=True)
class Pair:
    start_kind: str
    end_kind: str
    category: str
    name: str


class Adapter(Protocol):
    name: str

    def detect(self, lines: Sequence[LogLine]) -> bool: ...

    def rules(self) -> Sequence[Rule]: ...

    def pairs(self) -> Sequence[Pair]: ...

    def completion_kinds(self) -> Collection[str]: ...

    def metadata(
        self, events: Sequence[Event], lines: Sequence[LogLine]
    ) -> dict[str, str | None]: ...


class BaseAdapter:
    """Base implementation for adapters with no optional capabilities."""

    def pairs(self) -> Sequence[Pair]:
        return ()

    def completion_kinds(self) -> Collection[str]:
        return ()

    def metadata(
        self, events: Sequence[Event], lines: Sequence[LogLine]
    ) -> dict[str, str | None]:
        _ = (events, lines)
        return {}
