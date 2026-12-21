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
The first time an artist appears in included imported history. It says nothing about earlier listening that is not in the export.
_Avoid_: New artist, first listen
