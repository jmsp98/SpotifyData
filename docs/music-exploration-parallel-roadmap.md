# Music Exploration Parallel Roadmap

Status: approved and in progress. This document records the batch discussed
after PRs #104-#112 were merged. The decisions below are approved for this
batch; #69 remains an investigation and its actual artist-credit policy needs
separate approval. Check current issue and PR status before starting. GitHub
Issues remain the source of truth for acceptance criteria.

The goal is to improve trust in analytics and make the imported music library
easier to explore, while maximising independent parallel work. The previous
batch is recorded in [the earlier roadmap](parallel-work-roadmap.md).

## Proposed Decisions

These decisions are approved for this batch. The artist-attribution decision
approves investigation only, not a particular credit policy:

| Decision | Approved approach |
| --- | --- |
| Artist attribution | Investigate and compare policies first. Consider counting each distinct credited artist once per record, with primary-only and role-specific views, but do not change existing rankings without approval. |
| Album eligibility | Keep the current five-observed-track ranking default initially; allow all observed albums in the new browser and profiles. Consider an adjustable threshold separately. |
| First observations | Clearly distinguish the earliest included dated record from the earliest qualifying play, including selected-period and imported-history scope. |
| Skip statistics | Preserve the existing under-30-second rule. Treat the export's reported skip flag as a separate concept and investigate it under #67. |
| Dashboard layout | Preserve the current visual language and navigation during this batch. Investigate a more structured navigation separately. |

Album identity remains `(albumName, artistName)`. Observed tracks are not
necessarily a complete tracklist. First observations, gaps and milestones
describe the imported history, not proven lifetime listening or absence.

## Parallel Workstreams

The batch has 18 workstreams and targets up to 12 separate feature,
investigation and performance PRs. Workstreams are not necessarily 18 agents
running simultaneously throughout the batch. Each feature or investigation PR
should have a clear scope, its own branch and worktree, and independent review.

### Analytics Correctness

| Workstream | Issue | Deliverable |
| --- | --- | --- |
| 1 | [#69 Artist credits](https://github.com/jmsp98/SpotifyData/issues/69) | Reproduce duplicate-role and multi-artist cases using synthetic records. Compare primary-only, all-credited and role-specific measures, labels, denominators and cache effects. Propose a policy; do not change attribution without a product decision. |
| 2 | [#74 Album eligibility](https://github.com/jmsp98/SpotifyData/issues/74) | Document where the five-track threshold applies, compare fixed, adjustable and no-threshold options, and propose clear ranking explanations and a migration approach. |
| 3 | [#65 Lookup observations](https://github.com/jmsp98/SpotifyData/issues/65) | Verify and, if needed, implement accurate first-observation and first-qualifying-play labels for all-time and selected-period profiles. |
| 4 | [#67 Reported skips](https://github.com/jmsp98/SpotifyData/issues/67) | Propose definitions and denominators for short records and the separately reported skip flag, including unknown values. Coordinate with #17. |

These target four separate PRs. Any explanation added to existing album
rankings must describe the actual period-scoped rule, not imply a known release
tracklist.

### Music Exploration

| Workstream | Issue | Deliverable |
| --- | --- | --- |
| 5 | [#72 Browse music](https://github.com/jmsp98/SpotifyData/issues/72) | Searchable, sortable and paginated artists, songs and albums beyond the top ten, with period and measure context and links to profiles. Retain the existing rankings. |
| 6 | [#73 Album profiles](https://github.com/jmsp98/SpotifyData/issues/73) | Search and navigate to an album by artist and title; show observed plays, listening time, track breakdown and history, with period and partial-data caveats. |
| 7 | [#23 Ranking controls](https://github.com/jmsp98/SpotifyData/issues/23) | Reconcile the current shared year controls against the issue and implement any remaining work without changing the distinct tables or album identity. |

These target up to three PRs. The browser and album-profile agents can work
concurrently once album eligibility, identity and navigation interfaces are
agreed. An album profile may include first and most recent observations,
distinct observed tracks and popular years if their semantics are clear and
the underlying data supports them.

### Listening Insights

| Workstream | Issue | Deliverable |
| --- | --- | --- |
| 8 | [#16 Discoveries](https://github.com/jmsp98/SpotifyData/issues/16) | Show first observed artist appearances in imported history. Calculate first appearances over all imported history, even when presenting a selected period. Retention and breakthrough measures can follow under #81. |
| 9 | [#17 Skip statistics](https://github.com/jmsp98/SpotifyData/issues/17) | Explore records under 30 seconds with labelled counts, rates and representative breakdowns. Do not equate short records with dislike or silently treat unknown durations as known. |
| 10 | [#20 Milestones](https://github.com/jmsp98/SpotifyData/issues/20) | Show clearly defined cumulative play and listening-time thresholds or notable days, with explicit selected-period and imported-history semantics. |
| 11 | [#22 Repeat listening](https://github.com/jmsp98/SpotifyData/issues/22) | Provide at least one defined repeat measure and one concentration or loyalty measure. Consider song-based concentration first to avoid depending on the artist-credit decision. |

These target four separate PRs. Plays exclude short records; listening time
includes them. Define thresholds, denominators, ties and empty states before
implementation. Coordinate discovery terminology with #65 and skip measures
with #67 rather than creating conflicting definitions.

### Performance and Quality

| Workstream | Issue | Deliverable |
| --- | --- | --- |
| 12 | [#68 Performance](https://github.com/jmsp98/SpotifyData/issues/68) | Update the reproducible synthetic baseline for startup, cache state, tab changes, period selection, Lookup, rankings and representative new interactions. Report elapsed time, memory, limitations and evidence-based next steps. |
| 13 | Issue reconciliation | Check #15, #19, #21, #66, #71 and #75 against current merged code, tests and acceptance criteria. Close only issues confirmed complete, with evidence; leave others open. |
| 14 | Browser regression | Independently exercise desktop and mobile journeys across the merged features and proposed changes. Record unverified accessibility or appearance limitations. |
| 15 | Analytics review | Independently review metric definitions, synthetic boundary tests and cross-feature consistency before PR publication. |

The performance work targets one PR; issue reconciliation and verification
are separate activities. Use multiple synthetic history sizes, including
10,000 and 100,000 records where practical. Measure before optimising, and do
not publish personal listening data.

### Future Research

These three read-only workstreams prepare a later batch; they do not authorise
speculative feature changes or new issues without demonstrated need.

| Workstream | Issues | Investigation |
| --- | --- | --- |
| 16 | [#77](https://github.com/jmsp98/SpotifyData/issues/77), [#80](https://github.com/jmsp98/SpotifyData/issues/80) | Album listening runs, lasting favourites and concentration. |
| 17 | [#78](https://github.com/jmsp98/SpotifyData/issues/78), [#81](https://github.com/jmsp98/SpotifyData/issues/81), [#82](https://github.com/jmsp98/SpotifyData/issues/82) | Musical evolution, taste changes, discovery retention and ranking movement. |
| 18 | [#79](https://github.com/jmsp98/SpotifyData/issues/79) | Insight-led Overview and dashboard information architecture, including whether the growing sidebar needs a different structure. |

## Orchestration and Ownership

The orchestrator owns shared interfaces and integration, assigns independent
worktrees, resolves conflicts, reviews results and coordinates separate PRs.
Independent reviewers should not review their own implementations.

| Shared area | Proposed owner |
| --- | --- |
| `app.py` and navigation registration | Orchestrator |
| Shared period selector | Orchestrator |
| Shared benchmark expectations | Performance owner |
| Cache schema changes | Orchestrator |
| Lookup integration | Designated Lookup owner |
| Shared browser fixtures | Verification owner |
| Feature modules and feature-specific tests | Respective implementation owners |

Agree shared contracts before dependent work starts. Where practical, feature
agents should work in separate modules and tests, with shared wiring assigned
explicitly. Do not force a new module structure if the existing architecture
provides a better seam. Separate worktrees do not automatically mean separate
PRs; state the intended PR boundary and base branch for each task.

## Execution Waves

1. Start correctness investigations, Lookup, benchmarks, issue reconciliation
   and future research in parallel.
2. Start milestone, repeat, skip and discovery work in parallel once each
   feature's metric definitions are agreed.
3. Start the music browser and album profiles once album policy and navigation
   contracts are agreed; develop them concurrently with non-overlapping file
   ownership where possible.
4. Integrate and independently review each feature as it becomes available.
5. Run combined verification in a separate integration worktree and publish
   separate PRs as dependencies are satisfied. Stack dependent PRs only when
   necessary and identify their merge order.

Do not silently rewrite established artist or album rankings. Track cache
invalidation when persisted calculations change. Keep core functionality
offline and never silently delete or deduplicate listening records.

## Verification

- Use synthetic histories for unit, integration, benchmark and browser tests;
  do not read or publish private histories or caches for agent work.
- Test boundaries, ties, unknown and empty data, partial imports, date-period
  semantics, composite album identity and accessibility as relevant.
- Run formatting and relevant tests for each PR, with independent review and
  desktop/mobile Chromium journeys for UI changes. Use the already installed
  Playwright Chromium; do not scan installed applications.
- Run the combined synthetic suite and browser journeys in an integration
  worktree. Record any remaining screen-reader, launcher or online-appearance
  gaps without claiming they were verified.
- Preserve existing worktrees and unrelated changes. Do not merge PRs on the
  listener's behalf unless separately authorised.

The larger classification programme remains a separate future batch because
its data, dependency and validation requirements differ from these changes.
