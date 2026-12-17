# Discogs releases: later-window benchmark

Issue #38 research follow-up, 17 December 2026. This is a bounded-window
benchmark extending the [prefix benchmark](discogs-release-index-benchmark-38.md),
not an implementation or completion of the broader song-first matching issue.
Issue #38 also calls for representative benchmarking, index lifecycle and update
evaluation, matching and correction, and accuracy and coverage evaluation; those
remain outside this measurement. No network or personal listening history was
used for the benchmark. Source: local `discogs_20261201_releases.xml.gz`,
11,416,941,228 bytes, opened read-only. No full index was built.

## Method and safety

The benchmark now accepts `--skip`: it decompresses and parses from the start,
discards the first 900,000 complete releases, then indexes the next 100,000.
It does not seek within gzip. The scan is capped at one million releases and
the index at 200,000; the run records scanned and indexed counts separately,
including when the input ends early. XML and gzip read-ahead may read beyond
the last indexed record. Only a small SQLite database is written, in a new
UUID-named path under the worktree; failures leave partial outputs in place.

SQLite temporary sort storage and rollback journals are in memory for the new
run, unlike the original prefix run. A crash may leave a corrupt or partial
database. The 10 GiB free-space floor is checked before work, every 100 scanned
releases, and during index creation, but is not a reservation: another process
or a single large write could cross it between checks. Peak temporary disk was
not measured. OS paging, other processes, SQLite behaviour and temporary
storage can also affect disk and memory use. Each invocation writes a new
retained database, so do not repeat it without checking disk headroom.

Reproduce on a Mac with Python 3.11+ (only 3.12.14 tested), sufficient memory
and **more than** 10 GiB free; the floor is a stop check, not a budget:

```sh
/usr/bin/time -l python3 scripts/benchmark_discogs_releases.py --dump /absolute/path/to/discogs_20261201_releases.xml.gz --skip 900000 --limit 100000
```

`/usr/bin/time -l` is macOS-specific. Test the sampling and schema without a
real dump or network: `python -m pytest -p no:cacheprovider tests/test_benchmark_discogs_releases.py`.
The tests use synthetic gzip and SQLite data, including temporary disk databases
for CLI tests. They check the original fixture and indexed queries, window
boundaries and skipped rows, CLI limits, failure retention, short inputs, disk
checks during skipping, and invalid root/children.

## Results

One run on the local Mac, Python 3.12.14; wall time includes sequential scanning
of the skipped portion. The system cache was not controlled. The compressed
byte count is from the underlying file's position, including gzip read-ahead.
Available disk before the run was 35,503,424 KiB as reported by `df -k`; after
was 36,060,700,672 bytes as reported by the script. Neither is peak disk use.

| Measure | Result |
| --- | ---: |
| Releases scanned / indexed | 1,000,000 / 100,000 |
| Compressed bytes read including read-ahead | 701,890,600 |
| Scan, parse and insert | 65.598 s |
| Nine secondary indexes | 2.476 s |
| Total including counts and queries | 68.117 s |
| Process real / user / system time | 68.15 / 65.71 / 0.83 s |
| Maximum resident set size, `/usr/bin/time -l` | 87,375,872 bytes (83.33 MiB) |
| SQLite database | 240,660,480 bytes (229.51 MiB) |

The retained database is
`data/discogs/release-benchmark-74e11f3bcf0946bdbfe9332202ad163a.sqlite3`.
It is a benchmark artefact, not a complete or production index.

| Stored rows | Prefix: releases 1-100,000 | Later: releases 900,001-1,000,000 |
| --- | ---: | ---: |
| Releases | 100,000 | 100,000 |
| Positive master ID | 81,861 | 69,768 |
| Zero master ID | 18,139 | 30,232 |
| Tracks, including headings and nested tracks | 565,403 | 767,841 |
| Nested tracks | 2,608 | 12,193 |
| Release credits | 432,873 | 602,161 |
| Track credits | 574,000 | 791,669 |
| Genre tags | 108,789 | 130,288 |
| Style tags | 197,274 | 184,660 |

Credit and tag counts are rows, not distinct values. The previous prefix database
was 176,443,392 bytes and its indexed load took 9.085 s; the scan times are not
directly comparable because the later run also parses 900,000 skipped releases,
and the journal mode and cache state differ.

The same warm exact-equality `count(*)` measurements as the prefix are used:
100 values in table order per field, index search verified by `EXPLAIN QUERY
PLAN`, p95 nearest-rank. Values are not printed. These are not end-to-end
matching or cold-cache latencies.

| Field | Mean ms | p95 ms |
| --- | ---: | ---: |
| Release title | 0.0057 | 0.0061 |
| Positive master ID | 0.0039 | 0.0041 |
| Track title | 0.0212 | 0.1322 |
| Credit name | 0.0054 | 0.0071 |

Both windows are early in the dump relative to its 11.42 GB compressed size,
are deliberately selected, and are not random or demonstrated representative.
The differing row densities illustrate why simple prefix-based extrapolation is
unsafe; they do not establish population variability. The source was not read to
EOF, so neither the complete XML nor gzip checksum was verified. No full-build
disk/time estimate, peak disk use, matching accuracy, source coverage, or
production feasibility is established. The original schema limitations still
apply; the measurements are not a matching policy or a recommendation to build a
full index.
