# Dashboard responsiveness baseline (#68)

## Scope and reproduction

Measured `origin/main` at `a766df1` before any changes in this branch, on 21
December 2026. No optimisations were applied. Run from the repository root:

```sh
uv run python scripts/benchmark_dashboard.py --sizes 10000,100000 --repeats 3 --json-out /tmp/dashboard-baseline.json
```

The output file must not already exist. The script creates and deletes its own
temporary working directory; its `data/` is generated, not the repository's
`data/`. The workers refuse network connections. Do not pass real history to
benchmark helpers or use `--keep-work` for private data. The optional JSON
contains synthetic names, generated output sizes and machine details; check any
results before sharing. The first measurements below are from the existing
benchmark before the worker invocation guard was added; the guarded rerun and
per-run aggregate measurements are recorded later in this report.

Apple M4, 10 logical CPUs, 16 GiB RAM, macOS 15.5 arm64, Python 3.12.14;
Dash 4.5.2, pandas 3.1.2, NumPy 2.5.5, Flask 3.1.3, Plotly 7.2.0,
dash-bootstrap-components 2.0.4. Three sequential repeats per size, fresh
process per cold, warm and interaction run. Other machine activity was not
controlled. Times use `perf_counter`, seconds as median (minimum-maximum).
Small sample sizes are not tail-latency estimates.

Seed 68 generates six annual files across 2019-2024. The 10k set has 20
artists, 160 songs and 60 album/artist rows; 8,783 valid plays, 1,016 skips and
201 overlong records. The 100k set has 200 artists, 1,600 songs and 600
album/artist rows; 87,935 valid plays, 10,076 skips and 1,989 overlong records.
Each uses synthetic artist/track/album names and no catalogue dump or artwork
service. This relatively small, repetitive catalogue and the generated play
distribution are not representative of every history.

## Startup and memory

Cold means no **application pipeline cache**, not a cold OS filesystem cache;
warm loads the cache made immediately beforehand. Neither run flushes OS caches.
The measured startup is the **sum of selected server phases** after imports:
source hash, enrichment inspection, cache check, pipeline run, output collection
(`collect_outputs_s`) and cache write on cold runs, or cache load on warm runs,
and app construction. It omits process creation, imports, a final
source recheck, artwork setup, socket binding, browser launch and rendering. It
is not time-to-ready. Imports were recorded separately: cold 10k samples were
11.461, 0.254 and 0.458 s; warm 10k 0.352, 0.320 and 0.573 s. Cold 100k
imports were 0.296, 0.238 and 0.237 s; warm 100k 0.312, 0.297 and 0.259 s.
The first import outlier was not investigated and must not be discarded when
thinking about actual launches.

| Server phases or peak process RSS | 10k | 100k |
| --- | ---: | ---: |
| Cold startup, s | 0.655 (0.624-0.685) | 3.942 (3.816-4.995) |
| Warm startup, s | 0.186 (0.178-0.250) | 0.566 (0.555-0.567) |
| Cold pipeline, s | 0.497 (0.470-0.528) | 3.027 (2.975-4.011) |
| Cold dashboard construction, s | 0.133 (0.132-0.136) | 0.636 (0.556-0.689) |
| Cold cache write, s | 0.018 (0.016-0.019) | 0.263 (0.258-0.270) |
| Warm dashboard construction, s | 0.171 (0.159-0.229) | 0.457 (0.456-0.461) |
| Warm cache load, s | 0.012 (0.011-0.015) | 0.082 (0.079-0.084) |
| Cold peak RSS, MiB | 136 (135-158) | 384 (365-410) |
| Warm peak RSS, MiB | 126 (125-128) | 291 (283-296) |
| Interaction-process peak RSS, MiB | 162 (155-166) | 378 (375-388) |

Phase medians need not sum to the median total. Peak RSS is the worker's
high-water mark, including imports and, for interactions, all measured
callbacks; it is not incremental allocation or browser memory. The synthetic
pipeline caches were 3,710,181 and 36,338,257 bytes respectively.

## Server interactions

These are Flask test-client calls to Dash callbacks, not browser journeys or
network timings. Tab changes sum the visibility and lazy-render callbacks;
revisits use a populated rendered-tabs store. They omit the navigation callback,
other callbacks triggered by a change, client rendering and layout work. Some
first-visit tabs return only shells and require subsequent callbacks. Lookup and
Genres timings each represent one callback, with repeated requests in the same
process after visiting the tabs in navigation order. The selected custom period
is 1 January 2021 through 31 December 2022 inclusive. All requests returned
without recorded errors. Times are median (min-max), seconds, n=3.

| Server callback | 10k | 100k |
| --- | ---: | ---: |
| First Artists tab | 0.083 (0.072-0.101) | 0.118 (0.117-0.120) |
| First Songs tab | 0.071 (0.061-0.081) | 0.075 (0.073-0.075) |
| First Albums tab | 0.064 (0.059-0.099) | 0.185 (0.179-0.185) |
| First Genres tab | 0.045 (0.045-0.069) | 0.437 (0.422-0.448) |
| First Overview shell | 0.001 (0.001-0.001) | 0.001 (0.001-0.001) |
| First Lookup shell | 0.001 (0.001-0.002) | 0.001 (0.001-0.001) |
| Revisit tabs, across all tab medians | <0.001-0.001 | <0.001-0.001 |
| Lookup artist, all time, first / repeat | 0.146 / 0.049 | 0.058 / 0.027 |
| Lookup artist, custom, first / repeat | 0.286 / 0.028 | 0.809 / 0.025 |
| Genres custom period, first / repeat | 0.014 / 0.016 | 0.155 / 0.122 |
| Styles by plays, all time, first / repeat | 0.043 / 0.041 | 0.445 / 0.493 |
| Genres by time, all time, first / repeat | 0.099 / 0.039 | 0.449 / 0.432 |

For Lookup, custom-period first ranges are 0.215-0.325 s (10k) and
0.806-0.812 s (100k); repeat ranges 0.026-0.038 and 0.025-0.026 s. For the
100k custom Genres selection, first/repeat ranges are 0.154-0.156 and
0.122-0.161 s. For 100k styles-by-plays, first/repeat ranges are 0.444-0.456
and 0.467-0.496 s; for genres-by-time, 0.438-0.469 and 0.430-0.454 s.
The benchmark output includes the full list and all ranges.

No Discogs classifications were supplied, so rankings measured the unclassified
path, not populated category rendering or sorting. Changes to a shared period in
the browser may trigger several additional callbacks. The callback benchmark
does not simulate that cascade. Repeated custom Lookup is substantially faster
here, but that does not establish behaviour for different searches or periods.

## Findings and follow-up

At 100k the pipeline is the largest measured cold-start phase, while app
construction dominates the measured warm phases. The largest measured single
interaction is first custom-period Lookup; all-time Genres ranking stays around
0.43-0.49 s even on repeat. These are candidates, not profiles or proof of root
cause. Tabs are already lazy-rendered: these results do not support claiming
that prebuilt panels are the bottleneck.

Highest-impact next action: profile the cold pipeline and the first custom
Lookup at 100k, then verify any focused change against this same synthetic
baseline and end-to-end browser measurements. With only three samples per set
and uncontrolled machine activity, these observations are weak and tentative,
not evidence for firm targets, confidence intervals, or tail latency. The
guarded rerun below illustrates the variability. Collect more runs under
controlled conditions and use representative synthetic cardinalities before
setting any quantitative target.

Browser-visible startup, tab changes, period cascades, ranking controls,
rendering and browser memory are **unavailable pre-merge** in this report.
Coordinate with the parallel browser work before merging and rerun those
journeys on the merged revision with installed Chromium, synthetic-only input,
documented cache state, sample counts and time-to-visible definitions. Do not
infer them from these server numbers. Coordinate with #62: this baseline has no
dump, classification refresh, background preparation or refresh resource
usage; measure synthetic cold/warm launch overhead and refresh/interruption
memory and time separately when that work is available. These omissions remain
open acceptance coverage, not zero-cost results.

## Guarded rerun and per-run aggregates

Reran the same command after the worker invocation guard, on the same software
and machine class described above. No application optimisation was made. The
guard is an accidental-invocation check, not an operating-system sandbox. The
regression test separately runs the orchestrator and workers from injected
temporary directories with generated history. It seeds an invalid synthetic
cache in the actual worker cwd, verifies that cold processing replaces it, then
corrupts the resulting cache and verifies that warm processing rejects it before
restoring it. A Python audit hook in the test is configured to record and reject
`open`, `os.listdir` and `os.scandir` events whose lexical absolute path is under
the repository `data/` or the synthetic caller's `data/`. A **test-only wrapper**
runs a preflight before starting benchmark code in the test orchestrator and
each worker: it checks that a read of a synthetic caller file is blocked and
compares the loaded blocked-root strings to the expected lexical repository
`data/` root. A negative test removes that root and confirms the preflight
fails; disabled and shadowed `sitecustomize` are also tested. These checks do
not open or inspect the real repository data path.

This is not a filesystem sandbox or proof of zero access: Python audit hooks do
not report `stat`/`exists`, the lexical check does not resolve symlinks, and
native or uninstrumented processes may bypass the hook. The synthetic preflight
shows that the hook rejects that synthetic `open` and that the expected root is
configured, not that every real-data access route is blocked. The test's paths
and cwd isolate the normal relative input and cache paths by construction; the
hook checks only the listed Python audit events, not every possible access. The
normal benchmark uses its generated temporary tree but does not install the
test-only hook or wrapper and does not perform this preflight.

The following are non-identifying raw aggregate observations in execution order,
rounded to 3 decimal places. They contain no personal records, paths, hostnames,
or machine identifiers. Each cold, warm and interaction entry is a separate
process; each row's three values correspond to repeats 1, 2 and 3. No browser
was started. The guarded rerun has notably higher 100k timings than the first
run; unmeasured machine activity and other noise make causation unknown, so it
is not evidence of a regression caused by the guard.

| Measure | 10k runs 1 / 2 / 3 | 100k runs 1 / 2 / 3 |
| --- | --- | --- |
| Cold selected phases, s | 0.973 / 0.661 / 0.722 | 7.035 / 5.787 / 4.935 |
| Warm selected phases, s | 0.238 / 0.173 / 0.206 | 0.982 / 0.787 / 1.016 |
| Cold imports, s | 0.678 / 0.342 / 0.314 | 0.452 / 0.438 / 0.323 |
| Warm imports, s | 0.386 / 0.323 / 0.355 | 0.428 / 0.357 / 0.552 |
| Cold pipeline, s | 0.759 / 0.496 / 0.559 | 5.637 / 4.660 / 3.879 |
| Cold collect outputs, s | 0.003 / 0.003 / 0.002 | 0.016 / 0.012 / 0.013 |
| Cold build dashboard, s | 0.179 / 0.141 / 0.137 | 0.889 / 0.782 / 0.704 |
| Cold cache write, s | 0.029 / 0.019 / 0.021 | 0.478 / 0.317 / 0.326 |
| Warm build dashboard, s | 0.221 / 0.158 / 0.183 | 0.803 / 0.655 / 0.836 |
| Warm cache load, s | 0.012 / 0.012 / 0.014 | 0.146 / 0.106 / 0.149 |
| Cold peak RSS, MiB | 140.953 / 132.781 / 137.219 | 401.594 / 420.266 / 396.859 |
| Warm peak RSS, MiB | 130.359 / 123.766 / 126.578 | 299.500 / 304.016 / 327.312 |
| Interaction peak RSS, MiB | 162.359 / 161.141 / 163.641 | 431.359 / 423.375 / 385.359 |
| Artists tab first, s | 0.121 / 0.095 / 0.089 | 0.184 / 0.184 / 0.317 |
| Songs tab first, s | 0.077 / 0.054 / 0.078 | 0.176 / 0.128 / 0.121 |
| Albums tab first, s | 0.134 / 0.072 / 0.128 | 0.310 / 0.258 / 0.356 |
| Genres tab first, s | 0.076 / 0.073 / 0.055 | 0.707 / 0.595 / 0.896 |
| Lookup all-time first, s | 0.103 / 0.066 / 0.089 | 0.082 / 0.082 / 0.104 |
| Lookup all-time repeat, s | 0.042 / 0.035 / 0.044 | 0.045 / 0.041 / 0.051 |
| Lookup custom first, s | 0.274 / 0.238 / 0.258 | 1.603 / 1.210 / 1.445 |
| Lookup custom repeat, s | 0.034 / 0.036 / 0.036 | 0.063 / 0.038 / 0.042 |
| Genres custom first, s | 0.018 / 0.018 / 0.018 | 0.283 / 0.210 / 0.277 |
| Genres custom repeat, s | 0.018 / 0.017 / 0.016 | 0.210 / 0.161 / 0.265 |
| Styles by plays first, s | 0.051 / 0.046 / 0.049 | 0.881 / 0.574 / 0.681 |
| Styles by plays repeat, s | 0.056 / 0.048 / 0.048 | 0.882 / 0.625 / 0.781 |
| Genres by time first, s | 0.081 / 0.077 / 0.079 | 0.912 / 0.582 / 0.681 |
| Genres by time repeat, s | 0.051 / 0.047 / 0.053 | 0.786 / 0.592 / 0.750 |

### Final guard rerun

After adding the audit-log check, the same command was run once more. The
following selected per-run aggregates are in execution order; startup and
interactions use the same definitions and units as above. All callback errors
were empty. No browser was started.

| Measure | 10k runs 1 / 2 / 3 | 100k runs 1 / 2 / 3 |
| --- | --- | --- |
| Cold selected phases, s | 0.604 / 0.790 / 0.684 | 4.851 / 5.121 / 4.790 |
| Warm selected phases, s | 0.141 / 0.211 / 0.257 | 0.730 / 0.788 / 0.718 |
| Cold imports, s | 0.261 / 0.384 / 0.413 | 0.341 / 0.279 / 0.354 |
| Warm imports, s | 0.288 / 0.361 / 0.413 | 0.263 / 0.396 / 0.273 |
| Cold pipeline, s | 0.443 / 0.637 / 0.479 | 3.880 / 4.119 / 3.796 |
| Cold collect outputs, s | 0.002 / 0.002 / 0.003 | 0.014 / 0.021 / 0.014 |
| Cold peak RSS, MiB | 134.266 / 136.594 / 139.219 | 399.922 / 395.000 / 385.609 |
| Warm peak RSS, MiB | 125.750 / 127.359 / 128.688 | 308.703 / 292.016 / 295.062 |
| Interaction peak RSS, MiB | 161.547 / 162.281 / 162.422 | 408.031 / 397.094 / 418.781 |
| Lookup all-time first, s | 0.078 / 0.112 / 0.074 | 0.065 / 0.094 / 0.057 |
| Lookup custom first, s | 0.353 / 0.258 / 0.268 | 1.022 / 1.046 / 1.033 |
| Lookup custom repeat, s | 0.050 / 0.033 / 0.029 | 0.029 / 0.046 / 0.040 |
| Genres custom first, s | 0.022 / 0.017 / 0.016 | 0.184 / 0.242 / 0.198 |
| Styles by plays first, s | 0.074 / 0.053 / 0.047 | 0.573 / 0.573 / 0.536 |
| Styles by plays repeat, s | 0.052 / 0.074 / 0.044 | 0.615 / 0.620 / 0.719 |
| Genres by time first, s | 0.101 / 0.091 / 0.072 | 0.618 / 0.508 / 0.680 |
| Genres by time repeat, s | 0.066 / 0.059 / 0.047 | 0.559 / 0.538 / 0.587 |

The repeated measurements, including the first table, are tentative exploratory
evidence; they do not resolve browser-visible performance or catalogue refresh
costs.
