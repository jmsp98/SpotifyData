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
results before sharing. The measurements below are from the existing benchmark,
before the worker invocation guard was added; that guard does not change the
measured operations.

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
source hash, enrichment inspection, cache check, pipeline and cache write or
cache load, and app construction. It omits process creation, imports, a final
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
baseline and end-to-end browser measurements. As provisional investigation
goals, aim to reduce the 100k median cold pipeline below 3.0 s and first custom
Lookup below 0.8 s without increasing peak RSS or changing results; these are
comparative starting points, not user-facing SLOs or statistically established
targets. Re-measure with more runs and representative synthetic cardinalities
before setting targets.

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
