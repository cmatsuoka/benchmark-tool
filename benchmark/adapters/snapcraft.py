"""Snapcraft log adapter."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from typing import Any

from benchmark.adapters.base import Extractor, Pair, Rule
from benchmark.models import LogLine


def _name(match: re.Match[str], _line: LogLine) -> dict[str, Any]:
    return {"name": match.groupdict().get("name")}


def _legacy_fallback(_match: re.Match[str], _line: LogLine) -> dict[str, Any]:
    return {"attrs": {"code_path": "legacy-fallback"}}


def _rule(kind: str, pattern: str, *, extract: Extractor | None = None) -> Rule:
    return Rule(kind, re.compile(pattern), extract=extract)


class SnapcraftAdapter:
    name = "snapcraft"

    def detect(self, lines: Sequence[LogLine]) -> bool:
        return any(
            line.message.startswith("Starting snapcraft, version") for line in lines
        )

    def rules(self) -> Sequence[Rule]:
        return _RULES

    def pairs(self) -> Sequence[Pair]:
        return []

    def completion_kinds(self) -> Collection[str]:
        return {"finalize.packed"}


_RULES: tuple[Rule, ...] = (
    _rule(
        "app.legacy_fallback",
        r"^Falling back from craft-application to snapcraft",
        extract=_legacy_fallback,
    ),
    _rule("finalize.metadata", r"^Extracting and updating metadata"),
    _rule("finalize.linters", r"^Running linters\.\.\."),
    _rule("finalize.linter", r"^Running linter: (?P<name>\S+)", extract=_name),
    _rule("finalize.pack", r"^Creating snap package\.\.\."),
    _rule(
        "finalize.packed",
        r"^Created snap package (?P<name>\S+)",
        extract=_name,
    ),
)
