# Release benchmark: isolated output option

This is a synthetic-only safety improvement for issue #38, not a real-dump
measurement, watchdog, or approval to run a real-data benchmark. The
[decision gate](discogs-release-index-decision-38.md) still applies. In
particular, no full index has been built and no safe memory, elapsed-time or
aggregate-disk budget has been established.

The optional `--output-dir` names a **new** worktree-local directory for a run.
Its parent must already exist and resolve inside the worktree; the final directory
is created exclusively and must not already exist, including as a symlink. The
database is still created exclusively with a UUID name. The source is opened
read-only before the output directory is created. If creation, parsing, space
checks or indexing fail, nothing is deliberately deleted; a directory or partial
database may remain. SQLite can roll back uncommitted changes on failure, so a
retained database is not necessarily a complete record of the attempted work.

A missing parent is reported as an argument error (exit status 2) before the
source is opened; no directory is created.

A relative `--output-dir` is resolved against the current working directory, not
the script's location, so run the command from the worktree root or pass an
absolute path that resolves inside the worktree.

If the final directory already exists (including as a symlink), the run fails
safely: the existing directory and its contents are left untouched and no new
database is written there. Choose a new, unused name instead.

For example, after ensuring `scratch` exists in the worktree, select an unused
name for a synthetic run:

```sh
uv run --offline python scripts/benchmark_discogs_releases.py --synthetic --output-dir scratch/NEW-UNUSED-RUN
```

For compatibility, omitting `--output-dir` retains the existing shared
`data/discogs` directory and unique database naming. The new option is recommended
for attribution, but it does not change benchmark bounds, SQLite settings, or
the existing 10 GiB free-space floor. Checks use the selected output volume,
before the database is created, every 100 scanned releases, and during index
creation. They are sampled: they can miss growth, be delayed by a large release
or blocking operation, and cannot reserve space or prevent overshoot. They do
not monitor all phases continuously. SQLite's memory journal and temporary store,
other processes, swap, transient files and writes elsewhere are not bounded.
The directory is not a sandbox and the script is not protected against another
process changing paths after validation. The benchmark does not establish a hard
time, memory, or aggregate disk limit, or prove that all temporary writes stay in
the directory. Do not treat this option as satisfying the real-data safety gate.

The automated tests use synthetic gzip input and cover the new directory, existing
paths and symlinks, source preservation, failure retention and sampled space
checks. They do not prove safety for real dumps, adversarial concurrent filesystem
changes, memory pressure or system-wide resource exhaustion.
