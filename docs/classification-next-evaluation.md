# Classification: next evaluation

Status: research plan, 21 December 2026. No private history, catalogue dump,
benchmark or test was accessed or run for this note. GitHub issues
[#37](https://github.com/jmsp98/SpotifyData/issues/37),
[#56](https://github.com/jmsp98/SpotifyData/issues/56),
[#57](https://github.com/jmsp98/SpotifyData/issues/57),
[#58](https://github.com/jmsp98/SpotifyData/issues/58) and the updated direction
of [#38](https://github.com/jmsp98/SpotifyData/issues/38) are authoritative;
this document does not complete or change their acceptance criteria.

## Existing evidence

- The [masters investigation](api/discogs.md#coverage-test) reported 236/300
  top albums matched under one rule and 223/300 under a stricter rule; 39 of
  the latter were ambiguous. Different rules and a high-listening convenience
  sample prevent a population accuracy or complete-history coverage claim.
- The [current lookup](api/discogs.md#local-lookup-interface) matches a
  normalised album-artist pair against masters, not recordings; it unions
  labels across multiple matching masters. A single match is not proof of artist
  identity. No match, match without labels, unavailable lookup and album not
  submitted are different states. A release label is evidence about the release,
  not proof that it describes every track. Updated #38 calls for a calibrated,
  evidence-supported union rather than assuming every candidate's labels belong.
- The [index decision](discogs-release-index-decision-38.md) records two partial
  100,000-release windows, with different settings and uncontrolled caches. They
  neither validate the full stream nor establish peak temporary disk, total
  size, coverage, accuracy or refresh feasibility. Do not compare or extrapolate
  their figures. The [isolated output option](discogs-release-benchmark-output-38.md)
  is not a resource watchdog or a real-run safety gate.
- [Artist-credit research](artist-credit-investigation-69.md) found synthetic
  examples of duplicated expanded credit rows. Measure unexpanded listening
  records, not sums of artist rows. Album artist and inferred credits are not
  necessarily authoritative track credits; namesakes and aliases remain open.
  The [column map](../src/pipeline/column_map.py) retains a track URI when
  supplied, but identifier availability and its value as recording evidence
  have not been measured across the history.

## Evaluation protocol

These are proposed methods, not measured results. Freeze code revision, dump
version and completeness, local history snapshot, configuration, identity rules
and review protocol before comparing runs. Keep their sensitive identifiers and
the seed/selection manifest locally; publish methodology and safe aggregates only.
Use the same inputs and review set for before/after, reporting changes in both
coverage and errors. The available history is not necessarily lifetime listening.

**Population and coverage.** Starting from unexpanded music records, report raw
and excluded counts by reason, including missing artist/track, non-music,
invalid/unknown duration and over-one-hour records. For the app-compatible
baseline, use included records with valid durations up to and including one hour;
plays are records at least 30 seconds, while time includes shorter records.
Use the whole available imported history, not a top-album subset. Report genre
and style independently as (1) distinct provisional songs with at least one
label / all eligible distinct provisional songs, (2) labelled plays / all eligible
plays and (3) labelled milliseconds / all eligible milliseconds. Report numerator,
denominator and zero-denominator cases, plus counts for short-only songs, missing
albums, missing identifiers and lookup availability. Propose `(artistName,
trackName)` as the reproducible provisional song key, as in the current
[aggregation](../src/pipeline/aggregations.py); report that it can merge
namesakes or recordings and split aliases, and report distinct available track
URIs and missingness separately, not as proven recording identities. Define a
song as labelled if any of its eligible records has a label; flag conflicting or
partly classified song contexts and also report coverage by unexpanded record.
Count each record once, regardless of multiple labels or credits.

Tabulate mutually exclusive operational states per album context separately for
genre and style:
not eligible for lookup, lookup unavailable/incomplete, searched with no
candidate, candidate(s) unresolved, matched without that label type, and matched
with labels. Use the first applicable state in that order, except that a retained
result is classified by its own match state and separately flagged stale or
incomplete. Split ambiguous matches and artist estimates within relevant states;
do not confuse current album-match status with independently verified identity.
Review causes such as title/credit mismatch, missing source labels and incomplete
search; say **no candidate found in the searched source and scope**, not absent
from Discogs, unless a genuinely exhaustive, validated search supports it.

**Review samples.** Freeze a seed and an ordered private sampling frame of
distinct provisional song keys, the same unit used for song coverage. Draw two
independent samples: 100 songs uniformly without replacement, and 100 draws
with replacement with probability proportional to each song's total included
listening milliseconds across all its album contexts. Report frame sizes, actual
draws, distinct songs, overlap, zero-time exclusions and sampling probabilities;
review a repeated song once but retain draw multiplicity. If fewer than 100
songs exist, review all for the uniform sample. Additionally review up to 30
predeclared hard negatives: same-title/different-artist, namesakes, covers, version conflicts,
compilations and collaboration/credit conflicts where present. Include both
matches and misses in the random frames; report their achieved counts and, if
sparse, add a separate targeted diagnostic sample. Never pool targeted cases as
if randomly selected.

For each sampled song, review all its album contexts as secondary evidence, not
additional independently sampled songs. An independent local reviewer records
the inspected sources and search scope, candidate and recording identity as
confirmed, rejected or unresolved, version/credit evidence, relevant genre and
style sets, and whether the reference itself is uncertain. Include contexts with
no candidate. If contexts are too numerous to review fully, record the missing
contexts and treat affected song-level reference outcomes as unresolved; do not
silently replace them with a convenient context. Different recordings collapsed
under one provisional song key require separate context assessments and an
explicit unresolved song-level identity, not an assumed equivalence.
Do not treat a system prediction or a single release's tags as automatic ground
truth; where evidence cannot decide, mark unresolved, not correct or absent.
Record reviewer disagreement and adjudication where feasible. Blind reviewers to
the old/new system output where practicable, and keep personal examples local.

Report recording-match precision among reviewed asserted matches, candidate
recall only where an independently established relevant candidate can be found
within a stated search scope, and genre/style label precision and recall using
reviewed label sets. For song-level label comparisons, union each song's reviewed
context labels and compare with the union of its predicted context labels, in
line with the any-context song coverage definition; retain context-level
disagreements and uncertainty rather than treating the union as recording truth.
Define micro-averaged label counts and also per-song summaries; include empty sets
and unresolved-reference counts. Report context-level match precision as a
separate, explicitly weighted outcome, not a song-level estimate. Define the
song-level recording outcome and handling of mixed contexts before estimating
song-level match precision; do not resolve conflicts by majority vote. Separately
assess artist estimates, their labelled coverage and precision/recall against the
same reference, including estimates excluded versus included. Report genre and style
distribution distortion relative to reviewed reference labels, including an
unclassified bucket. For song-weighted distributions, allocate each song one
unit equally among the union of its context labels, or wholly to unclassified.
For time-weighted distributions, allocate each song's unit across its contexts
in proportion to their included milliseconds, then equally among each context's
labels, or wholly to unclassified if that context has none. Compare predicted
and reference shares using total variation distance. This fractional convention is
evaluation-only, not an approved dashboard counting policy; it avoids interpreting overlapping labels as
exclusive shares. Report uncertainty due to unresolved references, including
resolved-only results and sensitivity bounds/alternative adjudications where
feasible. Small cells, missing reference labels and incomplete candidate search
can make recall or distortion unavailable; say so instead of inventing truth.

For uniform sampling use song inclusion probabilities for song-level estimates;
each song has equal weight regardless of its number of contexts. For
context-level outcomes, use inverse song inclusion probability and explicitly
state whether contexts receive equal weight or their listening-time weight. For
the time-weighted draws, average each sampled song's within-song time-weighted
context outcomes over draws, retaining repeats; do not weight again by total song
time. Zero-time songs cannot contribute to time-weighted estimates. Use
design-appropriate 95% intervals (e.g. finite-population-aware intervals for
uniform sampling and a seeded survey bootstrap respecting the song sampling
design and clustering of contexts for weighted or ratio estimates); show sample
sizes and unresolved denominators. Treat 100 draws as a bounded pilot, not a precision guarantee or
proof of representativeness beyond the frozen frame. Compare before/after on
paired songs, contexts and identical weights; report net changes and regressions,
with intervals where feasible. Do not infer population rates from hard negatives.

## Catalogue feasibility gate

Compare history-targeted song, personal artist and full/hybrid catalogues, plus
streaming extraction without a retained full index. For each, specify what is
retained, source completeness, query/candidate recall scope, initial build,
new-history and new-dump refresh, lookup latency, peak space including journals
and temporary files, interruption recovery and safe publication. A single gzip
stream requires sequential decompression to reach later windows; a targeted output
does not imply a targeted read. Do not assume release IDs are ordered or a
partial scan proves source absence.

First develop and verify measurement and stop mechanisms on small synthetic
inputs only. A future real-dump pilot requires a separate capacity/risk decision:
record code digest, source version, hardware, available disk and memory, cache
state, SQLite/journal/temp settings, scanned/indexed counts, wall time, peak RSS
and peak disk across all output, journal, temporary and swap locations. Set
explicit machine-specific elapsed-time, memory and total-growth limits with
headroom before starting; use enforcement/monitoring that covers those locations
and stop on breach or unexpected growth. Sampled free-space checks alone are not
hard limits; do not run if limits or overshoot cannot be controlled adequately.
Use a read-only source and exclusively created isolated output, preserve prior
valid artefacts and retain/mark incomplete runs without publishing them as
complete. Establish a cleanup and recovery procedure before starting.

If the gate is satisfied, a first optional prefix pilot is capped at 100,000
releases; predeclare other bounded windows, including how to reach later portions
sequentially and stop safely. A prefix is not representative, and neither a
bounded window nor an aborted scan validates EOF or the gzip checksum. Only
compare alternatives on the same recorded inputs/settings and measure lookup,
refresh and recovery as well as construction. No full production index or full
stream scan follows automatically; seek a separate feasibility decision. These
are planned measurements, not claims that the current script enforces them.

## Decisions and independent slices

Open decisions: the provisional song key and treatment of conflicting album
contexts; reference evidence and reviewer independence; sample size and privacy
threshold for safe aggregate publication; identity and version confidence;
label-support calibration and duplicate-edition dependence; compilation-only
fallback (absence of a Compilation tag is unknown); artist-estimate recurrence;
catalogue lifecycle and limits; and how local corrections survive refresh. A
candidate, missing label or uncertain reference must never silently become a
confirmed classification. No history or API metadata goes to a service or AI;
no Discogs API calls without separate approval. Personal manifests, mappings,
candidate names, temporary files and logs stay local and ignored by git. Review
aggregates for small-cell disclosure before sharing; suppress or coarsen unsafe
cells, and never publish personal examples without explicit approval.

| Independent next slice | Output and boundary |
| --- | --- |
| #37 evaluation harness | Synthetic-only sampling, state accounting, metrics and paired comparison with reproducible seeds; a later authorised local full-history run is needed for measured baseline and review. |
| #56 resource instrumentation | Synthetic-only benchmark and interruption/recovery prototype comparing strategies and measuring all relevant resource locations; real bounded pilots require the gate above. |
| #57 recording evidence | Synthetic cases and an observable prototype for repeated recordings, title collisions, credits and versions; preserve conflicts and prohibit unverified transfer. No catalogue architecture dependency. |
| #58 artist identity | Synthetic namesakes, aliases, groups and collaborations; prototype locally reversible confirmed/rejected links and evidence across refresh. Agree a minimal representation with #56, without waiting for a full catalogue. |

These slices can start independently with separate synthetic fixtures and
non-overlapping modules; agree evidence/identity interfaces before integration.
Research or a prototype alone does **not** satisfy #57 or #58: their observable
matching and durable local-confirmation behaviours, privacy and synthetic tests
must actually be delivered. Likewise, this note supplies neither #37's measured
full-history baseline and reviewed accuracy nor #56's representative measured
comparison and evidence-based decision. Check each current issue independently
before claiming completion.
