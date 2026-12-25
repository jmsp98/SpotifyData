# Synthetic Classification Flow

`prototypes.classification_flow.run` is an isolated in-memory synthetic evidence
and conservative positive-path experiment for #60/#61. It is not integrated into
the app, cannot verify inputs are synthetic, does not search a catalogue, access
the network, load history or write decisions, and does not complete either issue.
Only fabricated inputs may be used.

**Private output:** `FlowResult` retains caller-supplied scope, raw assertions,
observations, identifiers, evidence and historical decisions. Treat the entire
result, including aggregates, as private: nothing is approved for export,
publication, or treatment as verified data.

## Interface And Safety

Supply a tuple of `SyntheticRecord(query, candidates, duration_ms, search_scope)`
objects. The query is a recording `Observation`; each `ReleaseObservation` pairs
an optional opaque observation key with a `ReleaseCandidate`. Inputs retain their
recording, source, compilation state, identity and version assertions, assessment
references, and caller-supplied label assessments and rationales. The candidate
set is finite and caller supplied; an empty set is not proof of absence. For this
experiment the query key identifies one synthetic record occurrence, not merely a
recording. It must be stable and unique across occurrences; candidate keys, when
supplied, must be distinct within a record. Different keys may share a source.

An optional `history` tuple of `HistoricalDecision` objects supplies direct pair
decisions to an in-memory adapter for `IdentityReviewer`. The review retains
field-level evidence, candidate ambiguity, missing keys and historical decisions
requiring reconfirmation. It never produces a current identity link. The release
classifier's `confirmed` values and evidence references are caller assertions,
not evidence-bound current identity decisions. Matching names or identifiers,
a single candidate, and old confirmations do not resolve identity.

By default this flow abstains. To exercise a positive synthetic case, first
inspect `run((record,), history=history).records[0].review`. A caller may then
explicitly supply `CurrentIdentityApproval(record.query, record.candidates[0],
review, rationale)` in the `approvals` tuple of a subsequent `run`, with the
same history. The approval is compared by value with the complete query,
candidate release observation and current `IdentityReview`, including scope,
field-level evidence and historical decision. Changes invalidate it; duplicate
matching approvals also cause abstention. If a query occurrence key appears more
than once in a batch, every record with that key abstains, even if its duration or
candidate set differs or multiple approvals are supplied. Different occurrence keys
need separate approvals. The caller must not reuse a key for another occurrence in
another invocation: the in-memory flow has no cross-invocation memory and cannot
detect such reuse. An approval is an **unverified caller
assertion** that the displayed snapshot has been reviewed now, not a timestamp,
freshness mechanism, identity proof, or a production authorisation. An unchanged
snapshot can still be stale in reality. A fabricated approval can be constructed
without any review, so this interface must not be used as a trusted identity seam.

A positive result additionally requires exactly one candidate, distinct present
observation keys, no historical rejection, identical non-empty recording identifier
sets (every supplied identifier must have a counterpart),
confirmed caller identity and version assertions, one supported label, and
explicit non-compilation status. The standalone release experiment checks for
conflicting or missing titles, credits and versions and ambiguous or conflicting
identifiers. Names and a shared identifier are not independent identity proof;
the caller must explicitly assess namesakes and sources. Unknown compilation,
compilations, multiple candidates or labels, duplicate editions, uncertain
versions, conflicting labels, and missing evidence all abstain, even when supplied
with an approval. Album and edition differences remain evidence, not identity
proof. A historical confirmation alone still cannot authorise transfer; it can
only be paired with a new caller approval of its exact current snapshot.

`RecordResult.provisional_label` retains the full label assessment and rationale,
release observation and approval. It is a synthetic provisional result, not a
verified track-level label. The original inputs and review remain visible. Genre
and style have separate measures, but this experiment accepts exactly one label
in total: a record supplying both a genre and a style abstains for both.
No attribution is modified and no label or approval is persisted.

The separate `prototypes/release_classification.py` experiment implements its
own per-kind non-compilation preference and compilation fallback, and leaves
unknown compilation status unresolved. See `docs/release-classification-synthetic.md`
for its separate assumptions; its output is not approved for production statistics.
There is no source independence inference, majority vote, support threshold,
confidence score or model tuning here. Artist estimates remain unresolved because
this flow has no reviewed artist links or defensible independence model.

## Measures And Limits

Each input is assumed to be an already included fabricated music record. Duration
must be an integer from zero through 3,600,000 milliseconds. A play is at least
30,000 milliseconds; listening time includes shorter and zero-duration records.
The caller is responsible for input eligibility, record uniqueness and any
exclusions. Repeated inputs still contribute separate records to the denominator,
but repeated occurrence keys cannot receive labels. Duplicate candidate editions
or source references never add records, plays or time.

For each of genre and style, `total` counts all supplied records, qualifying plays
and milliseconds as explicit denominators. `provisional` counts records with a
synthetic label for that kind; `unresolved` counts the rest, and `labels` maps
each provisional value to its measures. A record is counted once per kind, even
when candidate observations are duplicated. The denominators are only for the
supplied included records, not an entire listening history. These counts do not
measure real precision, accuracy, coverage or label quality. No song grouping,
identity inference, unknown-duration estimate or production statistic is implied.

The in-memory decision adapter implements only the inspection seam expected by
`IdentityReviewer` and mirrors its recording-key namespace; it does not use or
modify the persistent corrections store. Production use would require a separately
designed trusted current-review contract, freshness and revocation semantics,
independent evaluation, and issue-specific acceptance review. Coordination with
the identity owner must establish such a seam; this prototype does not implement it.

Focused check with an activated project environment already provisioned with
project and development dependencies (for example via `uv sync`):
`PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --active python -m pytest -q -p no:cacheprovider tests/test_classification_flow_synthetic.py tests/test_classification_flow_approval_synthetic.py tests/test_release_classification_synthetic.py`.
This command does not install dependencies; the pipeline package initialiser and
shared test fixtures import project dependencies including pandas. Offline setup
requires those dependencies to be installed already or available in uv's cache.
