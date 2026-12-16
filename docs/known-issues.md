# Known and suspected issues

These observations are not desired behaviour. Follow-up tickets should verify
the affected cases with synthetic regression tests before changing them.

- **Confirmed: summary play count includes short records.** The pipeline
  calculates `play_summary.total_plays` from all records, including records
  shorter than 30 seconds, although song and album rankings exclude them.
  Issue #14 covers consistent play, skip and listening-time rules.
- **Suspected: hourly timezone handling may differ from daily totals.** The
  hourly aggregation converts local timestamps back to UTC for its common
  path, while daily totals group by local date. Verify the effect on hourly
  charts with timezone-sensitive synthetic data before changing it.
- **Suspected: overview detail selection may conflate names.** Song and album
  detail controls appear to use names without artist identity. Verify the
  affected interactions; issue #10 covers album identity.
