# Import overlap warning: design note (issue #84 follow-up, revised)

> **Presentation update (issue #97):** Home places coverage, excluded-record
> review and import diagnostics in an initially closed native disclosure below
> the navigation tiles. Routine overlap findings are no longer global alerts.
> When byte-identical file groups exist, a compact Home notice directs the user
> to the disclosure; it does not identify a file to remove or claim confirmed
> duplicate listening. The detailed guidance remains local and cautions that file
> numbers alone cannot safely identify files. The unrelated classification warning
> is unchanged by this work.
>
> **Implementation status (18 December 2026):** The sections below are the
> original design and are kept as history. Current state: cache schema is now
> 11 (sections 9 and 11 describe the earlier plan). The summary is
> derived from loader-parsed rows and exact-byte digests, and only the aggregate
> is stored. Cache generation revalidates input identity; it does not capture a
> point-in-time snapshot, so partial reads and change-back between reads remain
> possible (section 3). The single-file path skips overlap analysis.
> Known podcast and audiobook rows without a track are excluded from candidate,
> unassessed and unparseable counts. Date ranges still include all dated source
> rows; whole-file identity still uses the original bytes.
>
> Synthetic performance, measured by an independent agent: 120,000 synthetic
> records with unique, minute-spaced timestamps, split into two equal files.
> Median of five fresh process loader runs. Baseline (same loader, no overlap
> analysis): 0.127 s, peak RSS 247.9 MiB. Revised (with overlap analysis):
> 0.321 s, peak RSS 256.0 MiB. These figures depend on workload and machine.
> They are not end-to-end app or browser timings. Pairwise comparison and memory
> use scale with file count and record count (section 10).

The original design below builds on `docs/import-safety-investigation.md`.
Its examples are synthetic; no listener's exports were checked.

## 1. Goal, scope and non-goals

Goal: when the selected history files appear to overlap, tell the listener
locally, in plain English, with counts and date spans. Keep every row. Change no
totals.

v1 is deliberately narrow: one advisory alert with two triggers (identical
files, and overlapping date spans with candidate-row counts).

Non-goals: merging, dropping rows, automatic exclusion, cross-file
deduplication, any network or service call, and fixing the cache race (section 9).

## 2. Current code facts this design depends on

- `compute_raw_data_hash` (`src/dashboard/cache.py`) returns one aggregate
  SHA-256 over all matching files (name then bytes, sorted). It returns no
  per-file digests and is not reusable for per-file comparison without a change.
  It reads each file's bytes in its own pass.
- `Loader._read_json_files` (`src/pipeline/loader.py`) globs and opens each file
  by path, separately from the hash pass. The hash and the parsed rows therefore
  come from different reads.
- `is_cache_valid` hashes the inputs; `save_cache` hashes again after the
  pipeline has run. `_load_or_run_pipeline` also calls `compute_raw_data_hash()`
  to build the enrichment fingerprint. Several reads happen per launch.
- Timestamps are parsed as UTC before duration validation; overlong records are
  excluded before the remaining timestamps are made UTC-naive.

## 3. Snapshot requirement (prerequisite refactor)

The warning must describe exactly the bytes that were parsed. This needs a
loader/API change that is separate from the warning code:

1. List matching filenames once (sorted glob). This is the source set.
2. Read each file's bytes exactly once into memory.
3. Compute each file's digest from those same bytes.
4. Parse rows from those same bytes, not by reopening the path. Preserve the
   existing loader's decoding and parsing error behaviour; never treat an invalid
   file as an empty export.
5. Re-list filenames after reading. If the set differs from step 1, abort the
   rebuild with a visible "files changed while reading; relaunch" notice.

Caveats, stated plainly:
- A pre- and post-hash comparison, or a re-list, is not a snapshot. Bytes can
  change and change back between reads, and a file can change after its digest
  is taken but before a later read. Re-listing catches only added or removed
   names, including renames.
- This removes the mismatch between the warning's digests and parsed rows. It
  does not ensure a consistent point-in-time snapshot across files, prevent a
  file changing during its read, or prove that this is the intended source set.
  Do not advertise a stable snapshot until these cases are addressed.
- Holding all files' bytes in memory at once is a cost. Parsed records already
  occupy memory, so the extra is bounded by the export size, but it has not been
  measured.

This refactor changes `Loader` to accept snapshot bytes. Records and row order
must remain identical to the current `Loader`; the existing characterisation
tests in `tests/test_import_safety.py` cover that behaviour.

## 4. Warning triggers

Only two in v1.

### T1: identical files

Two nonempty parsed files with equal SHA-256 digests over the read bytes are
effectively byte-identical, subject to the digest's collision resistance. This
says nothing about whether the listener intends both to be counted. Group
identical files together; do not also show T2 for pairs within the same group.

### T2: overlapping date spans with candidate rows

- Span per file: earliest and latest parsed UTC timestamp across raw rows,
  inclusive at both ends, even if a row would later be excluded from analytics.
  Rows with unparseable timestamps are excluded from spans.
- Two files "overlap" when their inclusive spans intersect.
- Show the intersection of those spans, labelled UTC. When the intersection is
  a single instant, show that instant rather than a misleading date range.

Overlapping spans are weak evidence: they are necessary for overlap but not
sufficient. Exports can cover the same period without sharing rows, and a
single shared day can produce an intersection.

Candidate rows, only when spans overlap:
- Row key: `(UTC timestamp, artistName, trackName, msPlayed)` as parsed, before
  track-name normalisation.
- Exclude rows missing any key field or a valid timestamp from candidate counts;
  report their count as unassessed. Apply this consistently before counting.
- Per file, count keys with `collections.Counter` (multiset, not `set`).
- Pairwise candidate count = sum over keys of `min(countA, countB)`.

Meaning and limits of the count:
- It is a count of rows whose key matches across two files, with multiplicity.
  It is not a play count: pipeline filters (minimum duration, overlong records,
  missing track names) can remove rows from analysis.
- It is not a confirmed duplicate count. A matching key can be a genuine repeat
  (for example, a track played twice in one minute) or a field collision.
- Within-file repeats are not reported.
- If spans intersect but the candidate count is zero, show only a low-confidence
  span warning, not a claim that matching rows were found.

## 5. What the warning can and cannot establish

Can: which matching files are byte-identical; which inclusive date spans
intersect; how many rows share a key across two files, with multiplicity, in the
snapshot read.

Cannot: that two rows are the same listening event; that either file is
complete; that a newer export covers an older one; which copy to keep; or
anything about changes outside the snapshot.

The copy must never say "verified", "duplicates removed", "exact overlap" or
"confirmed".

## 6. Limitations

- The row key is a heuristic over the exported fields. A field difference hides
  a candidate; a coincidental match creates one.
- Timestamps are parsed with `format="mixed"` and `errors="coerce"`, so
  unparseable timestamps drop out silently from spans and counts. The count of
  such rows should be reported.
- Results describe one snapshot. They can be stale once the listener edits the
  folder.
- Undated rows are excluded, so overlaps involving only those rows are missed.
  Pairwise counts must not be added together as a distinct-event total when
  more than two files are present.

## 7. User copy (plain English, British spelling)

Shown as an advisory alert beside the `discogs_warning` pattern in
`src/dashboard/app.py`. Non-blocking. Use full month names.

- T1: "Some of your history files are identical: file 1 and file 2. Your totals
  count every row in both, so some listening may be counted twice. Nothing has
  been removed."
- T2: "File 1 and file 2 cover overlapping dates: 1 March 2024 to 30 June 2024
  UTC. N rows match across the files on time, track, artist and duration. Some
  may be genuine repeats, so this is not a confirmed duplicate count. Nothing
  has been removed."
- T2 without candidates: "File 1 and file 2 cover overlapping dates: 1 March
  2024 to 30 June 2024 UTC. No matching rows were found with the fields checked;
  this does not prove the files are independent. Nothing has been removed."
- Always: "To change which files are counted, move them out of the history folder
  and relaunch. Your original files are not changed."

Do not use "Wrapped", Spotify marks or colours (AGENTS.md).

## 8. Privacy

- Local only. No upload, network call or external comparison.
- File digests and row keys are sensitive listening information. Keep them in
  memory for the launch. Do not log them.
- Filenames can contain dates or account-identifying text. Do not show them in
  logs. In the alert, prefer "file 1 / file 2" unless the listener needs names;
  if names are shown, they are from the live snapshot only.
- Summary contents (counts and inclusive spans) are less sensitive than rows but
  still reveal listening periods. If cached, store only aggregated counts and
  spans, not filenames, digests or keys. The cache is already a sensitive local
  pickle and is covered by the existing privacy rules.

## 9. Cache interaction and the known race

Known race (already present, not created by this design): `_load_or_run_pipeline`
reads inputs, the pipeline runs, and `save_cache` hashes again afterwards. A
source change between processing and hashing produces a cache whose hash does
not describe the processed bytes, and `is_cache_valid` will then report it
valid. The investigation doc records this. Snapshot reading (section 3) would
fix the warning's consistency but not this cache race.

Cache policy for the warning (recommendation):
- Store the warning summary in the pickle with `CACHE_SCHEMA_VERSION` bumped to
  9. Old caches are rebuilt, so the alert exists only with a current summary.
- On a cache hit, show the stored summary labelled "as of the last rebuild on
  <date>" rather than as current. Explain in plain English that the dashboard
  should be closed and relaunched after changing files. This label does not
  solve the existing race: the summary and totals may be stale even after a
  relaunch until cache validity is tied to the bytes actually processed.
- Do not recompute overlap on a cache hit; that would require parsing the files
  the cache exists to avoid.

Recoverable cache (separate follow-up, not this design): use generation-based
storage with an atomic pointer to a validated generation; keep the previous one
until the new one is safely committed, and never present an old result as
current. Two separate renames are not an atomic pair. Consider concurrent
launches, disk-full behaviour and filesystem durability.

## 10. Performance (no fixed gate)

- Per file: one `Counter` pass over key tuples; compare only pairs with
  overlapping spans. Pairwise comparison can grow quadratically with file count.
- Digests come from the snapshot bytes; no extra read.
- Run only when at least two matching files exist.
- Before shipping, measure load time with and without the warning on a synthetic
  export of realistic size. Record the result. No pass/fail threshold is set in
  this note.

## 11. File touchpoints

- `src/dashboard/cache.py`: add a snapshot-aware read or a per-file digest
  helper (the aggregate `compute_raw_data_hash` stays as is for existing
  callers); bump `CACHE_SCHEMA_VERSION` to 9 if the summary is stored.
- `src/pipeline/loader.py`: accept snapshot bytes, keep record order identical.
  This is the separate loader/API refactor.
- New `src/pipeline/import_overlap.py`: pure functions over per-file metadata
  (digest, span, key counter, unparseable count). No I/O.
- `src/pipeline/runner.py`: attach the summary to pipeline output.
- `src/dashboard/app.py`: render the alert, mirroring `discogs_warning`.
- `scripts/run_dashboard.py`: pass the summary through, alongside
  `discogs_warning`.
- Tests: new `tests/test_import_overlap.py`. Update
  `tests/test_import_safety.py` only if loader or cache behaviour changes.

## 12. Test cases (synthetic only)

1. One file: no alert; totals unchanged.
2. Two byte-identical files: T1 fires; totals equal the sum of both.
3. Disjoint inclusive spans: no T2.
4. Spans touching at one instant: T2 span intersection reported; zero or one
   candidate depending on keys (inclusive boundary behaviour).
5. Overlapping spans, one shared key: one candidate.
6. Multiplicity: A has two identical rows, B has one: candidate count 1.
7. Same time, track and artist, different `msPlayed`: no candidate.
8. Unparseable timestamps: excluded from spans and candidates; count reported;
   no exception.
9. Empty JSON arrays and no matching files: preserve existing loader semantics;
   no overlap alert. Malformed or zero-byte files must not be silently ignored.
10. Snapshot: a file replaced between listing and reading yields the snapshot
    bytes, and digests match the parsed rows (use an injected reader).
11. Snapshot: a file added or removed after listing triggers the "changed while
    reading" notice and no overlap result.
12. Change-back between two reads is not caught by digest comparison; document
    this as an accepted limit, do not assert it is detected.
13. Privacy: alert and logs contain no track, artist, individual row timestamp
    or key values; aggregate date-span intersections may appear in the alert.
14. Privacy: cached summary contains no filenames, digests or keys.
15. Cache hit with schema 9 shows the summary labelled "as of last rebuild";
    schema 8 rebuilds.
16. Loader parity: snapshot-based loader returns identical records and order to
    the current loader on the same synthetic files.

## 13. Open decisions for the parent

- Whether to show filenames or only "file 1 / file 2".
- Whether the cache stores the summary (recommended) or the alert is absent on
  cache hits.
- Memory of holding all snapshot bytes at once versus streaming per file, after
  measurement.
