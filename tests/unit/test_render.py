import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from benchmark import analyze
from benchmark.cli import main
from benchmark.redact import SECRET_PATTERNS
from benchmark.render.json_report import to_json
from benchmark.render.markdown_report import NOT_AVAILABLE, to_markdown
from benchmark.render.svg_charts import categories, scatter, timeline

FIXTURES = Path(__file__).parent.parent / "fixtures"
SCHEMA = json.loads(
    (Path(__file__).parents[2] / "schema" / "report-v1.schema.json").read_text()
)

ROCKCRAFT_LOG = """\
2026-01-01 10:00:00.000 Starting rockcraft, version 1.0
2026-01-01 10:00:01.000 Pulling my-part
2026-01-01 10:00:05.000 Building my-part
2026-01-01 10:00:09.000 Retrieving base ubuntu@22.04 for amd64
2026-01-01 10:00:10.000 Retrieved base ubuntu@22.04 for amd64
2026-01-01 10:00:11.000 Exporting to OCI archive
2026-01-01 10:00:12.000 Exported to OCI archive 'a.rock'
"""
UNKNOWN_LOG = """\
2026-01-01 10:00:00.000 Starting charmcraft, version 3.0
2026-01-01 10:00:01.000 Pulling my-part
2026-01-01 10:00:05.000 Building my-part
2026-01-01 10:00:09.000 something else
"""

SNAPCRAFT_ONLY = (
    "snapcraft",
    "core22",
    "stage snap",
    "build snaps",
    "build packages",
    "apt update",
    "legacy-fallback",
)


def _golden(path: Path, text: str, update: bool) -> None:
    if update:
        path.write_text(text, encoding="utf-8")
    assert path.read_text(encoding="utf-8") == text


def test_sample_json_validates_and_is_deterministic(sample_log_path: Path) -> None:
    first = to_json(analyze(sample_log_path))
    assert first == to_json(analyze(sample_log_path))
    Draft202012Validator(SCHEMA).validate(json.loads(first))
    assert first.endswith("}\n")
    data = json.loads(first)
    assert data["input"]["path"] == sample_log_path.name
    assert data["schema_version"] == 1
    assert data["run"]["target"] == "amd64"


def test_json_contains_no_secrets(sample_log_path: Path) -> None:
    text = to_json(analyze(sample_log_path))
    for pattern, _ in SECRET_PATTERNS:
        assert pattern.search(text) is None


def test_sample_golden_files(sample_log_path: Path, update_golden: bool) -> None:
    report = analyze(sample_log_path)
    _golden(FIXTURES / "snapcraft-lxd-core22.json", to_json(report), update_golden)
    _golden(FIXTURES / "snapcraft-lxd-core22.md", to_markdown(report), update_golden)


def test_markdown_sections_in_order(sample_log_path: Path) -> None:
    text = to_markdown(analyze(sample_log_path), ["a.svg"])
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## Summary",
        "## Run",
        "## Timeline",
        "## Parts",
        "## Downloads",
        "## Findings",
        "## Coverage",
        "## Logging suggestions",
        "## Diagnostics",
        "## Limitations",
        "## Charts",
    ]
    assert "![a.svg](a.svg)" in text
    assert "≥63.150" in text


@pytest.mark.parametrize(
    ("content", "tool"), [(ROCKCRAFT_LOG, "rockcraft"), (UNKNOWN_LOG, "charmcraft")]
)
def test_other_tools_render_without_snapcraft_labels(
    tmp_path: Path, content: str, tool: str
) -> None:
    log = tmp_path / "x.log"
    log.write_text(content)
    report = analyze(log)
    text = to_markdown(report)
    Draft202012Validator(SCHEMA).validate(json.loads(to_json(report)))
    assert f"# Build benchmark: {tool}" in text
    lowered = text.lower()
    for label in SNAPCRAFT_ONLY:
        assert label not in lowered
    assert NOT_AVAILABLE in text


def test_unknown_tool_warns(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    log.write_text(UNKNOWN_LOG)
    report = analyze(log)
    assert any("generic rules only" in w for w in report.diagnostics.warnings)
    assert report.status == "incomplete"


def test_cli_writes_reports(sample_log_path: Path, tmp_path: Path) -> None:
    json_path, md_path = tmp_path / "r.json", tmp_path / "r.md"
    code = main(
        [
            "analyze",
            str(sample_log_path),
            "--json",
            str(json_path),
            "--markdown",
            str(md_path),
        ]
    )
    assert code == 0
    Draft202012Validator(SCHEMA).validate(json.loads(json_path.read_text()))
    assert md_path.read_text().startswith("# Build benchmark")


def test_charts_create_svg_files(sample_log_path: Path, tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    report = analyze(sample_log_path)
    paths = [
        tmp_path / name for name in ("timeline.svg", "categories.svg", "scatter.svg")
    ]
    timeline(report, paths[0])
    categories(report, paths[1])
    scatter(report, paths[2])
    assert all(path.read_text(encoding="utf-8").startswith("<?xml") for path in paths)


def test_cli_writes_charts_and_links_them(
    sample_log_path: Path, tmp_path: Path
) -> None:
    pytest.importorskip("matplotlib")
    plots = tmp_path / "plots"
    markdown = tmp_path / "report.md"
    assert (
        main(
            [
                "analyze",
                str(sample_log_path),
                "--plots",
                str(plots),
                "--markdown",
                str(markdown),
            ]
        )
        == 0
    )
    assert all(
        (plots / name).exists()
        for name in ("timeline.svg", "categories.svg", "scatter.svg")
    )
    text = markdown.read_text(encoding="utf-8")
    assert "![plots/timeline.svg](plots/timeline.svg)" in text


def test_cli_prints_markdown_by_default(
    sample_log_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["analyze", str(sample_log_path)]) == 0
    assert capsys.readouterr().out.startswith("# Build benchmark: snapcraft pack")


def test_cli_exit_codes(tmp_path: Path) -> None:
    assert main(["analyze", str(tmp_path / "missing.log")]) == 1
    with pytest.raises(SystemExit) as error:
        main(["analyze"])
    assert error.value.code == 2
    empty = tmp_path / "empty.log"
    empty.write_text("")
    assert main(["analyze", str(empty)]) == 0
