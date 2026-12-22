# Synthetic accuracy evaluation

`prototypes/classification_accuracy.py` is an isolated in-memory research tool.
It neither reads files nor contacts services. No identity or classification flow
is changed. Run its fabricated examples with:

```sh
uv run --no-sync pytest -q tests/test_classification_accuracy_synthetic.py tests/test_classification_evaluation_synthetic.py tests/test_classification_baseline_synthetic.py
```

No real history, catalogue or metadata was used. This is not a measured baseline
and does not complete #37's full-history requirements. The prototype cannot
verify that supplied inputs are fabricated; do not use real inputs under this
protocol. A separately authorised privacy-reviewed plan is needed for real review.

## Review contract

Construct a full fabricated `Record` frame as in
[the coverage evaluator](classification-evaluation-synthetic.md). Its exact
artist-track keys are provisional, not verified recording identities. Supply one
`Prediction` and one predeclared diagnostic stratum for every eligible song.
Predicted recording tokens must be independent identifiers, not names guessed
to establish ground truth. Supply `ReviewedTruth` only after explicit user review:
its `user_reviewed=True` is a caller assertion, not a verification mechanism.
Reference recording tokens identify a reviewed recording in the same token
namespace as predictions; equality scores a correct asserted identity. The
evaluator never derives truth from artist, song or album names, URIs or predictions.
Do not fabricate references from the algorithm output. Preserve review evidence,
scope, reviewer and disagreement separately; the prototype does not audit them.

Use `None` for an unresolved recording or label set, with a nonblank uncertainty
reason. An empty set is an explicit reviewed absence, not missing information.
If the provisional song merges recordings or its references cannot be resolved
across contexts, mark recording unresolved. Missing reviews and unresolved truth
are counted, not scored as negative. Label scores require resolved recording
identity and the selected label type; the other type can remain unresolved.
Labels are independent song-level sets supplied by the reviewer, not automatically
inherited from album contexts. A wrong predicted recording can still coincidentally
have correct labels; identity and label metrics are separate, not a joint score.

## Designs and measures

`evaluate_accuracy(records, predictions, reviews, strata, kind, sample=..., seed=..., draws=...)`
supports `census`, `uniform` and `time`. The full eligible frame is sorted by the
existing sampler. Uniform samples are without replacement, capped at frame size;
time samples are independent draws with replacement proportional to included song
milliseconds. Repeated draws remain repeated and are not multiplied by time again;
zero-time songs have no chance of time selection. The private `seed` and requested
`draws` reproduce the selection for a fixed frame and Python implementation. The returned
`AccuracyEvaluation` has separate `.aggregate` and `.private` fields. Pass the
whole object to `compare_accuracy`; serialise only `.aggregate` after appropriate
disclosure review. The previous draft's dictionary interface and embedded pairing
fields are replaced. Pairing material includes the ordered draws, full frame,
context names, durations, URIs, reviews and the seed; it is available only in `.private`.
Neither aggregate nor paired comparison output includes the seed. This reduces
direct exposure but does not guarantee that a selection cannot be inferred.

The census and uniform results report songs, qualifying plays and milliseconds:
each sampled song's reviewed song-level outcome is weighted by one, its number of
records of at least 30 seconds, or its total included milliseconds respectively.
These are **song-level** outcomes applied to all its listening, not separate
context- or play-level reviews. Time draws report draw-weighted outcomes only.
Each result also reports every caller-defined, mutually exclusive stratum, including
those with no selections. `declared_strata` may be a frozenset of all predeclared
names, including names with no songs in the frame; if omitted, the assigned names
form the complete set. Declare strata before review and freeze them across
comparisons; e.g. match, miss and hard negative. Assigned names must be declared.
The aggregate substitutes `stratum_1`, `stratum_2`, etc. for names; their
mapping, sorted by name and scoped to this declaration, is in `.private` only.
These IDs are deterministic, not anonymous, and may be linked across outputs or
inferred from the declared stratum names and their ordering.
Arbitrary labels are not independently validated. Targeted samples or sparse
diagnostic strata are never population-representative by assumption.

For overall and each stratum, `frame_and_sample_totals.population` counts eligible
frame songs, qualifying plays and milliseconds. `selected_distinct_song_totals`
counts those same measures across distinct selected songs. `selected_occurrences`
is the number of enumerated songs for a census, the number of draws for uniform
sampling, or the number of draws including repeats for time sampling. For a census
no random draw occurs: `draws_requested` is `None` and the supplied `draws` argument
does not limit the selection. `selected_occurrences_unit` records the interpretation
in both individual and paired output. For census and uniform sampling, selected song totals
are sample totals, not expanded population estimates. For time sampling, repeated
draws are counted once in distinct-song totals but once each in `selected_occurrences`
and the draw-weighted results. A zero-draw stratum has zero selected totals and
undefined rates even if its population is nonzero. These frame totals do not
measure review coverage; the outcome counts below do.

Every unit reports selected, reviewed, unreviewed, identity-unresolved,
identity-resolved, label-blocked-by-identity, label-unresolved and label-resolved
weights. Identity precision is correct asserted identities divided by resolved
assertions; identity recall is correct identities divided by resolved reference
recordings, including misses. This is one-to-one song-level retrieval, not general
candidate-search recall. Label precision and recall are weighted micro counts
`TP/(TP+FP)` and `TP/(TP+FN)`; exact agreement also includes two empty sets.
Zero denominators produce `None`. Weights can be zero for short-only plays or
zero-duration time. Review coverage and these denominators must accompany rates.

All rates are **descriptive for the selected, resolved cases**, not population
estimates, even for random draws or a census with incomplete reviews. No confidence
intervals or missing-data corrections are offered by this seam. Missing or
ambiguous reviews may be systematically different; do not infer population
accuracy from the resolved subset. The older uniform-only label exact-set interval
has stricter complete-review conditions documented in the linked evaluator; it
does not validate these weighted or stratified rates.

`compare_accuracy` requires the same eligible records, contexts, URI presence,
song weights, strata, sample, seed, draw count, label type and reviews. It reports
weighted net changes and improved/regressed outcomes with common resolved
denominators, not confidence intervals. For census and uniform samples, these
outcomes are weighted by selected songs, plays or milliseconds. For time sampling,
they count draws, including repeated draws of the same song, not distinct songs.
The paired output states this in `paired_outcome_units`. The caller must independently freeze and
verify code version, input provenance, reference evidence and sampling protocol.
It cannot establish that two caller-supplied tokens have the same meaning.

## Privacy and limitations

Treat **all outputs as private**, including aggregates and paired comparisons,
unless a manual disclosure review approves specific material for sharing. Small
populations and strata can make even counts and rates identifying. Deterministic
stratum IDs, totals and multiple or paired reports can reveal sensitive membership
or changes by linkage and differencing. There is no automatic disclosure control
or guarantee that withholding the seed prevents sample reconstruction.

The `.private` field contains the seed, stratum names, identifiable keys, contexts,
URIs, reviewed tokens, uncertainty and per-song decisions. Pairing requires this
private material and the returned comparison is also private. The field is omitted
from object repr, but is not encrypted or protected against deliberate access,
dataclass serialisation, debugging or logging. Never serialise the whole object or
publish the private pairing context. Aggregate and paired outputs omit direct fields
but must remain private pending manual disclosure review; IDs are not anonymisation.
Never commit or send private history, metadata or review material to an AI tool;
keep any future authorised manifest locally and apply disclosure review before
sharing aggregates. The sampler's scope is eligible supplied records, not proof
of complete imported history or source absence. No search, catalogue feasibility,
full-dump scan, artist-estimate-specific accuracy, context-level identity,
distribution distortion, independent review audit, automatic disclosure control
or population-weighted uncertainty is implemented here. Coordinate any catalogue
work with #56; this prototype authorises no scan or index architecture.
