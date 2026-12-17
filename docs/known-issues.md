# Known and suspected issues

These observations are not desired behaviour. Follow-up tickets should verify
the affected cases with synthetic regression tests before changing them.

- **Confirmed: timestamp and multi-day time placement.** Export timestamps mark
  when a record ended, but hourly charts treat them as start times. Daily totals
  place the entire duration on the timestamp's local date, and hourly splitting
  folds all hours into that date and month even across midnight. Long records
  can therefore appear in the wrong hours, days or months. Correcting this needs
  a separate timezone-aware design and tests, without changing total time.
- **Suspected: hourly timezone handling may differ from daily totals.** The
  hourly aggregation converts local timestamps back to UTC for its common
  path, while daily totals group by local date. Verify the effect on hourly
  charts with timezone-sensitive synthetic data before changing it.
- **Confirmed: song detail selection conflates names.** Overview and yearly
  song detail controls use the song title without the artist, so same-title
  songs can be combined. Album detail controls use both album and artist.
- **Confirmed: discovery year differs from the glossary.** The current chart
  requires more than five plays in a year and applies an additional cumulative
  play threshold, rather than using the first included record. Correcting
  discovery semantics needs a separate change and synthetic regression tests.
