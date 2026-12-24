# Listening experience

Double-click `launch.command` in this worktree to open History. It uses the existing setup, local exports and cache. Use **Classic dashboard** in the header to open the legacy views on the same local server, or run `uv run python scripts/run_dashboard.py --classic` to start directly in Classic. The new frontend has no remote assets or artwork requests; Classic retains its existing appearance and asset settings.

## Review journeys

1. History: choose a year and month, or the peak. Open a contributing song and use **Back to where you were**. The month, scroll position and originating control should survive. Open **Weekday and calendar detail** for the selected month.
2. Library: type an artist or browse the short ranked list. Combine a year and filters. Open an artist, open a featured or remix track, and go back twice. The original search and period should still be there.
3. Taste: start with your top genres in the latest listening year. Pick one to see the styles found alongside it (not a verified taxonomy), and search if your style is outside the first results. Open a contributing song or compare minutes and share across years. Use the UTC hours and weekday/weekend filter to explore timing.

History and profiles count qualifying plays (at least 30 seconds; over-one-hour records are excluded). Taste uses included listening time, including short listening and unlabelled time in the denominator. Profile peaks and period labels explicitly use UTC. Local tags can overlap, so label shares do not form a partition.

Album profiles show the Discogs master year and decade where the local matches agree. This is separate from the year you listened or first heard the album, and is not an original recording date.

The cutover was checked in Chromium at desktop and phone widths using a synthetic export. No private history was used for those checks.
