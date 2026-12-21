# Listening evolution: research for issues #78, #81 and #82

Status: research note, not an approved design. Findings come from the issue
bodies (fetched with `gh issue view`), `GLOSSARY.md`, existing docs and the
current source. No listener's data was read; all examples are synthetic and
must stay so. Parent: [#5](https://github.com/jmsp98/SpotifyData/issues/5).

Roadmap dependency: `docs/music-exploration-parallel-roadmap.md` is a proposed
document on the separate `wave-roadmap` branch, not yet on this note's base.
References below describe that pending proposal; GitHub issues remain the
source of truth.

## 1. Sources and scope

| Issue | Ask (from issue body) | Blocked by |
| --- | --- | --- |
| [#78](https://github.com/jmsp98/SpotifyData/issues/78) Significant changes in musical taste over time | Assess whether changes in artist or song distribution help a listener understand their history, without narrative, eras or life-event claims; no genre classification; keep the year-comparison view. | None (coordinate with #21 and period comparison) |
| [#81](https://github.com/jmsp98/SpotifyData/issues/81) Discovery breakthrough and retention | Define discovery, qualifying play, breakthrough and return separately; reproducible cohort and follow-up window; reuse full-history first observation from #16. | [#16](https://github.com/jmsp98/SpotifyData/issues/16) |
| [#82](https://github.com/jmsp98/SpotifyData/issues/82) Share and rank movement across periods | Show period, baseline period, plays or listening time, and share with explicit denominator; distinguish "newly ranked" from first observation; show unavailable rather than misleading movement. | None (#21 is closed; the fixed-period slice can reuse the shared period selection) |

Current-code and documentation facts relied on:

- **Glossary.** Play = included record of at least 30 seconds; skip = under 30
  seconds, counts towards listening time, never plays
  ([`GLOSSARY.md`, Listening](../GLOSSARY.md)). Discovery = first time an artist
  appears in included imported history, and "says nothing about earlier listening"
  ([`GLOSSARY.md`, Discovery](../GLOSSARY.md)).
- **Period selection.** Inclusive UTC record-end dates; undated records appear only
  in all-time; bounded results exclude undated records
  ([`src/pipeline/period.py`](../src/pipeline/period.py), `select_period_records`,
  `select_period`). Rolling includes today and starts the day after the
  corresponding date twelve calendar months ago.
- **Two artist denominators.** Artist tables use `expanded_valid_plays` (repeated
  credits from featured/remix artists); song tables use `valid_plays`
  ([`src/pipeline/lookup_analytics.py`](../src/pipeline/lookup_analytics.py),
  `calculate_lookup_data`; [`src/pipeline/period.py`](../src/pipeline/period.py),
  `select_period` docstring: "repeated credits when a record has both featured and
  remix artists"). Any share must use the matching numerator and denominator.
- **Existing discovery is not the glossary definition.** The year view
  `find_legacy_discoveries` uses more than five plays and a cumulative 95% rule
  ([`src/pipeline/listening_analytics.py`](../src/pipeline/listening_analytics.py)).
  [`docs/known-issues.md`](known-issues.md) records this as a confirmed mismatch.
  #81 must not reuse it.
- **Existing returns.** `observed_returns` finds gaps of at least 365 exact days
  between song records, each side needing a qualifying play
  ([`src/dashboard/tabs/returns.py`](../src/dashboard/tabs/returns.py)). It is
  song-level and is a possible precedent for #81's return definition, but it is
  not artist-level; its gap-boundary records can themselves be skips.
- **Global date selector (#21, closed).** [#21](https://github.com/jmsp98/SpotifyData/issues/21)
  is closed. Its acceptance criteria are: all time, rolling 12 months, one year or
  a custom range; applicable views update consistently; Your Music in Full hides and
  ignores the control; boundaries, timezones, empty ranges and partial years are
  tested. The shared control is shown for Overview, Artists, Songs, Albums, Genres,
  Lookup, Sessions and Platform, and hidden otherwise, including Your Music in Full
  ([`src/dashboard/app.py`](../src/dashboard/app.py), `toggle_period`). Selection
  is served by `PeriodCache` over `select_period`
  ([`src/dashboard/period_cache.py`](../src/dashboard/period_cache.py)).
- **Clock corrections (merged).** PRs
  [#105](https://github.com/jmsp98/SpotifyData/pull/105) (UTC hourly allocation),
  [#110](https://github.com/jmsp98/SpotifyData/pull/110) (year comparison clocks) and
  [#111](https://github.com/jmsp98/SpotifyData/pull/111) (Overview clocks) are merged
  (`gh pr view`, merged 21 December 2026). Clock averages now use UTC contribution
  spans. `docs/known-issues.md` still lists the Your Music in Full clock convention
  as a confirmed follow-up, so that part is not yet corrected.
- **Year comparison baseline.** Your Music in Full's monthly comparison defaults to
  an all-time average over complete 12-month blocks, or a chosen year
  ([`src/pipeline/listening_analytics.py`](../src/pipeline/listening_analytics.py),
  `calculate_monthly_average`; [`src/dashboard/tabs/music_in_full.py`](../src/dashboard/tabs/music_in_full.py),
  compare options). If no complete block qualifies, it falls back to averaging
  observed calendar months. This is independent of the global selector and is not the
  equal-length previous-period baseline proposed in section 2.3.
- **History coverage disclaimer.** The Home coverage text says the earliest and
  latest usable end dates "may differ from the dates of the full export", that an
  observed span "does not prove complete coverage, even for calendar years between
  its boundaries", and that "a period extending beyond observed dates has only a
  partial observed span"
  ([`src/dashboard/history_coverage.py`](../src/dashboard/history_coverage.py)). It
  describes observed end dates in UTC, so it is not a completeness guarantee.
- **First listen (`first_listen`).** In `calculate_lookup_data`, artist `first_listen`
  is the minimum timestamp over `expanded_valid_plays` (qualifying plays, at least
  30 seconds, with repeated featured and remix credits); song `first_listen` is the
  minimum over `valid_plays`
  ([`src/pipeline/lookup_analytics.py`](../src/pipeline/lookup_analytics.py)). It is
  therefore the first *qualifying play* in the frame passed in, not the first included
  record, and it is period-scoped when called on a selected period. Lookup also shows
  an imported-history first-play note, using a separate path
  ([`src/dashboard/tabs/lookup.py`](../src/dashboard/tabs/lookup.py),
  `_imported_first_play`). The proposed roadmap asks for both labels
  (`docs/music-exploration-parallel-roadmap.md`, Proposed Decisions and workstream 8;
  pending dependency above).
- **Issue check.** The bodies and comments of #5 and #16 were checked during
  verification; #16 requires a full-history first observation and is still open.

## 2. Proposed metric definitions

These are proposals for the parent to approve. Labels should match the glossary.

### 2.1 Share and volume (#82)

For artist `a` in period `P`:

- **Plays share** = `plays(a, P) / total_plays(P)`, using `expanded_valid_plays`
  for both numerator and denominator (artist convention). Report the count alongside
  the share.
- **Time share** = `ms(a, P) / total_ms(P)`, where `total_ms` is listening time over
  all included records in `P` (plays and skips), and `ms(a, P)` uses the same records
  filtered to artist `a`. Skips count here and nowhere else in share. Artist credit
  expansion and compatible numerator/denominator policy must be decided explicitly.
- A zero denominator (including a period with records but no plays, for plays
  share) → the corresponding share and movement are **unavailable**, not 0%.

Absolute volume and share answer different questions: a fall in share can coexist
with a rise in plays when total listening rises. The UI should show both and say so.

### 2.2 Rank movement (#82)

- Rank = position by plays in `P` (artist uses expanded plays, matching section
  2.1). Ties: use **competition ranking** (`min` method: tied artists share the
  lowest rank); this must be stated in the UI and tested.
- Movement = `rank(a, baseline) - rank(a, P)`, shown only when the artist is ranked
  in **both** periods and both rankings are non-empty.
- Artist absent from baseline ranking → "newly ranked in this period". This is *not*
  first observation in imported history (#81) and must not say "new artist".
- Artist absent from the selected period → no movement.
- Movement is **unavailable** if either period has no included plays or if either
  period is incomplete (section 3).

### 2.3 Baseline periods (#82, #78)

- **Default baseline**: the preceding period. For a calendar year, the previous
  calendar year; those can differ in length. For a custom range, the same number of
  days ending the day before the range starts. Account for unequal year lengths.
- A baseline must be fully covered by the observed history; otherwise show
  "incomplete baseline" and suppress movement. A span covering a baseline does not
  prove complete data within it (section 3).
- For an incomplete current period (for example, the current year), compare
  **shares and daily rates** only. Do not compare raw plays against a full
  baseline. Daily rate = plays / observed days, where observed days are the number
  of dates within the period that fall inside the observed span (the span from
  `history_coverage`).

### 2.4 Distribution change (#78)

- Candidate measure: **total variation distance** between two artist plays-share
  vectors, `TVD = 0.5 * Σ |p_a − q_a|`, over the union of artists, bounded in
  `[0, 1]`. It is explainable and needs no genre taxonomy.
- Alternatives considered: Jensen–Shannon (more complex; may rank changes
  differently) and Herfindahl–Hirschman concentration (describes concentration, not
  change). Prefer TVD for the first slice and report concentration separately if
  needed.
- **Limitations**: TVD is driven by head artists and by small samples. Report
  the period's play count and the number of distinct artists beside any value. Set
  a minimum plays threshold below which no value is shown.
- **Sensitivity to overall change**: shares are invariant to uniform scaling of plays,
  so a rise in total listening does not by itself move TVD. Check this with a
  synthetic test (double every play count; TVD must be unchanged).
- **Sensitivity to sparse periods**: short or sparse windows produce large TVD
  from noise. Use a minimum plays floor and compare against a
  synthetic "same distribution, different sample size" baseline.
- Must **not** label a change as an era, a life event or an intent. The copy should
  describe the measured difference only.

### 2.5 Discovery, qualifying play, breakthrough and return (#81)

- **Discovery** (glossary): earliest included dated record for an artist in the
  imported history. Computed over all included history, even when a selected period
  is displayed, per #16 and the proposed roadmap. Earlier listening not in the
  export is not known.
- **Qualifying play**: a play per glossary (at least 30 seconds, included record,
  duration at most one hour). First qualifying play is the earliest such record.
  Discovery and first qualifying play can differ; both must be labelled.
- **Breakthrough** (proposal): the first date on which the artist reaches `K`
  qualifying plays within a `W`-day window. Proposed defaults `K = 5`,
  `W = 90` days are **arbitrary** and need a decision; the text must state them
  and both must be parameters.
- **Return** (proposal): a qualifying play at least `G` days after an earlier
  qualifying play of the same artist (precedent: `GAP_DAYS = 365` in `returns.py`).
  Use the artist level for #81, since the existing returns view is song-level.
- **Follow-up window** (proposal): `F` days after discovery (or breakthrough). A
  cohort member is **eligible** only if the observed history reaches at least
  `discovery + F`. Retention = `count(eligible, returned within F) / count(eligible)`.
  The denominator is the eligible cohort, not all discovered artists, and the number
  of ineligible (censored) artists must be shown. `F`, `G` and the follow-up anchor
  must be compatible and defined together; observed endpoints do not prove coverage.

## 3. Incomplete imports and boundary effects

- **Left truncation.** Discovery is "first appearance in the imported export". At the
  start of the export, every artist with earlier listening looks new. Discovery
  counts in the first months are therefore inflated. Label the first date of the
  observed span and warn in the UI when the cohort is near the start.
- **Right censoring.** Recent discoveries have little follow-up. They must not enter
  the retention denominator (section 2.5), and breakthrough or return must not be
  attributed to a date without the follow-up data to back it.
- **Future data in historical events.** Showing "breakthrough on date X" uses
  later plays to confirm it. Say so explicitly ("confirmed by plays up to
  [date]"), as #81 requires, if the chosen rule uses future plays. The trailing-window
  proposal above can be determined on X without later plays.
- **Undated and unknown records.** Bounded periods exclude undated records; the
  unknown-duration count can be partial by period
  ([`src/pipeline/period.py`](../src/pipeline/period.py)). Unknown durations cannot
  qualify as plays and must not be treated as known. Overlong records are excluded
  from analytics and must not count toward discovery, shares or rank.
- **Partial years and export gaps.** A year with no export for some months can look
  like a sharp fall. Movement must be unavailable when the observed span does not
  cover the period. Coverage of the span alone cannot prove there are no internal gaps.
- **Duplicate imports.** Overlapping export files can double-count plays
  ([`docs/import-overlap-warning-design.md`](import-overlap-warning-design.md)).
  Non-uniform duplication can distort shares and ranks; document or check the
  upstream behaviour without assuming records are deduplicated.
- **Time boundaries.** Periods use UTC record-end dates
  ([`src/pipeline/period.py`](../src/pipeline/period.py)). Records near midnight move
  between years. Tests must cover the boundary day.

## 4. Selection effects

- **Export selection.** The export contains only what Spotify exported, not
  everything a listener heard. Shares describe the export, not the person.
- **Platform and device.** Changes in where the listener used Spotify alter the
  distribution of artists in the export, and cannot be separated from taste change
  using these data.
- **Survivorship in breakthrough.** Artists who reach `K` plays are selected on
  their later listening. Describe breakthrough as a rule, never as a prediction.
- **Regression to the mean.** An artist who had a burst of plays may fall back
  afterwards without any change in taste. Movement should not be presented as a
  trend without the baseline context.
- **Sessions and listening time.** Listening time includes skips
  ([`GLOSSARY.md`, Listening](../GLOSSARY.md)). Skips and short plays raise listening
  time without raising play counts, so time share and plays share can diverge. This
  is expected and should be explained.
- **Causation.** None of these measures identify life events, moods or intent. #78
  asks for this restraint explicitly.

## 5. Recommended first slices

1. **#82 fixed-period slice (no dependency on #21).** Calendar year vs previous
   calendar year: plays and time, shares with stated denominators, competition rank
   movement, and explicit "unavailable" states.   Keep the existing year-comparison
   view unchanged. The global selector (#21, closed) already covers the ranking
   views, so the #82 comparison can reuse `PeriodCache` and `select_period`, and
   its own baseline, rather than waiting for #21.
2. **#81 discovery and qualifying-play labels.** Do not start retention until #16
   defines first observation. If #16 is still open, this can only be specified, not
   built.
3. **#78 distribution change: research first.** Compute TVD between adjacent
   calendar years on synthetic data and check the invariance and sparsity tests in
   section 6. Show it only as a neutral, labelled measure, and only after 1 and 2.

Separable work:

- A pure metrics module (shares, competition ranks, movement with unavailable
  states, TVD) with no Dash dependency. Usable by #82, #78 and #81.
- The #82 UI, which can be built on top of the metrics module.
- Discovery and cohort retention (#81), which depends on #16.
- Distribution-change prototype and tests (#78), independent of the UI.

## 6. Synthetic tests to write

- **Ties**: two artists with equal plays get the same rank; the next rank is skipped
  (competition ranking).
- **Boundaries**: a record at 23:59:59 UTC on the last day of a period belongs to
  that period; the next second belongs to the next.
- **Zero denominators**: an empty period yields "unavailable" shares and movement,
  not 0% or infinity.
- **Differing total listening**: doubling every play leaves shares and TVD
  unchanged; adding skips changes time share but not plays share.
- **Partial histories**: an artist seen only in the baseline has no current rank;
  an incomplete baseline or current period suppresses movement.
- **Artist seen once, then sustained**: discovery is the first record; breakthrough
  occurs only when `K` plays fall within `W` days; no retention is reported before
  the follow-up window.
- **Insufficient follow-up**: artists discovered within `F` days of the observed
  end are excluded from the retention denominator, and the excluded count is shown.
- **Period boundaries for #81**: a first record on 31 December vs 1 January is
  assigned to the correct year; discovery is unaffected by the selected period.
- **Overlong and unknown durations**: excluded from discovery, shares and ranks.
- **Duplicate-file overlap**: documented behaviour is tested (double counts or
  removed upstream, as decided).

## 7. Decisions needed before implementation

1. Breakthrough parameters `K` and `W`, and return gap `G`. Defaults above are
   proposals only.
2. Follow-up window `F` for retention.
3. Whether #82 uses expanded plays (artist convention) or base plays.
4. Whether #78 may show TVD in the UI, or only in documentation.
5. Competition ranking (proposed) versus dense ranking for ties.
6. Treatment of partial current years in the year-comparison view.

## 8. Unresolved questions

- Whether the existing `first_listen` in `lookup_analytics.py` is considered
  correct for #65/#16 (it is a period-scoped first qualifying play over
  expanded credits for artists and base plays for songs; an all-history
  discovery label needs the separate Lookup path).
- How #16 will implement and label first observation, including unknown durations.
- Real-data behaviour of TVD and breakthrough counts is untested. All findings
  here are reasoning about definitions, not measured on any listener's history.
