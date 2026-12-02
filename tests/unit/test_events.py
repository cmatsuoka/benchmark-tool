from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from benchmark.adapters.generic import GenericAdapter
from benchmark.adapters.rockcraft import RockcraftAdapter
from benchmark.adapters.snapcraft import SnapcraftAdapter
from benchmark.events import extract_events, select_adapters
from benchmark.models import Clock, Diagnostics, LogLine
from benchmark.reader import read_log


def _line(
    number: int, message: str, *, clock: Clock = Clock.OUTER, subprocess: bool = False
) -> LogLine:
    timestamp = datetime(2026, 12, 2, 9, 0, 0) + timedelta(milliseconds=number)
    return LogLine(
        number=number,
        raw=message,
        timestamps=(timestamp,),
        clock=clock,
        time=timestamp,
        message=message,
        is_subprocess_output=subprocess,
        continuation_of=None,
    )


def _case(
    kind: str,
    *,
    part: str | None = None,
    step: str | None = None,
    name: str | None = None,
    attrs: dict[str, str | int] | None = None,
) -> dict[str, object]:
    return {
        "kind": kind,
        "part": part,
        "step": step,
        "name": name,
        "attrs": attrs or {},
    }


GENERIC_RULE_CASES = [
    (
        0,
        "Starting snapcraft, version 8.0",
        False,
        _case("app.start", attrs={"tool": "snapcraft", "version": "8.0"}),
    ),
    (
        1,
        "command: pack, arguments:",
        False,
        _case("app.command", attrs={"command": "pack"}),
    ),
    (
        2,
        "Running 'snapcraft pack'.",
        False,
        _case("app.command", attrs={"tool": "snapcraft", "command": "pack"}),
    ),
    (
        3,
        "Build plan contains 3 build",
        False,
        _case("app.build_plan", attrs={"count": 3}),
    ),
    (4, "Checking build provider availability", False, _case("provider.check")),
    (
        5,
        "Using default provider 'lxd'",
        False,
        _case("provider.selected", attrs={"provider": "lxd"}),
    ),
    (
        6,
        "Launching managed ubuntu 22.04 instance",
        False,
        _case("provider.launch", attrs={"os": "ubuntu", "release": "22.04"}),
    ),
    (7, "Launching instance...", False, _case("container.launch")),
    (
        8,
        "Instance 'snapcraft-x' is ready.",
        False,
        _case("container.base_reused", attrs={"cache": "hit"}),
    ),
    (9, "Executing on host: lxc a copy b", False, _case("container.copy")),
    (10, "Starting instance", False, _case("container.start")),
    (
        11,
        "Instance has already been setup.",
        False,
        _case("container.already_setup", attrs={"cache": "hit"}),
    ),
    (
        12,
        "Waiting for environment to be ready",
        False,
        _case("container.wait_ready"),
    ),
    (
        13,
        "Installing snap 'core22' with foo",
        False,
        _case("container.inject_snap", name="core22"),
    ),
    (
        14,
        "Skipping snap injection",
        False,
        _case("container.inject_skipped", attrs={"cache": "hit"}),
    ),
    (15, "Setting instance timezone", False, _case("container.timezone")),
    (16, "Running in instance: foo", False, _case("host.run_in_instance")),
    (
        17,
        "Emitter: Pausing control of the terminal",
        False,
        _case("host.pause"),
    ),
    (
        18,
        "Emitter: Resuming control of the terminal",
        False,
        _case("host.resume"),
    ),
    (
        19,
        "Logs retrieved from managed instance",
        False,
        _case("host.logs_retrieved"),
    ),
    (20, "Executing on host: lxc a stop b", False, _case("container.stop")),
    (21, "Initializing parts lifecycle", False, _case("lifecycle.init")),
    (22, "Installing build-packages", False, _case("env.build_packages")),
    (23, "Executing: ['apt-get', 'update']", False, _case("env.apt_update")),
    (24, "Installing packages: foo", False, _case("env.apt_install")),
    (
        25,
        "Fetched 27.4 MB in 2s",
        True,
        _case("download.apt_total", attrs={"size": "27.4 MB", "secs": 2}),
    ),
    (
        26,
        "foo is already the newest version",
        True,
        _case("env.apt_already_newest", attrs={"cache": "hit"}),
    ),
    (27, "Installing build-snaps", False, _case("env.build_snaps")),
    (28, "Installing snap: core22", False, _case("env.build_snap", name="core22")),
    (
        29,
        "verify plugin environment for part 'foo'",
        False,
        _case("part.verify_env", part="foo"),
    ),
    (
        30,
        "execute action foo:Action(part_name='foo', step=Step.PULL, "
        "action_type=ActionType.RUN",
        False,
        _case("step.start", part="foo", step="pull"),
    ),
    (31, "Pulling foo", False, _case("step.start", part="foo", step="pull")),
    (32, "Fetching stage-packages", False, _case("download.stage_packages_start")),
    (
        33,
        "Downloading package: foo",
        False,
        _case("download.stage_package", name="foo"),
    ),
    (
        34,
        "Get: 1 http://example/file.deb [27.4 MB]",
        False,
        _case(
            "download.stage_package_size",
            attrs={"file": "http://example/file.deb", "size": "27.4 MB"},
        ),
    ),
    (35, "Downloading snap core22", False, _case("download.stage_snap", name="core22")),
    (
        36,
        "Executing PosixPath('/tmp/x')",
        False,
        _case("step.scriptlet", attrs={"path": "/tmp/x"}),
    ),
    (
        37,
        "Downloading PosixPath('/tmp/source.tar.gz')",
        False,
        _case(
            "download.source",
            name="source.tar.gz",
            attrs={"path": "/tmp/source.tar.gz"},
        ),
    ),
    (38, "ctl server received: b''", False, _case("ctl.done")),
    (39, "Unpacking stage-snaps", False, _case("step.stage_snaps_unpack")),
    (40, "Run pre-organize callbacks", False, _case("step.pre_organize")),
    (41, "Packing...", False, _case("finalize.pack")),
    (42, "Packing platform 'amd64'", False, _case("finalize.pack", name="amd64")),
    (43, "Packed: foo", False, _case("finalize.packed", name="foo")),
    (
        44,
        "Error: boom",
        False,
        _case("app.failed", attrs={"message": "Error: boom"}),
    ),
    (
        45,
        "timing: event=step.end part=p step=pull elapsed=1.0",
        False,
        _case("timing", part="p", step="pull", attrs={"elapsed": 1.0}),
    ),
]


@pytest.mark.parametrize(
    ("index", "message", "subprocess", "expected"), GENERIC_RULE_CASES
)
def test_each_generic_rule_matches(
    index: int,
    message: str,
    subprocess: bool,
    expected: dict[str, object],
) -> None:
    rules = GenericAdapter().rules()
    rule = rules[index]
    line = _line(
        1,
        message,
        clock=rule.clock or Clock.MANAGED,
        subprocess=subprocess,
    )

    match = rule.pattern.search(message)

    assert match is not None
    fields = rule.extract(match, line) if rule.extract else {}
    assert {
        "kind": rule.kind,
        "part": fields.get("part"),
        "step": fields.get("step"),
        "name": fields.get("name"),
        "attrs": fields.get("attrs", {}),
    } == expected


def test_generic_command_captures_build_for() -> None:
    message = "command: pack, arguments: Namespace(build_for='amd64', debug=False)"
    diagnostics = Diagnostics()

    events = extract_events([_line(1, message)], [GenericAdapter()], diagnostics)

    assert events[0].attrs == {"command": "pack", "build_for": "amd64"}


def test_generic_rules_set_event_library() -> None:
    lines = [
        _line(1, "Launching instance...", clock=Clock.OUTER),
        _line(2, "Emitter: Pausing control of the terminal", clock=Clock.OUTER),
        _line(3, "Installing build-packages"),
        _line(4, "Pulling app"),
    ]
    diagnostics = Diagnostics()

    events = extract_events(lines, [GenericAdapter()], diagnostics)

    assert [event.library for event in events] == [
        "craft-providers",
        "craft-cli",
        "craft-parts",
        "craft-parts",
    ]


def test_tool_rules_set_event_library() -> None:
    lines = [
        _line(1, "Starting snapcraft, version 9.2.1"),
        _line(2, "Creating snap package..."),
    ]
    diagnostics = Diagnostics()

    events = extract_events(lines, [SnapcraftAdapter()], diagnostics)

    assert [(event.kind, event.library) for event in events] == [
        ("finalize.pack", "snapcraft")
    ]


def test_generic_rule_case_order_matches_rule_order() -> None:
    assert [case[0] for case in GENERIC_RULE_CASES] == list(
        range(len(GenericAdapter().rules()))
    )


def test_generic_rules_extract_fields_and_skip_non_run_actions() -> None:
    lines = [
        _line(1, "Starting snapcraft, version 8.0"),
        _line(
            2,
            "execute action foo:Action(part_name='foo', step=Step.PULL, "
            "action_type=ActionType.RUN",
        ),
        _line(
            3,
            "execute action foo:Action(part_name='foo', step=Step.BUILD, "
            "action_type=ActionType.CLEAN",
        ),
        _line(4, "Downloading PosixPath('/tmp/source.tar.gz')"),
    ]
    diagnostics = Diagnostics()

    events = extract_events(lines, [GenericAdapter()], diagnostics)

    assert [(event.kind, event.part, event.step) for event in events] == [
        ("app.start", None, None),
        ("step.start", "foo", "pull"),
        ("download.source", None, None),
    ]
    assert events[0].attrs == {"tool": "snapcraft", "version": "8.0"}
    assert events[2].name == "source.tar.gz"


def test_subprocess_rules_and_unmatched_diagnostics() -> None:
    lines = [
        _line(1, "Fetched 27.4 MB in 2s", subprocess=True),
        _line(2, "Fetched 27.4 MB in 2s"),
        _line(3, "unmatched 123 message"),
    ]
    diagnostics = Diagnostics()

    events = extract_events(lines, [GenericAdapter()], diagnostics)

    assert [event.kind for event in events] == ["download.apt_total"]
    assert events[0].attrs == {"size": "27.4 MB", "secs": 2}
    assert diagnostics.unmatched_lines == 2
    assert diagnostics.top_unmatched == [
        ("Fetched ##.# MB in #s", 1),
        ("unmatched ### message", 1),
    ]


def test_duplicate_step_starts_merge_line_numbers() -> None:
    lines = [
        _line(1, "Pulling app"),
        _line(2, "Pulling app"),
        _line(100, "Pulling app"),
    ]
    diagnostics = Diagnostics()

    events = extract_events(lines, [GenericAdapter()], diagnostics)

    assert [event.lines for event in events] == [(1, 2), (100,)]


def test_generic_declares_pack_pair() -> None:
    assert GenericAdapter().pairs()[0].start_kind == "finalize.pack"


def test_events_sort_outer_clock_before_managed_even_when_later() -> None:
    managed = _line(1, "Initializing parts lifecycle", clock=Clock.MANAGED)
    outer = _line(2, "Starting snapcraft, version 8.0", clock=Clock.OUTER)
    diagnostics = Diagnostics()

    events = extract_events([managed, outer], [GenericAdapter()], diagnostics)

    assert [event.clock for event in events] == [Clock.OUTER, Clock.MANAGED]
    assert events[0].time > events[1].time


def test_outer_only_rule_does_not_match_managed_line() -> None:
    managed = _line(1, "Checking build provider availability", clock=Clock.MANAGED)
    diagnostics = Diagnostics()

    events = extract_events([managed], [GenericAdapter()], diagnostics)

    assert events == []
    assert diagnostics.unmatched_lines == 1


def test_download_stage_snap_rejects_colon_variant() -> None:
    line = _line(1, "Downloading snap: core22")
    diagnostics = Diagnostics()

    events = extract_events([line], [GenericAdapter()], diagnostics)

    assert events == []
    assert diagnostics.unmatched_lines == 1


SNAPCRAFT_RULE_CASES = [
    (
        0,
        "Falling back from craft-application to snapcraft.",
        _case("app.legacy_fallback", attrs={"code_path": "legacy-fallback"}),
    ),
    (
        1,
        "Extracting and updating metadata...",
        _case("finalize.metadata"),
    ),
    (2, "Running linters...", _case("finalize.linters")),
    (3, "Running linter: classic", _case("finalize.linter", name="classic")),
    (4, "Creating snap package...", _case("finalize.pack")),
    (
        5,
        "Created snap package mpg123-cm_1.33.7_amd64.snap",
        _case("finalize.packed", name="mpg123-cm_1.33.7_amd64.snap"),
    ),
    (
        6,
        "Converted name 'base-instance-craft-com-ubuntu-cloud-buildd-core22' "
        "to instance name 'base-instance-craft-com-ubuntu-cloud-buildd-core22'",
        _case("app.base", attrs={"base": "core22"}),
    ),
]

ROCKCRAFT_RULE_CASES = [
    (
        0,
        "Retrieving base ubuntu for amd64",
        _case("rock.base_retrieve", name="ubuntu", attrs={"arch": "amd64"}),
    ),
    (
        1,
        "Retrieved base ubuntu for amd64",
        _case("rock.base_retrieved", name="ubuntu"),
    ),
    (2, "Extracting ubuntu", _case("rock.base_extract", name="ubuntu")),
    (3, "Extracted ubuntu", _case("rock.base_extracted", name="ubuntu")),
    (4, "Creating new layer", _case("rock.layer_create")),
    (5, "Created new layer", _case("rock.layer_created")),
    (6, "Adding metadata", _case("rock.metadata_add")),
    (7, "Metadata added", _case("rock.metadata_added")),
    (8, "Exporting to OCI archive", _case("rock.export")),
    (
        9,
        "Exported to OCI archive 'my-rock_1.0_amd64.rock'",
        _case("rock.exported", name="my-rock_1.0_amd64.rock"),
    ),
]


@pytest.mark.parametrize(("index", "message", "expected"), SNAPCRAFT_RULE_CASES)
def test_each_snapcraft_rule_matches(
    index: int, message: str, expected: dict[str, object]
) -> None:
    rules = SnapcraftAdapter().rules()
    rule = rules[index]
    line = _line(1, message, clock=rule.clock or Clock.MANAGED)

    match = rule.pattern.search(message)

    assert match is not None
    fields = rule.extract(match, line) if rule.extract else {}
    assert {
        "kind": rule.kind,
        "part": fields.get("part"),
        "step": fields.get("step"),
        "name": fields.get("name"),
        "attrs": fields.get("attrs", {}),
    } == expected


@pytest.mark.parametrize(("index", "message", "expected"), ROCKCRAFT_RULE_CASES)
def test_each_rockcraft_rule_matches(
    index: int, message: str, expected: dict[str, object]
) -> None:
    rules = RockcraftAdapter().rules()
    rule = rules[index]
    line = _line(1, message, clock=rule.clock or Clock.MANAGED)

    match = rule.pattern.search(message)

    assert match is not None
    fields = rule.extract(match, line) if rule.extract else {}
    assert {
        "kind": rule.kind,
        "part": fields.get("part"),
        "step": fields.get("step"),
        "name": fields.get("name"),
        "attrs": fields.get("attrs", {}),
    } == expected


def test_rockcraft_base_extract_rejects_elf_and_package_lines() -> None:
    rule = RockcraftAdapter().rules()[2]

    assert rule.pattern.search("Extracting ELF attributes: 'bin/hello'") is None
    assert rule.pattern.search("Extracting stage package: foo") is None


def test_tool_adapters_declare_expected_pairs() -> None:
    assert SnapcraftAdapter().pairs() == []
    assert [pair.category for pair in RockcraftAdapter().pairs()] == [
        "tool.base_image",
        "tool.base_image",
        "finalize.layer",
        "finalize.metadata",
        "finalize.export",
    ]


def _sample_events(
    sample_log_path: Path, tool: str = "auto"
) -> tuple[list, Diagnostics, list[LogLine]]:
    lines, diagnostics = read_log(sample_log_path)
    adapters = select_adapters(lines, tool, diagnostics)
    events = extract_events(lines, adapters, diagnostics)
    return events, diagnostics, lines


def test_sample_step_starts_merge_to_four(sample_log_path: Path) -> None:
    events, _, _ = _sample_events(sample_log_path)

    starts = [event for event in events if event.kind == "step.start"]

    assert [(event.part, event.step) for event in starts] == [
        ("mpg123", "pull"),
        ("mpg123", "build"),
        ("mpg123", "stage"),
        ("mpg123", "prime"),
    ]


def test_sample_download_counts(sample_log_path: Path) -> None:
    events, _, _ = _sample_events(sample_log_path)

    counts = Counter(event.kind for event in events)

    assert counts["download.stage_package"] == 16
    assert counts["download.stage_package_size"] == 16
    assert counts["download.stage_snap"] == 2
    assert counts["download.source"] == 1
    assert counts["download.apt_total"] == 2


def test_sample_linters(sample_log_path: Path) -> None:
    events, _, _ = _sample_events(sample_log_path)

    names = [event.name for event in events if event.kind == "finalize.linter"]

    assert names == ["classic", "gpu", "library", "metadata"]


def test_sample_host_pause_and_resume(sample_log_path: Path) -> None:
    events, _, _ = _sample_events(sample_log_path)

    pause = next(event for event in events if event.kind == "host.pause")
    resume = next(event for event in events if event.kind == "host.resume")

    assert pause.time == datetime(2026, 12, 2, 9, 17, 8, 548000)
    assert resume.time == datetime(2026, 12, 2, 9, 17, 50, 388000)


def test_sample_has_no_failure_or_rock_events(sample_log_path: Path) -> None:
    events, _, lines = _sample_events(sample_log_path)

    assert not any(event.kind == "app.failed" for event in events)
    assert not any(event.kind.startswith("rock.") for event in events)
    pack = [event for event in events if event.kind == "finalize.pack"]
    assert len(pack) == 1
    message = next(line.message for line in lines if line.number == pack[0].lines[0])
    assert message.startswith("Creating snap package")


def test_rockcraft_log_selects_rockcraft_adapter() -> None:
    lines = [
        _line(1, "Starting rockcraft, version 1.0"),
        _line(2, "Retrieving base ubuntu for amd64"),
        _line(3, "Retrieved base ubuntu for amd64"),
        _line(4, "Extracting ubuntu"),
        _line(5, "Extracted ubuntu"),
        _line(6, "Creating new layer"),
        _line(7, "Created new layer"),
        _line(8, "Adding metadata"),
        _line(9, "Metadata added"),
        _line(10, "Exporting to OCI archive"),
        _line(11, "Exported to OCI archive 'my-rock_1.0_amd64.rock'"),
        _line(12, "command: pack, arguments:"),
    ]
    diagnostics = Diagnostics()

    adapters = select_adapters(lines, "auto", diagnostics)
    events = extract_events(lines, adapters, diagnostics)

    assert [adapter.name for adapter in adapters] == ["rockcraft", "generic"]
    assert diagnostics.warnings == []
    assert [event.kind for event in events if event.kind.startswith("rock.")] == [
        "rock.base_retrieve",
        "rock.base_retrieved",
        "rock.base_extract",
        "rock.base_extracted",
        "rock.layer_create",
        "rock.layer_created",
        "rock.metadata_add",
        "rock.metadata_added",
        "rock.export",
        "rock.exported",
    ]


def test_unknown_tool_falls_back_to_generic_with_warning() -> None:
    lines = [
        _line(1, "Starting charmcraft, version 3.0"),
        _line(2, "Pulling my-part"),
        _line(3, "Building my-part"),
    ]
    diagnostics = Diagnostics()

    adapters = select_adapters(lines, "auto", diagnostics)
    events = extract_events(lines, adapters, diagnostics)

    assert [adapter.name for adapter in adapters] == ["generic"]
    assert diagnostics.warnings == [
        "No adapter for tool 'charmcraft'; using generic rules only."
    ]
    assert [
        (event.part, event.step) for event in events if event.kind == "step.start"
    ] == [("my-part", "pull"), ("my-part", "build")]


def test_timing_rule_overrides_kind_and_ignores_lines_without_event() -> None:
    lines = [
        _line(1, "timing: event=step.end part=p step=pull elapsed=1.5"),
        _line(2, "timing: elapsed=3"),
    ]
    diagnostics = Diagnostics()

    events = extract_events(lines, [GenericAdapter()], diagnostics)

    assert [(e.kind, e.part, e.step, dict(e.attrs)) for e in events] == [
        ("step.end", "p", "pull", {"elapsed": 1.5})
    ]
