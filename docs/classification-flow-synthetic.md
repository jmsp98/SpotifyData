# Synthetic Classification Flow

`prototypes.classification_flow.run` is an isolated in-memory synthetic evidence
and abstention experiment for the narrow #60/#61 flow. It is not integrated into
the app, cannot verify inputs are synthetic, does not search a catalogue, access
the network, load history or write decisions, and does not complete either issue.

**Private output:** `FlowResult` retains caller-supplied search scope, raw caller
assertions and identity observations, identifiers, evidence and historical
decisions. Even if inputs are intended to be synthetic, the result can contain
private information. Treat the entire result, including aggregates, as private:
no output is approved for export, publication or treatment as verified data.
Only fabricated inputs may be used with this experiment.

## Interface And Safety

Supply a tuple of `SyntheticRecord(query, candidates, duration_ms, search_scope)`
objects. The query is a recording `Observation`; each `ReleaseObservation` pairs
an optional opaque observation key with a `ReleaseCandidate`. Inputs retain their
recording, release source, compilation state, identity and version assertions,
assessment references, and caller-supplied label assessments and rationales. The
candidate set is finite and caller supplied; an empty set is not proof of absence.
Candidate observation keys, when supplied, must be distinct. Different keys may
share a release source; all observations and their order remain visible, without
asserting they represent independent evidence.

An optional `history` tuple of `HistoricalDecision` objects supplies direct pair
decisions to an in-memory adapter for `IdentityReviewer`. The review retains
field-level evidence, candidate ambiguity, missing keys and historical decisions
requiring reconfirmation. It never produces a current identity link. The release
classifier's `confirmed` values and evidence references are caller assertions,
not evidence-bound current identity decisions. Matching names or identifiers,
a single candidate, and old confirmations do not resolve identity. A historical
rejection is visible even if a current assertion claims confirmation; neither
decision is silently applied or treated as a current link.

**This flow always abstains.** The current review and classifier APIs cannot
establish that a current confirmation is backed by consistent, unambiguous
evidence with no historical rejection. Therefore `RecordResult` exposes the
original input as `caller_asserted_record` alongside `review`, not a
`Classification`; genre, style and artist estimate states are always
`unresolved`. The nested identity, version and label support values, including
`confirmed` and `supported`, are unchanged caller assertions, not validated
decisions. Original labels remain only as supplied candidate observations, not
classifications, dispositions, votes or results.
No classifier is run, so no compilation preference or fallback is applied. The
three supplied compilation states remain distinct in the original observations.
Album and edition disagreements are retained as evidence, not automatically
reconciled or interpreted as proof of same or different recordings.

The separate `prototypes/release_classification.py` experiment implements its
own per-kind non-compilation preference and compilation fallback, and leaves
unknown compilation status unresolved. Those rules do not operate in this flow.
See `docs/release-classification-synthetic.md` for that experiment's separate
assumptions; its output is not approved for statistics. There is no source
independence inference, majority vote, support threshold, confidence score or
model tuning here. Artist estimates remain unresolved because this flow has no
reviewed artist links or defensible recurrence and independence model.

## Measures And Limits

Each input is assumed to be an already included fabricated music record. Duration
must be an integer from zero through 3,600,000 milliseconds. A play is at least
30,000 milliseconds; listening time includes shorter and zero-duration records.
The caller is responsible for input eligibility, record uniqueness and any
exclusions. Repeated inputs are distinct records; duplicate candidate editions or
source references never add records, plays or time.

For each of genre and style, `total` counts all supplied records, qualifying plays
and milliseconds as explicit denominators. `unresolved` equals `total`;
`provisional` is zero and `labels` is empty. The zero numerator is a consequence
of deliberate abstention, not measured classifier coverage or accuracy. The
denominators are only for the supplied included records, not an entire listening
history. No song grouping, identity inference, unknown-duration estimate or
production statistic is implied.

The in-memory decision adapter implements only the inspection seam expected by
`IdentityReviewer` and mirrors its recording-key namespace; it does not use or
modify the persistent corrections store. Enabling any transfer needs a supported
evidence-bound current-review contract, an explicit ambiguity and historical
conflict policy, independent evaluation and issue-specific acceptance review.

Focused check with an activated project environment already provisioned with
project and development dependencies (for example via `uv sync`):
`PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --active python -m pytest -q -p no:cacheprovider tests/test_classification_flow_synthetic.py`.
This command does not install dependencies; the pipeline package initialiser and
shared test fixtures import project dependencies including pandas. Offline setup
requires those dependencies to be installed already or available in uv's cache.
