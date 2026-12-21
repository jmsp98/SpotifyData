# Synthetic release-classification slice

`prototypes/release_classification.py` is an isolated in-memory experiment for
issue #60, not a production classifier or a replacement for the existing lookup.
It accepts fabricated objects only; it performs no search, data loading, network
access, persistence or application integration. It cannot verify that inputs are
synthetic. This slice does not complete #60 or its blocked dependencies.

## Interface and assumptions

`classify(query, candidates, search_scope=...)` compares a supplied
`RecordingCandidate` against each supplied `ReleaseCandidate` using
`identity_evidence.compare_recordings`. Each candidate carries its recording and
release source references, explicit compilation state, identity and version
assessments with evidence references, and independently reviewed `Label` objects
with genre/style, support and rationale. The returned `Classification` retains
each original candidate, every identity observation and every label disposition.
The identity comparison itself remains unresolved. An empty candidate tuple means
only that no candidates were supplied within the stated scope.

The caller must supply independent evidence for a confirmed identity and version;
matching names, titles, credits or release labels alone are not confirmation.
The caller must also separately assess whether each release label is appropriate
for the track; the release tag alone does not establish that fact. These reviews
are inputs, not verified or inferred by this module. Bad caller assessments can
produce bad provisional results. No identifier or free-text observation by itself
proves identity. The gate requires present, matching normalised title and credit
sets on both sides; missing, different or partially overlapping values remain
unresolved. It also blocks differing or partially overlapping identifiers and
multiple distinct identifier values in the same namespace on either side. Both
version observations must be present and have exactly one identical normalised
value. These conservative checks apply even when caller assessments say confirmed;
they do not assert that a difference is a different identity. In particular, a
missing query version cannot be resolved solely by a broad caller confirmation.
No exact album match is required. Missing identifiers do not themselves confirm
identity: an eligible result still depends on caller-supplied identity and label
assessments, which are not checked for substance.
Missing, partial or conflicting values could describe legitimate recordings,
aliases, collaborations, multiple identifiers or version annotations, but remain
unresolved in this slice. This conservative policy can cause false negatives.

The `genres` and `styles` sets are provisional unions of caller-supported labels
for eligible candidates, **not approved classifications for statistics**. For each
label kind independently, an eligible explicitly non-compilation release with a
supported label makes eligible compilation labels alternatives; otherwise those
compilation labels are visible provisional fallback. Labels from releases with
unknown compilation status remain unresolved; they are neither preferred evidence
nor fallback and cannot suppress a compilation. This avoids treating a missing
compilation tag as evidence of either state, at the cost of possible false negatives.
All alternatives and unresolved or unsupported observations remain in `labels`.
This preference is an experimental rule, not a calibrated label-support threshold.
No counts, votes, or majority are used: duplicate editions cannot amplify support,
but no deduplication or independence inference is attempted. Sets collapse repeated
label values only; each individual source observation remains available.

The result has no correction store or correction-application mechanism; it does not
read, overwrite or preserve persisted corrections. It does not resolve identity,
verify evidence, calibrate support, assess catalogue recall, or measure real-world
accuracy. The synthetic evaluation test explicitly adapts provisional labels into
the existing evaluation prototype and uses a separately constructed synthetic
review; it demonstrates metric plumbing, not accuracy or label quality claims.
Identity/review policy, source provenance, edition dependence, statistics,
corrections and evaluation against #37 remain open work.

Focused check: `PYTHONDONTWRITEBYTECODE=1 uv run --no-project --with pytest pytest -q -p no:cacheprovider tests/test_release_classification_synthetic.py`.
