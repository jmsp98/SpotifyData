# Synthetic identity evidence assessment

This is an isolated, synthetic-only reusable assessment for #57 and #58, not
an identity decision, approval mechanism, production integration, or completion
of either issue. No attribution, credits or classifications are changed. It
does not call `IdentityCorrections` or use historical decisions, including past
confirmations and rejections.

## Interface

`src.pipeline.identity_assessment` exports `IdentitySnapshot` and
`assess_identity(reviewed, current) -> IdentityAssessment`. Construct each
snapshot with keyword arguments:

```python
IdentitySnapshot(
    kind="artist",                 # or "recording"
    query=observation,            # identity_review.Observation
    candidates=(candidate,),     # all supplied Observations, in order
    selected=candidate.key,       # Identifier identifying the selected candidate
    field="genre",
    value="synthetic label",      # exact proposed value, not just a field name
    search_scope="synthetic subset",
)
result = assess_identity(reviewed, current)
```

Both snapshots must be supplied by the caller in memory. All descriptions,
their sources, observation keys, full candidate set and ordering, selection,
field, value, kind and scope are compared exactly; even a raw change that
normalises to the same evidence relation is stale. The assessment recomputes
evidence from the current selected pair. No evidence report or decision from
`IdentityReviewer` is accepted. Distinct present candidate keys are required;
missing keys, self-pairs, a missing selection and more than one candidate are
blockers. A candidate with the query's key is a `self_pair` even when it is not
selected; it is not removed and still counts towards candidate ambiguity. Missing
keys do not themselves establish a self-pair. The supplied set is not assumed to be
exhaustive. A candidate with a
historical rejection still counts if supplied; this module has no concept of a
current rejection and cannot use one to discard ambiguity.

`result.status` is `stale` if the snapshots differ, otherwise `blocked` if
current blockers exist, otherwise `needs_review`. `result.blockers` lists
non-sensitive reason codes, including current blockers even when stale.
`result.evidence` is the current `CandidateEvidence` for the selected pair, or
`None` if it is missing. It is always unresolved. Identifier differences in a
common namespace, including overlapping sets with extra values, block as
`identifier_conflict`; mismatched kinds, versions and credits similarly block.
For a selected recording pair, absent or blank version information on either
side produces `version_unknown`, including when the snapshots are stale. A
missing selected candidate has no pair to assess, so reports
`selected_candidate_missing` instead. Version unknown is a blocker, not proof
that the versions conflict. Other unknown evidence remains visible in
`result.evidence`; the blockers are not an exhaustive list of unknown fields.
The comparison uses the foundation's text normalisation and may flag harmless
differences; these blockers are cautionary, not determinations that observations
describe different entities. Missing values are unknown, not agreement. Free-text
version differences are not interpreted semantically, and hidden conflicts such
as a version only embedded in a title cannot be detected. Matching names or
identifiers, an empty blocker list, and a single candidate never establish
identity, rule out a namesake, or prove that a transfer is safe.

## Trust boundary

This module cannot verify that either snapshot is fresh, complete, displayed to
an operator, or supplied by a trusted source. Passing the same snapshot twice
is trivial, and a boolean or constructed object labelled as approval cannot
establish that a current operator actually approved this exact evidence and
field. There is no trusted live review, freshness, revocation or consumption
boundary in the existing standalone modules. Therefore this slice deliberately
provides no `confirmed`, `approved`, or transferable decision object. A future
consumer needs a separately designed trusted interaction and revalidation at the
point of use, including candidate-set changes, conflicts, consent, expiry and
disconnect deletion; it must not treat `needs_review` as approval. Existing
historical decisions remain `needs_reconfirmation` under `IdentityReviewer`.

Snapshots and evidence retain raw descriptions and possibly sensitive values in
memory. This module does not write, cache or log them or create persistent hashes
or fingerprints; the existing comparison uses transient Python sets internally.
Callers must not persist, log, publish, or use them with real API metadata. Suppressing
their default value-bearing repr and hashing does not prevent explicit
serialisation, copying or inspection; callers own the lifetime and disposal of
all references. Tests use synthetic inputs only. The issue bodies could not be
retrieved under the no-network constraint; local issue summaries were consulted,
so this slice makes no claim to satisfy the full issue acceptance criteria.
