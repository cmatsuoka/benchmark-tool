"""Logging suggestions."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from benchmark.models import Confidence, Event, Interval, LogSuggestion, Report

STARTUP_SECONDS = 1.0
_DEFAULT_LIBRARY = "craft-application"


def _dur(interval: Interval) -> float:
    return interval.duration_seconds or 0.0


def _fmt(value: float) -> str:
    return f"{value:.3f} s"


def build_suggestions(
    report: Report, events: Sequence[Event] = ()
) -> list[LogSuggestion]:
    """Say which log messages would make estimated measurements exact."""
    intervals = [i for i in report.intervals if i.end is not None]
    library_by_line = {
        line: event.library for event in events if event.library for line in event.lines
    }

    def library(group: Sequence[Interval], default: str = _DEFAULT_LIBRARY) -> str:
        for interval in group:
            found = library_by_line.get(interval.lines[0]) if interval.lines else None
            if found:
                return found
        return default

    def inferred(match: Callable[[Interval], bool]) -> list[Interval]:
        return [
            i for i in intervals if match(i) and i.end_confidence is Confidence.INFERRED
        ]

    found: list[LogSuggestion] = []

    def add(
        id_: str,
        title: str,
        lib: str,
        example: str,
        reason: str,
        group: Sequence[Interval],
    ) -> None:
        found.append(
            LogSuggestion(
                id_,
                title,
                lib,
                example,
                reason,
                round(sum(_dur(i) for i in group), 3),
                tuple(i.id for i in group),
            )
        )

    def describe(group: Sequence[Interval], noun: str) -> str:
        total = _fmt(sum(_dur(i) for i in group))
        plural = len(group) != 1
        return (
            f"{len(group)} {noun}{'s' if plural else ''} ({total}) "
            f"{'have' if plural else 'has'} estimated end times."
        )

    steps = inferred(lambda i: i.category == "part.step")
    if steps:
        names = list(dict.fromkeys(i.step for i in steps if i.step))
        example = "; ".join(
            f"{name.capitalize()} {{part}} finished in {{seconds}}s" for name in names
        )
        add(
            "step-end",
            "Log when each lifecycle step finishes",
            library(steps, "craft-parts"),
            example or "{Step} {part} finished in {seconds}s",
            describe(steps, "lifecycle step"),
            steps,
        )

    downloads = inferred(lambda i: i.category.startswith("download."))
    if downloads:
        add(
            "download-end",
            "Log when each download finishes",
            library(downloads),
            "Downloaded {name} in {seconds}s",
            describe(downloads, "download"),
            downloads,
        )

    installs = inferred(
        lambda i: i.category.startswith("env.") and "install" in i.category
    )
    environment = inferred(
        lambda i: i.category.startswith("env.") and "install" not in i.category
    )
    if environment:
        add(
            "environment-end",
            "Log when the build environment is ready",
            library(environment),
            "Finished preparing the build environment in {seconds}s",
            describe(environment, "environment phase"),
            environment,
        )
    if installs:
        add(
            "package-install-end",
            "Log when package installation finishes",
            library(installs),
            "Installed build dependencies in {seconds}s",
            describe(installs, "package installation"),
            installs,
        )

    finalize = inferred(lambda i: i.category.startswith("finalize."))
    if finalize:
        add(
            "finalize-markers",
            "Log when each finalization phase finishes",
            library(finalize),
            "Finished {name} in {seconds}s",
            describe(finalize, "finalization phase"),
            finalize,
        )

    managed = next((i for i in intervals if i.category == "managed"), None)
    if managed is not None and not any(e.kind == "app.end" for e in events):
        tool = report.run.get("tool") or "{tool}"
        add(
            "run-end",
            "Log when the application finishes",
            library([managed]),
            f"{tool} finished: {{status}} in {{seconds}}s",
            f"The build ends without an end marker ({_fmt(_dur(managed))}).",
            [managed],
        )

    teardown = [
        i
        for i in intervals
        if i.category == "container.teardown"
        and i.end_confidence is Confidence.LOWER_BOUND
    ]
    if teardown:
        add(
            "teardown-end",
            "Log when the container has stopped",
            "craft-providers",
            "Container stopped in {seconds}s",
            f"Teardown ({_fmt(_dur(teardown[0]))}) only has a lower bound.",
            teardown,
        )

    startup = [
        i
        for i in intervals
        if i.category == "host.unattributed"
        and i.name == "managed startup"
        and _dur(i) > STARTUP_SECONDS
    ]
    if startup:
        add(
            "managed-startup",
            "Log earlier in the managed instance",
            _DEFAULT_LIBRARY,
            "Log managed execution and the tool's first message as early as possible",
            f"{_fmt(_dur(startup[0]))} pass between the host wait and the first "
            "managed message.",
            startup,
        )

    codes = report.diagnostics.codes
    if "managed-log-missing" in codes:
        add(
            "missing-managed-log",
            "Retrieve the managed build log also when the build fails",
            _DEFAULT_LIBRARY,
            "Retrieve and append the managed log also when the build fails",
            "The managed build log was not retrieved.",
            [],
        )
    if "no-step-markers" in codes:
        add(
            "no-step-markers",
            "Log lifecycle steps with part and step",
            "craft-parts",
            "Starting {step} {part} / Finished {step} {part}",
            "No lifecycle step markers were found.",
            [],
        )

    if len(found) >= 2:
        add(
            "structured-timing",
            "Use one machine-readable timing format",
            _DEFAULT_LIBRARY,
            "timing: event=step.end part=<part> step=<step> elapsed=<seconds>",
            f"{len(found)} other suggestions would be covered by one shared format.",
            [],
        )

    return sorted(found, key=lambda s: -s.seconds_affected)
