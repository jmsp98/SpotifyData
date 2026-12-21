# Synthetic album-run microbenchmark

This supplements the server-callback baseline in [dashboard-benchmark-68.md](dashboard-benchmark-68.md)
for #68 and #72. From the repository root, with the project dependencies already
installed, run:

```sh
uv run --offline python scripts/benchmark_album_runs.py --sizes 6000,30000 --repeats 3
```

No input files, cache, browser, server, artwork or network are used. Each frame
is generated in memory: chronological one-minute qualifying plays, two artists
sharing an album title and three track names. The interrupted pattern alternates
artists every play, producing no runs. The triples pattern alternates every three
plays, producing one run per triple, half belonging to the selected album and
artist. Sizes must be multiples of six; run-heavy large histories can be slow.
The benchmark checks those counts, distinct track ordering and the profile count.
The distribution is deliberately artificial: neither case estimates real usage.

## Lightweight smoke measurement

On 21 December 2026, the following smoke measurement used the offline project
environment, no application cache,
and one sequential sample per case, on an Apple M4 with 10 logical CPUs and
16 GiB RAM, macOS 15.5 arm64, Python 3.12.14 and pandas 3.1.2. Machine activity
was not controlled. No browser or application server was started.

```sh
uv run --offline python scripts/benchmark_album_runs.py --sizes 600,3000 --repeats 1
```

| Records | Pattern | All / selected runs | Detection, s | Profile, s |
| ---: | --- | ---: | ---: | ---: |
| 600 | interrupted | 0 / 0 | 0.0031 | 0.0071 |
| 600 | triples | 200 / 100 | 0.0118 | 0.0156 |
| 3,000 | interrupted | 0 / 0 | 0.0033 | 0.0082 |
| 3,000 | triples | 1,000 / 500 | 0.0492 | 0.0665 |

The deep input-frame sizes were 114,132 and 570,132 bytes, respectively; the
peak RSS over the whole process was 150.1 MiB in that single historical run.
RSS depends on the machine and process environment and can vary between runs;
this figure is not a per-case measurement or a reproducible memory target.
These are one-sample smoke results, not cold/warm application startup, a profile,
or statistical evidence.
At 3,000 records the triple-heavy workload was slower than the interrupted
workload at the same size; this supports investigating run density, not claiming
that the group loop is the measured cause or that real histories behave so.
No production algorithm was changed.

Each sample times `calculate_album_runs` over the full frame, followed by
`render_album_profile` for one album/artist pair over the same full frame. The
profile timing includes a fresh run calculation and component construction,
but excludes the subsequent JSON serialisation used to validate the result.
The first sample is not a cold application launch, and later samples are not
independent processes. Output lists all elapsed times, medians, input-frame deep
memory and a single process high-water RSS across *all* cases, including imports
and validation; RSS is not per-case or incremental memory. OS caches and other
machine activity are uncontrolled. Compare changes on the same machine and
report individual samples, versions and workload, not just the median.

The full profile presently calculates runs for **all** albums in the selected
period before filtering by `(albumName, artistName)`. Filtering input to the
selected album first would be incorrect: another album's qualifying play can
interrupt a run. Repeated profiles redo this work. The triple-heavy case also
exercises the Python loop per qualifying group. These are inspection-based
performance hypotheses, not evidence that either dominates browser latency.
Do not set a responsiveness target or infer a speedup from this microbenchmark.

The existing #68 benchmark measures selected Flask callback requests, not
browser rendering or a full change cascade. It currently exercises song-library
search, sort, next-page and custom-period callbacks, but not album or artist
library interaction costs. The #72 library returns bounded pages and includes
short-only albums independently of the five-distinct-track ranking policy; see
[album-ranking-policy.md](album-ranking-policy.md). Browser-visible startup,
search, paging, album handoff and period change still require separately
scheduled synthetic browser measurements with an already installed browser.
The highest-value follow-up is to compare those journeys and this microbenchmark
at representative record *and* catalogue cardinalities before selecting an
optimisation or a target.
