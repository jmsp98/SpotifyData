# Listening time zones: research and design (issue #66)

Status: research and proposal, not an implementation or an accepted decision.
Baseline: `origin/main` at `d063a43a3b44fea82a0dbf9a1863d23cfeb3d684`.
Scope: [#66](https://github.com/jmsp98/SpotifyData/issues/66), with
[#21](https://github.com/jmsp98/SpotifyData/issues/21). Reviewed source and
synthetic fixtures only, not a person's history. The original findings refer to
this baseline; relative source links may open newer code.

## Current-status reconciliation

Source review at `5ec5b72f85c9a6122f76547b1162dd03f643c755`; this section
describes the checked-in behaviour, not a feature or product decision. The
sections below preserve the original baseline research and proposal. In
particular, their hourly findings, clock cutoff caveat, legacy-compatibility
assumptions and proposed hourly characterisation tests are historical, not a
description of today's clocks. Relative source links in the historical text
may now open newer code; use the baseline revision above for the original code.

- **UTC interval allocation:** [`allocate_hourly_utc`](../src/pipeline/hourly.py#L11-L73)
  treats each included record as `[end - duration, end)`, interpreting naive
  timestamps as UTC and converting aware timestamps to UTC. It splits duration
  across UTC date/hour bins, including midnight and month boundaries. Skips are
  included, zero-duration records allocate no time, and duplicates and overlaps
  are summed independently. Inputs must satisfy its documented validation
  contract. This replaces the historical country-zone fast/slow paths and
  forward allocation described below; it does not reconstruct local listening
  time.
- **Monthly hourly pattern:** [`TimeAggregator`](../src/pipeline/time_aggregation.py#L39-L70)
  uses that allocator and averages each UTC month over distinct recorded dates
  containing allocated listening or a zero-duration record, not over all
  calendar days in the month. This denominator differs from the Overview clock.
- **Overview clocks:** [`_build_listening_clock`](../src/dashboard/tabs/overview.py#L1104-L1148)
  uses UTC end-date selection and the same allocator. Each selected or all-time
  clock divides by the inclusive UTC calendar-day span from the earliest to the
  latest allocated date or included record-end date, including silent days
  within that span. A selected record's entire interval contributes even when
  it starts before the selected date range. Undated records cannot be placed on
  the clocks. The all-time view's comparison uses the UTC rolling calendar-month
  selection, not a host-local 365-day cutoff or a fixed 365 denominator
  ([selection](../src/pipeline/period.py#L12-L35),
  [Overview disclosure](../src/dashboard/tabs/overview.py#L346-L358)). The
  independent [year-comparison clock](https://github.com/jmsp98/SpotifyData/blob/5ec5b72f85c9a6122f76547b1162dd03f643c755/src/dashboard/tabs/music_in_full.py#L1170-L1210)
  also uses UTC end-date selection, interval allocation and contribution spans.
- **Still mixed for daily and streak results:**
  [`time_aggregation.py`](../src/pipeline/time_aggregation.py#L22-L37) chooses
  the first available country time zone; its [daily path](../src/pipeline/time_aggregation.py#L73-L138)
  falls back to UTC where a zone is unavailable or conversion fails, assigns
  the whole duration to the estimated local end date and fills intervening
  dates with zero. Overview [calculates the streak](../src/dashboard/tabs/overview.py#L148-L161)
  from those daily totals. These are country-based estimates, not a selected
  display zone or evidence of the listener's historical location.
- **Weekday cutoff remains:** the all-time Overview's
  [`_build_day_of_week`](../src/dashboard/tabs/overview.py#L1232-L1267) still
  compares country-estimated dates at naive midnight to
  `datetime.now() - timedelta(days=365)` in host-local wall time. A non-midnight
  cutoff normally excludes its boundary date, and there is no upper bound, so
  future dates can contribute.
  It averages the remaining daily values by weekday. The selected-period
  [weekday comparison](../src/dashboard/tabs/overview.py#L1031-L1040) follows a
  different path. The historical claim that the *clock* shares this cutoff is
  superseded; the weekday caveat is not.

**Implications for the proposal:** preserve the current UTC interval clocks,
not the baseline's faulty hourly algorithm, when evaluating a compatibility
mode. The proposed whole-record end-hour attribution remains a product choice
and would now change the corrected interval clocks; its wording and the
historical hourly test plan require revision before implementation. Country-
estimated daily and streak results still need an explicit migration decision.
This research does not implement a time-zone preference or migration.

**Issue #66 research criteria:** the research deliverable covers the affected
surfaces and disclosures, a proposed default, persistence and conversion model,
boundary examples, migration, cache and synthetic-test requirements, and
unresolved decisions. With this reconciliation, the research criteria are
complete as a documentation assessment, not an implementation or approval;
the issue's GitHub checkboxes and state have not been changed. Implementation
should re-audit current code and update the historical proposal and test plan.

## Historical baseline: evidence and behaviour

The provider's first-party [extended streaming history description][provider]
states that the timestamp is when the stream **ended** in UTC and lists the
country code and IP address used for the stream. It points to the export's own
readme for technical field details; this investigation did not read an export.
Neither the country nor a chosen display zone
establishes the historical local clock: a country can contain multiple zones,
and the export description does not specify a per-record IANA zone. The
[IANA theory document][iana] explains that zones reflect location-specific clock
histories and that even zones with the same current offset can differ in DST or
past rules. Do not infer location from IP addresses; the pipeline excludes them
([column map](../src/pipeline/column_map.py),
[cache](../src/dashboard/cache.py)).

The issue's description of UTC dates is broadly right but not the whole story:

| Surface | Baseline behaviour and consequence |
| --- | --- |
| Ingest | [`preprocessor.py`](../src/pipeline/preprocessor.py) parses mixed timestamps as UTC, converts to UTC-naive instants, then derives UTC `date`, `month` and `year`. Offset input is normalised, not interpreted in the host zone. [`test_pipeline.py`](../tests/test_pipeline.py) checks a previous-year boundary. Raw exports are not modified. |
| Global period | [`period.py`](../src/pipeline/period.py) selects inclusive **UTC record-end dates** for all, rolling, year and custom; rolling uses UTC today and starts the day after the corresponding date 12 calendar months earlier. Invalid/undated timestamps appear only in all-time selection. Included, expanded, unknown-duration and overlong records are selected separately; rankings and aggregates are recomputed. |
| Daily and streak | [`time_aggregation.py`](../src/pipeline/time_aggregation.py) maps each country to the first `pytz.country_timezones` entry, applies that zone's rules, and falls back to UTC for unknown/invalid codes or conversion errors. It assigns the entire duration to that estimated local end date, fills intervening dates with zero, and [`listening_analytics.py`](../src/pipeline/listening_analytics.py) counts consecutive positive days. This is not a single user-selected zone. The synthetic [`test_daily_listening_uses_country_timezone`](../tests/test_pipeline.py#L881-L886) asserts the daily value on 2 July; [`test_utc_selection_retains_local_day_at_boundary`](../tests/test_overview_period.py#L605) separately asserts that a UTC 1 July selection renders both date strings and the local-date disclosure, not the daily numeric value. |
| Hourly | The same time aggregator converts to estimated country zones, but its single-hour fast path converts those timestamps **back to UTC** before deriving month/date/hour; its multi-hour path uses the estimated local timestamp. It treats the record end as a start and allocates duration forwards, retaining the original date/month across hour wrap. Its complete grid uses estimated local months and averages over recorded listening days. These paths can disagree, especially at midnight, month boundaries and DST. [`overview.py`](../src/dashboard/tabs/overview.py) explicitly warns that its original all-time clock can assign the wrong hour; its last-12-month clock instead groups skips by UTC end hour and normally divides by 365. |
| Play and year views | [`aggregations.py`](../src/pipeline/aggregations.py) uses precomputed UTC date/year for song, artist and album day/year tables. [`music_in_full.py`](../src/dashboard/tabs/music_in_full.py) uses UTC year, date, month and hour in several rankings, calendars, clocks, detail views and discovery calculations; its year and comparison controls are independent of #21's global selector. [`listening_analytics.py`](../src/pipeline/listening_analytics.py) computes monthly comparisons from UTC timestamps but streaks from country-estimated daily data. Changing just the filter would leave the view internally inconsistent. |
| Lookup and other views | [`lookup_analytics.py`](../src/pipeline/lookup_analytics.py) groups UTC end month, hour and weekday and uses precomputed UTC year; first/last timestamps are UTC instants. Artists, Songs, Albums and Genres use shared period selection; Lookup has its own date-sensitive calculations. [`day.py`](../src/dashboard/tabs/day.py) selects and orders by UTC end date and shows explicit UTC times. [`rediscover.py`](../src/dashboard/tabs/rediscover.py) uses UTC references, cutoffs and last-observed displays. Audit these independently, not only the Overview tab. |
| Disclosures | The [Overview](../src/dashboard/tabs/overview.py) explains UTC selection versus local daily dates and UTC play highlights, but does not explain that the local date is a country estimate. [Genres](../src/dashboard/tabs/genres.py) describes inclusive UTC end dates and UTC rolling today. [Day timeline](../src/dashboard/tabs/day.py), [history coverage](../src/dashboard/history_coverage.py), [import overlap warning](../src/dashboard/import_warning.py), [Rediscover](../src/dashboard/tabs/rediscover.py) and the [overlong review table](../src/dashboard/app.py) explicitly label UTC. Preserve or update each label with the behaviour; do not relabel an unchanged UTC calculation as local. |

Import overlap compares instants and reports UTC intersections
([`import_overlap.py`](../src/pipeline/import_overlap.py)); it is a diagnostic,
not evidence of a user's zone. Historical import coverage remains partial even
when a displayed date range changes.

**Historical Overview cutoff caveat (baseline `d063a43`; clock finding
superseded).** The following describes the original baseline, not the current
clock. The weekday cutoff remains as described in the reconciliation above.
At that baseline, in the all-time Overview,
[`_build_listening_clock`](https://github.com/jmsp98/SpotifyData/blob/d063a43a3b44fea82a0dbf9a1863d23cfeb3d684/src/dashboard/tabs/overview.py#L1105-L1135)
computed `datetime.now() - timedelta(days=365)` in naive host-local wall time,
then compared it directly with UTC-naive record-end timestamps. Python documents
that `datetime.now()` without a zone returns local time
([Python datetime][datetime-now]). On a host outside UTC, records near the
cutoff could therefore be included or excluded at the wrong instant. The test was
lower-bound only, so future-dated records were also included. Its denominator was
`max((datetime.now() - cutoff).days, 1)`: normally 365, even for incomplete
history, not an observed-day count or the #21 calendar-month window; a clock
jump or unusually delayed second call could change it.
[`_build_day_of_week`](https://github.com/jmsp98/SpotifyData/blob/d063a43a3b44fea82a0dbf9a1863d23cfeb3d684/src/dashboard/tabs/overview.py#L1241-L1275) separately
used the same host-local 365-day cutoff against country-estimated **date** values
converted to naive midnight timestamps, not against the UTC record instants. A
non-midnight cutoff normally excluded its boundary date; the chart averaged the
remaining daily values per weekday, rather than dividing by 365. Both used a
lower bound without an upper bound and could disagree with #21's inclusive UTC
calendar dates. The baseline all-time clock disclosure mentioned UTC end-hour
grouping and 365 days, but not the host-local cutoff mismatch or the weekday
boundary caveat. At the baseline, selected-period Overview used different chart
paths ([rendering](https://github.com/jmsp98/SpotifyData/blob/d063a43a3b44fea82a0dbf9a1863d23cfeb3d684/src/dashboard/tabs/overview.py#L350-L369)).

## Proposed model and migration

1. **Compatibility first.** On upgrade and when there is no preference, retain
   the existing mixed calculations as a clearly labelled **Legacy (UTC dates,
   estimated country-local daily pattern)** mode. Explain the current UTC
   interval clock semantics as well. UTC alone is not a behaviour-preserving
   default: replacing the country-estimated daily results with UTC would silently
   change streaks and daily charts. Offer a consistent-zone mode explicitly,
   with `UTC` as its initial choice and a clear preview/notice that results can
   change. A later
   default change requires a separate product decision and communication; new
   installs could eventually default to consistent UTC, but this note does not
   recommend silently distinguishing existing users by unreliable cache presence.
2. In consistent-zone mode, select `UTC` or a named IANA zone, not a fixed
   offset or ambiguous abbreviation. Apply one chosen zone to the **whole
   imported history**, including when the listener travelled. Label it “Display
   time zone”, show its name near date-sensitive views, and explain that it is
   not a reconstruction of where the listener was. Provide searchable,
   comprehensible location labels rather than expecting users to know IANA keys
   ([IANA][iana]; [Python `zoneinfo`][zoneinfo]). No automatic IP, country,
   browser or operating-system detection is required for this proposal.
3. Persist only the explicit mode and IANA key as a versioned local preference,
   separately from history and analytics caches. A local `dcc.Store` is one
   candidate: Dash documents that it persists in that browser across restarts,
   unlike memory storage ([Dash store][dash-store]). It is per browser/origin,
   not a portable account setting; localhost port changes, cleared or blocked
   storage, private browsing and multiple browsers can lose or separate it.
   Provide reset to legacy; validate every submitted key server-side. On an
   invalid/unavailable saved zone, retain legacy and show a visible warning,
   rather than silently selecting a different zone. If the user chooses UTC,
   persist that choice. A local config file instead would share across browsers
   and ports but needs explicit file-permission and concurrent-write handling;
   consider an application-owned file under the already ignored
   [`data/config/`](../.gitignore#L15-L17), never committed or mixed with token
   files. A zone preference is location-adjacent personal data even when it does
   not prove location: minimise it, keep it local, avoid logs and history/cache
   exports, restrict file access where applicable, and offer clear/reset/delete
   controls with visible errors. Browser storage and backups have their own
   retention and access limits; do not promise secure erasure.
4. Preserve the canonical UTC instant and sort by it, including ties in stable
   import order. Treat existing UTC-naive cache timestamps explicitly as UTC,
   not host-local. Convert an aware UTC instant to the selected zone **before**
   deriving displayed date, month, year, weekday or hour; never overwrite the
   canonical field. Pandas documents that `tz_convert` preserves the underlying
   instant ([pandas][pandas-convert]). Rebuild date/year columns in both ordinary
   and expanded frames before aggregation, and recompute all-time results too:
   `select_period('all')` currently returns the original data unchanged.
5. In consistent mode, use the same end-date rule for #21 selection, ranking
   groups, daily totals, streaks, monthly/yearly comparisons and the independent
   year-comparison view. Retain the existing policy that an entire record's
   duration is attributed to its end date, including skips; changing daily
   duration allocation would be a separate visible semantic change. Maintain
   existing play/skip thresholds and artist/album identity rules.

   **Superseded hourly recommendation:** The original proposal recommended
   whole-record end-hour attribution for consistent-mode clocks, labelled as
   such rather than treating duration as a known continuous interval. It was
   intentionally different from the then-legacy clock and required approval.
   It is not the current recommendation: it would also change the corrected UTC
   interval clocks. **Pending decision:** choose the consistent-zone hourly
   model and explain any change from the current interval semantics; compatibility
   mode should preserve the current UTC interval clocks.
6. Interpret a custom or year range as inclusive selected-zone **calendar end
   dates**. Compare converted record dates to the two calendar dates; this is
   also the reference semantics for unusual skipped or repeated midnights. If
   optimising to UTC bounds, prove equivalence, using a half-open instant range
   only where the local boundaries are well-defined, and explicitly handle
   ambiguous/nonexistent midnights or a skipped civil date. Never assume a day
   is 24 elapsed hours. Rolling uses the selected zone's current date and the
   existing calendar-month formula, not a fixed 365-day window. All-time and
   unknown/overlong selection retain their current inclusion rules.
7. Keep #21's global selector hidden and ignored in Your Music in Full, but make
   the display-zone setting independent and visible there; derive both comparison
   years, calendar, charts, details and available-year options from the same
   zone. Re-evaluate the selected year if conversion changes available years.
   Audit Day timeline, Lookup and other independently calculated views for the
   same mode; if any are deliberately left UTC, label that exception explicitly.
   Keep overlap diagnostics explicitly UTC, since they compare instants, and
   decide whether Rediscover's calendar-year cutoff should remain UTC or use
   display-zone civil time before changing its semantics.

## Boundary examples

The examples are illustrative conversion semantics using IANA rules, not
observations from a user. Conversion from UTC is unambiguous; conversion in
the other direction can be ambiguous or nonexistent ([`zoneinfo`][zoneinfo]).

| UTC record end | Display zone | Displayed end and implication |
| --- | --- | --- |
| `2024-07-01 23:30Z` | `Europe/London` | `2024-07-02 00:30 +01:00`: included in 2 July, not 1 July; a UTC selection differs. |
| `2024-01-01 00:15Z` | `America/New_York` | `2023-12-31 19:15 -05:00`: assigned to 2023 for year rankings and comparison. |
| `2024-03-10 06:30Z`, `07:30Z` | `America/New_York` | `01:30 -05:00`, `03:30 -04:00`: 02:00 does not occur during the spring transition; the date is 23 elapsed hours. |
| `2024-11-03 05:30Z`, `06:30Z` | `America/New_York` | Both display `01:30`, first `-04:00`, second `-05:00`. They are distinct instants; chronological timelines must include offsets and retain UTC order. A combined 01:00 clock bin must say it merges repeated hours. |

For a selected 10 March 2024 in New York, local date comparison corresponds
to `[2024-03-10 05:00Z, 2024-03-11 04:00Z)`, not 24 hours. An end exactly at
the latter boundary belongs to 11 March. Country-estimated legacy output for
the same input can differ from either a chosen New York zone or UTC, and is
not proof that the listener was in New York.

## Caches, rollout and risks

The disk cache currently checks source identity, enrichment fingerprint and
`CACHE_SCHEMA_VERSION` ([`cache.py`](../src/dashboard/cache.py)); it contains
UTC-derived aggregates as well as country-estimated patterns. The in-memory
[`PeriodCache`](../src/dashboard/period_cache.py) keys bounded results by
`(period, start, end)` and returns original data for all time. Lookup also has
separate date-sensitive work ([`lookup.py`](../src/dashboard/tabs/lookup.py)).

- Prefer a zone-independent canonical source cache and recompute derived views
  per mode/zone. If the persisted shape or aggregate semantics change, bump the
  disk schema and rebuild from the unchanged raw export. Never treat a legacy
  aggregate as a consistent-zone result. Existing caches with adequate canonical
  timestamps may be reusable only after a deliberate schema audit.
- Key every derived cache, including all-time and Lookup, by mode, validated
  zone, effective date bounds/rolling today, input generation and semantics
  revision; keep cached frames immutable and bounded. A zone switch, source
  change, changed duration rules or changed time-zone rules must not return an
  old result. Prevent cross-browser contamination: mode and zone belong to the
  request, not a shared mutable global. Evaluate recomputation cost on synthetic
  datasets; do not cache private history in browser storage.
- `zoneinfo` uses system tzdb first and the `tzdata` package as fallback;
  Python recommends the package for cross-platform availability. Neither a
  named zone nor a pickled `ZoneInfo` freezes the rule data ([Python][zoneinfo]).
  [`pyproject.toml`](../pyproject.toml#L6-L16) already directly declares
  `pytz`, which the legacy country-estimate code uses, but does not directly
  declare `tzdata`. The current [`uv.lock`](../uv.lock) can include `tzdata`
  transitively; that is not an explicit application guarantee. Adding it as a
  direct dependency is a new implementation and packaging decision, not a
  change made by this note. Retain `pytz` and its country mapping while legacy
  mode exists; migrating or removing it requires separate compatibility tests
  and a decision about potentially different tzdb versions across modes.
  Choose a controlled tzdb source/version or reliably fingerprint the actual
  rules used, and invalidate derived caches when it changes. System updates can
  change historical results; disclose that possibility. Provide a visible
  failure if rules are missing. A package dependency alone does not ensure the
  package's rules are used on systems with a zone database.
- Roll out as opt-in with a visible explanation and a reversible legacy choice;
  compare legacy outputs against existing synthetic fixtures before release.
  Never mutate raw files, and do not require users to use a terminal. Legacy
  results may themselves vary after a `pytz` data update; compatibility means
  preserving the current algorithm, not freezing every historical rule forever.

## Synthetic test plan

These are proposed tests, not claims that the feature exists. Use temporary
synthetic history and the network-blocking fixture in
[`tests/conftest.py`](../tests/conftest.py); do not inspect real data.

- Characterise compatibility default and explicit mode after restart, including
  GB July boundary, `ZZ`/missing/invalid country fallback and multi-zone country.
  Cover current UTC interval allocation and contribution-span averaging, UTC
  disclosures and UTC rolling selection; freeze time in UTC and non-UTC host
  zones to cover the remaining weekday midnight exclusion and future dates.
  Retain relevant tests such as
  [`test_overview_period.py`](../tests/test_overview_period.py) until the product
  explicitly changes the compatibility contract.

  **Superseded baseline test plan:** The original plan called for testing the
  fast versus slow hourly path, the existing hourly warning, the host-local
  hourly cutoff mismatch, the usual 365 denominator and the second clock call
  if preserving that legacy algorithm. These characterise the old clock, not
  the corrected UTC interval clock, and are not current implementation targets.
- Test UTC, a DST zone, a non-DST zone and a fractional-offset zone. Cover both
  DST transitions, repeated-hour offsets and stable ordering, a skipped hour,
  midnight/month/year/leap-day changes, and a zone with a skipped civil date or
  midnight transition. Include exact start/end and subsecond values. Assert the
  23-hour New York range above and an autumn 25-hour date. Verify no duplicate
  or missing records and unchanged UTC instants/durations after round trips.
- For all/rolling/year/custom ranges, assert selected-zone today, inclusive
  dates, empty/partial ranges, undated and unknown-duration/overlong records,
  skips, expanded credits, album identity and year rollover. Confirm daily
  streaks, monthly/hourly bins, lookup, ranking detail, year options and
  independent year comparison agree on the same selected records and mode.
  Check repeated-hour bin labelling and test whichever hourly model is approved;
  the original whole-record end-hour allocation test is pending that decision,
  not an assertion of the current UTC interval behaviour.
- Exercise zone switches and toggling back in two browser sessions, all-time
  and bounded caches, rolling turnover in each zone, source/schema/tzdb
  changes, invalid keys, missing tzdb and unavailable/cleared browser storage.
  Verify no shared mutable-state leak, no IP use, accurate labels and visible
  migration notice. Extend current period/cache, day, coverage, dashboard and
  browser tests with mobile and accessibility checks. Pin or control tzdb for
  deterministic expected results.

## Decisions still needed

- Approve the legacy-default transition, wording, whether and when new installs
  should default to consistent UTC, and the lifetime of the legacy option.
- Approve one display zone across all views versus explicit UTC exceptions,
  particularly diagnostics and Rediscover's calendar cutoffs; decide if the
  zone control remains visible while the global period control is hidden.
- Decide the consistent-zone hourly model: retain an interval approach or choose
  whole-record end-hour attribution, which changes today's UTC interval clocks.
  Establish how any interval model handles transitions and boundary clipping,
  and the denominator for repeated/missing hours and partial months. The current
  UTC allocator already treats duration as `[end - duration, end)`; whether that
  assumption is appropriate for a display-zone model remains a product decision.
- Choose browser-local versus machine-local persistence, behaviour on invalid
  saved preferences, accessible zone search and the cost of recalculation.
- Choose tzdb provisioning, update cadence and reproducibility guarantee. Decide
  whether legacy country-estimate disclosure alone suffices until migration,
  and whether historical travel reconstruction is explicitly out of scope.

## External sources

- [Provider: Understanding your data, extended streaming history][provider].
- [IANA: Theory and pragmatics of the time zone database][iana].
- [Python: `zoneinfo`, IANA support, folds, data sources and pickling][zoneinfo].
- [Python: `datetime.now` and local wall time][datetime-now].
- [pandas: `Series.dt.tz_convert`][pandas-convert].
- [Plotly Dash: `dcc.Store` persistence][dash-store].

[provider]: https://support.spotify.com/us/article/understanding-my-data/
[iana]: https://data.iana.org/time-zones/tzdb/theory.html
[zoneinfo]: https://docs.python.org/3/library/zoneinfo.html
[datetime-now]: https://docs.python.org/3/library/datetime.html#datetime.datetime.now
[pandas-convert]: https://pandas.pydata.org/docs/reference/api/pandas.Series.dt.tz_convert.html
[dash-store]: https://dash.plotly.com/dash-core-components/store
