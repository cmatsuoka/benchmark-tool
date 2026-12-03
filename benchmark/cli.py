"""Command-line entry point for benchmark."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from importlib.util import find_spec
from pathlib import Path

from benchmark.pipeline import analyze
from benchmark.render.json_report import to_json
from benchmark.render.markdown_report import to_markdown
from benchmark.render.svg_charts import categories, scatter, timeline

PLOTS_MESSAGE = "Charts need the plots extra: pip install 'benchmark[plots]'"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="benchmark")
    commands = parser.add_subparsers(dest="command", required=True)

    analyze_parser = commands.add_parser("analyze", help="analyze one log")
    analyze_parser.add_argument("log", type=Path)
    analyze_parser.add_argument("--json", type=Path, metavar="PATH")
    analyze_parser.add_argument("--markdown", type=Path, metavar="PATH")
    analyze_parser.add_argument("--plots", type=Path, metavar="DIR")
    analyze_parser.add_argument("--tool", default="auto", metavar="NAME")
    analyze_parser.add_argument(
        "--no-redact-paths", dest="redact_paths", action="store_false"
    )

    compare_parser = commands.add_parser("compare", help="compare JSON reports")
    compare_parser.add_argument("reports", type=Path, nargs="+", metavar="REPORT.json")
    compare_parser.add_argument("--markdown", type=Path, metavar="PATH")
    return parser


def _analyze(args: argparse.Namespace) -> int:
    if args.plots is not None and find_spec("matplotlib") is None:
        print(PLOTS_MESSAGE, file=sys.stderr)
        return 2
    try:
        report = analyze(args.log, tool=args.tool, redact_paths=args.redact_paths)
    except OSError as error:
        print(f"Cannot read {args.log}: {error}", file=sys.stderr)
        return 1

    for warning in report.diagnostics.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    chart_paths: list[str] = []
    if args.plots is not None:
        args.plots.mkdir(parents=True, exist_ok=True)
        charts = ("timeline.svg", "categories.svg", "scatter.svg")
        timeline(report, args.plots / charts[0])
        categories(report, args.plots / charts[1])
        scatter(report, args.plots / charts[2])
        base = args.markdown.parent if args.markdown is not None else Path.cwd()
        chart_paths = [
            Path(os.path.relpath(args.plots / name, base)).as_posix() for name in charts
        ]
    markdown = to_markdown(report, chart_paths)
    if args.json is None and args.markdown is None:
        sys.stdout.write(markdown)
    if args.json is not None:
        args.json.write_text(to_json(report), encoding="utf-8")
    if args.markdown is not None:
        args.markdown.write_text(markdown, encoding="utf-8")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the benchmark command-line interface and return the exit code."""
    args = _parser().parse_args(argv)
    if args.command == "analyze":
        return _analyze(args)
    print("The compare command is not implemented yet.", file=sys.stderr)
    return 2
