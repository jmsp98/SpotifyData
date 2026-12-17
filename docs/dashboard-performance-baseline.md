# Dashboard performance baseline (issue #68)

This is a synthetic-only baseline for dashboard responsiveness, captured as one
run on one machine. It exists to measure before choosing optimisations. It sets
no performance targets, proposes no refactors and takes no browser timings.

## Status of these numbers

- All figures come from **one captured run** of `scripts/benchmark_dashboard.py`
  (reproduce command below). Each measurement was repeated three times in fresh
  processes within that run.
- The min and max values are the spread of those three repeats **in that run
  only**. They do not bound future runs. Variance across runs, machines and
  background load is expected, so re-run before comparing.
- The run had n=3 per measurement. That is too few for confidence intervals.
- No firm performance target is set. The figures are a reference for future
  comparisons, not a pass/fail threshold.

## What was measured

Each figure comes from `scripts/benchmark_dashboard.py`. Synthetic history is
generated in a temporary directory (seed 68), and each measurement runs in a
fresh Python process.

| Scenario | What is timed | Source of time |
| --- | --- | --- |
| Cold startup | Hash, Discogs lookup check, cache check, pipeline run, collecting outputs, cache save, dashboard constructor | Wall clock in the worker process |
| Warm startup | Hash, Discogs lookup check, cache check, cache load, dashboard constructor | Wall clock in the worker process |
| Tab change | Visibility callback plus lazy-render callback (layout shell only), first visit and revisit | Dash `/_dash-update-component` via Flask test client |
| Lookup | Artist lookup, all-time and custom range, first and repeat | Same endpoint |
| Date selection | Genres ranking with a custom range, first and repeat | Same endpoint |
| Ranking | Genres ranking, all time, two classification/measure pairs, first and repeat | Same endpoint |

Callback request bodies are built from the app's own `/_dash-dependencies`, so
the inputs and outputs match what the browser sends. Only the server round trip
is timed. "First" means the first call in a fresh process. "Repeat" means a
second identical call in the same process. Repeats do not prove a cache hit
unless the code path has a cache (see Limitations).

Memory is the process peak resident set size (`ru_maxrss`), and current RSS
after startup and after interactions, read with `ps`.

## Reproduce

Setup (offline, uses the lockfile; the `.venv` is gitignored):

```bash
uv sync --offline
```

Full baseline (about 40 seconds in the captured run; writes nothing into the
repository):

```bash
uv run python scripts/benchmark_dashboard.py --json-out /tmp/dashboard-baseline.json
```

Options: `--sizes 10000,100000` (default), `--repeats 3` (default),
`--timeout 900`, `--keep-work` (keep the synthetic datasets). `--json-out` must
name a file that does not exist.

Targeted checks:

```bash
uv run pytest tests/test_benchmark_dashboard.py
uv run black --check scripts/benchmark_dashboard.py tests/test_benchmark_dashboard.py
```

## Environment (captured run)

- Machine: Apple M4, 10 logical CPUs, 16.0 GiB RAM, macOS 15.5 (arm64).
- Python 3.12.14. Package versions were those installed in the offline `.venv`
  synced from `uv.lock`: dash 4.5.2, pandas 3.1.2, numpy 2.5.5, flask 3.1.3,
  plotly 7.2.0, dash-bootstrap-components 2.0.4. The lock lists two numpy
  versions (2.4.6 and 2.5.5) for different markers.
- Network: refused in every measuring process (socket entry points patched).
- Browser: not used.
- Not controlled: power state, thermal state, background load on the machine.

## Synthetic datasets and sample sizes

Both sizes have six yearly exports (2019 to 2024), a skewed artist distribution,
about 10% sub-threshold plays (skips) and about 2% overlong plays. Overlong
plays are kept out of `records_all`, and the two always reconcile to the number
generated.

| Generated plays | Raw export | `records_all` | Overlong | Valid plays | Expanded valid plays | Artist rows | Song rows | Album rows | Cache file |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10,000 | 2.17 MB | 9,799 | 201 | 8,783 | 8,783 | 20 | 160 | 60 | 3.7 MB |
| 100,000 | 21.89 MB | 98,011 | 1,989 | 87,935 | 87,935 | 200 | 1,600 | 600 | 36.3 MB |

Artist rows are small because the generator uses `records // 500` artists with
a floor of 20. Real histories will have far more artists and tracks, so these
figures do not extrapolate directly.

## Results (one captured run)

Medians over three fresh-process repeats, with the min and max of those repeats.
These describe this captured run only (see Status above). The full output is in
the JSON file from the reproduce command.

### Startup

| Size | Cold (no cache) | Warm (cache loaded) |
| --- | --- | --- |
| 10,000 | 0.453 s (0.451 to 0.513) | 0.104 s (0.104 to 0.106) |
| 100,000 | 3.924 s (3.869 to 3.956) | 0.421 s (0.414 to 0.432) |

Phase medians at 100,000 plays:

- Cold: pipeline run 3.282 s, dashboard constructor 0.363 s, cache save 0.230 s,
  hash 0.009 s, collecting outputs 0.010 s.
- Warm: dashboard constructor 0.328 s, cache load 0.075 s, cache check 0.008 s,
  hash 0.009 s.

At 10,000 plays, cold is pipeline 0.358 s, constructor 0.077 s, save 0.016 s.
Warm is constructor 0.093 s and load 0.009 s.

Module import took 0.21 to 0.24 s in every run. It is measured separately and
not included in these totals.

### Server callbacks (medians, seconds)

| Interaction | 10,000 plays | 100,000 plays |
| --- | --- | --- |
| Tab, first visit: Overview (layout shell) | 0.065 | 0.154 |
| Tab, first visit: Your Music in Full (layout shell) | 0.001 | 0.001 |
| Tab, first visit: Artists (layout shell) | 0.053 | 0.106 |
| Tab, first visit: Songs (layout shell) | 0.034 | 0.068 |
| Tab, first visit: Rediscover (layout shell) | 0.001 | 0.001 |
| Tab, first visit: Albums (layout shell) | 0.043 | 0.087 |
| Tab, first visit: Genres (layout shell) | 0.035 | 0.404 |
| Tab, first visit: Lookup (layout shell) | 0.001 | 0.001 |
| Tab, revisit, no-op (all tabs) | 0.000 | 0.000 |
| Lookup, artist, all time, first | 0.024 | 0.026 |
| Lookup, artist, all time, repeat | 0.041 | 0.024 |
| Lookup, artist, custom range, first | 0.166 | 1.057 |
| Lookup, artist, custom range, repeat | 0.024 | 0.024 |
| Date selection, Genres custom range, first | 0.012 | 0.117 |
| Date selection, Genres custom range, repeat | 0.012 | 0.140 |
| Ranking, genres by time, all time, first | 0.034 | 0.442 |
| Ranking, genres by time, all time, repeat | 0.034 | 0.412 |
| Ranking, styles by plays, all time, first | 0.034 | 0.438 |
| Ranking, styles by plays, all time, repeat | 0.052 | 0.401 |

Every interaction completed with no errors.

**What the tab rows measure.** A first-visit tab row times only the lazy-render
callback that builds that tab's layout shell (the page structure Dash sends
back), plus its visibility callback. It does not time the content callbacks
that fill the tab afterwards (for example, the Lookup results callback), and it
does not time browser rendering. A revisit returns the `no_update` path, about
499 bytes, in both sizes. It is a no-op, not a real revisit of content.

**Payload sizes, first-visit layout shell (bytes).** These were the same in all
three repeats of this run, because the synthetic dataset is deterministic.

| Tab first visit | 10,000 plays (run sample) | 100,000 plays (run sample) |
| --- | --- | --- |
| Lookup | 3,875 | 19,395 |
| Overview | 125,964 | 125,058 |
| Genres | 4,861 | 4,861 |
| Artists | 80,041 | 80,116 |

The Lookup shell is small because its results come from the separate
`lookup-content` callback, which the Lookup rows above measure. The shell is
larger at 100,000 plays than at 10,000 in this run, so do not read the 3,875
figure as a general Lookup payload size.

### Memory (MiB, one captured run)

| Size | After import (current RSS) | Cold peak, median (range) | Warm peak, median (range) | Warm, current RSS after startup | Interactions peak |
| --- | --- | --- | --- | --- | --- |
| 10,000 | 96.9 to 99.5 | 132 (129 to 133) | 123 (121 to 125) | 121.0 to 124.6 | 156.0 to 161.0 |
| 100,000 | 98.3 to 99.2 | 380 (371 to 383) | 266 (264 to 309) | 264.1 to 308.8 | 386.6 to 397.4 |

Peak values include the interpreter and all imports. Interaction runs also
reached 121 to 125 MiB (10,000) and 265 to 293 MiB (100,000) after startup, and
156 to 340 MiB after interactions.

## Distinction: server callbacks and browser experience

These are server-side callback timings through Dash's endpoint, driven by
Flask's test client in the same process. They include request parsing, callback
execution, layout construction and JSON encoding. They exclude:

- network transfer, HTTP server scheduling and browser concurrency;
- JavaScript, DOM updates, CSS and Plotly rendering;
- content callbacks triggered after a tab shell is shown, unless listed
  separately above;
- the sidebar navigation click, which is simulated by setting the active tab.

A real browser may be slower or faster. Until a browser timing is taken on a
local real export, do not present these numbers as user-perceived latency.

## Bottlenecks and what is not proven

Measured, not profiled:

1. **Lookup, custom range, first call (1.057 s at 100,000 plays in this run).**
   This is the largest single server callback measured. The repeat fell to
   0.024 s, so the first-call cost is consistent with the cache miss for a new
   range (`select_period` and building a `LookupTab`). That attribution is not
   profiled.
2. **Genres ranking, all time (0.40 to 0.44 s at 100,000 plays in this run).**
   This runs on each ranking change. The repeat is equally slow, so it is not a
   cache miss. It is the largest recurring cost measured, but not profiled.
3. **Startup at 100,000 plays.** Cold startup is dominated by the pipeline run
   (3.3 s of 3.9 s). Warm startup is about 0.42 s, mostly the dashboard
   constructor (0.33 s), with cache load taking 0.08 s. The constructor
   time is measured. Its cause is not known. The app builds the Genres period
   layout and registers every tab's callbacks eagerly, while most tab layouts
   are built lazily on first visit. Lazy panels are not proven to be the cause.

## Limitations

- **One captured run, n=3.** See Status above. Ranges describe this run only.
- **Not a browser measurement.** See the section above.
- **Single user, single process.** No concurrency, no real HTTP server, no
  multiple tabs.
- **Synthetic data.** Real history has far more artists, tracks and albums, and
  real album metadata. Rankings and Lookup cost may scale differently.
- **No Discogs dump.** The temporary directory has no masters dump, so
  enrichment reports "no dump" and matched classifications are empty (Genres
  coverage 0%). Enrichment and classification costs are therefore not
  represented. The Discogs warning is expected in these runs.
- **Artwork disabled.** The artwork service is not constructed, so no TheAudioDB
  requests are made.
- **Not covered:** song Lookup, Rediscover content callbacks, Overview and Music
  in Full detail callbacks, year-period selection, and the Genres measure-only
  switch. These can be added to the interaction list if needed.
- **Repeats are not cache evidence for ranking.** The Genres ranking has no
  cache, so its "repeat" is a second identical call. Only the Lookup custom
  range (an LRU of size 4) has a cache whose hit is visible in the repeat.
- **Cold does not mean disk-cold.** The operating system file cache is warm in
  every run, so cold reflects the in-process pipeline, not first read from disk.
- **Interaction "first" means first in a fresh process.** Each interaction
  process starts with no caches, so "first" is first since launch.
- **Tab change is two callbacks summed.** The visibility and lazy-render
  callbacks are timed together, as one number. It is a layout-shell cost only.
- **Small sample.** Three repeats per measurement, in one run. The ranges shown
  are min/max of those three, not confidence intervals.
- **Peak RSS is per process** and includes the interpreter and imports. After
  imports, current RSS was about 97 to 100 MiB, so peak figures overstate the
  dashboard's own memory by roughly that much.
- **Issue #62 (background catalogue work)** has not yet been coordinated with
  this baseline. No #62 work is measured here.

## Evidence-based next action

Highest-impact next step: profile the 100,000-play Lookup custom-range miss and
the Genres ranking with `cProfile`, using the same synthetic data. Change only
the function that dominates. The Lookup first call was about 1.06 s in this run,
and the Genres ranking about 0.4 s on each change. Neither is attributed yet.

Do not add caching or restructure the tabs until the profile shows where the
time goes. Do not treat the lazy panels as a proven problem; the constructor
cost (0.33 s) is the number to explain first.

No targets are set. Re-run the benchmark on the same machine before and after
any change, and compare the results with the understanding that run-to-run
variance is expected.

Before any optimisation is claimed to help users, take a browser timing with a
local real export (kept under `data/`, never committed) and compare it with
these server-side numbers. That browser timing has not been done.
