from datetime import datetime
from pathlib import Path

from benchmark.models import Clock
from benchmark.reader import parse_line, read_log


def _physical_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def test_parse_outer_line(sample_log_path: Path) -> None:
    raw = _physical_lines(sample_log_path)[28]

    line = parse_line(29, raw)

    assert line is not None
    assert len(line.timestamps) == 1
    assert line.clock is Clock.OUTER
    assert line.time == datetime(2026, 12, 2, 9, 16, 51, 686000)
    assert line.message == "Checking build provider availability"
    assert line.is_subprocess_output is False


def test_parse_managed_line(sample_log_path: Path) -> None:
    raw = _physical_lines(sample_log_path)[163]

    line = parse_line(164, raw)

    assert line is not None
    assert len(line.timestamps) == 2
    assert line.clock is Clock.MANAGED
    assert line.time == datetime(2026, 12, 2, 9, 17, 10, 279000)
    assert line.message == "Installing build-packages"
    assert line.is_subprocess_output is False


def test_parse_standalone_managed_line() -> None:
    line = parse_line(
        251,
        ":: 2026-12-02 14:36:50.229 Starting snapcraft, version 9.2.1",
    )

    assert line is not None
    assert line.timestamps == (datetime(2026, 12, 2, 14, 36, 50, 229000),)
    assert line.clock is Clock.MANAGED
    assert line.time == datetime(2026, 12, 2, 14, 36, 50, 229000)
    assert line.message == "Starting snapcraft, version 9.2.1"
    assert line.is_subprocess_output is False


def test_parse_subprocess_output(sample_log_path: Path) -> None:
    raw = _physical_lines(sample_log_path)[185]

    line = parse_line(186, raw)

    assert line is not None
    assert len(line.timestamps) == 2
    assert line.clock is Clock.MANAGED
    assert line.time == datetime(2026, 12, 2, 9, 17, 12, 460000)
    assert line.message == "Fetched 27.4 MB in 2s (12.9 MB/s)"
    assert line.is_subprocess_output is True


def test_parse_untimestamped_line_returns_none() -> None:
    assert parse_line(1, "hello world") is None


def test_read_log_merges_quoted_continuation(sample_log_path: Path) -> None:
    lines, _ = read_log(sample_log_path)
    by_number = {line.number: line for line in lines}

    assert 61 not in by_number
    assert by_number[60].message == (
        "Executing on host: lxc --project snapcraft config set "
        "local:snapcraft-mpg123-cm-on-amd64-for-amd64-4194529 raw.idmap "
        "'uid 1000 0\ngid 1000 0'"
    )
    assert by_number[60].continuation_of == 61


def test_read_log_merges_indented_continuation(sample_log_path: Path) -> None:
    lines, _ = read_log(sample_log_path)
    by_number = {line.number: line for line in lines}

    assert 1328 not in by_number
    assert by_number[1327].message.endswith("prefix=\n to prefix=/root/stage")
    assert by_number[1327].continuation_of == 1328


def test_read_log_keeps_unclosed_quote_separate(sample_log_path: Path) -> None:
    lines, _ = read_log(sample_log_path)
    by_number = {line.number: line for line in lines}

    assert by_number[5].message == "Loading project file 'snap/snapcraft.yaml"
    assert by_number[6].message == "Setting up BuildPlan"


def test_read_log_reports_total_and_merged_lines(sample_log_path: Path) -> None:
    _, diagnostics = read_log(sample_log_path)

    assert diagnostics.total_lines == 1879
    assert diagnostics.merged_continuation_lines >= 4


def test_fixture_does_not_contain_personal_home_path(sample_log_path: Path) -> None:
    fixture = sample_log_path.read_text(encoding="utf-8")

    assert "/home/claudio" not in fixture
    assert "/home/<user>/" in fixture
