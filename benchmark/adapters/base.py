"""Interfaces and data declarations for log adapters."""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from benchmark.models import Clock, LogLine

Extractor = Callable[[re.Match[str], LogLine], dict[str, Any]]


@dataclass(frozen=True, slots=True)
class Rule:
    kind: str
    pattern: re.Pattern[str]
    clock: Clock | None = None
    extract: Extractor | None = None
    subprocess_output: bool = False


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
