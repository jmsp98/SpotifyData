# Short records and the provider-reported skip flag (issue #67)

Status: investigation and proposal, not an accepted decision or implementation.
Baseline: `origin/main` at `a766df169221e460c4f97ce6b859300c68b3f201`.
Scope: [#67][issue67], coordinated with [#17][issue17] and the existing
[product decisions][issue5]. Reviewed code, synthetic fixtures and public
provider documentation only; no personal history, export readme or API responses.

## Evidence and limits

The provider's [Understanding your data: Extended streaming history][provider]
(checked 21 December 2026) lists milliseconds played, reason for ending and
“Information whether the user skipped to the next song” as separate details.
It says timestamps are stream-end times in UTC and refers readers to the
export's own readme for technical field
details. The public page does not specify a complete value schema, coverage,
how the flag is generated, or whether absence means false. We have not verified
those details against a private export or its readme. The repository maps
`ms_played`, `reason_end` and `skipped` separately
([column map](../src/pipeline/column_map.py#L6-L28)); mapping a field is not
evidence that it is always populated or accurate. Neither a short duration nor
a reported flag proves intent, dislike, rejection, or completion. Do not infer
the flag from `reason_end`, and do not infer completion from duration.

The [glossary](../GLOSSARY.md#listening) and [#5][issue5] define a skip by
duration, not the export flag: under 30 seconds is a skip, at least 30 seconds
is a play, and listening time includes skips. This investigation does not change
that definition. A very short track can finish within 30 seconds and still be a
duration skip; that label is an analytical convention, not a claim that someone
pressed next. Song length and completion statistics are out of scope in #5.
The provider-reported skip **flag** is a distinct source field, not a second
definition of the glossary term **Skip**. Avoid the unqualified label “reported
skips”, which could imply that the two counts describe the same thing. This
document does not change the glossary or settle future terminology.

## Current pipeline behaviour

- The [loader](../src/pipeline/loader.py#L45-L60) creates a frame from raw JSON
  records. The [preprocessor](../src/pipeline/preprocessor.py#L67-L110) filters
  known non-music rows without a track and drops rows missing artist or track;
  it does not normalise `skipped`. It removes IP fields and incognito mode.
- [Duration validation](../src/pipeline/preprocessor.py#L205-L238) requires a
  parseable UTC end timestamp on or after the epoch and a finite, non-negative,
  non-boolean numeric duration no greater than the milliseconds since the
  epoch. Missing, invalid and otherwise failing durations become unknown; the
  timestamp requirement means even a numeric duration is unknown if the end
  timestamp is unusable. Validated durations above one hour are separately
  retained for review, not analytics; exactly one hour is included
  ([preprocessing](../src/pipeline/preprocessor.py#L73-L93),
  [constants](../src/pipeline/constants.py#L3-L5)).
- [`get_all_data`](../src/pipeline/runner.py#L189-L240) publishes `records`
  only for known durations after the overlong exclusion, and `skips` as those
  records below 30,000 ms. Unknown-duration output retains only timestamps.
  The `_RECORD_COLUMNS` allowlist omits `skipped`, so it is absent from
  `records`, `skips`, `expanded_records` and overlong review output. However,
  unprojected all-time `valid_plays` and `expanded_valid_plays` can retain the
  raw `skipped` column if supplied. It is not a validated or consistently
  available public flag dataset. A bounded [`select_period`](../src/pipeline/period.py#L120-L158)
  rebuilds `valid_plays` from projected `records`, so that field disappears;
  all-time returns the original dictionary. A feature must not rely on that
  incidental column or on `skips` alone: the latter cannot contain flagged
  records at or above 30 seconds.
- Existing synthetic [boundary tests](../tests/test_pipeline.py#L579-L619)
  demonstrate that flags do not determine play/skip classification. The new
  [characterisation](../tests/test_skip_policy_characterisation.py) covers a
  hypothetical short completed track, missing and null flags, and a cache and
  selected-period round trip. It tests existing behaviour, not the proposal.

## Proposed measures for the shared #17 view

Present #17's duration-based skip measure first and as the primary view; any
provider-reported skip flag detail is secondary, clearly labelled and separately
explained in that same experience. #17 can ship the duration view independently
before the flag detail is designed or implemented. It must not wait for #67.
As checked on 21 December 2026, [#14][issue14] is closed as completed, although
[#17][issue17] still lists #14 under “Blocked by”. That status does not by
itself establish that #17 or the flag detail is implemented or released.

If the flag detail is added, propose the same selected population **E** for both
measures: each unexpanded imported music record retained by the pipeline with a
validated duration from 0 through 3,600,000 ms inclusive, after the same global
period and any applicable filters. This intentionally excludes unknown
durations and overlong records even when their reported flags are known; disclose
that restriction rather than presenting the flag as covering the entire export.
It makes the measures comparable in scope, not semantically interchangeable.
Do not silently expand the population later. For bounded periods, use inclusive
UTC record-end dates, as in [period selection](../src/pipeline/period.py#L53-L89);
undated records cannot be assigned. Show excluded unknown-duration and overlong
counts separately, with the undated count identified as all-history rather than
misrepresented as selected-period data. The exact counts are limited to rows
surviving the current music/identity filter, not all export rows.

| Measure and suggested label | Numerator | Denominator | Disclosure |
| --- | --- | --- | --- |
| **Records under 30 seconds** (the existing duration-based skips) | Count in E with `0 <= msPlayed < 30000` | All records in E, including short records and plays | “Short records are counted as skips by duration, not necessarily deliberate skips. A short track may have finished.” |
| **Provider-reported skip flag: true** | Count in E with an explicitly true export `skipped` flag | Records in E with an explicitly true or false flag | “The export's skip flag is true for X of Y records with a known flag; Z of N flags are unknown. The provider describes this field as information about skipping to the next song. It is separate from skips defined by duration and does not establish intent.” |

For the second measure, classify exact JSON boolean `true` as flag true, exact
JSON boolean `false` as flag false, and absent, null, malformed or unsupported
values as **unknown**. This conservative policy is a proposal, not a claim
about all provider export versions. Do not use truthiness, coerce strings or
numeric 0/1 to booleans, fill missing values with false, or infer a value from
other fields. Normalize before pandas conversions can conflate booleans and
numbers; preserve nullable boolean semantics. Show known-flag coverage
`Y / N`, where `N = |E|` and `Y = true + false`, alongside `Z = N - Y`.
Unknown is not a third outcome in the flag-true rate denominator. Missing
flags can be non-random; the known-flag rate is not necessarily representative
of all E or of the listener's complete history. If E is empty, both rates and
coverage are unavailable, not 0%; if E is nonempty but Y is zero, the flag
rate is unavailable, with zero known and all unknown. Show counts and “not
available”, never `NaN`, infinity, or a fabricated 0%.

For breakdowns, recompute each numerator, denominator and unknown count within
the same filtered group, not against an all-history total. Prefer primary
artist on unexpanded records, and UTC record-end hour for a time-of-day view.
If #17 instead deliberately uses featured/remix credits, deduplicate a record
within an artist, explain that artist groups overlap and cannot be summed, and
apply the same attribution to both numerators and denominators. Do not use
expanded row counts as the overall denominator: the
[aggregator](../src/pipeline/aggregations.py#L321-L341) expands artist credits.
Keep zero-known groups visible with an unavailable flag rate; do not rank them
as zero. Use counts and coverage near any comparison, and label UTC hours.

### Worked synthetic example

These are hypothetical records, not provider observations. “Completed” is a
fixture assumption, not something inferred by the proposed calculation.

| Record | Duration ms | Export flag | Duration classification | Flag classification |
| --- | ---: | --- | --- | --- |
| A | 0 | false | skip | flag false |
| B, short completed track | 29,999 | false | skip | flag false |
| C | 30,000 | true | play | flag true |
| D | 30,001 | absent | play | unknown |
| E | 15,000 | null | skip | unknown |
| F | unknown | true | outside E | outside E |
| G | 3,600,001 | true | outside E | outside E |

The five eligible records give 3/5 short records, 1/3 true flags among
known flags, and 3/5 known-flag coverage, with two unknown flags. The flag on F
is known but excluded from this particular measure because its duration is
unknown; G is overlong. F and G are not false flags and are not in either rate.
Exactly 30,000 ms is a play; exactly 3,600,000 ms is eligible. Rounding must not
move values across a boundary.

## Implementation implications for later work

1. #17 owns the primary duration statistic and its view. #67 proposes a secondary,
   separately labelled flag measure within that same experience, not a competing
   dashboard. Ship the #17 duration view first or together with an agreed flag
   detail, never make #17 depend on #67. Agree the shared population, wording
   and placement before shipping the flag detail.
2. Preserve a minimal validated nullable flag on the unexpanded eligible record
   frame before the runner's output projection. Explicitly handle a completely
   absent input column. Do not alter the threshold, time totals, rankings or raw
   export. Do not widen storage to IP, private-session information or unrelated
   fields. Review whether incidental `valid_plays` exposure should be replaced
   with the same normalised contract; avoid depending on pandas dtype inference.
3. Ensure bounded and all-time paths filter the same canonical flag-bearing
   records and recompute both measures; do not just add an all-time aggregate to
   the output dictionary, since bounded selection spreads unrecognised keys
   unchanged. Audit expanded artist attribution and any independent filters.
   Keep unknown-duration and overlong accounting separate from eligible flags.
4. Persisting a new field or changing output semantics requires a
   [`CACHE_SCHEMA_VERSION`](../src/dashboard/cache.py#L32-L35) bump and rebuild
   from raw history, even when the source hash is unchanged. The cache also
   checks source bytes and enrichment fingerprint
   ([validation](../src/dashboard/cache.py#L81-L104)); those checks alone cannot
   detect a code/schema change. Test cold and warm cache and old-schema rebuild.
   Review [`PeriodCache`](../src/dashboard/period_cache.py#L18-L60) and any new
   derived cache for stale results when the input generation or policy changes.
   Keep history and cached flags local, no external requests, and preserve IP
   exclusion and cache privacy tests.

## Synthetic test plan for a future implementation

Use temporary synthetic exports and public pipeline, period, cache and dashboard
interfaces; the existing [test fixture](../tests/conftest.py#L12-L30) blocks
network and isolates history. Test the proposal only once implemented:

- Assert 0, 29,999, 30,000, 30,001 and 3,600,000 ms, fractional values near
  30,000, and 3,600,001; unknown, negative, nonfinite, boolean and invalid
  timestamp durations remain outside the appropriate population. Assert a
  hypothetical completed 29,999 ms track stays a duration skip even with a false
  flag, while a 30,000 ms true flag is a play with a true provider-reported
  skip flag, not a duration-based skip.
- Test true, false, absent per row, null, entire column absent, strings, numbers,
  and malformed values, including mixed pandas types. Verify unknown is never
  false and no reason-end value fills it. Check exact numerators, denominators,
  coverage and unknown counts for the worked example, all-unknown, all-false,
  all-true, empty and filtered-empty groups; verify unavailable rates.
- Compare all-time with equivalent bounded selections, UTC midnight endpoints,
  undated and overlong disclosures, a group with no known flags, and artist
  credit overlaps. Verify totals do not double count, and period changes update
  flag results and labels rather than reusing all-time aggregates.
- Exercise cold/warm cache, old-schema invalidation, changed source, selected
  period caching and flag nullable-type round trip. Check IP exclusion, raw
  input immutability and no external network. At the dashboard boundary verify
  both definitions, X/Y and unknown coverage, empty states and accessible labels.

## Decisions needed

- Approve the deliberately common duration-eligible population and the wording;
  an all-music flag rate including unknown or overlong durations is a different
  metric and needs separate retained data, denominator and disclosure.
- Agree attribution, presentation and ownership with #17; decide whether the
  flag detail ships with or after its duration view. Confirm flag semantics with
  authoritative documentation without exposing private data before broadening
  accepted input types. This document does not establish that the flag measures
  a person's motivation or that every provider version reports it consistently.
- Before adopting the flag in product language, make a separate terminology
  decision and record an ADR if warranted. Decide how to distinguish the flag
  from the existing glossary's duration-defined Skip and whether the glossary
  needs an approved update. This proposal does not amend that glossary or imply
  such a decision has already been made.

[provider]: https://support.spotify.com/us/article/understanding-my-data/
[issue5]: https://github.com/jmsp98/SpotifyData/issues/5
[issue14]: https://github.com/jmsp98/SpotifyData/issues/14
[issue17]: https://github.com/jmsp98/SpotifyData/issues/17
[issue67]: https://github.com/jmsp98/SpotifyData/issues/67
