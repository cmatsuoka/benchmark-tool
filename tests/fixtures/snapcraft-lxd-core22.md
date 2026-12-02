# Build benchmark: snapcraft pack

## Summary

| Metric | Seconds | Share of managed |
| --- | --- | --- |
| Outer total (host clock) | ≥63.150 | — |
| Managed total | 40.031 | 100.0% |
| container create | 6.983 | — |
| container setup | 9.687 | — |
| Environment: build packages | 6.527 | 16.3% |
| Environment: build snaps | 11.469 | 28.7% |
| Lifecycle step: pull | 14.251 | 35.6% |
| Lifecycle step: build | 6.867 | 17.2% |
| Lifecycle step: stage | 0.100 | 0.2% |
| Lifecycle step: prime | 0.066 | 0.2% |
| Finalization: finalize | 0.703 | 1.8% |
| Finalization: metadata | 0.007 | 0.0% |
| Finalization: linters | 0.404 | 1.0% |
| Finalization: pack | 0.292 | 0.7% |
| Downloaded, known sizes: 2.3 MB | — | — |
| Reported total download.apt_total: 38.5 MB | — | — |

- **Setup takes longer than the lifecycle**: environment 17.996 s + container 16.670 s = 34.666 s; lifecycle steps 21.284 s.
- **Download of hello takes 39% of pull**: hello 5.534 s of pull (mpg123) 14.251 s.
- **Download of word-salad takes 30% of pull**: word-salad 4.346 s of pull (mpg123) 14.251 s.

## Run

| Field | Value |
| --- | --- |
| Tool | snapcraft |
| Version | 9.2.1.post80+dirty |
| Command | pack |
| Provider | lxd |
| Target | amd64 |
| Base | core22 |
| Code path | legacy-fallback |
| Status | success |
| Input file | snapcraft-lxd-core22.log |
| SHA-256 | d04d3adaf2bbf637192ab37082696fb2e446ab188d5df67b4954d99bda03cc39 |
| Lines | 1879 |

## Timeline

| Clock | Start | Interval | Seconds | Exclusive | End | Lines |
| --- | --- | --- | --- | --- | --- | --- |
| outer | 09:16:51.667 | run | 63.150 | 0.000 | ≥ | 1 |
| outer | 09:16:51.667 | &nbsp;&nbsp;host setup | 0.019 | 0.019 | exact | 1 |
| outer | 09:16:51.686 | &nbsp;&nbsp;provider check | 0.192 | 0.192 | exact | 29 |
| outer | 09:16:51.878 | &nbsp;&nbsp;container create | 6.983 | 6.983 | exact | 40 |
| outer | 09:16:58.861 | &nbsp;&nbsp;container setup | 9.687 | 9.687 | exact | 64 |
| outer | 09:17:08.548 | &nbsp;&nbsp;host wait | 41.840 | 0.000 | exact | 115 |
| outer | 09:17:08.548 | &nbsp;&nbsp;&nbsp;&nbsp;managed startup | 1.683 | 1.683 | exact | 115 |
| outer | 09:17:50.262 | &nbsp;&nbsp;&nbsp;&nbsp;managed exit | 0.126 | 0.126 | exact | 1874 |
| outer | 09:17:50.388 | &nbsp;&nbsp;host log retrieval | 0.246 | 0.246 | exact | 116 |
| outer | 09:17:50.634 | &nbsp;&nbsp;container teardown | 4.183 | 4.183 | ≥ | 1875 |
| managed | 09:17:10.231 | &nbsp;&nbsp;&nbsp;&nbsp;build | 40.031 | 0.000 | exact | 120 |
| managed | 09:17:10.231 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;application setup | 0.048 | 0.048 | exact | 120 |
| managed | 09:17:10.279 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;build packages | 6.527 | 0.003 | exact | 164 |
| managed | 09:17:10.282 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;apt update | 3.560 | 3.560 | exact | 168 |
| managed | 09:17:13.842 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;apt install | 2.964 | 2.964 | estimated | 188 |
| managed | 09:17:16.806 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;build snaps | 11.469 | 11.469 | estimated | 531 |
| managed | 09:17:28.275 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;pull (mpg123) | 14.251 | 2.082 | estimated | 547 |
| managed | 09:17:28.275 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;unattributed (summary of uncovered time) | 2.082 | — | ? | 547 |
| managed | 09:17:28.276 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;stage packages | 1.938 | 1.938 | estimated | 549 |
| managed | 09:17:30.214 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;hello | 5.534 | 5.534 | estimated | 608 |
| managed | 09:17:35.748 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;word-salad | 4.346 | 4.346 | estimated | 610 |
| managed | 09:17:42.139 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;mpg123-1.33.7.tar.bz2 | 0.351 | 0.351 | exact | 615 |
| managed | 09:17:42.526 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;build (mpg123) | 6.867 | 6.867 | estimated | 617 |
| managed | 09:17:49.393 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;stage (mpg123) | 0.100 | 0.100 | estimated | 1325 |
| managed | 09:17:49.493 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;prime (mpg123) | 0.066 | 0.066 | estimated | 1333 |
| managed | 09:17:49.559 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;finalize | 0.703 | 0.000 | exact | 1336 |
| managed | 09:17:49.559 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;metadata | 0.007 | 0.007 | estimated | 1336 |
| managed | 09:17:49.566 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;linters | 0.404 | 0.404 | estimated | 1344 |
| managed | 09:17:49.970 | &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;pack | 0.292 | 0.292 | exact | 1872 |

## Parts

| Part | pull | build | stage | prime | Total |
| --- | --- | --- | --- | --- | --- |
| mpg123 | 14.251 | 6.867 | 0.100 | 0.066 | 21.284 |

## Downloads

| Kind | Name | Size | Seconds |
| --- | --- | --- | --- |
| download.stage_snap | hello | — | 5.534 |
| download.stage_snap | word-salad | — | 4.346 |
| download.source | mpg123-1.33.7.tar.bz2 | — | 0.351 |
| download.apt_total | download.apt_total | 27.4 MB | — |
| download.apt_total | download.apt_total | 11.1 MB | — |
| download.stage_package | libpulse0 | 298 kB | — |
| download.stage_package | libx11-xcb1 | 7.8 kB | — |
| download.stage_package | libxau6 | 7.6 kB | — |
| download.stage_package | libxcb1 | 49 kB | — |
| download.stage_package | libflac8 | 111 kB | — |
| download.stage_package | libasound2 | 390 kB | — |
| download.stage_package | libx11-data | 120 kB | — |
| download.stage_package | libopus0 | 203 kB | — |
| download.stage_package | libvorbisenc2 | 82.6 kB | — |
| download.stage_package | libasyncns0 | 12.8 kB | — |
| download.stage_package | libsndfile1 | 196 kB | — |
| download.stage_package | libasound2-data | 19.3 kB | — |
| download.stage_package | libogg0 | 22.9 kB | — |
| download.stage_package | libvorbis0a | 99.2 kB | — |
| download.stage_package | libx11-6 | 668 kB | — |
| download.stage_package | libxdmcp6 | 10.9 kB | — |

## Findings

### Setup takes longer than the lifecycle

- Severity: candidate
- Detail: environment 17.996 s + container 16.670 s = 34.666 s; lifecycle steps 21.284 s.
- Source lines: 40, 64, 164, 531, 547, 617, 1325, 1333

### Download of hello takes 39% of pull

- Severity: candidate
- Detail: hello 5.534 s of pull (mpg123) 14.251 s.
- Source lines: 547, 608

### Download of word-salad takes 30% of pull

- Severity: candidate
- Detail: word-salad 4.346 s of pull (mpg123) 14.251 s.
- Source lines: 547, 610

## Coverage

Status: success

10.6% of build time has exact boundaries, 84.2% estimated, 5.2% unattributed.

| Missing marker | Needed for | Seconds affected |
| --- | --- | --- |
| env.apt_install.end | env.apt_install | 2.964 |
| env.build_snaps.end | env.build_snaps | 11.469 |
| step.end | part.step | 14.251 |
| download.stage_packages.end | download.stage_packages | 1.938 |
| download.stage_snap.end | download.stage_snap | 5.534 |
| download.stage_snap.end | download.stage_snap | 4.346 |
| step.end | part.step | 6.867 |
| step.end | part.step | 0.100 |
| step.end | part.step | 0.066 |
| finalize.metadata.end | finalize.metadata | 0.007 |
| finalize.linters.end | finalize.linters | 0.404 |

## Logging suggestions

These messages are missing from the log. Adding them to the listed library would make the measurements above exact.

| Suggestion | Library | Example message | Seconds | Reason |
| --- | --- | --- | --- | --- |
| Log when the application finishes | craft-application | `snapcraft finished: {status} in {seconds}s` | 40.031 | The build ends without an end marker (40.031 s). |
| Log when each lifecycle step finishes | craft-parts | `Pull {part} finished in {seconds}s; Build {part} finished in {seconds}s; Stage {part} finished in {seconds}s; Prime {part} finished in {seconds}s` | 21.284 | 4 lifecycle steps (21.284 s) have estimated end times. |
| Log when each download finishes | craft-application | `Downloaded {name} in {seconds}s` | 11.818 | 3 downloads (11.818 s) have estimated end times. |
| Log when the build environment is ready | craft-application | `Finished preparing the build environment in {seconds}s` | 11.469 | 1 environment phase (11.469 s) has estimated end times. |
| Log when the container has stopped | craft-providers | `Container stopped in {seconds}s` | 4.183 | Teardown (4.183 s) only has a lower bound. |
| Log when package installation finishes | craft-application | `Installed build dependencies in {seconds}s` | 2.964 | 1 package installation (2.964 s) has estimated end times. |
| Log earlier in the managed instance | craft-application | `Log managed execution and the tool's first message as early as possible` | 1.683 | 1.683 s pass between the host wait and the first managed message. |
| Log when each finalization phase finishes | snapcraft | `Finished {name} in {seconds}s` | 0.411 | 2 finalization phases (0.411 s) have estimated end times. |
| Use one machine-readable timing format | craft-application | `timing: event=step.end part=<part> step=<step> elapsed=<seconds>` | 0.000 | 8 other suggestions would be covered by one shared format. |

## Diagnostics

- Tool adapter: snapcraft, generic
- Lines: 1879 total, 778 unmatched, 4 merged continuation, 0 without timestamp
- Warnings: none
- Top unmatched messages:
  - `executing: LD_LIBRARY_PATH=/root/prime/lib:/root/prime/usr/l` (27)
  - `_ldd_resolve: 'libc.so.#' '/snap/core##/current/lib/x##_##-l` (27)
  - `libc.so.# with original path /snap/core##/current/lib/x##_##` (27)
  - `dynamic linker name is: 'ld-linux-x##-##.so.#'` (27)
  - `Executing in container: lxc --project snapcraft exec local:s` (19)

## Limitations

- Steps that log only a start marker have estimated ends.
- Durations are wall-clock time.
- The log has no CPU, memory or I/O data, so none is reported.
- One run is not a benchmark; repeat the build before drawing conclusions.
