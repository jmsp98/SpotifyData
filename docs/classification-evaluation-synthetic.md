# Synthetic classification evaluation foundation

`prototypes/classification_evaluation.py` is an isolated, in-memory prototype.
It takes only caller-constructed objects, performs no file or network access, and
is intended exclusively for fabricated data. It is not integrated into the app,
does not scan history or a catalogue, and produces no measured real accuracy or
coverage. It cannot verify that callers have supplied synthetic data.

Run the self-contained fabricated demonstration from the repository root with
`python -m prototypes.classification_report`. It reads no input files and prints
JSON: genre and style coverage, operational states and flags, sample sizes and
descriptive independent-review metrics. The paired self-comparison demonstrates
the comparison interface, not an improvement. Its aggregate-only output is not a
privacy guarantee for other inputs; the prototype itself returns identifiable
frames and review details. Do not pass real history to it under this protocol.
The uniform sample contains all four fabricated songs, but one song has a record
with a missing album context and therefore abstains from label metrics. The
exact-label-set accuracy denominator is three resolved songs; its interval and
the paired comparison interval are withheld because not all sampled songs resolved.

`Record` represents one unexpanded listen, not an expanded credit row. Eligibility
exclusions use the first applicable reason: non-music, missing artist, missing
track, invalid/unknown duration, then over one hour. Duration must be an integer
number of milliseconds from zero through 3,600,000 inclusive; a play is at least
30,000 milliseconds. Artist and track strings are used exactly as supplied for the
provisional song key. This key can merge recordings or namesakes and split aliases;
URIs are counted separately, not treated as verified recording identities.

`Context` represents an album-artist lookup; its name must be consistent across
records for the same artist and album. `context_states` counts distinct known
album-artist contexts, not songs or records: repeated records sharing an artist
and album contribute once. Records without an album are excluded from this table:
`missing_album_records` counts eligible records, and
`artists_with_missing_album_records` counts distinct artists with such records.
Those measures have different units and must not be added to context counts.
`not_eligible` counts known albums ineligible for lookup. The table is mutually
exclusive for each label type. Retained results retain their match state;
`context_flags_by_state` separately counts `retained`, `stale`, their intersection
`retained_stale`, and retained results with an unavailable lookup as
`retained_incomplete`. These flags overlap and must not be added. In particular,
a standalone `stale` flag is allowed without `retained` and likewise describes
the supplied result's freshness, not evidence of a current lookup.
A retained or stale no-candidate result describes the earlier search, not a
current search or current source absence. `search_outcome_unknown`
means a no-match result has no stated completed search scope. A no-candidate
state requires a caller-supplied `searched_scope`, asserting a completed search in
that scope, not source absence. The evaluator cannot verify that assertion.
Ambiguity and artist estimates are flags, not proof of identity. Scope text stays
in the caller's `Context` and is not included in coverage aggregates. Other
interfaces return private identities, and aggregates are not disclosure-safe by default.

`calculate_coverage` reports `labelled` with categories `any`, `unambiguous`,
`ambiguous` and `artist_estimate`; each has `songs`, `records`, `plays` and
`milliseconds` ratios with `numerator`, `denominator` and `value` (None when the
denominator is zero). Each denominator is the entire eligible population for that
unit, not just labelled items. A category counts only contexts with labels of the
requested kind. `unambiguous` means the context ambiguity flag is false, not that
the identity is verified; `artist_estimate` is an overlapping flag, not a separate
confidence tier. Estimates and retained or stale labelled results remain in `any`
and the applicable flag categories. The supplied adapter does not provide estimates.
Each coverage object includes `interpretation.unambiguous` and
`interpretation.no_candidate_in_searched_scope` as displayable cautions: the former
is not verified identity or confidence and may include stale, retained or estimated
results; the latter is a caller assertion, not an independently verified search or
evidence of source absence. Display these cautions alongside the corresponding
measures and states rather than presenting their names as confidence claims.
For songs, each category counts an exact artist-track key if any of its contexts
qualifies, so unambiguous and ambiguous song counts can overlap and need not sum to
`any`. For records, plays and milliseconds, ambiguity categories partition the
labelled total; estimate counts can overlap either. Missing albums, unavailable
results, unresolved candidates and matched contexts without labels do not count as
labelled, but remain in denominators. Partial and conflicting song classifications
are reported separately; their flags can also overlap.
The [draft prototype output changes](classification-baseline-workflow.md#draft-prototype-output-changes)
describe the breaking schema and search-state changes from the previous output.
`sample_songs` sorts the song frame, then draws a uniform sample without replacement
and separately seeded time-proportional draws with replacement; repeat weighted
draws remain in the output, and zero-time songs cannot appear in those draws. The
seed, frame and draw lists are returned
for reproducibility and must never be treated as safe publication aggregates for
personal data.

`Context.match` is the pipeline's lookup state; `Reference.match` is the
reviewer's independent context match outcome. `evaluate_reviews` requires explicit
context-level reference labels and identity outcomes. `None` reference labels,
missing contexts, an unresolved reviewer `Reference.match`, and unresolved song
identity make the entire song abstain from label metrics, even if the reviewer
supplies labels for the unresolved match. An unresolved pipeline `Context.match`
does not itself cause abstention: with complete, resolved independent review, the
pipeline's empty label prediction can be scored against the reference labels. A
reviewer's rejected match is a resolved match outcome, not a statement that
independently reviewed reference labels are absent.
An empty set is an explicit reviewed absence. Context match and candidate metrics
also exclude contexts from songs with unresolved identity, counted separately as
`identity_unresolved_asserted_context_matches` and
`identity_unresolved_relevant_candidates`. For identity-resolved songs, context
metrics use the reviewed contexts even if other contexts or label references are
missing; unresolved individual match and candidate outcomes are separately counted.
It calculates resolved-only song-union micro label counts and context match/candidate counts.
It is descriptive for the supplied set, not a population estimator: it does not
apply sampling weights or retain weighted-draw multiplicities as review weights.
`compare_paired` checks identical eligible frames, reviews and label type before
comparing resolved song counts. The frame includes song keys and each eligible
record's context presence and name, duration and URI, but intentionally excludes
pipeline results, including `Context.match` and predicted labels. These may change
between runs; the independent reviews must remain identical. Its increased false-positive and false-negative
counts reflect increases in each song's total count, not newly introduced labels
when other errors disappear. Returned frame and review details are intended
only for synthetic use and are not privacy-filtered.

`evaluate_uniform_sample` evaluates the uniform song sample from `sample_songs`
against independent reviews. It reports exact agreement between the predicted and
reference song-union label sets, including two empty sets as agreement. This is
not recording-match precision or a replacement for label precision and recall.
The descriptive metrics retain unresolved and unreviewed counts. A conservative
two-sided 95% Hoeffding-Serfling bound uses the known finite population and simple
random sampling without replacement; a complete census has a zero-width interval.
The interval is withheld if any sampled song is unreviewed or has unresolved
identity, missing context, unresolved match or missing reference labels. A point
estimate on the resolved subset is descriptive and is not a population estimate.
`compare_uniform_samples` verifies the same full eligible frame, seed, draw count,
selected songs, reviews and label type before calculating the paired exact-agreement
change. Its interval uses the same bound on per-song differences in [-1, 1], and
is withheld unless all sampled songs resolve. These bounds may be very wide; they
do not account for reviewer error, biased references, or provisional song-key errors.

This foundation does not implement full issue acceptance: independent real review,
hard-negative selection, recording-level identity decisions, artist-estimate-only
accuracy, per-song ratios, weighted or clustered estimates, distribution distortion,
intervals for micro-ratios or weighted draws, unresolved-reference sensitivity bounds,
safe disclosure, or real-history ingestion
remain future work. A separately authorised, privacy-reviewed plan is necessary
before using real history; the research plan also requires frozen inputs and a
review protocol. Integration needs an adapter that provides unexpanded eligible
records and evidence-preserving album-artist lookup states; no shared production
identity type or production matching behaviour has been changed here.

For a separate synthetic-only song-level recording and label accuracy seam,
including descriptive weighted strata, time draws and paired regressions, see
[`classification-accuracy-synthetic.md`](classification-accuracy-synthetic.md).
Its metrics are not population inference and do not resolve the gaps above.

An isolated adapter and local aggregate command for explicitly supplied
pipeline-shaped rows and lookup snapshots are described in
[`classification-baseline-workflow.md`](classification-baseline-workflow.md).
The original evaluator's review and sampling functions remain synthetic-only;
the adapter does not validate real-history ingestion or authorise a private run.

To run only the synthetic unit tests: `uv run pytest -q tests/test_classification_evaluation_synthetic.py`.
