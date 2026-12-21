# Hourly calculation contract

`src.pipeline.hourly.allocate_hourly_utc(records)` accepts the pipeline's
included, unexpanded `records`, with `timestamp` and `msPlayed` columns. It
requires valid timestamps and finite, non-negative durations no longer than one
hour that do not extend before the Unix epoch. Preprocessing excludes overlong
records and leaves unknown durations out of `records`. Invalid non-empty inputs
are rejected, not silently discarded. Naive timestamps mean UTC; offset-aware
timestamps are converted to UTC. The country field is not used.

Each record contributes its complete `[end - duration, end)` interval, split
at UTC hour and date boundaries. A record ending exactly on an hour contributes
to the preceding hour. Skips, including sub-30-second records, contribute to
listening time but are not plays; zero-duration records contribute no interval.
Duplicate and overlapping records are added independently. The returned frame
has `date` (UTC date), `hour` (0-23), and `listening_ms` (floating-point
milliseconds), sorted by date and hour, with only non-zero bins. An empty input
returns an empty frame with those columns. Subject to floating-point rounding,
the sum equals the input duration sum. The one-hour input limit keeps allocation
bounded to at most two bins per record; sub-millisecond input is supported to
the precision of the supplied values and timestamps.

For a period, first call `select_period_records` with inclusive UTC record-end
dates, then allocate. Selected intervals are not clipped: time can appear before
the first selected date, and records ending outside the selection are omitted
even if they overlap it. This matches the existing period selection contract,
not an elapsed-time window. Allocation is not an estimate of travel or local
listening time, and UTC does not have daylight-saving transitions.

`average_hourly_utc(allocated, denominator_days=...)` returns all 24 `hour`,
`time_of_day` and `avg_minutes_listened` rows. The caller must provide a positive
integer day count. An empty allocation with a positive denominator produces
zeroes; zero or invalid denominators raise `ValueError`, so callers must choose
how to represent a period without a meaningful denominator. Callers must also
decide whether days outside the selected period, silent days, and incomplete
history belong in their denominator; no such choice is implied by the API.

The persisted `listeningpattern_hourly` compatibility output retains monthly
averaging over recorded days, not calendar days. For each UTC month its
denominator is the number of distinct dates containing positive allocated time
or a selected zero-duration record ending that date; silent days are excluded.
A cross-month interval can add a recorded day to an earlier month. All 24 hours
are present for each such month. Values and possibly included months change from
the old incorrect allocation; the cache schema is bumped so they are rebuilt.
Monthly averages cannot themselves be summed to recover total duration unless
weighted by each month's denominator; use `listening_ms` for conserved totals.

The Overview clocks allocate selected whole intervals in UTC. Each comparison
uses the inclusive calendar-day span covering all allocated UTC dates and all
included UTC record-end dates, including zero-duration ends. An interval can
extend the span before the selected dates. Silent days inside the span count;
selected-window edges without observations do not. This is not a mean over a
fixed calendar window. Each clock labels its own span and day count; empty
record sets have no average. Records without a usable UTC end date cannot be
placed on a clock and are excluded; the consumer does not suppress validation
errors for dated records. In the current import pipeline, malformed or missing
timestamps make durations unknown, so those rows do not enter `records`.
The recent comparison uses the shared rolling 12-calendar-month UTC end-date
selection. These replace the old fixed-365-day end-hour calculation and the
unweighted mean of monthly recorded-day averages. The existing daily output
still uses an inferred country timezone and assigns the whole record to its local
end date; the Your Music in Full clock remains separate. Existing imports may be
incomplete, so neither recorded nor silent dates establish complete coverage.
