# MusicBrainz API

Status: probed lightly on 15 to 16 December 2026. **Currently not planned for
use.** Discogs masters cover genres offline. Kept here in case it is needed for
Cover Art Archive or ID matching.

- **Docs:** <https://musicbrainz.org/doc/MusicBrainz_API> and
  <https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting>
- **Base URL:** `https://musicbrainz.org/ws/2/`, add `fmt=json`.
- **Auth:** none for reads. Non-commercial use is free.

## Rules

- **Rate:** one request per second per IP, on average. Above that, all requests
  from the IP get 503 until the rate drops. Persistent abuse can get the IP
  blocked.
- **User-Agent is mandatory:** `AppName/version ( contact-url-or-email )`.
  Anonymous agents (blank, `Python-urllib`, Java) are throttled harder. Ours:
  `ListeningHistoryDashboard/0.1 ( https://github.com/jmsp98/SpotifyData )`.
- **Global limit:** 300 requests per second across the whole site. Over that,
  everyone gets 503 `The MusicBrainz web server is currently busy`. The
  response then carries `x-ratelimit-zone: global`. This is MusicBrainz being
  busy, not the client.
- **Headers:** `x-ratelimit-limit`, `x-ratelimit-remaining`,
  `x-ratelimit-reset`. A 503 carries `retry-after: 1`.
- Do not poll for changes. Do not run on a fixed schedule.

## Request types

- **Search:** `/artist/?query=artist:"<name>"&limit=5`. Only way to get an MBID
  from a name.
- **Lookup:** `/artist/<mbid>?inc=genres+tags+ratings+aliases+url-rels`. One
  call, small response.
- **Browse** (paged, up to 100 per page): releases, release groups, recordings.
  Lookup `inc=` lists are capped at 25 linked entities.
- **ISRC lookup:** `/isrc/<isrc>` returns recordings.

## What an artist gives

Search hit: `id`, `name`, `sort-name`, `type`, `gender`, `country`, `area`,
`begin-area`, `life-span`, `disambiguation`, `aliases`, `tags`, `ipis`,
`isnis`, `score`.

Lookup adds: `genres` (with vote `count`), `tags`, `rating` (0 to 5, with
votes), `relations`. URL relation types seen for one artist: official
homepage, streaming and free streaming (including Spotify), Wikidata, Discogs,
AllMusic, Last.fm, Songkick, Bandsintown, YouTube Music, social networks.

## Findings

- Genres exist for most artists (7 of 8 tested; one had none). Detailed, for
  example 25 genres for one artist.
- Top search hit was the correct artist in all 8 tests.
- 7 of 8 artists had a Spotify artist link in `url-rels`.
- Same-name artists are common ("Adele" has hits in GB, NL, FR, NO). Use
  album matching or a Spotify link to disambiguate.

## Licence

Core data CC0. Supplementary data (tags, genres, ratings) CC BY-NC-SA 3.0:
personal non-commercial use is fine; credit MusicBrainz. Not confirmed on the
licence page which side tags fall on.

## Lessons from the probe

Retry loops multiplied load during the global 503s. If used again: one process,
a gap of 3 s or more, honour `Retry-After`, wait minutes (not seconds) between
retries, stop the run after 2 consecutive 503s, and keep a per-run request cap.
