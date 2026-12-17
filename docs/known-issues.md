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
- **Suspected: overview detail selection may conflate names.** Song and album
  detail controls appear to use names without artist identity. Verify the
  affected interactions; issue #10 covers album identity.
- **Date filtering is not yet available.** The Genres view covers all included
  listening; the global date selector and consistent filtering are follow-up #21.
