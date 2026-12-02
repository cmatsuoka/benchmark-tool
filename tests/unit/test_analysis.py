from datetime import datetime
from pathlib import Path

import pytest

from benchmark import analyze
from benchmark.adapters.generic import GenericAdapter
from benchmark.coverage import determine_status
from benchmark.models import Clock, Diagnostics, Event


@pytest.fixture
def report(sample_log_path: Path):
    return analyze(sample_log_path)


def test_sample_findings(report) -> None:
    ids = {f.id for f in report.findings}
    assert {"setup-dominates", "slow-download"} <= ids
    assert not ids & {
        "build-failed",
        "later-step-slow",
        "finalize-heavy",
        "teardown-slow",
    }
    setup = next(f for f in report.findings if f.id == "setup-dominates")
    assert setup.detail == (
        "environment 17.996 s + container 16.670 s = 34.666 s; "
        "lifecycle steps 21.284 s."
    )
    hello = next(f for f in report.findings if "hello" in f.title)
    assert hello.title == "Download of hello takes 39% of pull"
    assert [f.severity for f in report.findings] == sorted(
        (f.severity for f in report.findings), key=lambda s: s != "candidate"
    )


def test_standalone_managed_log_is_analyzed() -> None:
    report = analyze(Path(__file__).parents[2] / "maas.log")

    assert any(interval.category == "part.step" for interval in report.intervals)
    assert report.downloads
    assert report.findings


def test_sample_suggestions(report) -> None:
    by_id = {s.id: s for s in report.log_suggestions}
    assert {
        "step-end",
        "download-end",
        "environment-end",
        "package-install-end",
        "finalize-markers",
        "run-end",
        "teardown-end",
        "managed-startup",
        "structured-timing",
    } == set(by_id)
    assert by_id["step-end"].seconds_affected == 21.284
    assert by_id["download-end"].seconds_affected == 11.818
    assert by_id["finalize-markers"].seconds_affected == 0.411
    assert by_id["teardown-end"].seconds_affected == 4.183
    assert by_id["managed-startup"].seconds_affected == 1.683
    amounts = [s.seconds_affected for s in report.log_suggestions]
    assert amounts == sorted(amounts, reverse=True)


def test_sample_coverage(report) -> None:
    assert report.coverage["build_seconds"] == 40.031
    assert report.coverage["explicit_ratio"] < 0.5
    assert report.coverage["unattributed_seconds"] == pytest.approx(2.082, abs=0.01)
    assert report.status == "success"


def _event(kind: str) -> Event:
    return Event(kind, datetime(2026, 1, 1), Clock.OUTER, (1,))


def test_status_priority() -> None:
    adapters = [GenericAdapter()]
    assert determine_status([], adapters, Diagnostics()) == "unknown"
    assert determine_status([_event("step.start")], adapters, Diagnostics()) == (
        "incomplete"
    )
    done = [_event("step.start"), _event("finalize.packed")]
    assert determine_status(done, adapters, Diagnostics()) == "success"
    assert (
        determine_status([*done, _event("app.failed")], adapters, Diagnostics())
        == "failed"
    )
