# Known and suspected issues

These observations are not desired behaviour. Follow-up tickets should verify
the affected cases with synthetic regression tests before changing them.

- **Confirmed: daily time placement and timezone differ from hourly.** Daily
  totals still place the entire duration on the inferred local end date, while
  the corrected hourly pipeline allocates intervals by UTC date and hour. Country
  is not reliable evidence of the listener's historical timezone.
- **Confirmed: dashboard clocks still use inconsistent calculations.** The
  Overview all-time baseline uses corrected monthly UTC hourly averages, but its
  recent comparison groups durations by UTC end hour. Your Music in Full also
  groups durations by UTC end hour. Their existing averaging conventions differ;
  the selected-period Overview clock remains unavailable. UI explanatory text
  has not yet been updated and describes the former hourly pipeline. Correcting
  these views and agreeing their display timezone and denominators are follow-up
  work; see `docs/hourly-calculation.md`.
- **Confirmed: song detail selection conflates names.** Overview and yearly
  song detail controls use the song title without the artist, so same-title
  songs can be combined. Album detail controls use both album and artist.
- **Confirmed: discovery year differs from the glossary.** The current chart
  requires more than five plays in a year and applies an additional cumulative
  play threshold, rather than using the first included record. Correcting
  discovery semantics needs a separate change and synthetic regression tests.
