# Discogs (API and data dumps)

Status: API docs read (from a saved copy of the developer page). Data dumps
downloaded and analysed locally on 16 December 2026. **Planned genre source:
the masters dump.**

## Data dumps (preferred)

- **Where:** <https://data.discogs.com/> (monthly, folder per year).
- **Licence:** CC0 No Rights Reserved. Credit Discogs anyway.
- **Format:** gzipped XML, same shape as the API.
- **Local copy:** `data/discogs/` (gitignored). Never commit.
- **Host throttling:** `data.discogs.com` returned HTTP 429 with
  `retry-after: 3600` after about four scripted requests. It appears to be
  keyed on the IP (a second computer on the same wifi was blocked too).
  Download each file once, from a browser.

| File (1 December 2026) | Size | Use |
|---|---|---|
| `masters.xml.gz` | 639 MB on disk | Genres and styles per album. **Use this.** |
| `artists.xml.gz` | 503 MB | Aliases, name variations, members. No genres. |
| `labels.xml.gz` | 92 MB | Not needed. |
| `releases.xml.gz` | about 10.6 GB | Every pressing. Not used (see "Track durations"). |

The SHA-256 checksums for masters, artists and labels matched
`discogs_20261201_CHECKSUM.txt`.

### Masters file

- 2,619,228 masters, years 1860 to 2027 (829,688 before 1990). A full snapshot,
  not one month's releases.
- Per master: `id`, `main_release`, `artists[]` (Discogs artist `id`, `name`,
  `join`), `genres[]`, `styles[]`, `year`, `title`, `data_quality`, `videos[]`
  (YouTube links). No images.
- Only 1 master has no genre; 350,838 (13%) have no style.
- Top genres: Rock, Electronic, Pop, Folk/World/Country, Jazz, Funk/Soul,
  Classical, Hip Hop, Latin. Styles are fine-grained (UK Garage, Tech House,
  Pop Rap).
- Parse with a streaming parser (`xml.etree.ElementTree.iterparse` from
  `gzip.open`), clearing elements as you go. Master entries span several lines.

### Artists file

- 10,163,318 artists. Fields: `id`, `name`, `realname`, `profile`,
  `data_quality`, `urls`, `namevariations`, `aliases`, `members`, `groups`.
- No genres or styles. Only 12,802 artists have a Spotify URL.
- Duplicate names carry a numeric suffix, for example `Name (2)`.

### Coverage test

Top 300 albums from the user's history, exact match on normalised title and
artist: 236 of 300 matched (about 79% of those plays). 56 of the matches had more
than one master hit. Misses were mainly accents and case in names, compilations,
and "Very Best of" titles. Artist aliases from the artists file should recover
some.

A second, stricter run (16 December 2026, normalised title and artist after
stripping `(n)` suffixes, counts only) matched 223 of the top 300 albums, of which
39 had more than one master. For those 39 albums:

- 38 had the same matched Discogs artist ID; this does not prove that the
  matched artist is the one in the streaming history.
- 36 had identical raw master titles.
- Candidate years differed for 20 albums.
- Style sets were identical for only 4 (plus 1 where all were empty); 7 had at
  least one pair with no style in common. Genre sets disagreed less often.

The two runs differ because the matching rules differ; treat the figures as
indicative, from the top 300 albums only.

**Decision:** an album matching several masters (an **ambiguous album**) takes the
union of the genres and styles of every candidate master. Ambiguity is counted and
reported next to coverage. The streaming history has no release year, so choosing
by year is not possible.

### Local lookup interface

`src.pipeline.discogs_lookup.build_discogs_lookup(dump, history, destination)`
scans a local gzipped masters XML file and writes a JSON lookup. `history` is a
DataFrame with `albumName` and `artistName`, before artist-role expansion; the
other history columns, including listening dates, are ignored. Missing, blank or
non-string album/artist values are omitted. `destination` and `dump` are `Path`
objects, and the destination's parent directory must already exist. The lookup
contains private album and artist names from the history: keep it only in an
ignored local data directory such as `data/cache/`, and never commit or share it.
The caller supplies the path; the builder does not enforce this privacy policy.
Temporary lookups are created in the same directory with a
`.discogs-lookup-private-` prefix, also ignored by this repository. Abrupt
termination can leave these private temporary files behind; they should remain
under the ignored local data directory and must not be committed or shared.
The destination cannot be the dump or an alias of it. Lookups written before `year` existed lack the field; reading one raises
`KeyError`, so the dashboard treats it as absent and rebuilds it. Rebuild with the complete
changed history to refresh the lookup: this replaces the previous set of albums
rather than incrementally merging it.

`read_discogs_lookup(path)` returns a dictionary keyed by the original
`(albumName, artistName)` pair. Each value has `matched`, `ambiguous`, `genres`,
`styles` and `year`: labels are sorted, deduplicated lists. An unmatched album has
`matched=False` and empty lists; a matched master can also have empty lists, so
missing styles and missing genres can be distinguished from no match. Several
original pairs may share a normalised match while remaining separate keys. Blank
genre and style values are ignored and surrounding label whitespace is removed.

For matching only, titles and artist names are Unicode NFC-normalised,
case-folded, and have surrounding whitespace removed and internal whitespace
collapsed. A trailing ` (number)` is removed from artist names on both sides to
handle Discogs disambiguators. Accents, punctuation, and other title suffixes are
preserved. Each individual master artist credit is matched, not a reconstructed
joint credit; aliases and fuzzy matches are not used. These rules can conflate
distinct artist names, so even a single match is not proof of identity. Multiple
matching masters, not repeated credits on one master, set `ambiguous=True` and
contribute the union of their labels. The only year used is the master's own
`<year>` (see below); no release date, original recording date or listening date
is used.

### Master year (`year`)

`year` is the Discogs master-release year, not the original recording date and
not a play year. It is set only when the album is matched and every matching
master has exactly one `<year>` element whose text is a plain 4-digit positive
year (`1000` to `9999`, no surrounding text beyond whitespace). Otherwise it is
`None` (unknown). Concretely, `year` is set only when:

- all distinct matching masters agree on the same valid year;
- no matched master lacks a valid year, or repeats the `<year>` element; and
- the album has at least one match (an unmatched album is always `None`).

A conflict between candidate years, or any single candidate with a missing,
malformed or `0`-led year, makes the album's year unknown. Year never changes the
genre or style union, and `ambiguous` is unaffected by it. In the dashboard the
value is exposed as the nullable integer column `discogsMasterYear` (not `year`,
which is the play-year column) and is missing for albums without a classification.

The parser discards each master after processing it and keeps only the history's
album keys and their results in memory. Masters with a missing or blank title or
without any usable artist name are skipped; missing genres and styles are
permitted. An invalid gzip/XML document or unexpected root or root child fails
the build, even after valid masters have been processed. An empty masters list,
or one containing only unmatchable masters, is valid and produces unmatched
results. Input, parsing and output errors propagate to the caller, which can
warn that a previous lookup may be incomplete. The file is replaced atomically
only after the entire dump is read and the temporary lookup flushed and fsynced;
a failed build leaves any previous lookup untouched. The parent directory is not
fsynced, so the rename is not guaranteed durable across a power loss. This
interface is local only. Dashboard startup selects the lexicographically latest
`*masters.xml.gz` in `data/discogs/`, including `masters.xml.gz`. It rebuilds the
lookup when history, dump path, size or modification time, lookup contents, or
matching implementation change. The matching revision is a SHA-256 of both
`discogs_lookup.py` and `discogs_enrichment.py`, so changing either (including the
year rule or the output column) invalidates the lookup. That revision also feeds
the enrichment fingerprint that the pipeline cache checks, so the pipeline cache
is rebuilt on the next launch; no separate cache-version bump is needed. An unchanged dump is not scanned on every launch.
The dashboard never downloads a dump. Lookup and revision state remain in ignored
`data/cache/`; the lookup contains private album and artist names.

A missing, unreadable or invalid dump displays an incomplete-data warning and
retains the last valid lookup. Failed builds are retried on subsequent launches;
an unavailable dump permits reuse of a cache for unchanged inputs. A readable but
malformed dump is rebuilt, fails again, and is therefore retried on every launch
until the dump is replaced. A malformed local lookup JSON is treated as absent:
with a readable valid dump it is rebuilt without a warning, and with an
unavailable dump the incomplete-data warning is shown. The dump fingerprint is
its path, size and modification time (stat); a replacement that keeps the same
path, size and mtime is not detected, so the lookup is not refreshed until the
history, lookup or matching implementation changes. Records carry
`matched`, `ambiguous`, `genres`, `styles` and `year` before artist-role
expansion.
An unmatched album has `matched=False`; a match without styles has `matched=True`
and an empty styles list. Empty lists therefore mean the enricher was asked and
the master had no such labels, or there was no match to report any.

`matched=None` denotes an album the enricher was asked about but for which no
usable lookup result is available. This covers two cases: the lookup is
unavailable (for example, after a failed refresh, including new albums), and the
album has no lookup row at all. In both cases the genre and style fields are
empty lists.

The pipeline only asks the enricher about albums with a non-empty album title.
Records whose album title is missing or empty are not passed to the enricher, so
their `matched`, `ambiguous`, `genres` and `styles` fields are missing (not
`None` and not empty lists). Consumers must treat missing values differently from
`matched=None`.

## What Discogs says (official guidelines)

Read on 16 December 2026 from the Discogs help centre. The developer pages and
API docs were not readable by script (403/404), so nothing below covers the API.

- **Master release**
  ([guideline 16](https://support.discogs.com/hc/en-us/articles/360005055493-Database-Guidelines-16-Master-Release)):
  "a display function that gathers two or more matching releases together", like a
  folder of versions. A release belongs to at most one master. Releases matching
  two of the listed criteria (artwork, tracklisting, title or a variation such as
  a re-release) will probably be eligible for the same master. Format descriptions
  usually need to match, and samplers normally are not grouped with full albums.
  Contentious releases should not be forced into a master. These rules help explain
  why an artist and title might match several masters, but do not establish the
  cause of any particular match.
- **Genres and styles**
  ([guideline 9](https://support.discogs.com/hc/en-us/articles/360005055213-Database-Guidelines-9-Genres-Styles)):
  a genre is a hierarchical grouping (for example Electronic, Rock); a style is a
  sub-genre (for example Drum And Bass under Electronic). There is a fixed list of
  15 genres. Genres can be combined on a release. House, for example, is a style
  in Discogs, not a genre.
- **Release date**
  ([guideline 8](https://support.discogs.com/hc/en-us/articles/360005055093-Database-Guidelines-8-Release-Date)):
  a release date can be approximate or missing; re-releases should use the date of
  that release, not the original recording. This does not establish how the master
  year in the dump is determined or why candidate master years differ.
- **Track durations**
  ([guideline 12](https://support.discogs.com/hc/en-us/articles/360005055373-Database-Guidelines-12-Tracklisting)):
  durations are entered per release, from that exact release, and may be absent.

## Track durations (not used)

- No tracklist or track duration was found in the first 10,000 masters sampled.
  Their `videos/video` `duration` attribute is the YouTube clip length, not the
  track length.
- The releases dump has tracklists, and in a 300-release sample 141 had at least
  one track duration. Each release has a `master_id`.
- **Decision:** the releases dump (about 10.6 GB) is not used. Song-length and
  completion statistics are out of scope until a smaller reliable source is found.
  The releases file can be deleted from `data/discogs/`.

## REST API

- **Docs:** <https://www.discogs.com/developers> (returns 403 to scripted
  clients; read it in a browser).
- **Base:** `https://api.discogs.com/`
- **Auth:** every request needs a unique User-Agent and some authentication
  (token or OAuth). A missing User-Agent gives an empty response.
- **Rate limit:** 60 requests per minute, moving average over 60 seconds.
  Headers: `X-Discogs-Ratelimit`, `X-Discogs-Ratelimit-Used`,
  `X-Discogs-Ratelimit-Remaining`. On 429, wait for the window to reset.
  Evading the limit risks a temporary or permanent ban.
- **Pagination:** `page` and `per_page` (default 50, max 100).
- **Terms:** some data is CC0, some is restricted under the API Terms of Use
  (not yet read). Prefer the dumps, which need no API calls.
- **Images:** need authentication and have restrictions; not in the dumps.
