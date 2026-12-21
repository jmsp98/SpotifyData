# Album ranking eligibility

Investigation for [#74](https://github.com/jmsp98/SpotifyData/issues/74), based
on `origin/main` at `a766df1` and synthetic examples only. This records the
current behaviour and a proposal, not approval to change established rankings.
See also the earlier [investigation](parallel-investigation-findings.md#74-album-eligibility).

## Current behaviour

- An album is the pair `(albumName, artistName)`, not a title alone. Aggregation
  requires a non-empty album name and groups by this pair; missing artist keys
  are not grouped. Counts use the normalised `trackName`, with distinct non-null
  names counted from qualifying plays. A play is an included record of at least
  30 seconds; short records do not add tracks or plays. Repeated plays of the
  same name add plays, not distinct tracks. The names observed in an export are
  not a release's complete tracklist, and are not authoritative track IDs.
- The aggregation retains albums with fewer than five observed tracks. The
  ranking filter requires **at least five** and then orders eligible albums by
  qualifying play count. It applies to the Albums top 10, Overview top 20 and
  its album detail buttons and top-album highlight, and Your Music in Full's
  yearly top 10, album buttons and top-album highlight. Unique-album summary
  counts are not that ranking. See [aggregation](../src/pipeline/aggregations.py),
  [ranking](../src/dashboard/components.py), [Albums](../src/dashboard/tabs/albums.py),
  [Overview](../src/dashboard/tabs/overview.py) and
  [Your Music in Full](../src/dashboard/tabs/music_in_full.py).
- All-time rankings use all imported qualifying plays. Shared selected-period
  views recompute the aggregate from records in that selection. Albums' year
  tables count tracks within that year **and** the selection; tracks in other
  years cannot qualify it. Your Music in Full uses its own year selection, not
  the shared period control. For example, three tracks in 2023 and two in 2024
  qualify across both years, but not in either yearly ranking.
- The Albums table's `Tracks` value is the distinct observed-name count for
  the table's period, not the number of tracks on the release. The Albums tab
  now explains the threshold and its empty state. Overview and Your Music in
  Full still label their lists and highlights without explaining this cutoff;
  their highlights can say `N/A` when observed albums exist below it. Their
  album detail entry points are restricted to their respective ranked lists.

## Synthetic comparison

For one period, suppose qualifying plays produce these distinct album pairs:

| Album | Artist | Distinct observed names | Plays |
| --- | --- | ---: | ---: |
| Shared | Alpha | 1 | 100 |
| Shared | Beta | 4 | 40 |
| Long | Gamma | 5 | 5 |

| Policy | Result in descending plays | Trade-off |
| --- | --- | --- |
| Fixed minimum of five (current) | Long / Gamma | Stable existing rankings; excludes frequently played releases with fewer observed tracks, including potential short EPs. |
| Adjustable minimum, e.g. four | Shared / Beta, Long / Gamma | Transparent if the selected minimum is shown and used consistently; different settings make rankings less directly comparable. At one, all three appear. |
| No track threshold | Shared / Alpha, Shared / Beta, Long / Gamma | Straightforward play ranking, but changes established positions and may be dominated by a single heavily played track. |

The two `Shared` albums must never pool their tracks or plays. None of these
examples establishes release length, type, or a complete tracklist. An
adjustable minimum of one and no threshold are equivalent for these examples;
whether a future no-threshold view includes records without an observed track
name must be specified separately. Short-only albums have no qualifying plays
and do not appear in the current play-based album aggregate.

## Recommendation and coordination

Keep the fixed-five ranking default and existing results until the listener
approves a change. Make the eligibility rule and the relevant period visible
on every ranking and highlight, including empty states; distinguish observed
tracks from a complete tracklist. The small Albums-tab clarification in this
work does not change results. The remaining labels are follow-up work.

For the planned [music explorer #72](https://github.com/jmsp98/SpotifyData/issues/72)
and [album profile #73](https://github.com/jmsp98/SpotifyData/issues/73),
recommend browsing and profiling all albums observed in included records,
independently of the ranking threshold, including short-only albums with zero
qualifying plays and their included listening time. Carry artist and title
through selection, navigation, joins and display; define how records missing
either identity field are handled rather than merging them by title. Do not
equate observed tracks with a release tracklist, or short records with plays.
The existing play-based aggregate alone cannot provide short-only albums. This
proposal is not an implementation of browsing or profiles.

## Migration and verification

If a new default is approved, compare old and new results on synthetic data,
communicate that historic positions and highlights can change, and update all
ranking surfaces together. If an adjustable control is approved, label its
value and period and define whether it persists and whether it applies to
highlights; do not silently change other views. Browsing remains independent.

The current cache stores unfiltered aggregates, so a display-only explanation
or a filter applied to existing aggregate columns needs no cache migration or
schema bump. If cached frame shape, counting, or privacy rules change, bump
`CACHE_SCHEMA_VERSION` in [cache.py](../src/dashboard/cache.py) so old caches
are rejected and rebuilt from the source export; test the invalidation and
rebuild, including selected-period recomputation. Never persist personal data
in tests or commit exports or caches.

Use synthetic tests covering one, four and five observed tracks, repeated plays,
29,999/30,000 ms boundaries, same-title/different-artist pairs, selection and
year boundaries, no eligible albums, and consistency of tables and highlights.
For explorer/profile work additionally test short-only and empty states, stable
composite navigation, and the independence of browsing from ranking eligibility.
