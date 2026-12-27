# Make genre and style coverage useful

The goal is to make as much of the library explorable as we reasonably can. A useful broad genre is better than a highly specific style for only a few songs. Keep evidence, estimates and unknowns distinct so nobody has to trust a single opaque coverage number.

## First delivery

1. Diagnose the existing lookup from listening already loaded in the local dashboard. Separate genre and style, listening time, qualifying plays and distinct song keys. Show missing identity, unavailable lookup, no match, matched without tags and tagged; flag ambiguity separately. Show a short list of the highest-impact gaps locally.
2. Prototype a conservative second pass for explicit edition suffixes in the local masters lookup. Keep the experiment separate from the dashboard PR: changing the production lookup source alone would invalidate existing caches and trigger a rebuild. Do not remove live, remix or acoustic qualifiers. Exact results take precedence, and ambiguous fallback candidates stay unresolved.
3. Offer broad artist genre estimates for otherwise untagged music, separately from Discogs labels, only from consistent examples on multiple unambiguous albums. Never guess a style or year. The estimate is an optional exploration aid, not proof of a match or a measured accuracy claim.
4. Verify with synthetic examples including naming variants, namesakes or conflicting candidates, heavily played gaps, unchanged denominators and unseen material. Test the dashboard offline and put the combined work in one development PR.

## Try the dashboard

In **Taste**, pick a year and open **How much of my music is tagged?**. Compare the genre and style bars, then open the largest gaps or turn on **Show broad artist genre estimates**. Expand an estimated genre to open songs, and go back to the same selection. These estimates do not change the main Taste charts or cache. A song is counted as tagged if it has at least one tagged observation; listening time and plays use only the individual tagged observations.

## After diagnosis

Compare observed coverage and ambiguity on the same input before and after each improvement. Use the dominant gap to choose the next step: better candidate generation, targeted local release and track-list evidence, or explicit local corrections. Release tags are not track-level ground truth. Do not build a full catalogue index or send personal music to an external API. Do not set a numerical coverage target before measuring the library.

Development uses synthetic data. The dashboard reads its already-loaded data without a new scan for diagnostics. The separate private audit remains subject to its approved hard limits (one worker, 30 minutes, 4 GiB memory, 2 GiB temporary disk); if those cannot be enforced, do not open its inputs. Published verification contains no personal listening details.
