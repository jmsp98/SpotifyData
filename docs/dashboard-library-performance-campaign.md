# Synthetic dashboard and library campaign (#68 and #72)

## Status

The saved baseline described below measures the synthetic baseline profile
before the pagination review fixes. A separate frozen-source catalogue rerun is
reported below; the earlier catalogue run mixed implementations and is not a
clean baseline. A bounded browser campaign is reported below. Existing earlier
server results and their limitations are in
`docs/dashboard-benchmark-68.md`. Do not select targets or claim a root cause
until further observations and profiles support them.

## Saved Baseline

The supplied `/tmp/dashboard-baseline-batch3.json` records five repeats each
for 10,000 and 100,000 generated records, baseline profile, seed 68, and the
custom period 1 January 2021 to 31 December 2022 inclusive. It records no
revision, exact command, execution time, power mode, storage, machine load or
background activity; the results cannot establish those conditions. The file's
modification timestamp was 21 December 2026 15:35:31 +0000, not proof of the run
time. It predates the status and pagination fixes in this worktree, and no new
benchmark was run to validate those fixes. The configuration is consistent with
the first command below, but that command is not independently verified.

Recorded environment: Apple M4, 10 logical CPUs, 16 GiB RAM, macOS 15.5 arm64,
Python 3.12.14, Dash 4.5.2, dash-bootstrap-components 2.0.4, Flask 3.1.3,
NumPy 2.5.5, pandas 3.1.2 and Plotly 7.2.0. The output says no browser was used
and worker socket connections were refused. No personal records are included in
this summary.

| Generated records | Included records | Valid plays | Skips | Overlong excluded | Library artists / songs / albums | Raw bytes | Cache bytes |
| ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| 10,000 | 9,799 | 8,783 | 1,016 | 201 | 20 / 160 / 60 | 2,165,641 | 3,710,181 |
| 100,000 | 98,011 | 87,935 | 10,076 | 1,989 | 200 / 1,600 / 600 | 21,892,520 | 36,338,257 |

Both sizes have six generated annual files, 2019-2024. The following selected
statistics are median (min-max), n=5 per cell; the JSON holds the individual
samples. Seconds are wall-clock seconds and MiB are per-worker peak RSS.

| Measure | 10,000 | 100,000 |
| --- | ---: | ---: |
| Cold selected startup phases, s | 0.512 (0.496-0.543) | 3.611 (3.579-3.785) |
| Warm selected startup phases, s | 0.152 (0.126-0.161) | 0.571 (0.543-0.664) |
| Cold pipeline phase, s | 0.386 (0.369-0.407) | 2.802 (2.770-2.932) |
| Warm dashboard construction, s | 0.138 (0.115-0.149) | 0.474 (0.448-0.569) |
| Peak RSS cold, MiB | 138.7 (133.2-169.7) | 412.9 (406.5-420.5) |
| Peak RSS warm, MiB | 126.2 (124.5-130.0) | 300.7 (292.3-320.2) |
| Peak RSS interaction worker, MiB | 161.0 (160.6-163.8) | 416.1 (401.0-433.6) |
| Artists tab first, s | 0.063 (0.057-0.068) | 0.110 (0.106-0.112) |
| Genres tab first, s | 0.037 (0.037-0.038) | 0.438 (0.426-0.451) |
| Lookup custom first, s | 0.185 (0.170-0.198) | 0.745 (0.722-0.763) |
| Lookup custom repeat, s | 0.027 (0.024-0.029) | 0.024 (0.023-0.025) |
| Genres custom first, s | 0.013 (0.013-0.014) | 0.143 (0.140-0.146) |
| Styles by plays first, s | 0.036 (0.036-0.037) | 0.418 (0.409-0.433) |
| Library songs first, s | 0.0036 (0.0034-0.0058) | 0.0145 (0.0130-0.0145) |
| Library songs search, s | 0.0014 (0.0013-0.0016) | 0.0016 (0.0016-0.0016) |
| Library songs time order, s | 0.0016 (0.0015-0.0019) | 0.0026 (0.0026-0.0029) |
| Library songs next page, s | 0.0017 (0.0016-0.0024) | 0.0027 (0.0026-0.0033) |

There were no recorded interaction errors. The 10k artist set had exactly one
page, so artist page changes were not measured. The saved previous-page calls
used constructed state after a different prior scenario, rather than a
validated consecutive navigation sequence; their timings are not reported as
real navigation. The review fix now checks a preceding next-page callback and
uses separate click triggers. The saved data cannot measure the fixed sequence.

Cold means no application cache, not a cold OS cache; warm is a fresh worker
using the cache from its preceding cold worker. Startup phase sums exclude
imports, process launch, final source recheck, server binding and browser work.
Notably, the first 10k cold import was 7.529 seconds and is excluded from that
startup sum. Interactions are Flask test-client server calls, not browser
journeys: tab samples may be shells and exclude cascades and rendering. The
first explicit library request may have warmed state; no browser, profile
handoff, real network, populated catalogue classifications or browser memory
were measured. Five samples cannot support tail-latency targets, and the compact
synthetic catalogue limits generalisation. The measured cold pipeline and first
custom Lookup are candidates for profiling, not demonstrated root causes.

## Catalogue Run Provenance

The supplied `/tmp/dashboard-catalogue-batch3.json` records the catalogue
profile, seed 68, 10,000 and 100,000 generated records, five repeats per size,
and the same custom UTC date range as the baseline. Its reported machine and
package versions match the saved baseline above; it says workers refused socket
connections and no browser was used. The result file was modified on 21
December 2026 at 15:38:42 +0000; that is not proof of when any particular
sample ran. The file does not record an exact command, execution timestamps,
revision, source hashes, dirty state, machine load or per-worker implementation.

The recorded dataset descriptions and first interaction-worker identity counts
are reproducible observations from the file, not latency measurements:

| Generated records | Annual files | Artist pool | Library artists / songs / albums | Raw bytes |
| ---: | ---: | ---: | --- | ---: |
| 10,000 | 6 | 100 | 100 / 800 / 200 | 2,220,932 |
| 100,000 | 6 | 1,000 | 1,000 / 7,996 / 2,000 | 22,388,720 |

The parent ran this concurrently with edits to the benchmark. Each measurement
uses a newly started worker that reads the script from disk; therefore workers
can load different code. The recorded interaction keys confirm a boundary:
all five 10k repeats and 100k repeats 1-2 lack `library:*:page-setup`, while
100k repeats 3-5 include that key for all three entity types. This is consistent
with the pagination review change, which added the setup callback and moved the
custom-period request after pagination. The file reports no interaction errors,
but that does not establish a uniform implementation or validate omitted work.

In particular, the 100k `next-page`, `previous-page`, and `custom-period`
five-sample aggregates combine different request sequences; `page-setup` has
only three samples. Do not treat those aggregates as results for either single
implementation, or as browser navigation. The final three samples' setup keys
identify a scenario signature, not a source hash or proof of the complete code
executed. Startup, memory and other interaction samples also lack per-worker
source provenance: even where the reviewed edit did not intentionally alter a
phase, the JSON alone cannot prove its full implementation or environment was
unchanged. Retain the file for diagnosis, but do not publish its timing or RSS
aggregates as a reproducible catalogue baseline or compare them as a controlled
change. The following results come from a separate rerun, not that mixed file.

For a defensible rerun, coordinate a frozen source snapshot before launching
any workers: record the base revision, complete dirty diff and untracked
benchmark files, and hashes of the benchmark and application source; do not
edit the snapshot until all processes exit. Record the exact command, date,
machine conditions and environment, use a new output path, and retain the raw
JSON and source manifest together. Verify all five interaction samples per size
have the expected scenario keys and no errors; check that each sample is from
the frozen source rather than relying on matching names. The current harness
does not record per-worker source hashes, so that assurance requires an
externally frozen snapshot or additional instrumentation. Rerun both sizes and
all repeats before reporting a catalogue baseline. Browser measurements remain
separate and require the browser protocol below.

## Frozen Catalogue Rerun

On 21 December 2026, between the pre-run check at 15:44:07 UTC and the
post-run check at 15:45:27 UTC, the following command ran from the benchmark
worktree, using its committed source at
`67eba43fc040e3778ff8662b27a5a7265aaacade`. The interpreter path below is
redacted; it was the existing parent worktree's `.venv/bin/python`:

```sh
/Users/<redacted>/Repos/SpotifyData/.venv/bin/python scripts/benchmark_dashboard.py --profile catalogue --sizes 10000,100000 --repeats 5 --json-out /tmp/dashboard-catalogue-batch3-frozen-67eba43.json
```

Git reported a clean tracked and non-ignored worktree and the same HEAD before
and after the run. The user coordinated a source freeze; there is no continuous
filesystem monitoring or per-worker source hash, so these checks do not prove
that no transient or ignored-file change occurred. The raw synthetic JSON has
SHA-256 `9e72207f3f48023c70fccbb2f88e47aef0f44407fa2fdb791c60cae8b4564780`.
It records Apple M4, 10 logical CPUs, 16 GiB RAM, macOS 15.5 arm64, Python
3.12.14, Dash 4.5.2, pandas 3.1.2, NumPy 2.5.5, Flask 3.1.3, Plotly 7.2.0 and
dash-bootstrap-components 2.0.4. The machine was on AC power at the pre-run
check; load averages were 2.30 / 2.48 / 2.64 before and 3.40 / 2.83 / 2.76
after. Background activity, power mode and storage details were not controlled
or recorded. No browser was used; workers refused network connections.

The generated counts match the catalogue dataset table above. Each size used
five sequential repeats with fresh processes for cold, warm and interaction
measurements, seed 68, and the 2021-01-01 to 2022-12-31 custom range. All ten
interaction workers report no errors; all contain setup, next and previous
page measurements for all three entity types. The following selected values
are median (minimum-maximum), n=5 per cell, rounded from the recorded results.

| Measure | 10,000 records | 100,000 records |
| --- | ---: | ---: |
| Cold selected startup phases, s | 0.539 (0.512-0.585) | 4.176 (3.893-4.482) |
| Warm selected startup phases, s | 0.151 (0.143-0.182) | 0.698 (0.684-0.823) |
| Peak RSS cold worker, MiB | 138 (136-140) | 421 (406-432) |
| Peak RSS warm worker, MiB | 130 (128-131) | 323 (310-341) |
| Peak RSS interaction worker, MiB | 166 (153-166) | 441 (422-445) |
| Artists tab first, s | 0.053 (0.051-0.067) | 0.103 (0.100-0.115) |
| Genres tab first, s | 0.038 (0.035-0.046) | 0.407 (0.388-0.466) |
| Lookup custom first, s | 0.209 (0.185-0.334) | 0.914 (0.898-0.941) |
| Lookup custom repeat, s | 0.025 (0.024-0.071) | 0.025 (0.024-0.026) |
| Genres custom first, s | 0.013 (0.013-0.018) | 0.149 (0.143-0.150) |
| Library songs first, s | 0.004 (0.004-0.012) | 0.022 (0.019-0.023) |
| Library songs search, s | 0.001 (0.001-0.005) | 0.003 (0.003-0.003) |
| Library songs time order, s | 0.002 (0.002-0.003) | 0.009 (0.008-0.009) |
| Library songs next page, s | 0.002 (0.002-0.003) | 0.008 (0.008-0.010) |
| Library songs previous page, s | 0.002 (0.002-0.003) | 0.009 (0.008-0.010) |

These are exploratory server-only results, not browser-visible latency. Cold
means no application cache, not cold OS caches; warm loads the immediately
preceding cold worker's cache. Startup is a sum of selected phases excluding
imports, process launch, final recheck, server binding and rendering. Callback
timings use Flask's test client and omit browser work, transport, complete
callback cascades and profile navigation. First library requests may already
benefit from earlier state; high-water RSS is per whole worker, not incremental
callback or browser memory. The synthetic catalogue lacks five-track eligible
albums, classifications and artwork. Five samples and uncontrolled machine
activity do not support tail percentiles, firm targets or causal conclusions.
At 100k, first custom Lookup is a candidate for profiling, not a proven root
cause; browser and catalogue refresh costs remain unmeasured.

## Reproducible server campaign

From this worktree, with dependencies already installed, run sequentially on an
otherwise idle machine. Use unique, non-existing output paths:

```sh
uv run python scripts/benchmark_dashboard.py --profile baseline --sizes 10000,100000 --repeats 5 --json-out /tmp/dashboard-baseline-batch3.json
uv run python scripts/benchmark_dashboard.py --profile catalogue --sizes 10000,100000 --repeats 5 --json-out /tmp/dashboard-catalogue-batch3.json
```

Five fresh-process repeats per size/profile are exploratory, not enough for a
tail percentile. If feasible, repeat the complete campaign on a second day and
record ordering and background activity. Record the exact revision, command,
date, power mode, machine load, storage and whether running natively; JSON
contains OS, CPU, RAM, Python and package versions. Retain the raw JSON and
report each sample, median and range, failures and sample counts. Review output
before sharing; it includes machine characteristics and synthetic names.

Both profiles use seed 68, 2019-2024 timestamps, a skew towards lower-numbered
artists and generated short and overlong records. The baseline intentionally
preserves the historical distribution: at least 20 artists, eight songs and
three random album assignments per artist. The catalogue profile uses at least
40 artists or `records // 100`, eight songs per artist, two shared album titles,
and a fixed four-song album assignment. It exercises artist-plus-album identity
and more library rows but deliberately has no five-track eligible albums;
library browsing includes them whereas album rankings may exclude them. Neither
profile is representative of every real history or a substitute for large
distinct-catalogue and populated-classification tests. Record actual analytical
and library identity counts in output, not just intended pool sizes. For a
larger stress case, only with coordinator approval, repeat at `--sizes 500000`
and account for generation time, storage and memory before starting.

The harness writes only generated exports and cache under an automatically
created temporary directory, deletes it by default and refuses worker network
connections. Do not supply private exports or use real listening data. The
worker guard is not a filesystem sandbox; the normal script does not install
the audit hook described in the older report. Do not use `--keep-work` unless
the generated files are needed for an approved synthetic-only investigation.

Each repeat deletes the synthetic application cache, runs a cold worker to
rebuild it, then separate warm and interaction workers. Cold means no valid
application cache, not a cold OS page cache. Warm loads the just-created cache;
filesystem cache is uncontrolled. Startup is a sum of selected phases after
imports, not time-to-ready. JSON records imports separately, phase timings,
cache size, current RSS at checkpoints and worker high-water RSS. Peak RSS is
whole-process memory, not allocation by an individual callback; no browser
memory is included. Dataset generation is outside timed phases and can itself
consume substantial memory.

The Flask test client measures a server request and response serialization,
not browser rendering, transport, full callback cascades or user-perceived
latency. Tabs are visited in navigation order, first and revisit; Lookup artist
and Genres custom/ranking callbacks are timed first and repeat. Library timings
run after those visits: artists, songs and albums each use first/repeat,
synthetic top-artist search, no-match search, time/name ordering, custom UTC
2021-01-01 to 2022-12-31 selection, and, if there are more identities than the
library page size, next and previous page. Pagination resets to the plays order,
validates the next response before issuing a separate previous click, and omits
the dependent step after a failure. First refers to the first explicit request in this
sequence, not necessarily a cold index: tab rendering or earlier requests may
already have warmed shared state. Search is literal and may match several
identities; report result counts separately if needed. Requests verify returned
page and basic status where applicable, but do not validate complete ordering or
identity correctness; correctness tests are separate. Page actions are omitted
when a second page cannot exist. Callback failures are recorded in JSON and
Markdown; absence of a measurement is not a zero. Response byte counts are in
individual JSON samples, not the Markdown summary. Library profile handoffs
are not simulated by the server harness.

## Bounded Browser Campaign

On 21 December 2026 between 16:01:57 and 16:03:49 UTC, ran:

```sh
uv run --no-sync python scripts/benchmark_dashboard_browser.py --sizes 10000,100000 --repeats 3 --json-out /tmp/dashboard-browser-150-final.json
```

The synthetic raw output is at that path (SHA-256
`d40d4e61852d1878a5929cbf530b009768d237b917437a2610f7043e83ec525f`);
it includes every sample and machine information. Base HEAD was `86acd46`;
the new browser script's Git blob was `85480053271e7a81d5027851559be11790a9ed90`
and the generator's was `577543400d18054a434142a3fabf330ec4abd99d`, checked
before and after. This is not continuous source monitoring. The prior smoke and
exploratory campaign are not included. Other machine activity, power and OS
caches were uncontrolled. Apple M4, 16 GiB, macOS 15.5 arm64, Python 3.12.14,
Playwright 1.66.1, headless Chromium 161.0.8219.4; application package
versions match the frozen server campaign above.

These observations used the browser script blob recorded above, not the later
revision that changes output publication and request validation. They have not
been recalculated with that revision.

The focused harness tests are opt-in for real Chromium. With browser
dependencies and Chromium already installed, run:

```sh
RUN_BROWSER_TESTS=1 uv run --no-sync pytest -q tests/test_benchmark_dashboard_browser.py
```

Without `RUN_BROWSER_TESTS=1`, the real-browser smoke test is skipped; the
other focused tests still run. The standalone benchmark command above is not
controlled by this test gate. The current runner publishes completed JSON
without overwriting an existing destination; it uses a temporary file in the
destination directory and requires hard-link support there.

Seed 68, catalogue profile: 10k generated records yielded 9,799 included,
8,783 valid, 1,016 skips and 201 overlong; 100k yielded 98,011, 87,935,
10,076 and 1,989 respectively. Valid-play artist/song/album counts were
100/799/200 and 1,000/7,992/2,000, not Library identity counts. Three
sequential cold/warm pairs per viewport and size, 24 independent server
workers and Chromium launches in total. Cold removes the synthetic application
cache; warm validates and loads the cache produced by the immediately preceding
cold worker. All use fresh browser contexts and processes; OS cache is not
cleared. Desktop 1440x900; mobile viewport 390x844 on the same desktop
machine, not a physical mobile device or mobile CPU emulation. Mobile sidebar
collapse is performed outside the timed journey.

Seconds below are all three samples in execution order; median and range can be
reconstructed from them. Server-ready starts just before process launch and ends
after the loopback server thread starts. It includes imports, pipeline/cache,
app construction and binding, but not browser launch or browser rendering; it
is not a full launcher measurement. First Library starts at the browser click
and ends after the expected artist status and 20 rows appear and two animation
frames run, including automatic scrolling to the status. The status is checked
inside the viewport. The browser verifies the expected text and count, not the
correctness of all 20 identities.

| Records / viewport / application cache | Server ready, s (3 samples) | First Library, s (3 samples) | Worker peak RSS, MiB (3 samples) |
| --- | --- | --- | --- |
| 10k desktop cold | 0.792 / 0.757 / 0.765 | 0.130 / 0.147 / 0.147 | 143.7 / 144.1 / 140.0 |
| 10k desktop warm | 0.395 / 0.402 / 0.398 | 0.130 / 0.131 / 0.131 | 135.6 / 139.5 / 138.0 |
| 10k mobile cold | 0.767 / 0.768 / 0.799 | 0.099 / 0.100 / 0.130 | 141.9 / 143.3 / 145.2 |
| 10k mobile warm | 0.403 / 0.398 / 0.403 | 0.114 / 0.115 / 0.099 | 135.7 / 136.6 / 141.4 |
| 100k desktop cold | 4.616 / 4.569 / 4.201 | 0.984 / 0.815 / 0.828 | 446.4 / 444.8 / 434.6 |
| 100k desktop warm | 1.889 / 0.967 / 1.004 | 0.875 / 0.857 / 0.800 | 339.3 / 364.3 / 340.0 |
| 100k mobile cold | 4.209 / 4.134 / 4.270 | 0.833 / 0.811 / 0.877 | 424.5 / 435.2 / 434.9 |
| 100k mobile warm | 1.036 / 0.984 / 0.959 | 0.819 / 0.798 / 0.815 | 320.9 / 342.5 / 359.9 |

Each worker subsequently switches to songs, moves to page 2 and back, and
submits a no-match search. For example, 100k desktop warm medians (min-max,
n=3) were 0.173 (0.171-0.210) s for songs, 0.189 (0.178-0.191) s for next,
0.182 (0.180-0.182) s for previous, and 0.147 (0.147-0.147) s for no-match.
The complete 10k and 100k action samples, and navigation-to-home samples, are
in the JSON. Home navigation uses Playwright wall time from `goto` through a
visible home tile and two subsequent frames; it includes assertion polling and
is not equivalent to the in-browser event timing. It excludes browser launch.

For Library actions, a capture-phase event listener starts `performance.now()`
at click or Enter; a mutation observer waits for the expected status, row count,
synthetic row text and, where applicable, a changed first row. It scrolls the
status into view and waits for two `requestAnimationFrame` callbacks, checking
again afterwards. Search input filling is excluded; Enter is timed. These are
frame-bound *paint opportunities*, not proof pixels reached a display, complete
visual stability, network idle, or completion of unrelated callbacks. The
checks do not validate all row identities, pixel visibility or all ranking
correctness. Automation, instrumentation, scrolling and frame cadence add
overhead; do not compare directly with Flask-only callbacks.

The measuring worker patches Python's `socket.socket.connect`,
`socket.socket.connect_ex`, and `socket.getaddrinfo` to allow loopback; the
connection methods also allow Unix-domain socket paths. It does not guard every
network API, native code or subprocess. Chromium uses request routing, blocked
service workers and WebSockets, a bound unlistening proxy and restricted DNS. These are layered
application-level controls, not an OS firewall. Each recorded run blocked two
URLs containing "bootstrap" and passed the original substring-based check;
the recorded counts do not establish their exact URLs. The current runner checks
the two exact expected URLs and rejects other blocked requests. Local dashboard
CSS was checked. The missing Bootstrap and icons change layout
and appearance from an online installation. Real history, metadata, artwork and
network services were not used. Worker high-water RSS includes the server,
imports, controller and journey through the last measurement but excludes
Chromium subprocesses; it is not incremental memory or total system memory. Browser memory was **not
measured**. Three samples, fixed ordering, synthetic identities and uncontrolled
load preclude tail estimates or conclusions about real-world performance. Lookup,
date/ranking changes, album browsing, profile handoff, catalogue refresh and
other tabs remain unmeasured by this browser campaign.

## Further Browser Follow-up (coordinator)

### Batch 5 Runner Status

The coordinator ran a **smoke**, not a representative performance campaign.
The raw synthetic results are currently at the ephemeral path
`/tmp/dashboard-browser-batch5-smoke.json`, SHA-256
`e1b9c071018379b883e66a309f57886ccacc06450ac09185fc4c422bc304f8d9`.
The coordinator reports that source was unchanged since the run. The current
Git blob hashes of the two benchmark scripts are
`772529018a3af1ab3e3fcfabd7c95155cce6afc5` for
`scripts/benchmark_dashboard.py` and `0653fa55cbcc38adb2e78a4a48877124da4e48e4`
for `scripts/benchmark_dashboard_browser.py`. These hashes identify those files,
not the entire application or an independently verified source snapshot. The
base was `5e258ae`; the JSON does not contain a full source manifest or exact run
time, command, system load, power or storage conditions.

The recorded configuration matches the first command below: seed 68, 1,000
generated records, one repeat, 120-second worker timeout and 1,200-second
scheduling deadline. The six synthetic files span 2019-2024. The worker samples
report 971 included records, 856 plays, 115 skips and 29 excluded overlong
records, with 42 artist, 282 song and 82 album analytical rows. These are not
Library identity counts. Seven independent scenarios ran in fresh cold/warm
worker pairs on desktop 1440x900 and mobile viewport 390x844: all 28 reported
success, no unavailable timings, scenario errors, browser errors or unexpected
network errors. Album scenarios asserted the two same-title artist identities
and five-track-eligible ranking entries. This establishes only the assertions in
this smoke, not complete correctness or a fix for the earlier missing panel.

The all-time song Lookup handoff times were 6.457 and 6.525 seconds for desktop
cold/warm, and 5.459 and 5.426 seconds for mobile cold/warm. These wall-clock
observations include automation and assertion overhead; their cause is unknown.
One observation per cell on this small synthetic dataset is not evidence of a
bottleneck, a target, variance, tail latency or representative performance. The
raw file contains the other individual timings and worker RSS values; it may be
removed by the operating system and should be retained separately if needed.

The JSON records Apple M4, 10 logical CPUs, 16 GiB RAM, macOS 15.5 arm64,
Python 3.12.14, Playwright 1.66.1, headless Chromium 161.0.8219.4, Dash 4.5.2,
pandas 3.1.2, NumPy 2.5.5, Flask 3.1.3, Plotly 7.2.0 and
dash-bootstrap-components 2.0.4. Mobile is a viewport, not mobile hardware.
Every run recorded the same two intentionally blocked CDN requests for the
Bootswatch stylesheet and Bootstrap icons; the missing resources change visual
layout. The loopback, proxy, DNS and request-routing restrictions are not an OS
sandbox or firewall. Enrichment was mocked, artwork disabled, and only generated
history was used; no personal history or provider data was used. Raw results
include machine characteristics and synthetic names, so review before sharing.
Browser process memory was not measured, OS caches were not cleared, and
background activity was not recorded. See the measurement limitations below.

### Batch 5 10,000-Record Pilot

The coordinator subsequently ran the published harness at commit
`9aeab0c40cc7e5e98e8800ac73908f223efaaf9e`; its benchmark script blobs are the
same two hashes recorded above. The ephemeral raw synthetic JSON is
`/tmp/dashboard-browser-batch5-pilot-10k.json`, SHA-256
`8ad6e4eedbc8a0b54cfcb7948ec0b84140db1e9e9855a94019454badf479eff5`.
The JSON does not itself record a source hash, full source manifest, exact command
or run time. Preserve the raw file separately if needed, and review its machine
details and synthetic names before sharing.

The recorded configuration was the browser profile with seed 68, 10,000
generated records in six files, one repeat, a 120-second worker timeout and a
900-second scheduling deadline. There were 9,799 included records (8,786 plays
and 1,013 skips) and 201 excluded overlong records; analytical outputs contained
102 artist, 809 song and 202 album rows. Seven independent scenarios, desktop
1440x900 and mobile 390x844 viewports, and cold/warm application cache pairs
produced 28/28 successes with no missing timings, scenario errors, browser errors
or unexpected network errors. Each run recorded the two expected blocked CDN
stylesheet/icon requests. The method, environment, offline limitations and
measurement caveats described for the smoke above also apply to this pilot.

Across all scenarios, observed server-ready wall time was 0.776-0.961 seconds
cold and 0.405-0.658 seconds warm. Whole Python worker peak RSS was
138.95-171.53 MiB; it is a process high-water mark, not incremental memory,
and excludes Chromium process memory. All-time song Lookup handoff times were
0.277 seconds desktop cold, 6.398 desktop warm, 5.712 mobile cold and 5.657
mobile warm. These include browser automation and assertions. The difference is
unexplained; one sample per cell cannot establish its cause, repeatability,
typical or tail performance, or a bottleneck. No optimisation or representative
performance claim follows. Blocked CDN styling changes the browser layout.

### Bounded Lookup Diagnosis (Batch 6)

In one exploratory session against application source at base `5a7fd7e`, without
running a browser, a synthetic-only Flask test generated the 1,000-record browser
profile (seed 68), processed it through the real pipeline with mock enrichment,
and called the real Lookup content callback for `Benchmark Artist One` and
`Benchmark Track One 0`. The first invocation's first and two repeat
request/response-serialization times, in seconds, were:

| Period | First | Repeat 1 | Repeat 2 |
| --- | ---: | ---: | ---: |
| All time | 0.0537 | 0.0147 | 0.0142 |
| Custom 30 June-1 July 2024 UTC | 0.0691 | 0.0136 | 0.0139 |

An immediate second invocation, run alongside other tests, returned all-time
0.0437 / 0.0151 / 0.0157 and custom 0.0764 / 0.0156 / 0.0151 seconds. Each
invocation used one Python process and the existing local interpreter, with
imports, generation, pipeline processing and tab construction outside the
measured requests. All-time requests precede custom requests; custom first
includes its first period calculation, unlike the browser journey where date
setup may already have warmed it. OS caches and concurrent load were
uncontrolled. Both invocations belong to the same exploratory session and
source, not independent campaign days or a before/after comparison. The samples
are not targets. The test verifies the exact song and artist, the Total Plays
card (two all-time, one custom), and the presence of three charts. It does not
exercise navigation, the browser, other simultaneous callbacks or rendering.
The pytest fixture blocks Python socket connection and DNS entry points; it is
not a filesystem or network sandbox.

The recorded browser timer starts before Playwright's `button.click()`, which
includes actionability and scrolling, then waits for the selected heading,
artist and play count, two animation frames, and repeats those assertions.
It therefore combines server callbacks, transport, browser layout/rendering,
automation, scrolling and polling. A deterministic mock-clock test confirms the
timer includes simulated delays in click, assertion calls and frame waiting.
It does not run Playwright or establish that any of those stages caused the
observed delay. The individual callback timings above are not a complete cascade
and cannot be subtracted from the prior browser samples. They do not prove which
browser stage caused the 5-6 second outliers. The single fast 10k sample also
cautions against assuming a fixed server cost.

No Lookup optimisation was made: the evidence does not establish a safe,
impactful change. The next action is a coordinator-approved, synthetic-only
browser trace or phase-instrumented rerun, separating click/actionability,
each Dash callback request and response, profile assertion polling and frame
waits, with timestamps on the same monotonic timeline. Preserve the existing
assertions and layered network restrictions. The browser worker patches Python
`connect`, `connect_ex` and `getaddrinfo` to allow loopback (and Unix-domain
socket paths for connections); Chromium separately uses a bound unlistening
proxy, restricted DNS, request routing to the dashboard origin, blocked service
workers and WebSockets. These controls are not an OS firewall and do not guard
every network API or native process. Compare the fast and slow runs, including
callback multiplicity, DOM/layout and focus/scroll changes, before deciding
whether the cause is application work or measurement overhead. Do not treat
the phase-instrumented timing as directly comparable without measuring its
overhead. Browser process memory remains unmeasured.

Reproduce the lightweight checks on both the untouched base and any proposed
optimisation, using the same installed interpreter and no personal history:

```sh
/Users/jackpalmer/Repos/SpotifyData/.venv/bin/python -m pytest -q -s tests/test_benchmark_dashboard_browser.py::test_synthetic_lookup_callback_timing tests/test_benchmark_dashboard_browser.py::test_lookup_timing_includes_click_assertions_and_frames
```

The tests above exist in this branch and must also be applied to a separate
base worktree for a before/after comparison. After coordinator approval, freeze
each source snapshot and run the same existing bounded browser command at each
revision with distinct output paths; this launches up to 28 workers and must not
be run concurrently with edits:

```sh
/Users/jackpalmer/Repos/SpotifyData/.venv/bin/python scripts/benchmark_dashboard_browser.py --sizes 1000 --repeats 1 --timeout 120 --max-runtime 1200 --json-out /tmp/dashboard-browser-lookup-before.json
/Users/jackpalmer/Repos/SpotifyData/.venv/bin/python scripts/benchmark_dashboard_browser.py --sizes 1000 --repeats 1 --timeout 120 --max-runtime 1200 --json-out /tmp/dashboard-browser-lookup-after.json
```

Run the first command in the frozen base worktree and the second in the frozen
candidate worktree. Check every scenario status and error before interpreting
the output; one sample per cell cannot establish variance, a general speedup,
or tail latency. The existing timer by itself still cannot explain a slow run.

Coordinate a source freeze and machine capacity with the parent before further
campaigns. Use an already-installed interpreter and Chromium; neither command
installs anything. Choose new output paths rather than overwriting the smoke.
From `/Users/jackpalmer/Repos/SpotifyData-batch5-bench`:

```sh
/Users/jackpalmer/Repos/SpotifyData/.venv/bin/python scripts/benchmark_dashboard_browser.py --sizes 1000 --repeats 1 --timeout 120 --max-runtime 1200 --json-out /tmp/dashboard-browser-batch5-smoke-rerun.json
/Users/jackpalmer/Repos/SpotifyData/.venv/bin/python scripts/benchmark_dashboard_browser.py --sizes 10000,100000 --repeats 1 --timeout 120 --max-runtime 3600 --json-out /tmp/dashboard-browser-batch5-pilot.json
```

The first command launches up to 28 browser workers for the 1,000-record smoke;
the proposed two-size pilot launches up to 56 workers and Chromium instances
sequentially, with 28 cold pipeline runs. Both are bounded by their scheduling
deadline, plus dataset generation, process cleanup and output overhead. Actual
wall time is unknown until measured. The previously proposed five-repeat
campaign launches 280 workers and 140 cold pipeline runs, five times the
proposed two-size pilot; it is not approved to run yet. The proposed pilot has
only one sample per cell and cannot estimate variance or tail latency. Run only
after smoke succeeds and the parent approves. Choose a
fresh output path. Raw output is published even when a scenario fails; inspect
every status, error and `unavailable_timings` before interpreting samples. A
failed smoke requires investigation, not treating partial output as success.
The runner exits nonzero if any run fails, times out or is unavailable, or a
success omits expected timings. The output includes machine details and
synthetic names; review before sharing.

Each size, viewport, repeat and scenario has a separate cold/warm pair of fresh
processes and contexts. Cold removes the application cache; warm attempts to
load that cold worker's cache, and reports failure if it was not produced. OS
caches and cross-worker resource state remain uncontrolled. A scenario failure
or subprocess timeout is recorded and later scenarios continue; actions dependent
on a failed step within the same scenario are unavailable. Worker-level failures
can discard earlier measurements within that worker. The JSON is written after
the entire campaign, so interruption can still lose results. The scenario and
cache order are fixed. At most 280 workers, a 900-second per-worker timeout,
and a 14,400-second scheduling deadline are accepted. `--max-runtime` is a
monotonic scheduling deadline: once reached, unstarted runs are recorded as
unavailable, and a running worker is limited by the lesser of the remaining
time and `--timeout`. Dataset generation and cleanup cannot be preempted by this
deadline, so it is not a hard wall-clock limit. All POSIX workers are started
in their own session; on timeout their process group is sent SIGKILL and the
direct worker is reaped. The orchestrator does not reap grandchildren;
descendants that deliberately leave the group are not guaranteed to be cleaned
up. Abrupt termination of the orchestrator itself can also leave children.
Scenario errors, browser errors and unexpected blocked URLs are retained in
separate result fields. Record a frozen source snapshot and its dirty diff, exact
command, date, machine load, storage and power conditions externally; no
per-worker source hash or continuous source monitoring is implemented.

The browser profile uses the catalogue generator with 20 fixed records replacing
20 random records: same-title albums by two synthetic artists, five distinct
qualifying tracks for each in both 2021 and 2024. The remaining albums have at
most four tracks. The small synthetic unit test checks ranking eligibility for
both album/artist identities and rejection of the four-track albums. Browser
album handoffs check the selected identity, the other artist's track is absent,
and both albums occur in rankings; the recorded smoke passed these assertions.
This profile is not directly comparable with the old catalogue profile.

Browser scenarios cover first/revisit Songs, all-time and custom song Lookup
handoffs, Genres ranking by plays and year selection, Library song pagination
and no-match search, and separate same-title album searches and handoffs.
They do not cover every tab, ordering mode, artist profile, repeat interaction,
custom transition while a Lookup selection is active, or populated categories.
Search filling and date setup are not timed. In particular custom Lookup times
the handoff *after* setting valid dates in Library, not the initial date change.
At the previous failed smoke, an invalid intermediate custom period yielded
empty Lookup options: `update_search_options` returns empty options on invalid
bounds and `prune_selections` clears selections not in those options. This is a
plausible explanation for a cleared selection, but not for the later missing
Lookup panel; neither a production bug nor a benchmark-only bug is established.
The new setup follows the valid-dates-before-handoff pattern in
`tests/browser/test_journeys.py`; a coordinator must reproduce and diagnose any
remaining failure before claiming a fix.

Browser action timings use Playwright wall time including click scheduling,
polling, two animation-frame opportunities and repeated assertions. They do not
prove pixels were displayed, complete visual stability, or all callbacks finished.
Server-ready spans process launch to the server thread starting; navigation-home
is separate and excludes browser launch. Neither is launcher-to-visible startup.
The selected year ranking asserts the generated unclassified qualifying-play
count, while other checks do not prove complete ordering or every row. Worker
peak RSS is a whole Python-process high-water mark including its controller and
server, not incremental memory; Chromium subprocess memory is unavailable. Mobile
is a viewport on the same host, not mobile hardware. Five repeats are exploratory,
not tail estimates. Network restrictions are application-level controls, not an
OS sandbox; Bootstrap CSS and icons are blocked, changing the visual layout.
Enrichment is mocked and artwork disabled. No personal data, provider traffic,
real classifications or catalogue refresh are measured.

Existing `tests/browser/test_library_journey.py` exercises synthetic desktop and
mobile functionality, not performance or these dataset sizes. Its commands and
network restrictions are in `tests/browser/README.md`. Do not interpret pytest
duration as a performance result. Future campaigns should retain the synthetic
generator, isolated working directory, real pipeline and app, and loopback-only
server/browser network restrictions used above. Existing browser
fixtures use a different tiny dataset and bypass launcher/cache, so their times
are not comparable to the server startup numbers. The bounded campaign above
covers only a subset of the following proposed protocol.

Before running, agree on the browser runner and capture Chromium/Playwright
versions, viewport, headless mode, server revision, machine, generated counts,
external resource policy and fresh/warm application, browser and OS cache
states. Use at least five independent processes/contexts per size and scenario;
report all samples, median/range, errors and timeouts. Avoid treating a reused
context as cold. Measure with a monotonic clock from the explicit action until
the correct, visible, updated result is present and two animation frames have
completed; distinguish this from network-idle and from server callback time.
Ensure a new result is actually observed, not stale text from a prior action.

Use identical documented controls and synthetic identities in each run:

- Startup: process launch to server ready and separately navigation to visible,
  populated initial content; cold and warm application cache, new context.
- Navigation: first tab visit and revisit, including callback cascades and plots;
  report desktop 1440x900 and mobile 390x844 independently.
- Lookup: select an observed artist, all-time then custom period and repeat;
  time through the visible profile, not merely the tab shell.
- Selection/ranking: change the shared date range and a ranking measure, wait
  for the selected period and actual updated results.
- Library: for each kind, first display, literal search and no matches, plays,
  time and name ordering, next and previous pages, period change, and profile
  handoff to Lookup or album profile and back. Verify the expected identity,
  page, period and row contents, including same-title albums by two artists.

Record browser and server process RSS separately and state whether samples are
current or high-water marks; Chromium comprises multiple processes, so document
which are included and avoid calling one renderer's RSS total browser memory.
Browser APIs, platform tools and profiling overhead can change measurements.
The available opt-in correctness fixtures intentionally block external
Bootstrap stylesheets; report this visual limitation, and do not weaken network
isolation to approximate production. The broader protocol remains incomplete.

## Interpretation

Compare identical revisions, seeds, scenarios and cache states, with raw sample
counts and server/browser scope kept separate. Profile the largest repeatable
phase or interaction, then rerun the same campaign after any focused change.
The old #68 results suggest profiling cold pipeline and first custom Lookup as
initial candidates, not proven current bottlenecks. Coordinate catalogue
refresh measurements with #62 separately; this offline campaign has no dump,
artwork or refresh. Do not assume prebuilt panels are expensive or impose firm
targets from these small, potentially noisy samples.
