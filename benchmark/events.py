"""Event extraction utilities."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from benchmark.adapters.base import Adapter, Rule
from benchmark.adapters.generic import GenericAdapter
from benchmark.adapters.rockcraft import RockcraftAdapter
from benchmark.adapters.snapcraft import SnapcraftAdapter
from benchmark.models import Clock, Diagnostics, Event, LogLine

ADAPTERS: list[Adapter] = [SnapcraftAdapter(), RockcraftAdapter()]

_START = re.compile(r"^Starting (?P<tool>[\w-]+), version")


def _detected_tool(lines: Sequence[LogLine]) -> str:
    for line in lines:
        match = _START.match(line.message)
        if match is not None:
            return match.group("tool")
    return "unknown"


def select_adapters(
    lines: Sequence[LogLine],
    tool: str,
    diagnostics: Diagnostics | None = None,
) -> list[Adapter]:
    """Choose the tool adapter (if any) plus the generic adapter."""
    generic = GenericAdapter()
    if tool == "auto":
        for adapter in ADAPTERS:
            if adapter.detect(lines):
                return [adapter, generic]
    else:
        for adapter in ADAPTERS:
            if adapter.name == tool:
                return [adapter, generic]

    if diagnostics is not None:
        diagnostics.warnings.append(
            f"No adapter for tool '{_detected_tool(lines)}'; using generic rules only."
        )
    return [generic]


def extract_events(
    lines: Sequence[LogLine], adapters: Sequence[Adapter], diagnostics: Diagnostics
) -> list[Event]:
    rules: list[Rule] = [rule for adapter in adapters for rule in adapter.rules()]
    events: list[Event] = []
    unmatched: Counter[str] = Counter()
    for line in lines:
        for rule in rules:
            if rule.clock is not None and line.clock != rule.clock:
                continue
            if line.is_subprocess_output != rule.subprocess_output:
                continue
            match = rule.pattern.search(line.message)
            if match is None:
                continue
            fields = rule.extract(match, line) if rule.extract else {}
            if fields.pop("skip", False):
                break
            events.append(
                Event(
                    kind=fields.pop("kind", rule.kind),
                    time=line.time,
                    clock=line.clock,
                    lines=(line.number,),
                    part=fields.pop("part", None),
                    step=fields.pop("step", None),
                    name=fields.pop("name", None),
                    attrs=fields.pop("attrs", fields),
                    library=rule.library,
                )
            )
            break
        else:
            if not line.is_subprocess_output:
                diagnostics.unmatched_lines += 1
                unmatched[re.sub(r"\d", "#", line.message[:60])] += 1
    diagnostics.top_unmatched = unmatched.most_common(20)
    merged: list[Event] = []
    for event in events:
        if (
            merged
            and event.kind == merged[-1].kind == "step.start"
            and event.part == merged[-1].part
            and event.step == merged[-1].step
            and event.clock == merged[-1].clock
            and abs((event.time - merged[-1].time).total_seconds()) <= 0.050
        ):
            previous = merged[-1]
            merged[-1] = Event(
                kind=previous.kind,
                time=previous.time,
                clock=previous.clock,
                lines=previous.lines + event.lines,
                part=previous.part,
                step=previous.step,
                name=previous.name,
                attrs=previous.attrs,
                library=previous.library,
            )
        else:
            merged.append(event)
    return sorted(
        merged,
        key=lambda event: (
            event.clock != Clock.OUTER,
            event.time,
            event.lines[0],
        ),
    )
