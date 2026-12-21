# Taste evolution assessment (#78)

Status: investigation and standalone synthetic prototype, not a production
feature or an approved significance rule. This extends the candidate described
in [listening evolution research](listening-evolution-research.md); it does not
implement [#82](https://github.com/jmsp98/SpotifyData/issues/82)'s individual
period comparison or rank movement. No listener data is used.

## Recommendation

Experiment with a neutral **distribution difference** for two explicitly chosen
periods, with the underlying counts, shares and largest contributing categories
available for inspection. Use total variation distance (TVD) as a compact
candidate, not a declaration of significant change, a score for taste, or an
automatic era detector. A sequence of these comparisons and per-artist share
and count trajectories could help listeners explore their recorded history;
whether it is useful is not established by synthetic examples. Do not rank
periods as significant or ship a threshold based on this investigation.

Prefer equal-duration, non-overlapping periods with explicit boundaries. Show
both totals and how counts are defined, plus coverage warnings and an unavailable
state for zero denominators. Do not infer completeness from observed endpoints.
For visibly sparse or known incomplete periods, a future UI should withhold an
assertive summary and present the caveat; a threshold and suppression policy
need product and evidence-based decisions. No number of plays alone proves
coverage or reliability. Existing year comparison stays unchanged, and this
slice requires no genre classification.

## Measures and definitions

For category `i`, let `c_i` be its observed qualifying play count and `N` the
sum of **all** category counts in that period. Share `p_i = c_i / N`, so an
individual change `q_i - p_i` is in percentage points, not a percentage
increase. The union of category identities is used across periods; an absent
category means zero **observed** counts, not proof it was never heard. If either
total is zero, a distribution difference and share changes are unavailable.
The non-empty period's own shares are still available.

The prototype accepts pre-aggregated non-negative integer counts with mutually
exclusive categories and complete denominators. Song identities could satisfy
this if defined consistently, including artist and track identity. For artists,
the credit policy must be agreed first: if one play can credit several artists,
the numerator and denominator must count the same artist-credit units and a
share is then a share of credits, not necessarily a share of distinct plays.
Do not silently treat expanded credits as mutually exclusive base plays. This
prototype does not perform identity resolution, eligibility filtering, artist
attribution, deduplication or period selection.

| Candidate | What it explains | What it misses or risks |
| --- | --- | --- |
| Absolute counts `c_i`, and total `N` | How many observed plays of an item and overall. | Sensitive to duration, overall activity and missing records. |
| Counts per calendar day `c_i / days` | Volume normalised for a stated duration. | Missing days and sparse observations distort rates; a day is not necessarily a day of coverage. |
| Item share and percentage-point change | How an item's position in the distribution changes; supports a trajectory across periods. | Compositional: other items changing can move its share even if its own counts are constant. |
| TVD `0.5 * sum_i abs(q_i - p_i)` | Overall difference between distributions, from 0 (identical) to 1 (disjoint); half the sum of absolute share changes. | Hides direction and identity unless contributions are shown; sensitive to sampling, missing records and category definitions. Not a significance test. |
| Concentration `sum_i p_i^2` | How concentrated a single period is; for `k` categories and a nonzero total, it ranges from `1/k` for equal shares to `1` when one category has all the share. | Equal concentration can mask completely different artists; it is not itself a measure of change in identities. |
| Rank movement | Intuitive individual ordering change. | Sensitive to ties and small differences; owned by #82, not implemented here. |

TVD can be explained as the minimum fraction of category share that would have
to be reassigned to turn one distribution into the other. It does not say which
actual plays were replaced, nor that the listener's preferences changed. The
individual absolute share changes divided by two sum to the distance; positive
changes alone also sum to it before display rounding. Always show contributors
with their signed changes, counts and both period denominators, not only a score.

## Deterministic examples

All counts below are invented; `A` and `B` are stable category identities.
`demo.py` prints the same examples and per-category shares. Values are exact
except for displayed rounding. The first three periods are equal duration.

| Example | Before | After | Interpretation |
| --- | --- | --- | --- |
| Rising total | A 40, B 60 (100 total) | A 60, B 140 (200 total) | A rises 40 to 60 plays but falls from 40% to 30%, a -10 percentage-point change; TVD is 0.10. B rises 60% to 70%. |
| Same trajectory, next step | A 60, B 140 (200 total) | A 30, B 70 (100 total) | A's volume halves, but its share remains 30% and TVD is 0. Uniform scaling alone does not change TVD. |
| Sparse | A 1 (1 total) | B 1 (1 total) | TVD is 1.00, but two single observations cannot justify a narrative about a change in taste. A different sample from the same underlying listening process could produce this result. |
| Unequal duration | 30 days: A 30, B 30 | 60 days: A 60, B 60 | Counts double while each category remains at one play/day and 50% share; TVD is 0. Duration normalisation does not establish coverage. |
| Potentially partial | A 50, B 50 | A 10, B 40 | Observed TVD is 0.30. If 40 A and 10 B records were missing from the second period, both full distributions would instead be 50/50 and TVD would be 0. Counts alone cannot identify that omission. |
| Empty baseline | no counts | A 2 | Before share, change and TVD are unavailable, not zero; A's after share is 100%. |

In the sparse example both periods have concentration 1 despite having disjoint
identities and TVD 1. In the first example, A's count and share move in opposite
directions, illustrating why neither is a replacement for the other. With a
small sample even nonzero values are descriptive only; these examples do not
estimate uncertainty or demonstrate a reliable cutoff.

## Interpretation and boundaries

- **Period choice:** Even equal-length windows can have different activity,
  seasonality or coverage. Calendar years differ by a day in leap years. Shares
  normalise overall count, not temporal composition within a window. Period
  boundaries, timezone and eligibility must be the same in both periods.
- **Partial history:** Export start/end, missing intervals, platform changes,
  undated records or non-uniform duplicate imports can alter the denominator
  and shares. Endpoints spanning a period do not prove complete coverage; a
  zero count cannot distinguish silence from missing records. Rates per observed
  span are not reliable when internal coverage is unknown.
- **Sparse and bursty listening:** A few plays, sessions, repeated tracks or
  correlated plays can produce extreme differences even under an unchanged
  underlying process. An arbitrary minimum would not ensure statistical
  significance. Report counts and avoid claims of certainty; a future empirical
  sensitivity study should consider session dependence, several window lengths
  and sample sizes, and validate any proposed threshold.
- **Artist and song granularity:** The same song under different identifiers,
  remixes, featured credits and renamed artists affect the comparison. Track
  turnover within the same artist is invisible to an artist-only measure;
  song-level change can exaggerate turnover. Measures from different identity
  or attribution policies are not directly comparable.
- **No causal story:** Say "the distribution of recorded plays differed" rather
  than asserting a new era, life event, mood, intent or listener preference.
  This describes the imported history, not all music heard.

## Scope, commands and gaps

The demonstration is a small pure comparison function plus a command-line
printer of hard-coded synthetic inputs. It does not read app data, contact the
network, integrate with the dashboard or change the existing year view. From the
repository root, a reviewer may run:

```sh
python3 -m prototypes.taste_evolution.demo
uv run pytest prototypes/taste_evolution/test_demo.py
```

Tests cover volume versus share trajectories, scaling, sparse disjoint inputs,
missing categories, empty denominators, invalid counts, unequal-duration and
partial-history examples, ordering and non-mutation. They are synthetic only.
Neither command was run for this investigation, as requested. The prototype
does not validate actual period boundaries, date selection, coverage, artist
credit handling, production denominators or UI wording; its comparison function
does not take duration or completeness metadata and will calculate a descriptive
value even when coverage is unknown. A production integration would need those
inputs, explicit unavailable/warning policies, synthetic integration tests and
coordination with #21 and #82 before any user-facing release. No real-data
behaviour, statistical reliability or listener usefulness has been established.
