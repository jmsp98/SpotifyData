# Reusable Discogs Catalogue

Build one local SQLite catalogue from a releases dump and optional masters and artists dumps. Both double-clickable launchers call the same importer. Keep label IDs and names from releases; defer the labels dump. The catalogue contains no listening history and is never built on dashboard launch.

## First Delivery

1. Stream the XML without retaining earlier releases. Index track title and credited artist. Keep release and master IDs, edition date as supplied, country, formats and descriptors, genre/style tags, label credits, track position/duration, and track/release credits with their role and name variation. Store documented artist aliases as links, not interchangeable profile identities.
2. Provide `import-discogs.bat` and `import-discogs.command`, plus a CLI for explicit sources and output on another drive. Skip unchanged source snapshots and schema. Validate a replacement before publishing it, preserve the current catalogue on failure, and prevent overlapping builds. Reserve free space for both databases and scratch work; a free-space check is not a hard quota.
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

After the normal project setup, double-click `import-discogs.command` on macOS or `import-discogs.bat` on Windows. The Windows launcher requires `uv` and an environment created with `uv sync`. By default the launchers read `data/discogs` and write `data/discogs/discogs.sqlite`. The newest standard `*_releases.xml.gz` filename determines the snapshot; optional masters and artists must have the same filename prefix. The labels dump is ignored.

Use an existing folder on a larger drive for a full catalogue. Quote paths containing spaces:

```bash
./import-discogs.command --dump-dir /path/to/discogs --output "/Volumes/Music SSD/discogs.sqlite"
```

```batch
import-discogs.bat --dump-dir "D:\Discogs dumps" --output "E:\Catalogue\discogs.sqlite"
```

To inspect candidates without rebuilding:

```bash
./import-discogs.command --output "/Volumes/Music SSD/discogs.sqlite" \
  --track "I Go (Soulwax Remix)" --artist "Peggy Gou"
```

The importer compares filenames, sizes, modification times and its catalogue version, not complete content hashes. Use `--force` to rebuild files with preserved metadata. When changing the schema or stored normalisation, bump the catalogue version in `scripts/import_discogs.py`. Close programs using the database before refreshing on Windows. If the machine kills an import and leaves an `.import-lock` directory, verify the importer is no longer running, then remove only that scratch directory before retrying. Do not remove the published database.

The default guard leaves a 10 GiB free-space floor and initially requires twice the compressed input size above that floor. This is a conservative starting check, not a size forecast or guarantee. Checks monitor the destination filesystem; SQLite may also use the system temporary filesystem for index sorting. Ensure both have headroom. `--allow-tight-space` skips only the initial estimate, and `--minimum-free-gib` changes the floor.

## Bounded Build Measurements

Three 3,000-release windows starting at positions 0, 500,000 and 2,000,000 produced SQLite files of 4.27 MB, 7.00 MB and 6.70 MB respectively, with 17,318 to 24,780 tracks per window. Each isolated build took under one second after extraction. These windows are not representative of the whole dump and exclude masters, artists and full-build temporary storage. A complete build on the internal drive was not attempted.
