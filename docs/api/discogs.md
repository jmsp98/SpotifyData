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
