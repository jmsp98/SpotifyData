# Listening experience

Double-click `launch.command` in this worktree to open History. It uses the existing setup, local exports and cache. Use **Classic dashboard** in the header to open the legacy views on the same local server, or run `uv run python scripts/run_dashboard.py --classic` to start directly in Classic. The new frontend has no remote assets or artwork requests; Classic retains its existing appearance and asset settings.

## Review journeys

1. History: start at **All time** and select a year on the chart, then select a month. Open a contributing song or artist to see their full listening history with the originating month marked. Try **Only this year**, then **Back to where you were**. The month, scroll position and originating control should survive. Use **All time** to return to the whole span.
2. Library: type an artist or browse the short ranked list. Combine a year and filters. Open an artist, open a featured or remix track, and go back twice. The original search and period should still be there.
3. Taste: select a genre bar in the latest listening year. Find a style from its scoped results (not a verified taxonomy). Compare minutes, share of all listening, and tagged coverage across years. Switch between weekdays and weekends and select a UTC hour to open its songs. Open **Why is this here?** on a song or album profile to inspect the available album tags and Discogs match status, then return to the same selection.

History and profiles count qualifying plays (at least 30 seconds; over-one-hour records are excluded). Taste uses included listening time, including short listening and unlabelled time in the denominator. Profile peaks and period labels explicitly use UTC. Local tags can overlap, so label shares do not form a partition.

Album profiles show the Discogs master year and decade where the local matches agree. This is separate from the year you listened or first heard the album, and is not an original recording date.

The cutover was checked in Chromium at desktop and phone widths using a synthetic export. No private history was used for those checks.
