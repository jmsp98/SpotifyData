# Synthetic catalogue lifecycle experiment

This is an isolated experiment for #56 and #59, not an implementation of either
issue's acceptance criteria or a decision to build a production catalogue. It
has no external input or network client. It generates at most 1,000 deterministic
synthetic releases into a gzip JSONL file in a newly created sandbox beneath this
directory. It does not read listening history, Discogs data, or project `data/`.
Only the synthetic format and evidence fields are supported. Synthetic names,
labels and IDs are fabricated; they are not external metadata. No external data
licence is involved in this experiment. A real-source design must establish its
licence, attribution and permitted retention separately.

## Strategies

Each indexed build creates and sequentially reads the complete synthetic gzip stream,
validates every generated record and the gzip trailer, then retains:

| Strategy | Retained evidence | Consequence |
| --- | --- | --- |
| `song` | Exact generated artist/track target pairs | Narrower storage; new targets require a rescan. |
| `artist` | Every generated release for target artist IDs | Broader evidence and storage; new artists require a rescan. |
| `full` | All generated releases | Broadest synthetic scope; potentially largest retained database. |
| Streaming extraction only | Ephemeral synthetic counts in `alternatives.py` | No reusable index; repeated queries rescan. |
| Hybrid | Fixed initial artist subset plus streaming on an exact lookup miss | Indexed hits are fast-path candidates; misses require a complete rescan. |

The target count selects the first generated keys, not a real history. The data
repeats every 100 tracks and 20 artists, so it is not representative and does not
exercise realistic ambiguity, candidate recall or record size. An exact lookup
returns candidate release/artist IDs, names, track and label evidence, plus source
digest, generation, scanned and retained counts, strategy and target count. A
candidate is not an identity assertion; a miss in a targeted catalogue says
nothing about unretained records. Release labels are not track classifications.
No fuzzy matching, versions, credits, genres, aliases, corrections or real source
schema are modelled. `complete=yes` means only that this generated source was
fully consumed and its declared subset committed, not that all records were
retained or any real catalogue is complete.

Refresh always generates and scans the entire new synthetic source, then replaces
the whole catalogue. A lower generation, or a different record count at the same
generation, is rejected; this is a toy version check, not real source freshness
validation. Target and strategy changes at the same generation are allowed.
Single-stream gzip still requires sequential decompression to reach later records;
a small targeted output does not imply a small source read. Query lookup uses a
SQLite exact artist/track index and does not reparse gzip. No performance,
representativeness or suitability conclusions follow from these functional tests.

## Publication and recovery

`create_sandbox` creates a new directory exclusively; `build` takes an advisory
nonblocking process lock and creates a uniquely named `incomplete-*` directory.
It commits a SQLite transaction, performs an integrity check, closes the database,
and publishes by same-filesystem `os.replace`. A failed or interrupted build before
replacement leaves the previous database in place and the stage is never read as
the active catalogue. A process crash releases the lock, so a later build can
restart from scratch. Normal exit, including an ordinary exception, attempts to
remove only the current stage's known regular source, database and SQLite sidecar
files, then the empty directory. It does not recursively delete, follow symlinks,
remove unexpected entries or clean earlier stages. A crash, cleanup error, or
unexpected content can leave a stage, including after publication; such leftovers
count against the sandbox disk check. Verify active metadata and integrity before
deciding what happened. When no build is running, a human may inspect and delete
only unwanted `incomplete-*` directories inside that sandbox; do not promote them
manually. There is no resume or automatic cleanup of crash leftovers.

Atomic replacement addresses process interruption on the tested local filesystem,
not durable recovery from power loss: directory fsync, backup generations and
power-failure testing are not implemented. A crash after replacement can publish
the new version despite the caller receiving no success indication. Builds reject
an incomplete active database and fail on corruption detected by `quick_check`;
neither builds nor lookups attempt repairs. Builds check the existing database
with `quick_check` and the staged
database with `integrity_check`; lookups check the complete marker and query in a
single read transaction but do not perform a full integrity scan. SQLite may report
encountered corruption, but an otherwise readable corrupted database is not
guaranteed to be detected during lookup. Missing or invalid sandbox markers are
rejected. Symlinked or non-regular active catalogue paths are rejected rather than
opened or replaced. The lock protects only cooperating builds; checks and later
opens are not atomic against another process replacing paths. Neither paths nor
markers are a security boundary against concurrent or hostile modification, hard
links, or an untrusted sandbox. Cleanup checks the stage inode and uses a directory
descriptor for known entries, but is also not a hostile-filesystem sandbox. The
implementation is Unix-specific (`fcntl`) and assumes a local filesystem with
atomic same-directory replacement, not network filesystems.

## Bounds

The code fixes maximum records at 1,000, target keys at 100, SQLite database size
at 4 MiB via `max_page_count`, sandbox apparent file bytes at 32 MiB, process peak
RSS at 256 MiB and elapsed time at 30 seconds. Limits are intentionally small
synthetic guardrails, not a machine-specific safety assessment. SQLite uses a
DELETE journal, FULL synchronous mode and memory temporary storage. The checks run
before work, every 50 generated or scanned records, and at phase boundaries; a
write, commit, SQLite operation, integrity check, gzip buffering, or filesystem
operation can overshoot or stall between checks. Sampling reduces repeated sandbox
walks but increases possible overshoot; it does not make these hard limits.
The SQLite page cap excludes journals, gzip and other files. The disk count includes
the previous catalogue, stages, source and visible journals under the sandbox, but
does not measure allocated blocks, deleted-but-open files, system temporary files,
swap, other processes, or instantaneous peak use. RSS is process high-water mark,
not a hard memory cap; memory temp storage and swap are not constrained. There is
no free-space reservation, watchdog, subprocess isolation or enforcement across
all resource locations. Do not adapt this to real dumps or use it to bypass the
research safety gate.

## Verification

From this directory, without installing packages:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_catalogue
```

See [the synthetic comparison](../../docs/catalogue-synthetic-feasibility-56.md)
for the subsequent focused tests and bounded benchmark. It is not representative
evidence for a real dump.

`alternatives.py` adds a separate synthetic-only comparison without changing the
original benchmark or its recorded observations. It uses the same fixed source,
resource checks and artist-index build. It regenerates the source even for every
streaming lookup; real streaming against an already downloaded source would not
incur that generation cost. The hybrid keeps five initial target artists, IDs 0-4,
on both initial build and source refresh and never expands that index; the ten
refresh targets apply only to the streaming batch. New targets are answered by
index hits or fallback scans. An index miss triggers a scan even for a missing
track of an indexed artist.
It returns counts rather than candidate records and does not cache fallback
results. It is not a classification or recall benchmark.

The alternative harness starts a fresh process for each strategy with a 180-second
worker timeout, in addition to the sampled per-operation limits above. A timeout
or crash can leave its exclusively created temporary directory behind for manual
inspection; it does not delete prior artefacts. Checks are not hard limits and a
timeout is not a power-failure or resource-isolation guarantee. Its elapsed times
include source generation, compression and validation. Run the alternatives and
the original benchmark separately using the commands in the feasibility document;
do not combine observations from different runs as if they were controlled trials.
The monitoring wrapper walks the sandbox with `os.walk` a second time at every
limit check, in addition to phase-hook walks, adding overhead to timed operations.
Pooled lookup mean and nearest-rank p95 mix six different keys, three samples each,
including hybrid index hits and scan misses; inspect per-key timing and scan counts.
Discard the coordinator's earlier `alternatives.py` output: it predates the revised
source and must not be reused for this version.

The existing research identifies non-comparable partial dump windows, not a
full-dump measurement. The next decision requires representative, predeclared
measurements on the same inputs and settings, hard or adequately controlled
machine-specific resource enforcement across all relevant locations, recovery and
refresh measurements, source licensing and reviewed accuracy/coverage. A real
pilot and any full index require a separate feasibility decision. This prototype
does not establish that the gate is satisfied.

## Common workload

`common_workload.py` runs three trials of all five strategies in separate workers,
rotating their order. It compares generated source digests across all workers and
full/hybrid/streaming candidate counts per trial before emitting one JSON report.
Samples, summaries, source hashes and monitoring costs are reported. Lookup
`monitored_elapsed_samples_ms` includes the outer checks, while
`lookup_scoped_samples_ms` excludes only those outer checks; scans still include
internal checks, phase sampling and source regeneration. Neither interval
supports cross-strategy performance recommendations. Limit checks use one disk
walk each, with additional walks at phase hooks to sample staged files. Historic
results describe older code only. See the latest follow-up in the feasibility
document for semantics, guardrails, limitations and bounded commands. Worker
failure diagnostics identify the temporary directory when available; crash or
timeout leftovers require inspection; `common-workload-*`,
`synthetic-alternatives-*` and `synthetic-benchmark-*` directories are ignored
by the prototype's local `.gitignore`, not automatically cleaned. Old unnamed
temporary directories are not ignored. The focused test is
`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_common_workload`.
