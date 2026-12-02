"""Log reading utilities."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from benchmark.models import Clock, Diagnostics, LogLine
from benchmark.redact import redact

TS = r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d{1,6})?)"
NO_FRACTION_WARNING = (
    "Some timestamps have no milliseconds; durations are less precise."
)


def _parse_timestamp(value: str) -> datetime:
    value = value.replace("T", " ").replace(",", ".")
    if "." in value:
        head, fraction = value.split(".")
        return datetime.strptime(f"{head}.{fraction.ljust(6, '0')}", _FORMAT)
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


_FORMAT = "%Y-%m-%d %H:%M:%S.%f"
LINE_RE = re.compile(rf"^{TS} (?P<rest>.*)$")
NESTED_RE = re.compile(rf"^:: {TS} (?P<rest>.*)$")


def parse_line(number: int, raw: str) -> LogLine | None:
    """Parse one physical log line, or return ``None`` if it has no timestamp."""
    match = LINE_RE.match(raw)
    if match is None:
        # Some craft providers write the managed log with only its ``::``
        # prefix.  It is still a managed-clock line, not a continuation of
        # the host line that preceded it.
        nested = NESTED_RE.match(raw)
        if nested is None:
            return None
        try:
            timestamp = _parse_timestamp(nested.group(1))
        except ValueError:
            return None
        return LogLine(
            number=number,
            raw=raw,
            timestamps=(timestamp,),
            clock=Clock.MANAGED,
            time=timestamp,
            message=nested.group("rest"),
            is_subprocess_output=False,
            continuation_of=None,
        )

    timestamp_strings = [match.group(1)]
    rest = match.group("rest")
    while True:
        nested = NESTED_RE.match(rest)
        if nested is None:
            break
        timestamp_strings.append(nested.group(1))
        rest = nested.group("rest")

    is_subprocess_output = False
    if rest.startswith(":: "):
        is_subprocess_output = True
        rest = rest[3:]
    elif rest == "::":
        is_subprocess_output = True
        rest = ""

    try:
        timestamps = tuple(_parse_timestamp(value) for value in timestamp_strings)
    except ValueError:
        return None
    clock = Clock.OUTER if len(timestamps) == 1 else Clock.MANAGED
    return LogLine(
        number=number,
        raw=raw,
        timestamps=timestamps,
        clock=clock,
        time=timestamps[-1],
        message=rest,
        is_subprocess_output=is_subprocess_output,
        continuation_of=None,
    )


def _lacks_fraction(raw: str) -> bool:
    match = LINE_RE.match(raw)
    return match is not None and not re.search(r"[.,]", match.group(1))


def _has_odd_quotes(message: str) -> bool:
    return message.count("'") % 2 == 1


def _is_continuation(previous: LogLine, current: LogLine) -> bool:
    if previous.clock != current.clock:
        return False
    if current.is_subprocess_output:
        return False
    if _has_odd_quotes(previous.message) and _has_odd_quotes(current.message):
        return True
    return current.message.startswith(" ")


def _merge_continuations(
    lines: list[LogLine], diagnostics: Diagnostics
) -> list[LogLine]:
    merged: list[LogLine] = []
    for line in lines:
        if merged and _is_continuation(merged[-1], line):
            previous = merged[-1]
            merged[-1] = replace(
                previous,
                message=f"{previous.message}\n{line.message}",
                continuation_of=line.number,
            )
            diagnostics.merged_continuation_lines += 1
        else:
            merged.append(line)
    return merged


def read_log(
    path: Path,
    *,
    redact_paths: bool = True,
    home: str | None = None,
    hostname: str | None = None,
) -> tuple[list[LogLine], Diagnostics]:
    """Read a log file into parsed lines and diagnostics."""
    diagnostics = Diagnostics()
    lines: list[LogLine] = []
    total_lines = 0

    with path.open(encoding="utf-8", errors="replace") as stream:
        for number, raw_line in enumerate(stream, start=1):
            total_lines = number
            raw = redact(
                raw_line.rstrip("\r\n"),
                redact_paths=redact_paths,
                home=home,
                hostname=hostname,
            )
            line = parse_line(number, raw)
            if (
                line is not None
                and NO_FRACTION_WARNING not in diagnostics.warnings
                and _lacks_fraction(raw)
            ):
                diagnostics.warnings.append(NO_FRACTION_WARNING)
            if line is None:
                diagnostics.untimestamped_lines += 1
                if lines:
                    lines[-1] = replace(
                        lines[-1], message=f"{lines[-1].message}\n{raw}"
                    )
                continue
            lines.append(line)

    diagnostics.total_lines = total_lines
    return _merge_continuations(lines, diagnostics), diagnostics
