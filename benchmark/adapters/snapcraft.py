"""Snapcraft log adapter."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from typing import Any

from benchmark.adapters.base import BaseAdapter, Extractor, Pair, Rule
from benchmark.models import Clock, Event, LogLine


def _name(match: re.Match[str], _line: LogLine) -> dict[str, Any]:
    return {"name": match.groupdict().get("name")}


def _legacy_fallback(_match: re.Match[str], _line: LogLine) -> dict[str, Any]:
    return {"attrs": {"code_path": "legacy-fallback"}}


def _base(match: re.Match[str], _line: LogLine) -> dict[str, Any]:
    return {"attrs": {"base": match.group("base")}}


def _rule(
    kind: str,
    pattern: str,
    *,
    clock: Clock | None = None,
    extract: Extractor | None = None,
) -> Rule:
    return Rule(
        kind,
        re.compile(pattern),
        clock=clock,
        extract=extract,
        library="snapcraft",
    )


class SnapcraftAdapter(BaseAdapter):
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

    def metadata(
        self, events: Sequence[Event], lines: Sequence[LogLine]
    ) -> dict[str, str | None]:
        _ = lines
        if any(event.kind == "app.legacy_fallback" for event in events):
            return {"code_path": "legacy-fallback"}
        return {}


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
    _rule(
        "app.base",
        r"^Converted name '.*-(?P<base>core\d+)' to instance name",
        clock=Clock.OUTER,
        extract=_base,
    ),
)
