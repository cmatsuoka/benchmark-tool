"""Benchmark findings."""

from __future__ import annotations

from collections.abc import Sequence

from benchmark.models import Event, Finding, Interval, Report

SLOW_DOWNLOAD_SHARE = 0.30
SLOW_DOWNLOAD_SECONDS = 2.0
FINALIZE_SHARE = 0.20
FINALIZE_SECONDS = 5.0
TEARDOWN_SECONDS = 10.0


def _fmt(value: float) -> str:
    return f"{value:.3f} s"


def _dur(interval: Interval) -> float:
    return interval.duration_seconds or 0.0


def _finding(
    id_: str,
    title: str,
    severity: str,
    detail: str,
    intervals: Sequence[Interval],
    extra_lines: Sequence[int] = (),
) -> Finding:
    lines = sorted({i.lines[0] for i in intervals if i.lines} | set(extra_lines))
    return Finding(id_, title, severity, detail, [i.id for i in intervals], lines)


def _step_of(interval: Interval, by_id: dict[str, Interval]) -> Interval | None:
    current = by_id.get(interval.parent_id) if interval.parent_id else None
    while current is not None:
        if current.category == "part.step":
            return current
        current = by_id.get(current.parent_id) if current.parent_id else None
    return None


def build_findings(report: Report, events: Sequence[Event] = ()) -> list[Finding]:
    """Apply the finding rules; events supply reuse and failure information."""
    intervals = [i for i in report.intervals if i.end is not None]
    by_id = {i.id: i for i in intervals}
    findings: list[Finding] = []

    # setup-dominates
    container = [
        i for i in intervals if i.category in ("container.create", "container.setup")
    ]
    environment = [
        i
        for i in intervals
        if i.category.startswith("env.")
        and not (
            i.parent_id in by_id and by_id[i.parent_id].category.startswith("env.")
        )
    ]
    steps = [i for i in intervals if i.category == "part.step"]
    setup_total = sum(_dur(i) for i in container + environment)
    steps_total = sum(_dur(i) for i in steps)
    if steps and setup_total > steps_total:
        parts = []
        if environment:
            parts.append(f"environment {_fmt(sum(_dur(i) for i in environment))}")
        if container:
            parts.append(f"container {_fmt(sum(_dur(i) for i in container))}")
        findings.append(
            _finding(
                "setup-dominates",
                "Setup takes longer than the lifecycle",
                "candidate",
                f"{' + '.join(parts)} = {_fmt(setup_total)}; "
                f"lifecycle steps {_fmt(steps_total)}.",
                container + environment + steps,
            )
        )

    # slow-download
    for interval in intervals:
        if not interval.category.startswith("download."):
            continue
        step = _step_of(interval, by_id)
        if step is None or not _dur(step):
            continue
        share = _dur(interval) / _dur(step)
        if share > SLOW_DOWNLOAD_SHARE and _dur(interval) > SLOW_DOWNLOAD_SECONDS:
            pct = round(share * 100)
            findings.append(
                _finding(
                    "slow-download",
                    f"Download of {interval.name} takes {pct}% of {step.step}",
                    "candidate",
                    f"{interval.name} {_fmt(_dur(interval))} of {step.step} "
                    f"({step.part}) {_fmt(_dur(step))}.",
                    [interval, step],
                )
            )

    # later-step-slow
    builds = {i.part: i for i in steps if i.step == "build"}
    for step in steps:
        build = builds.get(step.part)
        if (
            build is not None
            and step.step != "build"
            and step.start > build.start
            and _dur(step) > _dur(build)
        ):
            findings.append(
                _finding(
                    "later-step-slow",
                    f"{step.step} of {step.part} is slower than its build",
                    "candidate",
                    f"{step.step} {_fmt(_dur(step))} versus build {_fmt(_dur(build))}.",
                    [step, build],
                )
            )

    # finalize-heavy
    managed = next((i for i in intervals if i.category == "managed"), None)
    finalize = next((i for i in intervals if i.category == "finalize"), None)
    if (
        managed is not None
        and finalize is not None
        and _dur(finalize) > FINALIZE_SECONDS
        and _dur(finalize) > FINALIZE_SHARE * _dur(managed)
    ):
        findings.append(
            _finding(
                "finalize-heavy",
                "Finalization takes a large share of the build",
                "candidate",
                f"finalize {_fmt(_dur(finalize))} of managed {_fmt(_dur(managed))}.",
                [finalize, managed],
            )
        )

    # cold-container
    create = next((i for i in intervals if i.category == "container.create"), None)
    reused = any(
        e.kind.startswith("container.") and e.attrs.get("cache") == "hit"
        for e in events
    )
    if create is not None and not reused:
        findings.append(
            _finding(
                "cold-container",
                "Build container was not reused",
                "info",
                f"container create {_fmt(_dur(create))}; no reuse marker found.",
                [create],
            )
        )

    # teardown-slow
    teardown = next((i for i in intervals if i.category == "container.teardown"), None)
    if teardown is not None and _dur(teardown) > TEARDOWN_SECONDS:
        findings.append(
            _finding(
                "teardown-slow",
                "Container teardown is slow",
                "info",
                f"teardown {_fmt(_dur(teardown))} (at least; the log ends there).",
                [teardown],
            )
        )

    # build-failed
    if report.status == "failed":
        failure = next((e for e in events if e.kind == "app.failed"), None)
        message = (
            str(failure.attrs.get("message", "")).split("\n")[0] if failure else ""
        )
        detail = f"{message} (line {failure.lines[0]})" if failure else "Build failed."
        findings.append(
            Finding(
                "build-failed",
                "The build failed",
                "info",
                detail,
                [],
                list(failure.lines[:1]) if failure else [],
            )
        )

    def key(finding: Finding) -> tuple[int, float]:
        longest = max(
            (_dur(by_id[i]) for i in finding.interval_ids if i in by_id), default=0.0
        )
        return (finding.severity != "candidate", -longest)

    return sorted(findings, key=key)
