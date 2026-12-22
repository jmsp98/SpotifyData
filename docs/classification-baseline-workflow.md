# Classification baseline workflow

This is an isolated, synthetic-first local research adapter for #37, not a
production classifier. It performs no lookup, catalogue scan, pipeline run or
network access. No personal data was used to develop or test it. The fixture
command from the repository root is:

```sh
uv run python -m prototypes.classification_baseline --records tests/fixtures/classification_baseline_records.json --lookup tests/fixtures/classification_baseline_lookup.json --seed 37 --draws 100
```

It prints JSON to standard output. The two fixtures are invented; the results
are demonstrations, not measured coverage. Run the focused synthetic tests with
`uv run pytest -q tests/test_classification_baseline_synthetic.py tests/test_classification_evaluation_synthetic.py`.

## Input contract

Both paths are mandatory JSON arrays of objects, with no default input or output
paths. Record objects are unexpanded preprocessed music rows with `artistName`,
`trackName`, `albumName`, `msPlayed`, and optional `spotifyTrackURI`. Every record
must contain all four required keys, even when its value is null. Null or blank
identities are permitted and handled by the evaluator. `msPlayed` must be null or
integral numeric milliseconds; integer-valued floats are accepted, but fractional
milliseconds and positive or negative infinity are rejected rather than rounded or
silently treated as missing. DataFrame NaN is treated as a missing duration and
excluded, as is null. Python's JSON parser also accepts non-standard `NaN` as missing;
portable JSON should use `null` instead. Expanded artist rows marked with `artist_role` or `originalArtistName`
are rejected; unmarked duplicated inputs cannot be detected automatically.
Only supply each original record once, and resolve overlapping imports separately.

Lookup objects have unique `(albumName, artistName)` keys and explicit `matched`,
`ambiguous`, `genres`, and `styles` fields. `matched: true` requires a Boolean
ambiguity flag and both label lists, including explicit empty lists. It is an
operational album match, not a verified recording identity. The current lookup
unions labels from ambiguous matches; these remain labelled and flagged ambiguous,
not confirmed. `matched: false` alone produces `search_outcome_unknown`; it does
not establish what search was completed. An optional nonblank `searched_scope`
on a false row asserts that a search of the described scope completed and no
candidate was found; only then does the report say `no_candidate_in_searched_scope`.
The caller must validate and retain that potentially sensitive provenance locally;
the aggregate JSON does not include the scope text or verify it. An explicit
`matched: null` or a missing album-artist lookup row means
unavailable/incomplete, not no candidate. A lookup row missing its required
`matched` field is rejected. A matched row with an explicit empty list has no label of that type. Missing label
fields are rejected, not treated as evidence of absent labels. Missing album is
distinct. The current lookup does not expose unresolved candidate details or
per-row freshness, and the adapter cannot manufacture them. A false result can
still be stale or have incomplete provenance; establish that separately before
interpreting it. No result implies absence from Discogs or other sources.

For programmatic use, `adapt_records(dataframe, lookup_rows)` returns private
`Record` objects, and `baseline_report(records, seed, draws)` returns aggregate
counts. The CLI accepts the same schema; it does not generate pipeline exports.
`RunPipeline.get_all_data()['records']` is unexpanded but **already excludes**
non-music, null artist/track identities, unknown durations and overlong records;
it cannot reconstruct raw exclusions. `DataPreprocessor.all_plays` includes unknown
durations, but has already removed non-music, null artist/track identities and overlong
records. The pipeline does not necessarily remove blank identities, may omit
`albumName` entirely, and preserves fractional milliseconds. The adapter rejects
missing required columns and fractional durations and excludes blank identities;
it is therefore not a drop-in adapter for every valid production frame. The report's `raw_records` and exclusions refer only to supplied rows,
not the raw export. A complete-history baseline needs a separately designed,
privacy-reviewed capture of the full import and preprocessing exclusions, with
overlap and source completeness recorded. Available history is not necessarily
lifetime history. Record source, preprocessing, lookup completeness, revisions
and configurations locally before comparing runs.

## Measures and review

Genre and style are separate. Eligible rows have nonblank artist and track and
integral duration from zero through 3,600,000 ms inclusive. Songs are distinct
exact `(artistName, trackName)` keys in eligible rows, including short-only songs;
this provisional identity can merge recordings or namesakes and split aliases.
For each label type, `coverage.<genre|style>.labelled.<category>.<unit>` contains
`numerator`, `denominator` and `value` (null when the denominator is zero).
Categories are `any`, `unambiguous`, `ambiguous` and `artist_estimate`; units are
`songs`, `records`, `plays` and `milliseconds`. All category denominators are the
same eligible totals for that unit. `any` includes ambiguous and estimated labels;
unambiguous means the ambiguity flag is false, not a verified match. A song is
counted in each category for which any context has labels, so a song with both
ambiguous and unambiguous labelled contexts appears in both; do not add those song
counts. For records, plays and time, ambiguity categories partition labelled totals;
estimates overlap either. The lookup adapter cannot represent artist estimates, so
its estimate counts are zero, not evidence that no estimates exist elsewhere.
An explicit `artist_estimate` lookup field is rejected, not silently discarded.
Each coverage object contains `interpretation.unambiguous` and
`interpretation.no_candidate_in_searched_scope` cautions for display alongside
those results. The first is not a confidence level and may include stale, retained
or artist-estimated results in the evaluator; the second is only a caller assertion
of a completed search, not independent verification or evidence of source absence.
The adapter cannot model freshness, retained results or artist estimates.
Play coverage counts individual labelled records of at least 30,000 ms. Time
coverage counts labelled milliseconds among all eligible records, including short
ones. Each record counts once regardless of number of labels. Missing album,
unavailable, unresolved and explicitly empty labels are unlabelled, not evidence
that music has no genre or style. Retained or stale labels remain counted and flagged
in the evaluator. Context-state counts, partial/conflicting songs, missing albums and
URI availability are reported. `context_states` counts only distinct
known album-artist contexts; `missing_album_records` counts eligible records and
`artists_with_missing_album_records` counts distinct artists. These are different
units and must not be summed into a shared context denominator. URIs are not verified recording IDs.

## Draft prototype output changes

This changes the draft prototype output incompatibly: the former top-level
`songs`, `records`, `plays` and `milliseconds` fields within each label-type
coverage object moved to `labelled.any.<unit>`. New labelled flag categories are
described above; no aliases for the old fields are provided. A `match="none"`
context, including an adapter `matched: false` row, previously counted as
`no_candidate_in_searched_scope` whenever available or retained. It now counts as
`search_outcome_unknown` unless a nonblank `searched_scope` explicitly asserts a
completed search. `context_flags_by_state` additionally reports `retained` and
`retained_stale`; these overlap with `stale` and `retained_incomplete`.
For retained or stale no-candidate results, the scope refers to the earlier search,
not evidence of a current search or source absence. The adapter does not model
retained or stale results. Update the draft PR description with these breaking
output and semantic changes when the PR is next updated.

`sample_songs(records, seed, draws)` from the existing evaluator returns a sorted
private frame, uniform draws without replacement, separate time-proportional draws
with replacement, draw probabilities and overlap. The report exposes only counts;
sampling keys and repeated draw multiplicities must be kept locally for review.
Review all contexts independently and blind to predictions where feasible. For
identical frames and independent `SongReview` objects,
`evaluate_uniform_sample` and `compare_uniform_samples` support paired label
errors and exact-set agreement, with a conservative 95% bound only when every
sampled song resolves. See `classification-evaluation-synthetic.md` for the
review schema, uncertainty, and abstention rules. The paired interface rejects
changed frames or reviews; snapshot provenance still needs manual verification.
Unweighted context-match precision is not recording-level precision. Weighted
draws are a review design, not a weighted accuracy estimate; targeted hard
negatives must be analysed separately, not pooled into random estimates.

## Privacy and gaps

Inputs, lookup labels, review manifests, seed and samples can reveal personal
listening or metadata. Keep them on the local machine in access-controlled,
git-ignored storage; do not send them to an AI tool or commit them. The CLI prints
only aggregates, but small cells, ratios and combinations of reports may identify
individuals or listening; inspect, suppress or coarsen before publishing any
aggregate. Errors may expose file paths. No automatic disclosure control is
provided. Do not pipe private output to shared logs or terminals.

No real baseline, full-history review, source absence claim, calibrated label
precision/recall, recording-match precision, artist-estimate quality, hard-negative
review or distribution-distortion estimate has been established. The adapter is
not a validated raw-history ingestion path and does not model lookup freshness or
candidate search scope. #56's catalogue resource and feasibility gate remains
independent; this workflow neither proposes an index architecture nor authorises
a real dump scan. No production matching or dashboard behaviour is changed.
