import json
import random
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from benchmark import analyze
from benchmark.models import Report
from benchmark.render.json_report import to_json
from benchmark.render.markdown_report import to_markdown

SCHEMA = json.loads(
    (Path(__file__).parents[2] / "schema" / "report-v1.schema.json").read_text()
)
BOUNDARY_LINES = [
    29, 40, 64, 115, 116, 164, 168, 188, 531, 549, 608, 610, 615, 616, 1336,
    1344, 1872, 1874,
]  # fmt: skip


def _check(path: Path) -> Report:
    report = analyze(path)
    assert isinstance(report, Report)
    Draft202012Validator(SCHEMA).validate(json.loads(to_json(report)))
    assert isinstance(to_markdown(report), str)
    by_id = {i.id: i for i in report.intervals}
    for interval in report.intervals:
        duration = interval.duration_seconds
        assert duration is None or duration >= 0
        parent = by_id.get(interval.parent_id or "")
        if (
            parent is not None
            and parent.clock == interval.clock
            and parent.duration_seconds is not None
            and duration is not None
        ):
            assert duration <= parent.duration_seconds + 0.01
    return report


def _write(tmp_path: Path, lines: list[str], name: str = "x.log") -> Path:
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _sample_lines(sample_log_path: Path) -> list[str]:
    return sample_log_path.read_text(encoding="utf-8").splitlines()


def test_empty_file(tmp_path: Path) -> None:
    report = _check(_write(tmp_path, []))
    assert report.status == "unknown"
    assert "No timestamped lines found." in report.diagnostics.warnings
    assert report.intervals == []


def test_empty_zero_byte_file(tmp_path: Path) -> None:
    path = tmp_path / "e.log"
    path.write_bytes(b"")
    assert _check(path).status == "unknown"


def test_random_bytes(tmp_path: Path) -> None:
    path = tmp_path / "r.log"
    path.write_bytes(random.Random(0).randbytes(4096))
    assert _check(path).status == "unknown"


@pytest.mark.parametrize("count", [*range(1, 1879, 25), 1878])
def test_truncated_sample(sample_log_path: Path, tmp_path: Path, count: int) -> None:
    lines = _sample_lines(sample_log_path)[:count]
    report = _check(_write(tmp_path, lines))
    if count < 1874:
        assert report.status in ("incomplete", "unknown")
    else:
        assert report.status == "success"


@pytest.mark.parametrize("number", BOUNDARY_LINES)
def test_sample_with_boundary_line_removed(
    sample_log_path: Path, tmp_path: Path, number: int
) -> None:
    baseline = analyze(sample_log_path)
    lines = _sample_lines(sample_log_path)
    del lines[number - 1]
    report = _check(_write(tmp_path, lines))
    changed = (
        len(report.intervals) != len(baseline.intervals)
        or report.missing_markers != baseline.missing_markers
        or report.diagnostics.warnings != baseline.diagnostics.warnings
        or [(i.start, i.end) for i in report.intervals]
        != [(i.start, i.end) for i in baseline.intervals]
    )
    assert changed


@pytest.mark.parametrize("number", [547, 617, 1325, 1333])
def test_redundant_boundary_line_removal_changes_no_durations(
    sample_log_path: Path, tmp_path: Path, number: int
) -> None:
    baseline = analyze(sample_log_path)
    lines = _sample_lines(sample_log_path)
    del lines[number - 1]
    report = _check(_write(tmp_path, lines))
    assert [(i.name, i.duration_seconds) for i in report.intervals] == [
        (i.name, i.duration_seconds) for i in baseline.intervals
    ]


def test_managed_lines_removed(sample_log_path: Path, tmp_path: Path) -> None:
    lines = _sample_lines(sample_log_path)
    report = _check(_write(tmp_path, lines[:119] + lines[1874:]))
    assert "managed-log-missing" in report.diagnostics.codes
    assert not any(i.category == "managed" for i in report.intervals)
    assert any(i.category == "host.wait" for i in report.intervals)
    assert any(s.id == "missing-managed-log" for s in report.log_suggestions)


def test_managed_only_log_is_single_clock(
    sample_log_path: Path, tmp_path: Path
) -> None:
    lines = _sample_lines(sample_log_path)[119:1874]
    # Drop the host retrieval timestamp, as destructive mode would not log it.
    stripped = [line.split(" :: ", 1)[1] for line in lines if " :: " in line]
    report = _check(_write(tmp_path, stripped))
    steps = {
        i.step: i.duration_seconds
        for i in report.intervals
        if i.category == "part.step"
    }
    assert steps == {"pull": 14.251, "build": 6.867, "stage": 0.1, "prime": 0.066}
    assert {i.clock.value for i in report.intervals} == {"outer"}


def test_failure_ends_build_step(sample_log_path: Path, tmp_path: Path) -> None:
    lines = _sample_lines(sample_log_path)
    retrieval, event_time = (
        lines[899].split(" :: ")[0],
        lines[899].split(" :: ")[1][:23],
    )
    lines.insert(900, f"{retrieval} :: {event_time} Error: something failed")
    report = _check(_write(tmp_path, lines))
    assert report.status == "failed"
    build = next(
        i for i in report.intervals if i.category == "part.step" and i.step == "build"
    )
    assert build.lines[-1] == 901
    assert any(f.id == "build-failed" for f in report.findings)


def test_timestamp_variants(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [
            "2026-01-01T10:00:00,5 Starting charmcraft, version 3.0",
            "2026-01-01T10:00:01 Pulling p",
            "2026-01-01 10:00:03,250 Building p",
        ],
    )
    report = _check(path)
    assert any("no milliseconds" in w for w in report.diagnostics.warnings)
    assert report.diagnostics.total_lines == 3
    pull = next(i for i in report.intervals if i.step == "pull")
    assert pull.duration_seconds == 2.25


def test_timing_lines_give_explicit_step_ends(tmp_path: Path) -> None:
    lines = [
        "2026-01-01 10:00:00.000 Starting mycraft, version 1",
        "2026-01-01 10:00:01.000 Pulling p",
        "2026-01-01 10:00:02.000 timing: event=step.end part=p step=pull elapsed=1.0",
        "2026-01-01 10:00:03.000 Building p",
        "2026-01-01 10:00:04.000 timing: event=step.end part=p step=build elapsed=1.0",
    ]
    report = _check(_write(tmp_path, lines))
    steps = [i for i in report.intervals if i.category == "part.step"]
    assert [i.end_confidence.value for i in steps] == ["explicit", "explicit"]
    assert not any(s.id == "step-end" for s in report.log_suggestions)
    assert not any(m.kind == "step.end" for m in report.missing_markers)
