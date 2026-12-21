# Album runs, lasting favourites and concentration: research note

Research for [#77 Explore album-focused listening runs](https://github.com/jmsp98/SpotifyData/issues/77) and [#80 Measure lasting favourites and concentrated listening](https://github.com/jmsp98/SpotifyData/issues/80), both children of [#5](https://github.com/jmsp98/SpotifyData/issues/5). Read-only research at commit `a766df1`. No user data was read; all examples are conceptual or synthetic.

Roadmap dependency: `docs/music-exploration-parallel-roadmap.md` is a proposed document on the separate `wave-roadmap` branch and is not on this note's base. References below describe that pending proposal, not a document already merged into main. GitHub issues remain the source of truth.

## Sources

- Issue #77: https://github.com/jmsp98/SpotifyData/issues/77 (no comments)
- Issue #80: https://github.com/jmsp98/SpotifyData/issues/80 (no comments)
- Issue #22 (repeat and loyalty, OPEN; body says "respect the global date selector" and lists #14 as blocker): https://github.com/jmsp98/SpotifyData/issues/22
- Issue #15 (sessions, CLOSED 2026-12-21; body says "respect the global date selector"): https://github.com/jmsp98/SpotifyData/issues/15
- Issue #14 (play/skip split, CLOSED 2026-12-16): https://github.com/jmsp98/SpotifyData/issues/14
- Issue #21 (global date selector, CLOSED 2026-12-21): https://github.com/jmsp98/SpotifyData/issues/21
- PR #107 (estimated listening session statistics, MERGED 2026-12-21; closes the #15 work): https://github.com/jmsp98/SpotifyData/pull/107
- Issue #5 (parent): https://github.com/jmsp98/SpotifyData/issues/5
- `GLOSSARY.md` lines 9-30 (Record, Play, Skip, Session, overlong records); lines 37-54 (Genre, Style, Master, Ambiguous album, Unclassified)
- `src/pipeline/constants.py` lines 4-5: `MIN_PLAY_MS = 30 * 1000`, `MAX_PLAY_MS = 60 * 60 * 1000`
- `src/pipeline/sessions.py`: `calculate_sessions` (30-minute gap, `start = end - duration`, elapsed vs listening time)
- `src/pipeline/aggregations.py` lines 90-140 and 351-353: album aggregation keyed on `albumName` and `artistName`, plays from `_valid_plays`, non-empty album filter
- `src/pipeline/listening_analytics.py`: streak and monthly calculations (no album or repeat logic)
- `docs/music-exploration-parallel-roadmap.md` line 98 (#77 and #80 are Future Research workstream 16, read-only) and line 70 (workstream 11, #22 scope)
- `docs/parallel-work-roadmap.md` line 55 (row F: #15 via PR #107; its note still says "#14 is closed; confirm implementation prerequisites")
- `AGENTS.md`: album identity `(albumName, artistName)`; British English; synthetic tests only

## Verified facts

1. **Play and skip.** A play is an included record of at least 30 seconds (`MIN_PLAY_MS`). Only plays count towards play counts and rankings. Skips are shorter records; they count towards listening time only (`GLOSSARY.md` lines 14 and 18; `constants.py` line 4).
2. **Listening time** is the sum of `msPlayed` across included records, including skips (`GLOSSARY.md` line 22).
3. **Over-one-hour records** are excluded from listening statistics, sessions and rankings (`GLOSSARY.md` line 30; `constants.py` line 5).
4. **Session** is an existing defined term. Records are grouped when a record starts at most 30 minutes after the maximum end seen so far. Starts are estimated as end minus duration. Elapsed time includes gaps; listening time includes overlaps (`GLOSSARY.md` line 26; `sessions.py`). Issue #15 is closed and implemented via PR #107; #77 must not change this behaviour silently.
5. **Album identity** is `(albumName, artistName)`, not album name alone (`AGENTS.md`; `aggregations.py` lines 99-106). Discogs matching normalises both fields (`src/pipeline/discogs_lookup.py` lines 40-57), but that is a classification concern, not the listening identity.
6. **Album aggregation** drops empty or missing album names before grouping (`aggregations.py` lines 99-100, 127-128).
7. **Scope in the parent roadmap.** #77 and #80 are Future Research workstream 16 in `docs/music-exploration-parallel-roadmap.md` line 98, described as read-only investigation. #80 explicitly says to extend #22's measures and not duplicate them (issue #80 body).
8. **Dependencies.** #14 is CLOSED (2026-12-16). #15 is CLOSED (2026-12-21) and implemented via PR #107 (merged 2026-12-21). #21, the global date selector, is CLOSED (2026-12-21). #22 is OPEN and its body still lists #14 as a blocker; that blocker is now closed. The #77 and #80 bodies list no blocker ("None"). The roadmap row F note (`docs/parallel-work-roadmap.md` line 55) predates these closures. Whether #22 needs anything beyond these is not verified.

## Clear definitions proposed by the issues (to be decided)

- **Observed same-album run (#77):** a maximal sequence of consecutive included plays (or records) from the same `(albumName, artistName)` where each gap between adjacent records is within a chosen threshold. The issue asks for a policy but does not fix the threshold. Open: whether a run may include intervening tracks from other albums, and whether skips break or join a run.
- **Run frequency (#77):** count of runs per album in the observation window. It must not claim a complete or in-order album listen.
- **Repeat measure (#22, reused by #80):** not yet defined in an issue. Candidate: plays of a song in the period, distinguishing play count from listening time, with skips excluded from plays.
- **Concentration measure (#22):** share of plays or listening time held by leading artists or songs. The roadmap row for #22 suggests song-based concentration first, to avoid the artist-credit decision (`docs/music-exploration-parallel-roadmap.md` line 70); this is a roadmap suggestion, not issue text.
- **Active days or months and peak-period plays (#80):** distinct calendar days or months with at least one play, and plays within the densest window. Window length and the "peak" definition are not specified; #80 asks for them to be decided before implementation.

## Uncertainty

- The threshold for a run gap is not defined. Reusing the 30-minute session gap would be a natural default, but it would make runs and sessions overlap conceptually. The issue asks that #77 coordinate with #15 rather than change its behaviour.
- Whether runs use plays only, or include skips, is not decided. If skips are treated as breaks even in a plays-only run, that policy must be explicit; simply filtering skips out would not necessarily split a run.
- The exact "short, concentrated period" window for #80 (for example, a fixed 30-day window or the densest rolling window) has no source definition.
- Ties in concentration and favourite rankings are not defined beyond the issue's request to test them.
- #22 owns the initial repeat and concentration views; #80 extends them with sustained-listening and peak-period comparisons. Their exact measure definitions remain to be decided.
- The global date selector is #21 (CLOSED). The #15 and #22 bodies say views should "respect the global date selector". The #77 and #80 bodies do not mention a selector, so period handling for them comes from #77's "clear period and observation context" and #80's observation-span wording, not from #21. Whether the current code applies #21's selector to album views was not verified in this note.

## Feasible separate PR seams

1. **Pure run-detection function** (new module, for example `src/pipeline/album_runs.py`). Input: selected included records with `albumName`, `artistName`, `timestamp`, `msPlayed`. Output: runs with start, end, track count, distinct tracks, listening time. No UI. Synthetic tests only. This matches the existing `sessions.py` pattern.
2. **Run view for #77** using that function, with a per-album frequency table and period and observation context.
3. **Repeat and concentration measures for #22** as pure functions, song-based first.
4. **#80 extension** that reuses #22 measures and adds sustained-listening measures (active days or months) and a peak-period measure. Depends on (3).
5. **Policy decision PR or docs-only change** that records the run gap, skip handling and peak window in `GLOSSARY.md` before code.

Each seam can be reviewed independently. Seam 1 and 3 have no dependency on each other. Seam 4 depends on 3.

## Edge cases to test (synthetic only)

- Two different albums with the same title, distinguished by artist.
- Same artist and album name, but the album has an empty or NaN name (excluded by aggregation).
- Gap exactly at the threshold (must match the session rule: exactly 30 minutes stays together, if reused).
- Overlapping records and records with identical timestamps.
- Invalid or missing timestamps, `msPlayed` missing or boolean, and over-one-hour records.
- Intervening tracks from another album inside a run.
- Skips inside a run (break or join, per the decided policy).
- Tied play counts and tied artists.
- Sparse history with one record, no active days, or a single month.
- Period edges when a date selector (#21) truncates records; sessions are already noted as affected by this (`GLOSSARY.md` line 26).

## Unanswered questions

1. What is the run gap threshold, and does it reuse the 30-minute session rule?
2. Do skips break or join runs?
3. Is a run defined over plays only or over included records?
4. What is the peak-period window length and tie-breaking rule?
5. Is the concentration measure song-based or artist-based first?
6. Does the current code already apply #21's date selector to album views, and does #22 need anything beyond the closed #14, #15 and #21?
7. Where should new terms (run, repeat play, concentration, lasting favourite) be recorded in `GLOSSARY.md`?

No production code was changed.
