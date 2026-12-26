# Reusable Discogs Catalogue

## Selective Catalogue Plan

1. Measure the listening scope locally: distinct tracks and main, featured and remix credits; artist ID resolution, ambiguous names, and additional explicitly linked aliases. Do not retain listening events in the catalogue or publish names.
2. Scan releases to EOF. Retain the full track list of releases by selected artist IDs and aliases, except multi-artist compilations and unrelated artists on split releases; retain just relevant credited tracks there. A listened title can recover evidence for an unresolved artist only when the release supplies a matching credit. Do not expand through collaborators, group memberships, or incidental credits. Preserve exact versions and scopes.
3. Keep the existing atomic refresh, make the Mac launcher default to the selective build, and report progress, retained counts and space usage. A new artist or updated dump can trigger a rescan; replaying existing tracks must not. Manual full builds remain available, not the default in the launcher.
4. Evaluate every eligible distinct listening song and its listening minutes against the built catalogue. Keep old master lookups, new catalogue-supported genre evidence, and unknowns separate. Never equate retrieval with reclassification or assume the Diana Ross instrumental is the regular remix. Do not change dashboard tags as part of this test.
5. Update PR #192 with evidence from a completed real scan and whole-library evaluation. Report observed database size, runtime, coverage, conflicting candidates and regressions. Do not mark the work done on partial or synthetic evidence alone.

Build one local SQLite catalogue from a releases dump and optional masters and artists dumps. A double-clickable Mac launcher calls the importer. Keep label IDs and names from releases; defer the labels dump. The catalogue contains no listening history and is never built on dashboard launch.

## First Delivery

1. Stream the XML without retaining earlier releases. Index track title and credited artist. Keep release and master IDs, edition date as supplied, country, formats and descriptors, genre/style tags, label credits, track position/duration, and track/release credits with their role and name variation. Store documented artist aliases as links, not interchangeable profile identities.
2. Build through `refresh-genres.command`, or use the importer CLI for explicit sources and output on another drive. Skip unchanged source snapshots and schema. Validate a replacement before publishing it, preserve the current catalogue on failure, and prevent overlapping builds. Reserve free space for both databases and scratch work; a free-space check is not a hard quota.
3. Offer read-only track-first candidate search with credited artist narrowing. Preserve remix, edit, and instrumental qualifiers. Compare exact and normalised evidence without accepting title-only matches. Expose actual credit scope: featured artists and remixers can be associated with the relevant track; release credits remain release-wide. Do not copy listening to every alias or sum role appearances as independent events.
4. Verify the import, refresh, failed refresh, indexed search, and matching examples independently. Benchmark several bounded catalogue windows before a full build. Do not run a full build on the internal drive without measured headroom; an external SSD can hold the catalogue.

## Acceptance Cases

- Peggy Gou: find the exact Soulwax remix.
- Gorillaz: treat an embedded featured credit as an alternate title form, not a reason to drop the specific remix.
- Ebo Taylor: accept a plausible spacing variant on a compilation with an explicit track credit.
- SHY FX: surface the joint credit and version differences without calling every version identical.
- Diana Ross: distinguish the Eric Kupper remix from the instrumental; do not silently substitute one for the other.

This delivery supplies catalogue evidence, not automatic dashboard reclassification. A later dashboard integration will link matched listening events to credits, keep separate alias profiles by default, and deduplicate events in combined role or alias views. Release dates are not original recording dates, and a compilation's tags are not verified track genres.

## Use And Refresh

After the normal project setup, double-click `refresh-genres.command` on macOS. It reads `data/raw/SpotifyExtendedStreamingHistory` and `data/discogs`, and builds a listening catalogue only when needed. Refresh-created catalogues have a generation suffix (`discogs-listening.<generation>.sqlite`); the saved genre snapshot identifies the active generation. The newest standard `*_releases.xml.gz` filename determines the source snapshot. The selective build requires the artists dump with that same prefix; matching masters are optional. The labels dump is ignored.

Use an existing folder on a larger drive for a full catalogue. Quote paths containing spaces:

```bash
uv run --no-sync python -m scripts.import_discogs --history data/raw/SpotifyExtendedStreamingHistory \
  --dump-dir /path/to/discogs --output "/Volumes/Music SSD/discogs-listening.sqlite"
```

To inspect candidates without rebuilding:

```bash
uv run --no-sync python -m scripts.import_discogs --output "/Volumes/Music SSD/discogs-listening.sqlite" \
  --track "I Go (Soulwax Remix)" --artist "Peggy Gou"
```

The importer compares filenames, sizes, modification times, its catalogue version and the resolved listening scope, not complete content hashes. An unchanged scope skips the releases scan, but identifying the scope currently still reads the artists dump. New plays alone do not trigger a rebuild. New songs can change the selection for unresolved artists. The SQLite file stores resolved artist seed names for matching, not listening events; keep it private. Use `--force` to rebuild files with preserved metadata. When changing the schema or stored normalisation, bump the catalogue version in `scripts/import_discogs.py`. If the machine kills an import and leaves an `.import-lock` directory, verify the importer is no longer running, then remove only that scratch directory before retrying. Do not remove the published database.

The selective build leaves a 10 GiB free-space floor without assuming it needs twice the full dump size. An explicit import without `--history` still attempts a full catalogue and applies the larger upfront space guard. Checks monitor the destination filesystem; SQLite may also use the system temporary filesystem for index sorting. Ensure both have headroom. `--allow-tight-space` skips only the full build's upfront estimate, and `--minimum-free-gib` changes the floor.

## Whole-Library Evaluation

Once the selective build reports that it read every release, evaluate the history against the published database without changing the dashboard cache:

```bash
uv run --no-sync python -m scripts.evaluate_discogs_catalogue \
  --history data/raw/SpotifyExtendedStreamingHistory \
  --catalogue data/discogs/discogs-listening.sqlite \
  --lookup /path/to/existing/discogs_lookup.json
```

The evaluator uses original export artist and song strings, so its distinct-song count can differ from the dashboard's normalised catalogue. It measures the change from adding supported broad genres to existing tags, not replacement accuracy. All editions and compilation appearances are candidates, not independent votes. Only a direct alias link counts as identity evidence in the evaluation, even though the catalogue retains the whole explicit alias network.

Add `--song-families --progress` to recompute matching over the full history and then fill only empty album contexts. The song-family index (available after rebuilding the catalogue) finds sibling mixes without treating them as exact recording matches. Related versions, title variants, explicit remix credits and artist estimates are reported separately. These are broad genre decisions; they do not transfer styles or change the dashboard cache.

Use `--decisions-out` with a new path under ignored `data/` to save private per-context decisions, or `--compare-decisions` to compare a fresh run with frozen decisions and report added, lost and changed contexts. For an add-only pass against already accepted classifications, run `python -m scripts.refine_discogs_genres` with `--baseline`, `--expected` (the baseline's summary JSON), `--catalogue` and a new `--decisions-out` path. The refiner checks that every previously classified context is unchanged. A selective snapshot can miss tracks or releases; treat these as catalogue gaps rather than loosening recording identity or inferring genres from unrelated covers.

## Dashboard Snapshot

For a local cutover from an already validated import, use the rebuilt catalogue at `data/discogs/discogs-listening.sqlite` and keep the old file until launch is verified. If there is no live genre snapshot yet, run `./refresh-genres.command --seed <validated-private-decisions.json>` to start with the accepted decisions rather than recomputing them. An existing live snapshot takes precedence over the seed. Keep all decisions and lookup files under ignored local storage.

`launch.command` can read a published broad-genre snapshot at `data/cache/discogs_genres.json`. This does not open the SQLite catalogue. The snapshot uses the evaluator's schema version 1, with one decision per original `(artist, track, album)` context. A saved song-context genre takes precedence over album genres; styles are unchanged. A missing or invalid snapshot leaves the existing album lookup in use. The dashboard cache tracks the snapshot contents, so a successful publish takes effect on the next launch.

`refresh-genres.command` preserves accepted genres and styles. It publishes the song decisions, album lookup and active catalogue generation together in one atomic snapshot replacement. It retries unresolved contexts when the catalogue or matching code changes, and otherwise checks only new contexts. An interactive launch can offer the same refresh or open immediately; an unchanged dismissal is remembered. If new listening is outside the recorded catalogue scope, refresh offers a rebuild rather than treating those gaps as no match. To request a rebuild explicitly, run `./refresh-genres.command --rebuild-scope`. Do not point the evaluator at the live snapshot path.

## Bounded Build Measurements

Three 3,000-release windows starting at positions 0, 500,000 and 2,000,000 produced SQLite files of 4.27 MB, 7.00 MB and 6.70 MB respectively, with 17,318 to 24,780 tracks per window. Each isolated build took under one second after extraction. These windows are not representative of the whole dump and exclude masters, artists and full-build temporary storage. A complete build on the internal drive was not attempted.
