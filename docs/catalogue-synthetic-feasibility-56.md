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

A streaming-only extractor, not implemented or measured in the original trial above,
could scan and return an ephemeral batch of candidates without a reusable index.
New queries or targets require another full scan unless results are retained; doing
so changes its storage and publication model. Incremental updates are not
implemented. A single gzip stream requires sequential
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

## Follow-up synthetic alternatives

The separate `alternatives.py` harness adds streaming-only and a fixed-artist
hybrid. The original table and its historical revision and hashes remain
unchanged. The coordinator's earlier `alternatives.py` output predates corrections
to the source and must be discarded; it is not included in the results below.

### Corrected coordinator run

The coordinator ran the corrected source on 21 December 2026: Apple M4, 16 GiB
RAM, macOS 15.5 arm64, Python 3.12.14 and SQLite 3.53.1. OS cache and concurrent
browser/review activity were uncontrolled. This is one run per strategy, with no
confidence intervals, not a representative performance study. The measured code
is identified by Git blob hashes: `alternatives.py`
`1dc4d2c9ce3a0aca2d4203c3990b9ece7d0e623d`; imported `catalogue.py`
`110bd7ac7224a1a186b33b6e21b1ad3419ab16d6`. Only documentation was edited after
those hashes were recorded.

The fixture has 1,000 fabricated releases, 20 correlated artists and 100 tracks,
one track per release and ten occurrences of each generated pair. It does not
model realistic source complexity or candidate ambiguity. Each build/refresh
fully consumes this generated source; initial generation is 1, refresh is 2 and
the injected failure/retry uses generation 3. Initial streaming targets are five
pairs, rising to ten for the new-target scan; the hybrid retains five artists
throughout. Six fixed lookup keys receive three repetitions each, 18 lookups per
strategy. Sample sizes are one initial build, one new-source refresh, one injected
failure and one retry per strategy; one streaming target-change scan is performed,
and the hybrid does not rebuild for target changes. No other lookup latencies,
retry times, candidate counts or target-change timings were supplied for this run.

| Coordinator-reported measure | Streaming | Hybrid |
| --- | ---: | ---: |
| Initial build wall seconds | 0.01005 | 0.01289 |
| New-source refresh wall seconds | 0.01007 | 0.02177 |
| Full scans during 18 lookups | 18 | 9 |
| Sampled peak sandbox apparent bytes | 7,884 | 122,572 |
| Worker lifetime peak RSS bytes | 23,707,648 | 24,018,944 |

The coordinator reported that the previous hybrid artefact remained unchanged on
the injected failure and that retry completed. The streaming preservation check
is trivial: it has no published catalogue to preserve; its retry completed too.
This is an ordinary exception, not a crash or power-loss test. Sampled apparent
disk is a lower bound, not a verified instantaneous or system-wide peak. Timings
include source generation and monitoring overhead and must not be compared to the
other independently run historical harness. Neither these results nor the prior
table justify generalisations about real sources or production feasibility.

From `prototypes/catalogue_experiment`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_alternatives
PYTHONDONTWRITEBYTECODE=1 python3 alternatives.py
PYTHONDONTWRITEBYTECODE=1 python3 benchmark.py
```

The alternative output reports build, source refresh, six lookup counts and
mean/p95, sampled apparent sandbox bytes, process high-water RSS, interruption
and retry. The streaming target change performs a new batch scan; the hybrid
reports target refresh as `null` because the fixed five-artist index is not
expanded. The initial and refreshed hybrid builds both select artist IDs 0-4;
the ten-key refresh target is used for the streaming batch, not hybrid indexing.
Boundary lookups for artist IDs 4 and 5 distinguish indexed hits from fallbacks;
per-key full-scan counts show which path was used. Subsequent hybrid lookups fall
back to a scan on each index miss.
Streaming publishes no catalogue and returns only ephemeral counts after gzip EOF;
hybrid publishes the existing staged SQLite artist index and discards scan results.
An injected ordinary exception tests interruption, not an actual process crash;
the existing index tests cover two process-crash points, not power durability.
For streaming, preservation means no active database was created or changed,
not persistence of a previous result. Both paths retry from the beginning.

The fixed 1,000-record, highly correlated fixture, counts instead of candidate
records, three repetitions per lookup key and source generation on every scan
make this a functional toy comparison, not representative ingestion, lookup,
accuracy or complete-source evidence. Full-source scan counts mean only generated
stream/trailer completeness. Because each gzip is a single sequential stream,
selecting fewer artists or songs does not allow skipping decompression to later
records; repeated misses cost repeated scans. The full-index target-change rebuild
in the historical benchmark is unnecessary for that strategy, and should not be
treated as a fair new-target cost. The two harnesses have different lookup repeat
counts and were not measured in a controlled joint trial. Review per-key results
and workloads rather than interpreting pooled mean/p95 as representative. The
pooled mean and nearest-rank p95 combine all six keys and their three repetitions,
including both index hits and full-scan misses for hybrid; per-key figures each
have only three samples. Monitoring affects these wall times: the limit check
walks the sandbox with `os.walk`, the measurement wrapper performs a second walk
at each check, and phase hooks perform additional walks. This overhead is included
in scan and build timings and can dominate the tiny fixture.

Continue investigating targeted song/artist subsets, streaming and hybrid; do not
choose a production architecture or initiate a real-source pilot or full index
without the separate feasibility gate. The sampled 30-second per-operation,
256 MiB RSS, 32 MiB apparent sandbox and 4 MiB SQLite limits and 180-second worker
timeout are not hard system-wide resource protection; they may overshoot, and
timeout/crash leftovers need inspection. Resource use outside the sandbox, power
failure, licences, source freshness and realistic coverage remain unresolved.

## Common-workload harness

The following section describes the **historical** harness and its exploratory
run. For the revised harness, commands and changes see the final section below;
its results are not comparable to this historical run.

`common_workload.py` provides a new joint synthetic trial; it does not make the
historical results above comparable. **Discard the coordinator's earlier
common-workload run:** the harness and lookup keys have changed since that run.
The subsequent exploratory run is documented below. From
`prototypes/catalogue_experiment`, a coordinator may run:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_common_workload
PYTHONDONTWRITEBYTECODE=1 python3 common_workload.py
```

Record the exact revision and any uncommitted changes alongside the complete
aggregate JSON, machine resources, filesystem, load, cache conditions and trial
count. Ask the coordinator to conduct measurements; do not treat the small tests
as measurements. Each strategy runs once, sequentially in a fresh process, so
cache and time-of-run effects remain uncontrolled. Only generated records are
read; there are no external inputs or network access. The parent checks equality
of generation 1, 2 and 3 compressed source digests across all workers, and
returns no JSON report if a worker fails or times out.

All five strategies use the same 1,000-record fixture, five initial targets,
ten refresh targets, three generations and seven keys with three repetitions per
key. Song and artist target refresh rebuilds the subset; streaming rescans the
ten-key batch; full already contains every record and hybrid retains its fixed
five-artist index, so their target refresh is `null`, not a measured zero-time
operation. The subsequent identical queries still reveal misses: song/artist
return only retained candidates, full returns all exact matches, hybrid scans on
every index miss, and streaming scans every time. Per-key counts, latency and
full-scan counts expose these differences. A missing targeted result is not proof
of absence; hybrid and streaming count rather than return candidate records.
The pair `(0, 1)` is absent even though artist 0 is indexed by the hybrid: it
demonstrates that an exact miss for an indexed artist still triggers a full scan.
The `(99, 99)` pair is also absent, but its artist is outside the fixture and is
a trivial negative; neither case tests ambiguous names or realistic near misses.

Initial build, source refresh and retry regenerate, compress, hash, validate and
fully scan each single gzip stream. Each streaming query and hybrid fallback also
regenerates and scans it; this overstates the cost of reading an already available
source. Generation 2 changes every record, not a realistic incremental refresh.
Counts and digests certify only complete consumption of this toy source, not a
real source's completeness. The fixed correlated keys, simple records, small
sample and monitoring overhead preclude representative performance or accuracy
claims. Source and database sizes, per-phase wall times, worker-lifetime peak RSS
and sampled sandbox apparent bytes are reported. **Do not compare lookup timings
as evidence that one strategy is faster:** the timed interval includes checks,
and each scan checks every 50 generated and scanned records; each check walks the
sandbox twice, plus phase-hook walks. An index hit only incurs the outer checks.
This unequal instrumentation and source regeneration systematically burden
streaming and hybrid misses, and are not separately measured or subtracted.
Per-key p95 has only three observations. Do not make a comparative performance
recommendation from this harness; its timings describe instrumented toy paths.

An ordinary exception immediately before publication or streaming return tests
preservation of the prior active database and a complete retry from scratch.
Streaming publishes no state, so its preservation check is necessarily trivial.
This is not a process crash, power-loss, concurrent-writer or durable-publication
test. Existing catalogue tests cover two crash points only. Exclusive temporary
directories named `common-workload-*` under the prototype are removed on normal
exit. A crash or timeout can leave an untracked directory. On worker failure or
timeout the parent reports the strategy, captured stderr/stdout, and, once
created, its temporary path and last started operation; inspect that exact path
manually, never promote it. If the worker dies before reporting its path, inspect
the prototype directory for the prefix. Never automatically delete leftovers or
previous unrelated artefacts. A failed trial produces no aggregate JSON.

The 1,000-record and 100-target input caps and SQLite 4 MiB page cap are fixed;
30 seconds per operation, 256 MiB worker high-water RSS and 32 MiB apparent
sandbox bytes are **sampled stop checks**, not hard resource ceilings. Checks
are periodic and at boundaries; operations can overshoot or stall. A 180-second
per-worker parent timeout is a separate wall-clock stop, not resource isolation.
Sampling misses transient/deleted files, allocation overhead, external temporary
locations, swap and other processes; SQLite's page cap excludes its journal and
source. No free-space reservation or system-wide limits are provided. Do not use
this harness with real data or infer full-dump feasibility. Investigate targeted,
streaming and hybrid approaches further; production selection, licensing,
representative coverage, hard resource controls and a real-source pilot remain
subject to a separate decision and the existing evaluation gate.

### Coordinator exploratory run

The coordinator reported one run of the corrected common workload, using 1,000
generated releases, seven keys with three repetitions each, and all five
strategies. The measured worktree was based on revision
`5e258ae9dae3cd42de42a7c51c6f1f71436931a4`, with the uncommitted harness
`common_workload.py` Git blob `e40ae221c0c5d99fbf9733d1eb2b6135e1a9bb25`.
Its imported `catalogue.py` blob was
`110bd7ac7224a1a186b33b6e21b1ad3419ab16d6` and `alternatives.py` blob was
`1dc4d2c9ce3a0aca2d4203c3990b9ece7d0e623d`. These hashes identify the files
in the worktree when this report was written; the coordinator's run is attributed
to that corrected source. Only documentation changed after this measurement.

The reported environment was Python 3.12.14, SQLite 3.53.1 and macOS 15.5 arm64.
Browser smoke testing and agents ran concurrently; filesystem, load and cache
conditions were uncontrolled. This is a single exploratory trial, not a
representative benchmark or a basis for a production selection.

| Coordinator-reported aggregate | Song | Artist | Full | Hybrid | Streaming |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sampled peak sandbox apparent bytes | 90,356 | 196,300 | 327,372 | 122,572 | 7,884 |
| Full scans across 21 lookups | 0 | 0 | 0 | 12 | 21 |
| New-target operation | Rescan | Rescan | No rebuild | No rebuild | Rescan |
| New-source records scanned | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 |

The song, artist and streaming target refreshes each scanned 1,000 records;
hybrid's 12 lookup scans correspond to four fallback keys with three repetitions.
The coordinator reported matching synthetic source digests across strategies,
worker lifetime peak RSS in the range 23–25 MB, and preservation of the previous
state at the injected ordinary exception. Streaming has no published catalogue,
so its preservation check is trivial. Per-worker RSS, digest values, candidate
counts, timings and retry measurements were not supplied and are not inferred.

The apparent disk figures are sampled lower bounds, not instantaneous or
system-wide peaks. Lookup monitoring is unequal and scans regenerate their source;
no cross-strategy timing conclusion or full-dump inference is valid. The fixture,
recovery test and sampled stop checks retain all the limitations described above.
If the measured source changes, these results remain historical evidence for the
identified blobs, not measurements of the revised code.

## Repeated Synthetic Follow-up

The revised common workload is decision support for further investigation only.
It does not complete #56's representative-benchmark criteria or select a
production architecture. The previous tables are historical observations for
their identified sources only; the coordinator's subsequent run is below.

From `prototypes/catalogue_experiment`, bounded commands on a Unix local
filesystem, with no external input or network access:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_common_workload test_alternatives
PYTHONDONTWRITEBYTECODE=1 python3 common_workload.py
```

The second command is a benchmark, not a test: it runs 15 isolated workers,
three trials for each of five strategies. It emits one JSON report on stdout
only after all workers succeed and the generated source digests agree across all
trials and strategies. Full, hybrid and streaming exact lookup counts must also
agree per trial; narrow song and artist subsets legitimately differ. Failures,
including a timeout, suppress the report and identify the failing worker and any
reported temporary path on stderr. A crash or timeout can leave that directory;
the prototype-local `.gitignore` ignores `common-workload-*`,
`synthetic-alternatives-*` and `synthetic-benchmark-*` directories, but does
not clean them. Older unnamed temporary directories are not ignored. Inspect
leftovers manually and never promote their contents. Do not redirect output to
an existing file unless its replacement is intended. Record machine resources,
filesystem, load, cache conditions and source revision separately; JSON includes
hashes of all three experiment source files, Python, SQLite, platform, settings,
trial order, individual samples and median/min/max by strategy and phase.
Hashes are read by the parent after workers complete; keep the source files
unchanged during a run. They are not an attestation of what each worker executed.

The deterministic cyclic order rotates the first three positions, but is not a
randomised or fully balanced experiment; cache, ordering and other activity remain
uncontrolled. All workers use the same seven fixed keys in the same order, with
three lookup samples per key per trial. Individual timings and per-key monitoring
counts are available; there is no headline lookup mean or p95. Do not infer a
confidence interval or rank strategies from these tiny measurements. The target
refresh is `null` for full and fixed-subset hybrid: no rebuild was performed,
not an observed zero-cost refresh. Lookup counts for streaming and fallback are
ephemeral counts, not the candidate records returned by indexed lookups. A
targeted miss is not evidence that a source record is absent.
The negative controls are intentionally simple: `(0, 1)` combines an existing
indexed artist and an existing track that never occur together, while `(99, 99)`
uses an artist and track outside the fixture. They check exact miss/fallback
behaviour, not ambiguity, matching accuracy or real-world absence.

Each check now reuses the limit check's single sandbox walk for peak sampling,
rather than walking a second time at every check. Additional walks at source and
pre-publication/return phase hooks improve the sampled peak and are counted and
timed separately. They do not enforce an additional disk limit and can miss
short-lived files between samples. The JSON reports total checks, walks and time
inside checks, phase walks and their time, and per-key lookup checks and time.
`monitored_elapsed_samples_ms` includes the two outer checks and lookup path;
`lookup_scoped_samples_ms` starts after the first outer check and stops before
the second, and includes lookup-result handling and validation. Scans within the
scoped interval still include their own checks, phase walks, generation and cleanup.
Those measurements include some instrumentation, but not all monitoring, hooks,
clock or bookkeeping overhead; do not subtract them as a calibrated correction.
Streaming and hybrid misses still run checks every
50 generated and scanned records while index hits do not, and regenerate,
compress and hash the source on every scan. Streaming now uses keyed target
membership rather than testing every target for every record; it still performs
different work from SQLite insertion and returns only counts. Thus timing and
resource use are not a fair prediction of querying an existing real source.

Completeness means only validated EOF of the generated gzip and the declared
record count, not completeness of a real source. The single gzip stream must be
read sequentially even for targeted extraction. New-source refresh is a full
rebuild, not an incremental update. An injected ordinary exception before
publication leaves the prior index byte-identical and retry starts over; streaming
has no previous published result to preserve. This does not establish process
crash, power-loss, concurrent-writer or durable-publication safety. The sampled
apparent sandbox byte peak is a lower bound and worker peak RSS is lifetime
high-water usage, not per-phase or system-wide usage. The 1,000-record, 100-target,
4 MiB SQLite limits, sampled 30-second/256 MiB/32 MiB stop checks, and 180-second
per-worker timeout are toy guardrails, not hard system resource limits or free
space reservations. Individual operations can overshoot or stall, and temporary
files outside the sandbox, deleted-open files, swap and other processes are not
accounted for. Do not use this experiment for actual catalogues or project data.

Continue investigating targeted song/artist, full, streaming and hybrid designs;
no choice or real-data pilot follows from this fixture. A separate gate still
needs representative, predeclared common workloads and source completeness,
realistic reviewed candidate recall and accuracy, time/memory/peak disk including
all temporary locations, controlled machine-specific limits, source licensing,
incremental refresh, interruption recovery and safe publication evidence.

### Coordinator Repeated Run

The coordinator reported running `common_workload.py` at commit
`2522f5ef89c580c8b96141afb4d11f3735fa1869`: three trials, 15 workers and
1,000 generated records per synthetic source. Reported SHA-256 hashes of the
workload code were:

| File | SHA-256 |
| --- | --- |
| `common_workload.py` | `21045408a2b08d8477b852a156412804c9382279ef16a0dfa791ff84064e5e59` |
| `catalogue.py` | `e239633c6e17f270870f207b996d3e7b97416e2c32266c9740d3a8f2f53d6eb6` |
| `alternatives.py` | `99e712d3dd7af5b75d2b93e4b9c0c209d466f813e812f0d6446290f1c503224c` |

The reported environment was Python 3.12.14, SQLite 3.53.1 and macOS 15.5
arm64. Cache, filesystem and machine load were uncontrolled, and a browser job
ran simultaneously. Three strategy-order rotations are not balanced. Each
reported source refresh scanned 1,000 generated records; all 15 workers passed
the prior-state check after an injected ordinary exception. Streaming has no
published catalogue, so its preservation check is trivial. The coordinator
reported worker-lifetime peak RSS of approximately 23.07-25.79 MB, sampled
peak scratch space of 7,884-327,372 bytes and a full-index database of 159,744
bytes. These are aggregate reported ranges, not independently verified per-run
measurements; no unreported timings or strategy rankings are inferred.

Monitored elapsed time and internally monitored scan paths represent unequal
workloads, including source regeneration. The tiny synthetic fixture, sampled
stop checks and sampled apparent disk peaks do not establish hard resource
limits or real-source feasibility. The ordinary exception is not a power-loss
or crash-durability test. No production architecture decision follows.
