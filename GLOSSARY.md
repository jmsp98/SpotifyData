# Your Music in Full

A local dashboard over a person's Spotify Extended Streaming History, for people who are not technical.

## Language

### Listening

**Record**:
One row of the streaming history: a single music stream, of any length.
_Avoid_: Entry, stream

**Play**:
An included record of at least 30 seconds. Only plays count towards play counts and rankings.
_Avoid_: Listen, valid play

**Skip**:
A record of less than 30 seconds. It counts towards listening time and skip statistics, never towards play counts. The export's own skipped flag is not used.
_Avoid_: Short play

**Listening time**:
The total milliseconds played across included records, including skips.
_Avoid_: Hours played, play time

**Session**:
A run of eligible included music records, including skips and zero-duration records, with usable UTC end timestamps and valid durations from zero through one hour. Each start is estimated as end minus duration. A record joins the session if it starts at most 30 minutes after the maximum end seen so far; a longer gap starts a new session. Elapsed session span runs from the earliest estimated start to the latest end, including gaps. Listening time sums record durations, including overlaps. Sessions inferred after selecting UTC record-end dates may be truncated at the selection edges; missing, invalid and excluded records can also affect them.
_Avoid_: Sitting

**Overlong record**:
A record with a validated duration strictly greater than one hour. It is retained for review but excluded from listening statistics, charts, sessions and rankings. A record of exactly one hour is included. Unknown durations are handled separately.

**Excluded content**:
Podcast, audiobook and video history, which the dashboard does not read.

### Genres

**Genre**:
A broad Discogs category such as Electronic or Rock. Discogs has a fixed list of 15.
_Avoid_: Category, tag

**Style**:
A finer Discogs sub-category of a genre, such as House or Drum And Bass under Electronic. A term is a genre or a style only as Discogs classifies it.
_Avoid_: Sub-genre, subgenre

**Master**:
A Discogs grouping of several releases of the same work. A release belongs to at most one master.
_Avoid_: Album (in a Discogs context)

**Ambiguous album**:
An album whose artist and title match more than one Discogs master. It takes the union of the genres and styles of every candidate.
_Avoid_: Duplicate, conflict

**Unclassified**:
Listening with no label in the view being shown. Per view: an album with no Discogs match is Unclassified in both views; an album with a genre but no style is Unclassified in the styles view only. It is always shown, never hidden.
_Avoid_: Unknown, other, uncategorised

**Coverage**:
The share of listening that is not Unclassified, for the view and measure (time or plays) being shown.
_Avoid_: Match rate, hit rate

### Discovery

**Discovery**:
The earliest dated included record credited to an artist across the full imported history, including records shorter than a play. The discovery cohort contains artists whose first appearance's UTC end date falls in the selected period. It says nothing about earlier listening that is not in the export or is excluded.
_Avoid_: New artist, first listen

**Qualifying play**:
For discovery outcomes, a dated included record of at least 30 seconds and at most one hour, credited to the artist. Each source record counts once for an artist even if the same name is credited in multiple roles; separate source records count separately, including overlapping imports. Main, featured and remix names use the existing full-history credit inference, which can miss or misidentify artists.

**Breakthrough**:
The earliest qualifying play at or after discovery ending a rolling window of 30 exact days with at least five qualifying plays on at least two UTC dates, counting only plays at or after discovery. The window excludes its start and includes its end. If no breakthrough is found, observation is insufficient when less than 30 exact days separate discovery and the last dated included record across all artists; otherwise it is not observed. Neither outcome rules out a later breakthrough.

**Return**:
At least one qualifying play credited to the artist in a follow-up window after discovery. The two windows are more than zero and up to 30 exact days, and more than 30 and up to 90 exact days; discovery itself does not count. A window is eligible for the return denominator only when its end is at or before the last dated included record across all artists. Otherwise follow-up is insufficient, even when a return has already been seen. The numerator is eligible artists with a return; the denominator is all eligible cohort artists.

**Discovery observation window**:
The earliest through latest dated included record across all artists. Outcomes use the full imported history, including records after the selected cohort period, and are not knowledge available at discovery. The window does not guarantee continuous coverage; missing imports or excluded records can hide discoveries, breakthroughs and returns.
