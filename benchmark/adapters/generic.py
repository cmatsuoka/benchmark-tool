"""Rules emitted by shared craft-application libraries."""

from __future__ import annotations

import os
import re
from collections.abc import Collection, Sequence
from typing import Any

from benchmark.adapters.base import BaseAdapter, Extractor, Pair, Rule
from benchmark.models import Clock, Event, LogLine


def _fields(match: re.Match[str], _line: LogLine) -> dict[str, Any]:
    """Turn named groups into event fields, with the common type conversions."""
    groups = {
        key: value for key, value in match.groupdict().items() if value is not None
    }
    part = groups.pop("part", None)
    step = groups.pop("step", None)
    name = groups.pop("name", None)
    if "count" in groups:
        groups["count"] = int(groups["count"])
    if "secs" in groups:
        groups["secs"] = int(groups["secs"])
    return {"part": part, "step": step, "name": name, "attrs": groups}


def _step(match: re.Match[str], line: LogLine) -> dict[str, Any]:
    fields = _fields(match, line)
    action = match.groupdict().get("action")
    if action is not None and action != "RUN":
        return {"skip": True}
    if fields["step"] is None and match.groupdict().get("verb"):
        fields["step"] = {
            "Pulling": "pull",
            "Overlaying": "overlay",
            "Building": "build",
            "Staging": "stage",
            "Priming": "prime",
        }[match.group("verb")]
    if fields["step"] is not None:
        fields["step"] = fields["step"].lower()
    fields["attrs"].pop("action", None)
    fields["attrs"].pop("verb", None)
    return fields


def _source(match: re.Match[str], line: LogLine) -> dict[str, Any]:
    fields = _fields(match, line)
    path = match.group("path")
    fields["name"] = os.path.basename(path)
    return fields


def _failure(match: re.Match[str], line: LogLine) -> dict[str, Any]:  # noqa: ARG001
    return {"attrs": {"message": line.message}}


def _cache_hit(match: re.Match[str], line: LogLine) -> dict[str, Any]:  # noqa: ARG001
    return {"attrs": {"cache": "hit"}}


def _timing(match: re.Match[str], line: LogLine) -> dict[str, Any]:  # noqa: ARG001
    """Parse ``timing: event=... key=value`` lines emitted by any craft tool."""
    values: dict[str, Any] = {}
    for item in match.group("kv").split():
        key, _, raw = item.partition("=")
        try:
            values[key] = float(raw)
        except ValueError:
            values[key] = raw
    kind = values.pop("event", None)
    if not isinstance(kind, str):
        return {"skip": True}
    fields: dict[str, Any] = {"kind": kind}
    for key in ("part", "step", "name"):
        if key in values:
            fields[key] = str(values.pop(key))
    fields["attrs"] = values
    return fields


def _rule(
    kind: str,
    pattern: str,
    *,
    clock: Clock | None = None,
    extract: Extractor | None = _fields,
    subprocess_output: bool = False,
    library: str = "craft-application",
) -> Rule:
    return Rule(
        kind,
        re.compile(pattern),
        clock=clock,
        extract=extract,
        subprocess_output=subprocess_output,
        library=library,
    )


class GenericAdapter(BaseAdapter):
    name = "generic"

    def detect(self, lines: Sequence[LogLine]) -> bool:  # noqa: ARG002
        return True

    def rules(self) -> Sequence[Rule]:
        return _RULES

    def pairs(self) -> Sequence[Pair]:
        return [Pair("finalize.pack", "finalize.packed", "finalize.pack", "pack")]

    def completion_kinds(self) -> Collection[str]:
        return {"finalize.packed"}

    def metadata(
        self, events: Sequence[Event], lines: Sequence[LogLine]
    ) -> dict[str, str | None]:
        _ = (events, lines)
        return {}


_RULES: tuple[Rule, ...] = (
    _rule("app.start", r"^Starting (?P<tool>[\w-]+), version (?P<version>\S+)"),
    _rule(
        "app.command",
        r"^command: (?P<command>[\w-]+), arguments:"
        r"(?:.*\bbuild_for='(?P<build_for>[^']+)')?",
    ),
    _rule("app.command", r"^Running '(?P<tool>[\w-]+) (?P<command>[\w-]+)'\."),
    _rule("app.build_plan", r"^Build plan contains (?P<count>\d+) build"),
    _rule(
        "provider.check", r"^Checking build provider availability", clock=Clock.OUTER
    ),
    _rule(
        "provider.selected",
        r"^Using default provider '(?P<provider>\w+)'",
        clock=Clock.OUTER,
    ),
    _rule(
        "provider.launch",
        r"^Launching managed (?P<os>\S+) (?P<release>\S+) instance",
        clock=Clock.OUTER,
    ),
    _rule(
        "container.launch",
        r"^Launching instance\.\.\.",
        clock=Clock.OUTER,
        library="craft-providers",
    ),
    _rule(
        "container.base_reused",
        r"^Instance '.*' is ready\.",
        clock=Clock.OUTER,
        extract=_cache_hit,
    ),
    _rule("container.copy", r"^Executing on host: lxc .* copy ", clock=Clock.OUTER),
    _rule("container.start", r"^Starting instance$", clock=Clock.OUTER),
    _rule(
        "container.already_setup",
        r"^Instance has already been setup\.",
        clock=Clock.OUTER,
        extract=_cache_hit,
    ),
    _rule(
        "container.wait_ready",
        r"^Waiting for environment to be ready",
        clock=Clock.OUTER,
    ),
    _rule(
        "container.inject_snap",
        r"^Installing snap '(?P<name>[^']+)' with",
        clock=Clock.OUTER,
    ),
    _rule(
        "container.inject_skipped",
        r"^Skipping snap injection",
        clock=Clock.OUTER,
        extract=_cache_hit,
    ),
    _rule("container.timezone", r"^Setting instance timezone", clock=Clock.OUTER),
    _rule("host.run_in_instance", r"^Running in instance: ", clock=Clock.OUTER),
    _rule(
        "host.pause",
        r"^Emitter: Pausing control of the terminal",
        clock=Clock.OUTER,
        library="craft-cli",
    ),
    _rule(
        "host.resume",
        r"^Emitter: Resuming control of the terminal",
        clock=Clock.OUTER,
        library="craft-cli",
    ),
    _rule(
        "host.logs_retrieved",
        r"^Logs retrieved from managed instance",
        clock=Clock.OUTER,
    ),
    _rule("container.stop", r"^Executing on host: lxc .* stop ", clock=Clock.OUTER),
    _rule("lifecycle.init", r"^Initializing parts lifecycle"),
    _rule("env.build_packages", r"^Installing build-packages", library="craft-parts"),
    _rule("env.apt_update", r"^Executing: \['apt-get', 'update'\]"),
    _rule("env.apt_install", r"^Installing packages: "),
    _rule(
        "download.apt_total",
        r"^Fetched (?P<size>[\d.]+ [kMG]?B) in (?P<secs>\d+)s",
        subprocess_output=True,
    ),
    _rule(
        "env.apt_already_newest",
        r" is already the newest version",
        extract=_cache_hit,
        subprocess_output=True,
    ),
    _rule("env.build_snaps", r"^Installing build-snaps"),
    _rule("env.build_snap", r"^Installing snap: (?P<name>\S+)"),
    _rule("part.verify_env", r"^verify plugin environment for part '(?P<part>[^']+)'"),
    _rule(
        "step.start",
        r"^execute action (?P<part>[^:]+):Action\(part_name='[^']+', "
        r"step=Step\.(?P<step>[A-Z]+), action_type=ActionType\.(?P<action>[A-Z]+)",
        extract=_step,
        library="craft-parts",
    ),
    _rule(
        "step.start",
        r"^(?P<verb>Pulling|Overlaying|Building|Staging|Priming) (?P<part>\S+)$",
        extract=_step,
        library="craft-parts",
    ),
    _rule("download.stage_packages_start", r"^Fetching stage-packages"),
    _rule("download.stage_package", r"^Downloading package: (?P<name>\S+)"),
    _rule(
        "download.stage_package_size",
        r"^Get: \d+ (?P<file>\S+) \[(?P<size>[\d.]+ [kMG]?B)\]",
    ),
    _rule("download.stage_snap", r"^Downloading snap (?P<name>[\w-]+)$"),
    _rule("step.scriptlet", r"^Executing PosixPath\('(?P<path>[^']+)'\)"),
    _rule(
        "download.source",
        r"^Downloading PosixPath\('(?P<path>[^']+)'\)",
        extract=_source,
    ),
    _rule("ctl.done", r"^ctl server received: b''$"),
    _rule("step.stage_snaps_unpack", r"^Unpacking stage-snaps"),
    _rule("step.pre_organize", r"^Run pre-organize callbacks"),
    _rule("finalize.pack", r"^Packing\.\.\."),
    _rule("finalize.pack", r"^Packing platform '(?P<name>[^']+)'"),
    _rule("finalize.packed", r"^Packed:? (?P<name>.+)$"),
    _rule(
        "app.failed",
        r"^(Traceback \(most recent call last\)|Failed to |Error: )",
        extract=_failure,
    ),
    _rule("timing", r"^timing: (?P<kv>(?:\w+=\S+ ?)+)$", extract=_timing),
)
