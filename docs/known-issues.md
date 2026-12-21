# Known and suspected issues

These observations are not desired behaviour. Follow-up tickets should verify
the affected cases with synthetic regression tests before changing them.

- **Confirmed: daily time placement and timezone differ from hourly.** Daily
  totals still place the entire duration on the inferred local end date, while
  the corrected hourly pipeline allocates intervals by UTC date and hour. Country
  is not reliable evidence of the listener's historical timezone.
- **Confirmed: dashboard clocks still use inconsistent calculations.** The
  Overview clocks allocate whole intervals in UTC and average over each inclusive
  UTC contribution and record-end date span, including silent days inside it.
  Your Music in Full still groups durations by UTC end hour with its own
  averaging convention. Correcting that view remains follow-up work; see
  `docs/hourly-calculation.md`.
- **Confirmed: song detail selection conflates names.** Overview and yearly
  song detail controls use the song title without the artist, so same-title
  songs can be combined. Album detail controls use both album and artist.
- **Confirmed: discovery year differs from the glossary.** The current chart
  requires more than five plays in a year and applies an additional cumulative
  play threshold, rather than using the first included record. Correcting
  discovery semantics needs a separate change and synthetic regression tests.
