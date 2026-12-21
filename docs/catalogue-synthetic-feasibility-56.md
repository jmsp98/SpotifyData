# Synthetic catalogue feasibility comparison (#56)

Status: bounded synthetic experiment, 21 December 2026. **No conclusion about
real-dump feasibility follows.** No project `data/`, listening history, personal
metadata, network or real catalogue was accessed. The existing
[index decision](discogs-release-index-decision-38.md) and
[evaluation gate](classification-next-evaluation.md#catalogue-feasibility-gate)
remain in force. This does not complete #56's representative benchmark criteria.

## Decision

Continue investigating targeted song and artist subsets and a streaming-only
approach; do not select a production architecture or build a full index on this
evidence. Here the song subset is smallest but misses other tracks of a targeted
artist; the artist subset retains more such tracks but misses other artists. The
full synthetic index returns candidates across all generated artists and costs
more sampled space. The tiny, repetitive fixture and different workloads preclude
general performance or accuracy conclusions. A targeted miss means unretained or
absent within this toy source, not a real-world absence or identity decision.

## Reproduce

From `prototypes/catalogue_experiment`, Python 3.11+ on a Unix local filesystem:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_catalogue test_benchmark
PYTHONDONTWRITEBYTECODE=1 python3 benchmark.py
```

The harness takes no external input and generates only fabricated gzip JSONL.
It exclusively creates temporary directories under the prototype, removes its own
temporary tree on ordinary exit, and does not touch existing catalogues. Abnormal
termination can leave temporary directories there; inspect before removal. Each
strategy runs in a fresh Python process and a separate sandbox, in song, artist,
full order. The tool prints only synthetic aggregates. Repeated runs vary with
machine load and filesystem cache. Source revision is main
`ecc5fd0e0ec9f004f5dee0a6bf66ba1d2e2fe472` plus the uncommitted harness.
SHA-256: `catalogue.py` `e239633c6e17f270870f207b996d3e7b97416e2c32266c9740d3a8f2f53d6eb6`;
`benchmark.py` `c3070c934b477d4deb9c607f4d69497b3ca3b63579f415b416748b0b428ca7dd`.

Environment: Apple M4, 10 logical CPUs, 16 GiB physical memory; macOS 15.5 arm64,
Python 3.12.14, SQLite 3.53.1. Local filesystem, cache uncontrolled, other
machine activity uncontrolled. One reported trial per strategy, no confidence
intervals; one earlier trial and focused tests had already warmed the machine.

## Workload and measurements

Every build generates and fully reads 1,000 deterministic releases, validates
each synthetic record and reaches gzip EOF/trailer. Generation 1 compressed
source SHA-256 is `4f31857e909ae5c9e7954a101061f9b313c1bb0aef7f412df175550dd5a4b686`;
generation 2 is `8ea3fde5910035c51b0f58343fb3420ffa1881c06aa3152c58b89eb7c587bfb1`.
Generation 3's compressed size was 7,851 bytes. Generation changes a field on
every release, not a realistic delta. Five initial generated keys become ten for
the new-target rebuild; artist and song targets derive from the same first keys.
The synthetic schema has 20 artists and 100 tracks with correlated IDs, one track
per release and no variable-size complex records. Each key repeats ten times.
There are no aliases, namesakes, missing fields, multiple credits or matching
ambiguity. Each strategy scans all 1,000 records on initial build, target change,
new-source rebuild and retry. A target change even rebuilds `full`, though a real
full catalogue could answer new targets without rebuilding. New-source refresh is
a full rebuild, not an incremental update.

Wall times include generating and compressing the source, hashing it, sequentially
decompressing, validating, inserting, committing, integrity checking, sampling,
atomic replacement and normal cleanup. Existing active database quick-checks are
included in refreshes. Thus these are not isolated ingestion or gzip costs.
SQLite page size 4,096, max database 4 MiB, DELETE journal, FULL synchronous and
memory temporary storage. Every 50 generated or scanned records and at phase
boundaries, the prototype checks 30-second elapsed, 256 MiB process high-water
RSS and 32 MiB apparent sandbox bytes. These are sampled stop checks, not hard
system-wide budgets; individual operations may overshoot or stall. They are toy
limits, not approval for real data. The harness adds a second sandbox walk at each
check and samples at source and pre-publication hooks, affecting elapsed times.

Lookup opens a new read-only SQLite connection and transaction per query with the
prototype's `(artist, track)` index. Four keys, in fixed order, are each queried
100 times immediately after generation-2 refresh: selected pair, unselected track
of selected artist, other artist, absent pair. Mean and nearest-rank p95 pool the
400 warm queries, including Python, metadata and connection overhead; they are not
cold lookup, fuzzy search, end-to-end classification, or representative latency.
Candidate counts below correspond to these four keys, not recall estimates.

| Measure | Song | Artist | Full |
| --- | ---: | ---: | ---: |
| Initial retained / scanned | 50 / 1,000 | 250 / 1,000 | 1,000 / 1,000 |
| New-target retained / scanned | 100 / 1,000 | 500 / 1,000 | 1,000 / 1,000 |
| New-source retained / scanned | 100 / 1,000 | 500 / 1,000 | 1,000 / 1,000 |
| Initial build wall seconds | 0.01256 | 0.01250 | 0.01256 |
| New-target rebuild seconds | 0.01173 | 0.01659 | 0.01336 |
| New-source rebuild seconds | 0.01132 | 0.07203 | 0.01368 |
| Lookup mean / p95 milliseconds | 0.1149 / 0.1282 | 0.1339 / 0.2550 | 0.1288 / 0.1519 |
| Candidate counts, four keys | 10, 0, 0, 0 | 10, 10, 0, 0 | 10, 10, 10, 0 |
| Initial database bytes | 28,672 | 57,344 | 159,744 |
| Final database bytes | 40,960 | 94,208 | 159,744 |
| Sampled peak sandbox apparent bytes | 90,356 | 196,300 | 327,372 |
| Worker lifetime peak RSS bytes | 23,543,808 | 23,576,576 | 24,018,944 |
| Injected failure seconds | 0.01140 | 0.01309 | 0.01396 |
| Complete retry seconds | 0.01266 | 0.01263 | 0.01503 |

The unusually long artist refresh is one uncontrolled observation, not evidence
of an intrinsic slowdown. RSS is each worker's `getrusage` process high-water mark,
including interpreter and all operations, not per-phase or system memory. The
sampled peak sums apparent sizes of visible regular files under the sandbox,
including old database, staged database, gzip, and visible SQLite sidecars when
sampled. It is a **lower bound**, not verified instantaneous peak disk: short-lived
journals, allocated blocks, deleted-open files, system temporary files, swap and
other processes can be missed. Source construction is included, unlike a build
reading an existing source. No memory, disk, free-space or time limits are enforced
outside the prototype's checks. No system-wide peak or free-space reservation was
measured. Do not reuse the code against real dumps.

## Publication and alternatives

The timed injection raises an ordinary exception just before replacement; in all
three runs the previous database remained byte-identical and a complete retry
scanned 1,000 records. This is not a timed process crash. The 18 focused tests
passed, including `os._exit` immediately before replacement (old database remains,
stage left, next build restarts) and immediately after replacement (new generation
visible even though caller did not receive success). They do not prove safety for
power loss, hostile filesystem races or all failure points. The prototype uses an
advisory lock, SQLite transaction and same-filesystem `os.replace`; it does not
resume, clean crash leftovers automatically, fsync the parent directory, or retain
a backup generation. See the [prototype README](../prototypes/catalogue_experiment/README.md)
for assumptions and cleanup limitations.

A streaming-only extractor, not implemented or measured here, could scan and
return an ephemeral batch of candidates without a reusable index. New queries or
targets would require another full scan unless results were retained; doing so
changes its storage and publication model. A hybrid broader index or incremental
updates are also not implemented. A single gzip stream requires sequential
decompression to reach later records; retaining fewer rows does not avoid reading
the stream. A fully consumed synthetic stream and validated trailer say nothing
about source completeness or checksums of a real dump.

Before a future separate feasibility decision: define representative source and
workload distributions, predeclare comparable bounded windows and completeness,
measure realistic query/candidate recall and reviewed accuracy, and evaluate
streaming, hybrid and new-target without unnecessary full rebuilds. Establish
machine-specific headroom and enforcement covering journals, temp locations, swap,
memory, elapsed time and other processes, plus recovery and cleanup plans; test
publication failures and power durability as required. Establish licensing,
provenance, freshness and correction lifecycle. The synthetic and prior partial
measurements cannot be extrapolated to a real full dump.
