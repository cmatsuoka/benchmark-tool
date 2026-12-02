"""Redact a log fixture while preserving its physical lines."""

from __future__ import annotations

import sys
from pathlib import Path

from benchmark.redact import redact


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: redact_fixture.py INPUT OUTPUT")

    source = Path(sys.argv[1])
    destination = Path(sys.argv[2])
    with (
        source.open(encoding="utf-8", errors="replace") as source_stream,
        destination.open("w", encoding="utf-8") as destination_stream,
    ):
        for line in source_stream:
            newline = "\n" if line.endswith("\n") else ""
            text = line.removesuffix("\n").removesuffix("\r")
            destination_stream.write(
                redact(
                    text,
                    redact_paths=True,
                    home=None,
                    hostname=None,
                )
                + newline
            )


if __name__ == "__main__":
    main()
