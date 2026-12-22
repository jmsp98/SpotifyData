# Local identity decisions

For standalone inspection joining current candidate evidence to direct local
decisions, including recordings, see `docs/identity-review.md`. That integration
does not persist evidence snapshots or change the limitations of this store.

**Issue #58 is not complete.** This foundation retains decisions and identifiers
only; it does not preserve the evidence behind a decision. Evidence retention and
inspection must be addressed before the issue's evidence requirements are met.

This standalone, unintegrated foundation addresses the explicit local decision
part of #58. `IdentityCorrections(path)` uses a caller-selected SQLite file in an
existing trusted local directory. It does not retrieve candidates, make decisions,
change listening attribution, transfer classifications or call external services.
It does not modify `identity_evidence.py` or existing application behaviour.

`decide(left, right, "confirmed" | "rejected")` records a symmetric direct
same-artist decision between two distinct `identity_evidence.Identifier` values.
`get` reads only a direct decision; `remove` deletes it and reports whether it
existed. Remove first to change a decision. `inspect(query, candidates)` returns
the direct decision for each supplied candidate in order, and flags ambiguity when
more than one candidate has not been explicitly rejected. This is not a claim that
the candidate list is complete or that a sole remaining candidate is correct.
Compare candidate evidence separately; this store does not retain evidence.

Pairs are canonicalised only by ordering their exact `(namespace, value)` strings.
The caller must supply stable, unique artist identifiers that remain unchanged
across refreshes; names, transient row positions and unverified IDs are unsuitable.
The store cannot establish whether an ID is stable or actually identifies an artist.
Confirmed links are considered transitive solely when rejecting contradictory new
decisions, not for returning links. A direct reversal or a decision contradicting
confirmed and rejected paths raises `DecisionConflict`; remove the conflicting
decision before making a different choice. An explicit same-artist confirmation
is not appropriate for group membership, collaborations or credit relationships.

The database contains identifiers and decisions, which may themselves be sensitive.
It does not store descriptions or evidence, but identifiers are accepted verbatim:
the store cannot prevent a caller from supplying names or provider metadata as keys.
**This store is not approved for API-derived metadata, including provider identifiers,
or any production integration.** Provider-specific retention and deletion policies
and a safe identifier lifecycle must first be established and implemented. An opaque
identifier is not necessarily non-sensitive or permitted to persist. The store has
no automatic expiry or deletion on disconnect; `remove` deletes only the specified
pair and does not provide either lifecycle guarantee.

New database files are created with owner-only permissions; existing file permissions
and directory access are the caller's responsibility. The SQLite database is not
encrypted. Use a private, local, trusted directory, and do not commit, log or share
it. No path is chosen by default. Callers must manage consent, backup, deletion and
any provider-specific retention or disconnect rules, including deleting SQLite
sidecar files when safe.
SQLite deletion or `remove` is not guaranteed secure erasure from disk or backups.
Unrecognised database versions or databases with unrelated tables are refused.

This is not a complete solution to #58: it provides no UI, durable evidence history,
identity-key generation, catalogue strategy, integration, or group/credit modelling.
Concurrent access relies on SQLite locking; the caller must handle database errors.
