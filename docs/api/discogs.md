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
| `releases.xml.gz` | about 10.6 GB | Every pressing. Not needed. |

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
than one master hit and need disambiguating (year, artist ID). Misses were mainly
accents and case in names, compilations, and "Very Best of" titles. Artist
aliases from the artists file should recover some.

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
