# Standalone identity review

`src.pipeline.identity_review.IdentityReviewer` connects the existing evidence and
local decision foundations for synthetic or caller-provided observations. It is
not wired into the dashboard or pipeline and does not alter listening attribution,
infer artist credits or transfer classifications. No real history is needed.

Create an `IdentityCorrections` store at an explicitly chosen private local path,
then pass it to `IdentityReviewer`. Wrap each `ArtistCandidate` or
`RecordingCandidate` in `Observation(key, description)`, where `key` is a stable,
unique `Identifier` for that particular source observation, or `None` when no
usable key is known. A key must not be a name, row number or a presumed identity;
its stability, uniqueness and provenance are the caller's responsibility. The
same observation must retain its key across refreshes, and different observations
must not share one, even if they have a common provider identifier. Candidate
identifiers belong in the description as evidence, not automatically as keys.

`inspect("artist" | "recording", query, candidates, search_scope=...)` compares
**all** the finite supplied candidates, in order, and attaches only direct local
decisions. It does not retrieve a catalogue, rank, filter or decide. This permits
explicit review of aliases or title variants with no shared retrieval key. Each
result exposes the original observations and field-level evidence, the optional
key, a `historical_decision` and `decision_available` (false for missing keys or a
self-pair). `decision_status` is `unavailable`, `undecided`, or
`needs_reconfirmation`. Every stored confirmation **and rejection** is historical
and requires renewed review; it is not a current identity decision. `missing_keys`
identifies missing keys; `status` distinguishes `no_candidates`, `ambiguous`, and
`candidates_for_review`. Ambiguity means more than one candidate was supplied,
including candidates without usable keys or previously rejected candidates.
One remaining candidate is not an implicit confirmation.
None of these states proves an entity is absent or a search was exhaustive.

Call `decide(kind, left_key, right_key, "confirmed" | "rejected")` only after
explicit review of the particular pair. Artist and recording decision namespaces
are isolated, and keys are symmetric within each domain. Confirmation denotes
same entity, not group membership, collaboration, featured credit or an automatic
classification transfer. A confirmation does not make conflicting evidence go
away, or confirm another pair. Use `remove(kind, left_key, right_key)` before
reversing a decision; contradiction checks in `IdentityCorrections` still apply.
The scoped keys are internal to this API: use a dedicated decision store rather
than writing them through `IdentityCorrections` directly. The store's contradiction
checks include historical decisions, so an old decision may need removal before
another can be recorded.

Evidence, descriptions and search scope remain in memory. The store retains no
evidence snapshot, so even apparently unchanged observations, or a repeated
`decide` call, cannot establish that a stored decision applies to current evidence.
Every inspection reports stored decisions as `needs_reconfirmation`, including
immediately after a decision. There is no API to produce a current, transferable
identity link: do not use historical decisions to transfer identities, credits or
classifications, or to exclude candidates. Source IDs, names, versions and credits
are evidence, not proof; field differences are not automatically interpreted as
incompatibility.
No versioned snapshot or stale-change detector is implemented: comparison
relations alone lose changes to underlying values, while storing names, provider
metadata or hashes of them is not a suitable privacy or retention solution. The
existing `Identifier` type cannot establish that a key is durable, non-sensitive,
or permitted to persist; it can contain a name or provider metadata. Even random
local identifiers can be sensitive when linked to decisions. Until a trusted local
observation-key lifecycle and source-specific consent, expiry and disconnect
deletion are designed, a snapshot could be misassociated or retained improperly.
All stored decisions therefore require reconfirmation, not just detected changes.
Descriptions are not persisted by this API, but keys are stored verbatim and the
store cannot prevent a caller from supplying a name or provider metadata as a key.
The store is not approved for API-derived metadata or any production integration
until provider-specific retention and deletion policies and a safe identifier
lifecycle are established and implemented. Opaque keys are not inherently safe to
persist. The store has no automatic expiry or disconnect deletion; pairwise removal
does not provide either guarantee. Even suitable keys and decisions may be sensitive.
The database is not encrypted.
The caller must choose and protect the path, obtain consent, manage
deletion and provider retention rules, and avoid logging, sharing or committing
the store; see `docs/identity-corrections.md` for further limitations.

Unresolved integration seams: durable evidence provenance and change detection,
stable source-observation key construction and lifecycle, catalogue retrieval and
completeness, confirmed artist-credit modelling, a user-facing confirmation
workflow and any safe connection to classifications. The existing pipeline remains
unchanged.
