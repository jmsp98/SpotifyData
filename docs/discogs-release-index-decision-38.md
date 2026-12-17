# Release index foundation: evidence and design gate

## Decision

Do not build a reusable full-dump index yet. The available partial observations
do not establish whether a build, refresh or recovery fits the available disk
and memory. The reported 11,416,941,228-byte compressed dump size is not an
upper bound on the index, working space or memory; a fixed free-space floor is
not a reservation and cannot by itself prevent disk exhaustion.

[Issue #38](https://github.com/jmsp98/SpotifyData/issues/38) authorises reading
the local releases dump and asks for representative benchmarking before choosing
an index layout or full build. No separate permission is needed merely to read or
scan it. This decision does not complete the issue or authorise a full index
build. No full index or personal listening history was accessed for this decision.

## Evidence

The [prefix benchmark](discogs-release-index-benchmark-38.md) reports a
168.27 MiB SQLite database for the first 100,000 releases. The [later-window
follow-up](discogs-release-window-research-38.md) reports a 229.51 MiB database
for releases 900,001 to 1,000,000 and a maximum RSS of 83.33 MiB for that run.
These are prior reported observations, not reproduced for this decision. The
scripts used different settings, including journal settings; the earlier report
does not identify the measured script by commit or digest. Cache conditions were uncontrolled. Do not
compare their sizes, row counts, timings or other results as evidence of window
differences or performance; repeat any comparison under the same recorded revision
and controlled, documented settings.

Both windows are early relative to the compressed dump and are not
demonstrated representative. Neither reached EOF, validated the complete XML or
gzip checksum, measured peak temporary disk use, or established full-build size,
refresh cost, cold-query latency, accuracy or coverage. The observed RSS is not a
full-build memory bound. Do not extrapolate these partial results to the dump.
The experimental schema and retained partial databases are not a production
storage or lifecycle contract and must not be treated as complete indexes.
Issue #38 also records earlier partial parsing and byte-scan observations; these
were not reproduced here and do not establish full-index build cost.

## Next Investigation

An optional isolated output-directory improvement is described in
[the synthetic-only follow-up](discogs-release-benchmark-output-38.md). It does
not meet the resource safety gate below or establish readiness for a real run.

First inspect the current benchmark script and output filesystem without reading
listening history. Record the script revision or content digest, available disk
and memory, existing retained artefacts, and its actual limits and SQLite
settings. Run its synthetic tests, then, only if the safety gate below can be
met, repeat one bounded prefix run of at most 100,000 releases against the local
dump. Open the source read-only; use a new, exclusively created partial output
and retain it on failure. Record the actual scanned and indexed counts, settings,
elapsed time, peak RSS and disk usage including journals and temporary files,
along with failures and measurement limitations. Report aggregates only, not
sampled names or values. Do not compare this result with the prior runs.

Before the real-data run, establish practical disk, memory and time stop
conditions from current capacity and the benchmark's actual behaviour, including
SQLite temporary storage and competing processes. Stop on a breached limit or
unexpected growth; free-space checks alone do not guarantee safety. Do not run
if the safeguards or headroom cannot be assessed. Ask for user approval only if
the capacity or risk choice cannot be decided safely, not for authorisation to
read the dump. Do not invent measured costs or budgets.

Further representative sampling needs a predeclared selection method and
denominator, with windows distributed across the stream including the tail.
Gzip requires sequential decompression to reach later positions and read-ahead
makes compressed offsets approximate. A bounded run cannot validate the whole
stream; scanning to EOF is distinct from building a full index. Candidate query,
update and recovery costs also need evaluation before deciding feasibility.

## Open Design Questions

The benchmark schema is only a starting point for investigating source fields,
candidate retrieval and provenance. Storage layout, source identity, completeness,
publication, invalidation, recovery and resource limits remain to be decided in
light of evidence and the requirements in issue #38. Any eventual approach must
protect existing valid data and distinguish partial artefacts from complete ones;
it must not silently resolve ambiguous matches. Synthetic tests and evaluation
of matching accuracy and coverage remain necessary, but are not proof that a
production index is feasible.
