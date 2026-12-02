"""Rockcraft log adapter."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from typing import Any

from benchmark.adapters.base import BaseAdapter, Extractor, Pair, Rule
from benchmark.models import LogLine


def _fields(match: re.Match[str], _line: LogLine) -> dict[str, Any]:
    groups = {
        key: value for key, value in match.groupdict().items() if value is not None
    }
    return {
        "part": groups.pop("part", None),
        "step": groups.pop("step", None),
        "name": groups.pop("name", None),
        "attrs": groups,
    }


def _rule(kind: str, pattern: str, *, extract: Extractor | None = _fields) -> Rule:
    return Rule(kind, re.compile(pattern), extract=extract, library="rockcraft")


class RockcraftAdapter(BaseAdapter):
    name = "rockcraft"

    def detect(self, lines: Sequence[LogLine]) -> bool:
        return any(
            line.message.startswith("Starting rockcraft, version") for line in lines
        )

    def rules(self) -> Sequence[Rule]:
        return _RULES

    def pairs(self) -> Sequence[Pair]:
        return [
            Pair(
                "rock.base_retrieve",
                "rock.base_retrieved",
                "tool.base_image",
                "retrieve base {name}",
            ),
            Pair(
                "rock.base_extract",
                "rock.base_extracted",
                "tool.base_image",
                "extract base {name}",
            ),
            Pair(
                "rock.layer_create",
                "rock.layer_created",
                "finalize.layer",
                "create layer",
            ),
            Pair(
                "rock.metadata_add",
                "rock.metadata_added",
                "finalize.metadata",
                "add metadata",
            ),
            Pair("rock.export", "rock.exported", "finalize.export", "export {name}"),
        ]

    def completion_kinds(self) -> Collection[str]:
        return {"rock.exported"}


_RULES: tuple[Rule, ...] = (
    _rule(
        "rock.base_retrieve",
        r"^Retrieving base (?P<name>\S+) for (?P<arch>\S+)",
    ),
    _rule("rock.base_retrieved", r"^Retrieved base (?P<name>\S+) for "),
    _rule("rock.base_extract", r"^Extracting (?P<name>[^\s:']+)$"),
    _rule("rock.base_extracted", r"^Extracted (?P<name>[^\s:']+)$"),
    _rule("rock.layer_create", r"^Creating new layer$"),
    _rule("rock.layer_created", r"^Created new layer$"),
    _rule("rock.metadata_add", r"^Adding metadata$"),
    _rule("rock.metadata_added", r"^Metadata added$"),
    _rule("rock.export", r"^Exporting to OCI archive$"),
    _rule("rock.exported", r"^Exported to OCI archive '(?P<name>[^']+)'"),
)
