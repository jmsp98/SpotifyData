# Synthetic classification evaluation foundation

`prototypes/classification_evaluation.py` is an isolated, in-memory prototype.
It takes only caller-constructed objects, performs no file or network access, and
is intended exclusively for fabricated data. It is not integrated into the app,
does not scan history or a catalogue, and produces no measured real accuracy or
coverage. It cannot verify that callers have supplied synthetic data.

`Record` represents one unexpanded listen, not an expanded credit row. Eligibility
exclusions use the first applicable reason: non-music, missing artist, missing
track, invalid/unknown duration, then over one hour. Duration must be an integer
number of milliseconds from zero through 3,600,000 inclusive; a play is at least
30,000 milliseconds. Artist and track strings are used exactly as supplied for the
provisional song key. This key can merge recordings or namesakes and split aliases;
URIs are counted separately, not treated as verified recording identities.

`Context` represents an album-artist lookup; its name must be consistent across
records for the same artist and album. Missing album contexts count once per artist
under `missing_album` in the operational state table, but per record in
missing-album counts; `not_eligible` counts known albums ineligible for lookup.
The table is mutually exclusive for each label type. Retained results retain their match
state while incomplete or stale results are separately flagged. A no-candidate
state means no candidate found in the searched source and scope, not source
absence. Ambiguity and artist estimates are flags, not proof of identity.

`calculate_coverage` reports song, record, play and listening-time numerators and
denominators; an undefined ratio is `None`. Song coverage is the union across
contexts, with partial and conflicting classifications reported separately.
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

This foundation does not implement full issue acceptance: independent real review,
hard-negative selection, recording-level identity decisions, artist-estimate-only
accuracy, per-song ratios, weighted or clustered estimates, distribution distortion,
confidence intervals, uncertainty bounds, safe disclosure, or real-history ingestion
remain future work. A separately authorised, privacy-reviewed plan is necessary
before using real history; the research plan also requires frozen inputs and a
review protocol. The authoritative issue was not available locally when this slice
was implemented.

To run only the synthetic unit tests later: `uv run pytest tests/test_classification_evaluation_synthetic.py`.
They were not run as part of this change.
