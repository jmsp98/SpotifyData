# Import safety investigation (issue #84)

## Scope and evidence

This investigation uses synthetic records and temporary source and cache
directories only. It establishes possible behaviour, not whether any person's
exports overlap or contain repeated records. Run the characterisation suite with
`uv run pytest tests/test_import_safety.py`. Its assertions about unsafe
behaviour record the current implementation; they are not requirements to keep
that behaviour. Update them when a safe design is implemented.

## Investigation findings before the cache changes

- `Loader` reads every file matching `Streaming_History_Audio_*.json`, sorted by
  filename, and concatenates rows. It does not identify export batches, attach
  source filename or row provenance, detect overlap, or warn about it.
- In a synthetic partial overlap containing three known events, four rows are
  loaded and counted as four plays and four minutes. Some pipeline filters and
  duration rules apply normally, so not every repeated row necessarily counts
  as a play. Two identical rows in one file can instead represent two genuine
  occurrences; two events can also share visible fields while differing in
  another field. The fixture's declared history, not equality, establishes which
  case is which. Real event identity cannot be inferred from these tests.
- Distinct inputs are both included. Replacing a file changes the next rebuild's
  input; it does not append the previous contents. A filename collision when
  copying can therefore overwrite history before the application sees it.
  The cache hash covers matching filenames and file bytes, in sorted order, so
  adding, removing, renaming or changing a file ordinarily invalidates it.
  It does not prove records are unique or imports complete.
- The pipeline reads inputs before `save_cache` hashes them. A synthetic source
  replacement immediately after loading yields a one-play result saved with the
  two-play source's hash; the cache then reports valid and returns stale data.
  If the source changes after the save's hash instead, a subsequent validity
  check detects the change. These checks do not provide a consistent snapshot:
  files can change between reads, during hashing, or change and change back.
- A failed rebuild before saving leaves the old cache on disk, but the launcher
  does not fall back to it when changed or malformed inputs make processing
  fail. Restoring the exact previous matching files makes the old cache valid
  again if its schema and enrichment fingerprint still match.
- Saving removes metadata, opens the existing pickle in write mode, writes the
  new pickle and then writes metadata. A simulated partial pickle write destroys
  the previous pickle and leaves no valid cache. Failure before metadata is
  written also leaves the new pickle untrusted and the previous cache lost.
  Rejecting incomplete saves avoids treating those files as valid, but does not
  retain the last usable dashboard data. Save errors propagate from startup.
  Cache validity checks metadata and source hash, not pickle integrity;
  `load_cache` separately rejects unreadable or inappropriate contents.

## Cache/source-byte follow-up

The loader now hashes each file from the same bytes it decodes and parses, in
filename order. It retains ordered per-file byte digests in memory for future
overlap analysis; these are not logged or persisted. It re-lists matching names
after reading and aborts on a changed set. The launcher checks the parsed source
identity against the one used for enrichment, and checks current source bytes
before saving and again before returning. Cache hits check the identity in the
same cache file that is loaded, and recheck the sources before returning. The
cache schema was bumped, so earlier caches are rebuilt.

Each cache file contains a metadata header followed by its pickle. A new file is
written privately in the cache directory and replaces the previous file only
after writing and checking inputs. Failed writes and replacement errors leave
the previous file intact. The launcher never falls back to a cache whose input
identity does not match. A process killed during writing may leave a sensitive
temporary file in the cache directory. This is not a durable transaction: there
is no fsync, power-loss guarantee, writer lock or automatic orphan cleanup.
Concurrent launches can replace each other's generations; a reader checks the
generation it opens, but no guarantee is made about which writer wins.

These checks do **not** make a point-in-time snapshot. Individual reads may
observe concurrent writes; different files are read at different times, and a
change and reversal between checks can go unnoticed. A change after the final
check can make the displayed dashboard stale. The stored identity nevertheless
describes the exact byte sequences supplied to the parser, not a later re-read.
Stop changing files before launching and keep them unchanged while using the
dashboard. This work does not detect overlap or establish event identity.

## Recommended policy, not yet fully implemented

1. Keep original exports private and unchanged. Stage each selected import as a
   separately identified batch, recording source provenance and row occurrence
   positions locally. Do not silently overwrite an earlier batch or its files.
   Treat provenance and any fingerprints as sensitive listening information;
   minimise, protect and delete them according to an explicit retention policy.
2. Detect and explain possible file and record overlap locally, showing the
   listener the affected batches, date ranges and counts without exposing raw
   history to a service. A hash can identify matching file bytes, not prove two
   matching records are the same event. Filename, timestamp, track, duration,
   and even complete row equality are not proven event identifiers. Never
   silently drop rows, including identical rows within one file; avoid simplistic
   set-based matching across files that loses occurrence multiplicity.
3. Give the listener a clear, reversible choice between keeping inputs separate,
   excluding a whole batch, or reviewing an explicitly described proposed
   reconciliation. Preserve original rows and multiplicity, make uncertainty
   visible, and do not claim exact overlap without reliable identity evidence.
   Define how selections affect counts before implementing any merge policy.
4. Process a stable, private snapshot of the complete selected source set and
   associate results with the exact bytes actually consumed. Detect changes to
   the source set and abort or retry rather than certify mixed or stale results.
   Consider changes during snapshot creation and changes that revert, not just
   a single hash before and after processing.
5. Commit a new cache and its metadata as one recoverable generation, only
   after successful processing and validation. Keep the last usable generation
   until the new one is safely committed; consider process crashes, disk-full,
   concurrent launches and filesystem durability. If offering an older result,
   clearly label it stale and obtain the listener's choice rather than presenting
   it as current. Preserve existing privacy and schema invalidation rules.

## Practical guidance and recovery today

- Keep a private backup of every original export outside the active history
  folder before copying, replacing or reorganising files. Do not upload history
  or cache files to an issue, AI tool or other service for diagnosis.
- Stop the dashboard before changing inputs; wait for copying to finish before
  launching. This reduces, but does not eliminate, the source-change race.
- The active folder is `data/raw/SpotifyExtendedStreamingHistory/`. Keep only
  the intended matching audio files there. Do not place overlapping export sets
  together unless double counting is acceptable. A newer export may or may not
  cover the older one completely: verify coverage privately before excluding
  anything, and preserve backups when uncertain. Files with the same name can
  overwrite each other in Finder; do not assume replacement merges history.
- If a rebuild fails, stop changing files and restore the known-good source set
  from backup; relaunch. If the old cache matches, it can be reused; otherwise a
  successful rebuild is needed. An interrupted write may leave a temporary
  cache file containing sensitive data; remove it only when no dashboard launch
  is running. Cache files are local pickle files; never restore or open an
  untrusted cache. Reprocessing does not fix overlapping or missing input files.

## Remaining gaps

The tests do not establish a reliable cross-export event identity, real export
coverage, the frequency of overlap, or a suitable listener-facing reconciliation
workflow. They do not simulate every file-read race, an actual process kill,
power loss, disk durability failure, concurrent writers, all partial writes,
or the full browser startup. The launcher failure test substitutes enrichment
and runs the real pipeline and cache against synthetic paths; it is not an
end-to-end UI test. Point-in-time snapshot semantics, durable cache transactions,
user choice, privacy retention and recovery UX require follow-up design and implementation.
