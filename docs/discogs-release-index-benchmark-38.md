# Bounded Discogs release index benchmark

The later-window follow-up, including changes to the script since the original
run below, is recorded in [the follow-up](discogs-release-window-research-38.md).

Issue #38, local offline benchmark, 17 December 2026. This is a feasibility
measurement, not an integration or a matching policy. No listening history was
used. Source: local `discogs_20261201_releases.xml.gz` (11,416,941,228 bytes),
opened read-only. No network requests were made.

## Reproduce

From the worktree root, with Python 3.11 or newer and at least 10 GiB free.
Only Python 3.12.14 was verified:

```sh
python3 scripts/benchmark_discogs_releases.py --synthetic
python3 scripts/benchmark_discogs_releases.py --dump /absolute/path/to/discogs_20261201_releases.xml.gz --limit 100000
```

Each invocation creates a new, exclusively created, UUID-named database in
`data/discogs/` in this worktree. Outputs are ignored by git and are never
automatically deleted, including partial databases after a failure. The script
has not been tested for partial-failure retention. The script
limits any run to 200,000 releases. It checks free space before writing, every
100 releases and during index creation, and stops if below 10 GiB. This is not a
hard reservation: another process or a large individual release can consume
space between checks. SQLite temporary sort storage is kept in memory; rollback
journals may temporarily add to disk use. The checks cannot prevent all disk-full
conditions. The synthetic fixture uses a two-release bound against three releases
and verifies credits, parent links, genre and style tags, master IDs and exclusion
of the third. The same verification runs under `python3 -O`.

## Measured run

Revised script, Python 3.12.14, first 100,000 releases in file order, measured on
the local Mac. Times are wall-clock, not CPU times; this was the third 100,000-release
run, after two earlier runs, and is not a cold-start measurement.

| Measure | Result |
| --- | ---: |
| Parse, decompress and insert, including commits | 9.085 s |
| Create nine secondary indexes | 1.345 s |
| Total, including setup, counts, query plan validation and queries | 10.464 s |
| Compressed bytes read, including gzip read-ahead | 68,681,768 |
| SQLite database | 176,443,392 bytes (168.27 MiB) |
| Available space after run | 36,539,879,424 bytes (34.03 GiB) |

The measured database is
`data/discogs/release-benchmark-2f822ff77f12451f8f53d55d9962004b.sqlite3`.
Earlier real-run and synthetic databases are also retained, alongside a local
Black cache. Exact free space fluctuates with other processes and is not a
measured peak disk footprint.

| Stored rows | Count |
| --- | ---: |
| Releases | 100,000 |
| Releases with positive master ID | 81,861 |
| Releases with master ID zero | 18,139 |
| Tracks, including headings and nested tracks | 565,403 |
| Nested tracks | 2,608 |
| Credits on releases | 432,873 |
| Credits on tracks and subtracks | 574,000 |
| Genre tags | 108,789 |
| Style tags | 197,274 |

Master IDs are stored as given, including zero; the meaning of zero is not
inferred here. Each credit is a row, not necessarily a distinct artist; each
genre or style tag is a row, not a distinct value. These tags are not record labels.

## Query measurements

Each query is an indexed exact-equality `count(*)`, with 100 values selected
in table order (positive IDs only for masters). Times are per query on the same
connection immediately after building, in milliseconds; p95 is the nearest-rank
95th percentile. These are warm, small, non-random samples, not end-to-end
matching or cold-cache latency. Returned names and sampled values are not printed.
Before timing, `EXPLAIN QUERY PLAN` is run on the same parameterised equality
query; the benchmark fails unless the expected index is used for a search on the
queried column. The measured run reported these covering-index plans:

| Indexed field | Query plan |
| --- | --- |
| Release title | `SEARCH releases USING COVERING INDEX releases_title (title=?)` |
| Positive master ID | `SEARCH releases USING COVERING INDEX releases_master (master_id=?)` |
| Track title | `SEARCH tracks USING COVERING INDEX tracks_title (title=?)` |
| Credit name | `SEARCH credits USING COVERING INDEX credits_name (name=?)` |

| Indexed field | Mean ms | p95 ms |
| --- | ---: | ---: |
| Release title | 0.0048 | 0.0054 |
| Positive master ID | 0.0038 | 0.0039 |
| Track title | 0.0070 | 0.0066 |
| Credit name | 0.0063 | 0.0092 |

## Schema and limits

The prototype stores release ID, master ID and title; tracks have release and
parent IDs, sibling order, position, title and duration. Credits store release
or track scope, primary/extra kind, order, artist ID, name, name variation,
join text, role and credited-track text. The `labels` table stores genre and style
tags, their order and value; it does not store record labels. Indexes cover master
ID, release/track titles, track release/parent, credit name/release/track, and
the tags' release ID. Text is preserved as found, with
no normalisation, fuzzy matching, thresholds or identity resolution. The index
does not infer inherited credits, differentiate track headings from recordings,
or include every release field. Missing or non-numeric IDs become null except
for release IDs, which must be numeric. This is an experimental schema without
foreign-key enforcement or production lifecycle, recovery, migration, or refresh.

The prefix is not a random or representative sample of the whole dump. No full
dump validation, complete gzip checksum, matching accuracy, source coverage,
maximum memory, peak temporary disk use, or full-build size/time was measured.
Gzip/XML read-ahead can consume bytes beyond the last indexed release. The
benchmark intentionally stops at the limit and does not validate the rest of the
file. Do not extrapolate linearly to a full index or treat these numbers as proof
that a full build fits available disk or memory.
